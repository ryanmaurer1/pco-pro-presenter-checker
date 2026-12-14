#!/bin/bash
# Stops the login job and removes it. Leaves config.json, reports and the
# Keychain items alone; the commands to delete those are printed at the end.
set -euo pipefail

cd "$(dirname "$0")"
/usr/bin/python3 -I agent.py remove
echo "To also delete the saved Planning Center login:"
echo "    security delete-generic-password -a \"\$USER\" -s pco-app-id"
echo "    security delete-generic-password -a \"\$USER\" -s pco-secret"
