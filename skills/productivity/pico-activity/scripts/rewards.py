"""Conditional estimates. Never turn a leaderboard or a pool into personal income."""
from records import STAGE_NAMES


def tier(table, n):
    value = 0
    for limit, reward in table:
        if n < limit:
            return value, {"at": limit, "gap": limit - n, "amount": reward}
        value = reward
    return value, None


def month(w):
    return (w.get("submitted_on") or min((c["published"] for c in w.get("channels", {}).values()
                                         if c.get("published")), default=""))[:7]


def ordered(works, event):
    return sorted(((key, v) for (k, key), v in works.items() if k == event and v["stage"] != "skipped"),
                  key=lambda row: (row[1].get("submitted_on", "9999"), row[0]))


def estimate(d, e, key, w, works):
    r, kind = d["rules"], e["kind"]
    info = {"event": e["id"], "key": key, "stage": STAGE_NAMES[w["stage"]]}
    if w["stage"] == "skipped":
        return dict(info, text="已跳过，不推算")
    if w["stage"] == "paid":
        return dict(info, text="已到账 " + w["received"], received=w["received"])
    channels = w.get("channels", {})
    notes = []
    if kind in ("community", "unbox", "vibe_play"):
        parts = {}
        for platform, c in channels.items():
            label = d["platforms"][platform]
            if "views" not in c:
                notes.append(f"{label}播放量待补")
                continue
            n = c["views"]
            bonus, nxt = tier(r["views"], n)
            parts[platform] = {"views": n, "bonus": bonus, "next": nxt, "observed": c.get("observed")}
            msg = f"{label} {n:,} 播放约 {bonus:,} 元"
            if c.get("observed"):
                msg += "（记录于 " + c["observed"].replace("T", " ") + "）"
            if nxt:
                msg += f"（再 {nxt['gap']:,} 播放到 {nxt['at']:,} 档，约 {nxt['amount']:,} 元）"
            else:
                msg += "（已达该平台上限）"
            notes.append(msg)
        cash = sum(row["bonus"] for row in parts.values())
        info["breakdown"] = parts
        if kind == "unbox":
            cash += r["unboxBase"]
            notes.insert(0, f"完成全部步骤的基础奖 {r['unboxBase']} 元")
            if w.get("featured"):
                cash += r["featured"]
                notes.append(f"已加精另加 {r['featured']} 元")
        if kind == "community" and not cash:
            if month(w) and channels and len(parts) == len(channels):
                eligible = [k for k, other in ordered(works, e["id"])
                            if month(other) == month(w) and other.get("channels")
                            and (other["stage"] not in ("draft", "published") or k == key)
                            and all("views" in c and c["views"] < r["views"][1][0]
                                    for c in other["channels"].values())]
                if key in eligible[:r["monthlyLimit"]]:
                    cash = r["communityBase"]
                    notes.append(f"按本地记录暂计当月参与奖 {cash} 元")
                else:
                    notes.append("按本地记录当月参与奖已满")
            else:
                notes.append("月份或播放量待补，暂不计参与奖")
        if kind == "vibe_play":
            count = len({x["work_id"] for _, x in ordered(works, e["id"]) if x.get("work_id")
                         and x["stage"] in ("submitted", "reported", "awarded", "paid")})
            card, nxt = tier(r["vibe"], count)
            info["group_card"] = {"works": count, "amount": card, "next": nxt}
            note = f"本活动共 {count} 个已提交独立作品，若全部有效，合计 E 卡 {card} 元，仅计一次"
            if nxt:
                note += f"。再 {nxt['gap']} 个到 {nxt['amount']} 元"
            notes.append(note)
        info["cash"] = cash
        notes.append(f"本条暂估现金 {cash:,} 元" + ("（数据不全）" if not parts or len(parts) < len(channels) else ""))
    elif kind == "heart":
        info["gift_card"] = r["heart"]
        notes.append(f"首次合格且设备绑定核验通过，京东 E 卡 {r['heart']} 元")
    elif kind == "vibe_creator":
        count = sum(bool(c.get("url")) for c in channels.values())
        info["sgs"] = count * r["sgsPerPlatform"]
        notes.append(f"若 {count} 个平台都通过，预计 {info['sgs']:,} SGS 积分")
    elif kind == "christmas":
        if "entry_views" in w:
            blocks, extra = divmod(w["entry_views"], r["christmasBlock"])
            total = min(blocks * r["christmasRate"], r["christmasCap"])
            info["entry_fund"] = total
            notes.append(f"作品归集基金约 {total:,} 元，个人分配未明确")
            if total < r["christmasCap"]:
                notes.append(f"作品还差 {r['christmasBlock'] - extra:,} 有效播放到下一档")
        else:
            notes.append("需同一作品全渠道核实数据，不以个人视频播放推算可领金额")
    else:
        notes.append(e["reward"])
    info["text"] = "。".join(s.rstrip("。") for s in notes) + "。以官方审核为准。"
    return info
