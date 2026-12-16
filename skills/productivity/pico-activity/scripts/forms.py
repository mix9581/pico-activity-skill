"""Render an explicit, reviewable form draft. This module has no network actions."""
from catalog import deadline, period, require, stamp
from records import due, mask


def preview(d, e, w, p, now, report=False, reveal=False):
    missing, cautions, manual = [], [], []
    if report:
        require("report" in e, "该活动没有单独的回传环节")
        r = e["report"]
        formid = r.get("form")
        cautions.append(r.get("availability", "先确认数据问卷已开放"))
        if w["stage"] != "submitted":
            missing.append("请核实是否已经成功投稿，或是否已经回传")
    else:
        formid = e.get("form")
        if period(e, now) != "进行中":
            missing.append("当前状态为" + period(e, now) + "，请先核对原帖")
        if w["stage"] not in ("draft", "published"):
            missing.append("已有参加、跳过或结算记录，不要重复提交")
    if not formid:
        missing.append("暂无单独数据表，请查本月官方公告" if report else "本路径没有独立表单，请按原帖参与")
    form = d["forms"].get(formid, {})
    values = {**p, **w}
    fields, todo = {}, []
    for key, label in form.get("fields", {}).items():
        v = values.get(key)
        if not v:
            missing.append(label)
        else:
            fields[label] = v if reveal else mask(v)
    if e.get("device"):
        if p.get("device"):
            if e["device"].lower().replace(" ", "") != p["device"].lower().replace(" ", ""):
                missing.append("档案机型与活动要求不一致，请核实")
        else:
            manual.append("核对机型 " + e["device"])
    if e.get("platforms") and not w.get("channels"):
        missing.append("至少 1 个适用平台的作品链接")
    for platform, c in w.get("channels", {}).items():
        name = d["platforms"][platform]
        if report:
            if c.get("reported"):
                continue
            begin, until = due(e, w, c)
            if not begin:
                missing.append(name + "缺发布时间或投稿日期")
                continue
            if now < begin:
                cautions.append(f"{name}尚未到回传期，{begin:%Y-%m-%d %H:%M} 起再核对")
                continue
            if now >= until:
                missing.append(name + "已过回传期")
                continue
            todo.append(name)
            if not (w.get("proof_ready") or c.get("proof")):
                missing.append(name + "播放截图")
            if "views" not in c:
                missing.append(name + "播放量")
            elif c.get("observed") and stamp(c["observed"]) < begin and e["report"]["mode"] == "after":
                missing.append(name + "须核对发布满期的真实播放量")
            manual.append(f"{name}使用对应截图，{deadline(until.isoformat(timespec='minutes'))}回传")
        elif c.get("published"):
            ts = stamp(c["published"])
            if (e["start"] and ts < stamp(e["start"])) or (e["end"] and ts >= stamp(e["end"])):
                missing.append(name + "发布时间在活动期外")
        else:
            manual.append(name + "发布时间在活动期内")
        if not c.get("url"):
            missing.append(name + "作品链接")
            continue
        label = form.get("channelLabels", {}).get(platform)
        if not label:
            manual.append(name + "链接需按实际页面选择平台后填写")
        elif label in fields:
            missing.append(label + "为共用栏位，请用户决定填写哪个链接")
            fields.pop(label)
        else:
            fields[label] = c["url"] if reveal else mask(c["url"])
    if report and not todo:
        missing.append("当前没有到期且未回传的平台")
    if not report:
        if "min_seconds" in e:
            enough = (w.get("seconds", 0) >= e["min_seconds"] or
                      ("min_images" in e and w.get("images", 0) >= e["min_images"]))
            if not enough:
                missing.append(f"确认时长至少 {e['min_seconds']} 秒" +
                               (f"或至少 {e['min_images']} 张图片" if "min_images" in e else ""))
        if e["kind"] == "vibe_play" and not w.get("work_id"):
            cautions.append("补一个独立体验作品标识方便去重和估算 E 卡，表单不要求此项")
        if e.get("social"):
            manual.append("社媒话题 " + " ".join("#" + s + "#" for s in e["social"]))
        if e.get("tags"):
            manual.append("论坛关联 " + "、".join(e["tags"]))
    manual += form.get("manual", [])
    can_prepare = bool(formid) and ((report and todo and w["stage"] == "submitted") or
                                   (not report and w["stage"] in ("draft", "published")
                                    and period(e, now) == "进行中"))
    return {"can_prepare": bool(can_prepare), "event": e["id"], "action": "回传" if report else "报名或投稿",
            "source": e["source"], "url": form.get("url"), "form": form.get("title"),
            "fields": fields, "masked": not reveal, "missing": missing, "review": manual,
            "warnings": cautions, "eligible_platforms_for_report": todo,
            "notice": "仅为本地草稿。逐项复核，浏览器预填及最终提交分开确认。没有执行任何外发。"}
