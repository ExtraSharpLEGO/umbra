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

    def test_display_mode_default_and_noop(self):
        L = self.L
        self.assertEqual(L.cget("display.mode"), "1920x1080@60")
        # no kscreen-doctor on a CI box (or an unsupported mode) -> silent no-op
        self.assertEqual(L.apply_display_mode(""), "")
        L.set_config_path("display.mode", "")
        self.assertEqual(L.apply_display_mode(), "")


if __name__ == "__main__":
    unittest.main()
