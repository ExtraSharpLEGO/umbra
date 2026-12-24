#!/bin/bash
# Wayland session entry for the UMBRA kiosk: starts the launcher inside kwin_wayland.
# If the launcher wrote desktop.flag ("Exit to desktop"), start the normal Plasma session instead.
set -u
UMBRA_REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export UMBRA_HOME="${UMBRA_HOME:-$HOME/.local/share/umbra}"
if [ -f "$UMBRA_HOME/desktop.flag" ]; then
  rm -f "$UMBRA_HOME/desktop.flag"
  exec /usr/libexec/plasma-dbus-run-session-if-needed /usr/bin/startplasma-wayland
fi
# Keep fullscreen apps off KWin's direct-scanout path (the compositor presents every frame).
export KWIN_DRM_NO_DIRECT_SCANOUT="${KWIN_DRM_NO_DIRECT_SCANOUT:-1}"
exec /usr/bin/kwin_wayland --no-lockscreen --xwayland --exit-with-session "$UMBRA_REPO/scripts/umbra-kiosk.sh"
