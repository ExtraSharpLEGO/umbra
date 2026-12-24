# Changelog

## 0.2.7-beta — 2026-12-24

### Added — SteamGridDB metadata + artwork, automatic for every game as it is added
- New `sgdb` config block (`enabled`, `api_key`; env fallback `SGDB_API_KEY`). With a free
  SteamGridDB API key every game added to an enabled system is looked up automatically: the title is
  matched on SteamGridDB, `year` comes from its release date, and a game without a cover gets its
  best 2:3 SteamGridDB grid as artwork (normalised to the usual 600x800 tile). Runs in the background
  on startup, on *Rescan library*, and whenever `sgdb.*` is patched — one request per second, misses
  cached for 7 days, so it never stalls the launcher.
- Hand-edited games (`POST /api/meta`) and hand-picked covers (`POST /api/art/use`) are flagged
  `manual` / `cover_manual` and the automatic pass never overwrites them.
- New API: `GET /api/art?system=&rom=&offset=&limit=&q=` (paged SteamGridDB artwork candidates,
  15 per page, `q` overrides the search name), `POST /api/art/use`, `POST /api/art/refetch`,
  `POST /api/meta`.
- Settings → **Artwork** shows the SteamGridDB status; the key goes in *Edit configuration…*.

### Added — Select a game to edit its metadata and artwork
- **Select (A) / click on a game card now opens the game screen** instead of launching straight
  away: a cover preview, editable **Title** + **Year**, **Save metadata**, **Re-fetch artwork**
  (SteamGridDB lookup for whatever is in the title field), an artwork search box, and a paged
  artwork gallery — 15 candidates per page, the next 15 load as you scroll the grid (or step the
  d-pad onto the last row); picking a tile sets it as the cover immediately. **Play** is the
  default-focused button, so A-A still starts the game.
- Card meta line now shows the year picked up from SteamGridDB when there is one.

## 0.2.6-beta — 2026-12-24

### Changed — the home strip is now **Recently Played** instead of Top Picks
- The strip under the hero tiles lists the games you actually played, newest first — straight from
  the launcher's own `recent.json` history (written on every game exit, last 12), instead of the
  old one-or-two-covers-per-system "Top Picks" selection.
- Each card's meta line shows when it was played (`just now`, `42m ago`, `3h ago`, `2d ago`; a date
  past a week). Games without box art still fall back to the title monogram.
- History entries whose game or system is no longer in the library (system switched off, ROM
  removed) are skipped; on a fresh install with no history the strip is simply hidden.

## 0.2.5-beta — 2026-12-24

### Added — Hybrid mode setting (hybrid vs emulation-only interface)
- New config key **`mode`**: `"hybrid"` (default — the Moonlight **PLAY ON PC** tile next to the
  local-emulation **GAMES** tile) or `"emulation"` (**emulation only**). Toggle it in
  Settings → **Interface → Hybrid mode**, with `launcher.py --set mode=emulation`, or through
  `POST /api/config {"patch":{"mode":"emulation"}}`.
- Emulation-only mode reconfigures the home screen: no PLAY ON PC tile — one full-width GAMES
  tile (focus defaults to it) above the SETTINGS/POWER row; the PC status chip disappears from
  the top bar; the *Streaming (Moonlight)* settings section and the Moonlight host/app rows are
  hidden; the server skips the host ONLINE probe (`state.host.online` stays false) and refuses
  `POST /api/launch {"kind":"moonlight"}` with *"Emulation-only mode — turn Hybrid mode on in
  Settings to stream from your PC."* (`_run_moonlight` checks it too).
- `state.mode` carries the active mode; the mode is mixed into `state.rev` so a mode switch from
  the shell re-renders the page on the next poll. Aliases (`emulation_only`, `emu`, `false`, …)
  normalise to `emulation`; anything else falls back to `hybrid`.
- Existing installs pick up the default (`hybrid`) without editing `config.json`.

## 0.2.4-beta — 2026-12-24

### Fixed — screen tearing (tear band at the bottom under motion)
- The kiosk drove the 4K TV at a custom **2560x1440@60** CVT mode; that is where the tear band
  showed up. At **1920x1080@60** it is gone (same stream, same emulator, same session — only the
  output mode changed, confirmed on the TV). New config key **`display.mode`** (default
  `1920x1080@60`): on start the launcher reads the outputs with `kscreen-doctor -o` and switches
  any connected output that is on another mode to the configured one (`display: HDMI-A-1 mode
  … -> 1920x1080@60.00` in the launcher log). Set it to `""` to leave the desktop's own mode alone.
- What did **not** fix it (each tested live, tear persisted): KWin `AllowTearing=false`,
  Moonlight vsync + frame pacing, and `KWIN_DRM_NO_DIRECT_SCANOUT=1`. All three are kept anyway —
  they are the right settings, and they make the tear harder to hit — but the display mode is the
  actual fix.

### Added — seamless launches: no more startup window flash
- New `scripts/kwin-tweaks.py` (idempotent, `.umbra-bak` backups). It writes two KWin settings:
  - `~/.config/kwinrc` → `[Compositing] AllowTearing=false` (no async flips for fullscreen apps,
    KWin 6 ships the opposite as its default);
  - `~/.config/kwinrulesrc` → one window rule that forces Moonlight and the emulator flatpaks
    (matched by Wayland app_id: `moonlight|dolphin|primehack|pcsx2|ppsspp|flycast|azahar|retroarch`)
    **fullscreen with decorations off from their very first frame**. Launching a game used to
    flash a small window with a title bar over the launcher (Dolphin ~40 % of the screen,
    Moonlight's "Starting Steam Big Picture…" ~60 %) before the app went fullscreen; now the
    first frame already fills the display. Verified with screenshot bursts of Moonlight and
    Dolphin launches.
  - a running KWin is told to reload via `busctl --user call org.kde.KWin /KWin org.kde.KWin reconfigure`.
- `install.sh --kiosk` runs it automatically; `umbra-session.sh` also exports
  `KWIN_DRM_NO_DIRECT_SCANOUT=1` so KWin composites fullscreen apps itself.

### Fixed — emulators couldn't read the ROM folder
- `install.sh --emulators` now grants every emulator flatpak read-only access to `rom_root`
  (`flatpak override --user --filesystem=<rom_root>:ro`). Without it Dolphin opened with *"The
  specified file … does not exist"* over the still-visible launcher and exited after ~29 s.

### Also
- `scripts/emu-perf.py` sets Moonlight's **`vsync=true`** and **`framepacing=true`** as well
  (its stream resolution and bitrate are still left alone), so a fresh install gets the same
  client video settings.
- CI compiles `scripts/emu-perf.py` and `scripts/kwin-tweaks.py` in the syntax-check step.

## 0.2.3-beta — 2026-12-22

### Fixed — power menu "Shut down" / "Restart" did nothing
- The confirm button ("Shut down now" / "Restart now") carried the same `action: 'power'` as the menu
  entry, so choosing it just re-opened the confirm dialog — `/api/power` was never called (the
  launcher log showed no `power shutdown` line at all). The confirm item now uses its own action
  (`power-do` → `doPower(...)`).
- `do_power()` ran `systemctl poweroff` unprivileged: in the bare kwin kiosk session there is no polkit
  agent, so it was refused. It now tries `sudo -n` first (the installer adds a NOPASSWD rule for
  `/usr/bin/systemctl poweroff|reboot|suspend`), falls back to plain `systemctl`, and logs each attempt
  with its exit code (`power: ran …` or `power: … rc=1 …`). On boxes with `~/clean_poweroff.sh`
  (graceful Moonlight disconnect first) that is tried first for shutdown.
- Verified on the box with `power.shutdown` pointed at a harmless command: Home hold 2 s → Shut down →
  Shut down now → `power shutdown` in the log → command executed; the real commands are listed in
  `sudo -n -l`.

## 0.2.2-beta — 2026-12-22

### Corrected — Moonlight stream resolution
- 0.2.1 pinned the Moonlight client to 1920x1080 on the theory that the box's display was 1080p. It
  isn't: the box drives a 4K TV at **2560x1440** (KWin custom mode) and the host PC's monitor is
  **1440p**, so a 2560x1440 stream is 1:1 through the whole chain. The override is removed
  (`scripts/emu-perf.py` no longer touches Moonlight) and the client is back on 2560x1440@60.
- An A/B run with the same synthetic d-pad motion in the host UI (~16 fps of actual screen change)
  gave the same stream stats at 1080p and 1440p: host-processing max ~233 ms (a per-session startup
  spike), min/avg 3.4–4.9 / 4.8–6.4 ms, 0 % dropped, 1 ms network, decode 0.4 ms, render 2.2 ms — so
  resolution was not the lag source.
- The lag most likely came from the launcher page itself: since 0.2.0 it polled `/api/state` every
  300 ms and re-wrote the DOM (full-screen blurred UI) even while a game/stream window covered it —
  i.e. a 1440p repaint every 300 ms competing with the stream on the iGPU. Since 0.2.1 the page skips
  DOM updates and polls at 800 ms while covered (menu/direction events still arrive via `/api/nav`).
- `terminate_tree()` no longer sends a second SIGTERM to processes that already got the group signal
  (Moonlight treated the double signal as "exit immediately" and skipped its stats block on quit).

## 0.2.1-beta — 2026-12-22

### Fixed — launcher page burning GPU behind a stream
- The launcher page polls `/api/state` every 300 ms and re-wrote the DOM (full-screen blurred UI) even
  while a game or stream window covered it. It now skips DOM updates and polls at 800 ms while the
  page is covered (menu / direction events arrive instantly on `/api/nav`, so nothing waits on the
  poll). *(0.2.1 also pinned Moonlight to 1080p — that was wrong, see 0.2.2.)*

### Fixed — "Back to stream" / in-game menu flip reliability
- Opening the menu during a Moonlight stream now reliably puts the Umbra window in front:
  `window_action()` verifies the compositor actually honoured the request (~0.45 s later) and falls
  back to a **KWin script** (`busctl ... org.kde.KWin /Scripting`) that sets the launcher as the active
  window — or minimises it again on *Back to game/stream*. The page also re-asserts `present` when the
  menu modal opens (`POST /api/window`).
- `POST /api/game-menu {"action":"resume"}` now clears `busy.menu` for Moonlight streams too (it only
  did for local games, leaving a stale menu flag on the stream).

## 0.2.0-beta — 2026-12-22

Controller-complete, low-latency, 1080p build. Everything below since 0.1.0-beta.

### Added — 1080p performance profile (`scripts/emu-perf.py`)
- Per-emulator config profile so every system boots at **1920x1080 fullscreen** with sensible
  internal resolutions for modest hardware: RetroArch (fullscreen 1080p, vsync, threaded video, no
  shaders, non-integer scaling, N64 960x720), Dolphin + PrimeHack (Vulkan, 2x IR, vsync, fast depth
  calc, async ubershaders, no pause on focus loss), PCSX2 (auto/Vulkan renderer, 2x upscale, vsync),
  PPSSPP (Vulkan, 4x PSP resolution), Flycast (1080p render resolution, fullscreen).
- `scripts/install.sh` applies it automatically; re-run `scripts/emu-perf.py` anytime (`--dry-run`,
  `--show`); it backs up each emulator config to `*.umbra-bak` first and is idempotent.

### Fixed — quitting an emulator left it running
- `Quit game` / `Stop streaming` now terminates the **whole process tree** (the process group *and*
  every descendant, with a SIGTERM → SIGKILL sweep). `flatpak run` starts the real emulator through
  `bwrap`; a plain group signal killed the wrapper and left the emulator (PrimeHack/Dolphin) alive.

### Added — in-game menu (Home + Start)
- **Press Home (Guide / PS) + Start** while a game is running — or while a Moonlight stream is
  active — to bring the launcher back with a two-item menu: *Back to game* (default) / *Quit game*,
  or *Back to stream* / *Stop streaming* for Moonlight.
- Works on **Xbox, PlayStation, Switch Pro and 8BitDo controllers**: the launcher watches the kernel
  input devices for `BTN_MODE` / `KEY_HOME` / `KEY_HOMEPAGE` (Home) and `BTN_START` (Start), so no
  per-emulator hotkey configuration is needed. The two presses just have to land within 0.8 s of each
  other, in either order.
- Config key `input.game_menu` (default `true`) switches it off. New endpoint `POST /api/game-menu`
  `{action: quit|resume|open}` for scripting; `busy.menu` / `busy.menu_seq` appear in `/api/state`
  while the menu is open.

### Added — d-pad navigation that works on every controller
- D-pad directions are read from the kernel input devices (evdev) — hat axes (`ABS_HAT0X/Y`, how
  8BitDo Ultimate 2 / Switch Pro / many pads report their d-pad) *and* `BTN_DPAD_*` buttons — plus
  the left stick, and pushed to the page over a long-poll (`GET /api/nav?since=<seq>`) with
  420 ms / 150 ms auto-repeat. WebKitGTK never reports hat-axis d-pads through the Gamepad API, so
  the 8BitDo d-pad did nothing before.
- Directions are ignored while a game/stream covers the launcher, and live again inside the in-game
  menu. `/api/state` reports `nav: {seq, bridge}`.

### Changed — heavier reliability + less input lag
- The evdev watcher no longer sleeps 0.4 s per loop (device rescan moved to a 1.5 s timer, `select()`
  wakes on the event): hat press → navigation state measured 2–4 ms (was up to ~400 ms). Auto-repeat
  tick 50 → 20 ms; the page polls state every 300 ms instead of 900 ms; Home + Start pushes a `menu`
  event over `/api/nav` so the in-game menu opens immediately.
- **Power menu = hold Home 2 s** (Start and Y no longer open it — Start is half of the in-game-menu
  combo and opened the power menu by accident). Ignored during games/streams; Settings → Controller
  and the footer hint show both shortcuts.
- **Settings → Controller** shows the connected pad and its own shortcuts (8BitDo/Xbox: Guide + Start,
  PlayStation: PS + Options, Switch Pro: HOME + Plus).

### Fixed — settings navigation with a controller
- Row-based focus navigation: up/down always move exactly one visual row (theme grid → Streaming →
  system chips → buttons), left/right walk a row — no more long-distance jumps that skipped rows.
- Toggling a system chip, Moonlight or Test connection updates Settings in place (no rebuild, no
  scroll jump); theme selection updates the ACTIVE badge in place; rebuilds keep scroll + focus.
- Modals scope focus to their own items; d-pad auto-repeat is gentler (420/150 ms).

### Added — in-game menu (Home + Start)
- **Press Home (Guide / PS) + Start** while a game is running — or while a Moonlight stream is
  active — to bring the launcher back with a two-item menu: *Back to game* (default) / *Quit game*,
  or *Back to stream* / *Stop streaming* for Moonlight. Quit terminates the emulator's whole process
  group (flatpak sandbox included); Back minimizes the launcher so the game gets focus again.
- Works on **Xbox, PlayStation, Switch Pro and 8BitDo controllers**: the launcher watches the kernel
  input devices for `BTN_MODE` / `KEY_HOME` / `KEY_HOMEPAGE` (Home) and `BTN_START` (Start), so no
  per-emulator hotkey configuration is needed. The two presses just have to land within 0.8 s of each
  other, in either order.
- Config key `input.game_menu` (default `true`) switches it off. New endpoint `POST /api/game-menu`
  `{action: quit|resume|open}` for scripting; `busy.menu` / `busy.menu_seq` appear in `/api/state`
  while the menu is open.

### Changed — power menu on Home hold
- The **power menu is no longer bound to Start or Y** (Start is half of the Home + Start in-game
  menu combo, so it was opening the power menu by accident). It now opens only when **Home is held
  on its own for 2 seconds** with the launcher on screen (during a game/stream the hold is ignored —
  Home + Start remains the in-game menu). Detected in the launcher's evdev watcher and pushed to the
  page as a `power` event on `/api/nav`; the footer hint now reads `HOME · Hold 2s · Power`;
  Settings → Controller documents both shortcuts.

### Changed — responsiveness + controller guide
- **Settings → Controller** shows the connected pad and its own in-game-menu shortcut (8BitDo/Xbox:
  Guide + Start, PlayStation: PS + Options, Switch Pro: HOME + Plus), plus a one-line reminder that it
  works during games and Moonlight streams.
- **Less input lag**: the evdev watcher no longer sleeps 0.4 s per loop (device rescan moved to a 1.5 s
  timer, `select()` wakes on the event) — hat press → navigation state measured 2–4 ms; auto-repeat
  tick 50 → 20 ms; the page polls state every 300 ms instead of 900 ms; Home + Start pushes a `menu`
  event over `/api/nav` so the in-game menu opens immediately instead of on the next state poll.

### Fixed — d-pad navigation (all controllers)
- **The 8BitDo / Switch Pro / hat-axis d-pad now navigates.** WebKitGTK never reports a d-pad that
  comes in as an ABS_HAT0X/Y hat (8BitDo Ultimate 2 in XInput mode has no BTN_DPAD_* keys at all), and
  its axis mapping folds trigger axes onto the stick axes. The launcher's evdev watcher now reads the
  d-pad (hat axes *and* `BTN_DPAD_*` buttons) and the left stick directly, and pushes directions to
  the page over a long-poll (`GET /api/nav?since=<seq>`), with 420 ms / 150 ms auto-repeat. `/api/state`
  reports `nav: {seq, bridge}`; when the bridge is active the page stops reading directions from the
  Gamepad API (buttons/actions still come from it).
- Directions are ignored while a game or stream covers the launcher (so the game's own d-pad can't
  shift the UI behind it) and are live again inside the in-game menu.

### Fixed / Changed — controller navigation
- **Settings is now navigable top-to-bottom with the d-pad.** Navigation is row-based: up/down always
  move exactly one visual row (theme grid → Streaming rows → system chips → action buttons) and
  left/right walk a row; it no longer jumps across the page by raw distance (which skipped the
  Streaming rows and bounced between the bottom buttons).
- **Scrolling stays put.** Toggling a system chip, switching Moonlight or testing the host updates the
  Settings screen in place (no rebuild, no jump to the top); theme selections update the ACTIVE badge
  in place; any re-render (library scan, external config change) keeps scroll position and focus.
- **Every controller's d-pad works.** Direction input now reads standard d-pad buttons (12–15), hat
  axes (any axis pair past the sticks — where non-standard pads put the d-pad) and the left stick,
  OR-ed together; all connected pads feed the same navigation (previously only the first pad and only
  buttons 12–15 were read).
- **Modals are modal for navigation.** While the power menu is open, focus stays inside it instead of
  leaking to the controls behind it.
- D-pad auto-repeat is slightly gentler (420 ms hold, 150 ms repeat).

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
