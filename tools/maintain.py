"""Validate, render or package the public PICO skill from a fixed allowlist."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "skills/productivity/pico-activity"
sys.path.insert(0, str(BASE / "scripts"))
import catalog
from pico import VERSION

FILES = ["SKILL.md", "agents/openai.yaml", "data/activities.json",
         "references/commands.md", "references/feedback.md", "references/forms.md", "references/profile.md", "references/reminders.md",
         "scripts/onboarding.py", "scripts/feedback.py", "scripts/assist.py", "scripts/catalog.py", "scripts/forms.py", "scripts/pico.py",
         "scripts/records.py", "scripts/reminders.py", "scripts/rewards.py", "scripts/walkthrough.py"]


def safe(s):
    return str(s).replace("|", " / ").replace("<", "&lt;").replace(">", "&gt;")


def public_links(d, e):
    links = catalog.links(d, e)
    # Only this exact public destination was verified from the official contest dialog.
    if "manual_portal" in e:
        if e["id"] != "space-lab" or e["manual_portal"] != "https://my.feishu.cn/share/base/shrcnwoU2LHSfxhvJWa613BvZng":
            raise ValueError("需要重新核实官网公布的人工入口")
        links["真机预约表（需本人飞书）"] = e["manual_portal"]
    return links


def render(d):
    # Old feeds carry a date only. Never use a future midday cutoff for a morning check.
    now = catalog.stamp(d.get("checked_at", d["checked"] + "T00:00"))
    catalog.require(now.date().isoformat() == d["checked"], "清单核验时刻与核验日不一致")
    lines = ["# PICO 活动清单", "",
             f"下表显示北京时间 {now:%Y-%m-%d %H:%M} 的活动状态，版本 {d['revision']}。"
             "运行 Skill 的 list 可查询当前状态。各项来源的核验日期见下方说明，余位以报名页为准。",
             "", "[安装活动助手](README.md) · [结构化活动库](skills/productivity/pico-activity/data/activities.json)",
             "", "| 活动 | 核验时状态 | 截止或计划节点 | 入口 |", "| --- | --- | --- | --- |"]
    for e in catalog.all_events(d):
        urls = public_links(d, e)
        anchors = " · ".join(f"[{label}]({url})" for label, url in urls.items()
                             if label in ("原文", "报名/投稿", "报名官网", "论坛话题", "数据回传", "Vibe Lab 网页上传", "已提交作品查询", "真机预约表（需本人飞书）") and
                             not (label == "报名/投稿" and url == e["source"]))
        when = "按原渠道核实" if e["state"] == "unverified" else catalog.deadline(e["end"])
        if e["state"] == "closed" and not e["end"]:
            when = "已停止收集"
        if e.get("cutoff_note") and e["id"] == "xmas-build":
            when += "（保守提醒）"
        lines.append(f"| [{safe(e['title'])}](#{e['id']}) | {catalog.period(e, now)} | {when} | {anchors} |")
    lines += ["", "## 逐项说明", "",
              "奖励以官方核验为准。表单地址可能早于开放时间公布。请核对表名及收集状态后再填。"]
    for e in catalog.all_events(d):
        lines += ["", f'<a id="{e["id"]}"></a>', "", "### " + safe(e["title"]), "",
                  f"核验于 {e['checked']}，{catalog.period(e, now)}。"]
        if e.get("region") == "international":
            lines[-1] += " 海外渠道，请先核对居住地、账号区域和领奖资格。"
        if e.get("device"):
            lines[-1] += " 机型要求为 " + safe(e["device"]) + "。"
        if e.get("start"):
            lines.append("")
            lines.append("开始时间为 " + e["start"].replace("T", " ") + "。")
        if e.get("cutoff_note"):
            lines += ["", safe(e["cutoff_note"])]
        if e.get("platforms"):
            lines += ["", "适用平台有 " + "、".join(d["platforms"][x] for x in e["platforms"]) + "。"]
        for k, label in (("social", "社媒话题"), ("tags", "论坛话题")):
            if e.get(k):
                lines += ["", label + " " + " ".join(f"‘#{safe(x)}#’" for x in e[k])]
        lines += [""] + [f"{n}. {safe(s)}" for n, s in enumerate(e["steps"], 1)]
        lines += ["", safe(e["reward"])]
        if e.get("report", {}).get("availability"):
            lines += ["", "回传提示 " + safe(e["report"]["availability"])]
        if e.get("form"):
            f = d["forms"][e["form"]]
            lines += ["", "表单核对项包括 " + "、".join([*f["fields"].values(), *f["manual"]]) + "。"]
        lines += ["", " · ".join(f"[{label}]({url})" for label, url in public_links(d, e).items()
                                if label != "原文" or not e.get("form") or e["source"] != d["forms"][e["form"]]["url"])]
    lines += ["", "## 逐平台播放奖励", "",
              "开箱、社区优质内容和 VibeLab 玩家效果奖共用下表。开箱另算符合条件的基础及加精奖。"
              "社区每月最多两次低播放参与奖，高档位不叠加低档位。", "",
              "| 播放量至少 | 对应金额（元） |", "| ---: | ---: |"]
    for n, reward in d["rules"]["views"][1:]:
        lines.append(f"| {n:,} | {reward:,} |")
    return "\n".join(lines) + "\n"


def clean_bytes(path):
    return path.read_text(encoding="utf-8").replace("\r\n", "\n").encode("utf-8")


def check(d):
    expected = render(d)
    assert (ROOT / "ACTIVITIES.md").read_text(encoding="utf-8") == expected, "Run tools/maintain.py render"
    plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_bytes())
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_bytes())
    assert plugin["skills"] == ["./skills/productivity/pico-activity"]
    assert plugin["version"] == market["plugins"][0]["version"] == VERSION
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert (ROOT / ".agents/install-block.md").read_text(encoding="utf-8").strip() in readme
    assert "[pico-activity](skills/productivity/pico-activity/SKILL.md)" in readme
    human = (ROOT / "docs/productivity/pico-activity.md").read_text(encoding="utf-8")
    assert re.findall("^## (.*)$", human, flags=re.M) == [
        "What it does", "When to reach for it", "Common questions", "It's working if"]
    for name in FILES:
        p = BASE / name
        assert p.is_file() and not p.is_symlink() and BASE.resolve() in p.resolve().parents
        text = clean_bytes(p).decode()
        assert not re.search(r"(?i)(?:[a-z]:[/\\]users[/\\]|gh[pousr]_|github_pat_|-----BEGIN .+PRIVATE KEY|ocalStorage\.|\.credentials\.yaml)", text)
        assert "\u2014" not in text
        if p.suffix == ".py":
            compile(text, str(p), "exec")
    for p in [ROOT / "README.md", ROOT / "ACTIVITIES.md", ROOT / "skills/productivity/README.md",
              *ROOT.glob("docs/**/*.md"), *BASE.rglob("*.md")]:
        data = p.read_text(encoding="utf-8")
        assert "\u2014" not in data, p
        for target in re.findall(r"\]\(([^)]+)\)", data):
            if target.startswith(("https://", "#")):
                continue
            assert (p.parent / target.split("#")[0]).resolve().is_file(), (p, target)
    print(f"OK {len(catalog.all_events(d))} activities, {len(d['forms'])} forms, {len(FILES)} files, revision {d['revision']}")


def build():
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    path = out / "pico-activity.zip"
    with ZipFile(path, "w") as z:
        for name in FILES:
            info = ZipInfo("pico-activity/" + name, (2026, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, clean_bytes(BASE / name))
    with ZipFile(path) as z:
        assert z.testzip() is None and len(z.filelist) == len(FILES)
    alternate = path.with_suffix(".skill")
    alternate.write_bytes(path.read_bytes())
    hashes = [hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name for p in (path, alternate)]
    (out / "SHA256SUMS.txt").write_bytes(("\n".join(hashes) + "\n").encode())
    print(*hashes, sep="\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("task", choices=["render", "check", "build"])
    mode = parser.parse_args().task
    d = catalog.decode(catalog.FEED.read_bytes())
    if mode == "render":
        (ROOT / "ACTIVITIES.md").write_bytes(render(d).encode())
        print("Updated ACTIVITIES.md")
    else:
        check(d)
        if mode == "build":
            build()


if __name__ == "__main__":
    main()
