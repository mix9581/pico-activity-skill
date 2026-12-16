"""Feedback checks use a local transport double. No test sends anything to GitHub."""
from datetime import timedelta
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/productivity/pico-activity/scripts"))
import catalog
import feedback
import records

NOW = catalog.stamp("2026-12-17T12:00")
ISSUE = {"number": 37, "title": "[unbox] 入口失效", "state": "open"}
INPUT = {"event": "unbox", "kind": "broken-link", "client": "kimi",
         "attempts": ["source", "sync"], "desc": "从清单打开页面后提示已停止收集"}


class Feedback(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = records.connect(temp.name)
        self.addCleanup(self.db.close)
        self.d = catalog.decode(catalog.FEED.read_bytes())
        self.remote, self.writes = [], []

    def network(self, path, payload=None):
        if payload is None:
            return self.remote[0] if path == "/issues/37" else self.remote
        self.writes.append((path, payload))
        suffix = "/37#issuecomment-123" if path == "/issues/37/comments" else "/41"
        return {"html_url": feedback.WEB + suffix}

    def draft(self, fetch=None, **change):
        return feedback.prepare(self.db, self.d, {**INPUT, **change}, NOW, "1.1.0", fetch or self.network)

    def submit(self, code, now=NOW, fetch=None):
        return feedback.submit(self.db, code, "publish-" + code, now, fetch or self.network)

    def test_one_consent_one_issue(self):
        d = self.draft()
        self.assertFalse(d["sent"])
        self.assertEqual(d["action"], "issue")
        with self.assertRaises(ValueError):
            feedback.submit(self.db, d["draft"], "yes", NOW, self.network)
        self.assertEqual(self.writes, [])
        res = self.submit(d["draft"])
        self.assertEqual(res, {"sent": True, "url": feedback.WEB + "/41"})
        self.assertEqual(self.writes, [("/issues", {"title": d["title"], "body": d["body"]})])
        with self.assertRaises(ValueError):
            self.submit(d["draft"])
        self.assertEqual(self.draft()["action"], "verify-existing")
        self.assertEqual(len(self.writes), 1)

    def test_expired_declined_replaced_drafts(self):
        code = self.draft()["draft"]
        with self.assertRaises(ValueError):
            self.submit(code, NOW + timedelta(minutes=30))
        self.assertFalse(feedback.discard(self.db, code)["sent"])
        second = self.draft()["draft"]
        third = self.draft()["draft"]
        self.assertNotEqual(second, third)
        for expired in (code, second):
            with self.assertRaises(ValueError):
                self.submit(expired)
        records.erase(self.db, "profile")
        with self.assertRaises(ValueError):
            self.submit(third)
        self.assertFalse(self.writes)

    def test_exact_duplicate_offer_then_comment(self):
        self.remote = [dict(ISSUE)]
        choice = self.draft()
        self.assertEqual(choice["action"], "review-existing")
        self.assertNotIn("draft", choice)
        d = self.draft(issue=37)
        self.assertEqual(d["action"], "comment")
        self.assertFalse(self.writes)
        res = self.submit(d["draft"])
        self.assertEqual(res["url"], feedback.WEB + "/37#issuecomment-123")
        self.assertEqual(self.writes, [("/issues/37/comments", {"body": d["body"]})])

    def test_comment_target_changed_and_racing_duplicate(self):
        d = self.draft()
        self.remote = [dict(ISSUE)]
        with self.assertRaises(ValueError):
            self.submit(d["draft"])
        c = self.draft(issue=37)
        self.remote[0]["state"] = "closed"
        with self.assertRaises(ValueError):
            self.submit(c["draft"])
        with self.assertRaises(ValueError):
            self.draft(issue=37)
        self.remote = [{**ISSUE, "locked": True}]
        with self.assertRaises(ValueError):
            self.draft(issue=37)
        self.assertFalse(self.writes)

    def test_write_timeout_never_automatically_retried(self):
        def timeout(path, payload=None):
            if payload:
                self.writes.append(path)
                raise ValueError("timeout")
            return []
        d = self.draft()
        for _ in range(2):
            with self.assertRaises(ValueError):
                self.submit(d["draft"], fetch=timeout)
        self.assertEqual(self.writes, ["/issues"])
        self.assertEqual(self.draft()["previous"], "unknown")
        self.assertEqual(self.db.execute("SELECT body FROM feedback").fetchone()[0], "{}")

    def test_cannot_bypass_search_or_redirect(self):
        def broken(path, payload=None):
            self.assertIsNone(payload)
            raise ValueError("unavailable")
        unavailable = self.draft(fetch=broken)
        self.assertNotIn("draft", unavailable)
        self.assertEqual(unavailable["manual"], feedback.WEB)
        with self.assertRaises(ValueError):
            feedback.gh("/issues/../else")
        with self.assertRaises(ValueError):
            self.submit(self.draft()["draft"], fetch=lambda path, payload=None:
                        {"html_url": "https://example.invalid/issues/1"} if payload else [])

    def test_redaction_and_extra_personal_fields(self):
        records.update_profile(self.db, {"uid": "0000567", "forum_name": "模拟昵称甲", "creator": "TESTPERSON",
                                         "accounts": {"bili": "示例用户乙"}})
        for desc in ["0000567", "TESTperson 的问题", "示例用户乙", "有图 https://example.com",
                     "到你的邮箱", "A＠B．cn", "some\u200btext", "137 1234 5678", "Token xyz", "abc#7", "line\nline"]:
            with self.assertRaises(ValueError, msg=repr(desc)):
                self.draft(desc=desc)
        with self.assertRaises(ValueError):
            self.draft(screenshot="example")
        with self.assertRaises(ValueError):
            self.draft(event="not-a-catalog-item")
        self.assertFalse(self.writes)
        self.assertNotIn("示例用户乙", self.draft()["body"])

    def test_discard_during_verification(self):
        code = self.draft()["draft"]
        def discard(path, payload=None):
            self.assertIsNone(payload)
            feedback.discard(self.db, code)
            return []
        with self.assertRaises(ValueError):
            self.submit(code, fetch=discard)
        self.assertFalse(self.writes)
