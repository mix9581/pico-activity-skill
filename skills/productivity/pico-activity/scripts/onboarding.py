"""Local onboarding and an explicit handoff to a scheduler supplied by the host AI."""
from datetime import timedelta
import json
from pathlib import Path
import re
import secrets
import sys

from catalog import digest, dumps, require, stamp
from records import DEFAULT_HOME, PROFILE, display_profile, profile, update_profile

ZONE = "Asia/Shanghai"
LABELS = {"chat": "本人当前私聊", "desktop": "本人电脑通知"}
TIMES = ["09:00", "12:00", "20:00", "其他时间", "暂不启用"]


def state(db):
    row = db.execute("SELECT body FROM onboarding WHERE id=1").fetchone()
    return json.loads(row[0]) if row else {"id": secrets.token_hex(8)}


def write(db, value):
    db.execute("INSERT OR REPLACE INTO onboarding VALUES (1,?)", (dumps(value),))


def request_id(cfg):
    return digest([cfg["id"], cfg.get("want"), cfg.get("revision", 0)])


def following(t, now):
    at = stamp(now.date().isoformat() + "T" + t)
    return at if at > now else at + timedelta(days=1)


def inspect(db, now):
    cfg = state(db)
    p = profile(db)
    want, actual = cfg.get("want"), cfg.get("binding")
    if not cfg.get("profile_step") and not p:
        step = "profile"
        prompt = ("欢迎使用 PICO 活动助手。我可以查活动、提醒截止、跟踪回传和奖励。"
                  "你使用什么设备？平常在哪些平台投稿？征得同意后只保存在本机，昵称和 UID 可以之后补，也可以跳过。")
    elif not want:
        step = "time"
        prompt = "每天北京时间几点提醒你？可指定时间、仅试收一次或暂不启用。你同意在本人私聊中启用每日提醒吗？"
    else:
        step, prompt = "done", ""
    outcome = "未选择"
    if want:
        if want["mode"] == "once" and (not actual or actual.get("status") == "removed"):
            outcome = "仅试收，本机未启用定时"
        elif actual and actual.get("for") == request_id(cfg):
            if want["mode"] == "on":
                outcome = "已核验启用" if stamp(actual["next"]) > now else "需要重新核对下次运行"
            elif want["mode"] == "paused":
                outcome = "已核验暂停"
            else:
                outcome = "已核验停用"
        elif want["mode"] == "on":
            outcome = "偏好已保存，待宿主配置或核验"
        elif actual and actual.get("status") != "removed":
            outcome = "已请求暂停或停用，待宿主核验"
        else:
            outcome = "本机未启用"
    out = {"step": step, "prompt": prompt, "profile": display_profile(p), "timezone": ZONE,
           "preference": want, "schedule_status": outcome, "time_choices": TIMES,
           "next_run": actual.get("next") if outcome == "已核验启用" else None,
           "last_delivery": cfg.get("delivery"), "profile_step": cfg.get("profile_step")}
    if cfg.get("pending"):
        out["pending_delivery"] = cfg["pending"]["kind"]
    if want:
        out["request"] = request_id(cfg)
        out["job_key"] = "pico-activity-" + cfg["id"]
    return out


def configure(db, patch, now):
    require(isinstance(patch, dict) and patch, "需要用户选择")
    op = patch.get("action")
    if op in ("profile", "skip-profile"):
        if op == "profile":
            require(set(patch) == {"action", "values", "consent"} and patch["consent"] is True,
                    "请先取得本机保存同意")
            require(isinstance(patch["values"], dict) and set(patch["values"]) <= set(PROFILE)
                    and any(patch["values"].values()), "至少有一项待保存资料")
            update_profile(db, patch["values"])
        else:
            require(set(patch) == {"action"}, "跳过时不接收个人字段")
        with db:
            db.execute("BEGIN IMMEDIATE")
            cfg = state(db)
            cfg["profile_step"] = "saved" if op == "profile" else "skipped"
            write(db, cfg)
        return inspect(db, now)
    with db:
        db.execute("BEGIN IMMEDIATE")
        cfg = state(db)
        require(cfg.get("profile_step") or profile(db), "先询问是否建档，可以跳过")
        prev = cfg.get("want", {})
        if op == "choose":
            require(set(patch) <= {"action", "time", "channel", "digest", "consent", "timezone"}
                    and patch.get("consent") is True, "先征得用户对提醒时间及渠道的同意")
            require(patch.get("timezone", ZONE) == ZONE, "请换算为北京时间并和用户确认")
            t = patch.get("time", "")
            require(isinstance(t, str) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", t), "请输入 HH:MM 格式的北京时间")
            require(patch.get("channel") in LABELS and type(patch.get("digest", False)) is bool, "提醒渠道或摘要选项无效")
            desired = {"mode": "on", "time": t, "timezone": ZONE,
                       "channel": patch["channel"], "digest": patch.get("digest", False)}
        elif op == "once":
            require(set(patch) == {"action", "consent"} and patch.get("consent") is True,
                    "需同意在当前本人私聊试收")
            require(not cfg.get("binding") or cfg["binding"].get("status") == "removed",
                    "已有任务，单次试收可直接用 notify --trial，不更改现有任务")
            desired = {"mode": "once", "channel": "chat"}
        elif op in ("pause", "resume", "off"):
            require(set(patch) == {"action"}, "请只提供所需操作")
            if op == "off":
                desired = {"mode": "off"}
            else:
                require(prev.get("time"), "还没有选择提醒时间")
                desired = {**prev, "mode": "paused" if op == "pause" else "on"}
        else:
            raise ValueError("可选 profile、skip-profile、choose、once、pause、resume、off")
        if desired != prev:
            cfg["want"] = desired
            cfg["revision"] = cfg.get("revision", 0) + 1
            old = cfg.pop("pending", None)
            if old:
                db.execute("DELETE FROM pending WHERE ticket=?", (old["ticket"],))
        write(db, cfg)
    return inspect(db, now)


def handoff(db, now, home=DEFAULT_HOME):
    summary = inspect(db, now)
    cfg = state(db)
    want = cfg.get("want")
    require(want, "先询问是否及何时提醒")
    previous = cfg.get("binding", {})
    wanted = want["mode"]
    require(wanted != "once", "用户仅选择试收，不需要创建定时任务")
    op = {"on": "upsert", "paused": "pause", "off": "remove"}[wanted]
    if previous.get("for") == request_id(cfg):
        op = "verify"
    result = {"job_key": summary["job_key"], "request": summary["request"], "operation": op,
              "timezone": ZONE, "existing_id": previous.get("id"), "host": previous.get("host"),
              "required": "先查同名任务，改已有项，核对目标私聊及下次触发。必须从宿主读回结果再登记。",
              "status": summary["schedule_status"]}
    if wanted == "on":
        path = str(Path(__file__).resolve().with_name("pico.py"))
        result.update(time=want["time"], destination=LABELS[want["channel"]], channel=want["channel"],
                      expected_local_time=following(want["time"], now).isoformat(timespec="minutes"),
                      argv=[sys.executable, "-X", "utf8", path, "--home",
                            str(Path(home).expanduser().resolve()), "--json", "notify", "--request", summary["request"]],
                      ack_argv=[sys.executable, "-X", "utf8", path, "--home", str(Path(home).expanduser().resolve()),
                                "--json", "ack", "<ticket>"],
                      message="核对返回的 channel，只在本人选定的私密渠道发送 message，空则静默。确认投递成功才执行 ack 批次号。"
                              "不要收集个人档案、提交表单或触发公开反馈。")
    return result


def register(db, receipt, now):
    """Record an independently read host receipt, never fabricate an enabled job."""
    require(type(receipt) is dict, "必须提供宿主的真实查询回执")
    with db:
        db.execute("BEGIN IMMEDIATE")
        cfg = state(db)
        want = cfg.get("want")
        require(want and receipt.get("request") == request_id(cfg), "偏好已变，请重新核对")
        require(receipt.get("observed") is True and
                receipt.get("job_key") == "pico-activity-" + cfg["id"], "需先从宿主回读该任务")
        require(want["mode"] != "once", "用户仅选择试收，不能登记定时")
        expected = {"on": "active", "off": "removed", "paused": "paused"}[want["mode"]]
        require(receipt.get("status") == expected, "宿主状态与用户选择不一致")
        obj = {"for": request_id(cfg), "status": expected}
        for k in ("host", "id"):
            v = receipt.get(k)
            require(type(v) is str and re.fullmatch(r"[\w.-]{1,120}", v), "请提供宿主名和非敏感任务标识")
            obj[k] = v
        prev = cfg.get("binding")
        if prev and prev["status"] != "removed":
            require(prev["id"] == obj["id"] and prev["host"] == obj["host"],
                    "已有不同任务，先核实原任务防止重复推送")
        if expected == "active":
            require(all(receipt.get(k) == want[k] for k in ("time", "timezone", "channel")) and
                    receipt.get("frequency") == "daily" and receipt.get("private") is True,
                    "实际时间、时区、频率或渠道与用户选择不符")
            require(stamp(receipt.get("next", "")) == following(want["time"], now), "下次触发时间不符")
            obj["next"] = receipt["next"]
        cfg["binding"] = obj
        write(db, cfg)
    return inspect(db, now)
