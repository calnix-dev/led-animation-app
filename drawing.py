"""The drawing kit: a canvas of 44 x 11 dots whose brightness goes from 0 to 1, evenly spaced to the eye.

A scene is a function that prepares what it needs and returns another one, which draws the picture for a moment in
seconds. Put yours into a file in animations/, see README.md.
"""
import math
from dataclasses import dataclass
from typing import Callable

from PIL import Image

WIDTH, HEIGHT = 44, 11
TAU = math.tau
SCENES = {}  # name: Scene


@dataclass
class Scene:
    title: str
    about: str
    seconds: float
    fps: int
    shades: bool
    prepare: Callable


def scene(title, about="", seconds=4, fps=60, shades=True):
    """Goes in front of the function that prepares a scene. fps: 2, 4, 6, 8, 10, 15, 20, 30, 40 or 60.

    shades=False is for badges with the original firmware: dots are on or off, and 120 pictures fit. fps is 1.2, 1.3, 2,
    2.4, 2.8, 4.5, 7.5 or 15 then."""
    def register(prepare):
        SCENES[prepare.__name__.strip("_").replace("_", "-")] = Scene(title, about, seconds, fps, shades, prepare)
        return prepare
    return register


# ---- time ----

def clamp(value, low=0, high=1):
    return min(max(value, low), high)


def ease(value):
    """0 to 1, starting and stopping softly."""
    value = clamp(value)
    return value * value * (3 - 2 * value)


def ramp(t, start, end):
    return ease((t - start) / (end - start))


def during(t, start, end, soft=0.2):
    """1 from start to end, fading in and out within that."""
    return ramp(t, start, start + soft) * (1 - ramp(t, end - soft, end))


def swing(t, period, phase=0):
    """0 to 1 and back, forever."""
    return 0.5 + 0.5 * math.sin(TAU * (t / period + phase))


def glide(value):
    """For slow movements: stays on whole dots most of the time and slips over to the next one, so edges look crisp."""
    low = math.floor(value)
    return low + ease((value - low - 0.5) * 2.2 + 0.5)


def bell(value, width=1):
    return math.exp(-(value / width) ** 2)


def in_turn(*parts):
    """One scene made of several: (seconds, function that draws a moment of that part)."""
    def at(t):
        for seconds, draw in parts:
            if t < seconds - 1e-9:
                return draw(t)
            t -= seconds
        return parts[-1][1](parts[-1][0])
    return at


# ---- text ----

# Small letters, 3 dots wide and 5 high. Each is its rows, separated by spaces.
FONT = {
    "A": "### #.# ### #.# #.#", "B": "##. #.# ##. #.# ##.", "C": "### #.. #.. #.. ###", "D": "##. #.# #.# #.# ##.",
    "E": "### #.. ##. #.. ###", "F": "### #.. ##. #.. #..", "G": "### #.. #.# #.# ###", "H": "#.# #.# ### #.# #.#",
    "I": "# # # # #", "J": "..# ..# ..# #.# ###", "K": "#.# #.# ##. #.# #.#", "L": "#.. #.. #.. #.. ###",
    "M": "#...# ##.## #.#.# #...# #...#", "N": "#..# ##.# #.## #..# #..#", "O": "### #.# #.# #.# ###",
    "P": "### #.# ### #.. #..", "Q": "### #.# #.# ### ..#", "R": "##. #.# ##. #.# #.#", "S": "### #.. ### ..# ###",
    "T": "### .#. .#. .#. .#.", "U": "#.# #.# #.# #.# ###", "V": "#.# #.# #.# #.# .#.",
    "W": "#...# #...# #.#.# ##.## #...#", "X": "#.# #.# .#. #.# #.#", "Y": "#.# #.# .#. .#. .#.",
    "Z": "### ..# .#. #.. ###", "0": "### #.# #.# #.# ###", "1": ".#. ##. .#. .#. ###", "2": "### ..# ### #.. ###",
    "3": "### ..# .## ..# ###", "4": "#.# #.# ### ..# ..#", "5": "### #.. ### ..# ###", "6": "### #.. ### #.# ###",
    "7": "### ..# .#. .#. .#.", "8": "### #.# ### #.# ###", "9": "### #.# ### ..# ###", " ": ". . . . .",
    "-": "... ... ### ... ...", "?": "### ..# .## ... .#.", "'": "# # . . .",
    "/": "..# ..# .#. #.. #..", "%": "#.# ..# .#. #.. #.#", ".": ". . . . #",
    "$": ".#### #.#.. .###. ..#.# ####.", "!": "# # # . #", "#": ".#.#. ##### .#.#. ##### .#.#.",
}


def rows_of(text, font=FONT):
    letters = [font[letter].split() if isinstance(font[letter], str) else font[letter] for letter in text]
    return [".".join(letter[y] for letter in letters) for y in range(len(letters[0]))] if letters else [""]


def width_of(text, font=FONT):
    return len(rows_of(text, font)[0])


def middle(text, left=0, right=WIDTH, font=FONT):
    return left + (right - left - width_of(text, font)) // 2


def shine(at, base=0.75, width=2.5):
    """Brightness for a text or figure with a slanted glint that has come this far, in dots from its left."""
    return lambda x, y: base + (1 - base) * bell(x + y * 0.5 - at, width)


class Canvas:
    def __init__(self, dots=None):
        self.dots = dots or [[0.0] * WIDTH for _ in range(HEIGHT)]
        self.height = len(self.dots)

    def copy(self):
        return Canvas([row[:] for row in self.dots])

    def lay(self, x, y, value, cover=1.0):
        """Put something on top, which hides what was there as far as it covers it."""
        if 0 <= x < WIDTH and 0 <= y < self.height and cover > 0:
            self.dots[y][x] = self.dots[y][x] * (1 - min(cover, 1)) + value * min(cover, 1)

    def light(self, x, y, value):
        """Light up a dot, unless it is brighter already."""
        if 0 <= x < WIDTH and 0 <= y < self.height and value > self.dots[y][x]:
            self.dots[y][x] = value

    def spot(self, x, y, value):
        """A point of light anywhere between the dots."""
        left, top = math.floor(x), math.floor(y)
        for a in (left, left + 1):
            for b in (top, top + 1):
                self.light(a, b, value * math.sqrt(max(0, 1 - abs(a - x)) * max(0, 1 - abs(b - y))))

    def glow(self, x, y, radius, value):
        reach = math.ceil(radius * 2)
        for b in range(max(0, math.floor(y) - reach), min(self.height, math.ceil(y) + reach + 1)):
            for a in range(max(0, math.floor(x) - reach), min(WIDTH, math.ceil(x) + reach + 1)):
                self.light(a, b, value * bell(math.hypot(a - x, b - y), radius))

    def field(self, value, left=0, top=0, right=WIDTH, bottom=HEIGHT):
        for y in range(top, bottom):
            for x in range(left, right):
                self.light(x, y, value(x, y))

    def box(self, left, top, right, bottom, value=0.0, cover=1.0):
        for y in range(max(0, top), min(self.height, bottom)):
            for x in range(max(0, left), min(WIDTH, right)):
                self.lay(x, y, value(x, y) if callable(value) else value, cover)

    def sprite(self, rows, x, y, value=1.0, edge=0, cover=1.0):
        """A figure: . is see-through, # has the given brightness, and 0 to 7 are shades of that.

        value can be a function of the place in the figure. edge darkens that many dots around it. Between two dots,
        it covers both partly.
        """
        if cover <= 0:
            return
        left, top = math.floor(x), math.floor(y)
        fx, fy = x - left, y - top
        parts = [(ox, oy, w) for ox, oy, w in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)),
                                               (0, 1, (1 - fx) * fy), (1, 1, fx * fy)) if w > 1e-6]
        cells = {}
        for dy, row in enumerate(rows):
            for dx, dot in enumerate(row):
                if dot in ". ":
                    continue
                v = value(dx, dy) if callable(value) else value
                if dot != "#":
                    v *= int(dot) / 7
                for ox, oy, w in parts:
                    key = left + dx + ox, top + dy + oy
                    covered, light = cells.get(key, (0, 0))
                    cells[key] = covered + w, light + w * v
        if edge:
            dark = {}
            for (a, b), (covered, _) in cells.items():
                for i in range(-edge, edge + 1):
                    for j in range(-edge, edge + 1):
                        dark[a + i, b + j] = max(dark.get((a + i, b + j), 0), covered)
            for (a, b), covered in dark.items():
                self.lay(a, b, 0, covered * cover)
        for (a, b), (covered, light) in cells.items():
            if 0 <= a < WIDTH and 0 <= b < self.height:
                self.dots[b][a] = self.dots[b][a] * (1 - min(1, covered) * cover) + light * cover

    def text(self, message, x, y, value=1.0, edge=0, cover=1.0, font=FONT):
        self.sprite(rows_of(message, font), x, y, value, edge, cover)

    def fade(self, amount):
        self.dots = [[value * amount for value in row] for row in self.dots]
        return self

    def mix(self, other, amount):
        """Cross-fade to another picture."""
        self.dots = [[a * (1 - amount) + b * amount for a, b in zip(*rows)] for rows in zip(self.dots, other.dots)]
        return self

    def image(self):
        image = Image.new("L", (WIDTH, HEIGHT))
        image.putdata([round(255 * clamp(value)) for row in self.dots for value in row])
        return image
