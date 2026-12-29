"""40C3 as tall as the badge, with a light that sweeps across it."""
from drawing import Canvas, bell, scene

LETTERS = {  # . is off, # is lit
    "4": ["##...##", "##...##", "##...##", "##...##", "##...##", "#######", "#######", ".....##", ".....##", ".....##",
          ".....##"],
    "0": [".#####.", "#######", "##...##", "##...##", "##...##", "##...##", "##...##", "##...##", "##...##", "#######",
          ".#####."],
    "C": [".#####.", "#######", "##...##", "##.....", "##.....", "##.....", "##.....", "##.....", "##...##", "#######",
          ".#####."],
    "3": [".#####.", "#######", "##...##", ".....##", "..#####", "..#####", ".....##", ".....##", "##...##", "#######",
          ".#####."],
}


def word(value):
    """The four letters. value(x, y) is how bright each dot is, from 0 to 1."""
    c = Canvas()
    for i, letter in enumerate("40C3"):
        left = 5 + i * 9
        c.sprite(LETTERS[letter], left, 0, lambda x, y: value(left + x, y))
    return c


@scene("40C3", "The name of the congress, with a light that sweeps across it", seconds=4, fps=60)
def _40c3():  # named 40c3: the first _ is dropped
    def at(t):
        light = t * 22 - 14  # where it is: it starts left of the badge and ends right of it
        return word(lambda x, y: 0.5 + 0.5 * bell(x + y * 0.5 - light, 4))
    return at


@scene("40C3, simple", "For any badge: a dark stripe that sweeps across the letters", seconds=4, fps=15, shades=False)
def _40c3_simple():
    def at(t):
        stripe = round(t * 15)
        return word(lambda x, y: 0 if stripe <= x + y // 2 < stripe + 2 else 1)
    return at
