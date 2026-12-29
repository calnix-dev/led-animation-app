"""AFK, away from keyboard."""
from drawing import Canvas, bell, clamp, scene

LETTERS = {
    "A": ["..#####..", ".#######.", "##.....##", "##.....##", "##.....##", "#########", "#########", "##.....##",
          "##.....##", "##.....##", "##.....##"],
    "F": ["#########", "#########", "##.......", "##.......", "#######..", "#######..", "##.......", "##.......",
          "##.......", "##.......", "##......."],
    "K": ["##.....##", "##....##.", "##...##..", "##..##...", "##.##....", "####.....", "##.##....", "##..##...",
          "##...##..", "##....##.", "##.....##"],
}


def letters(value):
    """AFK in the middle. value(i, x, y) is how bright a dot is, i being the number of its letter."""
    c = Canvas()
    for i, letter in enumerate("AFK"):
        c.sprite(LETTERS[letter], 5 + i * 12, 0, lambda x, y: value(i, x, y))
    return c


@scene("AFK", "Away from keyboard: shaded letters, with a glint now and then", seconds=4, fps=60)
def afk():
    def at(t):
        glint = t * 26 - 12
        return letters(lambda i, x, y: clamp(0.9 - 0.05 * y + 0.5 * bell(5 + i * 12 + x + y * 0.5 - glint, 3)))
    return at


@scene("AFK, simple", "For any badge: the letters appear one by one, then blink", seconds=4, fps=2, shades=False)
def afk_simple():
    shown = (1, 2, 3, 3, 0, 3, 3, 3)  # how many letters, for each picture

    def at(t):
        return letters(lambda i, x, y: 1 if i < shown[int(t * 2)] else 0)
    return at
