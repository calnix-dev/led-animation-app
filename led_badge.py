"""Write messages to a 44x11 LED name badge (the "LSLED" / Badge Magic type) over USB or Bluetooth.

    python led_badge.py "Hello"                      one message
    python led_badge.py "Hello" "I :HEART2: Python"  several messages (up to 8)
    python led_badge.py --file messages.toml         messages with individual settings
    python led_badge.py --file messages.toml --dry-run   preview only, sends nothing
    python led_badge.py --scan                       list badges in range

A badge plugged in over USB is used directly, no button needed. Otherwise put it in Bluetooth
mode first. An upload replaces everything stored on the badge.

Protocol: https://github.com/fossasia/badgemagic-firmware/blob/master/BadgeBLE.md
Fonts, icons, images and the header come from lednamebadge.py, an unmodified copy of
https://github.com/fossasia/led-name-badge-ls32 (GPL-2.0, see LICENSE).
"""
import argparse
import asyncio
import math
import re
import sys
import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from lednamebadge import LedNameBadge, SimpleTextAndIcons

SERVICE = "0000fee0-0000-1000-8000-00805f9b34fb"
CHARACTERISTIC = "0000fee1-0000-1000-8000-00805f9b34fb"
CHUNK = 16
USB_ID = (0x0416, 0x5020)
USB_CHUNK = 64
# lednamebadge.py allows 8192 bytes for the original firmware and warns that more damages the display. Three badges
# of different makes played 8000 bytes, an animation of 120 pictures.
MAX_BYTES = 8000
ORIGINAL_MAX_BYTES = 8192
# Nick's firmware keeps messages in 32 KB, less 512 bytes for its settings. Its USB serial number starts with this.
NICK_MAX_BYTES = 32256
NICK_SERIAL = "BM1144"  # goes on with "-C" on badges with USB-C
# Calnix's firmware is based on it. It has shades since v1.5, and since v2.0 256 KB for messages and two more speeds.
CALNIX_MAX_BYTES = 262144
SHADES_VERSION = (1, 5)
BIG_VERSION = (2, 0)
# Milliseconds per frame of animations with shades, at speeds 1 to 10
SHADE_MS = (500, 250, 167, 125, 100, 67, 50, 33, 25, 1000 / 60)
SHADE_FPS = (2, 4, 6, 8, 10, 15, 20, 30, 40, 60)
SHADE_FRAME = 3 * 6 * 11  # bytes: 3 bitmaps of 48 x 11
MIN_FPS, MAX_FPS = 0.5, 60
# How bright its 8 shades look, 0 to 1, for previews. It lights them for this many 15ths of the time.
SHADE_LOOKS = tuple((level / 15) ** (1 / 2.2) for level in (0, 1, 2, 3, 5, 8, 11, 15))
MAX_MESSAGES = 8
MODES = ("left", "right", "up", "down", "fixed", "animation", "snow", "picture", "laser")


class BadgeError(Exception):
    """A problem to show to the user without a traceback."""


@dataclass(frozen=True)
class Badge:
    max_bytes: int = MAX_BYTES
    split: int = 0  # most frames it plays per message, 0 if it plays them all
    speeds: tuple = (1, 2, 3, 4, 5, 6, 7, 8)  # what to send for speeds 1 to 8 of an animation


# Speeds 1 to 8 of an animation were timed by hand. By its source, Calnix's firmware shows 1.0, 1.1, 1.3, 1.6, 2.0, 2.7,
# 4.0 and 8.0 pictures a second for them, so the nearest are sent.
CALNIX = Badge(max_bytes=CALNIX_MAX_BYTES, speeds=(2, 3, 5, 6, 6, 7, 8, 8))
BADGES = {"calnix": CALNIX, "original": Badge()}  # by firmware, any color


@dataclass
class Message:
    text: str = ""
    image: str = ""
    mode: str = ""  # default: "left", or "animation" for animated images
    speed: int = 0  # 1 (slow) to 8 (fast), or 10 with shades; default: 4, or the timing of an animated image
    blink: bool = False
    border: bool = False
    shades: bool = False  # an animated image in 8 shades, black to white, evenly spaced to the eye
    fps: float = 0  # pictures a second of an animated image, 0.5 to 60, instead of a speed. Needs Calnix's firmware


def load_messages(path: Path) -> list[Message]:
    try:
        entries = tomllib.loads(path.read_text(encoding="utf-8")).get("message", [])
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise BadgeError(f"Cannot read {path}: {e}") from e
    messages = []
    for number, entry in enumerate(entries, 1):
        try:
            message = Message(**entry)
        except TypeError as e:
            raise BadgeError(f"{path}, message {number}: unknown setting ({e})") from e
        if message.image:
            message.image = str(path.parent / message.image)
        messages.append(message)
    return messages


def render(message: Message, renderer: SimpleTextAndIcons):
    """Return (bitmap bytes, width in 8-pixel columns, mode name, speed)."""
    if bool(message.text) == bool(message.image):
        raise BadgeError("Each message needs either text or an image.")
    if message.image:
        if not Path(message.image).is_file():
            raise BadgeError(f"No such image: {message.image}")
        animation = renderer.animation(message.image)
        if animation:
            bitmap, columns, speed = animation
            return bitmap, columns, message.mode or "animation", message.speed or speed
        bitmap, columns = renderer.bitmap_img(message.image)
    else:
        bitmap, columns = renderer.bitmap_text(message.text)
    if not columns:
        raise BadgeError(f"Nothing to show for {message.text!r}.")
    return bitmap, columns, message.mode or "left", message.speed or 4


def render_shades(path: str):
    """Return (bitmap bytes, width in 8-pixel columns, speed). A frame is three bitmaps, one for each bit of the shades."""
    from PIL import Image, ImageSequence

    bitmap, duration = bytearray(), 0
    planes = [[(round(grey * 7 / 255) >> bit & 1) * 255 for grey in range(256)] for bit in range(3)]
    try:
        image = Image.open(path)
    except OSError as e:
        raise BadgeError(f"Cannot read {path}: {e}") from e
    with image:
        if image.size != (44, 11):
            raise BadgeError(f"{path}: pictures with shades have to be 44x11, not {image.width}x{image.height}.")
        for frame in ImageSequence.Iterator(image):
            duration += frame.info.get("duration", 0)
            grey = frame.convert("L").crop((0, 0, 48, 11))  # filled up with black
            for plane in planes:
                rows = grey.point(plane, "1").tobytes()
                for column in range(6):
                    bitmap += rows[column::6]
        frames = getattr(image, "n_frames", 1)
    pace = duration / frames
    return bytes(bitmap), len(bitmap) // 11, min(range(len(SHADE_MS)), key=lambda i: abs(SHADE_MS[i] - pace)) + 1


def render_fps(message: Message, renderer: SimpleTextAndIcons):
    """Return (bitmap bytes, width in 8-pixel columns, speed) of an animation with its own number of pictures a second.

    The badge only has the rates in SHADE_FPS, for animations with shades. So one without them is stored as if it had,
    and pictures are repeated at a faster rate: 12 a second are 60 with each shown 5 times. If none fits exactly, some
    pictures are shown once more than others, and the average is right.
    """
    fps = message.fps
    if type(fps) not in (int, float) or not MIN_FPS <= fps <= MAX_FPS:
        raise BadgeError(f"Pictures per second have to be {MIN_FPS} to {MAX_FPS}, not {fps!r}.")
    if message.shades:
        bitmap = render_shades(message.image)[0]
        frames = [bitmap[i:i + SHADE_FRAME] for i in range(0, len(bitmap), SHADE_FRAME)]
    else:
        bitmap, _, mode, _ = render(message, renderer)
        if mode != "animation" or not message.image or renderer.frame_width != 48:
            raise BadgeError("Pictures per second can only be set for animations. Use the speed for text and stills.")
        bitmap, size = bytes(bitmap), SHADE_FRAME // 3
        frames = [bitmap[i:i + size] * 3 for i in range(0, len(bitmap), size)]  # lit is the brightest shade
    fits = [rate for rate in SHADE_FPS if rate >= fps and abs(rate / fps - round(rate / fps)) < 1e-6]
    close = [rate for rate in SHADE_FPS if rate >= 5 * fps]  # off by a tenth of a picture at most
    # The best first. The further down, the less evenly the pictures are shown, but the less space it takes.
    for rate in fits + close + [rate for rate in reversed(SHADE_FPS) if rate >= fps]:
        ends = [math.floor((n + 1) * rate / fps + 0.5) for n in range(len(frames))]
        if ends[-1] * SHADE_FRAME + 64 <= CALNIX_MAX_BYTES:
            break
    else:
        raise BadgeError(f"Too long for the badge at {fps:g} pictures a second.")
    data = b"".join(frame * (end - start) for frame, start, end in zip(frames, [0] + ends, ends))
    return data, len(data) // 11, SHADE_FPS.index(rate) + 1


def shades_of(bitmap: bytes) -> list[list[bytes]]:
    """The frames in a bitmap from render_shades() as rows of shades, 0 to 7, put together like the badge does it."""
    frames = []
    for start in range(0, len(bitmap), SHADE_FRAME):
        if start and bitmap[start:start + SHADE_FRAME] == bitmap[start - SHADE_FRAME:start]:
            frames.append(frames[-1])
            continue
        planes = [[int.from_bytes(bitmap[start + (bit * 6 + c) * 11 + y] for c in range(6)) for y in range(11)]
                  for bit in range(3)]
        frames.append([bytes(sum((planes[bit][y] >> (47 - x) & 1) << bit for bit in range(3)) for x in range(44))
                       for y in range(11)])
    return frames


def build_payload(messages: list[Message], brightness: int = 100, now: datetime | None = None,
                  preview: bool = False, frame_width: int = 48, split: int = 0,
                  speeds_for: Badge = BADGES["original"], max_bytes: int = MAX_BYTES) -> bytes:
    """With split, animations are cut into messages of at most that many frames.

    Their speeds are translated to those of the badge speeds_for.
    """
    if not 1 <= len(messages) <= MAX_MESSAGES:
        raise BadgeError(f"The badge holds 1 to {MAX_MESSAGES} messages, got {len(messages)}.")
    renderer = SimpleTextAndIcons(frame_width)
    renderer.max_byte_columns = max(renderer.max_byte_columns, (max_bytes - 64) // 11)
    bitmaps, lengths, modes, speeds, blinks, borders = bytearray(), [], [], [], [], []
    if split < 0 or split * frame_width % 8:
        raise BadgeError(f"Cannot split into pieces of {split} frames that are {frame_width} pixels wide.")
    shaded = 0
    for number, message in enumerate(messages, 1):
        with_shades = message.shades or bool(message.fps)  # how it's stored
        if with_shades:
            if split or max_bytes <= ORIGINAL_MAX_BYTES:
                raise BadgeError("This badge cannot show shades. They need one with Calnix's firmware." if message.shades
                                 else "Setting the pictures per second needs a badge with Calnix's firmware.")
            shaded |= 1 << number - 1
            mode = "animation"
            if message.fps:
                bitmap, columns, speed = render_fps(message, renderer)
            else:
                bitmap, columns, speed = render_shades(message.image)
                speed = message.speed or speed
        else:
            bitmap, columns, mode, speed = render(message, renderer)
        if mode not in MODES:
            raise BadgeError(f"Message {number}: unknown mode {mode!r}. Use one of: {', '.join(MODES)}.")
        fastest = len(SHADE_MS) if with_shades else 8
        if type(speed) is not int or not 1 <= speed <= fastest:
            raise BadgeError(f"Message {number}: speed must be 1 to {fastest}, got {speed!r}.")
        if mode == "animation" and not with_shades:
            speed = speeds_for.speeds[speed - 1]
        bitmaps += bytes(bitmap)
        piece = split * frame_width // 8 if split and mode == "animation" else columns
        for start in range(0, columns, piece):
            lengths.append(min(piece, columns - start))
            modes.append(MODES.index(mode))
            speeds.append(speed)
            blinks.append(message.blink)
            borders.append(message.border)
        if preview:
            print(f"\nMessage {number}: {mode}, speed {speed}, {columns * 8} pixels wide")
            if with_shades:
                frames = shades_of(bitmap)
                for n in range(0, len(frames), max(1, len(frames) // 8)):
                    print(f"Picture {n + 1} of {len(frames)}")
                    print("\n".join("".join(" .:-=+*#"[shade] for shade in row) for row in frames[n]))
            else:
                print(SimpleTextAndIcons.preview((bitmap, columns), frame_width if mode == "animation" else 88))

    if len(lengths) > MAX_MESSAGES:
        raise BadgeError(f"Too many animations for this badge: split into pieces of {split} frames they make "
                         f"{len(lengths)} messages, and it holds {MAX_MESSAGES}.")
    size = 64 + len(bitmaps)
    if size > max_bytes:
        raise BadgeError(f"Too much data for the badge: {size} bytes, the limit is {max_bytes}.")
    # header() refuses lengths beyond 8192 bytes and speeds beyond 8, so they are filled in afterwards.
    header = LedNameBadge.header([1] * len(lengths), [min(s, 8) for s in speeds], modes, blinks, borders, brightness,
                                 now or datetime.now())
    for number, (length, speed, mode) in enumerate(zip(lengths, speeds, modes)):
        header[16 + 2 * number:18 + 2 * number] = length.to_bytes(2, "big")
        if speed > 8:
            header[8 + number] = speed - 1 << 4 | mode
    if shaded:
        header[44:48] = b"TL\0" + bytes([shaded])
    payload = bytes(header) + bytes(bitmaps)
    return payload + bytes(-len(payload) % CHUNK)


def has_shades(payload: bytes) -> bool:
    return payload[44:46] == b"TL" and payload[47] != 0


def calnix_version(serial: str | None) -> tuple | None:
    """The version of Calnix's firmware, from the USB serial number. None for other firmware."""
    # Windows sometimes reports it in capitals, with underscores for spaces
    found = re.match(r"BM1144(?:-C)?[ _]fw:[ _]calnix-v(\d+)\.(\d+)", serial or "", re.IGNORECASE)
    return tuple(map(int, found.groups())) if found else None


def needs_big(payload: bytes) -> bool:
    """Whether this needs the storage or the speeds that came with v2.0."""
    return len(payload) > NICK_MAX_BYTES or has_shades(payload) and any(mode >> 4 > 7 for mode in payload[8:16])


def shows_shades(serial: str | None) -> bool:
    return (calnix_version(serial) or (0, 0)) >= SHADES_VERSION


def find_usb_badges() -> list[dict]:
    import hid

    return hid.enumerate(*USB_ID)


def send_usb(payload: bytes, badges: list[dict]) -> None:
    """Send to the badge that is plugged in."""
    if len(badges) > 1:
        raise BadgeError("Several badges are plugged in. Connect only the one to write to.")
    if not badges:
        raise BadgeError("No badge found over USB. Check the cable, some only carry power.")
    check_usb(payload, badges[0])
    write_usb(payload, badges[0])


def check_usb(payload: bytes, badge: dict) -> None:
    """Refuse what the firmware on this badge cannot show."""
    serial = badge["serial_number"]
    if len(payload) > ORIGINAL_MAX_BYTES and not (serial or "").startswith(NICK_SERIAL):
        raise BadgeError("This is too big for the badge that is plugged in: it does not run Nick's firmware.")
    if has_shades(payload) and not shows_shades(serial):
        raise BadgeError("Shades need Calnix's firmware v1.5 or newer on the badge.")
    if needs_big(payload) and (calnix_version(serial) or (0, 0)) < BIG_VERSION:
        raise BadgeError("This is too long or too fast for the firmware on this badge. It needs Calnix's v2.0 or newer.")


def write_usb(payload: bytes, badge: dict) -> None:
    """Write to one badge. It starts playing after the last piece."""
    import hid

    payload += bytes(-len(payload) % USB_CHUNK)
    chunks = [payload[i:i + USB_CHUNK] for i in range(0, len(payload), USB_CHUNK)]
    device = hid.device()
    try:
        device.open_path(badge["path"])
    except OSError as e:
        raise BadgeError(f"Cannot open the badge over USB: {e}") from e
    try:
        for number, chunk in enumerate(chunks, 1):
            # The leading zero is the HID report number, it is not part of the data.
            if device.write(b"\0" + chunk) != USB_CHUNK + 1:
                raise BadgeError(f"USB upload stopped at piece {number} of {len(chunks)}: {device.error()}")
    finally:
        device.close()
    print(f"Sent {len(payload)} bytes in {len(chunks)} pieces over USB.")


async def find_badges(seconds: float = 8):
    """Return [(device, signal strength)] for every badge in range, strongest first."""
    from bleak import BleakScanner

    found = await BleakScanner.discover(timeout=seconds, return_adv=True)
    badges = [(device, adv.rssi) for device, adv in found.values()
              if SERVICE in (u.lower() for u in adv.service_uuids)]
    return sorted(badges, key=lambda b: -b[1])


async def send(payload: bytes, address: str | None) -> None:
    from bleak import BleakClient

    if has_shades(payload):
        raise BadgeError("Animations with shades or their own pictures per second can only be sent over USB.")
    if len(payload) > ORIGINAL_MAX_BYTES:
        raise BadgeError("Uploads this big only work over USB, to a badge with Nick's firmware.")
    print("Looking for the badge...")
    badges = await find_badges()
    if address:
        badges = [b for b in badges if b[0].address.lower() == address.lower()]
    if not badges:
        raise BadgeError("Badge not found. Put it in Bluetooth mode, close the phone app and try again.")
    if len(badges) > 1:
        listing = "\n".join(f"  {d.address}  {d.name}  {rssi} dBm" for d, rssi in badges)
        raise BadgeError(f"Several badges in range, choose one with --address:\n{listing}")

    device = badges[0][0]
    chunks = [payload[i:i + CHUNK] for i in range(0, len(payload), CHUNK)]
    print(f"Connecting to {device.name} ({device.address})...")
    async with BleakClient(device, timeout=20) as client:
        characteristic = client.services.get_characteristic(CHARACTERISTIC)
        if characteristic is None:
            raise BadgeError("This device does not have the expected badge characteristic. Nothing was sent.")
        # Wait for the badge to acknowledge each piece when it can, so none get lost.
        acknowledged = "write" in characteristic.properties
        for number, chunk in enumerate(chunks, 1):
            try:
                await client.write_gatt_char(characteristic, chunk, response=acknowledged)
            except Exception as e:
                raise BadgeError(f"Upload stopped at piece {number} of {len(chunks)}: {e}") from e
            if not acknowledged:
                await asyncio.sleep(0.05)
    print(f"Sent {len(payload)} bytes in {len(chunks)} pieces"
          f"{', all acknowledged by the badge' if acknowledged else ''}.")


async def scan() -> None:
    for badge in find_usb_badges():
        print(f"USB  {badge['product_string']}")
    print("Looking for Bluetooth badges...")
    badges = await find_badges()
    for device, rssi in badges:
        print(f"{device.address}  {device.name}  {rssi} dBm")
    if not badges:
        print("None found over Bluetooth. Is the badge in Bluetooth mode?")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("text", nargs="*", help="messages; icons are written like :HEART2: or :happy:")
    parser.add_argument("--file", type=Path, help="read the messages from a TOML file instead")
    parser.add_argument("--mode", choices=MODES, default="left", help="for messages given as text (default: left)")
    parser.add_argument("--speed", type=int, choices=range(1, 9),
                        help="1 (slow) to 8 (fast); default: 4 for text, or what the file says")
    parser.add_argument("--fps", type=float, metavar="N",
                        help=f"pictures per second for the animations in the file, {MIN_FPS} to {MAX_FPS} (needs Calnix's"
                             " firmware and USB)")
    parser.add_argument("--blink", action="store_true", help="for messages given as text")
    parser.add_argument("--border", action="store_true", help="animated border, for messages given as text")
    parser.add_argument("--brightness", type=int, choices=(25, 50, 75, 100), default=100)
    parser.add_argument("--via", choices=("auto", "usb", "bluetooth"), default="auto",
                        help="auto (default) uses USB if the badge is plugged in, otherwise Bluetooth")
    parser.add_argument("--address", help="Bluetooth address, if several badges are in range")
    parser.add_argument("--frame-width", type=int, choices=(44, 48), default=48,
                        help="try 44 if animations drift sideways (default: 48)")
    parser.add_argument("--badge", choices=BADGES, default="calnix",
                        help="the firmware on the badge. The original one holds less, has other speeds and no shades"
                             " (default: calnix)")
    parser.add_argument("--max-bytes", type=int,
                        help="to test how much a badge holds, at most 8192, or 262144 with Calnix's firmware")
    parser.add_argument("--split", type=int, default=0, metavar="FRAMES",
                        help="cut animations into messages of this many frames, for badges that stop early (try 15)")
    parser.add_argument("--dry-run", action="store_true", help="show a preview, send nothing")
    parser.add_argument("--scan", action="store_true", help="list badges in range")
    args = parser.parse_args()

    if args.scan:
        asyncio.run(scan())
        return
    if bool(args.text) == bool(args.file):
        parser.error("give either messages or --file")
    if args.fps is not None and (args.speed or not args.file or not MIN_FPS <= args.fps <= MAX_FPS):
        parser.error(f"--fps is {MIN_FPS} to {MAX_FPS}, for a --file, and instead of --speed")
    badge = BADGES[args.badge]
    if args.max_bytes is None:
        args.max_bytes = badge.max_bytes
    elif not 0 < args.max_bytes <= max(ORIGINAL_MAX_BYTES, badge.max_bytes):
        parser.error(f"--max-bytes can be at most {max(ORIGINAL_MAX_BYTES, badge.max_bytes)}, more can damage the display")
    if args.file:
        messages = load_messages(args.file)
        if args.speed:
            for message in messages:
                message.speed, message.fps = args.speed, 0
        if args.fps is not None:
            for message in messages:
                message.fps = args.fps
    else:
        messages = [Message(text=t, mode=args.mode, speed=args.speed or 4, blink=args.blink, border=args.border)
                    for t in args.text]

    def build(messages):
        return build_payload(messages, args.brightness, preview=args.dry_run,
                             frame_width=args.frame_width, split=args.split or badge.split,
                             speeds_for=BADGES["original"] if args.speed else badge, max_bytes=args.max_bytes)
    payload = build(messages)
    if args.dry_run:
        print(f"\n{len(payload)} of {args.max_bytes} bytes. Nothing was sent.")
        return
    # An explicit Bluetooth address means Bluetooth, even if a badge is plugged in.
    usb_badges = find_usb_badges() if args.via == "usb" or args.via == "auto" and not args.address else []
    if args.via == "usb" or usb_badges:
        send_usb(payload, usb_badges)
    else:
        asyncio.run(send(payload, args.address))


if __name__ == "__main__":
    try:
        main()
    except BadgeError as error:
        sys.exit(f"Error: {error}")
