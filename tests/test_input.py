"""Unit tests for the controller Home+Start -> game-menu plumbing (no hardware needed)."""
import importlib.util
import os
import struct
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("umbra_launcher", os.path.join(ROOT, "launcher.py"))
L = importlib.util.module_from_spec(_spec)
sys.modules["umbra_launcher"] = L
_spec.loader.exec_module(L)

EV_KEY, EV_SYN = 1, 0
HOME = 316          # BTN_MODE
HOME_SWITCH = 102   # KEY_HOME
START = 315         # BTN_START


def ev(typ, code, val):
    return struct.pack("llHHi", 0, 0, typ, code, val)


class Combo(unittest.TestCase):
    def setUp(self):
        L._home_down = L._start_down = False
        L._home_last = L._start_last = 0.0
        self._busy = L.S.busy
        L.S.busy = {"kind": "game", "phase": "starting", "title": "Test Game"}
        L.S.menu_seq = 0
        L.CFG["input"] = {"game_menu": True}

    def tearDown(self):
        L.S.busy = self._busy
        L._home_down = L._start_down = False

    def test_home_alone_does_nothing(self):
        self.assertFalse(L.events_in(ev(EV_KEY, HOME, 1) + ev(EV_SYN, 0, 0), now=100.0))
        self.assertNotIn("menu", L.S.busy)

    def test_start_alone_does_nothing(self):
        self.assertFalse(L.events_in(ev(EV_KEY, START, 1), now=100.0))
        self.assertNotIn("menu", L.S.busy)

    def test_home_then_start_fires(self):
        L.events_in(ev(EV_KEY, HOME, 1), now=100.0)
        self.assertTrue(L.events_in(ev(EV_KEY, START, 1), now=100.3))
        self.assertTrue(L.S.busy.get("menu"))
        self.assertEqual(L.S.busy["menu_seq"], 1)

    def test_start_then_home_fires(self):
        L.events_in(ev(EV_KEY, START, 1), now=100.0)
        self.assertTrue(L.events_in(ev(EV_KEY, HOME, 1), now=100.5))
        self.assertTrue(L.S.busy.get("menu"))

    def test_switch_pro_home_key(self):
        L.events_in(ev(EV_KEY, START, 1), now=100.0)
        self.assertTrue(L.events_in(ev(EV_KEY, HOME_SWITCH, 1), now=100.1))

    def test_too_far_apart_is_not_a_combo(self):
        L.events_in(ev(EV_KEY, HOME, 1), now=100.0)
        L.events_in(ev(EV_KEY, HOME, 0), now=101.0)
        self.assertFalse(L.events_in(ev(EV_KEY, START, 1), now=101.5))
        self.assertNotIn("menu", L.S.busy)

    def test_quick_tap_then_other_button_still_counts(self):
        # press Home, let go, tap Start shortly after — forgiving enough to hit with thumbs
        L.events_in(ev(EV_KEY, HOME, 1), now=100.0)
        L.events_in(ev(EV_KEY, HOME, 0), now=100.1)
        self.assertTrue(L.events_in(ev(EV_KEY, START, 1), now=100.2))
        self.assertTrue(L.S.busy.get("menu"))

    def test_auto_repeat_ignored(self):
        L.events_in(ev(EV_KEY, HOME, 2), now=100.0)
        self.assertFalse(L.events_in(ev(EV_KEY, START, 2), now=100.0))
        self.assertNotIn("menu", L.S.busy)

    def test_other_keys_ignored(self):
        self.assertFalse(L.events_in(ev(EV_KEY, 304, 1) + ev(EV_KEY, 305, 1) + ev(3, 316, 1)))
        self.assertFalse(L.events_in(b""))

    def test_moonlight_streaming_also_works(self):
        L.S.busy = {"kind": "moonlight", "phase": "streaming", "title": "PLAY ON PC"}
        L.events_in(ev(EV_KEY, HOME, 1), now=100.0)
        self.assertTrue(L.events_in(ev(EV_KEY, START, 1), now=100.1))
        self.assertTrue(L.S.busy.get("menu"))

    def test_moonlight_waking_does_not(self):
        L.S.busy = {"kind": "moonlight", "phase": "waking", "title": "PLAY ON PC"}
        L.events_in(ev(EV_KEY, HOME, 1), now=100.0)
        self.assertFalse(L.events_in(ev(EV_KEY, START, 1), now=100.1))
        self.assertNotIn("menu", L.S.busy)

    def test_nothing_when_idle(self):
        L.S.busy = None
        L.events_in(ev(EV_KEY, HOME, 1), now=100.0)
        self.assertFalse(L.events_in(ev(EV_KEY, START, 1), now=100.1))

    def test_each_new_session_gets_a_fresh_seq(self):
        L.events_in(ev(EV_KEY, HOME, 1), now=100.0)
        L.events_in(ev(EV_KEY, START, 1), now=100.1)
        first = L.S.busy["menu_seq"]
        # session ends, a brand new busy dict starts (as for the next game / stream)
        L.S.busy = {"kind": "game", "phase": "starting", "title": "Test Game"}
        L._home_down = L._start_down = False
        L.events_in(ev(EV_KEY, HOME, 1), now=200.0)
        L.events_in(ev(EV_KEY, START, 1), now=200.1)
        self.assertGreater(L.S.busy["menu_seq"], first)

    def test_can_be_switched_off_in_config(self):
        L.CFG["input"] = {"game_menu": False}
        L.events_in(ev(EV_KEY, HOME, 1), now=100.0)
        self.assertFalse(L.events_in(ev(EV_KEY, START, 1), now=100.1))
        self.assertNotIn("menu", L.S.busy)


class QuitGame(unittest.TestCase):
    def test_kills_the_emulator_process_group(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=True)
        L.S.proc = p
        try:
            res = L.quit_game()
            self.assertTrue(res["ok"])
            p.wait(timeout=5)
            self.assertIsNotNone(p.returncode)
        finally:
            L.S.proc = None
            if p.poll() is None:
                p.kill()

    def test_noop_without_a_game(self):
        L.S.proc = None
        self.assertTrue(L.quit_game()["ok"])


class InputDevices(unittest.TestCase):
    def test_controller_devices_skip_keyboard_and_mouse_faces(self):
        for path, name in L._input_devices().items():
            low = name.lower()
            self.assertNotIn("keyboard", low)
            self.assertNotIn("mouse", low)
            self.assertTrue(path.startswith("/dev/input/event"))


if __name__ == "__main__":
    unittest.main()
