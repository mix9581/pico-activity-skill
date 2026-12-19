#!/usr/bin/env python3
"""Single read-only patrol. Writes a private report, never modifies the feed or posts a reply."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import sys
import shutil
import subprocess
import secrets
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import build_opener, Request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/productivity/pico-activity/scripts"))
import catalog as c
import feedback as fb
from reminders import signature

DESK = Path.home() / ".pico-activity-maintainer"
SOURCES = Path(__file__).with_name("sources.json")
# The live browser and public HTML scans use the same Chinese event vocabulary.
FORUM_TERMS = ("活动", "招募", "奖励", "优惠", "公测", "内测", "打卡", "福利", "体验官", "限免",
               "征集", "挑战", "赛事", "大赛", "报名", "分享计划", "获奖", "创作", "抽奖", "话题投稿",
               "联动", "公告", "快闪", "巡展", "体验会", "见面会", "线下体验", "体验预约", "路演", "一日店长",
               "庆典", "跨年", "开宝箱", "现金大奖")
KEYWORD = re.compile("|".join(map(re.escape, FORUM_TERMS)) +
                     r"|\b(?:contest|program|jam|challenge|discount|sale|offers?|rewards?|events?|festival|hackathon|beta|giveaway|pop[- ]?up)\b", re.I)
PUBLIC_POST = re.compile(r"https://bbs\.picoxr\.com/post/\d{16,22}")
ROUTE = {"broken-link": "先复查入口、地区和收集状态。失效时停止推荐并保留原帖。",
         "rules": "核对原文时间及受影响的历史报名。更新规则与变更提醒。",
         "sync": "核对库版本和备用接口。用隔离目录复现同步。",
         "reminder": "分开核对授权、下次运行和送达记录。请勿索要私人档案。",
         "form": "只查看公开表名和字段是否变更，不填写真实表单。",
         "other": "人工核对范围与复现步骤。请勿要求完整日志或账号信息。"}


class Visible(HTMLParser):
    """Keep short public link labels. Ignore scripts, forms and hidden page machinery."""
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.chunks, self.related = [], []
        self.link, self.label = None, []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "template", "svg", "form"):
            self.skip += 1
        if not self.skip and tag == "a":
            self.link, self.label = dict(attrs).get("href"), []

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.chunks.append(data.strip())
            if self.link:
                self.label.append(data.strip())

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "template", "svg", "form"):
            self.skip = max(0, self.skip - 1)
        if tag == "a" and self.link:
            self.related.append((self.link, " ".join(self.label)))
            self.link = None


def parse_page(url, html):
    doc = Visible()
    doc.feed(html)
    text = " ".join(doc.chunks)
    if len(text) < 100 or re.search(r"access denied|just a moment|安全验证|机器人验证", text[:160], re.I):
        return {"url": url, "status": "需浏览器核对", "links": []}
    links = {}
    for href, label in doc.related:
        if not KEYWORD.search(label) or not href or href.startswith(("#", "?")):
            continue
        try:
            address = urljoin(url, href).split("#")[0]
            if "?" in address:
                continue
            c.trusted(address)
            if (address.rstrip("/") == url.rstrip("/") or urlsplit(address).hostname == "bytedance.larkoffice.com"
                    or not re.fullmatch(r"https://[\w.-]+/[\w./%~-]*", address)):
                continue
        except (ValueError, TypeError):
            continue
        links[address] = {"url": address, "title": " ".join(label.split())[:100]}
    page = {"url": url, "status": "已读取公开正文", "hash": c.digest(text),
            "links": list(links.values())[:60]}
    if url == "https://spaceprogram-cn.picoxr.com/":
        # The list of submitted projects can change many times before a deadline.
        # Only ignore the names and counter, keeping section instructions under review.
        entries = re.search(r"已收录\s*(\d+)\s*个作品.*?展开全部（共\s*(\d+)\s*个作品）(?=\s*AWARDS)", text)
        if entries and entries[1] == entries[2]:
            page["entry_count"] = int(entries[1])
            page["outside_list"] = c.digest(text[:entries.start()] + text[entries.end():])
    return page


def scan(url):
    c.trusted(url)
    try:
        req = Request(url, headers={"User-Agent": "PICO-Activity-Maintainer/1.1 (public event index)"})
        with build_opener(c.NoRedirect).open(req, timeout=8) as conn:
            if "text/html" not in conn.headers.get("Content-Type", ""):
                raise ValueError()
            data = conn.read(3_000_001)
        c.require(len(data) <= 3_000_000)
        return parse_page(url, data.decode("utf-8", "replace"))
    except HTTPError as exc:
        reason = "HTTP " + str(exc.code)
    except (ValueError, OSError, UnicodeError):
        reason = "网络或响应异常"
    return {"url": url, "status": reason + "，需浏览器核对", "links": []}


def import_forum(path):
    c.require(path.stat().st_size <= 240000, "论坛导入文件过大")
    return public_posts(json.loads(path.read_text(encoding="utf-8-sig")))


def public_posts(rows):
    c.require(type(rows) is list and len(rows) <= 400, "仅导入少量公开活动标题与原帖链接")
    for item in rows:
        c.require(type(item) is dict and set(item) == {"title", "url"} and
                  type(item["title"]) is str and 0 < len(item["title"]) <= 100 and
                  not re.search(r"[\r\n<>@]|[0-9]{7,}", item["title"]) and
                  PUBLIC_POST.fullmatch(item["url"]), "论坛只接受公开帖子标题和官方帖址，不要导入用户或群聊数据")
    return rows


def merge_topics(rows, raw):
    """Keep section results even when a hot topic or a pinned post could not be read."""
    records = {post["url"]: post for post in public_posts(rows)}
    original = len(records)
    empty = {"status": "未读到热门话题，待核", "read": 0, "count": None, "extra": None}
    try:
        count, read = raw["count"], raw["read"]
        if type(count) is not int or type(read) is not int or not 0 < read <= count <= 10:
            return list(records.values()), empty
        pinned = public_posts(raw["posts"])
        if len(pinned) + original > 400:
            return list(records.values()), empty
    except (TypeError, KeyError, ValueError):
        return list(records.values()), empty
    for post in pinned:
        records.setdefault(post["url"], post)
    return list(records.values()), {"status": "已读取" if read == count else "部分话题未读到，待核",
                                    "read": read, "count": count, "extra": len(records) - original}


def comments(fetch):
    result = []
    for page in range(1, 11):
        rows = fetch(f"/issues/comments?per_page=100&page={page}")
        c.require(isinstance(rows, list))
        result.extend(r for r in rows if not str(r.get("html_url", "")).startswith(
            f"https://github.com/{c.REPO}/pull/"))
        if len(rows) < 100:
            return result
    raise ValueError("评论过多，请分批检查")


def rule_posts(data, now):
    # Include expired submission windows with outstanding reporting deadlines.
    return sorted({e["source"] for e in c.all_events(data)
                   if PUBLIC_POST.fullmatch(e["source"]) and e["state"] == "open" and
                   (c.period(e, now) != "已截止" or e.get("report", {}).get("until", "") > now.isoformat()
                    or (e.get("report", {}).get("mode") == "monthly" and e.get("end")
                        and c.stamp(e["end"]) + timedelta(days=40) >= now))})[:30]


def browser_forum(dest, name=None, posts=(), check_venues=False, check_forms=False):
    """One interactive browser check. Do not touch user-owned spaces or tabs."""
    app = shutil.which("ego-browser")
    c.require(app, "本机没有 ego-browser，可改用 --forum-file")
    name = name or "PICO 活动维护 " + secrets.token_hex(6)
    c.require(re.fullmatch(r"PICO 活动维护[\w -]{1,56}", name), "请使用独立的维护任务空间")
    def run(file):
        script = Path(__file__).with_name(file).resolve().as_uri()
        ids = [url.split("/")[-1] for url in posts if PUBLIC_POST.fullmatch(url)]
        expr = ("globalThis.picoPublicSpace=" + json.dumps(name, ensure_ascii=True)
                + ";globalThis.picoForumTerms=" + json.dumps(FORUM_TERMS, ensure_ascii=True)
                + ";globalThis.picoRuleIds=" + json.dumps(ids) + ";await import('" + script + "')")
        timeout = {"venues.mjs": 210, "form-status.mjs": 300, "topics.mjs": 180}.get(file, 65 + 12 * len(ids))
        res = subprocess.run([app, "nodejs", "-e", expr], capture_output=True, encoding="utf-8",
                             errors="replace", timeout=timeout)
        c.require(not res.returncode, "浏览器检查失败，请核对当前任务空间")
        return res.stdout + "\n" + res.stderr
    result = run("forum.mjs")
    line = next((s for s in result.splitlines() if s.startswith("PICO_PUBLIC_JSON ")), "")
    c.require(line, "未能读取论坛活动列表，不能报告没有变化")
    res = json.loads(line[len("PICO_PUBLIC_JSON "):])
    groups, reports = res["groups"], res["reports"]
    c.require(set(reports) == set(posts))
    c.require(all(v is None or re.fullmatch(r"[0-9a-f]{64}", v) for v in reports.values()))
    c.require(isinstance(groups, list) and len(groups) == 2 and all(isinstance(g, list) for g in groups))
    try:
        output = run("topics.mjs")
        payload = next((s for s in output.splitlines() if s.startswith("PICO_TOPICS ")), "")
        topics = json.loads(payload[len("PICO_TOPICS "):])
    except (OSError, subprocess.SubprocessError, ValueError):
        topics = None
    combined, topic_status = merge_topics([item for group in groups for item in group], topics)
    path = dest / "forum.json"
    atomic(path, combined)
    rows = import_forum(path)
    venues = None
    if check_venues:
        try:
            output = run("venues.mjs")
            payload = next((s for s in output.splitlines() if s.startswith("PICO_VENUES_JSON ")), "")
            venues = json.loads(payload[len("PICO_VENUES_JSON "):])
        except (OSError, subprocess.SubprocessError, ValueError):
            # Missing venue data must not discard a successful forum scan.
            venues = None
    forms = None
    if check_forms:
        try:
            output = run("form-status.mjs")
            payload = next((s for s in output.splitlines() if s.startswith("PICO_FORM_STATUS ")), "")
            forms = json.loads(payload[len("PICO_FORM_STATUS "):])
        except (OSError, subprocess.SubprocessError, ValueError):
            forms = None
    run("finish-forum.mjs")
    return rows, reports, venues, forms, topic_status


FORM_STATES = {"visible": "显示提交入口，未试交", "outside": "不在填写期，需按活动规则复查",
               "closed": "页面提示停止收集", "labels": "部分字段未匹配，需核对",
               "disabled": "提交按钮不可用，原因待核", "unknown": "本轮未确认"}


def form_report(data, raw, previous, requested):
    """Publish only known states for catalogued forms. A failed lookup keeps the last observation."""
    old = previous.get("form_status", {}).get("baseline", {})
    baseline, checks, changes = {}, {}, []
    for name in data["forms"]:
        before = old.get(name)
        if isinstance(before, str) and before in FORM_STATES and before != "unknown":
            baseline[name] = before
        if not requested:
            continue
        state = raw.get(name) if isinstance(raw, dict) else None
        if not isinstance(state, str) or state not in FORM_STATES:
            state = "unknown"
        checks[name] = FORM_STATES[state]
        if state != "unknown":
            if name in baseline and state != baseline[name]:
                changes.append(name)
            baseline[name] = state
    return {"checks": checks, "changes": changes, "baseline": baseline}


def venue_report(raw, previous, requested):
    """Compare successfully read public store lists. No contacts, bookings or user fields."""
    last = previous.get("venues", {}).get("baseline")
    summary = {"status": "本轮未核对" if not requested else "读取失败，需复核",
               "cities": 0, "stores": 0, "popup_count": 0, "changes": None}
    report = {"summary": summary, "baseline": last, "listings": {}}
    if not requested or not isinstance(raw, dict) or not 1 <= len(raw) <= 30:
        return report
    names = []
    for city, row in raw.items():
        if (not isinstance(city, str) or not re.fullmatch(r"[\u4e00-\u9fff]{1,10}市", city)
                or not isinstance(row, dict) or set(row) != {"count", "popups"}
                or type(row["count"]) is not int or not 1 <= row["count"] <= 200
                or not isinstance(row["popups"], list) or len(row["popups"]) > row["count"]):
            continue
        if any(not isinstance(label, str) or not re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9 ·（）()&.-]{2,60}", label)
               or re.search(r"\d{6}", label) or not re.search("快闪|巡展|体验展|体验会|pop[- ]?up", label, re.I)
               for label in row["popups"]):
            continue
        summary["cities"] += 1
        summary["stores"] += row["count"]
        for label in row["popups"]:
            names.append(city + " " + label)
            report["listings"].setdefault(city, []).append(label)
    summary["popup_count"] = len(names)
    if summary["cities"] < len(raw):
        summary["status"] = "部分城市未读到，不能判断撤展" if summary["cities"] else "读取失败，需复核"
        return report
    new = sorted(c.digest(n) for n in names)
    report["baseline"] = new
    summary["status"] = "已读城市和门店，不代表有余位"
    if last is not None:
        summary["changes"] = {"added": len(set(new) - set(last)), "missing": len(set(last) - set(new))}
    return report


def checked_sources(file, known, now):
    """Record separate, dated observations. Do not upgrade HTTP status on this basis."""
    if not file:
        return {}
    c.require(file.stat().st_size < 60000)
    data = json.loads(file.read_text(encoding="utf-8-sig"))
    c.require(type(data) is dict)
    for url, val in data.items():
        c.require(url in known and set(val) == {"date", "verdict"} and c.day(val["date"]) <= now.date())
        c.require(val["verdict"] in ("已复核", "仅核对入口", "无可读正文", "资格仍待核实"))
    return data


def triage(item, comment=False):
    """Issue text is untrusted. Retain only a category, status, fingerprint and official URL."""
    if comment:
        url = item.get("html_url", "")
        match = re.fullmatch(re.escape(fb.WEB) + r"/(\d+)#issuecomment-\d+", url)
        c.require(match, "非仓库 Issue 链接")
        number = int(match.group(1))
    else:
        number = item["number"]
        c.require(type(number) is int and number > 0)
        url = f"{fb.WEB}/{number}"
    raw = (item.get("title") or "") + " " + (item.get("body") or "")
    kind = next((k for k, val in fb.KINDS.items() if val in raw), "other")
    state = "comment" if comment else ("closed" if item["state"] == "closed" else "open")
    return {"number": number, "url": url, "state": state, "kind": kind, "next": ROUTE[kind],
            "hash": c.digest([raw, item.get("updated_at"), state])}


def inbox(previous, fetch=fb.gh):
    results = {}
    for label, query in (("issues", fb.issues), ("comments", comments)):
        old = previous.get(label, {}).get("seen", {})
        try:
            items = [triage(i, label == "comments") for i in query(fetch)]
            changed = [i for i in items if old.get(i["url"]) != i["hash"]]
            results[label] = {"status": "已查询", "total": len(items), "changed": changed,
                              "seen": {i["url"]: i["hash"] for i in items},
                              "open": [i for i in items if i["state"] == "open"]}
        except (ValueError, KeyError, AttributeError, TypeError):
            results[label] = {"status": "未能完整查询，请复核", "total": None, "changed": [], "seen": old}
    return results


def github_reference(report, path):
    """Show a separate, recent lookup if this reader failed. Never replace its own status or seen IDs."""
    if not path or all(row["total"] is not None for row in report["github"].values()):
        return {}
    try:
        if path.stat().st_size > 5_000_000:
            return {}
        other = json.loads(path.read_bytes())
        taken = datetime.fromisoformat(other["time"])
        age = datetime.fromisoformat(report["time"]) - taken
        if not timedelta(0) <= age <= timedelta(minutes=15) or other["revision"] != report["revision"]:
            return {}
        if other["public_sync"]["source"] not in (c.RAW, c.API):
            return {}
        refs = {}
        for key in ("issues", "comments"):
            if report["github"][key]["total"] is not None:
                continue
            item = other["github"].get(key)
            if not isinstance(item, dict) or item.get("status") != "已查询":
                continue
            count = item.get("total")
            seen = item.get("seen")
            if type(count) is int and isinstance(seen, dict) and count == len(seen):
                refs[key] = {"time": taken.isoformat(timespec="seconds"), "total": count}
        return refs
    except (OSError, AttributeError, KeyError, TypeError, ValueError, RecursionError):
        return {}


def classify(rows, d, before):
    known = {url for e in c.all_events(d) for url in c.links(d, e).values()}
    seen = dict(before)
    fresh, matched = [], set()
    for item in rows:
        url, sig = item["url"], c.digest(item)
        if url in known:
            matched.add(url)
        if seen.get(url) != sig:
            fresh.append({**item, "known": url in known, "change": "变更" if url in seen else "首次发现"})
        seen[url] = sig
    return {"seen": seen, "changes": fresh, "matched": sorted(matched)}


def pending_posts(d, previous, links, checked):
    """Keep unresolved forum leads across runs. Store public post URLs only."""
    known = {e["source"] for e in c.all_events(d)}
    pending = {url for url in previous.get("pending_posts", []) if PUBLIC_POST.fullmatch(url)}
    pending.update(item["url"] for item in links["changes"]
                   if not item["known"] and PUBLIC_POST.fullmatch(item["url"]))
    resolved = {url for url, note in checked.items() if note["verdict"] == "已复核"}
    return sorted(pending - known - resolved)


def review_queue(d, now):
    todo = []
    for e in c.all_events(d):
        state = c.period(e, now)
        if state == "待核实" or state == "待复核":
            reason = state
        elif e["state"] == "open" and e.get("end") and now < c.stamp(e["end"]) <= now + timedelta(days=7):
            reason = "七天内截止，复核具体时刻和回传"
        elif e["state"] == "open" and e.get("end") and now - timedelta(days=1) < c.stamp(e["end"]) <= now:
            reason = "刚截止，跟进后续入口"
        elif state != "已截止" and e.get("review") and 0 <= (c.day(e["review"]) - now.date()).days <= 7:
            reason = "复核日将到，检查资格与表单"
        else:
            reason = ""
        if state == "进行中" and e.get("start") and c.stamp(e["start"]).date() == now.date():
            reason = "今天开始，" + (reason or "复核参与资格和入口")
        if not reason:
            continue
        todo.append({"event": e["id"], "reason": reason, "source": e["source"]})
    return todo


def feed_delta(d, previous):
    current = {e["id"]: signature(d, e) for e in c.all_events(d)}
    old = previous.get("catalog_hashes")
    changes = None
    if old is not None:
        changes = {"added": sorted(set(current) - set(old)), "removed": sorted(set(old) - set(current)),
                   "updated": sorted(k for k in current if k in old and old[k] != current[k])}
    return {"catalog_hashes": current, "catalog_changes": changes, "previous_revision": previous.get("revision")}


def collect(d, now, previous, forum, scanner=scan, fetch=fb.gh, checked=None, live_forum=False,
            requested_forum=False):
    urls = json.loads(SOURCES.read_bytes())
    observations = dict(previous.get("observations", {}))
    observations.update(checked or {})
    if live_forum:
        for name in ("社区活动", "Space Pro 精华"):
            observations[urls[name]] = {"date": now.date().isoformat(), "verdict": "已复核"}
    with ThreadPoolExecutor(max_workers=5) as pool:
        pages = dict(zip(urls, pool.map(scanner, urls.values())))
    last = dict(previous.get("hashes", {}))
    candidates = list(forum)
    for p in pages.values():
        if p.get("hash"):
            before = last.get(p["url"])
            p["delta"] = "首轮" if not before else "正文有变" if before != p["hash"] else "无变化"
            if p.get("outside_list"):
                old = previous.get("pages", {}).get("中国区大赛", {})
                if old.get("outside_list") == p["outside_list"] and before != p["hash"]:
                    p["delta"] = "仅已提交作品名单变化"
            last[p["url"]] = p["hash"]
        candidates.extend(p.pop("links"))
    links = classify(candidates, d, previous.get("links", {}).get("seen", {}))
    forum_status = ("已读取两个公开版块" if live_forum else
                    "浏览器巡查未完成，不能判定没有新帖" if requested_forum else
                    "仅导入文件" if forum else "本轮未检查论坛列表")
    return {"time": now.isoformat(timespec="seconds"), "revision": d["revision"], "pages": pages,
            **feed_delta(d, previous),
            "hashes": last, "forum_posts": len(forum), "observations": observations, "links": links,
            "forum_status": forum_status, "pending_posts": pending_posts(d, previous, links, checked or {}),
            "queue": review_queue(d, now), "github": inbox(previous.get("github", {}), fetch),
            "notes": "需浏览器核对的来源没有结论。群内线索需授权及公开复核。没有自动发布或回复。"}


def public_status(d, download=c.download):
    for url in (c.RAW, c.API):
        try:
            remote = c.validate(download(url))
            same = c.digest(d) == c.digest(remote)
            return {"status": "线上内容与本地一致" if same else "内容有差异，核对版本及缓存",
                    "revision": remote["revision"], "source": url}
        except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError):
            continue
    return {"status": "未能核实线上版本", "revision": None}


def compare_posts(fresh, previous):
    by_url = dict(previous.get("post_hashes", {}))
    results = {}
    for url, fingerprint in fresh.items():
        if fingerprint is None:
            results[url] = "未读到正文，待核"
        else:
            before = by_url.get(url)
            results[url] = "初次比对" if before is None else "无变化" if before == fingerprint else "正文或入口变化，待核"
            by_url[url] = fingerprint
    return {"post_hashes": by_url, "post_checks": results}


def brief(report, d):
    """Only validated public catalog data and aggregated results go to the review conversation."""
    r = report
    return {"time": r["time"], "revision": r["revision"],
            "pages": {name: p["status"] + " " + p.get("delta", "") for name, p in r["pages"].items()},
            "public_sync": r.get("public_sync"), "post_checks": r.get("post_checks", {}),
            "catalog_changes": r.get("catalog_changes"), "previous_revision": r.get("previous_revision"),
            "forum_status": r.get("forum_status", "未记录论坛采集状态"),
            "hot_topics": r.get("hot_topics"),
            "venue_summary": r.get("venues", {}).get("summary"),
            "form_checks": r.get("form_status", {}).get("checks", {}),
            "changed_forms": r.get("form_status", {}).get("changes", []),
            "github_reference": r.get("github_reference", {}),
            "pending_posts": [url for url in r.get("pending_posts", []) if PUBLIC_POST.fullmatch(url)][:30],
            "forum_posts": r["forum_posts"], "entry_count": len(c.all_events(d)),
            "matched_urls": len(r["links"]["matched"]), "new_or_changed_links": len(r["links"]["changes"]),
            "queue": r["queue"], "observations": r.get("observations", {}), "github": {k: {name: v.get(name) for name in ("status", "total", "changed", "open")}
                                       for k, v in r["github"].items()},
            "events": [{"id": e["id"], "title": e["title"], "state": e["state"], "end": e["end"],
                        "source": e["source"], "review": e.get("review"), "report": e.get("report"),
                        "cutoff_note": e.get("cutoff_note"), "region": e.get("region", "CN"),
                        "entry_links": e.get("entry_links"), "start": e.get("start"),
                        "current": c.period(e, datetime.fromisoformat(r["time"]))} for e in c.all_events(d)],
            "notes": r["notes"]}


def overview(report, data):
    """Render only trusted labels and validated links. Do not copy response text or comments."""
    names = {e["id"]: e["title"] for e in c.all_events(data)}
    status = report.get("public_sync", {})
    checks = report.get("post_checks", {})
    lines = ["# PICO 活动维护台", "",
             f"北京时间 {report['time'].replace('T', ' ')}。本地活动库 {data['revision']}，"
             + status.get("status", "未校验线上版本") + "。",
             "", "[公共清单](https://github.com/" + c.REPO + "/blob/main/ACTIVITIES.md) · "
             + "[反馈入口](" + fb.WEB + ") · [本轮数据](latest.json) · [复核简报](brief.json)", "",
             "## 优先核对", ""]
    changes = report.get("catalog_changes")
    if changes is not None:
        for key, name in (("added", "新增活动"), ("updated", "规则更新"), ("removed", "移除条目")):
            if changes[key]:
                lines.append(f"- {name} · " + "、".join(names.get(k, k) for k in changes[key]))
    for row in report["queue"]:
        lines.append(f"- [{names[row['event']]}]({row['source']})，{row['reason']}")
    if not report["queue"]:
        lines.append("没有命中本轮复核条件的记录。")
    lines += ["", "## 公开来源", "", "| 来源 | 脚本读取 | 正文比对 | 另行核对 |",
              "| --- | --- | --- | --- |"]
    for name, item in report["pages"].items():
        note = report["observations"].get(item["url"])
        obs = note["date"] + " " + note["verdict"] if note else "暂无"
        lines.append(f"| [{name}]({item['url']}) | {item['status']} | {item.get('delta', '未比较')} | {obs} |")
    lines += ["", report.get("forum_status", "未记录论坛采集状态") + "。",
              f"论坛筛选 {report['forum_posts']} 帖。本轮各来源新增或变化链接 {len(report['links']['changes'])} 个。"
              "未知链接只作线索，不代表活动已经开放。", ""]
    for item in report["links"]["changes"]:
        url = item["url"]
        c.trusted(url)
        lines.append(f"- [{urlsplit(url).hostname} 的{item['change']}链接]({url})，"
                     + ("已在库内" if item["known"] else "待人工核实"))
    topics = report.get("hot_topics")
    if topics:
        lines += ["", "## 首页热门话题", "", topics["status"] + "。"]
        if topics["count"] is not None:
            lines.append(f"读取 {topics['read']}/{topics['count']} 个话题。置顶帖比两个版块多覆盖 "
                         f"{topics['extra']} 条候选，是否新活动须核对原帖。")
    if report.get("pending_posts"):
        lines += ["", "## 尚未完成核验的公开帖子", ""]
        for url in report["pending_posts"]:
            if PUBLIC_POST.fullmatch(url):
                lines.append(f"- [核对原帖 {url.rsplit('/', 1)[-1]}]({url})")
    form = report.get("form_status", {})
    if form.get("checks"):
        lines += ["", "## 公开表单", "", "可见按钮不保证提交成功。先核对活动日期与实际资格。", ""]
        for key, state in form["checks"].items():
            info = data["forms"][key]
            delta = "，状态有变" if key in form["changes"] else ""
            lines.append(f"- [{info['title']}]({info['url']})，{state}{delta}")
    if report.get("venues"):
        result = report["venues"]
        summary = result["summary"]
        lines += ["", "## 快闪门店", "", "[官方预约选城页](https://booking.picoxr.com/booking)　"
                  + summary["status"] + f"。读到 {summary['cities']} 城、{summary['stores']} 家门店。"]
        if summary["changes"] is not None:
            lines.append(f"对比上次完整名单，本轮新增 {summary['changes']['added']} 家快闪，"
                         f"未再出现 {summary['changes']['missing']} 家。名单变化需要核实展期。")
        elif summary["cities"] and "已读" in summary["status"]:
            lines.append("本轮首次完整读取，暂不判断增减。")
        for city, shops in result["listings"].items():
            lines.append("- " + city + " · " + "、".join(shops))
    if checks:
        lines += ["", "## 官方活动原帖正文和入口", ""]
        for url, state in checks.items():
            title = "、".join(e["title"] for e in c.all_events(data) if e["source"] == url)
            lines.append(f"- [{title}]({url})，{state}")
    lines += ["", "## 反馈处理", ""]
    for key, label in (("issues", "问题"), ("comments", "留言")):
        item = report["github"][key]
        count = str(item["total"]) if item["total"] is not None else "未知"
        lines.append(f"- {label} · {item['status']}，总数 {count}")
        ref = report.get("github_reference", {}).get(key)
        if ref:
            lines.append(f"  - 北京时间 {ref['time'].replace('T', ' ')} 开始的另一次巡查成功记录 {ref['total']} 条。"
                         "本次查询仍未完成。")
        rows = {entry["url"]: entry for entry in item.get("open", []) + item["changed"]}
        for obj in rows.values():
            lines.append(f"  - [#{obj['number']} {fb.KINDS[obj['kind']]}]({obj['url']}) "
                         + obj["state"] + "，" + obj["next"])
    lines += ["", report["notes"]]
    return "\n".join(lines) + "\n"


def atomic(path, obj):
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def main():
    parser = argparse.ArgumentParser(description="单次巡查公开活动和仓库反馈，只在本机生成待核清单")
    parser.add_argument("--state-dir", type=Path, default=DESK)
    parser.add_argument("--forum-file", action="append", type=Path, default=[])
    parser.add_argument("--github-reference", type=Path, help="仅在独立查询失败时另列最近巡查的反馈数量和时间")
    parser.add_argument("--verified-file", type=Path, help="手工核验记录，仅接受固定格式")
    parser.add_argument("--forum-live", action="store_true", help="本次通过 Ego 只读检查两个公开版块")
    parser.add_argument("--venues-live", action="store_true", help="在同一空间只读核对官方快闪门店名单")
    parser.add_argument("--forms-live", action="store_true", help="只读核对公开表名、字段标签和入口状态")
    parser.add_argument("--space-name", help="当前已由维护者打开的专属任务空间")
    args = parser.parse_args()
    if (args.venues_live or args.forms_live) and not args.forum_live:
        parser.error("--venues-live 或 --forms-live 需要同时指定 --forum-live")
    dest = args.state_dir.expanduser().resolve()
    c.require(dest != ROOT and ROOT not in dest.parents, "请将巡查报告放在仓库以外")
    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = dest / "latest.json"
    prev = json.loads(path.read_bytes()) if path.exists() else {}
    forum = [item for f in args.forum_file for item in import_forum(f)]
    d = c.decode(c.FEED.read_bytes())
    now = datetime.now(c.SH).replace(tzinfo=None)
    known = set(json.loads(SOURCES.read_bytes()).values()) | {
        url for event in c.all_events(d) for url in c.links(d, event).values()}
    known.update(url for url in prev.get("pending_posts", []) if PUBLIC_POST.fullmatch(url))
    checked = checked_sources(args.verified_file, known, now)
    live, fingerprints, venues, forms, topics = False, {}, None, None, None
    if args.forum_live:
        try:
            rows, fingerprints, venues, forms, topics = browser_forum(
                dest, args.space_name, rule_posts(d, now), args.venues_live, args.forms_live)
            forum.extend(rows)
            live = True
        except (OSError, subprocess.SubprocessError, TypeError, KeyError, ValueError):
            print("论坛实时提取未完成，需浏览器复核。其他检查继续。")
    report = collect(d, now, prev, forum, checked=checked, live_forum=live, requested_forum=args.forum_live)
    report.update(compare_posts(fingerprints, prev))
    report["hot_topics"] = topics
    report["venues"] = venue_report(venues, prev, args.venues_live)
    report["form_status"] = form_report(d, forms, prev, args.forms_live)
    report["public_sync"] = public_status(d)
    report["github_reference"] = github_reference(report, args.github_reference)
    atomic(dest / now.strftime("patrol-%Y%m%d-%H%M%S-%f.json"), report)
    atomic(dest / "brief.json", brief(report, d))
    atomic(path, report)
    (dest / "overview.md").write_text(overview(report, d), encoding="utf-8")
    print("北京时间", report["time"], "公共库", d["revision"], "本机报告", path)
    for name, p in report["pages"].items():
        note = report["observations"].get(p["url"])
        print(name, p["status"], p.get("delta", ""), ("另行核对 " + note["date"] + " " + note["verdict"]) if note else "")
    print("论坛导入", len(forum), "已知链接", len(report["links"]["matched"]),
          "新增或变化", len(report["links"]["changes"]), "待复查", len(report["queue"]))
    for kind, r in report["github"].items():
        if r["total"] is None:
            print("GitHub", kind, r["status"], "总数和变化未知")
        else:
            print("GitHub", kind, r["status"], "总数", r["total"], "有变", len(r["changed"]))
        if kind in report["github_reference"]:
            ref = report["github_reference"][kind]
            print("另列成功查询", kind, "参考巡查开始时间", ref["time"], "总数", ref["total"])
    print("线上", report["public_sync"]["status"], report["public_sync"]["revision"])
    print("本轮正文", len(fingerprints), "需复核", sum("待核" in s for s in report["post_checks"].values()))
    if topics:
        print("首页热门话题", topics)
    if args.venues_live:
        print("门店", report["venues"]["summary"])
    if args.forms_live:
        print("公开表单", report["form_status"]["checks"], "变化", report["form_status"]["changes"])
    print(report["notes"])


if __name__ == "__main__":
    main()
