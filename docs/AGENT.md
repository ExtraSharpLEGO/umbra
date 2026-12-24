# UMBRA — agent runbook

For an AI agent or a human automating **Umbra** on a Linux box (locally, or over SSH).
Human-facing docs are in [../README.md](../README.md).

Umbra is a single-process Python launcher (`launcher.py`) that serves a local web UI + JSON API
on `127.0.0.1:<port>` and shows it in a GTK4/WebKit window (kiosk) or a browser (`--web-only`).
**All behaviour is driven by one file: `$UMBRA_HOME/config.json`.**

## 0. Ground rules

- Never hard-code an IP/MAC/path into the repo or the static assets — every install has its own
  `config.json`. Use `--set`, `POST /api/config`, or edit `config.json`.
- `UMBRA_HOME` defaults to `~/.local/share/umbra`. Override with the env var if the box keeps
  its data elsewhere.
- The HTTP API binds to `127.0.0.1` only. From a workstation use an SSH tunnel:
  `ssh -N -L 8720:127.0.0.1:8720 user@box`.
- Don't restart the launcher while a game/stream is running (`/api/state` → `busy != null`).
- The kiosk WebKit window caches `static/*`; restart the launcher to pick up frontend edits.

## 1. Discover the box

```bash
ssh user@box
uname -a; cat /etc/os-release | head -3          # expect Fedora/Bazzite, or any distro
python3 --version                                 # >= 3.8
python3 -c 'import gi; gi.require_version("Gtk","4.0"); gi.require_version("WebKit","6.0"); print("gtk+webkit ok")'
flatpak --version || true
echo "$XDG_CURRENT_DESKTOP $WAYLAND_DISPLAY"      # kiosk path expects a Wayland compositor
```

Kiosk expectations (validated on Bazzite 45 + KDE): a display manager with autologin
(`/etc/plasmalogin.conf` or `/etc/sddm.conf`), `kwin_wayland`, `startplasma-wayland`.

## 2. Install

```bash
git clone https://github.com/ExtraSharpLEGO/umbra.git ~/umbra && cd ~/umbra
./scripts/install.sh --yes \
  --moonlight-host 192.168.1.50 \
  --moonlight-app "Steam Big Picture" \
  --room "Living Room" \
  --roms ~/roms
# add --emulators to install RetroArch/Dolphin/PCSX2/PPSSPP/Flycast/Azahar/PrimeHack
# add --kiosk to install the Wayland session + autologin + sudoers power rules
```

`install.sh` is idempotent: it checks python deps, flatpak apps, creates
`$UMBRA_HOME/{logs,covers,config}`, copies `extras/retroarch.cfg` to
`$UMBRA_HOME/config/retroarch.cfg`, writes `config.json` from `config.example.json` if missing,
and applies the flags with `launcher.py --set …`.

## 3. Configure (no code edits)

```bash
cd ~/umbra
python3 launcher.py --print-config | head -40                 # effective config (key masked)
python3 launcher.py --list-systems                            # on/off per system
python3 launcher.py --set moonlight.host=192.168.1.50 \
    moonlight.app="Steam Big Picture" moonlight.mac=aa:bb:cc:dd:ee:ff \
    room_name="Living Room" rom_root=/mnt/roms
python3 launcher.py --set systems.ps2=false systems.3ds=false # switch emulators off
python3 launcher.py --set steam.enabled=true steam.steam_id=7656… steam.api_key=XXXX
python3 launcher.py --set power.shutdown="systemctl poweroff"
```

`--set` values are parsed as JSON when possible (`false`, numbers) otherwise as strings.
Dotted paths: `moonlight.host`, `systems.nes`, `retroarch.cores_dir`, `covers.fetch`, …

### From the running app (same effect)

```bash
curl -s http://127.0.0.1:8720/api/config -H 'Content-Type: application/json' \
     -d '{"patch":{"moonlight":{"host":"192.168.1.50"},"systems":{"ps2":false}}}'
curl -s -X POST http://127.0.0.1:8720/api/test-host -d '{}'   # -> {"ok":true,"online":false}
curl -s -X POST http://127.0.0.1:8720/api/rescan -d '{}'      # rebuild library + covers
curl -s http://127.0.0.1:8720/api/state | python3 -m json.tool | head -60
```

The Settings screen in the UI exposes the same: **Hybrid mode** (interface mode, see below),
Moonlight on/off, *Test connection*, a chip per system (toggle emulator on/off), and
*Edit configuration…* (a form for room name, host, app, port, MAC, ROM root, Steam fields).

**Metadata + artwork (SteamGridDB, 0.2.7-beta).** Config block `sgdb: {enabled: true, api_key: ""}`
(env fallback `SGDB_API_KEY`; `config_public()` returns `api_key_set` only). With a key:
`ensure_metadata()` (auto thread at startup and on `/api/rescan`, also kicked by a config patch that
touches `sgdb.*`) walks every enabled system's files, and for each game without `sgdb_id` in
`library.json` (`META_PATH`) does `GET /search/autocomplete/<clean_title>` → best name match
(difflib, score ≥ 0.6) → stores `sgdb_id`, `sgdb_name`, `year` (from `release_date`), and `title`
when it normalises to the same string; a game without a cover also gets the best portrait grid
(`GET /grids/game/<id>?types=static&mimes=image/jpeg,image/png,image/webp&nsfw=false`, aspect
0.45–0.85, closest to 2:3, ≥600px preferred) downloaded via `set_cover_from_url()` →
`normalize_cover()` → `covers/<sys>/<md5(rom)[:10]>.png`. A miss is stored as `miss: <ts>` and not
retried for 7 days (`SGDB_MISS_TTL`). `manual: true` (set by `POST /api/meta`) or `cover_manual`
(set by `POST /api/art/use`) keeps the auto pass off that game. Requests are throttled to one per
~1.05 s (SGDB rate limits). `GET /api/art?system&rom&offset&limit(15)&q` returns one page of
candidates (cached 10 min per query in `_art_cache`); `POST /api/art/refetch` re-runs lookup +
best-cover for one game. The UI: **select (A) / click on a card opens the game editor view**
(`view='game'`, `renderGame()` — cover preview, title/year inputs, Save metadata, Re-fetch artwork,
artwork search box, `.art-grid` with 15 tiles/page; scrolling the grid or focusing the last 3
tiles calls `loadArt(false)` for the next page; clicking a tile posts `/api/art/use`).

**Interface modes — `mode` (`hybrid` | `emulation`).** `hybrid` (default) = the home screen has
both the Moonlight **PLAY ON PC** tile and the local emulation **GAMES** tile. `emulation` =
emulation only: no PLAY ON PC tile (a single full-width GAMES tile, home focus defaults to it),
no PC status chip in the top bar, the *Streaming (Moonlight)* settings section is hidden, the
server never probes the host (`state.host.online` is always false) and
`POST /api/launch {"kind":"moonlight"}` answers 400-style `{"error": "Emulation-only mode — …"}`.
`state.mode` carries the value; a mode change bumps `state.rev` so the page re-renders even when
the config was changed from the shell (`launcher.py --set mode=emulation`).

## 4. ROM folders

`rom_root` holds one folder per system key (`nes/ snes/ n64/ gb/ gbc/ gba/ genesis/ psx/ ps2/
gamecube/ wii/ dreamcast/ psp/ ds/ saturn/ …`). File extensions per system are in the README
table and in `SYSTEMS` in `launcher.py`. After adding files: `POST /api/rescan` (or Settings →
*Rescan library*). Covers are keyed by `md5(filename)[:10]`, so renaming a ROM invalidates its
art (rescan re-fetches).

## 5. Run & verify

```bash
# Headless check (no window needed) — good over SSH
UMBRA_HOME=~/.local/share/umbra python3 ~/umbra/launcher.py --web-only &
curl -s http://127.0.0.1:8720/api/ping          # {"ok": true, "version": "0.1.0-beta"}
curl -s http://127.0.0.1:8720/api/state | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d["room_name"], [(s["key"],s["count"]) for s in d["systems"]])'
```

Visual check from a workstation:

```bash
ssh -N -L 8720:127.0.0.1:8720 user@box &
# open http://127.0.0.1:8720/ in a browser (or a headless browser via CDP)
```

Kiosk check on the TV: take a screenshot on the box itself (e.g. KDE's
`org.kde.KWin.ScreenShot2` / `spectacle -b -f -o shot.png` with
`WAYLAND_DISPLAY=wayland-0 XDG_RUNTIME_DIR=/run/user/1000`).

Restart the kiosk after config/code changes: `kill $(pgrep -f 'umbra/launcher.py' | head -1)`
and the display manager's autologin/relogin restarts it (on Bazzite: plasmalogin relogins).

## 6. Claim / trigger checks (what "good" looks like)

- `/api/state` → `config.moonlight.host` equals what you set; `systems` only lists enabled
  systems that actually contain files; `systems_all` carries the enabled flags.
- `POST /api/launch {"kind":"game","system":"nes","rom":"<file>"}` returns `{"ok":true}` and
  `/api/state` shows `busy.kind == "game"` while the emulator runs; a disabled system returns
  `{"error":"That system is disabled in Settings."}`.
- `POST /api/launch {"kind":"moonlight"}` with an unset `moonlight.host` shows the notice
  "Moonlight is not configured — add your streaming host in Settings." and never spawns anything.

## 7. Pitfalls (learned the hard way)

| Pitfall | Detail |
| --- | --- |
| ICMP may be blocked on the streaming PC | Umbra never pings; the online probe is `TCP connect` to `moonlight.port` (47989). |
| Wake-on-LAN | Needs `moonlight.mac`; packets go to `255.255.255.255` and the /24 broadcast of `moonlight.host`. BIOS/NIC WoL must be on. |
| PCSX2 can't see ROMs | `flatpak override --user --filesystem=home:ro net.pcsx2.PCSX2` |
| Dolphin: `qt.qpa.xcb: could not connect to display` | `flatpak override --user --socket=wayland org.DolphinEmu.dolphin-emu`, and launch from a session with `DISPLAY` (kiosk/Xwayland provides it). |
| PCSX2 first-run wizard blocks `-nogui` | Set `[UI] SetupWizardIncomplete = false` and `[Filenames] BIOS = <bios>.bin` in `~/.var/app/net.pcsx2.PCSX2/config/PCSX2/inis/PCSX2.ini`. |
| RetroArch needs cores | `~/.var/app/org.libretro.RetroArch/config/retroarch/cores/*_libretro.so` (core installer in RetroArch, or flatpak core packages). `retroarch.cores_dir` if elsewhere. |
| WebKit caches static files | Restart the launcher after editing `static/*`. In a browser tunnel use `Network.setCacheDisabled`. |
| GTK4 has no `set_fullscreen()` | The code calls `win.fullscreen()` after `win.present()` — keep that order. |
| Gamepad API sees nothing until first press | WebKit marks initial pads invisible; press a button once. |
| `pkill -f` over SSH | Can match the remote shell and kill your own session — use `pgrep -f … | head -1` + `kill`. |
| Kiosk vs desktop | `power.allow_desktop` + the `Exit to desktop` menu writes `$UMBRA_HOME/desktop.flag`; `umbra-session.sh` then starts Plasma once. |

## 8. File map

```
launcher.py          config layer + library/covers + launch + HTTP API + GTK window
static/app.js        UI (views, focus nav, gamepad, settings, config editor)
static/themes.css    21 themes        static/style.css + motion.css  layout + motion
static/brand/        logos (wordmark white/purple + app icon)      static/fonts/  bundled fonts
scripts/install.sh   installer        scripts/umbra-session.sh|umbra-kiosk.sh  kiosk session
scripts/kwin-tweaks.py  KWin tweaks (AllowTearing=false + one fullscreen window rule)  scripts/emu-perf.py  1080p emulator + Moonlight profile
extras/              retroarch.cfg template + wayland session .desktop
```
