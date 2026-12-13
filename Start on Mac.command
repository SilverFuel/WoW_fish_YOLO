#!/bin/bash
# Double-click this file to start WoW Fish YOLO.
# The first time it sets itself up, which takes a few minutes.
cd "$(dirname "$0")" || exit 1

stop() {
    echo
    echo "$1"
    echo
    read -r -p "Press Return to finish. You can then close this window."
    exit 1
}

# The newest Python that the parts it needs are built for. Intel Macs stop one version earlier.
newest=14
[ "$(uname -sm)" = "Darwin x86_64" ] && newest=13

# Prefer a Python that is known to work. Failing that, try a newer one rather than give up.
python=""
for limit in "$newest" 99; do
    for candidate in python3.13 python3.12 python3.11 python3.14 python3; do
        if command -v "$candidate" >/dev/null 2>&1 &&
            "$candidate" -c "import sys; sys.exit(not (3, 11) <= sys.version_info[:2] <= (3, $limit))" 2>/dev/null; then
            python="$candidate"
            break 2
        fi
    done
done
[ -n "$python" ] || stop "WoW Fish YOLO needs Python 3.13, which is free.
  1. Get Python 3.13 from https://www.python.org/downloads/
  2. Double-click this file again."

# Set up what it needs, or update it. A set-up that works is kept until a new one has been checked.
"$python" -m fishbot.install || stop "More help: docs/install.md"

exec .venv/bin/python bot.py "$@"
