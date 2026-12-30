# LED badge

Use this program to make animations for LED name badges with 44×11 dots. The program shows a preview and sends the animation to
the badge through USB or Bluetooth. It operates on Windows and Linux.

You can also [send animations from a phone](#send-animations-from-a-phone). You do not need a cable for that.

![The program](docs/window.png)

The program is for badges that have the USB ID `0416:5020`. Stores also sell these badges for the Badge Magic app.

| Firmware on the badge | Brightness of a dot | Speed | Memory for animations |
|---|---|---|---|
| **[Calnix's firmware](https://github.com/calnix-dev/Calnixs-led-badge-firmware)** | 8 shades | 60 pictures each second, maximum | 256 KB |
| **Original firmware** | On or off | 15 pictures each second, maximum | 8000 bytes |

The program includes two animations: **40C3** and **AFK**. Each animation also has a simple version for the original firmware.

> [!CAUTION]
> When you send an animation, it replaces all animations on the badge. You cannot make a copy of the initial animations.

## Install the program

### Windows

1. Install [Python](https://www.python.org/downloads/) 3.11 or later.
2. Open a terminal in this folder.
3. Run these commands:

   ```powershell
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   .venv\Scripts\python badge_gui.py
   ```

You can also make a program file that operates without Python:

1. Run `.venv\Scripts\python -m pip install pyinstaller`.
2. Run `.venv\Scripts\python build_exe.py`.
3. Keep `LED Badge.exe` in this folder, with the folders `animations` and `library`.

`LED Badge.exe` contains only the Python modules that it uses. If your animation uses a different module, draw the animation
with `make_animations.py`.

### Linux

On Debian 12, Ubuntu 24.04, or later versions:

1. Run these commands:

   ```sh
   sh install.sh
   ./badge-gui
   ```

2. Type your password when `install.sh` asks for it.
3. Disconnect the badge and connect it again.

`install.sh` does these tasks:

- It installs `python3-venv` and `python3-tk` if they are not on the computer.
- It installs the Python packages in `.venv/`.
- It adds a udev rule. With this rule, you can use the badge without root permission.

On other distributions:

1. Install Python 3.11 or later, with venv and tkinter.
2. Copy `70-led-badge.rules` to `/etc/udev/rules.d/`.
3. Run the three commands for Windows, but use `.venv/bin/python`.

## Send an animation from a computer

1. Connect one badge to the computer with a USB cable.
2. Set **Badge** to the firmware that is on the badge.
3. Select an animation.
4. Click **Send this one**.
5. If the badge has the original firmware, disconnect the badge.

To use Bluetooth and not USB, do these steps first:

1. Set the badge to its Bluetooth mode.
2. On your phone, close the app that came with the badge.

This program sends animations with shades only through USB. To send them through Bluetooth,
[use a phone](#send-animations-from-a-phone).

### Send more than one animation

1. Select an animation and click **Add to mix**.
2. Do step 1 again for each animation.
3. To add text, click **Add text...**.
4. Click **Send mix**.

The program saves mixes in the folder `mixes/`.

### Use the command line

On Linux, type `./badge` and not `python led_badge.py`.

```sh
python led_badge.py "Hello"                                   # one text
python led_badge.py "Hello" "I :HEART2: Python"               # more than one text, 8 maximum
python led_badge.py --file library/shades/40c3.toml           # an animation
python led_badge.py --file library/simple/afk-simple.toml --badge original
python led_badge.py --file library/shades/afk.toml --dry-run  # shows a preview in the terminal, sends nothing
python led_badge.py --help
```

## Send animations from a phone

**https://calnix.dev/led-animation-app/phone/**

Open this page in the browser of your phone. The page sends animations to the badge through Bluetooth. You do not need a cable
or a computer.

The page includes the two animations. It can also make new animations from text, pictures and GIF files.

The browser must have Web Bluetooth:

| Phone | Browser |
|---|---|
| iPhone | [Bluefy](https://apps.apple.com/app/id1492822055), which is free. Safari cannot use Bluetooth. |
| Android | Chrome. We did not do a test with it. |

To send an animation:

1. Hold the lower button of the badge until the menu shows.
2. Push the lower button until the menu shows **BT-PAIRING**.
3. Hold the upper button to select it.
4. On the page, select an animation. To make a new animation, tap **Make your own**.
5. Tap **Send to badge**.
6. Select the badge in the list. Its name is LED Badge Magic or LSLED.

The firmware sets the time that is necessary to send an animation. These values are approximate:

| Firmware on the badge | Short animation (AFK) | Long animation |
|---|---|---|
| Calnix's v2.4 or later | 4 seconds | 30 seconds |
| Calnix's v2.0 to v2.2 | 5 minutes | 25 minutes |

If the connection stops, firmware v2.4 continues from the same position when the phone connects again.

The page changes pictures and GIF files into animations with shades. These animations must have Calnix's firmware. Text also
operates with the original firmware.

You can keep your animations on the phone. The page sends data only to the badge. All the code of the page is in
[docs/phone/index.html](docs/phone/index.html).

## Make your own animation

1. Put a Python file in the folder `animations/`. This example shows a ball that moves across the badge:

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

2. Click **Draw my animations** in the program, or run `python make_animations.py`.
3. Select the animation in the list.

These rules apply:

- The name of the function becomes the name of the file. The program removes a `_` at the start of the name. Thus you can use
  names such as `_40c3`.
- The program runs `ball()` one time. Put slow calculations there.
- The program runs `at(t)` for each picture.
- Brightness is a number from 0 to 1. The program changes it to one of 8 shades. The steps between the shades look equal.
- `fps` is the number of pictures each second. It can be 2, 4, 6, 8, 10, 15, 20, 30, 40 or 60.
- The badge can hold 1323 pictures. This is 22 seconds at 60 pictures each second, or 44 seconds at 30.

For the original firmware, use `shades=False`. Then these limits apply:

- A dot is on or off.
- The badge can hold 120 pictures.
- `fps` can be 1.2, 1.3, 2, 2.4, 2.8, 4.5, 7.5 or 15.

These are the primary functions of a `Canvas`. The file `drawing.py` shows all of them.

| Function | Result |
|---|---|
| `c.text("HI", x, y, value)` | Small letters, 5 dots high. `middle("HI")` gives the `x` that puts them in the center. |
| `c.sprite(rows, x, y, value)` | A figure from rows of text. `.` is transparent, `#` is on, and `0` to `7` are shades. |
| `c.glow(x, y, radius, value)` | A soft point of light. The position can be between dots. |
| `c.spot(x, y, value)` | A small point of light. The position can be between dots. |
| `c.box(left, top, right, bottom, value)` | A full rectangle. |
| `c.field(function)` | A brightness for each dot, from a function of `x` and `y`. |
| `c.fade(amount)` | A decrease in brightness. |
| `c.mix(other, amount)` | A change from this canvas to a different canvas. |

`value` is a number. In `text`, `sprite` and `box`, it can also be a function of `x` and `y`. For the time of movements, use
`ramp`, `during`, `swing` and `in_turn`.

For the best result on a badge:

- Use sharp edges.
- Use a background with little movement.
- Do not put movement behind text.
- Use 60 pictures each second.

You can also send GIF files from other programs. The GIF file must have 44×11 dots. Write a file for it as shown in `library/`.

## Limits

- Connect only one badge at a time.
- For the original firmware, the program sends a maximum of 8000 bytes. A warning in `lednamebadge.py` tells you that
  more than 8192 bytes cause damage to the display.

## Credits and license

- `lednamebadge.py` is from [led-name-badge-ls32](https://github.com/fossasia/led-name-badge-ls32) by Jürgen Weigert and
  contributors. It contains the fonts, the icons, the pictures and the format of the original badges.
- [badgemagic-firmware](https://github.com/fossasia/badgemagic-firmware) by FOSSASIA describes the protocol.
- Calnix's firmware uses [Nick's badge firmware](https://github.com/Nixntric/nicks-badge-firmware) as its base.

The license is [GPL-2.0](LICENSE), the same as for `lednamebadge.py`.
