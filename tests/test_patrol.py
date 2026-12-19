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
    def test_hot_topic_lead_is_kept_once_and_incomplete_reads_are_explicit(self):
        lead = {"title": "VR直播跨年庆典正式开启，抽最高199现金大奖！",
                "url": "https://bbs.picoxr.com/post/7718720861095870464"}
        self.assertTrue(any(t in lead["title"] for t in p.FORUM_TERMS))
        original = {"title": "开箱活动", "url": EVENT}
        rows, counts = p.merge_topics([original, original],
                                      {"count": 10, "read": 9, "posts": [lead, original, lead]})
        self.assertEqual(rows, [original, lead])
        self.assertEqual(counts["extra"], 1)
        self.assertIn("待核", counts["status"])
        partial = dict(FEED, events=[e for e in FEED["events"] if e["source"] != lead["url"]])
        links = p.classify(rows, partial, {})
        self.assertIn(lead["url"], p.pending_posts(partial, {}, links, {}))
        for bad in (None, {}, {"count": 1, "read": 0, "posts": []},
                    {"count": 2, "read": 3, "posts": []},
                    {"count": 1, "read": 1, "posts": [dict(lead, user="PRIVATE")]},
                    {"count": 1, "read": 1, "posts": [dict(lead, url="https://invalid/")]}):
            rows, state = p.merge_topics([original], bad)
            self.assertEqual(rows, [original])
            self.assertIsNone(state["extra"])
            self.assertIn("待核", state["status"])
        rows, full = p.merge_topics([original], {"count": 10, "read": 10, "posts": [original]})
        self.assertEqual(full["extra"], 0)
        self.assertEqual(full["status"], "已读取")

    def test_public_form_and_later_reporting_form_have_separate_states(self):
        rows = {"unbox": "visible", "unbox_data": "outside", "os64": "disabled",
                "unknown_key": "PRIVATE", "community": ["PRIVATE"], "xmas": "PRIVATE"}
        first = p.form_report(FEED, rows, {}, True)
        self.assertNotIn("PRIVATE", str(first))
        self.assertIn("显示提交入口", first["checks"]["unbox"])
        self.assertIn("不在填写期", first["checks"]["unbox_data"])
        self.assertIn("未确认", first["checks"]["xmas"])
        self.assertEqual(first["changes"], [])
        skipped = p.form_report(FEED, None, {"form_status": first}, False)
        self.assertFalse(skipped["checks"])
        failed = p.form_report(FEED, None, {"form_status": skipped}, True)
        self.assertEqual(failed["baseline"], first["baseline"])
        self.assertIn("未确认", failed["checks"]["unbox"])
        rows["unbox_data"] = "visible"
        latest = p.form_report(FEED, rows, {"form_status": failed}, True)
        self.assertEqual(latest["changes"], ["unbox_data"])
        def empty(url):
            return {"url": url, "status": "待核", "links": []}
        report = p.collect(FEED, NOW, {}, [], empty, no_issues)
        report["form_status"] = latest
        self.assertIn(FEED["forms"]["unbox_data"]["url"], p.overview(report, FEED))
        self.assertIn("状态有变", p.overview(report, FEED))
        self.assertNotIn("PRIVATE", str(p.brief(report, FEED)))
        self.assertNotIn("baseline", p.brief(report, FEED))
        self.assertEqual(p.brief(report, FEED)["changed_forms"], ["unbox_data"])

    def test_maintenance_stops_the_countdown_at_the_exact_cutoff(self):
        for deadline in ("2026-12-19T00:00", "2026-12-19T09:00"):
            cutoff = p.c.stamp(deadline)
            entry = dict(FEED["events"][0], start="2026-12-07T00:00", end=deadline, state="open")
            data = dict(FEED, events=[entry], regional_events=[])
            before = p.review_queue(data, cutoff - p.timedelta(seconds=1))
            self.assertIn("七天内截止", before[0]["reason"])
            self.assertEqual(p.c.period(entry, cutoff), "已截止")
            self.assertIn("刚截止", p.review_queue(data, cutoff)[0]["reason"])
            self.assertEqual(p.review_queue(data, cutoff + p.timedelta(days=1)), [])

    def test_opening_day_checks_use_the_same_start_as_the_public_feed(self):
        start = "2026-12-19T00:00"
        event = dict(FEED["events"][0], start=start, end="2027-01-04T00:00", state="open")
        data = dict(FEED, events=[event], regional_events=[])
        at = p.c.stamp(start)
        self.assertEqual(p.review_queue(data, at - p.timedelta(seconds=1)), [])
        self.assertIn("今天开始", p.review_queue(data, at)[0]["reason"])
        self.assertEqual(p.review_queue(data, at + p.timedelta(days=1)), [])
        event["end"] = "2026-12-19T09:00"
        note = p.review_queue(data, at)[0]["reason"]
        self.assertIn("今天开始", note)
        self.assertIn("截止", note)
        event["state"] = "closed"
        self.assertEqual(p.review_queue(data, at), [])

    def test_venue_changes_require_two_complete_reads(self):
        a = {"北京市": {"count": 3, "popups": ["PICO快闪 北京示例店"]}}
        b = {"深圳市": {"count": 4, "popups": ["PICO快闪 深圳K11 ECOAST"]}}
        first = p.venue_report(a, {}, True)
        self.assertEqual(first["summary"]["popup_count"], 1)
        self.assertIsNone(first["summary"]["changes"])
        both = p.venue_report({**a, **b}, {"venues": first}, True)
        self.assertEqual(both["summary"]["changes"], {"added": 1, "missing": 0})
        self.assertEqual(both["summary"]["stores"], 7)
        for raw in [None, {}, {"北京市": None}, {**a, "深圳市": None},
                    {"深圳市": {"count": 1, "popups": ["PICO快闪 123456789"]}},
                    {"深圳市": {"count": 1, "popups": ["PICO快闪 示例店"], "contact": "PRIVATE"}},
                    {"深圳市": {"count": 1, "popups": ["PICO快闪 [链接](test)"]}}]:
            missing = p.venue_report(raw, {"venues": both}, True)
            self.assertIsNone(missing["summary"]["changes"])
            self.assertEqual(missing["baseline"], both["baseline"])
            self.assertNotIn("PRIVATE", str(missing))
            self.assertNotIn("123456789", str(missing))
        skipped = p.venue_report(None, {"venues": both}, False)
        self.assertIn("未核对", skipped["summary"]["status"])
        again = p.venue_report({**b, **a}, {"venues": skipped}, True)
        self.assertEqual(again["summary"]["changes"], {"added": 0, "missing": 0})
        last = p.venue_report(b, {"venues": again}, True)
        self.assertEqual(last["summary"]["changes"], {"added": 0, "missing": 1})

    def test_venue_names_only_in_private_overview(self):
        def empty(url):
            return {"url": url, "status": "待核", "links": []}
        report = p.collect(FEED, NOW, {}, [], empty, no_issues)
        raw = {"北京市": {"count": 1, "popups": ["PICO快闪 示例店"]}}
        report["venues"] = p.venue_report(raw, {}, True)
        self.assertIn("示例店", p.overview(report, FEED))
        self.assertNotIn("示例店", str(p.brief(report, FEED)))
        self.assertEqual(p.brief(report, FEED)["venue_summary"]["popup_count"], 1)

    def test_pending_posts_survive_missing_pages_but_leave_after_review(self):
        import review
        candidate = "https://bbs.picoxr.com/post/7777777777777777777"

        def unavailable(url):
            return {"url": url, "status": "待核", "links": []}

        def collect(prev, rows=(), **kwargs):
            return p.collect(FEED, NOW, prev, rows, unavailable, no_issues, **kwargs)

        rows = [{"title": "NEVER_FORWARD", "url": candidate}]
        initial = collect({}, rows, live_forum=True)
        self.assertEqual(initial["pending_posts"], [candidate])
        missed = collect(initial, requested_forum=True)
        self.assertIn("未完成", missed["forum_status"])
        self.assertEqual(missed["pending_posts"], [candidate])
        self.assertIn(candidate, p.overview(missed, FEED))
        packet = review.packet(missed, FEED)
        self.assertIn(candidate, packet)
        self.assertNotIn("NEVER_FORWARD", packet)
        back = collect(missed, rows, live_forum=True)
        self.assertEqual(back["pending_posts"], [candidate])
        self.assertEqual(back["links"]["changes"], [])
        note = {candidate: {"date": "2026-12-17", "verdict": "已复核"}}
        resolved = collect(back, rows, checked=note)
        self.assertEqual(resolved["pending_posts"], [])
        self.assertFalse(collect(resolved, rows)["pending_posts"])
        rows[0]["title"] = "新一轮线下体验"
        self.assertEqual(collect(resolved, rows)["pending_posts"], [candidate])

    def test_offline_event_without_generic_activity_word(self):
        title = "PICO Space Pro 深圳站快闪，来啦！"
        url = "https://bbs.picoxr.com/post/7717123537186848795"
        self.assertTrue(any(term in title for term in p.FORUM_TERMS))
        self.assertTrue(p.KEYWORD.search(title))
        self.assertFalse(p.KEYWORD.search("普通用户开箱感受"))
        row = {"url": url, "title": title}
        before = dict(FEED, events=[e for e in FEED["events"] if e["source"] != url])
        fresh = p.classify([row], before, {})
        self.assertFalse(fresh["changes"][0]["known"])
        self.assertIn(url, p.rule_posts(FEED, NOW))
        after = p.classify([row], FEED, fresh["seen"])
        self.assertEqual(after["matched"], [url])
        self.assertFalse(after["changes"])
        self.assertEqual(p.pending_posts(FEED, {"pending_posts": [url]}, after, {}), [])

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

    def test_fresh_feedback_reference_does_not_turn_a_failure_into_zero(self):
        def unavailable(path):
            if path.startswith("/issues/comments"):
                raise ValueError("offline")
            return []

        def empty(url):
            return {"url": url, "status": "待核", "links": []}

        desktop = p.collect(FEED, NOW, {}, [], empty, no_issues)
        desktop["public_sync"] = {"source": p.c.RAW}
        desktop["github"]["comments"]["seen"] = {"PRIVATE_SAMPLE": "PRIVATE_HASH"}
        desktop["github"]["comments"]["total"] = 1
        isolated = p.collect(FEED, NOW + p.timedelta(minutes=15), {}, [], empty, unavailable)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "desktop.json"
            p.atomic(path, desktop)
            refs = isolated["github_reference"] = p.github_reference(isolated, path)
            self.assertEqual(refs, {"comments": {"time": desktop["time"], "total": 1}})
            self.assertNotIn("PRIVATE", str(p.brief(isolated, FEED)))
            text = p.overview(isolated, FEED)
            self.assertIn("总数 未知", text)
            self.assertIn("记录 1 条", text)
            self.assertIsNone(isolated["github"]["comments"]["total"])
            self.assertFalse(isolated["github"]["comments"]["seen"])
            for change in ({"time": "2026-12-17T11:59:59"}, {"time": "2026-12-17T12:15:01"},
                           {"time": "invalid"}, {"revision": 1}, {"public_sync": {"source": "elsewhere"}},
                           {"github": {"comments": {"status": "已查询", "total": 0, "seen": {"1": "a"}}}}):
                p.atomic(path, dict(desktop, **change))
                self.assertEqual(p.github_reference(isolated, path), {})
            p.atomic(path, isolated)
            self.assertEqual(p.github_reference(isolated, path), {})
            path.write_bytes(b"incomplete")
            self.assertEqual(p.github_reference(isolated, path), {})

    def test_feed_and_link_changes_are_separate(self):
        import copy
        base = p.feed_delta(FEED, {})
        self.assertIsNone(base["catalog_changes"])
        new = copy.deepcopy(FEED)
        new["events"][0]["checked"] = "2026-12-16"
        self.assertFalse(p.feed_delta(new, base)["catalog_changes"]["updated"])
        new["events"][1]["reward"] += " 已修改"
        self.assertEqual(p.feed_delta(new, base)["catalog_changes"]["updated"], [new["events"][1]["id"]])

    def test_participant_counter_change_is_not_rule_change(self):
        def scan(count, deadline):
            def fetch(url):
                html = "<p>" + "公开页面说明 " * 20 + f"截止 {deadline} 已收录 {count} 个作品 作品名 "
                html += f"展开全部（共 {count} 个作品） AWARDS 奖池与日程</p>"
                return p.parse_page(url, html)
            return fetch
        base = p.collect(FEED, NOW, {}, [], scan(11, "09:00"), no_issues)
        new = p.collect(FEED, NOW, base, [], scan(12, "09:00"), no_issues)
        moved = p.collect(FEED, NOW, new, [], scan(13, "08:00"), no_issues)
        self.assertEqual(new["pages"]["中国区大赛"]["delta"], "仅已提交作品名单变化")
        self.assertEqual(moved["pages"]["中国区大赛"]["delta"], "正文有变")
        self.assertEqual(new["pages"]["社区首页"]["delta"], "正文有变")

    def test_known_body_changes_and_failed_retrieval(self):
        self.assertIn(EVENT, p.rule_posts(FEED, NOW))
        self.assertIn(EVENT, p.rule_posts(FEED, p.c.stamp("2027-01-15T12:00")))
        self.assertNotIn(EVENT, p.rule_posts(FEED, p.c.stamp("2027-02-04T12:00")))
        initial = p.compare_posts({EVENT: "one"}, {})
        failed = p.compare_posts({EVENT: None}, initial)
        self.assertIn("待核", failed["post_checks"][EVENT])
        self.assertEqual(p.compare_posts({EVENT: "one"}, failed)["post_checks"][EVENT], "无变化")
        changed = p.compare_posts({EVENT: "two"}, failed)
        self.assertIn("变化", changed["post_checks"][EVENT])

    def test_remote_comparison_and_fallback(self):
        self.assertIn("一致", p.public_status(FEED, lambda url: FEED)["status"])
        self.assertIn("差异", p.public_status(FEED, lambda url: {**FEED, "revision": 10})["status"])
        def fallback(url):
            if url == p.c.RAW:
                raise OSError("offline")
            return FEED
        self.assertEqual(p.public_status(FEED, fallback)["source"], p.c.API)
        self.assertIsNone(p.public_status(FEED, lambda url: {})["revision"])

    def test_official_upload_lookup_and_manual_booking(self):
        import maintain
        cn = next(e for e in FEED["events"] if e["id"] == "space-cn")
        lab = next(e for e in FEED["events"] if e["id"] == "space-lab")
        lines = "\n".join(p.c.details(FEED, cn, NOW))
        for item in ("#submissions", "vibelab/myapp", "【PICO Space Program 参赛作品】", "覆盖", "Commit ID"):
            self.assertIn(item, lines)
        page = maintain.render(FEED)
        self.assertIn(lab["manual_portal"], page)
        self.assertNotIn(lab["manual_portal"], p.c.links(FEED, lab).values())
        with self.assertRaises(ValueError):
            maintain.public_links(FEED, {**lab, "manual_portal": "https://example.invalid/"})

    def test_public_page_observes_actual_morning_deadline(self):
        import maintain
        event = dict(FEED["events"][0], id="morning", start="2026-11-01T00:00",
                     end="2026-12-19T09:00", checked="2026-12-19", state="open")
        dated = dict(FEED, checked="2026-12-19", events=[event], regional_events=[])
        before = maintain.render(dict(dated, checked_at="2026-12-19T08:59"))
        after = maintain.render(dict(dated, checked_at="2026-12-19T09:00"))
        self.assertIn("2026-12-19 08:59", before)
        self.assertIn("(#morning) | 进行中", before)
        self.assertIn("(#morning) | 已截止", after)
        with self.assertRaises(ValueError):
            maintain.render(dict(dated, checked_at="2026-12-18T22:30"))
        with self.assertRaises(ValueError):
            maintain.render(dict(dated, checked_at="2026-12-19T08:30+08:00"))

    def test_review_packet_omits_message_bodies(self):
        import review
        def empty(url):
            return {"url": url, "status": "待核", "links": []}
        report = p.collect(FEED, NOW, {}, [{"title": "NEVER_FORWARD", "url": EVENT}], empty, no_issues)
        packet = review.packet(report, FEED)
        self.assertNotIn("NEVER_FORWARD", packet)
        self.assertNotIn("NEVER_FORWARD", p.overview(report, FEED))
        self.assertIn("反馈处理", p.overview(report, FEED))
        self.assertIn("booking.picoxr.com", packet)
        self.assertIn("2027-02-03T12:00", packet)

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
