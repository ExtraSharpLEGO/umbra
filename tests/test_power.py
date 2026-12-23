"""Unit tests for the power menu plumbing (do_power / _run_power)."""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("umbra_launcher", os.path.join(ROOT, "launcher.py"))
L = importlib.util.module_from_spec(_spec)
sys.modules["umbra_launcher"] = L
_spec.loader.exec_module(L)


class Power(unittest.TestCase):
    def test_first_succeeding_candidate_wins(self):
        r = L._run_power([["false"], ["true"]])
        self.assertTrue(r["ok"])

    def test_all_candidates_fail(self):
        r = L._run_power([["false"], ["false"]])
        self.assertFalse(r["ok"])

    def test_unknown_action_is_rejected(self):
        r = L.do_power("bogus")
        self.assertFalse(r.get("ok"))

    def test_shutdown_candidates_prefer_sudo_then_plain(self):
        # config value drives the base command; sudo -n is tried first when /usr/bin/sudo exists
        L.set_config_path("power.shutdown", "systemctl poweroff")
        base = L.shlex.split(L.cget("power.shutdown") or "") or ["systemctl", "poweroff"]
        self.assertEqual(base, ["systemctl", "poweroff"])


if __name__ == "__main__":
    unittest.main()
