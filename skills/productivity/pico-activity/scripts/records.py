"""Local-only profile and participation ledger, backed by the user's SQLite."""
import os
import re
import sqlite3
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

from catalog import BASE, PLATFORMS, clean, day, dumps, lastday, require, stamp
import json

DEFAULT_HOME = Path.home() / ".pico-activity"
PROFILE = ("uid", "pico_name", "forum_name", "device", "creator", "platforms", "accounts")
STAGES = ("draft", "published", "submitted", "reported", "awarded", "paid", "skipped")
ACTIVE = STAGES[2:6]
STAGE_NAMES = dict(zip(STAGES, ("准备中", "已发布待登记", "已参加", "已回传", "获奖待领取", "已到账", "已跳过")))
DOMAINS = {"douyin": ("douyin.com", "iesdouyin.com"), "bili": ("bilibili.com", "b23.tv"),
           "red": ("xiaohongshu.com", "xhslink.com"), "wechat": ("weixin.qq.com", "weixin.qq.com.cn"),
           "wechat_article": ("mp.weixin.qq.com",)}
FIELDS = {"title", "post", "work_id", "channels", "stage", "days", "seconds", "images",
          "featured", "submitted_on", "proof_ready", "claim_by", "received", "evidence", "entry_views"}
CHANNEL = {"url", "published", "views", "observed", "proof", "reported"}


def connect(directory):
    directory = Path(directory).expanduser().resolve()
    require(BASE != directory and BASE not in directory.parents, "档案必须保存在 Skill 目录外")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / "private.sqlite3"
    require(not path.is_symlink(), "请使用本机独立的档案路径")
    db = sqlite3.connect(str(path), timeout=10)
    if os.name != "nt":
        path.chmod(0o600)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS feed(id INTEGER PRIMARY KEY,revision INTEGER,body TEXT);
        CREATE TABLE IF NOT EXISTS profile(id INTEGER PRIMARY KEY,body TEXT);
        CREATE TABLE IF NOT EXISTS onboarding(id INTEGER PRIMARY KEY,body TEXT);
        CREATE TABLE IF NOT EXISTS feedback(code TEXT PRIMARY KEY,body TEXT,state TEXT,created TEXT);
        CREATE TABLE IF NOT EXISTS work(event TEXT,code TEXT,body TEXT,PRIMARY KEY(event,code));
        CREATE TABLE IF NOT EXISTS sent(token TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS pending(ticket TEXT PRIMARY KEY,tokens TEXT);
    """)
    return db


def profile(db):
    row = db.execute("SELECT body FROM profile WHERE id=1").fetchone()
    return json.loads(row[0]) if row else {}


def mask(s):
    return ("*" * 3 + s[-2:]) if len(s) >= 5 else "***"


def display_profile(p):
    out = {}
    for key, val in p.items():
        if key in ("platforms", "device"):
            out[key] = val
        elif key == "accounts":
            out[key] = {k: mask(v) for k, v in val.items()}
        else:
            out[key] = mask(val)
    return {"saved": out, "missing": [k for k in PROFILE[:6] if not p.get(k)]}


def update_profile(db, patch):
    require(type(patch) is dict and patch and set(patch) <= set(PROFILE),
            "只接受 UID、昵称、设备、创作者、平台和公开账号资料")
    with db:
        db.execute("BEGIN IMMEDIATE")
        p = profile(db)
        for key, val in patch.items():
            if val is None:
                p.pop(key, None)
                continue
            if key == "platforms":
                require(type(val) is list and len(val) == len(set(val)) and set(val) <= PLATFORMS,
                        "常用平台列表无效")
            elif key == "accounts":
                require(type(val) is dict and set(val) <= PLATFORMS and all(map(clean, val.values())),
                        "账号请写平台和公开昵称，不要提供凭据")
            else:
                require(clean(val) and len(val) <= 120, "档案字段不能为空或过长")
                if key == "uid":
                    require(re.fullmatch(r"[0-9]{1,30}", val), "UID 应是数字字符串，保留前导零")
            p[key] = val
        db.execute("INSERT OR REPLACE INTO profile VALUES (1,?)", (dumps(p),))
    return display_profile(p)


def works(db):
    return {(event, key): json.loads(raw) for event, key, raw in db.execute(
        "SELECT event,code,body FROM work ORDER BY rowid")}


def work_key(key):
    require(re.fullmatch(r"[A-Za-z0-9_-]{1,48}", key), "记录代号限字母、数字、下划线、短横线，勿含个人信息")
    return key


def public_url(value, domains):
    require(clean(value) and not re.search(r"[\s\\]", value), "请使用完整作品链接")
    u = urlsplit(value)
    require(u.scheme == "https" and u.netloc == u.hostname and u.path not in ("", "/")
            and any(u.hostname == host or u.hostname.endswith("." + host) for host in domains),
            "作品链接需使用对应平台的 HTTPS 地址，其他分享格式请手动核验")


def item_links(w):
    urls = [w.get("post")] + [x.get("url") for x in w.get("channels", {}).values()]
    return {urlsplit(v).netloc + urlsplit(v).path.rstrip("/") for v in urls if v}


def due(e, w, c):
    r = e["report"]
    start = c.get("published")
    if r["mode"] == "after":
        return (stamp(start) + timedelta(days=r["days"]) if start else None, stamp(r["until"]))
    base = w.get("submitted_on", "") or (start or "")[:10]
    if not base:
        return None, None
    first = (day(base).replace(day=28) + timedelta(days=4)).replace(day=1)
    begin = stamp(first.isoformat() + "T00:00")
    return begin, begin + timedelta(days=r["days"])


def validate_work(e, w, now):
    require(w["stage"] in STAGES, "进度值无效")
    for k in ("title", "work_id"):
        if k in w:
            require(clean(w[k]) and len(w[k]) <= 250, "作品名或作品 ID 无效")
    if "post" in w:
        public_url(w["post"], ("bbs.picoxr.com",))
        require(re.fullmatch(r"/post/\d+/?", urlsplit(w["post"]).path), "请使用 PICO 论坛帖子详情链接")
    for k in ("seconds", "images", "entry_views"):
        if k in w:
            require(type(w[k]) is int and 0 <= w[k] <= 10**12, "数量必须是非负整数")
    for k in ("featured", "proof_ready"):
        if k in w:
            require(type(w[k]) is bool, "加精和凭证状态需用布尔值")
    if "claim_by" in w:
        day(w["claim_by"])
    if "received" in w:
        require(w["stage"] == "paid" and clean(w["received"]) and len(w["received"]) <= 60,
                "到账请只记录奖品或金额")
    if "submitted_on" in w:
        require(day(w["submitted_on"]) <= now.date(), "提交日期不得在未来")
    if "days" in w:
        days = w["days"]
        require(e["kind"] == "checkin" and type(days) is list and len(days) == len(set(days)),
                "仅打卡活动接受互不重复的日期")
        require(all(stamp(e["start"]).date() <= day(d) <= min(now.date(), lastday(e["end"])) for d in days),
                "请填写已完成且在活动期内的有效打卡日期")
        require(now >= stamp(e["start"]) or not days, "还未到打卡开始时间")
        w["days"] = sorted(days)
    for name, c in w.get("channels", {}).items():
        require(name in e.get("platforms", []) and type(c) is dict and set(c) <= CHANNEL, "不适用的平台或字段")
        if "url" in c:
            public_url(c["url"], DOMAINS[name])
        if "views" in c:
            require(type(c["views"]) is int and 0 <= c["views"] <= 10**12,
                    "播放量必须是已知的非负整数")
        for key in ("published", "observed"):
            if key in c:
                require(stamp(c[key]) <= now, "发布时间或观察时间不能在未来")
        if "published" in c and "observed" in c:
            require(c["published"] <= c["observed"], "观测早于发布")
        for k in ("proof", "reported"):
            if k in c:
                require(type(c[k]) is bool, "回传状态应为布尔值")


def put(db, e, key, patch, now):
    """Merge a patch. Nothing here posts, uploads or contacts third parties."""
    require(type(patch) is dict and patch and set(patch) <= FIELDS, "未知记录字段，请查看操作说明")
    ident = (e["id"], work_key(key))
    with db:
        db.execute("BEGIN IMMEDIATE")
        allwork = works(db)
        old = allwork.get(ident, {"stage": "draft"})
        w = {**old, **{k: v for k, v in patch.items() if k not in ("channels", "evidence")}}
        for k in list(w):
            if w[k] is None and k != "stage":
                w.pop(k)
        require(type(patch.get("channels", {})) is dict, "请按平台写入作品数据")
        channels = dict(old.get("channels", {}))
        for name, c in patch.get("channels", {}).items():
            if c is None:
                channels.pop(name, None)
                continue
            require(type(c) is dict, "平台记录需为对象")
            if c.get("reported") and not channels.get(name, {}).get("reported"):
                require(patch.get("evidence") in ("user", "receipt"), "需先核实该平台已成功回传")
            x = {**channels.get(name, {}), **c}
            if "views" in c and "observed" not in c:
                x["observed"] = now.isoformat(timespec="minutes") if c["views"] is not None else None
            channels[name] = {k: v for k, v in x.items() if v is not None}
        w["channels"] = channels
        stage = w["stage"]
        if old["stage"] in ACTIVE:
            require(stage in ACTIVE and ACTIVE.index(stage) >= ACTIVE.index(old["stage"]),
                    "已确认的记录不能降级。更正错误请先核实原始凭证")
        if stage != old["stage"] and stage in ACTIVE:
            require(patch.get("evidence") in ("user", "receipt"), "需要用户明确告知已完成，或看到官方成功凭证")
            if stage in ("submitted", "reported"):
                w.setdefault("submitted_on", now.date().isoformat())
            if stage == "reported":
                require("report" in e, "该活动没有独立回传步骤")
        if stage == "paid":
            require(w.get("received"), "请记录实际到账金额或奖品")
        validate_work(e, w, now)
        if stage != "skipped":
            others = [(i, x) for i, x in allwork.items() if i != ident and x["stage"] != "skipped"]
            same = [x for i, x in others if i[0] == e["id"]]
            require(not e.get("limit") or len(same) < e["limit"], "已存在限次活动记录，请更新原代号")
            require(e["kind"] != "checkin" or not same, "请合并到同一打卡记录")
            if w.get("work_id"):
                require(not any(x.get("work_id") == w["work_id"] for x in same), "同作品请合并平台，不重复建档")
            require(not any(item_links(w) & item_links(x) for _, x in others),
                    "此帖子或作品已登记，请核对重投限制并使用原记录")
        db.execute("INSERT OR REPLACE INTO work VALUES (?,?,?)", (*ident, dumps(w)))
    return w


def erase(db, which, code=None):
    with db:
        if which == "profile":
            db.execute("DELETE FROM profile")
            row = db.execute("SELECT body FROM onboarding WHERE id=1").fetchone()
            if row:
                cfg = json.loads(row[0])
                cfg.pop("profile_step", None)
                db.execute("UPDATE onboarding SET body=? WHERE id=1", (dumps(cfg),))
            db.execute("DELETE FROM feedback WHERE state='draft'")
        elif which == "all":
            for t in ("profile", "work", "pending", "sent", "feed", "onboarding", "feedback"):
                db.execute(f"DELETE FROM {t}")
        else:
            require(code and db.execute("DELETE FROM work WHERE event=? AND code=?", (which, code)).rowcount,
                    "找不到这条本地记录")
    db.execute("VACUUM")
