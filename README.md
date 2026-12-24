<p align="center">
  <img src="static/brand/umbra-wordmark-purple.png" alt="UMBRA" width="520">
</p>

<h3 align="center">The hybrid streaming + emulation frontend for your living-room PC</h3>

<p align="center">
  <a href="https://github.com/ExtraSharpLEGO/umbra/releases"><img alt="Release: 0.1.0-beta" src="https://img.shields.io/badge/release-0.1.0--beta-9d4edd"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-a855f7"></a>
  <img alt="Python 3.8+" src="https://img.shields.io/badge/python-3.8%2B-8a2be2">
  <img alt="Platform" src="https://img.shields.io/badge/platform-Linux-6d2fd6">
  <img alt="Themes" src="https://img.shields.io/badge/themes-21-4b0082">
</p>

> **0.1.0-beta** — first public build. Expect rough edges; see [CHANGELOG.md](CHANGELOG.md) for what's in it
> and the known limitations, and open an issue for anything that misbehaves.

---

**Umbra** turns a spare mini PC under your TV into a console. It boots straight into a
controller-driven interface that does two things really well:

1. **Streams from your gaming PC** — one button wakes the desktop (Wake-on-LAN) and opens
   [Moonlight](https://moonlight-stream.org/) straight into Steam Big Picture (or any app your
   Sunshine host exposes).
2. **Plays your local library** — RetroArch, Dolphin, PCSX2, PPSSPP, Flycast, Azahar and
   PrimeHack, each launched directly into the selected game, with box art fetched automatically.

Everything is configured in one JSON file — no code edits, no hard-coded IPs. The same repo
ships a human README (this one) and an agent runbook ([`docs/AGENT.md`](docs/AGENT.md)) so an AI
agent can set up or reconfigure a box over SSH.

<p align="center">
  <img src="docs/media/home.png" alt="Umbra home screen" width="880">
</p>

<table>
  <tr>
    <td width="50%"><img src="docs/media/systems.png" alt="Systems grid with 3D console models"></td>
    <td width="50%"><img src="docs/media/settings.png" alt="Settings: theme picker, streaming, systems"></td>
  </tr>
  <tr>
    <td><img src="docs/media/config.png" alt="Configuration editor"></td>
    <td><img src="docs/media/themes.jpg" alt="Theme gallery"></td>
  </tr>
</table>

<p align="center">
  <a href="docs/media/umbra-demo.mp4"><img src="docs/media/umbra-demo.gif" alt="Umbra demo: home, local games grid, theme switching" width="880"></a>
</p>

<p align="center"><sub><b>12&nbsp;s demo</b> — home &rarr; local games grid &rarr; switching themes &nbsp;·&nbsp; <a href="docs/media/umbra-demo.mp4">watch the MP4</a></sub></p>

---

## Features

- **Controller-first UI** — 8BitDo / Xbox-style pads (standard Gamepad API mapping), keyboard
  works too (arrows, Enter, Esc, `m` = power menu, `t` = cycle theme, `[` / `]` = prev/next system).
  D-pad + left stick navigation is read from the raw input devices (evdev), not just the browser's
  Gamepad API: WebKitGTK ignores hat-axis d-pads, which is how 8BitDo Ultimate 2, Switch Pro and
  several others report theirs — the launcher long-polls `GET /api/nav?since=<seq>` to push presses
  to the page, so every controller's d-pad works.
- **In-game menu with Home + Start** — while a local game runs *or* a Moonlight stream is active,
  press **Home/Guide/PS + Start** on any pad: the launcher comes forward with a small menu —
  *Back to game/stream* or *Quit game* / *Stop streaming*. Works with Xbox, PlayStation, Switch Pro
  and 8BitDo pads (the launcher watches the raw input devices, so no emulator hotkey config needed).
- **Power menu = hold Home 2 s** — holding the Home/Guide/PS button on its own for two seconds opens
  the power menu (Start or Y no longer open it, so the Home + Start combo can't trigger it by
  accident). Settings → Controller shows both shortcuts for the pad that is connected.
- **Moonlight streaming tile** — hosts, app name, WoL MAC and port all come from `config.json`;
  shows live ONLINE/OFFLINE state via a TCP probe; the wake wait is cancelable (B / Esc).
- **Library from folders** — drop ROMs/ISOs in `~/roms/<system>/` and hit *Rescan library*.
- **Box art on autopilot** — missing covers are fetched from
  [libretro-thumbnails](https://github.com/libretro-thumbnails) and normalised to a uniform
  3:4 portrait tile (blurred backdrop for square/landscape art).
- **SteamGridDB metadata + artwork (optional, no key needed for libretro box art)** — with a free
  [SteamGridDB API key](https://www.steamgriddb.com/profile/preferences/api) in `sgdb.api_key`, every
  game as it is added gets its title/year looked up (matched to the game's name) and — if it has no
  cover yet — its best 2:3 SteamGridDB grid as artwork. Hand-edited games and hand-picked covers are
  never overwritten by the automatic pass.
- **Select a game to edit it** — pressing **A** (or clicking a card) opens the game screen: a cover
  preview, editable title + year, *Save metadata*, *Re-fetch artwork* (SteamGridDB lookup for the
  title in the field), a SteamGridDB artwork search box and a paged artwork gallery (15 candidates
  per page, more load as you scroll or step down the grid) — pick one to set the cover; **Play**
  starts the game from there.
- **21 themes** — the default **Umbra Signature** (violet), a pile of console homages
  (NES, SNES, N64, GameCube, Wii, DS, PS1, PS2, Xbox, Xbox 360, Game Boy, Atari, Switch, XMB)
  and classics (Carbon, Phosphor CRT, Sunset Grid, Windows 95, Amethyst, Beige Box).
- **Configurable everything** — Settings screen toggles Moonlight + every emulator system on/off,
  tests the streaming host, and opens a configuration form; the same values are scriptable via
  CLI (`--set`) and HTTP (`POST /api/config`).
- **Kiosk or plain window** — run it as a Wayland kiosk session on Bazzite/Fedora (kwin_wayland)
  or as a normal app for testing.
- **No telemetry, no accounts, no cloud** — a single Python file and static assets. The only
  optional network calls are box-art fetch and the optional Steam Web API feed.

## Performance (1080p) profile

Every emulator Umbra launches is driven at **1920x1080 fullscreen** with a per-emulator profile that
keeps the internal resolution in the sweet spot for the usual living-room box (e.g. a NUC-class
Intel i5 + Iris Plus GPU) instead of "native + shaders" or "4K everything":

| Emulator | What the profile sets |
|---|---|
| **RetroArch** (all libretro systems) | fullscreen 1920x1080, vsync, threaded video, no shaders, non-integer scaling (fills 1080p), `mupen64plus` render size 960x720 |
| **Dolphin / PrimeHack** (GameCube, Wii) | Vulkan backend, fullscreen 1920x1080, 2x internal resolution, vsync, fast depth calc, no MSAA, async ubershaders (no shader-compile stutter), no pause on focus loss |
| **PCSX2** (PS2) | automatic renderer (Vulkan on Linux), 2x upscale, vsync, FXAA/CAS off, integer scaling off (fills 1080p) |
| **PPSSPP** (PSP) | Vulkan backend, 4x PSP resolution (= 1920x1088), no frame skip, vsync |
| **Flycast** (Dreamcast) | 1080p render resolution, fullscreen |
| **Azahar** (3DS) | left at defaults (3DS ships disabled; its config is Qt QSettings) |
| **Moonlight** | vsync + frame pacing on (smooth motion, no tearing); stream resolution and bitrate left alone |

Moonlight's stream resolution is deliberately **not** touched by the profile — it should match your host
desktop's resolution (choose it in Moonlight's own Settings → Video). The launcher keeps its page idle
while a game or stream covers it, so the stream gets the whole GPU.

Apply (or re-apply after an emulator update) with:

```bash
UMBRA_HOME=~/.local/share/umbra scripts/emu-perf.py     # add --dry-run / --show to inspect first
```

The script reads the flatpak ids from your `config.json`, only touches the emulator config files
(`~/.var/app/<app>/config/…`), keeps a `.umbra-bak` copy of each file the first time, and is
idempotent — `install.sh` runs it automatically. Raise `InternalResolution` (Dolphin) or
`upscale_multiplier` (PCSX2) if your GPU has headroom; drop them if a game dips below 60 fps.

## Requirements

| Thing | Notes |
| --- | --- |
| Linux with Wayland (or X11 for dev) | Kiosk path tested on **Bazzite 45 / Fedora** with `kwin_wayland` |
| Python ≥ 3.8 | stdlib HTTP server + `python3-gobject` (GTK 4 + WebKitGTK 6.0) for the window |
| Pillow (optional) | cover normalisation (600×800 3:4 tiles) |
| `flatpak` apps | Moonlight + whichever emulators you want (installed by `install.sh --emulators`) |

Display/input: any pad the browser's Gamepad API sees works; tested with **8BitDo Ultimate 2 Wireless** (XInput mode).
The in-game menu (Home + Start) reads the kernel input devices directly, so it covers Xbox / PlayStation /
Switch Pro / 8BitDo pads alike — the watcher needs read access to `/dev/input/event*` (logind grants it
to the logged-in desktop user automatically).

## Install

```bash
git clone https://github.com/ExtraSharpLEGO/umbra.git
cd umbra
./scripts/install.sh --moonlight-host 192.168.1.50 --room "Living Room"
```

Then drop games into `~/roms/<system>/` (e.g. `~/roms/nes/`, `~/roms/ps2/`, `~/roms/gamecube/`)
and start it:

```bash
# UI only (dev / setup — hit http://127.0.0.1:8720 in a browser)
python3 launcher.py --web-only

# Normal window (GTK4/WebKit)
python3 launcher.py
```

### Full kiosk install (boots straight into Umbra)

```bash
./scripts/install.sh --kiosk --emulators --moonlight-host 192.168.1.50 --room "Living Room"
```

`--kiosk` installs a Wayland session (`/usr/local/share/wayland-sessions/umbra.desktop`),
points the display manager's autologin at it and adds a sudoers entry so the in-app
power buttons work without a password prompt. `--emulators` installs the flatpaks
(RetroArch, Dolphin, PCSX2, PPSSPP, Flycast, Azahar, PrimeHack) and the flatpak overrides
they need (`home:ro` for PCSX2, wayland socket for Dolphin, read-only access to `rom_root`
for every emulator — without that Dolphin answers *"The specified file … does not exist"*).

`--kiosk` also applies the KWin tweaks (`scripts/kwin-tweaks.py`): `AllowTearing=false` and one
window rule that opens Moonlight and the emulators fullscreen, decoration-less, from their
first frame — so a launch goes launcher → game with no window flash. `umbra-session.sh` exports
`KWIN_DRM_NO_DIRECT_SCANOUT=1` as well, so KWin composites fullscreen apps itself. Re-run the
tweaks by hand anytime with `python3 scripts/kwin-tweaks.py`.

> **Exit to desktop**: the power menu has an *Exit to desktop* entry (kiosk installs) that
> writes `$UMBRA_HOME/desktop.flag` and exits; `umbra-session.sh` then starts Plasma once
> instead of the kiosk.

## Configuration

Everything lives in **`$UMBRA_HOME/config.json`** (default `~/.local/share/umbra/config.json`,
override with `UMBRA_HOME=`). It is created on first run from
[`config.example.json`](config.example.json). `~/roms` is the default ROM root; all
`~` paths are expanded.

```json
{
  "mode": "hybrid",
  "room_name": "Living Room",
  "port": 8720,
  "rom_root": "~/roms",
  "moonlight": {
    "enabled": true,
    "host": "192.168.1.50",
    "app": "Steam Big Picture",
    "mac": "aa:bb:cc:dd:ee:ff",
    "port": 47989,
    "label": "DESKTOP PC",
    "flatpak": "com.moonlight_stream.Moonlight"
  },
  "steam": { "enabled": false, "api_key": "", "steam_id": "" },
  "retroarch": {
    "enabled": true,
    "flatpak": "org.libretro.RetroArch",
    "cores_dir": "~/.var/app/org.libretro.RetroArch/config/retroarch/cores",
    "config": ""
  },
  "emulators": {
    "dolphin": "org.DolphinEmu.dolphin-emu",
    "primehack": "io.github.shiiion.primehack",
    "pcsx2": "net.pcsx2.PCSX2",
    "ppsspp": "org.ppsspp.PPSSPP",
    "flycast": "org.flycast.Flycast",
    "azahar": "org.azahar_emu.Azahar"
  },
  "systems": { "ps2": true, "wii": true, "3ds": false },
  "power": { "shutdown": "systemctl poweroff", "reboot": "systemctl reboot", "allow_desktop": true },
  "covers": { "fetch": true },
  "display": { "mode": "1920x1080@60" }
}
```

| Key | What it does |
| --- | --- |
| `mode` | Interface mode. `"hybrid"` (default) shows the Moonlight **PLAY ON PC** tile next to local emulation; `"emulation"` is **emulation only** — no PLAY ON PC tile, no PC status chip, the Streaming settings section is hidden and Moonlight launches are refused. Toggle live from Settings → **Hybrid mode** (or `launcher.py --set mode=emulation`). |
| `room_name` | Top-bar label next to the logo. |
| `port` | HTTP port for the local UI/API (bound to 127.0.0.1). |
| `rom_root` | Folder holding one sub-folder per system (`nes/`, `snes/`, `ps2/`, …). |
| `moonlight.enabled` | Allow Moonlight launches (Settings → *Play on PC*; the tile itself is governed by `mode`). |
| `moonlight.host` / `.app` | Sunshine/GameStream host and the app name to launch. |
| `moonlight.mac` | Optional Wake-on-LAN MAC — enables the wake-packet path when the host is off. |
| `moonlight.port` | TCP port used for the ONLINE probe (default 47989). |
| `moonlight.flatpak` | Flatpak id of Moonlight (override if you use a different build). |
| `steam.enabled` + `api_key` + `steam_id` | Optional: random Steam cover art in the hero tile. `api_key` never leaves the server. |
| `retroarch.cores_dir` / `.config` | Where the `*_libretro.so` cores live; optional `--appendconfig` file. |
| `emulators.*` | Flatpak ids for Dolphin/PrimeHack/PCSX2/PPSSPP/Flycast/Azahar. |
| `systems.<key>` | `false` hides that system and refuses launches (i.e. switch an emulator off). |
| `power.*` | Commands the power buttons run (`shutdown`, `reboot`); `allow_desktop` shows *Exit to desktop*. |
| `covers.fetch` | `false` = never fetch box art from the network. |
| `sgdb.api_key` | Free [SteamGridDB](https://www.steamgriddb.com/profile/preferences/api) API key. When set, every game added to a system gets its title/year looked up automatically and a missing cover is filled with its best 2:3 SteamGridDB grid. Also read from the `SGDB_API_KEY` environment variable. |
| `sgdb.enabled` | `false` = keep the key but skip the automatic SteamGridDB pass. |
| `input.game_menu` | `false` = disable the **Home + Start** in-game menu. |
| `display.mode` | Kiosk: the KWin output mode Umbra pins for the TV on start (default `1920x1080@60`; `""` leaves the desktop's mode alone). Some 4K TVs tear on a 2560x1440 mode and are clean at 1080p — that is why the default is 1080p. |

### Systems and their emulators

| Key | Name | Emulator | Extensions |
| --- | --- | --- | --- |
| `nes` | Nintendo | RetroArch `nestopia` | `.nes .unf .unif` |
| `snes` | Super Nintendo | RetroArch `snes9x` | `.sfc .smc .fig` |
| `n64` | Nintendo 64 | RetroArch `mupen64plus_next` | `.z64 .n64 .v64` |
| `gb` / `gbc` | Game Boy / Color | RetroArch `gambatte` | `.gb .gbc` |
| `gba` | Game Boy Advance | RetroArch `mgba` | `.gba` |
| `genesis` | Sega Genesis | RetroArch `genesis_plus_gx` | `.md .gen .bin .smd` |
| `sms` `gg` `32x` `segacd` | Sega … | RetroArch `genesis_plus_gx` | — |
| `psx` | PlayStation | RetroArch `swanstation` | `.chd .cue .bin .img .pbp .m3u .iso` |
| `saturn` | Sega Saturn | RetroArch `mednafen_saturn` | `.chd .cue .bin .iso` |
| `ds` | Nintendo DS | RetroArch `melonds` | `.nds .dsi .srl` |
| `tg16` | TurboGrafx-16 | RetroArch `mednafen_pce` | `.pce` |
| `atari2600` | Atari 2600 | RetroArch `stella` | `.a26 .bin` |
| `lynx` | Atari Lynx | RetroArch `handy` | `.lnx` |
| `vb` | Virtual Boy | RetroArch `mednafen_vb` | `.vb` |
| `ps2` | PlayStation 2 | PCSX2 (flatpak) | `.iso .chd .bin .img .cso .zso .mdf` |
| `gamecube` / `wii` | GameCube / Wii | Dolphin (`io.github.shiiion.primehack` for *Metroid Prime Trilogy*) | `.iso .rvz .gcm .ciso .wbfs .wad` |
| `dreamcast` | Dreamcast | Flycast (flatpak) | `.chd .cdi .gdi .cue` |
| `psp` | PSP | PPSSPP (flatpak) | `.iso .cso .pbp` |
| `3ds` | Nintendo 3DS | Azahar (flatpak) | `.3ds .cci .cxi .cia` |

Run `python3 launcher.py --list-systems` to see this list with the on/off state for your config.

## Settings in the UI

Settings (from the home screen) is a controller-navigable screen containing:

- **Theme** — 21 themes, live preview while you move across them.
- **Streaming (Moonlight)** — toggle *Play on PC* on/off, *Test connection* (TCP probe of the host).
- **Systems & emulators** — one chip per system; tap to switch its emulator on or off
  (the library and the systems grid update immediately).
- **Edit configuration…** — a form for room name, Moonlight host/app/port/MAC, ROM folder and
  the optional Steam fields (type with a keyboard or from a browser — see below).
- **Artwork** — SteamGridDB status (ON when an API key is set) — the key itself goes in *Edit configuration…*.
- **System** — host diagnostics and *Rescan library*.

### Editing from a laptop/browser

The server binds `127.0.0.1` only. To use the Settings form from another machine, forward the
port over SSH (no config change required):

```bash
ssh -N -L 8720:127.0.0.1:8720 user@umbra-box
# then open http://127.0.0.1:8720/ → Settings → Edit configuration…
```

## CLI

```
launcher.py                start the UI (GTK4/WebKit window + HTTP server)
launcher.py --web-only     only the HTTP server (development / headless configuration)
launcher.py --print-config print the effective config (the Steam API key is masked)
launcher.py --set k=v ...  set one or more config values (dotted paths, JSON-ish values)
launcher.py --list-systems list systems + on/off state
```

```bash
python3 launcher.py --set moonlight.host=192.168.1.50 moonlight.app="Steam Big Picture"
python3 launcher.py --set systems.ps2=false systems.3ds=false
python3 launcher.py --set room_name="Den" rom_root=/mnt/games
python3 launcher.py --set moonlight.mac=aa:bb:cc:dd:ee:ff
```

## HTTP API (localhost only)

| Method | Path | Body / result |
| --- | --- | --- |
| `GET` | `/api/state` | Everything the UI needs: library, busy state, host online, `systems_all`, `config` (secrets masked). |
| `GET` | `/api/config` | Full effective config (Steam API key masked as `api_key_set: true/false`). |
| `POST` | `/api/config` | `{"patch": {"moonlight": {"host": "…"}, "systems": {"ps2": false}}}` — deep-merged, saved, library rebuilt live. |
| `POST` | `/api/test-host` | `{"ok": true, "online": false}` — immediate TCP probe of `moonlight.host`. |
| `POST` | `/api/launch` | `{"kind": "moonlight"}` or `{"kind": "game", "system": "nes", "rom": "Game.nes"}`. |
| `POST` | `/api/cancel` | Cancels a pending Moonlight wake / launch. |
| `POST` | `/api/theme` | `{"theme": "ps2"}` — persists the theme. |
| `POST` | `/api/rescan` | Rebuild the library and re-fetch missing covers. |
| `POST` | `/api/power` | `{"action": "shutdown" | "restart" | "desktop"}`. |
| `GET` | `/api/art?system=&rom=&offset=&limit=&q=` | Paged SteamGridDB artwork candidates for one game: `{enabled, query, total, offset, limit, has_more, items:[{url, thumb, w, h, game}]}` (default 15 per page). `q` overrides the search title. |
| `POST` | `/api/art/use` | `{"system": "gba", "rom": "…", "url": "…"}` — download that artwork and set it as the game's cover (locks it from the auto pass). |
| `POST` | `/api/art/refetch` | `{"system": "gba", "rom": "…", "title": "…"}` — re-run the SteamGridDB lookup (metadata + best cover) for that game. |
| `POST` | `/api/meta` | `{"system": "gba", "rom": "…", "title": "…", "year": "…"}` — manual metadata edit (the automatic pass leaves it alone afterwards). |
| `GET` | `/api/ping` | `{"ok": true, "version": "0.1.0-beta"}`. |

## Agentic setup (an AI agent over SSH)

`docs/AGENT.md` is the machine-oriented runbook: exact commands, the config schema, how to
verify each step, and the pitfalls (browser cache, WoL, flatpak overrides, kiosk restart).
Short version:

```bash
git clone https://github.com/ExtraSharpLEGO/umbra.git ~/umbra && cd ~/umbra
./scripts/install.sh --yes --moonlight-host <PC_IP> --roms ~/roms --room "<Room>"
python3 launcher.py --set moonlight.mac=<PC_MAC> moonlight.app="Steam Big Picture"
python3 launcher.py --set systems.ps2=false systems.wii=false        # turn emulators off
curl -s http://127.0.0.1:8720/api/state | python3 -m json.tool | head  # verify
```

## Themes

21 themes ship in `static/themes.css`; switch them in Settings → Theme, with `t`/`T` on a
keyboard, or `POST /api/theme {"theme": "…"}`:

`umbra` **Umbra Signature** (default, violet) · `carbon` Carbon · `crt` Phosphor · `synthwave`
Sunset Grid · `switch` Switch · `wii` Wii · `xmb` Cross Media Bar (PSP/PS3) · `blades` Xbox 360 ·
`indigo` GameCube · `snes` SNES · `win95` Windows 95 · `amethyst` Amethyst · `gameboy` Game Boy ·
`atari` Atari · `beige` Beige Box · `nes` NES · `ps1` PlayStation 1 · `n64` N64 · `ds` Nintendo DS ·
`ps2` PlayStation 2 · `xbox` Xbox.

The systems grid draws the console as a CSS-3D model (voxel-block style) that spins only while
it is the focused card and eases back to its rest pose when you leave.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `PC OFFLINE` even though the PC is on | Check `moonlight.host` / `moonlight.port` (default 47989). ICMP may be blocked — Umbra uses a TCP probe, not ping. |
| Moonlight never wakes the PC | Set `moonlight.mac` (WoL magic packet is sent to `255.255.255.255` and the host's /24 broadcast). Wake-on-LAN must be enabled in the PC's BIOS/NIC. |
| "Requested filename does not exist" from PCSX2 | `flatpak override --user --filesystem=home:ro net.pcsx2.PCSX2` |
| Dolphin fails with `qt.qpa.xcb` / no display | `flatpak override --user --socket=wayland org.DolphinEmu.dolphin-emu` and run inside a session with `DISPLAY` (kiosk/Xwayland provides it). |
| Covers don't appear | `covers.fetch` must be true and the box needs internet for `raw.githubusercontent.com`; then Settings → *Rescan library*. |
| UI shows old styles after editing static files | The WebKit kiosk caches files: restart the launcher (`kill $(pgrep -f launcher.py)`) or reload the page in a browser. |
| No controller detected | The Gamepad API only sees a pad after its first button press — press any button. `pad_present` in `/api/state` tells whether Linux sees a pad. |
| Kiosk doesn't start | Check `$UMBRA_HOME/logs/launcher.out` and `launcher.log`; make sure the display manager autologins the right user and session `umbra.desktop`. |

## Project layout

```
launcher.py                 HTTP server + API + GTK4/WebKit window (single file)
config.example.json         template for $UMBRA_HOME/config.json
static/                     index.html, app.js, style.css, themes.css, motion.css, fonts/, brand/
scripts/install.sh          installer (deps, flatpaks, data dir, config, kiosk session)
scripts/umbra-session.sh    Wayland session entry (kwin_wayland kiosk, or Plasma after "Exit to desktop")
scripts/umbra-kiosk.sh      runs launcher.py inside the kiosk session
extras/retroarch.cfg        RetroArch appendconfig template (hotkeys, savestates)
extras/umbra-wayland-session.desktop
docs/AGENT.md               agent runbook (setup + reconfiguration over SSH)
docs/media/                 screenshots used in this README
tests/test_config.py        stdlib unittest suite for the config layer (python3 -m unittest)
```

## Contributing

Issues and pull requests are welcome from anyone — fork, branch, make the change and open a PR.
`main` is protected: CI must pass and **only the maintainer's review/approval can merge a PR**
(`.github/CODEOWNERS`). See [CONTRIBUTING.md](CONTRIBUTING.md) for the ground rules (config-driven,
no personal data, no build step) and the check commands.

## Credits & license

- Code and UI: **Umbra** contributors. MIT — see [LICENSE](LICENSE).
- Brand assets in `static/brand/` are part of the project (wordmark + app icon).
- Fonts (bundled in `static/fonts/`): Bebas Neue, Barlow Condensed, Inter, Press Start 2P,
  VT323 — all SIL Open Font License.
- Box art: fetched on demand from [libretro-thumbnails](https://github.com/libretro-thumbnails)
  (content belongs to its respective owners).
- Umbra is an independent project: not affiliated with Nintendo, Sony, Sega, Microsoft or
  Moonlight/Sunshine. Bring your own legally owned games.
