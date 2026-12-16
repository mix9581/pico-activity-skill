"""Optional adapter for a host-provided Playwright sync Page. No browser launch or submit action."""
import re
from urllib.parse import urlsplit

from catalog import require, trusted


def compact(text):
    return re.sub(r"[\s＊*·:：]+", "", text)


def check_destination(page, draft):
    expected = draft["url"]
    trusted(expected)
    require(expected.startswith("https://bytedance.larkoffice.com/share/base/form/"), "非预期报名页")
    live, target = urlsplit(page.url), urlsplit(expected)
    require((live.scheme, live.netloc, live.path.rstrip("/")) ==
            (target.scheme, target.netloc, target.path.rstrip("/")), "页面与已核对表单不同，请暂停")
    titles = page.locator('h1, h2, [role="heading"], .base-form-container_title, .ud__form__title')
    visible = [compact(el.inner_text()) for el in titles.all() if el.is_visible()]
    require(compact(draft["form"]) in visible, "表名未能精确核对，请改由人工确认")
    require(not re.search("暂不支持填写|停止收集|已停止填写|问卷已结束|暂未开放|提交成功",
                          page.locator("body").inner_text()), "页面暂不可填写或已提交")


def match(page, label):
    hits = []
    groups = page.locator(".base-form-container_field_wrapper, .ud__form__item")
    for group in groups.all():
        if not group.is_visible():
            continue
        first = next((compact(line) for line in group.inner_text().splitlines() if compact(line)), "")
        if first != compact(label):
            continue
        boxes = group.locator('input[type=text], input:not([type]), input[type=url], textarea, [contenteditable=true]')
        hits.extend(el for el in boxes.all() if el.is_visible() and el.is_editable())
    return hits[0] if len(hits) == 1 else None


def value(box):
    if box.get_attribute("contenteditable") == "true":
        return box.inner_text().strip()
    return box.input_value().strip()


def prefill(page, draft, *, approved=False):
    """Call only after consent for this destination and this exact set of fields."""
    require(approved is True, "需要本人明确同意本轮预填")
    require(draft.get("can_prepare") and draft.get("masked") is False and draft.get("fields"),
            "没有可预填的有效草稿或字段仍脱敏")
    check_destination(page, draft)
    filled, skipped = [], []
    for label, text in draft["fields"].items():
        check_destination(page, draft)
        box = match(page, label)
        if box is None:
            skipped.append(label)
            continue
        old = value(box)
        if old and old != text:
            skipped.append(label)
            continue
        if not old:
            box.fill(text, timeout=4000)
            box.blur(timeout=4000)
        check_destination(page, draft)
        after = match(page, label)
        if after is None or value(after) != text:
            skipped.append(label)
        else:
            filled.append(label)
    return {"verified": filled, "manual": skipped, "review": draft["review"],
            "missing": draft["missing"], "submitted": False}
