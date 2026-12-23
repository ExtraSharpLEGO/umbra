"""Unit tests for the controller Home+Start -> game-menu plumbing (no hardware needed)."""
import importlib.util
import os
import struct
import subprocess
import sys
import time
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


class Base(unittest.TestCase):
    def setUp(self):
        L._home_down = L._start_down = False
        L._home_last = L._start_last = 0.0
        L._dpad_keys.clear()
        L._hat["x"] = L._hat["y"] = 0
        L._stick["x"] = L._stick["y"] = 0.0
        L._nav_held["dir"] = None
        L._home_hold_start = 0.0
        L._home_hold_latched = False
        self._busy = L.S.busy
        self._seq_before = L.S.nav_seq

    def tearDown(self):
        L.S.busy = self._busy
        L._home_down = L._start_down = False
        L._dpad_keys.clear()
        L._hat["x"] = L._hat["y"] = 0
        L._stick["x"] = L._stick["y"] = 0.0
        L._nav_held["dir"] = None
        L._home_hold_start = 0.0
        L._home_hold_latched = False


class Combo(Base):
    def setUp(self):
        super().setUp()
        L.S.busy = {"kind": "game", "phase": "starting", "title": "Test Game"}
        L.S.menu_seq = 0
        L.CFG["input"] = {"game_menu": True}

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


class DPadNav(Base):
    RANGES = {0: (-32768, 32767), 1: (-32768, 32767)}

    def press(self, code, val, typ=3, ranges=None):
        L.events_in(ev(typ, code, val), stick_ranges=ranges)
        return L.S.nav_last

    def test_hat_axis_directions(self):
        self.assertEqual(self.press(17, 1)["dir"], "down")     # ABS_HAT0Y +1
        self.assertEqual(self.press(17, -1)["dir"], "up")
        self.assertEqual(self.press(17, 0)["dir"], "up")       # release: no new event
        self.assertEqual(self.press(16, -1)["dir"], "left")
        self.assertEqual(self.press(16, 1)["dir"], "right")

    def test_hat_seq_only_on_change(self):
        self.press(17, 1)
        seq = L.S.nav_seq
        self.press(17, 1)
        self.press(17, 1)
        self.assertEqual(L.S.nav_seq, seq)
        self.press(17, 0)
        self.assertEqual(L.S.nav_seq, seq)

    def test_dpad_buttons(self):
        self.assertEqual(self.press(544, 1, typ=EV_KEY)["dir"], "up")     # BTN_DPAD_UP
        self.press(544, 0, typ=EV_KEY)
        self.assertEqual(self.press(545, 1, typ=EV_KEY)["dir"], "down")   # BTN_DPAD_DOWN
        self.press(545, 0, typ=EV_KEY)
        self.assertIsNone(L._nav_held["dir"])
        self.assertEqual(self.press(546, 1, typ=EV_KEY)["dir"], "left")
        self.press(546, 0, typ=EV_KEY)
        self.assertEqual(self.press(547, 1, typ=EV_KEY)["dir"], "right")

    def test_left_stick(self):
        self.assertEqual(self.press(0, 26000, ranges=self.RANGES)["dir"], "right")
        self.press(0, 0, ranges=self.RANGES)
        self.assertEqual(self.press(1, -26000, ranges=self.RANGES)["dir"], "up")
        self.press(1, 0, ranges=self.RANGES)
        self.assertIsNone(L._nav_held["dir"])

    def test_stick_deadzone(self):
        self.press(0, 4000, ranges=self.RANGES)
        self.assertIsNone(L._nav_held["dir"])
        self.assertEqual(L.S.nav_seq, self._seq_before)

    def test_stick_on_0_255_axis(self):
        self.assertEqual(self.press(0, 250, ranges={0: (0, 255)})["dir"], "right")
        self.assertEqual(self.press(0, 5, ranges={0: (0, 255)})["dir"], "left")

    def test_repeat_armed_after_press(self):
        self.press(17, 1)
        self.assertGreater(L._nav_held["next"], 0)
        self.assertEqual(L._nav_held["dir"], "down")
        L._nav_held["next"] = 0            # pretend the repeat delay elapsed
        L.nav_repeat_loop  # loop runs in its own thread
        L._nav_emit(L._nav_held["dir"])
        self.assertEqual(L.S.nav_last["dir"], "down")


class PowerHold(Base):
    """Power menu = Home held alone for 2 s (never Start, never Y)."""

    def setUp(self):
        super().setUp()
        L.S.busy = None
        L.S.nav_last = {"seq": L.S.nav_seq, "dir": ""}

    def home(self, val, t):
        L.events_in(ev(EV_KEY, HOME, val), now=t)

    def test_short_hold_does_nothing(self):
        self.home(1, 100.0)
        self.assertFalse(L._check_power_hold(now=101.5))
        self.assertEqual(L.S.nav_last["dir"], "")

    def test_two_seconds_emits_power_once(self):
        self.home(1, 100.0)
        self.assertFalse(L._check_power_hold(now=101.9))
        self.assertTrue(L._check_power_hold(now=102.0))
        self.assertEqual(L.S.nav_last["dir"], "power")
        seq = L.S.nav_seq
        self.assertFalse(L._check_power_hold(now=103.0))      # latched while still held
        self.assertFalse(L._check_power_hold(now=110.0))
        self.assertEqual(L.S.nav_seq, seq)

    def test_release_resets_and_next_hold_works(self):
        self.home(1, 100.0)
        self.home(0, 100.5)
        self.assertFalse(L._check_power_hold(now=105.0))
        self.home(1, 110.0)
        self.assertTrue(L._check_power_hold(now=112.0))

    def test_combo_suppresses_the_power_hold(self):
        L.S.busy = {"kind": "game", "phase": "starting", "title": "Test Game"}
        self.home(1, 100.0)
        L.events_in(ev(EV_KEY, START, 1), now=100.2)          # Home+Start -> game menu
        L.S.busy = None
        self.assertFalse(L._check_power_hold(now=103.0))     # still latched, no power
        self.assertEqual(L.S.nav_last["dir"], "menu")

    def test_busy_screen_never_gets_the_power_menu(self):
        L.S.busy = {"kind": "moonlight", "phase": "streaming", "title": "PLAY ON PC"}
        self.home(1, 100.0)
        self.assertFalse(L._check_power_hold(now=103.0))
        self.assertEqual(L.S.nav_last["dir"], "")

    def test_start_alone_is_not_the_power_menu(self):
        L.events_in(ev(EV_KEY, START, 1), now=100.0)
        self.assertFalse(L._check_power_hold(now=110.0))
        self.assertEqual(L.S.nav_last["dir"], "")

    def test_switch_pro_home_key_hold(self):
        L.events_in(ev(EV_KEY, HOME_SWITCH, 1), now=100.0)
        self.assertTrue(L._check_power_hold(now=102.1))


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

    def test_kills_descendant_processes_too(self):
        # a wrapper whose child keeps running (flatpak run -> bwrap -> emulator)
        code = ("import subprocess, sys, time\n"
                "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
                "time.sleep(30)\n")
        p = subprocess.Popen([sys.executable, "-c", code], start_new_session=True)
        time.sleep(0.6)
        kids = L._descendants(p.pid)
        self.assertTrue(kids, "expected a child process")
        L.S.proc = p
        try:
            L.quit_game()
            deadline_time = 0.0
            while deadline_time < 3.0 and any(L._proc_alive(k) for k in kids):
                time.sleep(0.1)
                deadline_time += 0.1
            self.assertFalse(any(L._proc_alive(k) for k in kids))
        finally:
            for k in kids:
                try:
                    os.kill(k, 9)
                except Exception:
                    pass
            if p.poll() is None:
                p.kill()
            L.S.proc = None


class InputDevices(unittest.TestCase):
    def test_controller_devices_skip_keyboard_and_mouse_faces(self):
        for path, name in L._input_devices().items():
            low = name.lower()
            self.assertNotIn("keyboard", low)
            self.assertNotIn("mouse", low)
            self.assertTrue(path.startswith("/dev/input/event"))


if __name__ == "__main__":
    unittest.main()
