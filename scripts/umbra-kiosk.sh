#!/bin/bash
# Runs INSIDE kwin_wayland as the only session process (UMBRA kiosk session).
set -u
UMBRA_REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export UMBRA_HOME="${UMBRA_HOME:-$HOME/.local/share/umbra}"
mkdir -p "$UMBRA_HOME/logs"
export XDG_CURRENT_DESKTOP=KDE
export DBUS_SESSION_BUS_ADDRESS="unix:path=${XDG_RUNTIME_DIR}/bus"
exec /usr/bin/python3 "$UMBRA_REPO/launcher.py" >> "$UMBRA_HOME/logs/launcher.out" 2>&1
