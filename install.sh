#!/bin/sh
# Sets up the LED badge tools on Debian 12 or newer. Run it as yourself: ./install.sh
# It uses sudo for two things: missing Debian packages, and a udev rule that lets you use the badge without root.
set -eu
cd "$(dirname "$0")"

if [ "$(id -u)" -eq 0 ]; then
    echo "Run this as your normal user, without sudo. It asks for sudo when it needs it." >&2
    exit 1
fi

missing=""
for package in python3 python3-venv python3-tk; do
    dpkg-query -W -f='${Status}' "$package" 2>/dev/null | grep -q "ok installed" || missing="$missing $package"
done
if [ -n "$missing" ]; then
    echo "Installing Debian packages:$missing"
    sudo apt-get update
    # shellcheck disable=SC2086
    sudo apt-get install -y $missing
fi

if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    echo "This needs Python 3.11 or newer (Debian 12 or newer). You have $(python3 --version)." >&2
    exit 1
fi

echo "Installing Python packages into .venv"
python3 -m venv .venv
.venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt

echo "Installing the udev rule, so that the badge works without root"
sudo install -D -m 644 70-led-badge.rules /etc/udev/rules.d/70-led-badge.rules
if ! { sudo udevadm control --reload-rules && sudo udevadm trigger; } 2>/dev/null; then
    echo "Could not reload udev. Restart the computer before using the badge over USB."
fi

echo
echo "Done. If the badge is plugged in, unplug it and plug it in again. Then try:"
echo "  ./badge-gui"
echo "  ./badge \"Hello\" --badge original"
