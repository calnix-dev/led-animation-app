"""Draw your animations: runs every script in animations/ and writes files to send into library/.

    python make_animations.py
    python led_badge.py --file library/shades/afk.toml

README.md explains how to write one. The button "Draw my animations" in the program does the same.
"""
import importlib.util
import json
import sys
from pathlib import Path

from PIL import Image

import drawing
from led_badge import CALNIX_MAX_BYTES, MAX_BYTES, SHADE_FPS, SHADE_FRAME, BadgeError
from lednamebadge import SimpleTextAndIcons

SIMPLE_FPS = SimpleTextAndIcons.animation_fps[48]  # with the original firmware, at speeds 1 to 8
SIMPLE_FRAME = 6 * 11  # bytes


def load_scenes(folder: Path) -> dict:
    """Run the scripts, which add their scenes to drawing.SCENES."""
    drawing.SCENES.clear()
    scripts = sorted(folder.glob("*.py"))
    if not scripts:
        raise BadgeError(f"There are no scripts in {folder}.")
    for script in scripts:
        spec = importlib.util.spec_from_file_location(f"animation_{script.stem}", script)
        try:
            spec.loader.exec_module(importlib.util.module_from_spec(spec))
        except Exception as e:
            raise BadgeError(f"{script.name}: {type(e).__name__}: {e}") from e
    return dict(drawing.SCENES)


def save_gif(frames: list, path: Path, fps: float) -> None:
    # Every picture has to be kept, but the GIF writer merges equal neighbours. One grey level tells them apart
    # without changing the shade.
    for before, frame in zip(frames, frames[1:]):
        if before.tobytes() == frame.tobytes():
            grey = frame.getpixel((0, 0))
            frame.putpixel((0, 0), next(g for g in (grey + 1, grey - 1)
                                        if 0 <= g <= 255 and round(g * 7 / 255) == round(grey * 7 / 255)))
    path.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=round(1000 / fps), loop=0, optimize=False)
    with Image.open(path) as saved:
        if getattr(saved, "n_frames", 1) != len(frames):
            raise BadgeError(f"{path.name}: only {getattr(saved, 'n_frames', 1)} of {len(frames)} pictures were saved.")


def make(name: str, scene, library: Path) -> str:
    """Draw one scene and write its picture and the file to send. Returns a line about it."""
    rates = SHADE_FPS if scene.shades else SIMPLE_FPS
    if scene.fps not in rates:
        raise BadgeError(f"{name}: fps has to be one of {', '.join(f'{r:g}' for r in rates)}.")
    count = round(scene.seconds * scene.fps)
    size = count * (SHADE_FRAME if scene.shades else SIMPLE_FRAME) + 64
    limit = CALNIX_MAX_BYTES if scene.shades else MAX_BYTES
    if count < 2 or size > limit:
        raise BadgeError(f"{name}: {count} pictures take {size} bytes. It has to be at least 2, and at most {limit} bytes.")
    try:
        moment = scene.prepare()
        frames = [moment(n / scene.fps).image() for n in range(count)]
    except Exception as e:
        raise BadgeError(f"{name}: {type(e).__name__}: {e}") from e
    if not scene.shades:
        frames = [frame.point([0] * 128 + [255] * 128) for frame in frames]
    save_gif(frames, library / "pictures" / f"{name}.gif", scene.fps)
    file = library / ("shades" if scene.shades else "simple") / f"{name}.toml"
    file.parent.mkdir(parents=True, exist_ok=True)
    text = (f"title = {json.dumps(scene.title, ensure_ascii=False)}\nabout = {json.dumps(scene.about, ensure_ascii=False)}\n"
            f'\n[[message]]\nimage = "../pictures/{name}.gif"\nspeed = {rates.index(scene.fps) + 1}\n')
    file.write_text(text + ("shades = true\n" if scene.shades else ""), encoding="utf-8", newline="\n")
    return f"{name}: {count} pictures, {count / scene.fps:.1f} seconds, {size} bytes"


def make_all(base: Path) -> str:
    """Draw everything in base/animations. Returns a sentence about it."""
    done = [make(name, scene, base / "library") for name, scene in load_scenes(base / "animations").items()]
    if sys.stdout:  # the finished program has none
        print("\n".join(done))
    return f"Drew {len(done)} animations. They are in the list."


if __name__ == "__main__":
    try:
        print(make_all(Path(__file__).resolve().parent))
    except BadgeError as error:
        sys.exit(f"Error: {error}")
