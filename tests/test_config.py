"""Config-layer tests for Umbra (stdlib unittest, no extra deps).

    cd umbra && python3 -m unittest discover -s tests -v
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_launcher(home):
    os.environ["UMBRA_HOME"] = home
    spec = importlib.util.spec_from_file_location("umbra_launcher", os.path.join(REPO, "launcher.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ConfigLayer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="umbra-test-")
        self.L = load_launcher(self.tmp)
        self.L.load_config()

    def test_defaults_and_merge(self):
        L = self.L
        self.assertIn("moonlight", L.CFG)
        self.assertEqual(L.cget("moonlight.app"), "Steam Big Picture")
        self.assertEqual(L.cget("room_name"), "Living Room")
        self.assertIs(None, L.cget("nope.nothing"))
        L.set_config_path("moonlight.host", "192.168.1.50")
        L.save_config()
        disk = json.load(open(os.path.join(self.tmp, "config.json")))
        self.assertEqual(disk["moonlight"]["host"], "192.168.1.50")
        # re-load from disk on top of defaults
        L.load_config()
        self.assertEqual(L.cget("moonlight.host"), "192.168.1.50")
        self.assertEqual(L.cget("moonlight.port"), 47989)

    def test_type_coercion(self):
        L = self.L
        L.set_config_path("systems.nes", "false")       # string -> False
        L.set_config_path("systems.snes", "true")
        self.assertIs(L.system_enabled("nes"), False)
        self.assertIs(L.system_enabled("snes"), True)
        self.assertIs(L.system_enabled("gb"), True)     # unset = enabled
        L.set_config_path("port", "9000")
        self.assertEqual(L.CFG["port"], 9000)

    def test_patch_merges_and_persists(self):
        L = self.L
        L.apply_config_patch({"moonlight": {"host": "10.0.0.5"}, "systems": {"wii": False}})
        self.assertEqual(L.cget("moonlight.host"), "10.0.0.5")
        self.assertEqual(L.cget("moonlight.app"), "Steam Big Picture")   # untouched sibling
        self.assertIs(L.system_enabled("wii"), False)
        disk = json.load(open(os.path.join(self.tmp, "config.json")))
        self.assertEqual(disk["moonlight"]["host"], "10.0.0.5")

    def test_secret_masked(self):
        L = self.L
        L.set_config_path("steam.api_key", "SUPER-SECRET")
        L.set_config_path("steam.steam_id", "76561198000000000")
        pub = L.config_public()
        self.assertNotIn("api_key", pub["steam"])
        self.assertTrue(pub["steam"]["api_key_set"])
        self.assertNotIn("SUPER-SECRET", json.dumps(pub))

    def test_cli_set_and_list(self):
        home = self.tmp
        env = dict(os.environ, UMBRA_HOME=home)
        r = subprocess.run([sys.executable, os.path.join(REPO, "launcher.py"),
                            "--set", "moonlight.host=10.1.2.3", "systems.ps2=false"],
                           env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        cfg = json.loads(r.stdout)
        self.assertEqual(cfg["moonlight"]["host"], "10.1.2.3")
        self.assertEqual(cfg["systems"]["ps2"], False)
        r2 = subprocess.run([sys.executable, os.path.join(REPO, "launcher.py"), "--list-systems"],
                            env=env, capture_output=True, text=True)
        self.assertIn("off  ps2", r2.stdout)
        self.assertIn("on   nes", r2.stdout)

    def test_rom_root_expands(self):
        L = self.L
        L.set_config_path("rom_root", "~/games")
        self.assertEqual(L.rom_root(), os.path.join(os.path.expanduser("~"), "games"))

    def test_mode_hybrid_default_and_switch(self):
        L = self.L
        self.assertEqual(L.cget("mode"), "hybrid")
        self.assertEqual(L.ui_mode(), "hybrid")
        self.assertTrue(L.hybrid_mode())
        L.set_config_path("mode", "emulation")
        self.assertEqual(L.ui_mode(), "emulation")
        self.assertFalse(L.hybrid_mode())
        L.set_config_path("mode", "EMULATION_ONLY")     # aliases normalise
        self.assertEqual(L.ui_mode(), "emulation")
        L.set_config_path("mode", "hybrid")
        self.assertEqual(L.ui_mode(), "hybrid")
        L.set_config_path("mode", "nonsense")
        self.assertEqual(L.ui_mode(), "hybrid")          # unknown falls back to hybrid

    def test_mode_emulation_blocks_moonlight_launch(self):
        L = self.L
        L.set_config_path("mode", "emulation")
        r = L.start_launch({"kind": "moonlight"})
        self.assertIn("error", r)
        self.assertIn("Hybrid", r["error"])
        self.assertIsNone(L.S.busy)                     # nothing was started

    def test_mode_in_state_payload(self):
        L = self.L
        L.set_config_path("mode", "emulation")
        st = L.state_payload()
        self.assertEqual(st["mode"], "emulation")
        self.assertFalse(st["host"]["online"])          # no PC probe in emulation-only mode
        L.set_config_path("mode", "hybrid")
        self.assertEqual(L.state_payload()["mode"], "hybrid")

    # ---- SteamGridDB metadata + artwork ------------------------------------ #
    def _roms(self, rel, name, data=b"x" * 4096):
        d = os.path.join(self.tmp, "roms", rel)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name), "wb") as fh:
            fh.write(data)
        self.L.set_config_path("rom_root", os.path.join(self.tmp, "roms"))
        self.L.build_library()
        return name

    def test_sgdb_defaults_and_key_masked(self):
        L = self.L
        self.assertIs(L.cget("sgdb.enabled"), True)
        self.assertEqual(L.cget("sgdb.api_key"), "")
        self.assertFalse(L.sgdb_enabled())
        L.set_config_path("sgdb.api_key", "KEY123")
        self.assertTrue(L.sgdb_enabled())
        pub = L.config_public()
        self.assertNotIn("api_key", pub["sgdb"])
        self.assertTrue(pub["sgdb"]["api_key_set"])
        self.assertNotIn("KEY123", json.dumps(pub))

    def test_sgdb_pick_and_grids(self):
        L = self.L
        L.set_config_path("sgdb.api_key", "KEY")

        def fake(path, timeout=20):
            if path.startswith("/search/autocomplete/"):
                return {"data": [{"id": 11, "name": "Some Other Game", "release_date": 946684800},
                                 {"id": 22, "name": "Chrono Trigger", "release_date": 796262400}]}
            if path.startswith("/grids/game/22"):
                return {"data": [
                    {"url": "u-square", "width": 512, "height": 512},
                    {"url": "u-banner", "width": 920, "height": 430},
                    {"url": "u-good", "width": 600, "height": 900, "thumb": "t-good"},
                    {"url": "u-tall", "width": 400, "height": 600}]}
            return None

        orig = L._sgdb_get
        L._sgdb_get = fake
        try:
            res = L.sgdb_pick_game("Chrono Trigger")
            self.assertEqual(res["id"], 22)
            self.assertEqual(res["year"], "1995")
            grids = L.sgdb_grids(22)
            self.assertEqual(grids[0]["url"], "u-good")        # 2:3 wins over 2:3-ish 400x600
            self.assertEqual(grids[0]["thumb"], "t-good")
            self.assertEqual([g["url"] for g in grids], ["u-good", "u-tall"])
            self.assertIsNone(L.sgdb_pick_game("zzzz nothing matches"))   # weak matches are rejected
        finally:
            L._sgdb_get = orig

    def test_meta_save_locks_manual_edits(self):
        L = self.L
        fn = self._roms("snes", "Chrono Trigger (USA).sfc")
        res = L.meta_save({"system": "snes", "rom": fn, "title": "Chrono Trigger", "year": "1995"})
        self.assertTrue(res.get("ok"))
        disk = json.load(open(L.META_PATH))
        e = disk["snes"][fn]
        self.assertEqual((e["title"], e["year"]), ("Chrono Trigger", "1995"))
        self.assertTrue(e["manual"])
        self.assertEqual(L.meta_save({"system": "snes", "rom": "missing.sfc"})["error"], "Game not found.")

    def test_art_list_pages_fifteen(self):
        L = self.L
        fn = self._roms("snes", "Chrono Trigger (USA).sfc")
        L.sgdb_key = lambda: "KEY"
        orig_get = L._sgdb_get

        def fake(path, timeout=20):
            if path.startswith("/search/autocomplete/"):
                return {"data": [{"id": 5, "name": "Chrono Trigger", "release_date": 796262400}]}
            if path.startswith("/grids/game/5"):
                return {"data": [{"url": "u%02d" % i, "width": 600, "height": 900} for i in range(40)]}
            return None

        L._sgdb_get = fake
        L._art_cache.clear()
        try:
            p0 = L.art_list({"system": "snes", "rom": fn, "q": "Chrono Trigger", "offset": "0", "limit": "15"})
            self.assertTrue(p0["enabled"])
            self.assertEqual(p0["total"], 40)
            self.assertEqual(len(p0["items"]), 15)
            self.assertTrue(p0["has_more"])
            p1 = L.art_list({"system": "snes", "rom": fn, "q": "Chrono Trigger", "offset": "15", "limit": "15"})
            self.assertEqual(p1["items"][0]["url"], "u15")
            p2 = L.art_list({"system": "snes", "rom": fn, "q": "Chrono Trigger", "offset": "30", "limit": "15"})
            self.assertEqual(len(p2["items"]), 10)
            self.assertFalse(p2["has_more"])
        finally:
            L._sgdb_get = orig_get
            L._art_cache.clear()
            del L.sgdb_key

    def test_ensure_metadata_fills_meta_and_cover(self):
        try:
            from PIL import Image
        except Exception:            # CI has no Pillow: cover is stored as-is (no normalisation)
            Image = None
        L = self.L
        fn = self._roms("snes", "Chrono Trigger (USA).sfc")
        L.set_config_path("sgdb.api_key", "KEY")
        if Image:
            buf = os.path.join(self.tmp, "art.png")
            Image.new("RGB", (600, 900), (40, 20, 80)).save(buf)
            with open(buf, "rb") as fh:
                png = fh.read()
        else:
            png = b"\x89PNG\r\n\x1a\n" + b"\0" * 4096
        orig_get, orig_http = L._sgdb_get, L._http_bytes

        def fake(path, timeout=20):
            if path.startswith("/search/autocomplete/"):
                return {"data": [{"id": 5, "name": "Chrono Trigger", "release_date": 796262400}]}
            if path.startswith("/grids/game/5"):
                return {"data": [{"url": "https://example.invalid/a.png", "width": 600, "height": 900}]}
            return None

        L._sgdb_get = fake
        L._http_bytes = lambda url, timeout=60: png
        try:
            n = L.ensure_metadata()
            self.assertEqual(n, 1)
            meta = json.load(open(L.META_PATH))
            e = meta["snes"][fn]
            self.assertEqual(e["sgdb_id"], 5)
            self.assertEqual(e["year"], "1995")
            gid = __import__("hashlib").md5(fn.encode()).hexdigest()[:10]
            cover = os.path.join(L.COVERDIR, "snes", gid + ".png")
            self.assertTrue(os.path.exists(cover))
            if Image:
                with Image.open(cover) as im:
                    self.assertEqual(im.size, (600, 800))
            # second run is a no-op (already looked up)
            self.assertEqual(L.ensure_metadata(), 0)
        finally:
            L._sgdb_get, L._http_bytes = orig_get, orig_http

    def test_display_mode_default_and_noop(self):
        L = self.L
        self.assertEqual(L.cget("display.mode"), "1920x1080@60")
        # no kscreen-doctor on a CI box (or an unsupported mode) -> silent no-op
        self.assertEqual(L.apply_display_mode(""), "")
        L.set_config_path("display.mode", "")
        self.assertEqual(L.apply_display_mode(), "")


if __name__ == "__main__":
    unittest.main()
