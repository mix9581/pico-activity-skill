"""Exercise local consent, handoff, and delivery. No real system scheduler is used."""
from datetime import timedelta
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/productivity/pico-activity/scripts"))
import catalog
import onboarding as wizard
from records import connect, erase, profile, update_profile
from reminders import notification, ack, daily

NOW = catalog.stamp("2026-12-17T12:30")
EVENING = catalog.stamp("2026-12-17T20:00")
CHOICE = {"action": "choose", "consent": True, "time": "20:00", "channel": "chat"}


class Onboarding(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.db = connect(self.home)
        self.addCleanup(self.db.close)
        self.data = catalog.decode(catalog.FEED.read_bytes())

    def set(self, **values):
        return wizard.configure(self.db, values, NOW)

    def enable(self):
        self.set(action="skip-profile")
        return self.set(**CHOICE)

    def receipt(self):
        actual = wizard.handoff(self.db, NOW, self.home)
        return {"job_key": actual["job_key"], "request": actual["request"], "observed": True,
                "id": "mock-1", "host": "fixture", "private": True, "status": "active",
                "channel": "chat", "time": "20:00", "frequency": "daily", "timezone": "Asia/Shanghai",
                "next": "2026-12-17T20:00"}

    def test_minimal_restarts_and_opt_out(self):
        self.assertEqual(wizard.inspect(self.db, NOW)["step"], "profile")
        with self.assertRaises(ValueError):
            self.set(**CHOICE)
        with self.assertRaises(ValueError):
            self.set(action="profile", values={"device": "PICO Space Pro"}, consent=False)
        self.assertEqual(profile(self.db), {})
        one = self.set(action="profile", values={"device": "PICO Space Pro"}, consent=True)
        self.assertEqual(one["step"], "time")
        self.assertEqual(len(one["profile"]["missing"]), 5)
        self.assertEqual(self.set(action="off")["step"], "done")
        db = connect(self.home)
        self.addCleanup(db.close)
        self.assertEqual(profile(db), {"device": "PICO Space Pro"})
        self.assertFalse(notification(db, self.data, EVENING)["message"])
        self.assertIsNone(wizard.inspect(db, NOW)["next_run"])
        erase(db, "profile")
        self.assertEqual(wizard.inspect(db, NOW)["step"], "profile")

    def test_existing_profile_upgrade_and_invalid_options(self):
        update_profile(self.db, {"uid": "0001234567"})
        status = wizard.inspect(self.db, NOW)
        self.assertEqual(status["step"], "time")
        self.assertNotIn("0001234567", str(status))
        for bad in ({"consent": 1}, {"time": "24:15"}, {"channel": "group"}, {"digest": "yes"},
                    {"timezone": "Europe/Paris"}, {"time": "9:2"}, {"unknown": "value"}):
            with self.assertRaises(ValueError):
                self.set(**{**CHOICE, **bad})
        self.assertFalse(wizard.inspect(self.db, NOW)["preference"])
        self.set(**CHOICE)
        self.assertNotIn("0001234567", str(wizard.handoff(self.db, NOW, self.home)))

    def test_once_is_never_a_subscription(self):
        self.set(action="skip-profile")
        self.set(action="once", consent=True)
        with self.assertRaises(ValueError):
            wizard.handoff(self.db, NOW)
        self.assertFalse(notification(self.db, self.data, EVENING)["message"])
        notice = notification(self.db, self.data, NOW, trial=True)
        self.assertEqual(notice["channel"], "chat")
        ack(self.db, notice["ticket"], NOW)
        self.assertEqual(wizard.inspect(self.db, NOW)["last_delivery"]["kind"], "trial")
        self.assertFalse(notification(self.db, self.data, EVENING)["message"])

    def test_readback_must_match(self):
        started = self.enable()
        self.assertIn("待宿主", started["schedule_status"])
        self.assertIsNone(started["next_run"])
        receipt = self.receipt()
        for k, val in {"frequency": "weekly", "channel": "desktop", "time": "10:00", "job_key": "else",
                       "private": False, "observed": False, "request": "old", "timezone": "UTC",
                       "next": "2026-12-18T20:00", "id": "", "host": "file/path"}.items():
            with self.assertRaises(ValueError, msg=k):
                wizard.register(self.db, {**receipt, k: val}, NOW)
        checked = wizard.register(self.db, receipt, NOW)
        self.assertEqual(checked["schedule_status"], "已核验启用")
        self.assertEqual(checked["next_run"], receipt["next"])
        self.assertEqual(wizard.handoff(self.db, NOW)["operation"], "verify")
        self.assertIsNone(wizard.inspect(self.db, EVENING)["next_run"])
        self.assertEqual(wizard.handoff(self.db, EVENING)["expected_local_time"], "2026-12-18T20:00")
        with self.assertRaises(ValueError):
            wizard.register(self.db, {**receipt, "id": "duplicate"}, NOW)

    def test_idempotent_change_pause_resume_and_remove(self):
        initial = self.enable()
        self.assertEqual(self.set(**CHOICE)["request"], initial["request"])
        receipt = self.receipt()
        wizard.register(self.db, receipt, NOW)
        new = self.set(**{**CHOICE, "time": "17:45", "channel": "desktop"})
        handoff = wizard.handoff(self.db, NOW, self.home)
        self.assertEqual(handoff["existing_id"], receipt["id"])
        self.assertEqual(handoff["operation"], "upsert")
        self.assertEqual(handoff["job_key"], initial["job_key"])
        self.assertIn(new["request"], handoff["argv"])
        self.assertNotIn("mock-1", handoff["argv"])
        with self.assertRaises(ValueError):
            wizard.register(self.db, receipt, NOW)
        self.assertFalse(notification(self.db, self.data, EVENING, request=initial["request"])["message"])
        paused = self.set(action="pause")
        self.assertFalse(notification(self.db, self.data, EVENING)["message"])
        self.assertEqual(wizard.handoff(self.db, NOW)["operation"], "pause")
        wizard.register(self.db, {**receipt, "request": paused["request"], "status": "paused"}, NOW)
        resumed = self.set(action="resume")
        self.assertEqual(resumed["preference"]["time"], "17:45")
        self.assertNotEqual(new["request"], resumed["request"])
        off = self.set(action="off")
        self.assertEqual(wizard.handoff(self.db, NOW)["operation"], "remove")
        done = wizard.register(self.db, {**receipt, "request": off["request"], "status": "removed"}, NOW)
        self.assertEqual(done["schedule_status"], "已核验停用")
        with self.assertRaises(ValueError):
            self.set(action="resume")

    def test_ack_only_after_delivery(self):
        state = self.enable()
        self.assertFalse(notification(self.db, self.data, NOW)["message"])
        n1 = notification(self.db, self.data, NOW, trial=True)
        self.assertTrue(n1["ticket"])
        self.assertNotIn("space-intl", [n["event"] for n in n1["notices"]])
        self.assertIn("如果此前还没有打卡", n1["message"])
        self.assertIn("spaceprogram-cn.picoxr.com", n1["message"])
        self.assertIsNone(wizard.inspect(self.db, NOW)["last_delivery"])
        self.assertEqual(n1["ticket"], notification(self.db, self.data, NOW, trial=True)["ticket"])
        with self.assertRaises(ValueError):
            ack(self.db, "bad", NOW)
        ack(self.db, n1["ticket"], NOW)
        self.assertEqual(wizard.inspect(self.db, NOW)["last_delivery"]["count"], len(n1["notices"]))
        self.assertFalse(daily(self.db, self.data, NOW)["notices"])
        self.assertFalse(notification(self.db, self.data, EVENING, request=state["request"])["message"])
        with self.assertRaises(ValueError):
            ack(self.db, n1["ticket"], NOW)
        n2 = notification(self.db, self.data, NOW, trial=True)
        self.assertTrue(n2["ticket"])
        self.set(action="off")
        with self.assertRaises(ValueError):
            ack(self.db, n2["ticket"], NOW)

    def test_optional_daily_digest_even_if_no_new_events(self):
        self.enable()
        self.set(**{**CHOICE, "digest": True})
        trial = notification(self.db, self.data, NOW, trial=True)
        ack(self.db, trial["ticket"], NOW)
        evening = notification(self.db, self.data, EVENING)
        self.assertIn("今日奖励追踪", evening["message"])
        ack(self.db, evening["ticket"], EVENING)
        self.assertEqual(wizard.inspect(self.db, EVENING)["last_delivery"]["kind"], "daily")
        self.assertFalse(notification(self.db, self.data, EVENING)["message"])
        tomorrow = notification(self.db, self.data, EVENING + timedelta(days=1))
        self.assertIn("今日奖励追踪", tomorrow["message"])
        erase(self.db, "all")
        self.assertIsNone(wizard.inspect(self.db, NOW)["last_delivery"])
