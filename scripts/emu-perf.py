#!/usr/bin/env python3
"""Apply a 1080p / performance profile to every emulator Umbra launches.

What it does (idempotent — safe to run again after an emulator updates):

  RetroArch      appendconfig ($UMBRA_HOME/config/retroarch.cfg by default):
                 fullscreen 1080p, vsync, threaded video, no shaders, no integer scaling,
                 billinear (non-smooth) scaling, N64 render size 960x720
  Dolphin        Vulkan backend, fullscreen 1920x1080, 2x internal resolution, vsync,
  PrimeHack      fast depth calc, MSAA off, shaders compiled async, pause-on-focus-loss off
  PCSX2          auto renderer (Vulkan on Linux), 2x upscale, vsync on, FXAA/CAS off
  PPSSPP         Vulkan backend, 4x PSP resolution (= 1920x1088), no frame skip, vsync
  Flycast        1080p render resolution, fullscreen
  Azahar         left at defaults (3DS is off by default; the config is Qt QSettings)
  Moonlight      vsync + frame pacing on (readability of motion / no tearing); its stream
                 resolution and bitrate are left alone

Moonlight's stream resolution is intentionally NOT touched: it should stay at the host desktop's
resolution (set it in Moonlight's own Settings → Video).

Usage:
    scripts/emu-perf.py            # apply
    scripts/emu-perf.py --show     # print the values that would be written
    scripts/emu-perf.py --dry-run  # show the file changes without writing

Paths come from $UMBRA_HOME (default ~/.local/share/umbra), $UMBRA_CONFIG and the flatpak
ids in config.json (emulators.* / retroarch.flatpak), so it works for any user / install.
A copy of each file it touches is kept as <file>.umbra-bak the first time.
"""
import argparse
import json
import os
import shutil
import sys

HOME = os.path.expanduser("~")


def _expand(p):
    return os.path.abspath(os.path.expanduser(os.path.expandvars(p))) if p else ""


BASE = _expand(os.environ.get("UMBRA_HOME") or os.environ.get("ARCADE_HOME") or "~/.local/share/umbra")
CONFIG_PATH = _expand(os.environ.get("UMBRA_CONFIG") or os.path.join(BASE, "config.json"))

DEFAULTS = {
    "retroarch": {"config": "", "flatpak": "org.libretro.RetroArch"},
    "emulators": {
        "dolphin": "org.DolphinEmu.dolphin-emu",
        "primehack": "io.github.shiiion.primehack",
        "pcsx2": "net.pcsx2.PCSX2",
        "ppsspp": "org.ppsspp.PPSSPP",
        "flycast": "org.flycast.Flycast",
        "azahar": "org.azahar_emu.Azahar",
    },
    "moonlight": {"flatpak": "com.moonlight_stream.Moonlight"},
}


def load_cfg():
    cfg = json.loads(json.dumps(DEFAULTS))
    try:
        disk = json.load(open(CONFIG_PATH))
    except Exception:
        disk = {}
    for k, v in (disk or {}).items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    return cfg


def flatpak_cfg(app_id, *parts):
    """Config path inside a flatpak app's sandbox: ~/.var/app/<id>/config/<parts>."""
    return os.path.join(HOME, ".var", "app", app_id, "config", *parts)


# --------------------------------------------------------------------------- #
# profile tables
# --------------------------------------------------------------------------- #
# RetroArch appendconfig: quoted values (RetroArch's config format).
RA_KEYS = [
    ("video_fullscreen", '"true"'),
    ("video_vsync", '"true"'),
    ("video_smooth", '"false"'),
    ("video_scale_integer", '"false"'),
    ("video_threaded", '"true"'),
    ("video_max_swapchain_images", '"2"'),
    ("video_hard_sync", '"false"'),
    ("video_shader_enable", '"false"'),
    ("video_fullscreen_x", '"1920"'),
    ("video_fullscreen_y", '"1080"'),
    ("audio_sync", '"true"'),
    ("mupen64plus-43screensize", '"960x720"'),
]

# Dolphin & PrimeHack (same layout: Dolphin.ini + GFX.ini in config/dolphin-emu/)
DOLPHIN_INI = [
    ("Display", "Fullscreen", "True"),
    ("Display", "RenderToMain", "False"),
    ("Display", "FullscreenResolution", "1920x1080"),
    ("Core", "GFXBackend", "Vulkan"),
    ("Core", "CPUThread", "True"),
    ("Interface", "PauseOnFocusLost", "False"),
    ("Hardware", "VSync", "True"),
    ("DSP", "DSPThread", "True"),
]
DOLPHIN_GFX_INI = [
    ("Settings", "Backend", "Vulkan"),
    ("Settings", "InternalResolution", "2"),          # 2x native (~1280x1056 on GameCube) -> scaled to 1080p
    ("Settings", "MSAA", "1"),                        # 1x = no MSAA
    ("Settings", "SSAA", "False"),
    ("Settings", "FastDepthCalc", "True"),
    ("Settings", "ShaderCompilationMode", "2"),       # async ubershaders: no stutter while shaders compile
    ("Settings", "WaitForShadersBeforeStarting", "False"),
    ("Hardware", "VSync", "True"),
]

PCSX2_INI = [
    ("EmuCore/GS", "Renderer", "-1"),                 # -1 = Automatic (Vulkan on Linux)
    ("EmuCore/GS", "upscale_multiplier", "2"),        # 2x native -> ~1024x896 -> scaled to 1080p
    ("EmuCore/GS", "VsyncEnable", "true"),
    ("EmuCore/GS", "IntegerScaling", "false"),
    ("EmuCore/GS", "fxaa", "false"),
    ("EmuCore/GS", "CASMode", "0"),
    ("UI", "StartFullscreen", "true"),
]

PPSSPP_INI = [
    ("Graphics", "GraphicsBackend", "3 (VULKAN)"),
    ("Graphics", "InternalResolution", "4"),          # 4x PSP = 1920x1088
    ("Graphics", "FrameSkip", "0"),
    ("Graphics", "AutoFrameSkip", "False"),
    ("Graphics", "VSyncInterval", "True"),
]

FLYCAST_INI = [
    ("config", "rend.Resolution", "1080"),
    ("window", "fullscreen", "yes"),
    ("window", "width", "1920"),
    ("window", "height", "1080"),
]

# Moonlight (QSettings INI — key=value without spaces)
MOONLIGHT_KEYS = [
    ("General", "vsync", "true"),
    ("General", "framepacing", "true"),
]


# --------------------------------------------------------------------------- #
# tiny INI patcher (keeps every other line exactly as it was)
# --------------------------------------------------------------------------- #
def ini_set(path, section, key, value, dry=False, sep=" = "):
    """Set `key = value` inside [section]. Returns True when something changed."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        lines = []

    want_head = "[%s]" % section
    want_line = "%s%s%s" % (key, sep, value)
    out, i, n = [], 0, len(lines)
    found_section = False
    changed = False
    while i < n:
        line = lines[i]
        out.append(line)
        if line.strip().lower() == want_head.lower():
            found_section = True
            i += 1
            # walk the section body
            body_end = i
            while body_end < n and not lines[body_end].strip().startswith("["):
                body_end += 1
            replaced = False
            for j in range(i, body_end):
                stripped = lines[j].strip()
                if stripped.startswith(key) and "=" in stripped and stripped.split("=", 1)[0].strip() == key:
                    if stripped != want_line:
                        out.append(want_line)
                        changed = True
                    else:
                        out.append(lines[j])
                    replaced = True
                else:
                    out.append(lines[j])
            if not replaced:
                out.append(want_line)
                changed = True
            i = body_end
            continue
        i += 1
    if not found_section:
        if out and out[-1].strip():
            out.append("")
        out.append(want_head)
        out.append(want_line)
        changed = True
    if changed and not dry:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path) and not os.path.exists(path + ".umbra-bak"):
            shutil.copy2(path, path + ".umbra-bak")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(out) + "\n")
    return changed


def apply_ini(path, pairs, dry=False, label=None, sep=" = "):
    if not os.path.isdir(os.path.dirname(path)):
        print(f"  - {label or path}: skipped (not installed / no config dir yet)")
        return 0
    n = 0
    for section, key, value in pairs:
        if ini_set(path, section, key, value, dry=dry, sep=sep):
            n += 1
    print(f"  {'~' if dry else '✓'} {path}  ({n} change{'s' if n != 1 else ''})")
    return n


def main():
    ap = argparse.ArgumentParser(description="Apply the 1080p / performance profile to Umbra's emulators")
    ap.add_argument("--dry-run", action="store_true", help="show what would change without writing")
    ap.add_argument("--show", action="store_true", help="list the profile without touching files")
    args = ap.parse_args()
    dry = args.dry_run or args.show

    cfg = load_cfg()
    emu = cfg.get("emulators") or {}
    ra = cfg.get("retroarch") or {}
    total = 0

    print("RetroArch appendconfig")
    ra_cfg = _expand(ra.get("config") or "") or os.path.join(BASE, "config", "retroarch.cfg")
    if args.show:
        for k, v in RA_KEYS:
            print(f"    {k} = {v}")
    else:
        os.makedirs(os.path.dirname(ra_cfg), exist_ok=True)
        changed = []
        try:
            with open(ra_cfg) as f:
                existing = f.read()
        except FileNotFoundError:
            existing = ""
        for k, v in RA_KEYS:
            line = f"{k} = {v}"
            if f"\n{k} =" in "\n" + existing or existing.startswith(k + " ="):
                # replace an existing assignment in place
                new_lines = []
                for ln in existing.splitlines():
                    if ln.split("=", 1)[0].strip() == k:
                        if ln.strip() != line:
                            changed.append(k)
                            ln = line
                    new_lines.append(ln)
                existing = "\n".join(new_lines) + "\n"
            else:
                if existing and not existing.endswith("\n"):
                    existing += "\n"
                existing += line + "\n"
                changed.append(k)
        if changed and not dry:
            if os.path.exists(ra_cfg) and not os.path.exists(ra_cfg + ".umbra-bak"):
                shutil.copy2(ra_cfg, ra_cfg + ".umbra-bak")
            with open(ra_cfg, "w") as f:
                f.write(existing)
        print(f"  {'~' if dry else '✓'} {ra_cfg}  ({len(changed)} change{'s' if len(changed) != 1 else ''})")
        total += len(changed)

    print("Dolphin + PrimeHack")
    for key in ("dolphin", "primehack"):
        app = emu.get(key)
        if not app:
            continue
        d = flatpak_cfg(app, "dolphin-emu")
        if not os.path.isdir(d):
            print(f"  - {key}: skipped (not installed / no config dir yet)")
            continue
        total += apply_ini(os.path.join(d, "Dolphin.ini"), DOLPHIN_INI, dry, key)
        total += apply_ini(os.path.join(d, "GFX.ini"), DOLPHIN_GFX_INI, dry, key)

    print("PCSX2")
    if emu.get("pcsx2"):
        total += apply_ini(flatpak_cfg(emu["pcsx2"], "PCSX2", "inis", "PCSX2.ini"), PCSX2_INI, dry, "pcsx2")

    print("PPSSPP")
    if emu.get("ppsspp"):
        total += apply_ini(flatpak_cfg(emu["ppsspp"], "ppsspp", "PSP", "SYSTEM", "ppsspp.ini"), PPSSPP_INI, dry, "ppsspp")

    print("Flycast")
    if emu.get("flycast"):
        total += apply_ini(flatpak_cfg(emu["flycast"], "flycast", "emu.cfg"), FLYCAST_INI, dry, "flycast")

    print("Azahar (3DS)")
    az = emu.get("azahar")
    if az:
        print("  - Azahar uses Qt QSettings (qt-config.ini); 3DS is off by default — left at defaults.")

    print("Moonlight")
    ml_app = (cfg.get("moonlight") or {}).get("flatpak")
    if ml_app:
        ml_conf = flatpak_cfg(ml_app, "Moonlight Game Streaming Project", "Moonlight.conf")
        if os.path.exists(ml_conf):
            total += apply_ini(ml_conf, MOONLIGHT_KEYS, dry, "moonlight", sep="=")
        else:
            print("  - moonlight: skipped (not installed / no config yet)")
    print()
    print(("dry run — " if args.dry_run else "applied — ") + f"{total} setting(s) "
          + ("would change" if args.dry_run else "written") + " (restart the launcher to pick them up)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
