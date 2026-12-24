#!/usr/bin/env python3
"""UMBRA — the hybrid streaming + emulation living-room launcher.

One process runs two things:
  * a small local HTTP server (127.0.0.1:<port>) serving the UI and JSON API
  * a fullscreen GTK4/WebKit window showing that UI (``--web-only`` skips it)

Everything is driven by ``config.json`` (see ``config.example.json``): connect
your own Moonlight/Sunshine host, choose which systems (emulators) are on,
point at your ROM folder, and go.

CLI:
  launcher.py                  normal start (HTTP server + GTK window)
  launcher.py --web-only       HTTP server only (UI dev / headless setup)
  launcher.py --print-config   print the effective config (secrets masked)
  launcher.py --set a.b=c      set one config value (dotted path, JSON-ish value)
  launcher.py --list-systems   list emulator systems and whether they are enabled
"""
import datetime
import difflib
import fcntl
import hashlib
import json
import os
import re
import select
import shlex
import shutil
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, unquote

VERSION = "0.2.7-beta"
APP_DIR = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")


def _expand(path):
    return os.path.abspath(os.path.expanduser(os.path.expandvars(path))) if path else ""


# --- directories (override with UMBRA_HOME / UMBRA_CONFIG / UMBRA_ROMROOT) --- #
BASE = _expand(os.environ.get("UMBRA_HOME") or os.environ.get("ARCADE_HOME") or "~/.local/share/umbra")
CONFIG_PATH = _expand(os.environ.get("UMBRA_CONFIG") or os.path.join(BASE, "config.json"))
COVERDIR = os.path.join(BASE, "covers")
META_PATH = os.path.join(BASE, "library.json")
RECENT_PATH = os.path.join(BASE, "recent.json")
PREFS_PATH = os.path.join(BASE, "prefs.json")
LOG_PATH = os.path.join(BASE, "logs", "launcher.log")
FLAG_DESKTOP = os.path.join(BASE, "desktop.flag")
COVER_CACHE = os.path.join(BASE, "cover_cache")
COVER_MISS = os.path.join(COVER_CACHE, "misses.json")
STEAM_CACHE = os.path.join(BASE, "steam_cache.json")
STATIC = os.path.join(APP_DIR, "static")

THEME_KEYS = ("umbra", "carbon", "crt", "synthwave", "switch", "wii", "xmb", "blades",
              "indigo", "snes", "win95", "amethyst",
              "gameboy", "atari", "beige", "nes", "ps1", "n64",
              "ds", "ps2", "xbox")


# --------------------------------------------------------------------------- #
# configuration (config.json — every installation is different)
# --------------------------------------------------------------------------- #
DEFAULT_CONFIG = {
    "mode": "hybrid",               # "hybrid" = emulation + Moonlight streaming, "emulation" = emulation only
    "room_name": "Living Room",
    "port": 8720,
    "rom_root": "~/roms",
    "moonlight": {
        "enabled": True,
        "host": "",                    # IP / hostname of the PC running Sunshine (or NVIDIA GameStream)
        "app": "Steam Big Picture",
        "mac": "",                     # optional MAC for Wake-on-LAN ("aa:bb:cc:dd:ee:ff")
        "port": 47989,
        "label": "DESKTOP PC",
        "flatpak": "com.moonlight_stream.Moonlight",
    },
    "steam": {                          # optional: random Steam library art in the hero tile
        "enabled": False,
        "api_key": "",
        "steam_id": "",
    },
    "retroarch": {
        "enabled": True,
        "flatpak": "org.libretro.RetroArch",
        "cores_dir": "~/.var/app/org.libretro.RetroArch/config/retroarch/cores",
        "config": "",                  # optional extra --appendconfig file
    },
    "emulators": {                      # flatpak ids used by the non-RetroArch systems
        "dolphin": "org.DolphinEmu.dolphin-emu",
        "primehack": "io.github.shiiion.primehack",
        "pcsx2": "net.pcsx2.PCSX2",
        "ppsspp": "org.ppsspp.PPSSPP",
        "flycast": "org.flycast.Flycast",
        "azahar": "org.azahar_emu.Azahar",
    },
    "systems": {},                      # {"ps2": false, "wii": false} — off = hidden + not launched
    "power": {
        "shutdown": "systemctl poweroff",
        "reboot": "systemctl reboot",
        "allow_desktop": True,          # show "Exit to desktop" (kiosk installs only)
    },
    "sgdb": {                              # SteamGridDB: metadata + 2:3 artwork (needs a free API key)
        "enabled": True,
        "api_key": "",
    },
    "covers": {"fetch": True},           # auto-fetch box art from libretro-thumbnails
    "input": {"game_menu": True},         # controller Home+Start opens the in-game menu (emulators and Moonlight)
    "display": {
        "mode": "1920x1080@60",         # kiosk: force the output to this KWin mode ("" = don't touch the desktop)
    },
}

CFG = {}


def _deep_merge(base, over):
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config():
    """(Re)read config.json over the built-in defaults."""
    global CFG
    disk = load_json(CONFIG_PATH, {}) or {}
    if not isinstance(disk, dict):
        disk = {}
    CFG = _deep_merge(DEFAULT_CONFIG, disk)
    if not isinstance(CFG.get("systems"), dict):
        CFG["systems"] = {}
    return CFG


def save_config():
    save_json(CONFIG_PATH, CFG)


def cget(path, default=None):
    """Dotted config lookup: cget('moonlight.host')."""
    node = CFG
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def config_public():
    """Config for the UI/API — never leaks the Steam API key."""
    out = json.loads(json.dumps(CFG))
    st = out.get("steam")
    if isinstance(st, dict):
        st["api_key_set"] = bool(st.pop("api_key", ""))
    sg = out.get("sgdb")
    if isinstance(sg, dict):
        sg["api_key_set"] = bool(sg.pop("api_key", ""))
    out["config_path"] = CONFIG_PATH
    out["version"] = VERSION
    return out


def _coerce(old, new):
    """Keep the type of an existing setting when a string value comes in."""
    if isinstance(old, str) and not isinstance(new, str):
        return str(new)
    if isinstance(old, bool):
        if isinstance(new, str):
            return new.strip().lower() in ("1", "true", "yes", "on")
        return bool(new)
    if isinstance(old, int) and not isinstance(old, bool):
        try:
            return int(new)
        except Exception:
            return old
    if isinstance(old, float):
        try:
            return float(new)
        except Exception:
            return old
    if isinstance(old, dict) and isinstance(new, dict):
        return new
    return new


def set_config_path(path, value):
    """Set one dotted config key (used by --set and POST /api/config)."""
    parts = [p for p in path.split(".") if p]
    if not parts:
        return False
    if [p.lower() for p in parts] == ["mode"]:
        value = normalize_mode(value)
    node = CFG
    for part in parts[:-1]:
        if not isinstance(node.get(part), dict):
            node[part] = {}
        node = node[part]
    leaf = parts[-1]
    if leaf in node:
        node[leaf] = _coerce(node[leaf], value)
    else:
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            value = value.strip().lower() == "true"
        node[leaf] = value
    return True


def system_enabled(key):
    v = (CFG.get("systems") or {}).get(key, True)
    return bool(v)


MODE_HYBRID = "hybrid"
MODE_EMULATION = "emulation"


def normalize_mode(value):
    """'hybrid' (emulation + Moonlight streaming) or 'emulation' (emulation only)."""
    v = str(value or "").strip().lower().replace("_", "-").replace(" ", "-")
    if v in ("emulation", "emulation-only", "emulationonly", "emu", "false", "off", "0"):
        return MODE_EMULATION
    return MODE_HYBRID


def ui_mode():
    """Which interface the launcher presents: 'hybrid' (PC streaming + emulation) or 'emulation'."""
    return normalize_mode(CFG.get("mode", MODE_HYBRID))


def hybrid_mode():
    return ui_mode() == MODE_HYBRID


def rom_root():
    return _expand(os.environ.get("UMBRA_ROMROOT") or CFG.get("rom_root") or "~/roms")


def port():
    return int(os.environ.get("UMBRA_PORT") or CFG.get("port") or 8720)


def _log_dirs():
    return (os.path.join(BASE, "logs"), COVERDIR)


# --------------------------------------------------------------------------- #
# emulator catalog
# --------------------------------------------------------------------------- #
def _emu(name, default):
    em = CFG.get("emulators") or {}
    return em.get(name) or default


def _ra(core):
    ra = CFG.get("retroarch") or {}
    cores = _expand(ra.get("cores_dir") or "")
    app = ra.get("flatpak") or "org.libretro.RetroArch"
    cmd = ["flatpak", "run", app]
    cfg = _expand(ra.get("config") or "") or os.path.join(BASE, "config", "retroarch.cfg")
    if cfg and os.path.exists(cfg):
        cmd += ["--appendconfig", cfg]
    return cmd + ["-L", os.path.join(cores, core + "_libretro.so")]


def _dolphin(rom):
    # Metroid Prime Trilogy runs through PrimeHack (gamepad/mouse-look dolphin fork)
    if "metroid prime trilogy" in os.path.basename(rom).lower():
        return ["flatpak", "run", _emu("primehack", "io.github.shiiion.primehack"), "-b", "-e", rom]
    return ["flatpak", "run", _emu("dolphin", "org.DolphinEmu.dolphin-emu"), "-b", "-e", rom]


def _cmd_ra(core):
    return lambda rom: _ra(core) + [rom]


def _cmd_pcsx2(rom):
    return ["flatpak", "run", _emu("pcsx2", "net.pcsx2.PCSX2"), "-fullscreen", "-nogui", "-fastboot", rom]


def _cmd_ppsspp(rom):
    return ["flatpak", "run", "--command=PPSSPPSDL", _emu("ppsspp", "org.ppsspp.PPSSPP"),
            "--fullscreen", "--pause-menu-exit", rom]


def _cmd_flycast(rom):
    return ["flatpak", "run", _emu("flycast", "org.flycast.Flycast"), "--config", "window:fullscreen=yes", rom]


def _cmd_azahar(rom):
    return ["flatpak", "run", _emu("azahar", "org.azahar_emu.Azahar"), "-f", rom]


SYSTEMS = [
    dict(key="ps2", name="PlayStation 2", short="PS2", dir="ps2",
         exts=[".iso", ".chd", ".bin", ".img", ".cso", ".zso", ".mdf"], cmd=_cmd_pcsx2),
    dict(key="gamecube", name="GameCube", short="NGC", dir="gamecube",
         exts=[".iso", ".rvz", ".gcm", ".ciso", ".gcz"], cmd=_dolphin),
    dict(key="wii", name="Wii", short="WII", dir="wii",
         exts=[".iso", ".rvz", ".wbfs", ".wad"], cmd=_dolphin),
    dict(key="psx", name="PlayStation", short="PS1", dir="psx",
         exts=[".chd", ".cue", ".bin", ".img", ".pbp", ".m3u", ".iso"], cmd=_cmd_ra("swanstation")),
    dict(key="n64", name="Nintendo 64", short="N64", dir="n64",
         exts=[".z64", ".n64", ".v64"], cmd=_cmd_ra("mupen64plus_next")),
    dict(key="dreamcast", name="Dreamcast", short="DC", dir="dreamcast",
         exts=[".chd", ".cdi", ".gdi", ".cue"], cmd=_cmd_flycast),
    dict(key="psp", name="PSP", short="PSP", dir="psp",
         exts=[".iso", ".cso", ".pbp"], cmd=_cmd_ppsspp),
    dict(key="ds", name="Nintendo DS", short="NDS", dir="ds",
         exts=[".nds", ".dsi", ".srl"], cmd=_cmd_ra("melonds")),
    dict(key="saturn", name="Sega Saturn", short="SAT", dir="saturn",
         exts=[".chd", ".cue", ".bin", ".iso"], cmd=_cmd_ra("mednafen_saturn")),
    dict(key="snes", name="Super Nintendo", short="SNES", dir="snes",
         exts=[".sfc", ".smc", ".fig"], cmd=_cmd_ra("snes9x")),
    dict(key="nes", name="Nintendo", short="NES", dir="nes",
         exts=[".nes", ".unf", ".unif"], cmd=_cmd_ra("nestopia")),
    dict(key="gb", name="Game Boy", short="GB", dir="gb",
         exts=[".gb", ".dmg"], cmd=_cmd_ra("gambatte")),
    dict(key="gbc", name="Game Boy Color", short="GBC", dir="gbc",
         exts=[".gbc"], cmd=_cmd_ra("gambatte")),
    dict(key="gba", name="Game Boy Advance", short="GBA", dir="gba",
         exts=[".gba"], cmd=_cmd_ra("mgba")),
    dict(key="genesis", name="Sega Genesis", short="GEN", dir="genesis",
         exts=[".md", ".gen", ".bin", ".smd"], cmd=_cmd_ra("genesis_plus_gx")),
    dict(key="sms", name="Master System", short="SMS", dir="sms",
         exts=[".sms"], cmd=_cmd_ra("genesis_plus_gx")),
    dict(key="gg", name="Game Gear", short="GG", dir="gg",
         exts=[".gg"], cmd=_cmd_ra("genesis_plus_gx")),
    dict(key="32x", name="Sega 32X", short="32X", dir="32x",
         exts=[".32x", ".bin"], cmd=_cmd_ra("genesis_plus_gx")),
    dict(key="segacd", name="Sega CD", short="SCD", dir="segacd",
         exts=[".cue", ".chd", ".bin", ".iso"], cmd=_cmd_ra("genesis_plus_gx")),
    dict(key="tg16", name="TurboGrafx-16", short="TG16", dir="tg16",
         exts=[".pce"], cmd=_cmd_ra("mednafen_pce")),
    dict(key="atari2600", name="Atari 2600", short="2600", dir="atari2600",
         exts=[".a26", ".bin"], cmd=_cmd_ra("stella")),
    dict(key="lynx", name="Atari Lynx", short="LYNX", dir="lynx",
         exts=[".lnx"], cmd=_cmd_ra("handy")),
    dict(key="vb", name="Virtual Boy", short="VB", dir="vb",
         exts=[".vb"], cmd=_cmd_ra("mednafen_vb")),
    dict(key="3ds", name="Nintendo 3DS", short="3DS", dir="3ds",
         exts=[".3ds", ".cci", ".cxi", ".cia"], cmd=_cmd_azahar),
]
SYS_BY_KEY = {s["key"]: s for s in SYSTEMS}

REGION_WORDS = re.compile(
    r"(usa|u\.s\.a|europe|eur|japan|jp|world|rev|beta|proto|demo|kiosk|en,fr|en,es|en,de|"
    r"fr,de|spain|france|germany|italy|australia|asia|korea|china|taiwan|brazil|"
    r"translated|hack|unl|aftermarket|alt|sample|debug|promo|special|edition|"
    r"classic|modern|virtual console|vc|disk|disc|cart|bios|n64|ntsc|pal|"
    r"v\d+(\.\d+)?|\(\d+\)|\[.*\])", re.I)


def clean_title(filename: str) -> str:
    name = os.path.splitext(filename)[0]
    name = name.replace("_", " ")
    # drop any ( … ) group containing a known tag
    def repl(m):
        inner = m.group(0)[1:-1]
        return "" if REGION_WORDS.search(inner) else m.group(0)
    prev = None
    while prev != name:
        prev = name
        name = re.sub(r"\s*\([^()]*\)", repl, name)
        name = re.sub(r"\s*\[[^\[\]]*\]", lambda m: "" if REGION_WORDS.search(m.group(0)) else m.group(0), name)
    name = re.sub(r"\s{2,}", " ", name).strip(" -_.,")
    return name or os.path.splitext(filename)[0]


# --------------------------------------------------------------------------- #
# state
# --------------------------------------------------------------------------- #
class S:
    lib = []
    rev = ""
    busy = None
    proc = None
    lock = threading.Lock()
    pads = {"count": 0, "name": ""}
    recent = []
    notice_id = 0
    notice = None
    sysinfo = {}
    meta = {}
    prefs = {}
    steam = {"ts": 0, "count": 0, "apps": []}
    cancel = threading.Event()
    gtk_win = None          # the Gtk.ApplicationWindow (kiosk window mode only)
    glib = None             # GLib module, for thread-safe window calls
    menu_seq = 0            # monotonic counter: every Home+Start press gets a fresh number
    nav_seq = 0             # d-pad navigation events pushed to the page (see /api/nav)
    nav_last = {"seq": 0, "dir": ""}
    nav_cond = threading.Condition()
    nav_bridge = False      # True once the evdev d-pad bridge is running



def log(msg):
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        with open(LOG_PATH, "a") as f:
            f.write(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}\n")
    except Exception:
        pass


def load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, path)
    except Exception as e:
        log(f"save_json {path}: {e}")


def notice(text):
    S.notice_id += 1
    S.notice = {"id": S.notice_id, "text": text}


def cover_url(syskey, gid):
    for ext in ("jpg", "png", "webp", "jpeg"):
        p = os.path.join(COVERDIR, syskey, f"{gid}.{ext}")
        if os.path.exists(p):
            try:
                v = int(os.path.getmtime(p))
            except OSError:
                v = 0
            return f"/covers/{syskey}/{gid}.{ext}?v={v}"
    return None


# --- dynamic box art (libretro-thumbnails on GitHub, no API key) ------------- #
COVER_REPOS = {
    "nes": "Nintendo_-_Nintendo_Entertainment_System",
    "snes": "Nintendo_-_Super_Nintendo_Entertainment_System",
    "genesis": "Sega_-_Mega_Drive_-_Genesis",
    "gb": "Nintendo_-_Game_Boy",
    "gbc": "Nintendo_-_Game_Boy_Color",
    "gba": "Nintendo_-_Game_Boy_Advance",
    "n64": "Nintendo_-_Nintendo_64",
    "psx": "Sony_-_PlayStation",
    "ps2": "Sony_-_PlayStation_2",
    "gamecube": "Nintendo_-_GameCube",
    "wii": "Nintendo_-_Wii",
    "dreamcast": "Sega_-_Dreamcast",
    "psp": "Sony_-_PlayStation_Portable",
    "ds": "Nintendo_-_Nintendo_DS",
    "saturn": "Sega_-_Saturn",
    "tg16": "NEC_-_PC_Engine_-_TurboGrafx_16",
    "atari2600": "Atari_-_2600",
    "lynx": "Atari_-_Lynx",
    "vb": "Nintendo_-_Virtual_Boy",
    "sms": "Sega_-_Master_System_-_Mark_III",
    "gg": "Sega_-_Game_Gear",
    "32x": "Sega_-_32X",
    "segacd": "Sega_-_Mega-CD_-_Sega_CD",
    "3ds": "Nintendo_-_Nintendo_3DS",
}
_cover_lock = threading.Lock()


def _http_bytes(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "umbra-cover-fetch"})
    return urllib.request.urlopen(req, timeout=timeout).read()


def _norm_title(s):
    s = s.lower()
    s = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", s)
    s = re.sub(r"\b(the)\b", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _cover_tree(repo):
    """Box-art file names (no dir, no .png) for a libretro-thumbnails repo, cached."""
    os.makedirs(COVER_CACHE, exist_ok=True)
    p = os.path.join(COVER_CACHE, repo + ".json")
    try:
        if time.time() - os.path.getmtime(p) < 14 * 86400:
            return json.load(open(p))
    except Exception:
        pass
    try:
        d = json.loads(_http_bytes(
            f"https://api.github.com/repos/libretro-thumbnails/{repo}/git/trees/master?recursive=1", 120))
        names = [t["path"][len("Named_Boxarts/"):-4] for t in d.get("tree", [])
                 if t["path"].startswith("Named_Boxarts/") and t["path"].lower().endswith(".png")]
        if names:
            json.dump(names, open(p + ".tmp", "w"))
            os.replace(p + ".tmp", p)
            return names
    except Exception as e:
        log(f"cover tree {repo}: {e}")
    try:
        return json.load(open(p))
    except Exception:
        return []


def _pick_cover(base, names):
    if not names:
        return None
    if base in names:
        return base
    low = base.lower()
    bylow = {}
    nmap = {}
    for n in names:
        bylow.setdefault(n.lower(), n)
        nmap.setdefault(_norm_title(n), []).append(n)
    if low in bylow:
        return bylow[low]
    nb = _norm_title(base)
    if nmap.get(nb):
        return sorted(nmap[nb], key=len)[0]
    close = difflib.get_close_matches(nb, list(nmap.keys()), n=1, cutoff=0.9)
    if close:
        return sorted(nmap[close[0]], key=len)[0]
    return None


def ensure_covers():
    """Pull missing box art for every ROM; safe to call repeatedly."""
    if not _cover_lock.acquire(blocking=False):
        return 0
    got = 0
    try:
        normalize_covers()
        misses = load_json(COVER_MISS, {}) or {}
        now = time.time()
        for s in SYSTEMS:
            repo = COVER_REPOS.get(s["key"])
            d = os.path.join(rom_root(), s["dir"])
            if not repo or not os.path.isdir(d) or not system_enabled(s["key"]):
                continue
            files = [f for f in sorted(os.listdir(d))
                     if not f.startswith(".") and os.path.isfile(os.path.join(d, f))
                     and os.path.splitext(f)[1].lower() in s["exts"]]
            need = []
            for f in files:
                gid = hashlib.md5(f.encode("utf-8", "ignore")).hexdigest()[:10]
                if cover_url(s["key"], gid):
                    continue
                if now - float(misses.get(f"{s['key']}/{gid}", 0)) < 7 * 86400:
                    continue
                need.append((f, gid))
            if not need:
                continue
            names = _cover_tree(repo)
            if not names:
                continue
            outdir = os.path.join(COVERDIR, s["key"])
            os.makedirs(outdir, exist_ok=True)
            for f, gid in need:
                base = os.path.splitext(f)[0]
                hit = _pick_cover(base, names)
                if not hit:
                    misses[f"{s['key']}/{gid}"] = now
                    log(f"cover miss: {s['key']}/{f}")
                    continue
                url = ("https://raw.githubusercontent.com/libretro-thumbnails/"
                       f"{repo}/master/Named_Boxarts/{urllib.parse.quote(hit + '.png')}")
                try:
                    data = _http_bytes(url, 60)
                    # libretro-thumbnails stores duplicates as tiny text aliases pointing at
                    # another file in the same folder — follow them before giving up.
                    for _hop in range(3):
                        if data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff":
                            break
                        txt = data.decode("utf-8", "ignore").strip().splitlines()
                        alias = txt[0].strip() if txt else ""
                        if (not alias or len(alias) > 200 or "/" in alias
                                or alias.startswith("version https") or " " not in alias and "." not in alias):
                            break
                        if not alias.lower().endswith(".png"):
                            alias += ".png"
                        url = ("https://raw.githubusercontent.com/libretro-thumbnails/"
                               f"{repo}/master/Named_Boxarts/{urllib.parse.quote(alias)}")
                        data = _http_bytes(url, 60)
                    if data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff":
                        tmp = os.path.join(outdir, gid + ".png.tmp")
                        with open(tmp, "wb") as fh:
                            fh.write(data)
                        normalize_cover(tmp)
                        os.replace(tmp, os.path.join(outdir, gid + ".png"))
                        got += 1
                        misses.pop(f"{s['key']}/{gid}", None)
                    else:
                        misses[f"{s['key']}/{gid}"] = now
                        log(f"cover unusable: {s['key']}/{f} ({len(data)}b)")
                except Exception as e:
                    log(f"cover fetch {s['key']}/{f}: {e}")
            if got:
                log(f"covers fetched: {got}")
        save_json(COVER_MISS, misses)
        if got:
            build_library()
        return got
    finally:
        _cover_lock.release()


def ensure_covers_async():
    threading.Thread(target=ensure_covers, daemon=True).start()


# --------------------------------------------------------------------------- #
# cover normalization: every cover becomes the SAME shape (3:4 portrait)
# --------------------------------------------------------------------------- #
COVER_SIZE = (600, 800)


def normalize_cover(path, force=False):
    """Rewrite a cover to a uniform 3:4 portrait 600x800 image.

    Tall art (>= roughly 3:4) is filled + centre-cropped a few px.
    Square / landscape art (GB, SNES, N64, DS, ...) keeps its full artwork
    full-width, centred, over a blurred/boosted copy of itself so the file
    itself is 3:4 and the tile is always filled edge to edge.
    """
    try:
        from PIL import Image, ImageFilter, ImageEnhance, ImageDraw
    except Exception:
        return False
    try:
        with Image.open(path) as im0:
            if im0.size == COVER_SIZE and not force:
                return True
            im = im0.convert("RGB")
        w, h = im.size
        tw, th = COVER_SIZE
        aspect = w / float(h)          # < 1 tall, > 1 wide

        def fill(im_):
            sc = max(tw / float(w), th / float(h))
            nw = max(tw, int(round(w * sc)))
            nh = max(th, int(round(h * sc)))
            r = im_.resize((nw, nh), Image.LANCZOS)
            left, top = (nw - tw) // 2, (nh - th) // 2
            return r.crop((left, top, left + tw, top + th))

        if aspect <= 0.80:             # already a tall box front
            out = fill(im)
        else:                          # square / landscape → blurred backdrop + centred art
            out = fill(im).filter(ImageFilter.GaussianBlur(28))
            out = ImageEnhance.Brightness(out).enhance(.72)
            out = ImageEnhance.Color(out).enhance(1.5)
            fh = max(1, int(round(h * (tw / float(w)))))
            fg = im.resize((tw, fh), Image.LANCZOS)
            # feather the top/bottom of the sharp art into the blurred backdrop
            mask = Image.new("L", (tw, fh), 255)
            d = ImageDraw.Draw(mask)
            f = min(26, fh // 3)
            for yy in range(f):
                a = int(255 * (yy + 1) / float(f + 1))
                d.line([(0, yy), (tw, yy)], fill=a)
                d.line([(0, fh - 1 - yy), (tw, fh - 1 - yy)], fill=a)
            out.paste(fg, (0, (th - fh) // 2), mask)
        tmp = path + ".norm.png"
        out.save(tmp, "PNG", optimize=True)
        os.replace(tmp, path)
        return True
    except Exception as e:
        log(f"cover normalize {os.path.basename(path)}: {e}")
        return False


def normalize_covers(force=False):
    n = 0
    try:
        if not os.path.isdir(COVERDIR):
            return 0
        for sysd in sorted(os.listdir(COVERDIR)):
            d = os.path.join(COVERDIR, sysd)
            if not os.path.isdir(d):
                continue
            for fn in os.listdir(d):
                if fn.lower().endswith((".png", ".jpg", ".jpeg")) and normalize_cover(os.path.join(d, fn), force=force):
                    n += 1
    except Exception as e:
        log(f"normalize_covers: {e}")
    return n


# --------------------------------------------------------------------------- #
# SteamGridDB: automatic metadata (title/year) + 2:3 artwork
# --------------------------------------------------------------------------- #
SGDB_API = (os.environ.get("UMBRA_SGDB_API") or "https://www.steamgriddb.com/api/v2").rstrip("/")
_sgdb_lock = threading.Lock()
_sgdb_last = [0.0]
_meta_lock = threading.Lock()
_art_cache = {}
SGDB_MISS_TTL = 7 * 86400        # don't re-ask SteamGridDB for a title it doesn't know for a week


def sgdb_key():
    return (os.environ.get("UMBRA_SGDB_KEY") or cget("sgdb.api_key") or "").strip()


def sgdb_enabled():
    return bool(cget("sgdb.enabled", True)) and bool(sgdb_key())


def _sgdb_get(path, timeout=20):
    """GET a SteamGridDB v2 path (Bearer key). Throttled to about one request a second."""
    key = sgdb_key()
    if not key:
        return None
    with _sgdb_lock:
        wait = 1.05 - (time.time() - _sgdb_last[0])
        if wait > 0:
            time.sleep(wait)
        _sgdb_last[0] = time.time()
    try:
        req = urllib.request.Request(SGDB_API + path, headers={
            "Authorization": "Bearer " + key, "Accept": "application/json",
            "User-Agent": "umbra-launcher"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "ignore"))
    except Exception as e:
        log(f"sgdb {path}: {e}")
        return None


def sgdb_pick_game(query):
    """Best SteamGridDB match for a title -> {'id', 'name', 'year'} or None."""
    q = (query or "").strip()
    if not q:
        return None
    d = _sgdb_get("/search/autocomplete/" + urllib.parse.quote(q))
    rows = (d or {}).get("data") or []
    nq = _norm_title(q)
    best, best_score = None, 0.0
    for r in rows[:12]:
        nm = r.get("name") or ""
        nr = _norm_title(nm)
        if not nr:
            continue
        score = difflib.SequenceMatcher(None, nq, nr).ratio()
        if nr == nq:
            score += 1.0
        elif nr.startswith(nq) or nq.startswith(nr):
            score += 0.2
        if score > best_score:
            best, best_score = r, score
    if not best or best_score < 0.6:
        return None
    year = ""
    try:
        if best.get("release_date"):
            year = str(datetime.datetime.fromtimestamp(int(best["release_date"]), datetime.timezone.utc).year)
    except Exception:
        year = ""
    return {"id": int(best.get("id") or 0), "name": best.get("name") or q, "year": year}


def sgdb_grids(game_id):
    """Portrait (2:3-ish) static grids for a SteamGridDB game id, best match first."""
    d = _sgdb_get(f"/grids/game/{int(game_id)}?types=static&mimes=image/jpeg,image/png,image/webp&nsfw=false")
    rows = (d or {}).get("data") or []
    out = []
    for g in rows:
        url = g.get("url") or ""
        try:
            w = int(g.get("width") or 0)
            h = int(g.get("height") or 0)
        except Exception:
            continue
        if not url or w <= 0 or h <= 0:
            continue
        ratio = w / float(h)
        if ratio < 0.45 or ratio > 0.85:      # our cards are 3:4 — skip banners and squares
            continue
        score = abs(ratio - 0.6667) * 10.0 - (0.15 if w >= 600 else 0.0)
        out.append({"score": score, "url": url, "thumb": g.get("thumb") or url,
                    "w": w, "h": h, "id": g.get("id")})
    out.sort(key=lambda t: t["score"])
    return out


def sgdb_art_candidates(query, limit=150):
    """Portrait grids across the best SteamGridDB matches for `query` (cached 10 min)."""
    q = (query or "").strip()
    key_k = _norm_title(q)
    if not key_k:
        return []
    hit = _art_cache.get(key_k)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    out, seen = [], set()
    d = _sgdb_get("/search/autocomplete/" + urllib.parse.quote(q))
    for r in ((d or {}).get("data") or [])[:3]:
        gid = r.get("id")
        if not gid:
            continue
        for g in sgdb_grids(gid):
            if g["url"] in seen:
                continue
            seen.add(g["url"])
            it = dict(g)
            it["game"] = r.get("name") or ""
            out.append(it)
            if len(out) >= limit:
                break
        if len(out) >= limit:
            break
    _art_cache[key_k] = (time.time(), out)
    return out


def _meta_get(meta, syskey, fn):
    return ((meta.get(syskey) or {}).get(fn) or {}).copy()


def _meta_put(meta, syskey, fn, **fields):
    node = meta.setdefault(syskey, {})
    cur = (node.get(fn) or {}).copy()
    cur.update(fields)
    node[fn] = cur
    return cur


def _game_file(syskey, fn):
    """Absolute path of an existing ROM (system key + bare filename), or None."""
    s = SYS_BY_KEY.get(syskey)
    if not s or not fn or "/" in fn or "\\" in fn or fn.startswith("."):
        return None
    p = os.path.join(rom_root(), s["dir"], fn)
    return p if os.path.isfile(p) else None


def _cover_gid(fn):
    return hashlib.md5(fn.encode("utf-8", "ignore")).hexdigest()[:10]


def set_cover_from_url(syskey, fn, url):
    """Download one artwork image and store it as the game's 3:4 cover. True on success."""
    gid = _cover_gid(fn)
    outdir = os.path.join(COVERDIR, syskey)
    os.makedirs(outdir, exist_ok=True)
    dest = os.path.join(outdir, gid + ".png")
    try:
        data = _http_bytes(url, 45)
    except Exception as e:
        log(f"art download {syskey}/{fn}: {e}")
        return False
    if len(data) < 1000:
        log(f"art download {syskey}/{fn}: empty ({len(data)}b)")
        return False
    tmp = dest + ".art"
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
        normalize_cover(tmp)              # rewrites tmp in place to 600x800 PNG when PIL is present
        for ext in (".jpg", ".jpeg", ".webp"):
            alt = os.path.join(outdir, gid + ext)
            if os.path.exists(alt):
                try:
                    os.remove(alt)
                except OSError:
                    pass
        os.replace(tmp, dest)
        return True
    except Exception as e:
        log(f"art store {syskey}/{fn}: {e}")
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def ensure_metadata(force=False):
    """SteamGridDB pass: fill missing metadata (title/year/sgdb id) and missing artwork.

    Never touches a game the user edited by hand (meta.manual) or whose cover was picked
    manually (meta.cover_manual). Safe to call repeatedly: games already looked up are skipped.
    """
    if not sgdb_key():
        return 0
    if not _meta_lock.acquire(blocking=False):
        return 0
    n = 0
    try:
        meta = load_json(META_PATH, {}) or {}
        changed = False
        now = time.time()
        for s in SYSTEMS:
            if not system_enabled(s["key"]):
                continue
            d = os.path.join(rom_root(), s["dir"])
            if not os.path.isdir(d):
                continue
            for fn in sorted(os.listdir(d)):
                p = os.path.join(d, fn)
                if fn.startswith(".") or not os.path.isfile(p):
                    continue
                if os.path.splitext(fn)[1].lower() not in s["exts"]:
                    continue
                cur = _meta_get(meta, s["key"], fn)
                gid = _cover_gid(fn)
                need_meta = not cur.get("sgdb_id")
                need_art = cover_url(s["key"], gid) is None and not cur.get("cover_manual")
                if not need_meta and not need_art:
                    continue
                if cur.get("manual") and not force:
                    continue
                if need_meta and not force and now - float(cur.get("miss") or 0) < SGDB_MISS_TTL:
                    continue
                q = cur.get("title") or clean_title(fn)
                res = sgdb_pick_game(q)
                if not res:
                    _meta_put(meta, s["key"], fn, miss=int(now))
                    changed = True
                    continue
                fields = {"sgdb_id": res["id"], "sgdb_name": res["name"], "sgdb_ts": int(now)}
                fields.pop("miss", None)
                if res["year"] and not cur.get("year"):
                    fields["year"] = res["year"]
                if not cur.get("title") and _norm_title(res["name"]) == _norm_title(clean_title(fn)):
                    fields["title"] = res["name"]
                _meta_put(meta, s["key"], fn, **fields)
                changed = True
                n += 1
                if (need_art or force) and not cur.get("cover_manual"):
                    grids = sgdb_grids(res["id"])
                    if grids and set_cover_from_url(s["key"], fn, grids[0]["url"]):
                        _meta_put(meta, s["key"], fn, cover_src="sgdb", cover_ts=int(now))
        if changed:
            save_json(META_PATH, meta)
            S.meta = meta
            build_library()
        return n
    finally:
        _meta_lock.release()


def ensure_metadata_async():
    if sgdb_key():
        threading.Thread(target=ensure_metadata, daemon=True).start()


def meta_save(payload):
    """POST /api/meta — manual title/year edit for one game (locks it against the auto pass)."""
    syskey = str(payload.get("system") or "")
    fn = str(payload.get("rom") or "")
    if not _game_file(syskey, fn):
        return {"error": "Game not found."}
    meta = load_json(META_PATH, {}) or {}
    cur = _meta_get(meta, syskey, fn)
    if "title" in payload:
        t = str(payload.get("title") or "").strip()
        if t:
            cur["title"] = t
        else:
            cur.pop("title", None)
    if "year" in payload:
        y = str(payload.get("year") or "").strip()
        if y:
            cur["year"] = y
        else:
            cur.pop("year", None)
    cur["manual"] = True
    meta.setdefault(syskey, {})[fn] = cur
    save_json(META_PATH, meta)
    S.meta = meta
    build_library()
    log(f"meta save {syskey}/{fn}: {cur.get('title', '')} {cur.get('year', '')}".strip())
    return {"ok": True}


def art_list(params):
    """GET /api/art — one page of SteamGridDB artwork candidates for a game."""
    syskey = params.get("system") or ""
    fn = params.get("rom") or ""
    q = (params.get("q") or "").strip()
    try:
        offset = max(0, int(params.get("offset") or 0))
    except Exception:
        offset = 0
    try:
        limit = min(60, max(1, int(params.get("limit") or 15)))
    except Exception:
        limit = 15
    cur = _meta_get(S.meta or {}, syskey, fn)
    query = q or cur.get("title") or clean_title(fn or "?")
    enabled = bool(sgdb_key())
    items = sgdb_art_candidates(query) if enabled else []
    page = items[offset:offset + limit]
    return {"ok": True, "enabled": enabled, "query": query, "total": len(items),
            "offset": offset, "limit": limit,
            "has_more": offset + len(page) < len(items),
            "items": [{"url": it["url"], "thumb": it["thumb"], "w": it["w"], "h": it["h"],
                       "game": it.get("game") or ""} for it in page]}


def art_use(payload):
    """POST /api/art/use — make a SteamGridDB (or any) artwork URL the game's cover."""
    syskey = str(payload.get("system") or "")
    fn = str(payload.get("rom") or "")
    url = str(payload.get("url") or "")
    if not _game_file(syskey, fn):
        return {"error": "Game not found."}
    if not url.startswith(("https://", "http://")):
        return {"error": "Bad artwork URL."}
    if not set_cover_from_url(syskey, fn, url):
        return {"error": "Could not download that artwork."}
    meta = load_json(META_PATH, {}) or {}
    _meta_put(meta, syskey, fn, cover_manual=True, cover_src="sgdb", cover_ts=int(time.time()))
    save_json(META_PATH, meta)
    S.meta = meta
    build_library()
    log(f"art use {syskey}/{fn}: {url[:120]}")
    return {"ok": True, "cover": cover_url(syskey, _cover_gid(fn))}


def art_refetch(payload):
    """POST /api/art/refetch — re-run the SteamGridDB lookup for one game (metadata + best cover)."""
    syskey = str(payload.get("system") or "")
    fn = str(payload.get("rom") or "")
    if not _game_file(syskey, fn):
        return {"error": "Game not found."}
    if not sgdb_key():
        return {"error": "Add a SteamGridDB API key in Settings → Configuration first."}
    meta = load_json(META_PATH, {}) or {}
    cur = _meta_get(meta, syskey, fn)
    query = str(payload.get("title") or cur.get("title") or clean_title(fn)).strip()
    res = sgdb_pick_game(query)
    if not res:
        return {"error": f"SteamGridDB has no match for “{query}”."}
    grids = sgdb_grids(res["id"])
    art = bool(grids) and set_cover_from_url(syskey, fn, grids[0]["url"])
    fields = {"sgdb_id": res["id"], "sgdb_name": res["name"], "sgdb_ts": int(time.time())}
    if res["year"]:
        fields["year"] = res["year"]
    if _norm_title(res["name"]) == _norm_title(query) and not cur.get("manual"):
        fields["title"] = res["name"]
    _meta_put(meta, syskey, fn, **fields)
    if art:
        _meta_put(meta, syskey, fn, cover_src="sgdb", cover_ts=int(time.time()))
    save_json(META_PATH, meta)
    S.meta = meta
    build_library()
    log(f"art refetch {syskey}/{fn}: {res['name']} art={art}")
    return {"ok": True, "matched": res["name"], "year": res["year"], "art": art}


def build_library():
    meta = load_json(META_PATH, {}) or {}
    lib = []
    sig = []
    for s in SYSTEMS:
        if not system_enabled(s["key"]):
            continue
        d = os.path.join(rom_root(), s["dir"])
        games = []
        if os.path.isdir(d):
            for fn in sorted(os.listdir(d)):
                if fn.startswith("."):
                    continue
                p = os.path.join(d, fn)
                if not os.path.isfile(p):
                    continue
                ext = os.path.splitext(fn)[1].lower()
                if ext not in s["exts"]:
                    continue
                gid = hashlib.md5(fn.encode("utf-8", "ignore")).hexdigest()[:10]
                m = (meta.get(s["key"]) or {}).get(fn) or {}
                try:
                    st = os.stat(p)
                    sig.append([s["key"], fn, st.st_size, int(st.st_mtime)])
                except OSError:
                    continue
                games.append({
                    "id": gid,
                    "rom": fn,
                    "title": m.get("title") or clean_title(fn),
                    "year": str(m.get("year") or ""),
                    "cover": cover_url(s["key"], gid),
                })
        if games:
            lib.append({
                "key": s["key"], "name": s["name"], "short": s["short"],
                "count": len(games), "games": games,
            })
    S.lib = lib
    S.meta = meta
    h = hashlib.md5(json.dumps(sig, sort_keys=True).encode()).hexdigest()[:12]
    try:
        h += hashlib.md5(open(META_PATH, "rb").read()).hexdigest()[:6]
    except Exception:
        pass
    h += hashlib.md5(ui_mode().encode()).hexdigest()[:4]   # a mode switch (hybrid <-> emulation) must re-render
    S.rev = h


def load_recent():
    S.recent = load_json(RECENT_PATH, []) or []


def load_prefs():
    p = load_json(PREFS_PATH, {}) or {}
    if not isinstance(p, dict):
        p = {}
    if p.get("theme") not in THEME_KEYS:
        p["theme"] = "umbra"
    S.prefs = p


def set_theme(name):
    if name not in THEME_KEYS:
        return None
    S.prefs["theme"] = name
    save_json(PREFS_PATH, S.prefs)
    log(f"theme -> {name}")
    return name


def push_recent(syskey, rom, title):
    rec = [r for r in S.recent if not (r.get("system") == syskey and r.get("rom") == rom)]
    rec.insert(0, {"system": syskey, "rom": rom, "title": title, "ts": int(time.time())})
    S.recent = rec[:12]
    save_json(RECENT_PATH, S.recent)


# --------------------------------------------------------------------------- #
# host probing / wake
# --------------------------------------------------------------------------- #
_host_cache = {"ts": 0.0, "online": False}


def host_online(force=False):
    now = time.time()
    if not force and now - _host_cache["ts"] < 4:
        return _host_cache["online"]
    ok = False
    host = cget("moonlight.host") or ""
    prt = int(cget("moonlight.port") or 47989)
    if host:
        try:
            c = socket.create_connection((host, prt), timeout=0.6)
            c.close()
            ok = True
        except Exception:
            ok = False
    _host_cache.update(ts=now, online=ok)
    return ok


def send_wol():
    """Wake-on-LAN magic packet to the configured MAC (no-op without one)."""
    raw = (cget("moonlight.mac") or "").replace(":", "").replace("-", "").strip()
    if len(raw) != 12:
        return False
    try:
        mac = bytes.fromhex(raw)
    except Exception:
        return False
    packet = b"\xff" * 6 + mac * 16
    targets = ["255.255.255.255"]
    host = cget("moonlight.host") or ""
    if host.count(".") == 3:
        targets.append(".".join(host.split(".")[:3] + ["255"]))
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for addr in targets:
            try:
                s.sendto(packet, (addr, 9))
            except Exception:
                pass
        s.close()
        return True
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# launching
# --------------------------------------------------------------------------- #
def _set_busy(**kw):
    S.busy = kw


def _clear_busy():
    S.busy = None


def _spawn(cmd, logname):
    logf = open(os.path.join(BASE, "logs", logname), "ab", buffering=0)
    logf.write(f"\n=== {datetime.datetime.now():%Y-%m-%d %H:%M:%S} {' '.join(cmd)}\n".encode())
    return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT,
                            start_new_session=True)


def _wait_proc(p, watch_cancel=True):
    """Wait for a child, terminating it promptly if a cancel was requested."""
    while True:
        rc = p.poll()
        if rc is not None:
            return rc
        if watch_cancel and S.cancel.is_set():
            log(f"cancel: terminating pid {p.pid}")
            try:
                p.terminate()
            except Exception:
                pass
            try:
                p.wait(timeout=3)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
                try:
                    p.wait(timeout=3)
                except Exception:
                    pass
            return p.returncode if p.returncode is not None else -15
        time.sleep(0.15)


def cancel_launch():
    b = S.busy
    if not b:
        return {"ok": True, "noop": True}
    if b.get("kind") != "moonlight" and b.get("phase") == "starting":
        # only allow cancelling the wake/connect phase for moonlight; game launches are short
        pass
    S.cancel.set()
    terminate_tree(S.proc)
    log(f"cancel requested ({b.get('kind')} {b.get('phase')})")
    return {"ok": True}


# --------------------------------------------------------------------------- #
# controller Home + Start -> game menu (quit a running emulator / stop streaming)
# --------------------------------------------------------------------------- #
HOME_KEYS = (102, 172, 316)       # KEY_HOME (Switch Pro / 8BitDo S-mode), KEY_HOMEPAGE, BTN_MODE (Xbox / PS / 8BitDo X-mode)
START_KEYS = (315,)               # BTN_START — the Start / Options / "+" button on every controller
COMBO_WINDOW = 0.8                # seconds: the two presses count as a combo when they land this close together
POWER_HOLD_SECONDS = 2.0          # Home held on its own this long (no Start) -> power menu
_EVENT = struct.Struct("llHHi")    # struct input_event on 64-bit Linux

_home_down = False
_start_down = False
_home_last = 0.0
_start_last = 0.0
_home_hold_start = 0.0            # when the current Home press began (0 = not down)
_home_hold_latched = False        # combo fired, or power emitted, during this Home press

# D-pad: WebKitGTK ignores hat axes (ABS_HAT0X/Y) and a lot of pads (8BitDo Ultimate 2 in
# XInput mode, Switch Pro, …) report the d-pad as a hat — the browser never sees it. So the
# watcher reads the d-pad straight from evdev (hat axes OR BTN_DPAD_* buttons) and the page
# long-polls /api/nav for direction events instead of relying on the Gamepad API.
DPAD_BUTTONS = {544: "up", 545: "down", 546: "left", 547: "right"}   # BTN_DPAD_UP/DOWN/LEFT/RIGHT
HAT_AXES = {16: "x", 17: "y"}                                        # ABS_HAT0X / ABS_HAT0Y
NAV_REPEAT_DELAY = 0.42
NAV_REPEAT_RATE = 0.15
_dpad_keys = set()
_hat = {"x": 0, "y": 0}
_stick = {"x": 0.0, "y": 0.0}
_nav_held = {"dir": None, "next": 0.0}
_stick_ranges = {}          # fd -> {axis: (min, max)}
STICK_DEADZONE = 0.55


def _abs_range(fd, axis):
    """(min, max) of an absolute axis, via EVIOCGABS — used to normalise the stick."""
    buf = bytearray(24)
    try:
        fcntl.ioctl(fd, 0x80184540 + axis, buf)
    except Exception:
        return None
    _value, lo, hi, _fuzz, _flat, _res = struct.unpack("6i", buf)
    return (lo, hi) if hi > lo else None
_used_axes = set()


def _input_devices():
    """event device path -> name, from /proc/bus/input/devices (skips keyboard/mouse faces)."""
    out = {}
    try:
        with open("/proc/bus/input/devices") as f:
            blocks = f.read().split("\n\n")
        for block in blocks:
            name, handlers = "", []
            for line in block.splitlines():
                if line.startswith("N: Name="):
                    name = line.split("=", 1)[1].strip().strip('"')
                elif line.startswith("H: Handlers="):
                    handlers = line.split("=", 1)[1].split()
            if not name:
                continue
            low = name.lower()
            if any(x in low for x in ("keyboard", "mouse", "touchpad", "video bus", "power button")):
                continue
            for h in handlers:
                if h.startswith("event"):
                    out["/dev/input/" + h] = name
    except Exception:
        pass
    return out


def _feed_key(code, val, now=None):
    """Track Home and Start state; fire the menu combo when both are pressed together and
    remember when a Home-only press started (2 s hold -> power menu).
    val: 1 = press, 0 = release, 2 = auto-repeat (ignored).  Returns True if the combo fired."""
    global _home_down, _start_down, _home_last, _start_last, _home_hold_start, _home_hold_latched
    if val == 2 or code not in HOME_KEYS + START_KEYS:
        return False
    now = time.time() if now is None else now
    if code in HOME_KEYS:
        if val:
            if not _home_down:
                _home_hold_start = now
                _home_hold_latched = False
            _home_down = True
            _home_last = now
        else:
            _home_down = False
            _home_hold_start = 0.0
            _home_hold_latched = False
    if code in START_KEYS:
        if val:
            _start_down = True
            _start_last = now
        else:
            _start_down = False
    if not val:
        return False
    if code in HOME_KEYS and (_start_down or (now - _start_last) <= COMBO_WINDOW):
        _home_hold_latched = True
        return combo_pressed()
    if code in START_KEYS and (_home_down or (now - _home_last) <= COMBO_WINDOW):
        _home_hold_latched = True
        return combo_pressed()
    return False


def _check_power_hold(now=None):
    """Home held on its own for POWER_HOLD_SECONDS (no Start) -> open the power menu.
    Only when the launcher owns the screen: during a game/stream the game menu is Home+Start."""
    global _home_hold_latched
    if not _home_down or _start_down or _home_hold_latched or not _home_hold_start:
        return False
    now = time.time() if now is None else now
    if now - _home_hold_start < POWER_HOLD_SECONDS:
        return False
    _home_hold_latched = True
    if S.busy is not None:
        return False
    log("home hold 2s -> power menu")
    _nav_emit("power")
    return True


def _nav_dir():
    """Current d-pad direction from held BTN_DPAD_* keys and the hat axes (buttons win)."""
    for d in ("up", "down", "left", "right"):
        if d in _dpad_keys:
            return d
    x, y = _hat["x"], _hat["y"]
    if x < 0:
        return "left"
    if x > 0:
        return "right"
    if y < 0:
        return "up"
    if y > 0:
        return "down"
    sx, sy = _stick["x"], _stick["y"]
    if max(abs(sx), abs(sy)) >= STICK_DEADZONE:
        if abs(sx) >= abs(sy):
            return "left" if sx < 0 else "right"
        return "up" if sy < 0 else "down"
    return None


def _nav_emit(direction):
    S.nav_seq = int(getattr(S, "nav_seq", 0) or 0) + 1
    S.nav_last = {"seq": S.nav_seq, "dir": direction}
    with S.nav_cond:
        S.nav_cond.notify_all()


def _nav_sync():
    """Recompute the d-pad direction; emit on change and arm the auto-repeat timer."""
    cur = _nav_dir()
    if cur == _nav_held["dir"]:
        return
    _nav_held["dir"] = cur
    if cur:
        _nav_held["next"] = time.time() + NAV_REPEAT_DELAY
        _nav_emit(cur)


def nav_repeat_loop():
    """Auto-repeat while a direction is held, and watch the Home hold timer."""
    while True:
        time.sleep(0.02)
        d = _nav_held["dir"]
        if d and time.time() >= _nav_held["next"]:
            _nav_held["next"] = time.time() + NAV_REPEAT_RATE
            _nav_emit(d)
        _check_power_hold()


def events_in(data, now=None, stick_ranges=None):
    """Parse a raw evdev read: d-pad + left stick -> /api/nav, Home+Start -> game menu.
    Returns True if the Home+Start combo fired."""
    fired = False
    for off in range(0, len(data) - _EVENT.size + 1, _EVENT.size):
        _sec, _usec, typ, code, val = _EVENT.unpack_from(data, off)
        if typ == 1:                                    # EV_KEY
            if code in DPAD_BUTTONS and val != 2:
                if val:
                    _dpad_keys.add(DPAD_BUTTONS[code])
                else:
                    _dpad_keys.discard(DPAD_BUTTONS[code])
                _nav_sync()
            if _feed_key(code, val, now):
                fired = True
        elif typ == 3:                                  # EV_ABS
            if code in HAT_AXES:                        # hats: -1 / 0 / 1
                _hat["x" if code == 16 else "y"] = val
                _nav_sync()
            elif code in (0, 1) and stick_ranges:       # left stick (ABS_X / ABS_Y)
                lo, hi = stick_ranges.get(code) or (-32768, 32767)
                mid = (lo + hi) / 2.0
                span = (hi - mid) or 1.0
                _stick["x" if code == 0 else "y"] = max(-1.0, min(1.0, (val - mid) / span))
                _nav_sync()
    return fired


KWIN_RAISE_JS = """(function () {
    var action = %s;
    var wins = (typeof workspace.windowList === "function") ? workspace.windowList() : workspace.clientList();
    for (var i = 0; i < wins.length; ++i) {
        var w = wins[i];
        var id = (String(w.resourceClass || "") + " " + String(w.desktopFileName || "") + " " + String(w.caption || "")).toLowerCase();
        if (id.indexOf("umbra") < 0) continue;
        if (action === "minimize") { w.minimized = true; }
        else { workspace.activeWindow = w; }
    }
})();
"""


def _busctl_user(*args):
    env = dict(os.environ)
    env.setdefault("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid())
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/%d/bus" % os.getuid())
    try:
        subprocess.run(["busctl", "--user", *args], env=env, timeout=3,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


def kwin_script(action):
    """Ask KWin (its scripting interface) to reactivate / minimize the Umbra window.
    On Wayland GTK's present() can be denied by focus-stealing prevention — e.g. while a
    fullscreen Moonlight stream owns the screen — so this is the reliable fallback."""
    path = os.path.join(BASE, "kwin_umbra.js")
    try:
        os.makedirs(BASE, exist_ok=True)
        with open(path, "w") as f:
            f.write(KWIN_RAISE_JS % json.dumps("minimize" if action == "minimize" else "raise"))
    except Exception:
        return False
    ok = False
    ok |= _busctl_user("call", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting",
                       "unloadScript", "s", "kwin_umbra")
    ok |= _busctl_user("call", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting",
                       "loadScript", "s", path)
    ok |= _busctl_user("call", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", "start")
    return ok


def _check_window_state(action):
    win = S.gtk_win
    if win is None:
        return False
    try:
        active = bool(win.is_active())
    except Exception:
        return False
    if action == "present" and not active:
        log("window: present denied -> kwin raise")
        kwin_script("raise")
    elif action == "minimize" and active:
        log("window: minimize ignored -> kwin minimize")
        kwin_script("minimize")
    return False


def window_action(action):
    """present / minimize the launcher window (the GTK loop runs on another thread).
    Verifies ~0.45 s later that the compositor really did it, and falls back to a KWin
    script when the Wayland activation request was refused."""
    win, g = S.gtk_win, S.glib
    if win is None or g is None:
        return False
    fn = {"present": win.present, "minimize": win.minimize}.get(action)
    if fn is None:
        return False
    try:
        g.idle_add(lambda: (fn(), False)[1])
    except Exception:
        return False
    try:
        threading.Timer(0.45, lambda: g.idle_add(lambda: _check_window_state(action))).start()
    except Exception:
        pass
    return True


def _proc_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def _descendants(pid):
    """Every descendant pid of `pid` (walking /proc/*/stat), so a flatpak/bwrap wrapper's
    inner emulator process is found too."""
    kids = {}
    try:
        for entry in os.listdir("/proc"):
            if not entry.isdigit():
                continue
            try:
                with open("/proc/%s/stat" % entry) as f:
                    stat = f.read()
                after = stat[stat.rfind(")") + 2:].split()   # fields after the comm
                ppid = int(after[1])
            except Exception:
                continue
            kids.setdefault(ppid, []).append(int(entry))
    except Exception:
        return []
    out, stack = [], [pid]
    while stack:
        cur = stack.pop()
        for k in kids.get(cur, []):
            out.append(k)
            stack.append(k)
    return out


def _reap_tree(pids, grace=2.5):
    """Wait for the tree to exit after SIGTERM, then SIGKILL whatever is left."""
    deadline = time.time() + grace
    while time.time() < deadline:
        if not any(_proc_alive(q) for q in pids):
            return
        time.sleep(0.1)
    for q in pids:
        if _proc_alive(q):
            try:
                os.kill(q, signal.SIGKILL)
            except Exception:
                pass


def terminate_tree(p):
    """SIGTERM the process group *and* every descendant, then SIGKILL stragglers.

    flatpak run spawns the real emulator through bwrap; when the wrapper dies the inner
    process can survive a plain group signal (PrimeHack/Dolphin does), so walk the tree."""
    if p is None:
        return
    pids = _descendants(p.pid) + [p.pid]
    try:
        pgid = os.getpgid(p.pid)
    except Exception:
        pgid = None
    try:
        os.killpg(p.pid, signal.SIGTERM)
    except Exception:
        pass
    for q in reversed(pids):
        try:
            if pgid is not None and os.getpgid(q) == pgid:
                continue          # already got the process-group signal — don't double-signal
            os.kill(q, signal.SIGTERM)
        except Exception:
            pass
    threading.Thread(target=_reap_tree, args=(pids,), daemon=True).start()


def quit_game():
    """Terminate the running emulator (or Moonlight) — its process group and every child."""
    p = S.proc
    log("game menu: quit requested")
    terminate_tree(p)
    return {"ok": True}


def combo_pressed():
    """Home + Start: raise the launcher and open the game menu — during a local game
    or an active Moonlight stream."""
    b = S.busy
    if not b or cget("input.game_menu", True) is False:
        return False
    if b.get("kind") == "game":
        pass
    elif b.get("kind") == "moonlight" and b.get("phase") == "streaming":
        pass
    else:
        return False
    b["menu"] = True
    S.menu_seq = int(getattr(S, "menu_seq", 0) or 0) + 1     # global: a new session's first press must still be new
    b["menu_seq"] = S.menu_seq
    log("home+start -> game menu")
    window_action("present")
    _nav_emit("menu")          # instant wake-up for the page (no waiting for the next state poll)
    return True


def home_button_watcher():
    """Read evdev directly: browsers don't expose these buttons, and the page is
    frozen while a fullscreen emulator / stream covers the kiosk window anyway.
    select() wakes the instant a pad reports an event — nothing blocks the hot path."""
    fds = {}
    next_scan = 0.0
    while True:
        now = time.time()
        if now >= next_scan:
            next_scan = now + 1.5
            _rescan_devices(fds)
        if not fds:
            time.sleep(0.2)
            continue
        try:
            ready, _, _ = select.select(list(fds.values()), [], [], 0.5)
        except Exception:
            continue
        for fd in ready:
            try:
                data = os.read(fd, _EVENT.size * 64)
            except Exception:
                continue
            if data:
                events_in(data, stick_ranges=_stick_ranges.get(fd))


def _rescan_devices(fds):
    """Drop vanished input devices and open new ones (every ~1.5 s, outside the event path)."""
    global _home_down, _start_down, _home_hold_start, _home_hold_latched
    for path in list(fds):
        if not os.path.exists(path):
            try:
                fd = fds.pop(path)
                _stick_ranges.pop(fd, None)
                os.close(fd)
            except Exception:
                pass
            _home_down = _start_down = False
            _home_hold_start = 0.0
            _home_hold_latched = False
            _dpad_keys.clear()
            _hat["x"] = _hat["y"] = 0
            _stick["x"] = _stick["y"] = 0.0
            _nav_held["dir"] = None
    for path, name in _input_devices().items():
        if path in fds:
            continue
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            fds[path] = fd
            ranges = {}
            for axis in (0, 1):
                r = _abs_range(fd, axis)
                if r:
                    ranges[axis] = r
            if ranges:
                _stick_ranges[fd] = ranges
            S.nav_bridge = True          # a readable input device is open: the page can rely on /api/nav
            log(f"input watcher: {path} ({name})")
        except Exception:
            pass


def _run_game(syskey, rom):
    s = SYS_BY_KEY[syskey]
    rompath = os.path.join(rom_root(), s["dir"], rom)
    if not os.path.isfile(rompath):
        notice("Game file not found.")
        _clear_busy()
        return
    title = clean_title(rom)
    cmd = s["cmd"](rompath)
    log(f"launch {syskey} {title}: {' '.join(cmd)}")
    try:
        p = _spawn(cmd, f"emu-{syskey}.log")
        S.proc = p
        _set_busy(kind="game", phase="starting", title=title, sub=f"Starting {s['name']}…",
                  started=time.time())
        rc = _wait_proc(p)
        log(f"exit {syskey} {title} rc={rc}")
        push_recent(syskey, rom, title)
    except Exception as e:
        log(f"launch error {e}")
        notice(f"Could not start {title}: {e}")
    finally:
        S.proc = None
        _clear_busy()
        window_action("present")           # come back to the launcher once the game closes


def _run_moonlight():
    try:
        if not hybrid_mode():
            notice("Emulation-only mode — enable Hybrid mode in Settings to stream from your PC.")
            log("moonlight: blocked (emulation-only mode)")
            return
        if not cget("moonlight.enabled") or not (cget("moonlight.host") or "").strip():
            notice("Moonlight is not configured — add your streaming host in Settings.")
            log("moonlight: no host configured")
            return
        if S.cancel.is_set():
            log("moonlight: cancelled before wake")
            notice("Wake cancelled.")
            return
        if not host_online(force=True):
            _set_busy(kind="moonlight", phase="waking", title="PLAY ON PC",
                      sub="Sending a wake packet to the desktop PC…", started=time.time())
            send_wol()
            t0 = time.time()
            while time.time() - t0 < 90:
                if S.cancel.is_set():
                    log("moonlight: wake cancelled")
                    notice("Wake cancelled.")
                    return
                if host_online(force=True):
                    break
                time.sleep(0.25)
            if not host_online(force=True):
                log("moonlight: host never came online")
                notice("The desktop PC is not responding. Turn it on and try again.")
                return
        if S.cancel.is_set():
            log("moonlight: cancelled before stream")
            notice("Wake cancelled.")
            return
        _set_busy(kind="moonlight", phase="streaming", title="PLAY ON PC",
                  sub="Launching Moonlight — Steam Big Picture", started=time.time())
        mapp = cget("moonlight.flatpak") or "com.moonlight_stream.Moonlight"
        cmd = ["flatpak", "run", mapp, "stream",
               cget("moonlight.host") or "", cget("moonlight.app") or ""]
        log("launch moonlight: " + " ".join(cmd))
        p = _spawn(cmd, "moonlight.log")
        S.proc = p
        rc = _wait_proc(p)
        log(f"moonlight exit rc={rc}")
    except Exception as e:
        log(f"moonlight error {e}")
        notice(f"Moonlight failed to start: {e}")
    finally:
        S.proc = None
        S.cancel.clear()
        _clear_busy()


def start_launch(payload):
    kind = payload.get("kind")
    with S.lock:
        if S.busy:
            return {"error": "Something is already running."}
        S.cancel.clear()
        if kind == "moonlight":
            if not hybrid_mode():
                return {"error": "Emulation-only mode — turn Hybrid mode on in Settings to stream from your PC."}
            _set_busy(kind="moonlight", phase="connecting", title="PLAY ON PC",
                      sub="Contacting the desktop…", started=time.time())
            threading.Thread(target=_run_moonlight, daemon=True).start()
            return {"ok": True}
        if kind == "game":
            syskey = payload.get("system")
            rom = payload.get("rom")
            if syskey not in SYS_BY_KEY or not rom or "/" in rom or "\\" in rom:
                return {"error": "Bad request."}
            s = SYS_BY_KEY[syskey]
            if not system_enabled(syskey):
                return {"error": "That system is disabled in Settings."}
            if not os.path.isfile(os.path.join(rom_root(), s["dir"], rom)):
                return {"error": "Game file not found."}
            _set_busy(kind="game", phase="starting", title=clean_title(rom),
                      sub=f"Starting {s['name']}…", started=time.time())
            threading.Thread(target=_run_game, args=(syskey, rom), daemon=True).start()
            return {"ok": True}
    return {"error": "Bad request."}


def _run_power(candidates):
    """Run the first power command that succeeds. `sudo -n` is preferred (the installer adds a
    NOPASSWD rule for systemctl poweroff/reboot); plain `systemctl poweroff` needs a polkit agent
    or an active local session, which the bare kwin kiosk session does not have."""
    for cmd in candidates:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        except Exception as e:
            log(f"power: {' '.join(cmd)} failed: {e}")
            continue
        if r.returncode == 0:
            log("power: ran " + " ".join(cmd))
            return {"ok": True}
        log(f"power: {' '.join(cmd)} rc={r.returncode} {(r.stderr or '').strip()[:160]}")
    log("power: all candidates failed")
    return {"ok": False, "error": "power command failed — see the launcher log"}


def do_power(action):
    log(f"power {action}")
    if action == "desktop":
        open(FLAG_DESKTOP, "w").write("1")
        threading.Thread(target=lambda: (time.sleep(0.4), os._exit(0)), daemon=True).start()
        return {"ok": True}
    if action not in ("shutdown", "restart", "reboot"):
        return {"ok": False, "error": "bad action"}
    want = "shutdown" if action == "shutdown" else "reboot"
    base = shlex.split(cget(f"power.{want}") or "") or ["systemctl",
                                                         "poweroff" if want == "shutdown" else "reboot"]
    cands = []
    helper = os.path.join(HOME, "clean_poweroff.sh")
    if want == "shutdown" and base[:1] == ["systemctl"] and os.path.isfile(helper):
        # disconnect Moonlight gracefully so the host can reset its displays, then power off
        cands.append(["sudo", "-n", "/bin/bash", helper])
    if base[:1] != ["sudo"] and os.path.exists("/usr/bin/sudo"):
        cands.append(["sudo", "-n"] + base)
    cands.append(base)
    return _run_power(cands)


# --------------------------------------------------------------------------- #
# sysinfo
# --------------------------------------------------------------------------- #
def _local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return ""


def _display_info():
    try:
        env = dict(os.environ)
        out = subprocess.run(["kscreen-doctor", "-o"], capture_output=True, text=True, timeout=4, env=env).stdout
        out = _strip_ansi(out)
        m = re.search(r"Geometry:\s*[\d,]+ (\d+)x(\d+)", out)
        if m:
            return f"{m.group(1)}x{m.group(2)}"
    except Exception:
        pass
    return ""


def _kscreen_env():
    """Environment for kscreen-doctor — the kiosk session has no systemd user session env."""
    env = dict(os.environ)
    try:
        env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{os.getuid()}/bus")
    except Exception:
        pass
    return env


_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _strip_ansi(s):
    """kscreen-doctor always colours its output (even into a pipe) — parsing needs it plain."""
    return _ANSI_RE.sub("", s or "")


def _kscreen_outputs():
    """[(name, ready, current_mode, [modes])] from `kscreen-doctor -o` (empty when unavailable)."""
    if not shutil.which("kscreen-doctor"):
        return []
    try:
        out = subprocess.run(["kscreen-doctor", "-o"], capture_output=True, text=True,
                             timeout=4, env=_kscreen_env()).stdout
    except Exception:
        return []
    out = _strip_ansi(out)
    outs = []
    for blk in re.split(r"^Output:\s+", out, flags=re.M)[1:]:
        head = blk.splitlines()[0].split()
        name = head[1] if len(head) > 1 else ""
        if not name:
            continue
        ready = ("enabled" in blk) and ("connected" in blk)
        m = re.search(r"Modes:\s*(.*)", blk)
        modes = []
        cur = ""
        if m:
            for tok in m.group(1).split():
                mode = tok.split(":", 1)[-1]
                if mode.endswith("*"):
                    cur = mode[:-1]
                    mode = cur
                modes.append(mode)
        outs.append((name, ready, cur, modes))
    return outs


def apply_display_mode(mode=None):
    """Force the kiosk output to `display.mode` (e.g. 1920x1080@60) when it is on another mode.

    The living-room TVs showed a tear band at 2560x1440 that vanished at 1920x1080, so the kiosk
    pins its own output mode instead of trusting whatever KWin remembered. No-op when the mode is
    already active, when it is not offered by the display, or when kscreen-doctor is missing
    (then the desktop's own mode is left alone). Returns the mode string that was set, or "".
    """
    mode = (cget("display.mode", "") if mode is None else mode) or ""
    mode = str(mode).strip()
    if not mode:
        return ""
    for name, ready, cur, modes in _kscreen_outputs():
        if not ready:
            continue
        pick = next((m for m in modes if m == mode or m.startswith(mode)), "")
        if not pick or cur == pick:
            continue
        try:
            subprocess.run(["kscreen-doctor", f"output.{name}.mode.{pick}"],
                           capture_output=True, text=True, timeout=6, env=_kscreen_env())
            log(f"display: {name} mode {cur or '?'} -> {pick}")
            return pick
        except Exception as e:
            log(f"display: kscreen-doctor failed: {e}")
    return ""


def _uptime_str():
    try:
        up = float(open("/proc/uptime").read().split()[0])
        h, m = int(up // 3600), int((up % 3600) // 60)
        return f"{h}h {m:02d}m" if h else f"{m}m"
    except Exception:
        return ""


def collect_sysinfo():
    d = {}
    try:
        d["hostname"] = socket.gethostname()
        d["ip"] = _local_ip()
        d["display"] = _display_info()
        du = shutil.disk_usage(BASE)
        d["disk"] = f"{du.free / 1e9:.0f} GB free of {du.total / 1e9:.0f} GB"
        d["uptime"] = _uptime_str()
    except Exception:
        pass
    S.sysinfo = d


# --------------------------------------------------------------------------- #
# HTTP server
# --------------------------------------------------------------------------- #
CT = {
    ".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".ttf": "font/ttf", ".woff2": "font/woff2",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
    ".svg": "image/svg+xml", ".json": "application/json", ".ico": "image/x-icon",
}


def safe_join(root, rel):
    p = os.path.normpath(os.path.join(root, rel.lstrip("/")))
    if not p.startswith(os.path.normpath(root)):
        return None
    return p


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body=b"", ctype="application/octet-stream", headers=None):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj), "application/json")

    def _file(self, path):
        if not path or not os.path.isfile(path):
            return self._send(404, "not found", "text/plain")
        ext = os.path.splitext(path)[1].lower()
        try:
            with open(path, "rb") as f:
                data = f.read()
        except Exception:
            return self._send(404, "not found", "text/plain")
        self._send(200, data, CT.get(ext, "application/octet-stream"))

    def do_GET(self):
        u = urlparse(self.path)
        path = unquote(u.path)
        if path in ("/", "/index.html"):
            return self._file(os.path.join(STATIC, "index.html"))
        if path.startswith("/static/"):
            return self._file(safe_join(STATIC, path[len("/static/"):]))
        if path.startswith("/covers/"):
            return self._file(safe_join(COVERDIR, path[len("/covers/"):]))
        if path == "/api/state":
            return self._json(state_payload())
        if path == "/api/ping":
            return self._json({"ok": True, "version": VERSION})
        if path == "/api/config":
            return self._json(config_public())
        if path == "/api/art":
            qs = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
            return self._json(art_list(qs))
        if path == "/api/nav":
            # long-poll: sleep until a new d-pad direction is pushed (up to 12 s)
            try:
                since = int(urllib.parse.parse_qs(u.query).get("since", ["0"])[0])
            except Exception:
                since = 0
            deadline = time.time() + 12.0
            with S.nav_cond:
                while S.nav_seq <= since:
                    remain = deadline - time.time()
                    if remain <= 0:
                        break
                    S.nav_cond.wait(min(remain, 1.0))
            if S.nav_seq > since:
                return self._json({"seq": S.nav_seq, "dir": S.nav_last.get("dir") or ""})
            return self._json({"seq": since, "dir": ""})
        return self._send(404, "not found", "text/plain")

    def do_POST(self):
        u = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw.decode() or "{}")
        except Exception:
            body = {}
        if u.path == "/api/launch":
            res = start_launch(body if isinstance(body, dict) else {})
            return self._json(res, 200 if res.get("ok") else 400)
        if u.path == "/api/test-host":
            online = host_online(force=True) if (cget("moonlight.enabled") and cget("moonlight.host")) else False
            return self._json({"ok": True, "online": online})
        if u.path == "/api/cancel":
            return self._json(cancel_launch())
        if u.path == "/api/window":
            act = (body or {}).get("action") if isinstance(body, dict) else None
            if act in ("present", "minimize"):
                return self._json({"ok": window_action(act)})
            return self._json({"ok": False}, 400)
        if u.path == "/api/game-menu":
            act = (body or {}).get("action") if isinstance(body, dict) else None
            if act == "quit":
                return self._json(quit_game())
            if act == "resume":
                if S.busy:
                    S.busy.pop("menu", None)
                window_action("minimize")
                return self._json({"ok": True})
            if act == "open":
                ok = combo_pressed()
                return self._json({"ok": True, "menu": ok})
            return self._json({"error": "bad action"}, 400)
        if u.path == "/api/power":
            act = (body or {}).get("action")
            if act in ("shutdown", "restart", "desktop"):
                return self._json(do_power(act))
            return self._json({"error": "bad action"}, 400)
        if u.path == "/api/pads":
            S.pads = {"count": int(body.get("count") or 0), "name": str(body.get("name") or "")}
            return self._json({"ok": True})
        if u.path == "/api/log":
            log(f"client: {raw.decode(errors='ignore')[:400]}")
            return self._json({"ok": True})
        if u.path == "/api/rescan":
            threading.Thread(target=build_library, daemon=True).start()
            ensure_covers_async()
            ensure_metadata_async()
            return self._json({"ok": True})
        if u.path == "/api/config":
            patch = body.get("patch") if isinstance(body, dict) and isinstance(body.get("patch"), dict) else body
            if not isinstance(patch, dict):
                return self._json({"error": "bad request"}, 400)
            apply_config_patch(patch)
            return self._json({"ok": True, "config": config_public()})
        if u.path == "/api/meta":
            res = meta_save(body if isinstance(body, dict) else {})
            return self._json(res, 200 if res.get("ok") else 400)
        if u.path == "/api/art/use":
            res = art_use(body if isinstance(body, dict) else {})
            return self._json(res, 200 if res.get("ok") else 400)
        if u.path == "/api/art/refetch":
            res = art_refetch(body if isinstance(body, dict) else {})
            return self._json(res, 200 if res.get("ok") else 400)
        if u.path == "/api/theme":
            name = (body or {}).get("theme") if isinstance(body, dict) else None
            ok = set_theme(name)
            if ok:
                return self._json({"ok": True, "theme": ok})
            return self._json({"error": "bad theme"}, 400)
        return self._json({"error": "not found"}, 404)


def _controller_names():
    out = []
    try:
        with open("/proc/bus/input/devices") as f:
            for line in f:
                if line.startswith("N: Name="):
                    nm = line.split("=", 1)[1].strip().strip('"')
                    n = nm.lower()
                    if ("controller" in n or "gamepad" in n or "joystick" in n) \
                            and "keyboard" not in n and "mouse" not in n and "idle" not in n:
                        out.append(nm)
    except Exception:
        pass
    return out


def gamepad_present():
    return bool(_controller_names())


def controller_name():
    names = _controller_names()
    return names[0] if names else ""


# --------------------------------------------------------------------------- #
# Steam library (Web API) — random cover art for the PLAY ON PC carousel
# --------------------------------------------------------------------------- #
STEAM_TTL = 7 * 86400


def steam_enabled():
    st = CFG.get("steam") or {}
    if not st.get("enabled"):
        return False
    return bool(str(st.get("api_key") or "").strip() and str(st.get("steam_id") or "").strip())


def steam_load_cache():
    try:
        d = load_json(STEAM_CACHE, None)
        if isinstance(d, dict) and isinstance(d.get("apps"), list):
            return d
    except Exception:
        pass
    return {"ts": 0, "count": 0, "apps": []}


def steam_refresh(force=False):
    """Pull owned games (appid + name + playtime) from IPlayerService/GetOwnedGames."""
    try:
        cur = steam_load_cache()
        if not force and cur.get("apps") and time.time() - cur.get("ts", 0) < STEAM_TTL:
            S.steam = cur
            return cur
        if not steam_enabled():
            S.steam = steam_load_cache()
            return S.steam
        key = (cget("steam.api_key") or "").strip()
        sid = str(cget("steam.steam_id") or "").strip()
        url = ("https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/"
               "?key=" + urllib.parse.quote(key) + "&steamid=" + urllib.parse.quote(sid) +
               "&include_appinfo=1&include_played_free_games=1&format=json")
        req = urllib.request.Request(url, headers={"User-Agent": "umbra-launcher"})
        with urllib.request.urlopen(req, timeout=25) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        games = (d.get("response") or {}).get("games") or []
        apps = [{"id": int(g["appid"]), "n": g.get("name") or "", "t": int(g.get("playtime_forever") or 0)}
                for g in games if g.get("appid")]
        out = {"ts": time.time(), "count": len(apps), "apps": apps}
        save_json(STEAM_CACHE, out)
        S.steam = out
        log(f"steam: {len(apps)} games cached")
        return out
    except Exception as e:
        log(f"steam refresh failed: {e}")
        S.steam = steam_load_cache()
        return S.steam


def steam_refresh_async(force=False):
    threading.Thread(target=steam_refresh, args=(force,), daemon=True).start()


def apply_config_patch(patch, save=True):
    """Merge a {dotted.key: value} or nested dict patch into the config, then
    refresh everything derived from it (library, steam feed, host probe)."""
    flat = {}
    def walk(prefix, node):
        for k, v in node.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict) and k not in ("systems",):
                walk(key, v)
            else:
                flat[key] = v
    walk("", patch)
    for k, v in flat.items():
        set_config_path(k, v)
    if save:
        save_config()
    log(f"config updated: {', '.join(sorted(flat))}")
    _host_cache["ts"] = 0.0
    load_prefs()
    if build_library:  # noqa: F821 — defined above in module order
        build_library()
    if steam_enabled():
        steam_refresh_async(force=True)
    if "sgdb" in patch or any(str(k).startswith("sgdb.") for k in flat):
        _art_cache.clear()
        ensure_metadata_async()
    return CFG


def state_payload():
    return {
        "rev": S.rev,
        "clock": time.strftime("%H:%M"),
        "kiosk": True,
        "mode": ui_mode(),
        "host": {"online": host_online() if (hybrid_mode() and cget("moonlight.enabled") and cget("moonlight.host")) else False,
                 "addr": cget("moonlight.host") or ""},
        "busy": S.busy,
        "systems": S.lib,
        "recent": S.recent,
        "pads": S.pads,
        "pad_present": gamepad_present(),
        "onboard": bool(os.environ.get("UMBRA_KEYBOARD") or os.environ.get("ARCADE_KEYBOARD")),
        "notice": S.notice,
        "sysinfo": S.sysinfo,
        "moonlight": {"host": cget("moonlight.host") or "", "app": cget("moonlight.app") or "",
                      "enabled": bool(cget("moonlight.enabled")), "label": cget("moonlight.label") or ""},
        "room_name": CFG.get("room_name") or "Living Room",
        "systems_all": [{"key": s["key"], "name": s["name"], "short": s["short"],
                         "enabled": system_enabled(s["key"])} for s in SYSTEMS],
        "config_path": CONFIG_PATH,
        "config": config_public(),
        "version": VERSION,
        "theme": S.prefs.get("theme", "umbra"),
        "nav": {"seq": S.nav_seq, "bridge": bool(S.nav_bridge)},
        "pad_name": controller_name(),
        "steam": {"count": int(S.steam.get("count") or len(S.steam.get("apps") or [])),
                  "apps": [a["id"] for a in (S.steam.get("apps") or [])]},
        "settings": {},
    }


# --------------------------------------------------------------------------- #
# GUI
# --------------------------------------------------------------------------- #
def run_gui():
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("WebKit", "6.0")
    from gi.repository import Gtk, WebKit, GLib

    app = Gtk.Application(application_id="io.umbra.launcher")

    def on_activate(app_):
        win = Gtk.ApplicationWindow(application=app_)
        win.set_title("UMBRA")
        win.set_decorated(False)
        win.set_cursor_from_name("none")
        try:
            win.set_default_size(1920, 1080)
        except Exception:
            pass

        wv = WebKit.WebView()
        wv.set_size_request(640, 360)
        s = wv.get_settings()
        try:
            s.set_enable_developer_extras(bool(os.environ.get("UMBRA_DEV") or os.environ.get("ARCADE_DEV")))
            s.set_enable_write_console_messages_to_stdout(bool(os.environ.get("UMBRA_DEV") or os.environ.get("ARCADE_DEV")))
            s.set_enable_smooth_scrolling(True)
            s.set_media_playback_requires_user_gesture(False)
        except Exception:
            pass
        wv.connect("context-menu", lambda *_a: True)
        wv.load_uri(f"http://127.0.0.1:{port()}/")
        win.set_child(wv)
        S.gtk_win = win
        S.glib = GLib
        win.present()
        try:
            win.fullscreen()
        except Exception:
            pass
        # keep window in front if kwin decides to focus something else
        try:
            GLib.timeout_add_seconds(20, lambda: ((win.present() if not S.busy else None), False)[1])
        except Exception:
            pass

    app.connect("activate", on_activate)
    app.run(None)


def _cli_set(pairs):
    load_config()
    for pair in pairs:
        if "=" not in pair:
            print(f"bad --set argument: {pair} (expected key=value)", file=sys.stderr)
            return 2
        key, raw = pair.split("=", 1)
        try:
            val = json.loads(raw)
        except Exception:
            val = raw
        set_config_path(key.strip(), val)
    save_config()
    print(json.dumps(config_public(), indent=2))
    return 0


def main():
    args = sys.argv[1:]
    if "--version" in args:
        print(f"umbra {VERSION}")
        return
    if "--print-config" in args:
        load_config()
        print(json.dumps(config_public(), indent=2))
        return
    if "--list-systems" in args:
        load_config()
        for s in SYSTEMS:
            print(f"{'on ' if system_enabled(s['key']) else 'off'}  {s['key']:10s} {s['name']}")
        return
    if "--set" in args:
        i = args.index("--set") + 1
        vals = []
        while i < len(args) and "=" in args[i]:
            vals.append(args[i]); i += 1
        sys.exit(_cli_set(vals))

    web_only = "--web-only" in args
    load_config()
    for d in _log_dirs():
        os.makedirs(d, exist_ok=True)
    if not os.path.exists(CONFIG_PATH):
        save_config()                      # first run: drop an editable config.json
        log(f"config written: {CONFIG_PATH}")
    load_recent()
    load_prefs()
    # kiosk: pin the output mode configured in display.mode (see apply_display_mode)
    try:
        apply_display_mode()
    except Exception as e:
        log(f"display: {e}")
    collect_sysinfo()
    build_library()
    log(f"start umbra {VERSION} (web_only={web_only}) rev={S.rev} config={CONFIG_PATH}")
    if cget("covers.fetch", True):
        ensure_covers_async()
    ensure_metadata_async()
    S.steam = steam_load_cache()
    if steam_enabled():
        steam_refresh_async()

    srv = ThreadingHTTPServer(("127.0.0.1", port()), Handler)
    srv.daemon_threads = True
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    threading.Thread(target=home_button_watcher, daemon=True).start()
    threading.Thread(target=nav_repeat_loop, daemon=True).start()
    # refresh sysinfo (display etc.) every 60s
    def _refresh_sysinfo():
        while True:
            time.sleep(60)
            collect_sysinfo()
            build_library()
    threading.Thread(target=_refresh_sysinfo, daemon=True).start()

    if web_only:
        log("web-only mode; Ctrl-C to stop")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            return
    signal.signal(signal.SIGTERM, lambda *_: os._exit(0))
    run_gui()


if __name__ == "__main__":
    main()
