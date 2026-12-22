# Contributing to Umbra

Thanks for wanting to help! Issues and pull requests are welcome from anyone.

## Ground rules

- **Everything must stay configurable.** Never hard-code an IP, MAC, path, username or API key.
  New machine- or network-specific behaviour belongs in `$UMBRA_HOME/config.json` — add the key, a
  default, document it in the README config table, and expose it in the Settings/config editor UI
  when it makes sense.
- **No personal data in the repo** — code, config, screenshots and sample output must use
  placeholder values (`192.168.1.50`, `aa:bb:cc:dd:ee:ff`, `~/roms`).
- **Keep the layout dependency-free** — the launcher is a single `launcher.py` (stdlib + GTK4/WebKit
  for the window) and static HTML/CSS/JS. No build step, no bundler.
- **Motion stays transform/opacity only** (the kiosk runs at 1440p60 on small mini PCs).

## How to contribute

1. Fork the repo and clone your fork.
2. Branch off `main`: `git checkout -b fix/my-change`.
3. Make the change. For config/CLI work add or update a test in `tests/test_config.py`.
4. Run the checks:

   ```bash
   python3 -m unittest discover -s tests -v
   python3 -m py_compile launcher.py
   node --check static/app.js
   bash -n scripts/install.sh scripts/umbra-session.sh scripts/umbra-kiosk.sh
   ```

5. Open a pull request against `main` and fill in the template.

## Review and merge

- **Only the maintainer ([@ExtraSharpLEGO](https://github.com/ExtraSharpLEGO)) can approve and
  merge pull requests** — the `main` branch is protected and requires the code owner's review
  (see `.github/CODEOWNERS`). Anyone can open a PR and review/comment, but a PR merges only after
  the maintainer approves it.
- CI (`tests` workflow) must be green.
- Small, focused PRs get reviewed fastest. If you're unsure about a bigger change, open an issue
  first.

## Reporting bugs / requesting features

Use the issue templates. For bugs, include `python3 launcher.py --version`, your distro/session
combo (kiosk vs window vs `--web-only`) and `~/.local/share/umbra/logs/launcher.out` — with any
IP/MAC/SteamID removed.
