#!/bin/bash
# Sets up the lyrics check on this Mac: config, Planning Center credentials
# (stored in the login Keychain, never in a file), and a LaunchAgent that runs
# the check every time you log in. Safe to re-run.
set -euo pipefail

cd "$(dirname "$0")"
DIR="$(pwd)"
LABEL="com.pco-lyrics-check"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/pco-lyrics-check.log"
PY=/usr/bin/python3

if ! "$PY" --version >/dev/null 2>&1; then
    echo "python3 is not available. Install Apple's command line tools, then re-run:"
    echo "    xcode-select --install"
    exit 1
fi

# 1. config
if [ ! -f config.json ]; then
    read -r -p "ProPresenter network API port (Settings > Network): " PORT
    read -r -p "Planning Center service type name [Worship Service]: " SERVICE
    PORT="$PORT" SERVICE="${SERVICE:-Worship Service}" "$PY" - <<'EOF'
import json, os
cfg = json.load(open("config.example.json"))
cfg["propresenter_url"] = "http://localhost:%s" % os.environ["PORT"]
cfg["service_type_name"] = os.environ["SERVICE"]
json.dump(cfg, open("config.json", "w"), indent=2)
open("config.json", "a").write("\n")
EOF
    echo "Wrote config.json"
fi

# 2. Planning Center credentials -> Keychain (hidden prompt, asked twice)
store() {
    local service="$1" label="$2" current
    current="$(security find-generic-password -a "$USER" -s "$service" -w 2>/dev/null || true)"
    if [ -z "$current" ]; then
        echo "Paste your Planning Center $label (input is hidden):"
        security add-generic-password -U -a "$USER" -s "$service" -w
    fi
}
store pco-app-id "Application ID"
store pco-secret "Secret"

if ! "$PY" -I check.py --test-credentials; then
    echo
    echo "Planning Center rejected those details. Clear them and run ./install.sh again:"
    echo "    security delete-generic-password -a \"\$USER\" -s pco-app-id"
    echo "    security delete-generic-password -a \"\$USER\" -s pco-secret"
    exit 1
fi

# 3. LaunchAgent: run at every login
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
DIR="$DIR" PLIST="$PLIST" LOG="$LOG" LABEL="$LABEL" PY="$PY" "$PY" - <<'EOF'
import os, plistlib
plist = {
    "Label": os.environ["LABEL"],
    "ProgramArguments": [os.environ["PY"], "-I", os.path.join(os.environ["DIR"], "check.py")],
    "RunAtLoad": True,
    "StandardOutPath": os.environ["LOG"],
    "StandardErrorPath": os.environ["LOG"],
}
with open(os.environ["PLIST"], "wb") as f:
    plistlib.dump(plist, f)
EOF

launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"

echo
echo "Installed. The check runs at every login and has just started now."
echo "  log:     $LOG"
echo "  reports: $DIR/reports/"
echo "  remove:  $DIR/uninstall.sh"
