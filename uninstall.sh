#!/bin/bash
# Stops the login job and removes it. Leaves config.json, reports and the
# Keychain items alone; the commands to delete those are printed at the end.
set -euo pipefail

PLIST="$HOME/Library/LaunchAgents/com.pco-lyrics-check.plist"
launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
rm -f "$PLIST"
echo "Removed the login job."
echo "To also delete the saved Planning Center login:"
echo "    security delete-generic-password -a \"\$USER\" -s pco-app-id"
echo "    security delete-generic-password -a \"\$USER\" -s pco-secret"
