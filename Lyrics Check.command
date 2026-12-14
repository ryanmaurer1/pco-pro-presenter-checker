#!/bin/bash
# Double-click this file to open Lyrics Check.
cd "$(dirname "$0")"

# A brand-new Mac doesn't have Python until Apple's small "command line tools" are installed.
# Running python3 for the first time makes macOS offer to install them.
if ! /usr/bin/python3 --version >/dev/null 2>&1; then
    echo
    echo "Your Mac needs a small free add-on from Apple before this can run."
    echo "A window should have popped up asking to install the \"command line developer tools\"."
    echo
    echo "  1. Click Install, then Agree."
    echo "  2. Wait for it to finish (a few minutes)."
    echo "  3. Double-click \"Lyrics Check.command\" again."
    echo
    read -n 1 -s -r -p "Press any key to close this window."
    exit 1
fi

mkdir -p "$HOME/Library/Logs"
nohup /usr/bin/python3 -I ui.py > "$HOME/Library/Logs/pco-lyrics-check-ui.log" 2>&1 &
sleep 2

echo
echo "Lyrics Check is opening in your web browser."
echo "You can close this window. (If the page doesn't appear, double-click this file again.)"
