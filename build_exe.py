"""Build "LED Badge.exe" in this folder from badge_gui.py. Windows only..

    .venv/Scripts/python.exe -m pip install pyinstaller
    .venv/Scripts/python.exe build_exe.py
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
NAME = "LED Badge"

with tempfile.TemporaryDirectory() as work:
    work = Path(work)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--onefile", "--windowed", "--noconfirm", "--log-level", "WARN",
                    "--name", NAME, "--distpath", work / "dist", "--workpath", work / "build", "--specpath", work,
                    "--collect-submodules", "winrt", "--collect-submodules", "bleak",
                    "--hidden-import", "hid", "--hidden-import", "drawing", "--hidden-import", "make_animations",
                    BASE / "badge_gui.py"], check=True)
    program = work / "dist" / f"{NAME}.exe"
    report = work / "check.txt"
    shutil.copytree(BASE / "animations", work / "dist" / "animations")
    subprocess.run([program, "--check", report], check=True, timeout=90)
    print("Check:", report.read_text(encoding="utf-8"))
    shutil.copy2(program, BASE / program.name)
print("Built", BASE / f"{NAME}.exe")
