#!/bin/bash
# Account Radar launcher (Mac). Double-click to start the app and open it in your browser.
# The app runs on this computer only (127.0.0.1) and reads the synced "Account Radar" Drive folder.
cd "$(dirname "$0")/../.." || exit 1

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 is not installed. Ask the Radar team to finish your setup."
  read -r -p "Press Enter to close."; exit 1
fi
if [ ! -x .venv/bin/python ]; then
  echo "First start: installing Account Radar (about a minute)..."
  python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt || {
    echo "Setup failed (see above). Ask the Radar team."; read -r -p "Press Enter to close."; exit 1; }
fi
# The Drive folder path is written once at setup to ~/.account_radar/home
if [ -z "$RADAR_HOME" ] && [ -f "$HOME/.account_radar/home" ]; then
  RADAR_HOME="$(cat "$HOME/.account_radar/home")"; export RADAR_HOME
fi
if [ -n "$RADAR_HOME" ] && [ ! -d "$RADAR_HOME/out" ]; then
  echo "Cannot find the Account Radar folder at: $RADAR_HOME"
  echo "Check that Google Drive for desktop is running and syncing it."
  read -r -p "Press Enter to close."; exit 1
fi
.venv/bin/python -m radar.web "$@"
