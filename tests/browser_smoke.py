"""Local fixture only. No real account, browser profile, web request, or external submit."""
import html
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/productivity/pico-activity/scripts"))
from assist import prefill
from catalog import decode, FEED, stamp
from forms import preview
from test_workflow import SUBMISSION, TEST_PROFILE


def denied(call):
    try:
        call()
    except ValueError:
        return
    raise AssertionError("expected prefill to stop")


def exercise():
    d = decode(FEED.read_bytes())
    e = next(e for e in d["events"] if e["id"] == "unbox")
    when = stamp("2026-12-17T12:00")
    draft = preview(d, e, SUBMISSION, TEST_PROFILE, when, reveal=True)
    title = html.escape(draft["form"])
    controls = ["<input type=text>", "<textarea></textarea>", "<div contenteditable=true></div>",
                "<input type=url>", "<input>"]
    wrappers = ["base-form-container_field_wrapper", "ud__form__item"]
    fields = "".join(f'<div class="{wrappers[i % 2]}"><label>{html.escape(label)} *</label>'
                     f'<div>{controls[i]}</div></div>' for i, label in enumerate(draft["fields"]))
    body = f"""<!doctype html><html lang="zh"><meta charset="utf-8"><h1>{title}</h1>
        <form onsubmit="event.preventDefault(); document.body.dataset.result = 'simulated'">
        {fields}<input type="checkbox" id="consent">
        <button type="submit">模拟提交</button></form></html>"""
    seen = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        ctx = browser.new_context(service_workers="block", offline=True)
        def intercept(route):
            seen.append(route.request.url)
            if route.request.url == draft["url"] and route.request.resource_type == "document":
                route.fulfill(status=200, body=body, content_type="text/html; charset=utf-8")
            else:
                route.abort()

        ctx.route("**/*", intercept)
        page = ctx.new_page()
        page.goto(draft["url"])
        denied(lambda: prefill(page, draft))
        denied(lambda: prefill(page, dict(draft, url=draft["url"] + "x"), approved=True))
        denied(lambda: prefill(page, dict(draft, masked=True), approved=True))
        assert not page.locator("input").first.input_value()
        result = prefill(page, draft, approved=True)
        assert len(result["verified"]) == 5 and not result["submitted"], result
        assert not page.locator("#consent").is_checked()
        assert page.locator("body").get_attribute("data-result") is None
        page.locator("input").first.fill("用户保留值")
        second = prefill(page, draft, approved=True)
        assert len(second["manual"]) == 1
        assert page.locator("input").first.input_value() == "用户保留值"
        page.locator("h1").evaluate("el => el.textContent = '其他问卷'")
        denied(lambda: prefill(page, draft, approved=True))
        page.locator("h1").evaluate("(el,v) => el.textContent = v", title)
        page.get_by_role("button", name="模拟提交").click()
        assert page.locator("body").get_attribute("data-result") == "simulated"
        assert seen == [draft["url"]], seen
        browser.close()
    print("PASS: 5 verified fields, preserved edits and consent, isolated local receipt, zero live requests.")


if __name__ == "__main__":
    exercise()
