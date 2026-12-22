# Changelog

## 0.1.0-beta — first public build

The first public, configurable release of Umbra: a controller-first living-room frontend for
Moonlight streaming and local emulation.

### Added
- **Config-driven launcher** — one `$UMBRA_HOME/config.json` (default `~/.local/share/umbra/config.json`)
  controls everything: room label, port, ROM root, Moonlight host/app/WoL MAC/port, per-system
  emulator switches, RetroArch cores, power commands and cover fetching. No hard-coded hosts or paths.
- **Settings screen** — 21 themes with live preview, Moonlight on/off + *Test connection*, a chip per
  system to switch its emulator on or off, and an in-app *Edit configuration…* form.
- **Agentic interfaces** — `launcher.py --set k=v`, `--print-config`, `--list-systems`, `--web-only`,
  plus `GET/POST /api/config` and `POST /api/test-host` (secrets masked in API output).
- **Installer** — `scripts/install.sh` (python/GTK deps, flatpak apps + overrides, data dir, config,
  optional `--kiosk` Wayland session with autologin and passwordless power commands).
- **Emulation** — RetroArch (13 cores), PCSX2, Dolphin/PrimeHack, PPSSPP, Flycast, Azahar; library
  scan per system folder, box art fetched and normalised to uniform 3:4 tiles.
- **Streaming** — Moonlight tile with Wine/GameStream-style TCP online probe, Wake-on-LAN wake,
  cancelable wake wait and automatic return from the stream.
- **Themes** — Umbra Signature (default, violet) plus console and classic homages; CSS-3D voxel
  console models in the systems grid that spin only while focused.
- **Docs** — `README.md` (setup, config reference, CLI, HTTP API), `docs/AGENT.md` (agent runbook for
  SSH setups), `docs/media/` screenshots and a 12 s demo GIF.
- **Tests** — `tests/test_config.py` (stdlib unittest) and a GitHub Actions workflow.

### Known limitations
- Kiosk session validated on Bazzite 45 (Fedora) with `kwin_wayland`; other Wayland compositors are
  untested. A plain window / `--web-only` mode works anywhere with GTK4 + WebKitGTK 6.0.
- Dolphin inside Flatpak could see zero gamepads on some setups (SDL2 `/dev/input` view); check
  `flatpak override` and the pad's mode (XInput) if the controller is not detected in Dolphin.
- Cover art comes from libretro-thumbnails; titles missing there fall back to a generated tile.
- The Steam hero-art feed is optional and needs your own Steam Web API key.
