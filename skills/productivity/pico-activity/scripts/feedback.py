"""GitHub feedback. Search public metadata first. Sending requires approval of one exact draft."""
from datetime import timedelta
import json
import os
import re
import shutil
import secrets
import unicodedata
import subprocess

from catalog import all_events, REPO, digest, dumps, require, stamp

WEB = "https://github.com/" + REPO + "/issues"
API = "repos/" + REPO
KINDS = {"broken-link": "入口失效", "rules": "规则变更", "sync": "同步异常",
         "reminder": "提醒问题", "form": "表单问题", "other": "其他问题"}
CLIENTS = {"codex": "Codex", "kimi": "Kimi", "antigravity": "Antigravity", "workbuddy": "WorkBuddy",
           "dsh": "DeepSeek Harness", "claude": "Claude Code", "other": "其他客户端"}
ATTEMPTS = {"sync": "同步活动库", "source": "核对官方原文", "form": "查看表单开放状态",
            "retry": "重新检查", "host": "检查客户端设置", "offline": "检查离线快照"}


def gh(path, payload=None):
    """Only this public repository is allowed. Do not pass user text on a command line."""
    require(re.fullmatch(r"/issues(?:\?state=all&per_page=100&page=\d+|/\d+(?:/comments)?)?|/issues/comments\?per_page=100&page=\d+", path),
            "不支持的 GitHub 请求")
    binary = shutil.which("gh")
    if not binary:
        raise ValueError("本机缺少 GitHub CLI，请改用网页反馈")
    args = [binary, "api", "--hostname", "github.com", "--method", "POST" if payload else "GET", API + path]
    if payload:
        args += ["--input", "-"]
    try:
        env = {**os.environ, "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1"}
        p = subprocess.run(args, input=dumps(payload).encode() if payload else b"",
                           capture_output=True, timeout=24, env=env, check=True)
        return json.loads(p.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ValueError("GitHub 未返回可验证结果，请检查登录和网络状态，勿自动重试写入") from None


def issues(fetch=gh):
    result = []
    for page in range(1, 11):
        rows = fetch(f"/issues?state=all&per_page=100&page={page}")
        require(isinstance(rows, list), "Issue 查询结果不完整")
        for row in rows:
            if "pull_request" not in row and type(row.get("number")) is int:
                result.append(row)
        if len(rows) < 100:
            return result
    raise ValueError("Issue 数量超出自动检索范围，请人工搜索")


def safe_note(value):
    """Do not include personal links, identifiers, addresses, tokens, code or attachments."""
    require(isinstance(value, str) and 1 <= len(value.strip()) <= 240, "用不超过 240 字的匿名现象描述")
    text = unicodedata.normalize("NFKC", value.strip())
    require(all(ch.isprintable() for ch in text) and len(text) <= 240, "描述含不可见字符或超长")
    forbidden = r"(?i)(?:https?[:：]|www[.]|[a-z0-9-]+\.[a-z]{2,}|[\\/<>@#\[\]{}*~|\x00-\x1f\x7f\N{RIGHT-TO-LEFT OVERRIDE}]" \
                r"|[\d\s()+-]{7,}|[a-z0-9_-]{22,}|uid|昵称|微信|账号|邮箱|电话|手机|住址|验证码|序列号|密码|令牌|秘钥|密钥|cookie|token|api[_ -]?key|bearer|openid)"
    require(not re.search(forbidden, text), "疑似包含身份、链接、凭据或格式标记，请移除后再预览")
    return text


def prepare(db, d, data, now, version, fetch=gh):
    require(isinstance(data, dict) and set(data) <= {"event", "kind", "client", "desc", "attempts", "issue"},
            "反馈仅接受活动、分类、客户端、匿名现象、已尝试步骤和目标 Issue 编号")
    tag, client = data.get("kind"), data.get("client", "other")
    require(tag in KINDS and client in CLIENTS, "请选择反馈类型和客户端")
    event = data.get("event", "general")
    require(event == "general" or any(e["id"] == event for e in all_events(d)), "活动 ID 不存在")
    tries = data.get("attempts", [])
    require(type(tries) is list and set(tries) <= set(ATTEMPTS), "排查步骤无效")
    subject = f"[{event}] {KINDS[tag]}"
    desc = safe_note(data.get("desc", ""))
    # Check exact saved identity values locally. Never send them to GitHub to search.
    from records import profile
    local = profile(db)
    personal = [local.get(k, "") for k in ("uid", "forum_name", "pico_name", "creator")]
    personal.extend(local.get("accounts", {}).values())
    require(not any(v and unicodedata.normalize("NFKC", v).casefold() in desc.casefold() for v in personal), "描述与个人资料匹配，请先匿名化")
    body = (f"活动代号 {event}\n\n问题分类 {KINDS[tag]}\n\n现象 {desc}\n\n"
            f"已尝试 {'、'.join(ATTEMPTS[k] for k in tries) or '未提供'}\n\n"
            f"环境 {CLIENTS[client]}，pico-activity {version}，活动库 {d['revision']}")
    number = data.get("issue")
    require(number is None or type(number) is int and number > 0, "请提供有效 Issue 编号")
    try:
        found = issues(fetch)
    except ValueError:
        return {"search": "unavailable", "manual": WEB, "title": subject, "body": body, "sent": False,
                "notice": "无法完成查重。请先在网页搜索，经用户确认后再手动提交。"}
    matches = [r for r in found if subject.casefold() in r["title"].casefold() or
               (event != "general" and event in r["title"].lower()) or KINDS[tag] in r["title"]]
    candidates = [{"number": r["number"], "title": r["title"][:100], "state": r["state"],
                   "url": f"{WEB}/{r['number']}"} for r in matches[:12]]
    existing = next((r for r in found if r["number"] == number), None)
    require(not number or existing and existing.get("state") == "open" and not existing.get("locked"),
            "请核对原帖，不能在已关闭、锁定或不存在的问题下留言")
    duplicate = any(subject.casefold() in r["title"].casefold() and r["state"] == "open" for r in matches)
    out = {"search": "checked", "candidates": candidates, "title": subject, "body": body, "sent": False,
           "notice": "内容和 GitHub 身份将公开。请先预览并逐次明确同意，拒绝则终止，勿上传截图、对话或日志。"}
    if duplicate and not number:
        return dict(out, action="review-existing", manual=WEB)
    action = "comment" if number else "issue"
    url = f"{WEB}/{number}" if number else WEB + "/new"
    obj = {"title": subject, "body": body, "issue": number, "action": action, "url": url}
    fingerprint = digest(obj)
    code = fingerprint + secrets.token_hex(6)
    with db:
        db.execute("BEGIN IMMEDIATE")
        prev = db.execute("SELECT state FROM feedback WHERE code LIKE ? AND state IN ('sent','unknown')",
                          (fingerprint + "%",)).fetchone()
        if prev and prev[0] in ("sent", "unknown"):
            return dict(out, action="verify-existing", manual=WEB, previous=prev[0])
        db.execute("DELETE FROM feedback WHERE state='draft' AND created<?",
                   ((now - timedelta(minutes=30)).isoformat(timespec="minutes"),))
        db.execute("DELETE FROM feedback WHERE state='draft' AND code LIKE ?", (fingerprint + "%",))
        db.execute("INSERT INTO feedback VALUES (?,?,?,?)",
                   (code, dumps(obj), "draft", now.isoformat(timespec="minutes")))
    return dict(out, action=action, url=url, draft=code, expires_minutes=30)


def discard(db, code):
    with db:
        require(db.execute("DELETE FROM feedback WHERE code=? AND state='draft'", (code,)).rowcount,
                "草稿不存在或已处理。请核对远端")
    return {"sent": False, "notice": "已丢弃本地反馈草稿，没有公开发送。"}


def submit(db, code, approval, now, fetch=gh):
    require(approval == "publish-" + code, "必须先展示完整草稿，取得本次公开发布同意")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT body,state,created FROM feedback WHERE code=?", (code,)).fetchone()
        require(row and row[1] == "draft", "草稿不存在或已处理。请核对远端，不要自动重试")
        require(timedelta(0) <= now - stamp(row[2]) < timedelta(minutes=30), "确认已过期，请重新预览")
        obj = json.loads(row[0])
        require(digest(obj) == code[:20], "内容已改变，请重新预览")
        number = obj["issue"]
    if number:
        head = fetch(f"/issues/{number}")
        require(head.get("state") == "open" and not head.get("locked") and "pull_request" not in head,
                "目标状态已变化，请重新选择")
        path, payload = f"/issues/{number}/comments", {"body": obj["body"]}
    else:
        current = issues(fetch)
        require(not any(obj["title"].casefold() in r["title"].casefold() and r["state"] == "open" for r in current),
                "出现相同问题，请改为核对现有 Issue")
        path, payload = "/issues", {"title": obj["title"], "body": obj["body"]}
    # Recheck in case the draft was discarded during the read-only verification.
    with db:
        db.execute("BEGIN IMMEDIATE")
        changed = db.execute("UPDATE feedback SET state='unknown',body='{}' WHERE code=? AND state='draft' AND body=?",
                             (code, dumps(obj))).rowcount
        require(changed == 1, "草稿已撤回、变更或处理，未重复发送")
    response = fetch(path, payload)
    url = response.get("html_url", "")
    suffix = f"/{number}#issuecomment-" + r"\d+" if number else r"/\d+"
    require(re.fullmatch(re.escape(WEB) + suffix, url), "状态不明确，请手动核查 GitHub，禁止重试")
    with db:
        db.execute("UPDATE feedback SET state='sent' WHERE code=?", (code,))
    return {"sent": True, "url": url}
