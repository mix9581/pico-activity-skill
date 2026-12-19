// Check only public form headings, labels, availability notices and submit button state.
const space = globalThis.picoPublicSpace
const current = (await listTaskSpaces()).find(s => s.name === space)
if (!space?.startsWith("PICO 活动维护") || current?.ownership !== "agent") {
  throw new Error("需要本次巡查自己的任务空间")
}
const task = await useTaskSpace(space)
const tab = (await task.tabs()).find(t => t.label === "p1")
if (!tab || tab.openedBy === "unknown") throw new Error("不操作用户标签页")
const page = task.page("p1")
const {readFile} = await import("node:fs/promises")
const feed = new URL("../skills/productivity/pico-activity/data/activities.json", import.meta.url)
const forms = Object.entries(JSON.parse(await readFile(feed, "utf8")).forms)
if (!forms.length || forms.length > 30) throw new Error("请先核对公开表单清单")
const states = {}
for (const [name, form] of forms) {
  if (!/^[a-z][a-z0-9_]{0,39}$/.test(name) ||
      !/^https:\/\/bytedance\.larkoffice\.com\/share\/base\/form\/[A-Za-z0-9]+$/.test(form.url)) {
    throw new Error("仅检查公开表单")
  }
  states[name] = "unknown"
  try {
    await page.goto(form.url)
    if ((await page.url()).split(/[?#]/)[0] !== form.url) continue
    await page.waitForFunction(() => {
      if ([...document.querySelectorAll("button")].some(b => b.innerText.trim() === "提交")) return true
      return [...document.querySelectorAll('[role="alert"], [role="status"]')].some(e =>
        /停止收集|已结束|无法提交|已截止/.test(e.innerText))
    }, undefined, {timeout: 7500}).catch(() => {})
    const expected = {url: form.url, title: form.title, labels: Object.values(form.fields)}
    states[name] = await page.evaluate(({url, title, labels}) => {
      if (location.origin + location.pathname !== url) return "unknown"
      const norm = t => t.toLowerCase().replace(/[\s:：]/g, "")
      const fields = labels.map(norm)
      const found = new Set()
      let heading = norm(document.title).includes(norm(title))
      let restricted = false
      let closed = false
      const scan = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
      while (scan.nextNode()) {
        const node = scan.currentNode
        const parent = node.parentElement
        if (!parent || parent.closest('input,textarea,select,script,style,[contenteditable],[role="textbox"],[hidden]') ||
            !parent.getClientRects().length) continue
        const t = node.nodeValue.trim()
        if (!t) continue
        if (norm(t).includes(norm(title))) heading = true
        if (/不在填写有效期内|尚未开始收集/.test(t)) restricted = true
        if (/该(?:问卷|表单)已(?:停止收集|暂停收集|结束|关闭)|^已停止收集$/.test(t)) closed = true
        for (const key of fields) if (norm(t).includes(key)) found.add(key)
      }
      if (!heading) return "unknown"
      if (restricted) return "outside"
      if (closed) return "closed"
      if (fields.some(key => !found.has(key))) return "labels"
      const button = [...document.querySelectorAll("button")].find(b =>
        b.innerText.trim() === "提交" && b.getClientRects().length)
      if (!button) return "unknown"
      return button.disabled || button.getAttribute("aria-disabled") === "true" ? "disabled" : "visible"
    }, expected)
  } catch {
    // No inference about the submission period from a failed read.
    states[name] = "unknown"
  }
}
console.log("PICO_FORM_STATUS " + JSON.stringify(states))
