"""An offline rehearsal. No web forms, personal files, account access, or scheduled jobs."""
from contextlib import closing
from tempfile import TemporaryDirectory

from catalog import load, stamp, require
from forms import preview
from records import connect, display_profile, profile, put, update_profile, works
from reminders import ack, checkin, daily
from rewards import estimate


def run_demo():
    history = []
    with TemporaryDirectory(prefix="pico-rehearsal-") as tmp, closing(connect(tmp)) as db:
        d, _ = load(db, online=False)
        events = {e["id"]: e for e in d["events"]}
        e = events["unbox"]
        key = "DEMO"
        now = stamp("2026-12-17T12:00")
        update_profile(db, {"uid": "000000000", "pico_name": "演练昵称", "forum_name": "演练论坛名",
                            "device": "PICO Space Pro", "creator": "模拟创作者", "platforms": ["bili", "douyin"]})
        p = profile(db)
        require(not display_profile(p)["missing"])
        history.append("虚构档案六项完整")
        inbox = daily(db, d, now)
        ack(db, inbox["ticket"])
        repeat = daily(db, d, now)
        require(not repeat["notices"])
        history.append(f"首轮 {len(inbox['notices'])} 条，送达确认后重复 0 条")
        latest = checkin(events["cinema"], {}, now)["latest_start"]
        history.append("观影从零开始的最晚日期 " + str(latest))
        w = put(db, e, key, {"title": "完全虚构的演练作品", "post": "https://bbs.picoxr.com/post/000000",
                              "stage": "published", "seconds": 185,
                              "channels": {"bili": {"url": "https://www.bilibili.com/video/DEMO_ONLY",
                                                    "published": "2026-12-17T10:00", "views": 950},
                                           "douyin": {"url": "https://www.douyin.com/video/000000",
                                                      "published": "2026-12-17T11:00", "views": 6000}}}, now)
        draft = preview(d, e, w, p, now)
        require(not draft["missing"] and len(draft["fields"]) == 5)
        history.append("预填投稿 5 栏，保留人工检查，未向网站发送信息")
        try:
            put(db, e, key, {"stage": "submitted"}, now)
        except ValueError:
            history.append("缺少确认凭证的状态更新被拦截")
        else:
            raise ValueError("演练未拦截未确认的状态更新")
        w = put(db, e, key, {"stage": "submitted", "evidence": "user"}, now)
        first = estimate(d, e, key, w, works(db))
        history.append(f"模拟用户确认投稿。初估 {first['cash']} 元，B站再 {first['breakdown']['bili']['next']['gap']} 播放到下一档")
        before = preview(d, e, w, p, now, report=True)
        require(not before["eligible_platforms_for_report"])
        remind = daily(db, d, stamp("2026-12-24T12:00"))
        require(any(t["event"] == "heart" and "七天内截止" in t["reasons"] for t in remind["notices"]))
        history.append("12 月 24 日命中 12 月 31 日截止的七日提醒")
        now = stamp("2027-01-16T11:05")
        report_notice = daily(db, d, now)
        require(any(t["event"] == e["id"] and "已到截图回传期" in t["reasons"] for t in report_notice["notices"]))
        w = put(db, e, key, {"channels": {"bili": {"views": 35000, "proof": True},
                                         "douyin": {"views": 200000, "proof": True}}, "featured": True}, now)
        proof = preview(d, e, w, p, now, report=True)
        require(not proof["missing"] and len(proof["eligible_platforms_for_report"]) == 2)
        final = estimate(d, e, key, w, works(db))
        history.append(f"两个平台分别满 30 天。模拟审核合格且加精，条件估算 {final['cash']} 元")
        put(db, e, key, {"stage": "reported", "evidence": "receipt"}, now)
        now = stamp("2027-02-19T12:00")
        put(db, e, key, {"stage": "awarded", "claim_by": "2027-02-23", "evidence": "user"}, now)
        require(any("领奖" in x for t in daily(db, d, now)["notices"] for x in t["reasons"]))
        result = put(db, e, key, {"stage": "paid", "received": "模拟到账 " + str(final["cash"]) + " 元",
                                  "evidence": "user"}, now)
        history.append("已模拟回传凭证、领奖提醒和到账登记。没有真实获奖或提交")
    return {"mode": "offline-demo", "latest_start": latest, "initial_estimate": first["cash"],
            "estimate": final["cash"], "stage": result["stage"], "lines": history}
