"""Offline fixed-profile launch controls. Never starts Chrome or touches a real profile."""
import tmp_scope  # noqa: F401
import json, os, sys, tempfile, unittest
from unittest.mock import patch
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "job"))
import chrome_keepalive as KA


class DialogControls(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.build = os.path.join(self.tmp.name, "build-profile")
        self.other = os.path.join(self.tmp.name, "Mike")
        self.p = patch.object(KA, "BUILD_PROFILE", self.build)
        self.p.start(); self.addCleanup(self.p.stop)

    def prefs(self, profile, data):
        path = os.path.join(profile, "Default", "Preferences")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f: json.dump(data, f)
        return path

    def test_fixed_only_flags(self):
        flag = "--disable-features=WebAuthenticationUseNativeWinApi"
        self.assertIn(flag, KA.chrome_args(self.build))
        self.assertNotIn(flag, KA.chrome_args(self.other))

    def test_offline_pref_preserves_other_values(self):
        path = self.prefs(self.build, {"signin": {"allowed": True, "other": 123}, "profile": {"name": "Directory logins"}})
        KA.prepare_build_profile(self.build)
        with open(path, encoding="utf-8") as f: actual = json.load(f)
        self.assertEqual(actual, {"signin": {"allowed": False, "allowed_on_next_startup": False, "other": 123}, "profile": {"name": "Directory logins", "password_manager_enabled": False}, "credentials_enable_service": False})
        self.assertFalse(os.path.exists(path + ".build-dialogs.tmp"))

    def test_other_profile_is_byte_untouched(self):
        path = self.prefs(self.other, {"signin": {"allowed": True}})
        with open(path, "rb") as f: before = f.read()
        KA.prepare_build_profile(self.other)
        with open(path, "rb") as f: self.assertEqual(before, f.read())

    def test_corrupt_prefs_fail_closed(self):
        path = self.prefs(self.build, {})
        with open(path, "wb") as f: f.write(b"not-json")
        with self.assertRaises(json.JSONDecodeError): KA.prepare_build_profile(self.build)
        with open(path, "rb") as f: self.assertEqual(b"not-json", f.read())

    def test_live_endpoint_never_edits_prefs(self):
        with patch.object(KA, "prepare_build_profile", side_effect=AssertionError("live prefs write")):
            self.assertEqual("up", KA.ensure_up(profile=self.build, alive=lambda: True))

    def test_ensure_prepares_before_spawn(self):
        state = {"up": False}
        # A future launch must override a previously enabled next-start setting.
        path = self.prefs(self.build, {"signin": {"allowed": True, "allowed_on_next_startup": True}})
        def spawn(args, **kw):
            with open(path, encoding="utf-8") as f: signin = json.load(f)["signin"]
            self.assertFalse(signin["allowed"])
            self.assertFalse(signin["allowed_on_next_startup"])
            self.assertIn("--disable-features=WebAuthenticationUseNativeWinApi", args)
            state["up"] = True
        self.assertEqual("restarted", KA.ensure_up(profile=self.build, alive=lambda: state["up"], popen=spawn, sleep=lambda _: None))


if __name__ == "__main__": unittest.main()
