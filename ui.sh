#!/bin/bash
# Opens the status page in your browser (starts it if it isn't already running).
cd "$(dirname "$0")"
exec /usr/bin/python3 -I ui.py "$@"
