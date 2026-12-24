#!/usr/bin/env bash
# UMBRA installer — turns a Linux box into the Umbra living-room frontend.
#
#   ./scripts/install.sh                          # deps + Moonlight + data dir + config
#   ./scripts/install.sh --moonlight-host 192.168.1.50 --room "Living Room"
#   ./scripts/install.sh --kiosk --emulators      # also boot straight into the kiosk + install emulators
#
# Safe to re-run: every step checks before it changes anything.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UMBRA_HOME="${UMBRA_HOME:-$HOME/.local/share/umbra}"
ROOM=""; ML_HOST=""; ML_APP=""; ML_MAC=""; ROMS=""; PORT=""; KIOSK=0; EMULATORS=0; ASSUME_YES=0
USER_NAME="$(id -un)"

while [ $# -gt 0 ]; do
  case "$1" in
    --room) ROOM="$2"; shift 2;;
    --moonlight-host) ML_HOST="$2"; shift 2;;
    --moonlight-app) ML_APP="$2"; shift 2;;
    --moonlight-mac) ML_MAC="$2"; shift 2;;
    --roms) ROMS="$2"; shift 2;;
    --port) PORT="$2"; shift 2;;
    --kiosk) KIOSK=1; shift;;
    --emulators) EMULATORS=1; shift;;
    --yes|-y) ASSUME_YES=1; shift;;
    -h|--help) sed -n '2,12p' "$0"; exit 0;;
    *) echo "unknown option: $1" >&2; exit 2;;
  esac
done

say()  { printf '\n\033[1;35m▸ %s\033[0m\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
run()  { if [ "$ASSUME_YES" = 1 ]; then "$@"; else "$@"; fi; }
need_sudo() { if [ "$(id -u)" -eq 0 ]; then SUDO=""; else SUDO="sudo"; fi; }
need_sudo

say "UMBRA installer — repo $REPO"
echo "  user: $USER_NAME · data: $UMBRA_HOME · python: $(python3 --version 2>&1 || echo missing)"

# ---------------------------------------------------------------- 1. python deps
say "Python + GTK/WebKit runtime"
if ! command -v python3 >/dev/null; then
  echo "python3 is required" >&2; exit 1
fi
if python3 -c 'import gi' 2>/dev/null; then
  ok "python3-gobject present"
else
  warn "python3-gobject missing — installing"
  if command -v dnf >/dev/null; then
    run $SUDO dnf install -y python3-gobject gtk4 webkitgtk6.0
  elif command -v apt-get >/dev/null; then
    run $SUDO apt-get update && run $SUDO apt-get install -y python3-gi gir1.2-gtk-4.0 gir1.2-webkit-6.0
  else
    warn "unknown package manager — install python3-gobject + GTK4 + WebKitGTK 6.0 manually"
  fi
fi
if python3 -c 'from PIL import Image' 2>/dev/null; then ok "Pillow present (cover normalisation)"; else warn "Pillow missing (optional): dnf install python3-pillow / apt install python3-pil"; fi

# ---------------------------------------------------------------- 2. flatpak apps
say "Flatpak apps"
if command -v flatpak >/dev/null; then
  flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo || true
  install_fp() {  # $1 = app id
    if flatpak info --user "$1" >/dev/null 2>&1 || flatpak info "$1" >/dev/null 2>&1; then ok "$1"; else
      run flatpak install --user -y flathub "$1" || warn "could not install $1"
    fi
  }
  install_fp com.moonlight_stream.Moonlight
  if [ "$EMULATORS" = 1 ]; then
    for app in org.libretro.RetroArch org.DolphinEmu.dolphin-emu net.pcsx2.PCSX2 \
               org.ppsspp.PPSSPP org.flycast.Flycast org.azahar_emu.Azahar io.github.shiiion.primehack; do
      install_fp "$app"
    done
    # PCSX2 / DuckStation need to see home; Dolphin needs the wayland socket
    flatpak override --user --filesystem=home:ro net.pcsx2.PCSX2 || true
    flatpak override --user --socket=wayland org.DolphinEmu.dolphin-emu || true
  else
    echo "  (skip emulators — pass --emulators to install RetroArch/Dolphin/PCSX2/PPSSPP/Flycast/Azahar/PrimeHack)"
  fi
else
  warn "flatpak not found — install flatpak, then re-run with --emulators"
fi

# ---------------------------------------------------------------- 3. data dir
say "Data directory ($UMBRA_HOME)"
mkdir -p "$UMBRA_HOME"/{logs,covers,config}
[ -f "$UMBRA_HOME/config/retroarch.cfg" ] || cp "$REPO/extras/retroarch.cfg" "$UMBRA_HOME/config/retroarch.cfg"
ok "logs / covers / config ready"

# ---------------------------------------------------------------- 4. config.json
say "Configuration"
export UMBRA_HOME
if [ ! -f "$UMBRA_HOME/config.json" ]; then
  if [ -f "$REPO/config.example.json" ]; then
    cp "$REPO/config.example.json" "$UMBRA_HOME/config.json"
    ok "wrote $UMBRA_HOME/config.json (from config.example.json)"
  else
    python3 "$REPO/launcher.py" --print-config >/dev/null
    ok "wrote default $UMBRA_HOME/config.json"
  fi
else
  ok "keeping existing $UMBRA_HOME/config.json"
fi
SET_ARGS=()
[ -n "$ROOM" ]    && SET_ARGS+=("room_name=$ROOM")
[ -n "$ML_HOST" ] && SET_ARGS+=("moonlight.host=$ML_HOST")
[ -n "$ML_APP" ]  && SET_ARGS+=("moonlight.app=$ML_APP")
[ -n "$ML_MAC" ]  && SET_ARGS+=("moonlight.mac=$ML_MAC")
[ -n "$ROMS" ]    && SET_ARGS+=("rom_root=$ROMS")
[ -n "$PORT" ]    && SET_ARGS+=("port=$PORT")
if [ ${#SET_ARGS[@]} -gt 0 ]; then
  python3 "$REPO/launcher.py" --set "${SET_ARGS[@]}" >/dev/null
  ok "applied: ${SET_ARGS[*]}"
fi
echo "  config file: $UMBRA_HOME/config.json"

# ---------------------------------------------------------------- 4b. emulator perf profile
say "Emulator performance profile (1080p)"
if python3 "$REPO/scripts/emu-perf.py" 2>/dev/null; then
  ok "performance profile applied (re-run anytime: scripts/emu-perf.py)"
else
  warn "could not apply the performance profile — run scripts/emu-perf.py by hand"
fi

# ---------------------------------------------------------------- 4c. emulator file access
if [ "$EMULATORS" = 1 ] && command -v flatpak >/dev/null; then
  say "Emulator file access (ROM folder, read-only)"
  ROM_DIR="${ROMS:-}"
  if [ -z "$ROM_DIR" ] && [ -f "$UMBRA_HOME/config.json" ]; then
    ROM_DIR="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("rom_root") or "")' "$UMBRA_HOME/config.json" 2>/dev/null || true)"
  fi
  if [ -n "$ROM_DIR" ]; then
    ROM_DIR="$(eval echo "$ROM_DIR")"          # expand a leading ~
    for app in org.libretro.RetroArch org.DolphinEmu.dolphin-emu net.pcsx2.PCSX2 \
               org.ppsspp.PPSSPP org.flycast.Flycast org.azahar_emu.Azahar io.github.shiiion.primehack; do
      flatpak override --user --filesystem="$ROM_DIR:ro" "$app" >/dev/null 2>&1 || true
    done
    ok "read-only ROM access granted to the emulator flatpaks ($ROM_DIR)"
  else
    warn "rom_root is empty — pass --roms <dir>, or add it later: flatpak override --user --filesystem=<dir>:ro <app>"
  fi
fi

# ---------------------------------------------------------------- 5. kiosk session
if [ "$KIOSK" = 1 ]; then
  say "Kiosk session (boots straight into Umbra)"
  cat <<EOF | $SUDO tee /usr/local/bin/umbra-session >/dev/null
#!/bin/bash
# generated by UMBRA install.sh — starts the kiosk session from $REPO
export UMBRA_HOME="${UMBRA_HOME:-$UMBRA_HOME}"
exec "$REPO/scripts/umbra-session.sh" "\$@"
EOF
  $SUDO chmod 755 /usr/local/bin/umbra-session
  $SUDO install -m 644 "$REPO/extras/umbra-wayland-session.desktop" /usr/local/share/wayland-sessions/umbra.desktop
  # allow the launcher's power buttons without a password prompt
  cat <<EOF | $SUDO tee /etc/sudoers.d/umbra >/dev/null
$USER_NAME ALL=(root) NOPASSWD: /usr/bin/systemctl poweroff, /usr/bin/systemctl reboot, /usr/bin/systemctl suspend
EOF
  $SUDO chmod 440 /etc/sudoers.d/umbra
  ok "wayland session umbra.desktop + sudoers installed"
  # KWin: no async flips for fullscreen apps (tear band) + one rule so Moonlight and the
  # emulators open fullscreen and decoration-less from their first frame (no window flash)
  say "KWin tweaks (AllowTearing=false, seamless fullscreen launches)"
  if python3 "$REPO/scripts/kwin-tweaks.py"; then
    ok "kwinrc + kwinrulesrc updated"
  else
    warn "could not write the KWin tweaks — run scripts/kwin-tweaks.py by hand"
  fi
  if [ -f /etc/plasmalogin.conf ]; then
    $SUDO sed -i "s/^Session=.*/Session=umbra.desktop/" /etc/plasmalogin.conf || true
    ok "plasmalogin autologin → umbra.desktop"
  elif [ -f /etc/sddm.conf ]; then
    $SUDO sed -i "s/^Session=.*/Session=umbra.desktop/" /etc/sddm.conf || true
    ok "sddm autologin → umbra.desktop"
  else
    warn "no plasmalogin.conf / sddm.conf found — pick 'Umbra' in your display manager"
  fi
else
  echo "  (kiosk session skipped — pass --kiosk to install the wayland session + autologin)"
fi

# ---------------------------------------------------------------- done
say "Done"
cat <<EOF
  Try it now (UI only, no kiosk):   UMBRA_HOME="$UMBRA_HOME" python3 "$REPO/launcher.py" --web-only
                                    → http://127.0.0.1:$(python3 -c 'import json,os;print(json.load(open(os.path.join(os.environ.get("UMBRA_HOME",""),"config.json"))).get("port",8720))' 2>/dev/null || echo 8720)/
  Full kiosk:                       UMBRA_HOME="$UMBRA_HOME" python3 "$REPO/launcher.py"
  Change settings later:            python3 "$REPO/launcher.py" --set moonlight.host=192.168.1.50
                                    (or Settings → Edit configuration inside the app)

  Drop ROMs in the folders under your rom_root (nes/, snes/, ps2/, gamecube/, ...).
EOF
