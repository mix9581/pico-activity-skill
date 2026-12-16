#!/usr/bin/env python3
"""PICO 活动助手. Python 3.9+, standard library only."""
import argparse
import json
import sqlite3
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path

from catalog import all_events, SH, deadline, details, load, period, require, stamp
from forms import preview
from records import DEFAULT_HOME, STAGE_NAMES, connect, display_profile, erase, profile, put, update_profile, works
from reminders import ack, checkin, daily
from rewards import estimate

import onboarding
import feedback
from reminders import notification

VERSION = "1.1.0"


def parser():
    p = argparse.ArgumentParser(description="PICO 活动助手 · 北京时间 · 个人数据保存在本机")
    p.add_argument("--version", action="version", version=VERSION)
    p.add_argument("--home", type=Path, default=DEFAULT_HOME, help="选择本机私有数据目录")
    p.add_argument("--at", help="仅独立演练目录可用，北京时间 YYYY-MM-DD 或 YYYY-MM-DDTHH:MM")
    p.add_argument("--offline", action="store_true", help="只使用已校验缓存和随包数据")
    p.add_argument("--json", action="store_true", help="结构化输出")
    apps = p.add_subparsers(dest="cmd", required=True)
    apps.add_parser("welcome", help="首次引导、已选择提醒和核验状态")
    apps.add_parser("setup", help="从标准输入接收用户明确同意的建档或提醒设置")
    apps.add_parser("handoff", help="把同一用户的定时要求交给有权限的客户端")
    apps.add_parser("bind", help="只登记从客户端实际查询到的回执")
    notify = apps.add_parser("notify", help="生成需要投递的私人提醒，送达后再 ack")
    notify.add_argument("--request", help="宿主任务校验偏好版本，旧任务静默")
    notify.add_argument("--trial", action="store_true", help="用户需要立即试收一次时使用")
    fb = apps.add_parser("feedback", help="先查重、生成匿名草稿，逐次授权后才可提交")
    modes = fb.add_subparsers(dest="mode", required=True)
    modes.add_parser("prepare")
    modes.add_parser("discard").add_argument("draft")
    send = modes.add_parser("send")
    send.add_argument("draft")
    send.add_argument("--confirm-public", required=True)
    apps.add_parser("sync", help="从 GitHub 校验并更新公共活动库")
    listing = apps.add_parser("list", help="活动清单和最晚开打日期")
    listing.add_argument("--international", action="store_true", help="包含海外项目，自行核对地区资格")
    listing.add_argument("--all", action="store_true", help="含待核实、结束和暂停条目")
    apps.add_parser("show", help="查看规则、入口和奖励").add_argument("event")
    apps.add_parser("profile", help="脱敏查看档案及缺项")
    apps.add_parser("save", help="从标准输入读取个人资料 JSON")
    for name in ("put", "preview"):
        sub = apps.add_parser(name, help="标准输入合并作品记录" if name == "put" else "生成表单草稿，不外发")
        sub.add_argument("event")
        sub.add_argument("key", help="本地记录代号")
        if name == "preview":
            sub.add_argument("--report", action="store_true", help="准备数据回传表")
            sub.add_argument("--reveal", action="store_true", help="仅用户同意后在私密环境使用，显示对应表单所需的原值")
    sources = apps.add_parser("sources", help="查看一条记录的公开作品地址、播放量和采集时间")
    sources.add_argument("event")
    sources.add_argument("key")
    sources.add_argument("--reveal", action="store_true", help="本人授权后显示该条记录的作品链接")
    apps.add_parser("summary", help="跟踪进度、奖励档位和差额")
    check = apps.add_parser("daily", help="同步后产生新活动、到期及奖励提醒")
    check.add_argument("--mark", action="store_true", help="本次运行直接标为已展示，谨慎用于可靠的本机展示")
    check.add_argument("--digest", action="store_true", help="另附未结算作品的估算，即使没有档位变化")
    apps.add_parser("ack", help="确认提醒已送达").add_argument("ticket")
    forget = apps.add_parser("forget", help="本人明确要求后才删除本地档案或记录")
    forget.add_argument("which", help="profile、all 或活动 ID")
    forget.add_argument("key", nargs="?")
    forget.add_argument("--confirm", action="store_true", required=True)
    apps.add_parser("demo", help="在临时目录完成离线模拟，不访问本人资料")
    return p


def now_at(args):
    if not args.at:
        return datetime.now(SH).replace(tzinfo=None, microsecond=0)
    require(args.home.expanduser().resolve() != DEFAULT_HOME.resolve(), "演练时间须配合独立 --home")
    return stamp(args.at + ("T12:00" if len(args.at) == 10 else ""))


def read_input():
    raw = sys.stdin.buffer.read(65537)
    require(0 < len(raw) <= 65536, "从标准输入提供不超过 64 KB 的 UTF-8 JSON 对象")
    return json.loads(raw.decode("utf-8-sig"))


def dispatch(db, args, now):
    cmd = args.cmd
    if cmd == "feedback":
        if args.mode == "discard":
            return feedback.discard(db, args.draft)
        require(not args.offline and not args.at, "离线或演练模式不连接 GitHub 反馈接口")
        if args.mode == "send":
            return feedback.submit(db, args.draft, args.confirm_public, now)
        return feedback.prepare(db, load(db, online=False)[0], read_input(), now, VERSION)
    if cmd == "welcome":
        return onboarding.inspect(db, now)
    if cmd == "setup":
        return onboarding.configure(db, read_input(), now)
    if cmd == "handoff":
        return onboarding.handoff(db, now, args.home)
    if cmd == "bind":
        require(not args.at, "演练时间下不能核验真实调度")
        return onboarding.register(db, read_input(), now)
    if cmd == "profile":
        return display_profile(profile(db))
    if cmd == "save":
        return update_profile(db, read_input())
    if cmd == "ack":
        return ack(db, args.ticket, now)
    if cmd == "forget":
        had_host = args.which == "all" and onboarding.state(db).get("binding", {}).get("status") in ("active", "paused")
        erase(db, args.which, args.key)
        return {"notice": "已清除指定本地记录。官方平台数据不受影响。" +
                ("请在原宿主核对并移除定时任务，删除本地数据不会删除外部任务。" if had_host else "")}
    d, meta = load(db, online=not args.offline and cmd in ("sync", "list", "show", "daily", "preview", "notify"))
    meta.update(revision=d["revision"], checked=d["checked"], time=now.isoformat(timespec="minutes"))
    events = {e["id"]: e for e in all_events(d)}
    if hasattr(args, "event"):
        require(args.event in events, "没有此活动，请先用 list --all 查看 ID")
        e = events[args.event]
    if cmd == "sync":
        return {"meta": meta, "count": len(events), "synced": meta["source"].startswith("GitHub")}
    if cmd == "notify":
        return {"meta": meta, **notification(db, d, now, trial=args.trial, warning=meta["warning"], request=args.request)}
    if cmd == "daily":
        result = daily(db, d, now, args.mark)
        if args.digest:
            records = works(db)
            result["digest"] = [estimate(d, events[i], k, w, records)
                                for (i, k), w in records.items()
                                if i in events and w["stage"] not in ("paid", "skipped", "draft")]
        return {"meta": meta, **result}
    records = works(db)
    if cmd == "list":
        p, rows = profile(db), []
        for item in all_events(d):
            if item.get("region") == "international" and not (args.all or args.international):
                continue
            state = period(item, now)
            if not args.all and state not in ("进行中", "未开始"):
                continue
            row = {"event": item["id"], "title": item["title"], "state": state,
                   "deadline": deadline(item["end"]), "source": item["source"], "device": item["device"]}
            if item.get("device") and p.get("device"):
                row["device_check"] = item["device"].lower().replace(" ", "") == p["device"].lower().replace(" ", "")
            if item.get("platforms") and p.get("platforms"):
                row["preferred"] = [d["platforms"][x] for x in p["platforms"] if x in item["platforms"]]
            if item["kind"] == "checkin" and state == "进行中":
                w = next((x for (event, _), x in records.items() if event == item["id"] and x["stage"] != "skipped"), {})
                row["checkin"] = checkin(item, w, now)
            rows.append(row)
        return {"meta": meta, "events": rows}
    if cmd == "show":
        lines = details(d, e, now)
        if e["kind"] in ("unbox", "community", "vibe_play"):
            lines.append("单平台播放量及金额（元） " + " / ".join(f"{n:,} → {v:,}" for n, v in d["rules"]["views"][1:]))
        if e.get("form"):
            form = d["forms"][e["form"]]
            lines.append("表单核对 " + "、".join([*form["fields"].values(), *form["manual"]]))
        return {"meta": meta, "event": e["id"], "lines": lines}
    if cmd == "put":
        w = put(db, e, args.key, read_input(), now)
        return {"record": e["id"] + "/" + args.key, "stage": STAGE_NAMES[w["stage"]],
                "notice": "本地记录已更新。未代为发布、报名或提交。"}
    if cmd == "sources":
        w = records.get((args.event, args.key))
        require(w, "找不到记录，请先用 summary 查看代号")
        rows = {}
        for code, channel in w.get("channels", {}).items():
            rows[code] = {k: channel[k] for k in ("views", "published", "observed", "proof", "reported") if k in channel}
            rows[code]["platform"] = d["platforms"][code]
            if channel.get("url"):
                rows[code]["url"] = channel["url"] if args.reveal else "***"
        return {"event": args.event, "key": args.key, "stage": STAGE_NAMES[w["stage"]],
                "masked": not args.reveal, "channels": rows,
                "notice": "本机上次记录，未自动访问平台。只在用户授权的范围内核对播放量。"}
    if cmd == "preview":
        w = records.get((args.event, args.key), {"stage": "draft"})
        return {"meta": meta, **preview(d, e, w, profile(db), now, args.report, args.reveal)}
    if cmd == "summary":
        rows = [estimate(d, events[i], k, w, records) if i in events else
                {"event": i, "key": k, "stage": STAGE_NAMES[w["stage"]], "text": "活动已移出当前库，保留原有记录"}
                for (i, k), w in records.items()]
        return {"meta": meta, "records": rows}
    raise ValueError("未知命令")


def render(result):
    meta = result.get("meta")
    if meta:
        print(f"北京时间 {meta['time']}  ·  {meta['source']} {meta['revision']}  ·  核验 {meta['checked']}")
        if meta["warning"]:
            print("提示 " + meta["warning"])
    if "step" in result and "schedule_status" in result:
        print("PICO 活动助手 · 本机档案")
        if result["profile"]["saved"]:
            print("已保存", json.dumps(result["profile"]["saved"], ensure_ascii=False))
        if result["prompt"]:
            print(result["prompt"])
        if result["step"] == "time":
            print("可选", " / ".join(result["time_choices"]))
        pref = result.get("preference") or {}
        print("定时状态", result["schedule_status"], pref.get("time", ""), result["timezone"])
        if result["next_run"]:
            print("下次运行", result["next_run"])
        if result["last_delivery"]:
            print("最近一次记录送达", result["last_delivery"]["at"])
    elif "message" in result:
        print(result["message"] or result["reason"])
        if result.get("ticket"):
            print("送达后确认  ack " + result["ticket"])
    elif "events" in result:
        for item in result["events"]:
            print(f"[{item['event']}] {item['title']}  ·  {item['state']}  ·  {item['deadline']}")
            if item.get("device_check") is False:
                print("  请核对机型")
            if "preferred" in item:
                print("  匹配常用平台 " + ("、".join(item["preferred"]) or "无"))
            if "checkin" in item:
                print("  " + item["checkin"]["text"])
        if not result["events"]:
            print("当前没有已核实的可参与活动。可用 list --all 复查待核实及历史条目。")
    elif "lines" in result:
        print(*result["lines"], sep="\n")
    elif "notices" in result:
        if not result["notices"]:
            print("没有新增提醒")
        for n in result["notices"]:
            print("\n【" + " / ".join(n["reasons"]) + "】")
            print(*n["lines"], sep="\n")
        for r in result.get("digest", []):
            print(f"{r['event']}/{r['key']}  {r['text']}")
        if result["ticket"]:
            print("\n送达后确认  ack " + result["ticket"])
    elif "records" in result:
        for r in result["records"]:
            print(f"{r['event']}/{r['key']}  ·  {r['stage']}  ·  {r['text']}")
        if not result["records"]:
            print("还没有本地参与记录")
    else:
        print(json.dumps({k: v for k, v in result.items() if k != "meta"}, ensure_ascii=False, indent=2))


def main():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    args = parser().parse_args(sys.argv[1:] or ["welcome"])
    try:
        if args.cmd == "demo":
            from walkthrough import run_demo
            result = run_demo()
        else:
            now = now_at(args)
            with closing(connect(args.home)) as db:
                result = dispatch(db, args, now)
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            render(result)
    except (json.JSONDecodeError, UnicodeError, TypeError, KeyError, AttributeError, OverflowError):
        print("输入格式有误，请核对 UTF-8、字段与日期格式。", file=sys.stderr)
        return 2
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(f"未完成操作 {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
