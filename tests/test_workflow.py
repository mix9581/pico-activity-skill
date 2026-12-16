"""Exercise the installed public interface without any real user or live form."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/productivity/pico-activity"
CLI = SKILL / "scripts/pico.py"
TEST_PROFILE = {"uid": "000015678", "pico_name": "测试档案昵称", "forum_name": "测试档案论坛名",
                "device": "PICO Space Pro", "creator": "测试档案创作者", "platforms": ["bili", "douyin"]}
SUBMISSION = {"title": "模拟记录", "post": "https://bbs.picoxr.com/post/000000", "seconds": 183,
              "stage": "published", "channels": {
                  "bili": {"url": "https://www.bilibili.com/video/DEMO_ONLY",
                           "published": "2026-12-17T10:00", "views": 950},
                  "douyin": {"url": "https://www.douyin.com/video/000000",
                             "published": "2026-12-17T11:00", "views": 6000}}}


class Installed(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "private"
        self.at = "2026-12-17T12:00"

    def cli(self, cmd, payload=None, error=False):
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", str(CLI), "--home", str(self.home),
                               "--json", "--offline", "--at", self.at, *cmd.split()],
                              cwd=self.tmp.name, capture_output=True, encoding="utf-8", timeout=15,
                              input=json.dumps(payload, ensure_ascii=False) if payload else None)
        self.assertEqual(proc.returncode, 2 if error else 0, proc.stderr)
        if error:
            self.assertNotIn("Traceback", proc.stderr)
            return proc.stderr
        return json.loads(proc.stdout)

    def test_install_welcome_preferences_and_delivery(self):
        self.assertEqual(self.cli("welcome")["step"], "profile")
        one = self.cli("setup", {"action": "profile", "values": {"device": "PICO Space Pro"}, "consent": True})
        self.assertEqual(one["step"], "time")
        result = self.cli("setup", {"action": "choose", "consent": True, "time": "20:00", "channel": "chat"})
        self.assertIsNone(result["next_run"])
        self.assertEqual(self.cli("handoff")["job_key"], result["job_key"])
        self.assertFalse(self.cli("notify")["message"])
        out = self.cli("notify --trial")
        self.assertTrue(out["message"])
        self.assertIsNone(self.cli("welcome")["last_delivery"])
        self.cli("ack " + out["ticket"])
        self.assertEqual(self.cli("welcome")["last_delivery"]["kind"], "trial")
        self.assertFalse(self.cli("daily")["notices"])
        self.assertEqual(self.cli("profile")["saved"], {"device": "PICO Space Pro"})

    def test_complete_flow_restarts_each_step(self):
        self.assertGreaterEqual(len(self.cli("list")["events"]), 9)
        self.assertGreaterEqual(len(self.cli("list --all")["events"]), 15)
        self.assertEqual([], self.cli("save", TEST_PROFILE)["missing"])
        self.assertNotIn(TEST_PROFILE["uid"], str(self.cli("profile")))
        self.assertEqual(6, len(self.cli_in_other_home()["missing"]))
        first = self.cli("daily")
        self.assertEqual(first["ticket"], self.cli("daily")["ticket"])
        self.cli("ack " + first["ticket"])
        self.assertEqual([], self.cli("daily")["notices"])
        self.cli("put unbox test", SUBMISSION)
        masked = self.cli("preview unbox test")
        self.assertFalse(masked["missing"])
        self.assertEqual(5, len(masked["fields"]))
        self.assertNotIn(TEST_PROFILE["forum_name"], str(masked))
        self.assertNotIn("DEMO_ONLY", str(masked))
        raw = self.cli("preview unbox test --reveal")
        self.assertEqual(TEST_PROFILE["forum_name"], raw["fields"]["论坛昵称"])
        self.assertNotIn(TEST_PROFILE["uid"], str(raw))
        self.assertNotIn("creator", raw["fields"])
        self.assertIn("凭证", self.cli("put unbox test", {"stage": "submitted"}, True))
        self.cli("put unbox test", {"stage": "submitted", "evidence": "receipt"})
        self.assertTrue(self.cli("preview unbox test")["missing"])
        initial = self.cli("summary")["records"][0]
        self.assertEqual(430, initial["cash"])
        self.assertEqual(50, initial["breakdown"]["bili"]["next"]["gap"])
        self.assertNotIn("DEMO_ONLY", str(initial))
        self.assertNotIn("DEMO_ONLY", str(self.cli("sources unbox test")))
        known = self.cli("sources unbox test --reveal")
        self.assertEqual(SUBMISSION["channels"]["bili"]["url"], known["channels"]["bili"]["url"])
        self.assertNotIn(TEST_PROFILE["forum_name"], str(known))
        self.at = "2026-12-24T11:00"
        self.assertTrue(any(n["event"] == "heart" and "七天内截止" in n["reasons"]
                            for n in self.cli("daily --mark")["notices"]))
        self.at = "2027-01-16T10:30"
        due = self.cli("preview unbox test --report --reveal")
        self.assertEqual(["B站"], due["eligible_platforms_for_report"])
        self.assertNotIn("抖音视频链接", due["fields"])
        self.assertIn("B站播放截图", due["missing"])
        self.at = "2027-01-16T11:00"
        self.cli("put unbox test", {"featured": True, "channels": {
            "bili": {"views": 35000, "proof": True}, "douyin": {"views": 200000, "proof": True}}})
        ready = self.cli("preview unbox test --report")
        self.assertEqual(2, len(ready["eligible_platforms_for_report"]))
        self.assertFalse(ready["missing"])
        self.assertNotEqual(ready["url"], raw["url"])
        self.assertEqual(6800, self.cli("summary")["records"][0]["cash"])
        self.cli("put unbox test", {"stage": "reported", "evidence": "user"})
        self.at = "2027-02-17T10:00"
        self.cli("put unbox test", {"stage": "awarded", "evidence": "user", "claim_by": "2027-02-23"})
        self.assertIn("领奖七天内到期", str(self.cli("daily")))
        self.cli("put unbox test", {"stage": "paid", "evidence": "user", "received": "模拟 6700 元"})
        self.assertEqual("模拟 6700 元", self.cli("summary")["records"][0]["received"])
        self.assertFalse(any(t["key"] == "test" for t in self.cli("daily")["notices"]))
        self.cli("forget profile --confirm")
        self.assertEqual({}, self.cli("profile")["saved"])
        self.assertEqual(1, len(self.cli("summary")["records"]))
        self.cli("forget all --confirm")
        self.assertEqual([], self.cli("summary")["records"])

    def cli_in_other_home(self):
        orig = self.home
        self.home = orig.parent / "other"
        try:
            return self.cli("profile")
        finally:
            self.home = orig

    def test_demo_is_self_contained(self):
        snapshot = self.cli("demo")
        self.assertEqual((430, 6800, "paid"), (snapshot["initial_estimate"], snapshot["estimate"], snapshot["stage"]))
        self.assertFalse(self.home.exists())

    def test_profile_minimization_and_deletion(self):
        self.cli("save", {"secret": "forbidden"}, error=True)
        self.cli("save", {"uid": 123}, error=True)
        self.cli("save", TEST_PROFILE)
        self.cli("save", {"uid": None})
        self.assertEqual(["uid"], self.cli("profile")["missing"])
        self.assertEqual(TEST_PROFILE["device"], self.cli("profile")["saved"]["device"])


if __name__ == "__main__":
    unittest.main()
