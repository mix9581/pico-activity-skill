"""Public PICO feed. Fetch data only, never code or a user-specific URL."""
import base64
import hashlib
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

SH = timezone(timedelta(hours=8))
BASE = Path(__file__).resolve().parents[1]
FEED = BASE / "data/activities.json"
REPO = "mix9581/pico-activity-skill"
FILE = "skills/productivity/pico-activity/data/activities.json"
RAW = f"https://raw.githubusercontent.com/{REPO}/main/{FILE}"
API = f"https://api.github.com/repos/{REPO}/contents/{FILE}?ref=main"
HOSTS = {"bbs.picoxr.com", "bytedance.larkoffice.com", "developer-cn.picoxr.com",
         "www.picoxr.com", "mall.picoxr.com", "spaceprogram-cn.picoxr.com",
         "pico-space-program.devpost.com", "store-global.picoxr.com", "developer.picoxr.com",
         "community.picoxr.com", "booking.picoxr.com"}
FIELDS = {"uid", "pico_name", "forum_name", "creator", "work_id", "title", "post"}
KINDS = {"general", "checkin", "heart", "unbox", "community", "vibe_play",
         "vibe_creator", "contest", "christmas", "beta", "benefit", "archive"}
PLATFORMS = {"douyin", "bili", "red", "wechat", "wechat_article"}


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(obj):
    return hashlib.sha256(dumps(obj).encode()).hexdigest()[:20]


def require(ok, msg="活动库格式错误，请更新 Skill 或联系维护者"):
    if not ok:
        raise ValueError(msg)


def stamp(value):
    dt = datetime.fromisoformat(value)
    require(dt.isoformat(timespec="minutes") == value and not dt.tzinfo, "时间请用北京时间 YYYY-MM-DDTHH:MM")
    return dt


def day(value):
    d = date.fromisoformat(value)
    require(d.isoformat() == value, "日期请用 YYYY-MM-DD")
    return d


def clean(s):
    return isinstance(s, str) and 0 < len(s.strip()) <= 1500 and not re.search(r"[\x00-\x1f\x7f]", s)


def trusted(url):
    require(clean(url))
    parsed = urlsplit(url)
    require(parsed.scheme == "https" and parsed.netloc in HOSTS and "\\" not in url,
            "活动入口域名不在官方白名单内")


def all_events(d):
    """v1.0 clients continue to read the original domain set and ignore extensions."""
    return d["events"] + d.get("regional_events", [])


def validate(d):
    require(d["schema"] == 1 and d["timezone"] == "Asia/Shanghai")
    checked = day(d["checked"])
    require(type(d["revision"]) is int and d["revision"] >= 1)
    require(set(d["platforms"]) == PLATFORMS and all(map(clean, d["platforms"].values())))
    for key in ("views", "vibe"):
        tiers = d["rules"][key]
        require(tiers[0] == [0, 0] and len(tiers) > 1)
        last = -1
        for n, amount in tiers:
            require(type(n) is int and n > last and type(amount) is int and amount >= 0)
            last = n
    for key in ("communityBase", "monthlyLimit", "unboxBase", "featured", "heart",
                "sgsPerPlatform", "christmasBlock", "christmasRate", "christmasCap"):
        v = d["rules"][key]
        require(type(v) is int and v > 0)
    for name, f in d["forms"].items():
        require(clean(name) and clean(f["title"]))
        trusted(f["url"])
        require(f["url"].startswith("https://bytedance.larkoffice.com/share/base/form/"))
        require(set(f["fields"]) <= FIELDS and set(f["channelLabels"]) <= PLATFORMS)
        require(isinstance(f["manual"], list))
        require(all(map(clean, [*f["manual"], *f["fields"].values(), *f["channelLabels"].values()])))
    ids = set()
    require(isinstance(d["events"], list) and d["events"])
    require(isinstance(d.get("regional_events", []), list))
    for e in all_events(d):
        require(e.get("region", "CN") in ("CN", "international"))
        name = e["id"]
        require(re.fullmatch("[a-z0-9-]{1,50}", name) and name not in ids, "活动 ID 重复或非法")
        ids.add(name)
        require(e["kind"] in KINDS and e["state"] in ("open", "closed", "unverified"))
        require(e["device"] is None or clean(e["device"]))
        require(day(e["checked"]) <= checked)
        if e.get("review"):
            day(e["review"])
        a, b = (stamp(e[k]) if e[k] else None for k in ("start", "end"))
        require(not (a and b) or a < b)
        require(b or e["state"] != "open" or e.get("review"), "无截止日的开放活动需要复核日")
        for k in ("steps", "platforms", "social", "tags"):
            require(isinstance(e.get(k, []), list) and all(map(clean, e.get(k, []))))
        require(e["steps"] and clean(e["title"]) and clean(e["reward"]) and clean(e.get("cutoff_note","-")))
        require(set(e.get("platforms", [])) <= PLATFORMS)
        trusted(e["source"])
        if e.get("topic"):
            trusted(e["topic"])
        for label, url in [*e.get("links", {}).items(), *e.get("entry_links", {}).items()]:
            require(clean(label))
            trusted(url)
        if "form" in e:
            require(e["form"] in d["forms"])
        if e["kind"] == "checkin":
            require(a and b and all(type(e[k]) is int and e[k] > 0 for k in ("days", "minutes")))
        for key in ("min_seconds", "min_images", "limit"):
            if key in e:
                require(type(e[key]) is int and e[key] > 0)
        if "report" in e:
            r = e["report"]
            require(r["mode"] in ("monthly", "after") and 0 < r["days"] <= 365 and type(r["days"]) is int)
            if "form" in r:
                require(r["form"] in d["forms"])
            if r["mode"] == "after":
                require(b and stamp(r["until"]) > b)
            if "availability" in r:
                require(clean(r["availability"]))
    return d


def decode(raw):
    try:
        require(len(raw) < 700000, "活动库过大")
        return validate(json.loads(raw))
    except (KeyError, IndexError, TypeError, AttributeError, OverflowError, ValueError) as exc:
        raise ValueError("活动库校验未通过") from exc


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def download(url):
    require(url in (RAW, API))
    req = Request(url, headers={"User-Agent": "pico-activity-skill/1"})
    with build_opener(NoRedirect).open(req, timeout=6) as response:
        raw = response.read(1024001)
    require(len(raw) <= 1024000)
    if url == API:
        payload = json.loads(raw)
        require(payload.get("encoding") == "base64")
        raw = base64.b64decode(payload["content"])
    return decode(raw)


def load(db, online=True, fetch=None):
    """Prefer newest valid revision. One cache row, separate from personal records."""
    local = decode(FEED.read_bytes())
    src, warning = "随包", ""
    cached = db.execute("SELECT body FROM feed WHERE id=1").fetchone()
    if cached:
        try:
            candidate = decode(cached[0])
            if candidate["revision"] >= local["revision"]:
                local, src = candidate, "缓存"
        except ValueError:
            warning = "本地缓存损坏，已跳过。"
    if online:
        for url in (RAW, API):
            try:
                d = validate((fetch or download)(url))
                require(d["revision"] >= local["revision"], "拒绝降版")
                require(d["revision"] > local["revision"] or digest(d) == digest(local), "同版本内容冲突")
                with db:
                    db.execute("INSERT INTO feed VALUES (1,?,?) ON CONFLICT(id) DO UPDATE "
                               "SET revision=excluded.revision, body=excluded.body WHERE excluded.revision>=feed.revision",
                               (d["revision"], dumps(d)))
                return d, {"source": "GitHub" if url == RAW else "GitHub API", "warning": ""}
            except (URLError, OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
                continue
        warning += "在线同步失败或版本校验不通过，按本地快照提示，办理前重新核对原帖。"
    return local, {"source": src, "warning": warning}


def period(e, now):
    if e["state"] == "unverified":
        return "待核实"
    if e["state"] == "closed" or (e["end"] and now >= stamp(e["end"])):
        return "已截止"
    if e.get("review") and now.date() >= day(e["review"]):
        return "待复核"
    if e["start"] and now < stamp(e["start"]):
        return "未开始"
    return "进行中"


def lastday(end):
    return (stamp(end) - timedelta(seconds=1)).date()


def deadline(end):
    if not end:
        return "未公布截止时间"
    if end.endswith("T00:00"):
        return str(lastday(end)) + " 当天结束"
    return end.replace("T", " ") + " 前"


def links(d, e):
    out = {"原文": e["source"], **e.get("links", {}), **e.get("entry_links", {})}
    if e.get("topic"):
        out["论坛话题"] = e["topic"]
    if e.get("form"):
        out["报名/投稿"] = d["forms"][e["form"]]["url"]
    if e.get("report", {}).get("form"):
        out["数据回传"] = d["forms"][e["report"]["form"]]["url"]
    return out


def details(d, e, now):
    lines = [f"{e['title']} [{e['id']}]  {period(e, now)}  ·  {deadline(e['end'])}",
             "适用 " + (e["device"] or "以原帖资格为准") + "  ·  核验 " + e["checked"]]
    if e.get("region") == "international":
        lines.append("海外渠道，先核对居住地、账号区域和领奖资格。")
    if e["start"]:
        lines.append("开始 " + e["start"].replace("T", " "))
    if e.get("cutoff_note"):
        lines.append(e["cutoff_note"])
    if e.get("platforms"):
        lines.append("外部平台 " + " / ".join(d["platforms"][p] for p in e["platforms"]))
    for k, label in (("tags", "论坛话题"), ("social", "社媒话题")):
        if e.get(k):
            lines.append(label + " " + " ".join("#" + t + "#" for t in e[k]))
    lines += [f"{i}. {s}" for i, s in enumerate(e["steps"], 1)]
    lines.append("奖励 " + e["reward"])
    if e.get("report", {}).get("availability"):
        lines.append("回传 " + e["report"]["availability"])
    lines.extend(f"{label} {url}" for label, url in links(d, e).items())
    return lines
