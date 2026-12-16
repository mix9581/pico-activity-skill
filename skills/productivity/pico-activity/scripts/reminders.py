"""Idempotent notification planner with acknowledgement after delivery."""
import json
from datetime import timedelta

from catalog import day, deadline, details, digest, dumps, lastday, links, period, require, stamp
from records import ACTIVE, due, works, profile
from rewards import estimate


def bucket(end, now):
    days = (lastday(end) - now.date()).days
    if days < 0:
        return None
    if days == 0:
        return "今天截止"
    if days == 1:
        return "明天截止"
    if days <= 7:
        return "七天内截止"
    return None


def checkin(e, w, now):
    dates = w.get("days", [])
    left = max(0, e["days"] - len(dates))
    done = now.date().isoformat() in dates
    last = lastday(e["end"])
    latest = last - timedelta(days=max(0, left - 1))
    enough = (now.date() + timedelta(days=int(done))) <= latest
    if not left:
        label = "已满足打卡天数，留意公示和站内信"
    elif not enough:
        label = "剩余天数不足，请核实历史有效打卡"
    elif done:
        label = f"今天已完成，还差 {left} 天"
    else:
        label = f"还差 {left} 天，最晚 {latest} 开始或继续。当天累计 {e['minutes']} 分钟并发帖"
    return {"remaining": left, "latest_start": latest.isoformat() if left and enough else None,
            "done_today": done, "possible": enough or not left, "text": label}


def signature(d, e):
    # Dates of source review alone do not warrant a push.
    body = {k: v for k, v in e.items() if k != "checked"}
    forms = [d["forms"][x] for x in (e.get("form"), e.get("report", {}).get("form")) if x]
    keys = {"community": ["views", "communityBase", "monthlyLimit"], "unbox": ["views", "unboxBase", "featured"],
            "vibe_play": ["views", "vibe"], "vibe_creator": ["sgsPerPlatform"], "heart": ["heart"],
            "christmas": ["christmasBlock", "christmasRate", "christmasCap"]}.get(e["kind"], [])
    return digest([body, forms, {k: d["rules"][k] for k in keys}])


def plan(d, p, records, now, seen):
    notices, tokens = [], []
    today = now.date().isoformat()

    def collect(e, key, items, body, extra=None):
        fresh = [(t, label) for t, label in items if t not in seen]
        if not fresh:
            return
        tokens.extend(t for t, _ in fresh)
        notices.append({"event": e["id"], "key": key,
                        "reasons": list(dict.fromkeys(label for _, label in fresh)),
                        "lines": body, **(extra or {})})

    for e in d["events"]:
        eid, status = e["id"], period(e, now)
        recs = {k: w for (event, k), w in records.items() if event == eid}
        current = {k: w for k, w in recs.items() if w["stage"] != "skipped"}
        if recs and not current:
            continue
        if status == "待核实":
            continue
        if e.get("device") and p.get("device") and not recs:
            if p["device"].lower().replace(" ", "") != e["device"].lower().replace(" ", ""):
                continue
        joined = any(w["stage"] in ACTIVE for w in current.values())
        sig = signature(d, e)
        token = f"rule:{eid}:{sig}"
        known = any(t.startswith(f"rule:{eid}:") for t in seen)
        enrollment = []
        text = details(d, e, now)
        if status in ("进行中", "未开始"):
            if token not in seen and (not joined or known or any(w["stage"] != "paid" for w in current.values())):
                enrollment.append((token, "规则更新" if known else "已参与，核对后续" if joined else
                                   "新活动" if status == "进行中" else "即将开始"))
            if status == "进行中" and not joined:
                # A preview before opening does not consume the actual start notice.
                enrollment.append((f"start:{eid}:{e['start']}", "已开放" if known else "新活动"))
                if e["end"]:
                    reason = bucket(e["end"], now)
                    if reason:
                        enrollment.append((f"end:{eid}:{e['end']}:{reason}", reason))
            if status == "进行中" and e["kind"] == "checkin":
                state = checkin(e, next(iter(current.values()), {}), now)
                text.insert(1, state["text"])
                if not state["possible"]:
                    enrollment = [(f"miss:{eid}:{e['end']}", "核对打卡天数")]
                elif not state["remaining"]:
                    enrollment = [(f"met:{eid}:{e['end']}", "达标")]
                elif not state["done_today"]:
                    urgent = state["latest_start"] == today
                    enrollment.append((f"day:{eid}:{today}", "最晚今天开始或继续" if urgent else "今日打卡"))
        elif known and (status == "待复核" or e["state"] == "closed"):
            enrollment.append((f"paused:{eid}:{sig}", "规则待复核" if status == "待复核" else "暂停或结束"))
        if enrollment:
            collect(e, None, enrollment, text)
        for key, w in current.items():
            stage = w["stage"]
            if stage == "paid":
                continue
            prefix = f"{eid}:{key}"
            todo, lines = [], [f"{e['title']} · {key}"]
            if stage == "published" and status == "进行中" and e.get("form"):
                todo.append((f"publish:{prefix}:{today}", "已发布待补表"))
                lines.append(f"核对链接后可协助预填。{deadline(e['end'])}。")
                lines.append(links(d, e)["报名/投稿"])
            if stage == "submitted" and e.get("report"):
                r = e["report"]
                raw = w.get("channels", {})
                pending = {k: c for k, c in raw.items() if not c.get("reported")}
                if not raw:
                    todo.append((f"data:{prefix}", "请补发布平台和时间"))
                for name, c in pending.items():
                    a, b = due(e, w, c)
                    label = d["platforms"][name]
                    if not a:
                        todo.append((f"date:{prefix}:{name}", "请补发布时间"))
                        lines.append(label + "需要发布时间，才能计算回传期")
                        continue
                    token_base = f"proof:{prefix}:{name}:{a}:{b}"
                    end = b.isoformat(timespec="minutes")
                    if a >= b:
                        todo.append((token_base + ":conflict", "满期时间与截止时间冲突"))
                        lines.append(f"{label} 满期时已到截止点，请尽快向官方核实")
                    elif now >= b:
                        todo.append((token_base + ":late", "回传期已过，核实记录"))
                        lines.append(f"{label} 记录中没有成功回传凭证")
                    else:
                        if now >= a:
                            todo.append((token_base + ":open", "已到截图回传期"))
                        when = bucket(end, now)
                        if when:
                            todo.append((token_base + ":" + when, "回传" + when))
                        if (a.date() - now.date()).days == 1 and now < a:
                            todo.append((token_base + ":eve", "明天核对截图"))
                        lines.append(f"{label} 预计 {a:%Y-%m-%d %H:%M} 起可回传，{deadline(end)}。")
                if pending:
                    # A proof form can be announced after enrollment closes.
                    report_form = d["forms"].get(r.get("form"))
                    if report_form and any(
                        (due(e, w, c)[1] or now) > now for c in pending.values()
                    ):
                        form_key = f"feedback:{prefix}:{digest([report_form, r])}"
                        todo.append((form_key, "核对回传入口与开放时间"))
                    lines.append(r.get("availability", "核对回传问卷是否开放"))
                    lines.append(links(d, e).get("数据回传", "等官方回传公告，原帖 " + e["source"]))
            if stage == "awarded":
                if w.get("claim_by"):
                    left = (day(w["claim_by"]) - now.date()).days
                    reason = ("核实是否逾期" if left < 0 else "今天前办理" if left == 0 else
                              "明天到期" if left == 1 else "七天内到期" if left <= 7 else "待领取")
                    todo.append((f"claim:{prefix}:{w['claim_by']}:{reason}", "领奖" + reason))
                    lines.append("按实际获奖通知办理。领奖期限 " + w["claim_by"])
                else:
                    todo.append((f"claim:{prefix}", "获奖待领，请核对领奖期限"))
            if stage in ("published", "submitted", "reported", "awarded"):
                est = estimate(d, e, key, w, records)
                lines.append(est["text"])
                if stage in ("published", "submitted") and e["kind"] in ("community", "vibe_play", "unbox", "christmas", "vibe_creator"):
                    # Deliver changes to estimates, including thresholds, once per new snapshot.
                    metrics = [e["kind"], est.get("cash"), est.get("sgs"), est.get("entry_fund"),
                               est.get("group_card"), w.get("entry_views"), w.get("featured"),
                               {n: c.get("views") for n, c in w.get("channels", {}).items()}]
                    todo.append((f"estimate:{prefix}:{digest(metrics)}", "奖励估算更新"))
                elif stage in ("submitted", "reported") and e["kind"] != "checkin":
                    todo.append((f"track:{prefix}:{stage}", "已登记，留意结果"))
                if stage in ("reported", "awarded") or not e.get("report"):
                    lines.append(e["source"])
            collect(e, key, todo, lines)
    urgent = ("今天", "明天", "最晚", "冲突", "已到截图")
    notices.sort(key=lambda x: 0 if any(k in " ".join(x["reasons"]) for k in urgent)
                 else 1 if x["key"] is not None or "七天" in " ".join(x["reasons"]) else 2)
    return notices, list(dict.fromkeys(tokens))


def daily(db, d, now, mark=False):
    with db:
        db.execute("BEGIN IMMEDIATE")
        seen = {x[0] for x in db.execute("SELECT token FROM sent")}
        notices, tokens = plan(d, profile(db), works(db), now, seen)
        ticket = digest(tokens) if tokens else None
        if tokens:
            if mark:
                db.executemany("INSERT OR IGNORE INTO sent VALUES (?)", ((t,) for t in tokens))
            else:
                db.execute("INSERT OR REPLACE INTO pending VALUES (?,?)", (ticket, dumps(tokens)))
                db.execute("DELETE FROM pending WHERE rowid NOT IN (SELECT rowid FROM pending ORDER BY rowid DESC LIMIT 30)")
    return {"notices": notices, "ticket": ticket if not mark else None, "marked": bool(mark and tokens)}


def ack(db, ticket):
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT tokens FROM pending WHERE ticket=?", (ticket,)).fetchone()
        require(row, "批次不存在或已确认")
        tokens = json.loads(row[0])
        db.executemany("INSERT OR IGNORE INTO sent VALUES (?)", ((t,) for t in tokens))
        db.execute("DELETE FROM pending WHERE ticket=?", (ticket,))
    return {"acknowledged": len(tokens)}
