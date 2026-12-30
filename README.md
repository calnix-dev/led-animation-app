# LED badge

Write animations for 44×11 LED name badges, preview them, and send them over USB or Bluetooth. Runs on Windows and Linux.
From a phone, a [web page](#from-a-phone-without-a-cable) sends them over Bluetooth, without a cable.

![The program](docs/window.png)

For badges that show up as USB `0416:5020`, also sold for the Badge Magic app:

| Firmware on your badge | What it can show |
|---|---|
| **Calnix's firmware**: See [repository](https://github.com/calnix-dev/Calnixs-led-badge-firmware) | 8 shades for each dot, up to 60 pictures a second, 256 KB |
| **Original firmware**, as bought | dots on or off, up to 15 pictures a second, 8000 bytes |

Two animations are included, each also in a simple version for the original firmware: **40C3** and **AFK**.

> Everything you send replaces what is on the badge. The animations that came with it can't be read back.

## Set up

### Windows

Install [Python](https://www.python.org/downloads/) 3.11 or newer. Then, in this folder:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python badge_gui.py
```

For a program you can double-click, without Python: `.venv\Scripts\python -m pip install pyinstaller`, then
`.venv\Scripts\python build_exe.py`. Keep `LED Badge.exe` in this folder, next to `animations` and `library`.
It only knows the Python modules it uses itself, so scripts that need others have to be drawn with `make_animations.py`.

### Linux

On Debian 12, Ubuntu 24.04 or newer:

```sh
sh install.sh
./badge-gui
```

`install.sh` installs `python3-venv` and `python3-tk` if they are missing, puts the Python packages into `.venv/`, and adds
a udev rule so that the badge works without root. It asks for your password for that. Then plug the badge in again.

On other distributions, install Python 3.11 or newer with venv and tkinter, copy `70-led-badge.rules` to
`/etc/udev/rules.d/`, and use the three commands for Windows with `.venv/bin/python`.

## Send something

1. Plug the badge in. Or, for Bluetooth, turn on its Bluetooth mode, and close the app that came with the badge on your phone.
2. Set **Badge** to the firmware it has.
3. Pick an animation and press **Send this one**.

With the original firmware, unplug the badge afterwards. This program sends animations with
shades only over USB. The [web page for phones](#from-a-phone-without-a-cable) also sends them over Bluetooth.

To combine several, press **Add to mix** for each, or **Add text...**, then **Send mix**. Saved mixes go into `mixes/`.

The same from the command line. On Linux, write `./badge` instead of `python led_badge.py`:

```sh
python led_badge.py "Hello"                                   # text
python led_badge.py "Hello" "I :HEART2: Python"               # several, up to 8
python led_badge.py --file library/shades/40c3.toml           # an animation
python led_badge.py --file library/simple/afk-simple.toml --badge original
python led_badge.py --file library/shades/afk.toml --dry-run  # preview in the terminal, sends nothing
python led_badge.py --help
```

## From a phone, without a cable

**https://calnix.dev/led-animation-app/phone/**

This is a web page, not an app from an app store. It sends animations to the badge over Bluetooth, so you need neither a cable
nor a computer. It has the included animations, and makes new ones from text, pictures and GIFs. The browser has to support Web
Bluetooth:

- **iPhone:** open the page in [Bluefy](https://apps.apple.com/app/id1492822055), a free browser from the App Store. Safari can't use
  Bluetooth.
- **Android:** Chrome should work. We haven't tried it.

1. On the badge, hold the lower button to get to the menu. Go down to **BT-PAIRING** with the lower button, and hold the upper one
   to choose it.
2. Pick an animation, or make one under **Make your own**.
3. Press **Send to badge** and choose the badge in the list. It is called LED Badge Magic or LSLED.

| Firmware on your badge | How long it takes |
|---|---|
| Calnix's v2.4 or newer | seconds: 4 for AFK, about 30 for a long one. It carries on if the connection breaks |
| Calnix's v2.0 to v2.2 | minutes: 5 for AFK, up to 25 |

Pictures and GIFs become animations with shades, which need Calnix's firmware. Text also works without it.

What you make can be kept on the phone. Nothing is sent anywhere but to the badge. Everything is in one file,
[docs/phone/index.html](docs/phone/index.html).

## Write your own animation

Put a Python file into `animations/`. This one lets a ball bounce across the badge:

```python
import math

from drawing import WIDTH, Canvas, scene


@scene("Ball", "A ball that bounces across the badge", seconds=4, fps=60)
def ball():
    def at(t):                                   # t: seconds since the start
        c = Canvas()                             # 44 x 11 dots, all dark
        c.glow(t / 4 * (WIDTH + 10) - 5, 8 - 6 * abs(math.sin(t * math.pi)), 2, 1.0)
        return c
    return at
```

Then press **Draw my animations** in the program, or run `python make_animations.py`. It appears in the list.

- The function's name is the file's name. A `_` at its start is dropped, for names like `_40c3`.
- `ball()` runs once, so prepare slow things there. `at(t)` runs for every picture.
- Brightness goes from 0 to 1 and is rounded to 8 shades, evenly spaced to the eye.
- `fps` can be 2, 4, 6, 8, 10, 15, 20, 30, 40 or 60. The badge holds 1323 pictures: 22 seconds at 60, or 44 at 30.
- For the original firmware, use `shades=False`. Dots are on or off then, 120 pictures fit, and `fps` can be 1.2, 1.3, 2, 2.4,
  2.8, 4.5, 7.5 or 15.

What a `Canvas` can do (`drawing.py` has it all):

| | |
|---|---|
| `c.text("HI", x, y, value)` | small letters, 5 dots high. `middle("HI")` is the `x` that centers them |
| `c.sprite(rows, x, y, value)` | a figure from text rows: `.` is see-through, `#` is lit, `0` to `7` are shades |
| `c.glow(x, y, radius, value)`, `c.spot(x, y, value)` | soft and small points of light, also between dots |
| `c.box(left, top, right, bottom, value)` | a filled area |
| `c.field(function)` | brightness for every dot from a function of `x` and `y` |
| `c.fade(amount)`, `c.mix(other, amount)` | fade out, or cross-fade to another canvas |

`value` can be a number, or in `text`, `sprite` and `box` a function of `x` and `y`. For timing there are `ramp`, `during`, `swing`
and `in_turn`.

**What looks good on a real badge:** crisp edges, a calm background, nothing moving behind text, and 60 pictures a second.

You can also send GIFs you made elsewhere: 44×11 dots, with a file like those in `library/`.

## Good to know

- Plug in only one badge at a time.
- 8000 bytes are the limit for the original firmware on purpose. More than 8192 can damage its display, says
  `lednamebadge.py`.

## Credits and license

- `lednamebadge.py` is from [led-name-badge-ls32](https://github.com/fossasia/led-name-badge-ls32) by Jürgen Weigert and
  contributors: the fonts, icons, pictures and the format of the original badges.
- The protocol is described by FOSSASIA's [badgemagic-firmware](https://github.com/fossasia/badgemagic-firmware).
- Calnix's firmware is based on [Nick's badge firmware](https://github.com/Nixntric/nicks-badge-firmware).

[GPL-2.0](LICENSE), like `lednamebadge.py`.
