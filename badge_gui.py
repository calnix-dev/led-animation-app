"""A window to preview signs, send them to the LED badge, and put together mixes.

Run "LED Badge.exe", or: python badge_gui.py
Your own animations go into animations/, see README.md. After changing this file, rebuild the program with build_exe.py.
"""
import asyncio
import dataclasses
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
import tomllib
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import led_badge
from led_badge import MAX_BYTES, MAX_MESSAGES, MODES, BadgeError, Message
from lednamebadge import SimpleTextAndIcons

BASE = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
FRAME_WIDTH = 48  # what the badge stores per animation frame, of which it shows 44
WIDTH, HEIGHT = 44, 11
COLORS = {  # lit, unlit and background, for the preview
    "Red": ("#ff3b28", "#2a0b09", "#120404"),
    "Green": ("#3dff5a", "#0a260e", "#031004"),
    "Blue": ("#3d7bff", "#0b1430", "#040814"),
    "White": ("#f4f8ff", "#22242a", "#0c0d10"),
    "Yellow": ("#ffd21f", "#2a2207", "#120e03"),
    "Pink": ("#ff5fb8", "#2a0f1f", "#12060d"),
}
FULL = len(led_badge.SHADE_LOOKS) - 1  # the shade of a normal lit dot
BADGES = {"Calnix's firmware": "calnix", "Original firmware": "original"}  # in the window, in led_badge.py
PACES = {"Much slower": -2, "Slower": -1, "Normal": 0, "Faster": 1, "Much faster": 2}  # speed steps for a whole mix


def about_file(path):
    """The settings at the top of a file from make_animations.py: title and about. Empty for others."""
    try:
        return {key: value for key, value in tomllib.loads(path.read_text(encoding="utf-8")).items() if key != "message"}
    except (OSError, ValueError):
        return {}


def library(shades=True):
    """The groups in the list: [(title, files)]. Without shades, what every badge can show."""
    folder = BASE / "library"
    simple = "Simple versions, for any badge", sorted((folder / "simple").glob("*.toml"))
    mine = "My mixes", sorted((BASE / "mixes").glob("*.toml"))
    return [("Animations", sorted((folder / "shades").glob("*.toml"))), simple, mine] if shades else [simple, mine]


def size_of(clips):
    size = 64 + sum(columns * HEIGHT for _, columns, _, _ in clips)
    return size + -size % led_badge.CHUNK


def frame_rate(clip, badge=led_badge.CALNIX):
    """How many pictures a second the badge shows of an animation, 0 for anything else."""
    _, _, mode, speed = clip
    if mode == "shades":
        return led_badge.SHADE_FPS[speed - 1]
    if mode != "animation":
        return 0
    if badge.max_bytes <= led_badge.ORIGINAL_MAX_BYTES:
        return SimpleTextAndIcons.animation_fps[48][speed - 1]
    return SimpleTextAndIcons.animation_fps[44][badge.speeds[speed - 1] - 1]  # as in Calnix's firmware


def seconds_of(clips, badge=led_badge.CALNIX):
    """How long the animations among these play once."""
    return sum(clip[1] * 8 // (3 * FRAME_WIDTH if clip[2] == "shades" else FRAME_WIDTH) / frame_rate(clip, badge)
               for clip in clips if frame_rate(clip, badge))


def frames_of(clip, badge=led_badge.CALNIX):
    """Yield ({lit pixel: shade}, milliseconds) the way the badge plays a clip."""
    bitmap, columns, mode, speed = clip
    if mode == "shades":
        before = lit = None
        for rows in led_badge.shades_of(bitmap):
            if rows is not before:  # repeated pictures are the same object
                before, lit = rows, {(x, y): shade for y, row in enumerate(rows) for x, shade in enumerate(row) if shade}
            yield lit, led_badge.SHADE_MS[speed - 1]
        return
    width = columns * 8
    rows = [[bitmap[c * HEIGHT + y] >> (7 - b) & 1 for c in range(columns) for b in range(8)] for y in range(HEIGHT)]

    def window(left):
        return {(x, y): FULL for y in range(HEIGHT) for x in range(WIDTH)
                if 0 <= x + left < width and rows[y][x + left]}

    if mode == "animation":
        fps = frame_rate(clip, badge)
        for left in range(0, width - width % FRAME_WIDTH, FRAME_WIDTH):
            yield window(left), 1000 / fps
    elif mode in ("left", "right"):
        path = range(-WIDTH, width + 1)
        for left in path if mode == "left" else reversed(path):
            yield window(left), 130 - speed * 13
    else:  # the other effects are only hinted at with a still picture
        yield window(min(0, -((WIDTH - width) // 2))), 2500


def save_mix(path, messages):
    lines = []
    for m in messages:
        lines.append("[[message]]")
        if m.image:
            try:
                image = Path(os.path.relpath(m.image, path.parent)).as_posix()
            except ValueError:  # on another drive
                image = Path(m.image).as_posix()
            lines.append(f"image = {json.dumps(image, ensure_ascii=False)}")
        else:
            lines.append(f"text = {json.dumps(m.text, ensure_ascii=False)}")
        if m.mode:
            lines.append(f"mode = {json.dumps(m.mode)}")
        if m.fps:
            lines.append(f"fps = {m.fps:g}")
        elif m.speed:
            lines.append(f"speed = {m.speed}")
        lines += [f"{flag} = true" for flag in ("blink", "border", "shades") if getattr(m, flag)]
        lines.append("")
    path.parent.mkdir(exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def transmit(payload, via):
    """Send to the badge and return a sentence about it. Runs outside the window's thread."""
    usb = led_badge.find_usb_badges() if via != "Bluetooth" else []
    if usb or via == "USB":
        led_badge.send_usb(payload, usb)
        if led_badge.calnix_version(usb[0]["serial_number"]):
            return "Sent over USB. The badge plays it right away."
        return "Sent over USB. Unplug the badge or press its small button to keep the picture on."
    asyncio.run(led_badge.send(payload, None))
    return "Sent over Bluetooth."


def look_for_badge():
    found = ["USB"] if led_badge.find_usb_badges() else []
    try:
        found += [f"Bluetooth ({device.name})" for device, _ in asyncio.run(led_badge.find_badges(5))]
    except Exception as e:
        found.append(f"Bluetooth unavailable: {e}")
    return "Found: " + ", ".join(found) if found else "No badge found. Plug it in, or turn on its Bluetooth mode."


def shade_colors(color):
    """What a dot looks like in each shade, from unlit to fully lit."""
    lit, unlit = ([int(code[i:i + 2], 16) for i in (1, 3, 5)] for code in COLORS[color][:2])
    return ["#%02x%02x%02x" % tuple(round(a + (b - a) * look) for a, b in zip(unlit, lit))
            for look in led_badge.SHADE_LOOKS]


class Preview(tk.Canvas):
    def __init__(self, parent, dot):
        super().__init__(parent, width=WIDTH * dot + 12, height=HEIGHT * dot + 12, bg=COLORS["Red"][2], highlightthickness=0)
        self.colors = shade_colors("Red")
        self.dots = {(x, y): self.create_oval(7 + x * dot, 7 + y * dot, 5 + (x + 1) * dot, 5 + (y + 1) * dot,
                                              fill=self.colors[0], outline="")
                     for x in range(WIDTH) for y in range(HEIGHT)}
        self.lit = {}
        self.job = None

    def paint(self, color):
        self.colors = shade_colors(color)
        self.configure(bg=COLORS[color][2])
        for p, dot in self.dots.items():
            self.itemconfigure(dot, fill=self.colors[self.lit.get(p, 0)])

    def show(self, lit):
        for p in self.lit.keys() | lit.keys():
            shade = lit.get(p, 0)
            if shade != self.lit.get(p, 0):
                self.itemconfigure(self.dots[p], fill=self.colors[shade])
        self.lit = lit

    def play(self, clips, badge=led_badge.CALNIX):
        self.run([frame for clip in clips for frame in frames_of(clip, badge)], time.perf_counter())

    def run(self, frames, start):
        """Play these over and over."""
        if self.job:
            self.after_cancel(self.job)
            self.job = None
        if not frames:
            self.show({})
            return

        def step(n, due):
            # Go by the clock and leave out frames when late, so that it's as fast as on the badge
            now = time.perf_counter()
            if now - due > 2:  # the computer slept or was busy: go on from here
                due = now
            while due + frames[n][1] / 1000 <= now:
                due += frames[n][1] / 1000
                n = (n + 1) % len(frames)
            lit, wait = frames[n]
            self.show(lit)
            due += wait / 1000
            left = round((due - time.perf_counter()) * 1000)
            self.job = self.after(max(1, left), step, (n + 1) % len(frames), due)
        step(0, start)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("LED Badge")
        self.renderer = SimpleTextAndIcons(FRAME_WIDTH)
        self.renderer.max_byte_columns = (led_badge.CALNIX_MAX_BYTES - 64) // HEIGHT
        self.mix = []  # [(name, Message, clip)]
        self.selected = []  # the same, for the file chosen in the library
        self.playing = []  # the same, for the preview
        self.results = queue.Queue()
        self.busy = False
        self.titles, self.unmeasured = {}, []  # what the files in the library are called, and which have no size yet
        self.shades = True  # whether the library shows files that need shades
        self.fps_for = None  # what the pictures per second are for: "library", the number of a mix item, or None
        self.fps_job = None
        self.build()
        self.fill_library()
        self.refresh_mix()
        self.after(100, self.poll)

    # ---- window ----

    def build(self):
        scale = self.winfo_fpixels("1i") / 96
        pad = round(8 * scale)
        ttk.Style(self).configure("Treeview", rowheight=round(22 * scale))
        ttk.Style(self).configure("Big.TButton", font=("Segoe UI", 10, "bold"), padding=round(5 * scale))
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        left = ttk.Frame(self, padding=pad)
        left.grid(row=0, column=0, sticky="nsew")
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(left, columns=("length", "size"), show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="Pick something", anchor="w")
        self.tree.heading("length", text="Length", anchor="e")
        self.tree.heading("size", text="KB", anchor="e")
        self.tree.column("#0", width=round(270 * scale))
        self.tree.column("length", width=round(52 * scale), anchor="e", stretch=False)
        self.tree.column("size", width=round(46 * scale), anchor="e", stretch=False)
        self.tree.grid(row=0, column=0, sticky="nsew")
        bar = ttk.Scrollbar(left, command=self.tree.yview)
        bar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=bar.set)
        self.tree.bind("<<TreeviewSelect>>", lambda _: self.pick())
        self.tree.bind("<Double-1>", lambda _: self.add_selected())
        ttk.Button(left, text="Draw my animations", command=self.draw).grid(row=1, column=0, sticky="ew", pady=(pad, 0))

        right = ttk.Frame(self, padding=(0, pad, pad, pad))
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(4, weight=1)
        right.columnconfigure(0, weight=1)
        self.preview = Preview(right, round(11 * scale))
        self.preview.grid(row=0, column=0)
        under = ttk.Frame(right)
        under.grid(row=1, column=0, sticky="ew", pady=pad)
        under.columnconfigure(0, weight=1)
        row = ttk.Frame(under)
        row.grid(row=0, column=1, sticky="ne")
        ttk.Label(row, text="Preview color").pack(side="left", padx=pad)
        self.color = ttk.Combobox(row, values=list(COLORS), state="readonly", width=8)
        self.color.set("Red")
        self.color.pack(side="left")
        self.color.bind("<<ComboboxSelected>>", lambda _: self.repaint())
        row = ttk.Frame(under)
        row.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(pad, 0))
        ttk.Label(row, text="Pictures per second").pack(side="left")
        self.fps = ttk.Spinbox(row, from_=1, to=led_badge.MAX_FPS, increment=1, width=6, command=self.fps_changed)
        self.fps.pack(side="left", padx=pad)
        self.fps.bind("<KeyRelease>", lambda _: self.fps_changed())
        self.fps.bind("<Return>", lambda _: self.set_fps())
        self.fps_reset = ttk.Button(row, text="Reset", command=self.reset_fps)
        self.fps_reset.pack(side="left")
        self.fps_note = ttk.Label(row)
        self.fps_note.pack(side="left", padx=pad)
        self.caption = ttk.Label(under, wraplength=round(310 * scale), justify="left")
        self.caption.grid(row=0, column=0, sticky="nw")
        row = ttk.Frame(right)
        row.grid(row=2, column=0, sticky="ew")
        self.send_button = ttk.Button(row, text="Send to badge", style="Big.TButton", command=self.send_selected)
        self.send_button.pack(side="left")
        self.add_button = ttk.Button(row, text="Add to mix", style="Big.TButton", command=self.add_selected)
        self.add_button.pack(side="left", padx=pad)
        ttk.Button(row, text="Find badge", command=self.find).pack(side="right")
        self.via = ttk.Combobox(row, values=("Auto", "USB", "Bluetooth"), state="readonly", width=10)
        self.via.set("Auto")
        self.via.pack(side="right", padx=pad)
        ttk.Label(row, text="Via").pack(side="right")
        self.badge = ttk.Combobox(row, values=list(BADGES), state="readonly", width=16)
        self.badge.set("Calnix's firmware")
        self.badge.bind("<<ComboboxSelected>>", lambda _: self.change_badge())
        self.badge.pack(side="right", padx=pad)
        ttk.Label(row, text="Badge").pack(side="right")

        ttk.Separator(right).grid(row=3, column=0, sticky="ew", pady=pad)
        box = ttk.LabelFrame(right, text="Your mix", padding=pad)
        box.grid(row=4, column=0, sticky="nsew")
        box.columnconfigure(0, weight=1)
        box.rowconfigure(0, weight=1)
        self.mix_list = tk.Listbox(box, height=8, activestyle="none", exportselection=False)
        self.mix_list.grid(row=0, column=0, sticky="nsew")
        self.mix_list.bind("<<ListboxSelect>>", lambda _: self.preview_mix_item())
        self.mix_list.bind("<Delete>", lambda _: self.remove())
        side = ttk.Frame(box)
        side.grid(row=0, column=1, sticky="n", padx=(pad, 0))
        for text, command in (("Move up", lambda: self.move(-1)), ("Move down", lambda: self.move(1)),
                              ("Remove", self.remove), ("Clear", self.clear), ("Add text...", self.add_text)):
            ttk.Button(side, text=text, command=command).pack(fill="x", pady=1)
        self.gauge = ttk.Progressbar(box, maximum=MAX_BYTES)
        self.gauge.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(pad, 2))
        self.total = tk.Label(box, anchor="w")
        self.total.grid(row=2, column=0, columnspan=2, sticky="ew")
        row = ttk.Frame(box)
        row.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(pad, 0))
        self.send_mix_button = ttk.Button(row, text="Send mix", style="Big.TButton", command=self.send_mix)
        self.send_mix_button.pack(side="left")
        self.save_button = ttk.Button(row, text="Save mix...", command=self.save)
        self.save_button.pack(side="left", padx=pad)
        self.preview_button = ttk.Button(row, text="Preview mix", command=self.preview_mix)
        self.preview_button.pack(side="left")
        self.pace = ttk.Combobox(row, values=list(PACES), state="readonly", width=12)
        self.pace.set("Normal")
        self.pace.pack(side="right")
        self.pace.bind("<<ComboboxSelected>>", lambda _: self.preview_mix() if self.mix else None)
        ttk.Label(row, text="Speed").pack(side="right", padx=pad)

        self.status = ttk.Label(self, relief="sunken", padding=(pad, 3),
                                text="Everything you send replaces what is on the badge.")
        self.status.grid(row=1, column=0, columnspan=2, sticky="ew")

    # ---- library ----

    def fill_library(self, choose=None):
        self.shades = self.profile().max_bytes > led_badge.ORIGINAL_MAX_BYTES
        opened = {self.tree.item(group, "text") for group in self.groups() if self.tree.item(group, "open")}
        self.tree.delete(*self.tree.get_children())
        self.titles, self.unmeasured = {}, []

        def add(parent, groups):
            for title, entries in groups:
                if not entries:
                    continue
                group = self.tree.insert(parent, "end", text=title, open=title in opened or not opened)
                if isinstance(entries[0], tuple):
                    add(group, entries)
                    continue
                for path in entries:
                    about = about_file(path)
                    self.titles[path] = about.get("title", path.stem)
                    self.tree.insert(group, "end", iid=str(path), text=self.titles[path])
                    if "bytes" in about and "seconds" in about:
                        self.show_size(path, about["seconds"], about["bytes"])
                    else:
                        self.unmeasured.append(path)
        add("", library(self.shades))
        self.after_idle(self.measure)
        if choose is None or not self.tree.exists(str(choose)):
            choose = next(iter(self.titles), None)
        if choose is not None:
            self.tree.selection_set(str(choose))
            self.tree.see(str(choose))

    def groups(self, parent=""):
        for item in self.tree.get_children(parent):
            if self.tree.get_children(item):
                yield item
                yield from self.groups(item)

    def show_size(self, path, seconds, size):
        self.tree.item(str(path), values=(f"{seconds:.0f} s" if seconds else "", f"{size / 1000:.0f}" if size >= 9500
                                          else f"{size / 1000:.1f}"))

    def measure(self):
        """Fill in the size of one file at a time, so that the window opens right away."""
        if not self.unmeasured:
            return
        path = self.unmeasured.pop(0)
        try:
            clips = [clip for _, _, clip in self.load(path)]
            self.show_size(path, seconds_of(clips, self.profile()), size_of(clips))
        except BadgeError:
            self.tree.item(str(path), values=("", "?"))
        self.after(20, self.measure)

    def load(self, path):
        """[(name, Message, clip)] for a file."""
        messages = led_badge.load_messages(path)
        if not messages:
            raise BadgeError(f"There are no messages in {path.name}.")
        return [self.item(m) for m in messages]

    def item(self, message):
        try:
            if message.fps:
                bitmap, columns, speed = led_badge.render_fps(message, self.renderer)
                clip = bitmap, columns, "shades", speed
            elif message.shades:
                bitmap, columns, speed = led_badge.render_shades(message.image)
                clip = bitmap, columns, "shades", message.speed or speed
            else:
                clip = led_badge.render(message, self.renderer)
            if clip[2] not in (*MODES, "shades") or type(clip[3]) is not int \
                    or not 1 <= clip[3] <= (len(led_badge.SHADE_MS) if clip[2] == "shades" else 8):
                raise BadgeError(f"Unknown mode or speed: {clip[2]}, {clip[3]}")
        except SystemExit as e:  # raised by lednamebadge for unusable pictures
            raise BadgeError(str(e)) from e
        if not message.image:
            return f'"{message.text}"', message, clip
        stem = Path(message.image).stem
        titles = (title for path, title in self.titles.items() if path.stem == stem) if message.shades else ()
        return next(iter(titles), stem), message, clip

    def pick(self):
        chosen = self.tree.selection()
        path = Path(chosen[0]) if chosen else None
        self.selected = []
        if path and path.suffix == ".toml":
            try:
                self.selected = self.load(path)
                name = path.relative_to(BASE).as_posix()
                about = about_file(path).get("about") or ", ".join(n for n, _, _ in self.selected)
                if len(self.selected) > 1 and self.profile().max_bytes <= led_badge.ORIGINAL_MAX_BYTES:
                    about += "\nSeveral messages: press the badge's small button until you see M1-8 to loop them."
                self.caption.configure(text=about)
            except BadgeError as e:
                self.caption.configure(text=str(e))
        else:
            self.caption.configure(text="")
        self.send_button.configure(text="Send this one" if self.selected else "Send")
        self.play(self.selected, "library")
        self.update_buttons()

    def play(self, items, fps_for=None):
        self.playing = list(items)
        self.repaint()
        self.roll()
        self.fps_for = fps_for
        self.show_fps()

    def roll(self):
        """Start the preview."""
        self.preview.play([clip for _, _, clip in self.playing], self.profile())

    def change_badge(self):
        self.refresh_mix(self.chosen())
        if self.shades != (self.profile().max_bytes > led_badge.ORIGINAL_MAX_BYTES):  # other files fit this badge
            chosen, fps_for = self.tree.selection(), self.fps_for
            self.fill_library(Path(chosen[0]) if chosen and chosen[0] in map(str, self.titles) else None)
            if type(fps_for) is int:
                self.fps_for = fps_for
        self.play(self.playing, self.fps_for)

    # ---- pictures per second ----

    def rate_of(self, item):
        _, message, clip = item
        return message.fps or frame_rate(clip, self.profile())

    def show_fps(self, keep=False):
        """Show the rate and length of what the preview plays. With keep, leave the number as it is being typed."""
        if self.fps_job:
            self.after_cancel(self.fps_job)
            self.fps_job = None
        moving = [item for item in self.playing if self.rate_of(item)]
        rates = {self.rate_of(item) for item in moving}
        usable = bool(moving) and self.fps_for is not None and self.profile().max_bytes > led_badge.ORIGINAL_MAX_BYTES
        if not keep:
            self.fps.state(["!disabled"])
            self.fps.set(f"{rates.pop():g}" if len(rates) == 1 else "")
        self.fps.state(["!disabled" if usable else "disabled"])
        self.fps_reset.state(["!disabled" if usable else "disabled"])
        seconds = seconds_of([clip for _, _, clip in moving], self.profile())
        self.fps_note.configure(text=f"{seconds:.1f} seconds, {size_of([c for _, _, c in self.playing]) / 1000:.1f} KB"
                                if moving else "Only for animations" if self.playing else "")

    def fps_changed(self):
        """Wait until the number is typed in full."""
        if self.fps_job:
            self.after_cancel(self.fps_job)
        self.fps_job = self.after(500, self.set_fps)

    def set_fps(self):
        if self.fps_job:
            self.after_cancel(self.fps_job)
            self.fps_job = None
        typed = self.fps.get().strip().replace(",", ".")
        if not typed or self.fps_for is None:
            return
        try:
            fps = float(typed)
        except ValueError:
            fps = 0
        if not led_badge.MIN_FPS <= fps <= led_badge.MAX_FPS:
            self.say(f"Pictures per second have to be a number from {led_badge.MIN_FPS} to {led_badge.MAX_FPS}.", bad=True)
            return
        if all(self.rate_of(item) == fps for item in self.playing if self.rate_of(item)):
            return
        self.use_fps(fps)

    def reset_fps(self):
        if self.fps_for == "library":
            self.pick()
        else:
            self.use_fps(0)

    def use_fps(self, fps):
        try:
            items = [self.item(dataclasses.replace(item[1], fps=fps)) if self.rate_of(item) else item
                     for item in (self.selected if self.fps_for == "library" else [self.mix[self.fps_for]])]
        except BadgeError as e:
            self.say(str(e), bad=True)
            return
        if self.fps_for == "library":
            self.selected = items
        else:
            self.mix[self.fps_for] = items[0]
            self.refresh_mix(self.fps_for)
            items = [self.paced_mix()[self.fps_for]]
        self.playing = items
        self.roll()
        self.show_fps(keep=bool(fps))
        self.say(f"Set to {fps:g} pictures per second." if fps else "Back to the original speed.")

    def repaint(self):
        self.preview.paint(self.color.get())

    # ---- your own animations ----

    def draw(self):
        """Run the scripts in animations/ and show what they made."""
        import make_animations

        self.work("Drawing the animations in animations/...", lambda: make_animations.make_all(BASE), self.drawn)

    def drawn(self):
        chosen = self.tree.selection()
        # the mix can point at pictures that were just drawn again
        self.mix = [self.item(m) for _, m, _ in self.mix]
        self.fill_library(Path(chosen[0]) if chosen and chosen[0] in map(str, self.titles) else None)
        self.refresh_mix()

    # ---- mix ----

    def paced_mix(self):
        """The mix with the chosen speed: every sign goes the same number of steps faster or slower."""
        step = PACES[self.pace.get()]
        if not step:
            return self.mix
        items = []
        for name, message, (bitmap, columns, mode, speed) in self.mix:
            if message.fps:  # chosen exactly, so it stays
                items.append((name, message, (bitmap, columns, mode, speed)))
                continue
            speed = max(1, min(len(led_badge.SHADE_MS) if mode == "shades" else 8, speed + step))
            items.append((name, dataclasses.replace(message, speed=speed), (bitmap, columns, mode, speed)))
        return items

    def add_items(self, items):
        if len(self.mix) + len(items) > MAX_MESSAGES:
            self.say(f"The badge holds at most {MAX_MESSAGES} messages.", bad=True)
            return
        self.mix += items
        self.refresh_mix(len(self.mix) - 1)

    def add_selected(self):
        if self.selected:
            self.add_items(self.selected)

    def add_text(self):
        TextDialog(self)

    def profile(self):
        return led_badge.BADGES[BADGES[self.badge.get()]]

    def limit(self):
        return self.profile().max_bytes

    def refresh_mix(self, select=None):
        self.mix_list.delete(0, "end")
        for number, (name, message, clip) in enumerate(self.mix, 1):
            rate = f"{message.fps:g} per second, " if message.fps else ""
            self.mix_list.insert("end", f" {number}.  {name}   ({rate}{clip[1] * HEIGHT / 1000:.1f} KB)")
        if select is not None and self.mix:
            select = max(0, min(select, len(self.mix) - 1))
            self.mix_list.selection_set(select)
            self.mix_list.see(select)
        size = size_of([clip for _, _, clip in self.mix]) if self.mix else 0
        limit = self.limit()
        self.gauge.configure(maximum=limit, value=min(size, limit))
        over = size > limit
        note = f"Too big by {(size - limit) / 1000:.1f} KB. Remove something." if over else f"{(limit - size) / 1000:.1f} KB free"
        self.total.configure(text=f"{size / 1000:.1f} of {limit / 1000:.0f} KB. {note}", fg="#c00000" if over else "black")
        self.update_buttons()

    def update_buttons(self):
        def state(button, on):
            button.state(["!disabled" if on else "disabled"])
        fits = bool(self.mix) and size_of([clip for _, _, clip in self.mix]) <= self.limit()
        state(self.send_button, self.selected and not self.busy)
        state(self.add_button, self.selected)
        state(self.send_mix_button, fits and not self.busy)
        state(self.save_button, fits)
        state(self.preview_button, self.mix)

    def chosen(self):
        picked = self.mix_list.curselection()
        return picked[0] if picked else None

    def move(self, by):
        n = self.chosen()
        if n is not None and 0 <= n + by < len(self.mix):
            self.mix[n], self.mix[n + by] = self.mix[n + by], self.mix[n]
            self.refresh_mix(n + by)
            self.follow_mix()

    def remove(self):
        n = self.chosen()
        if n is not None:
            del self.mix[n]
            self.refresh_mix(n)
            self.follow_mix()

    def clear(self):
        self.mix = []
        self.pace.set("Normal")
        self.refresh_mix()
        self.follow_mix()

    def follow_mix(self):
        """After the mix changed: the pictures per second belong to the item that is chosen now, if any."""
        if type(self.fps_for) is int:
            if self.mix:
                self.preview_mix_item()
            else:
                self.play([])

    def preview_mix_item(self):
        n = self.chosen()
        if n is not None:
            self.caption.configure(text=f"From your mix: {self.mix[n][0]}")
            self.play([self.paced_mix()[n]], n)

    def preview_mix(self):
        self.caption.configure(text="Your whole mix, as the badge loops it")
        self.play(self.paced_mix())

    def save(self):
        folder = BASE / "mixes"
        folder.mkdir(exist_ok=True)
        name = filedialog.asksaveasfilename(parent=self, title="Save mix", initialdir=folder, initialfile="my-mix.toml",
                                            defaultextension=".toml", filetypes=[("Badge mix", "*.toml")])
        if name:
            self.save_to(Path(name))

    def save_to(self, path):
        try:
            save_mix(path, [m for _, m, _ in self.paced_mix()])
        except OSError as e:
            self.say(f"Could not save: {e}", bad=True)
            return
        self.fill_library(path if path.parent == BASE / "mixes" else None)
        self.say(f"Saved {path.name}.")

    # ---- badge ----

    def send_selected(self):
        self.send([m for _, m, _ in self.selected])

    def send_mix(self):
        self.send([m for _, m, _ in self.paced_mix()])

    def send(self, messages):
        badge = self.profile()
        try:
            payload = led_badge.build_payload(messages, split=badge.split, speeds_for=badge,
                                              max_bytes=self.limit())
        except BadgeError as e:
            self.say(str(e), bad=True)
            return
        via = self.via.get()
        self.work("Sending... keep the badge plugged in or in Bluetooth mode.",
                  lambda: transmit(payload, via))

    def find(self):
        self.work("Looking for the badge...", look_for_badge)

    def work(self, text, job, after=None):
        """Do something in the background and say how it went. after() runs in the window when it worked."""
        if self.busy:
            return
        self.busy = True
        self.update_buttons()
        self.say(text)

        def run():
            try:
                self.results.put((job(), False, after))
            except Exception as e:
                self.results.put((str(e) or type(e).__name__, True, None))
        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        try:
            text, bad, after = self.results.get_nowait()
        except queue.Empty:
            pass
        else:
            self.busy = False
            self.update_buttons()
            if after:
                after()
            self.say(text, bad)
        self.after(100, self.poll)

    def say(self, text, bad=False):
        self.status.configure(text=text, foreground="#c00000" if bad else "black")


class TextDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Add text")
        self.transient(app)
        self.resizable(False, False)
        body = ttk.Frame(self, padding=12)
        body.pack()
        self.text = ttk.Entry(body, width=40)
        self.text.grid(row=0, column=0, columnspan=4, sticky="ew")
        ttk.Label(body, text="Icons: :HEART2: :heart: :happy: :bicycle:").grid(row=1, column=0, columnspan=4, sticky="w",
                                                                                pady=(2, 8))
        ttk.Label(body, text="Effect").grid(row=2, column=0, sticky="w")
        self.mode = ttk.Combobox(body, values=[m for m in MODES if m != "animation"], state="readonly", width=10)
        self.mode.set("left")
        self.mode.grid(row=2, column=1, sticky="w")
        ttk.Label(body, text="Speed (1-8)").grid(row=2, column=2, sticky="e", padx=6)
        self.speed = ttk.Combobox(body, values=list(range(1, 9)), state="readonly", width=4)
        self.speed.set(4)
        self.speed.grid(row=2, column=3, sticky="w")
        self.blink = tk.BooleanVar(self)
        self.border = tk.BooleanVar(self)
        ttk.Checkbutton(body, text="Blink", variable=self.blink).grid(row=3, column=0, columnspan=2, sticky="w", pady=6)
        ttk.Checkbutton(body, text="Moving border", variable=self.border).grid(row=3, column=2, columnspan=2, sticky="w")
        ttk.Button(body, text="Add to mix", command=self.add).grid(row=4, column=0, columnspan=4, sticky="ew")
        self.bind("<Return>", lambda _: self.add())
        self.bind("<Escape>", lambda _: self.destroy())
        self.text.focus_set()

    def add(self):
        message = Message(text=self.text.get().strip(), mode=self.mode.get(), speed=int(self.speed.get()),
                          blink=self.blink.get(), border=self.border.get())
        try:
            item = self.app.item(message)
        except BadgeError as e:
            messagebox.showerror("Add text", str(e), parent=self)
            return
        self.app.add_items([item])
        self.app.preview_mix_item()
        self.destroy()


def main():
    if sys.argv[1:2] == ["--check"]:  # used by build_exe.py: can the finished program draw, and reach USB and Bluetooth?
        import make_animations

        drew = make_animations.make_all(BASE) if (BASE / "animations").is_dir() else ""
        Path(sys.argv[2]).write_text(f"{look_for_badge()} {drew}", encoding="utf-8")
        return
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # sharp text on high-resolution screens
    App().mainloop()


if __name__ == "__main__":
    main()
