#!/usr/bin/env python3
"""Apply the Umbra KWin tweaks on a KDE/Wayland box (idempotent).

What it changes (all user-level, backed up as <file>.umbra-bak):

  ~/.config/kwinrc       [Compositing] AllowTearing=false
                         KWin 6 ships AllowTearing=true by default and uses async flips for
                         fullscreen windows that ask for them; on the living-room boxes that
                         showed up as a horizontal tear band.  With it off KWin always does a
                         synced page flip for fullscreen apps.

  ~/.config/kwinrulesrc  one window rule — "Umbra: emulator and stream apps start fullscreen,
                         no border".  Moonlight and the emulator flatpaks are forced fullscreen
                         with decorations off from their very first frame, so launching a game
                         no longer flashes a small window (title bar and all) over the launcher.
                         The rule matches the apps by Wayland app_id (wmclass regex).

  KWin reconfigure       `busctl --user call org.kde.KWin /KWin org.kde.KWin reconfigure` so a
                         running KWin picks both files up immediately (no restart needed).

Usage:
    scripts/kwin-tweaks.py            # apply
    scripts/kwin-tweaks.py --show     # print what would change
    scripts/kwin-tweaks.py --dry-run  # same as --show (nothing written)

The installer runs this for --kiosk installs; safe to re-run anytime.
"""
import argparse
import os
import subprocess
import sys
import uuid

HOME = os.path.expanduser("~")
KWINRC = os.path.join(HOME, ".config", "kwinrc")
KWINRULESRC = os.path.join(HOME, ".config", "kwinrulesrc")

RULE_DESC_PREFIX = "Umbra:"
RULE = {
    "Description": "Umbra: emulator and stream apps start fullscreen, no border",
    "wmclass": "(?i)(moonlight|dolphin|primehack|pcsx2|ppsspp|flycast|azahar|retroarch)",
    "wmclassmatch": "3",                 # Rules::RegExpMatch
    "fullscreen": "true",
    "fullscreenrule": "2",               # Rules::Force
    "decorationpolicy": "none",          # (KWin rewrites the legacy noborder* keys to this)
    "decorationpolicyrule": "2",
    "skiptaskbar": "true",
    "skiptaskbarrule": "2",
}

KWINRC_SETTINGS = [("Compositing", "AllowTearing", "false")]


# --------------------------------------------------------------------------- #
# tiny KConfig (INI) patcher — keeps every line it doesn't own exactly as-is
# --------------------------------------------------------------------------- #
def _read_lines(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read().splitlines()
    except FileNotFoundError:
        return []


def _kcfg_groups(lines):
    """{group: {key: value}} for the simple flat KConfig files we edit."""
    groups, cur = {}, None
    for ln in lines:
        s = ln.strip()
        if s.startswith("[") and s.endswith("]"):
            cur = s[1:-1].strip()
            groups.setdefault(cur, {})
        elif cur is not None and "=" in s and not s.startswith("#"):
            k, _, v = s.partition("=")
            groups[cur][k.strip()] = v.strip()
    return groups


def kcfg_set(path, group, key, value, dry=False):
    """Set key=value inside [group]. Returns True when the file would change."""
    lines = _read_lines(path)
    gstart = None
    for i, ln in enumerate(lines):
        s = ln.strip()
        if s.startswith("[") and s.endswith("]") and s[1:-1].strip() == group:
            gstart = i
            break
    if gstart is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append("[%s]" % group)
        lines.append("%s=%s" % (key, value))
        changed = True
    else:
        gend = len(lines)
        for j in range(gstart + 1, len(lines)):
            s = lines[j].strip()
            if s.startswith("[") and s.endswith("]"):
                gend = j
                break
        changed = False
        for j in range(gstart + 1, gend):
            s = lines[j].strip()
            if "=" in s and not s.startswith("#") and s.split("=", 1)[0].strip() == key:
                if s != "%s=%s" % (key, value):
                    lines[j] = "%s=%s" % (key, value)
                    changed = True
                break
        else:
            ins = gend
            while ins > gstart + 1 and not lines[ins - 1].strip():
                ins -= 1
            lines.insert(ins, "%s=%s" % (key, value))
            changed = True
    if changed and not dry:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        if os.path.exists(path) and not os.path.exists(path + ".umbra-bak"):
            with open(path, "rb") as src, open(path + ".umbra-bak", "wb") as dst:
                dst.write(src.read())
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    return changed


def _kwin_env():
    env = dict(os.environ)
    try:
        env.setdefault("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid())
        env.setdefault("DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/%d/bus" % os.getuid())
    except Exception:
        pass
    return env


def reconfigure():
    """Ask a running KWin to reload its config (silent no-op when KWin isn't running)."""
    if not shutil_which("busctl"):
        return False
    try:
        r = subprocess.run(["busctl", "--user", "call", "org.kde.KWin", "/KWin",
                            "org.kde.KWin", "reconfigure"],
                           capture_output=True, text=True, timeout=6, env=_kwin_env())
        return r.returncode == 0
    except Exception:
        return False


def shutil_which(name):
    for d in os.environ.get("PATH", "/usr/bin:/bin").split(os.pathsep):
        p = os.path.join(d, name)
        if os.access(p, os.X_OK):
            return p
    return None


# --------------------------------------------------------------------------- #
# the two files
# --------------------------------------------------------------------------- #
def tweak_kwinrc(dry):
    changed = 0
    for group, key, value in KWINRC_SETTINGS:
        if kcfg_set(KWINRC, group, key, value, dry=dry):
            changed += 1
    return changed


def tweak_kwinrulesrc(dry):
    """Add (or refresh) the Umbra fullscreen rule and keep [General] rules=/count= valid.

    KWin 6.8 reads rule ids from [General] rules=<uuid,...>; a listed id with no matching
    [uuid] group makes it drop the whole file on reload — hence both are always written together.
    """
    groups = _kcfg_groups(_read_lines(KWINRULESRC))
    general = groups.get("General", {})
    rules = [r.strip() for r in general.get("rules", "").split(",") if r.strip()]
    rid = next((r for r in rules
                if groups.get(r, {}).get("Description", "").startswith(RULE_DESC_PREFIX)), None)
    if rid is None:
        rid = str(uuid.uuid4())

    changed = 0
    for key, value in RULE.items():
        if kcfg_set(KWINRULESRC, rid, key, value, dry=dry):
            changed += 1
    if rid not in rules:
        rules.append(rid)
    if kcfg_set(KWINRULESRC, "General", "rules", ",".join(rules), dry=dry):
        changed += 1
    if kcfg_set(KWINRULESRC, "General", "count", str(len(rules)), dry=dry):
        changed += 1
    return changed, rid, len(rules)


def main():
    ap = argparse.ArgumentParser(description="Apply the Umbra KWin tweaks (tearing off, seamless fullscreen launches)")
    ap.add_argument("--dry-run", action="store_true", help="show what would change without writing")
    ap.add_argument("--show", action="store_true", help="same as --dry-run")
    args = ap.parse_args()
    dry = args.dry_run or args.show
    tag = "~" if dry else "✓"

    n1 = tweak_kwinrc(dry)
    print("%s %s  [Compositing] AllowTearing=false  (%d change%s)"
          % (tag, KWINRC, n1, "" if n1 == 1 else "s"))

    n2, rid, count = tweak_kwinrulesrc(dry)
    print("%s %s  rule %s + [General] rules=%d entries  (%d change%s)"
          % (tag, KWINRULESRC, rid, count, n2, "" if n2 == 1 else "s"))

    if dry:
        print("dry run — nothing written")
        return 0

    if reconfigure():
        print("✓ KWin reconfigured (running compositor picked the changes up)")
    else:
        print("· KWin not running (or busctl missing) — the files apply on next start")
    return 0


if __name__ == "__main__":
    sys.exit(main())
