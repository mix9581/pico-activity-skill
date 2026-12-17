"""Offline regressions for the public feed, local deadlines, privacy and amounts."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/productivity/pico-activity/scripts"))
import catalog
from catalog import decode, load, period, stamp, validate
from forms import preview
from records import connect, due, put, works, update_profile
from reminders import checkin, daily
from rewards import estimate, tier

NOW = stamp("2026-12-17T12:00")


def work(n, views, stage="submitted"):
    return {"stage": stage, "work_id": str(n), "submitted_on": "2026-12-17",
            "channels": {"bili": {"views": views, "published": "2026-12-17T10:00",
                                  "url": f"https://www.bilibili.com/video/DEMO{n}"}}}


class Policy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = connect(tmp.name)
        self.addCleanup(self.db.close)
        self.data = decode(catalog.FEED.read_bytes())
        self.ev = {e["id"]: e for e in self.data["events"]}

    def messages(self, when=NOW):
        return daily(self.db, self.data, when, mark=True)["notices"]

    def test_network_update_cache_and_rollback(self):
        update_profile(self.db, {"uid": "000099999"})
        old = self.data
        newer = copy.deepcopy(old)
        newer["revision"] += 1
        new_id = "new-activity"
        newer["events"].append(dict(old["events"][1], id=new_id))
        log = []

        def fake(url):
            log.append(url)
            if url == catalog.RAW:
                raise OSError("simulate unavailable primary")
            return newer

        self.messages()
        d, meta = load(self.db, fetch=fake)
        self.assertEqual(log, [catalog.RAW, catalog.API])
        self.assertNotIn("000099999", str(log))
        self.assertEqual("GitHub API", meta["source"])
        self.assertEqual(newer, d)
        self.data = d
        self.assertEqual([new_id], [n["event"] for n in self.messages()])
        self.assertEqual([], self.messages())
        self.assertEqual(newer, load(self.db, online=False)[0])
        # Keep the conflicting snapshot distinct regardless of the release date.
        conflict = copy.deepcopy(newer)
        conflict["events"][0]["reward"] += " 内容不同"
        for invalid in (old, conflict, {"schema": 0}):
            cached, m = load(self.db, fetch=lambda url: invalid)
            self.assertEqual(newer, cached)
            self.assertTrue(m["warning"])

    def test_untrusted_host_rejected(self):
        for source in ("http://bbs.picoxr.com/post/1", "https://bbs.picoxr.com@evil.example/",
                       "https://bbs.picoxr.com.evil.example/", "file:///dummy", "javascript:alert(1)"):
            self.ev["heart"]["source"] = source
            with self.assertRaises(ValueError):
                validate(self.data)

    def test_invalid_form_field(self):
        self.data["forms"]["heart"]["fields"]["password"] = "password"
        with self.assertRaises(ValueError):
            validate(self.data)

    def test_duplicate_event_rejected(self):
        self.data["events"].append(self.ev["cinema"])
        with self.assertRaises(ValueError):
            validate(self.data)

    def test_no_promo_for_unverified_or_closed(self):
        ids = {n["event"] for n in self.messages()}
        self.assertFalse(ids & {"store", "bundles", "dp-pcvr", "dream-arena", "dream-double", "dream-show"})
        self.assertEqual("待复核", period(self.ev["os64"], stamp("2026-12-24T00:00")))

    def test_shenzhen_preview_opening_and_expiry(self):
        event = self.ev["shenzhen-k11"]
        self.assertEqual(catalog.links(self.data, event)["报名官网"], "https://booking.picoxr.com/booking")
        self.assertEqual(event["min_images"], 3)
        self.assertEqual(set(event["platforms"]), {"red", "douyin"})

        def alerts(when):
            return [n for n in self.messages(stamp(when)) if n["event"] == event["id"]]

        self.assertEqual(alerts("2026-12-18T20:00")[0]["reasons"], ["即将开始"])
        self.assertFalse(alerts("2026-12-18T20:01"))
        self.assertEqual(alerts("2026-12-19T08:00")[0]["reasons"], ["已开放"])
        self.assertFalse(alerts("2026-12-19T20:00"))
        self.assertIn("七天内截止", alerts("2026-12-27T20:00")[0]["reasons"])
        self.assertIn("今天截止", alerts("2027-01-03T12:00")[0]["reasons"])
        self.assertEqual(period(event, stamp("2027-01-04T00:00")), "已截止")
        self.assertFalse(alerts("2027-01-04T00:00"))

    def test_beijing_last_session_does_not_close_shenzhen(self):
        bj, sz = self.ev["beijing-huamao"], self.ev["shenzhen-k11"]
        self.assertEqual(catalog.links(self.data, bj)["报名官网"], "https://booking.picoxr.com/booking")
        self.assertEqual(period(bj, stamp("2026-12-18T14:00")), "进行中")
        when = stamp("2026-12-19T22:00")
        self.assertEqual(period(bj, when), "已截止")
        self.assertEqual(period(sz, when), "进行中")
        self.assertNotIn("min_images", bj)

    def test_dedup_rule_update_only(self):
        self.messages()
        self.ev["heart"]["checked"] = "2026-12-18"
        self.assertEqual([], self.messages())
        self.data["forms"]["heart"]["manual"].append("规则有补充")
        self.assertEqual(["规则更新"], self.messages()[0]["reasons"])
        self.assertFalse(self.messages())
        self.data["rules"]["views"][1][1] += 1
        self.assertEqual({"unbox", "vibe-play", "quality"}, {r["event"] for r in self.messages()})

    def test_retroactive_opening_update(self):
        event = self.ev["xmas-play"]
        self.assertEqual(event["start"], "2026-12-15T00:00")
        self.assertEqual(period(event, NOW), "进行中")
        # Replay the earlier announcement, then apply the corrected start date.
        event["start"] = "2026-12-20T00:00"
        self.messages()
        event["start"] = "2026-12-15T00:00"
        todo = self.messages()
        self.assertEqual([n["event"] for n in todo], ["xmas-play"])
        self.assertEqual(set(todo[0]["reasons"]), {"规则更新", "已开放"})
        self.assertFalse(self.messages())

    def test_new_open_and_end(self):
        # Use an explicit future date so later public feed changes do not erase the preview scenario.
        self.ev["xmas-play"]["start"] = "2026-12-20T00:00"
        self.messages()
        self.assertIn("已开放", str(self.messages(stamp("2026-12-20T00:00"))))
        self.assertIn("七天内截止", str(self.messages(stamp("2026-12-24T00:00"))))
        self.assertNotIn("七天内截止", str(self.messages(stamp("2026-12-25T00:00"))))
        for t, label in [("2026-12-30T09:00", "明天截止"), ("2026-12-31T23:59", "今天截止")]:
            self.assertTrue(any(label in n["reasons"] for n in self.messages(stamp(t)) if n["event"] == "heart"))
        self.assertEqual("已截止", period(self.ev["unbox"], stamp("2027-01-04T12:00")))
        self.assertEqual("进行中", period(self.ev["unbox"], stamp("2027-01-04T11:59")))

    def test_last_start_and_reduced_days(self):
        e = self.ev["cinema"]
        self.assertEqual("2026-12-17", checkin(e, {}, NOW)["latest_start"])
        tomorrow = stamp("2026-12-18T16:30")
        self.assertFalse(checkin(e, {}, tomorrow)["possible"])
        w = put(self.db, e, "d", {"days": ["2026-12-17"]}, NOW)
        self.assertEqual("2026-12-18", checkin(e, w, tomorrow)["latest_start"])
        self.assertTrue(checkin(e, w, NOW)["done_today"])
        with self.assertRaises(ValueError):
            put(self.db, e, "d", {"days": ["2026-12-18"]}, NOW)
        with self.assertRaises(ValueError):
            put(self.db, e, "d", {"days": ["2026-12-17"] * 2}, NOW)

    def test_community_calendar_and_pending_url(self):
        w = work(1, 499)
        e = self.ev["quality"]
        a, b = due(e, w, w["channels"]["bili"])
        self.assertEqual(stamp("2027-01-01T00:00"), a)
        self.assertEqual(stamp("2027-01-08T00:00"), b)
        draft = preview(self.data, e, w, {}, a, report=True)
        self.assertIsNone(draft["url"])
        self.assertTrue(draft["missing"])
        self.assertEqual(["B站"], draft["eligible_platforms_for_report"])

    def test_new_report_after_enrollment_ended(self):
        p = dict(work(1, 900), evidence="user")
        put(self.db, self.ev["quality"], "a", p, NOW)
        due_now = stamp("2027-01-03T19:30")
        self.messages(due_now)
        self.assertFalse(self.messages(due_now))
        self.data["forms"]["mock_monthly"] = dict(self.data["forms"]["unbox_data"], title="模拟月报入口")
        self.ev["quality"]["report"].update(form="mock_monthly", availability="模拟问卷已开放")
        changes = self.messages(due_now)
        self.assertTrue(any("核对回传入口与开放时间" in x["reasons"] for x in changes if x["key"] == "a"))
        self.assertFalse(self.messages(due_now))

    def test_same_metrics_no_new_estimate(self):
        p = dict(work(1, 950), evidence="user")
        put(self.db, self.ev["unbox"], "a", p, NOW)
        self.messages()
        later = stamp("2026-12-17T13:00")
        put(self.db, self.ev["unbox"], "a", {"channels": {"bili": {"views": 950}}}, later)
        self.assertFalse(self.messages(later))
        put(self.db, self.ev["unbox"], "a", {"channels": {"bili": {"views": 1000}}}, later)
        self.assertIn("奖励估算更新", str(self.messages(later)))

    def test_prevent_duplicate_link_or_limited_entry(self):
        p = dict(work(1, 900), evidence="user")
        put(self.db, self.ev["unbox"], "a", p, NOW)
        with self.assertRaises(ValueError):
            put(self.db, self.ev["unbox"], "b", {"title": "another"}, NOW)
        p["channels"]["bili"]["url"] += "?another=1"
        with self.assertRaises(ValueError):
            put(self.db, self.ev["quality"], "c", p, NOW)
        self.assertEqual(1, len(works(self.db)))

    def test_form_scope_creator_and_user_consent(self):
        w = dict(work(1, 500, "published"), title="示例", post="https://bbs.picoxr.com/post/0000", images=3)
        form = preview(self.data, self.ev["vibe-publish"], w, {"creator": "测试作者"}, NOW, reveal=True)
        self.assertFalse(form["missing"])
        self.assertIn("拒绝不影响积分", str(form["review"]))
        self.assertNotIn("是否同意", str(form["fields"]))
        self.assertEqual("测试作者", form["fields"]["创作者名称（豆包账号名称）"])
        form = preview(self.data, self.ev["quality"], w, {}, NOW)
        self.assertIn("封面", str(form["review"]))
        self.assertIn("默认转载", str(form["review"]))

    def test_reject_channel_mismatch(self):
        for url in ["https://example.com/fake", "https://www.bilibili.com@outside.example/video/a",
                    "https://www.douyin.com/video/a", "https://www.bilibili.com/"]:
            with self.assertRaises(ValueError):
                put(self.db, self.ev["quality"], "a", {"channels": {"bili": {"url": url}}}, NOW)

    def test_different_platforms_are_independent(self):
        w = work(1, 35000)
        w["channels"]["douyin"] = {"views": 200000}
        w["featured"] = True
        for key, expected in (("quality", 6500), ("unbox", 6800)):
            self.assertEqual(expected, estimate(self.data, self.ev[key], "k", w, {(key, "k"): w})["cash"])

    def test_boundary_and_progress(self):
        for i, (n, amount) in enumerate(self.data["rules"]["views"]):
            self.assertEqual(amount, tier(self.data["rules"]["views"], n)[0])
            if i:
                amt, nxt = tier(self.data["rules"]["views"], n - 1)
                self.assertEqual(self.data["rules"]["views"][i - 1][1], amt)
                self.assertEqual(1, nxt["gap"])
        self.assertIsNone(tier(self.data["rules"]["views"], 500000)[1])

    def test_community_two_bases_and_no_stack(self):
        batch = {("quality", str(i)): work(i, n) for i, n in enumerate([499, 450, 2, 500])}
        self.assertEqual([10, 10, 0, 30], [estimate(self.data, self.ev[e], k, v, batch)["cash"]
                                          for (e, k), v in batch.items()])

    def test_vibe_counts_independent_works_not_channels(self):
        batch = {("vibe-play", str(i)): work(i, 501) for i in range(5)}
        entry = batch["vibe-play", "0"]
        entry["channels"]["red"] = {"views": 400}
        result = estimate(self.data, self.ev["vibe-play"], "0", entry, batch)
        self.assertEqual(50, result["group_card"]["amount"])
        self.assertEqual(30, result["cash"])
        result = estimate(self.data, self.ev["vibe-publish"], "0", entry, {})
        self.assertEqual(5000, result["sgs"])
        self.assertNotIn("cash", result)

    def test_christmas_pool_not_personal_reward(self):
        w = work(1, 99999)
        self.assertNotIn("entry_fund", estimate(self.data, self.ev["xmas-play"], "0", w, {}))
        for n, expected in ((9999, 0), (10000, 500), (1500000, 50000)):
            result = estimate(self.data, self.ev["xmas-play"], "0", dict(w, entry_views=n), {})
            self.assertNotIn("cash", result)
            self.assertEqual(expected, result["entry_fund"])


if __name__ == "__main__":
    unittest.main()
