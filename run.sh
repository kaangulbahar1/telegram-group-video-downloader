#!/bin/sh
# macOS / Linux launcher
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
    echo "First run: setting things up. This takes a minute..."
    python3 -m venv .venv && .venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt || exit 1
fi
exec .venv/bin/python tg_videos.py
