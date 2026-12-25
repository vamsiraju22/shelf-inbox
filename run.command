#!/bin/bash
# Double-click to start Inbox Shelf. The first run sets up its own Python folder (.venv).
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  for candidate in python3.13 python3.12 python3.11 "$HOME/miniforge3/bin/python3" /opt/homebrew/bin/python3 python3; do
    if command -v "$candidate" >/dev/null && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
      PYTHON="$candidate"; break
    fi
  done
  if [ -z "$PYTHON" ]; then
    echo "Inbox Shelf needs Python 3.11 or newer. Install it from https://www.python.org/downloads/ and try again."
    read -r -p "Press Return to close."; exit 1
  fi
  echo "First run: setting up with $("$PYTHON" --version). This takes a minute or two."
  "$PYTHON" -m venv .venv && .venv/bin/pip install -q --upgrade pip && .venv/bin/pip install -q -r requirements.txt \
    || { rm -rf .venv; echo "Setup failed. The message above says why."; read -r -p "Press Return to close."; exit 1; }
fi
exec .venv/bin/python app.py "$@"
