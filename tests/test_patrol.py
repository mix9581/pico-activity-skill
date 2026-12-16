"""No real network nor desktop access. Check provenance, change detection, and triage."""
from pathlib import Path
import json
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import patrol as p

NOW = p.c.stamp("2026-12-17T12:00")
FEED = p.c.decode(p.c.FEED.read_bytes())
URL = "https://developer-cn.picoxr.com/blog/"
EVENT = "https://bbs.picoxr.com/post/7713832797911334922"


def no_issues(path):
    return []


class Maintenance(unittest.TestCase):
    def test_only_public_anchors(self):
        self.assertNotIn("hash", p.parse_page(URL, "<div id=app></div>"))
        html = ("<section>" + "测试 " * 49 + "</section><script>alert('活动')</script>"
                "<a href='https://foo.invalid/contest'>活动</a><a href='/blog/test/'>开发者大赛</a>"
                "<a href='/user/?name=private'>活动</a><form><a href='/private'>奖励</a></form>")
        data = p.parse_page(URL, html)
        self.assertEqual(data["links"], [{"url": URL + "test/", "title": "开发者大赛"}])
        self.assertNotIn("private", str(data))

    def test_forum_import_drops_unexpected_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "forum.json"
            for extra in ({"user": "name"}, {"url": "https://invalid/"}, {"title": "联系 1234567890"}):
                p.atomic(file, [{"title": "活动", "url": EVENT, **extra}])
                with self.assertRaises(ValueError):
                    p.import_forum(file)
            p.atomic(file, [{"title": "活动", "url": EVENT}])
            rows = p.import_forum(file)
            out = p.classify(rows, FEED, {})
            self.assertEqual(out["matched"], [EVENT])
            self.assertFalse(p.classify(rows, FEED, out["seen"])["changes"])
            self.assertEqual(p.classify([{"title": "活动变更", "url": EVENT}], FEED,
                                        out["seen"])["changes"][0]["change"], "变更")

    def test_failed_interval_does_not_erase_previous_hashes(self):
        def ok(url):
            return {"url": url, "status": "已读取公开正文", "hash": "content", "links": []}
        def error(url):
            return {"url": url, "status": "需浏览器核对", "links": []}
        original = p.collect(FEED, NOW, {}, [], ok, no_issues)
        empty = p.collect(FEED, NOW, original, [], error, no_issues)
        recovered = p.collect(FEED, NOW, empty, [], ok, no_issues, live_forum=True)
        self.assertEqual(recovered["hashes"], original["hashes"])
        self.assertTrue(all(page["delta"] == "无变化" for page in recovered["pages"].values()))
        self.assertTrue(all("delta" not in page for page in empty["pages"].values()))
        self.assertEqual(len(recovered["observations"]), 2)
        self.assertEqual({x["event"] for x in recovered["queue"]} & {"space-cn", "space-lab", "cinema"},
                         {"space-cn", "space-lab", "cinema"})
        data = p.brief(recovered, FEED)
        self.assertEqual(next(x for x in data["events"] if x["id"] == "unbox")["report"]["until"],
                         "2027-02-03T12:00")

    def test_issues_comments_and_partial_failure(self):
        issue = {"number": 14, "state": "open", "title": "入口失效", "body": "PRIVATE_SAMPLE",
                 "updated_at": "2026-12-10"}
        comment = {"html_url": p.fb.WEB + "/14#issuecomment-1", "body": "提醒问题 PRIVATE_SAMPLE"}
        def fixture(path):
            if path.startswith("/issues/comments?"):
                return [comment, {"html_url": "https://github.com/" + p.c.REPO + "/pull/1#issuecomment-2"}]
            return [issue, {"pull_request": {}, "number": 88}]
        first = p.inbox({}, fixture)
        self.assertNotIn("PRIVATE_SAMPLE", str(first))
        self.assertEqual(first["issues"]["total"], 1)
        self.assertEqual(first["issues"]["changed"][0]["kind"], "broken-link")
        self.assertEqual(first["comments"]["changed"][0]["kind"], "reminder")
        self.assertFalse(p.inbox(first, fixture)["issues"]["changed"])
        issue["state"] = "closed"
        def partial(path):
            if path.startswith("/issues/comments?"):
                raise ValueError("not connected")
            return fixture(path)
        second = p.inbox(first, partial)
        self.assertEqual(second["issues"]["changed"][0]["state"], "closed")
        self.assertIsNone(second["comments"]["total"])
        self.assertFalse(p.inbox(second, fixture)["comments"]["changed"])

    def test_manual_status_is_separate_and_dated(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "checked.json"
            value = {EVENT: {"date": "2026-12-17", "verdict": "已复核"}}
            p.atomic(file, value)
            self.assertEqual(p.checked_sources(file, {EVENT}, NOW), value)
            with self.assertRaises(ValueError):
                p.checked_sources(file, set(), NOW)
            value[EVENT]["date"] = "2027-01-01"
            p.atomic(file, value)
            with self.assertRaises(ValueError):
                p.checked_sources(file, {EVENT}, NOW)
