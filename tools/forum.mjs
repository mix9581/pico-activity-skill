// One read of two public PICO sections. Start only in an agent-owned task space.
// The launcher supplies a fresh task name in globalThis.picoPublicSpace.
const name = globalThis.picoPublicSpace
if (!name || !name.startsWith("PICO 活动维护")) throw new Error("缺少专用浏览器任务空间名称")
const terms = globalThis.picoForumTerms
if (!Array.isArray(terms) || !terms.length || !terms.every(t => typeof t === "string" && t.trim())) {
  throw new Error("缺少活动关键词，请使用维护入口")
}
const existing = (await listTaskSpaces()).find(s => s.name === name)
if (existing && existing.ownership !== "agent") throw new Error("任务空间由用户掌控，停止检查")
const task = existing ? await useTaskSpace(name) : await createTaskSpace(name)
const p = task.page("p1")
if ((await task.tabs()).find(t => t.label === "p1")?.openedBy === "unknown") {
  throw new Error("不操作用户标签页")
}
const pages = [
  "https://bbs.picoxr.com/category/152?filter=0&page=1&size=20&sort=1",
  "https://bbs.picoxr.com/category/7714596563406585907?filter=1&page=1&size=20&sort=1"
]
const groups = []
for (const url of pages) {
  await p.goto(url)
  await p.waitForFunction(() => Boolean(document.querySelector(".post-title")), undefined, { timeout: 10000 })
  const rows = await p.evaluate(words => {
    const cards = [...document.querySelectorAll(".post-title")].slice(0, 40)
    const posts = cards.map(node => ({
      id: node.closest("[data-content-id]")?.dataset.contentId,
      title: (node.title || node.innerText).trim().replace(/\s+/g, " ").slice(0, 96)
    })).filter(x => /^\d{16,22}$/.test(x.id) && x.title)
    if (!posts.length) throw new Error("未读到论坛帖子编号和标题")
    return posts.filter(x => words.some(word => x.title.includes(word)) && !/[<>@]|\d{7,}/.test(x.title))
      .map(x => ({title: x.title, url: "https://bbs.picoxr.com/post/" + x.id}))
  }, terms)
  groups.push(rows)
}
const reports = {}
const {createHash} = await import("node:crypto")
for (const id of globalThis.picoRuleIds || []) {
  if (!/^\d{16,22}$/.test(id)) throw new Error("只检查已知公开帖")
  const url = "https://bbs.picoxr.com/post/" + id
  reports[url] = null
  try {
    await p.goto(url)
    await p.waitForFunction(() => Boolean(document.querySelector(".community-post-detail article")?.innerText?.trim()), undefined, {timeout: 7000})
    const fields = await p.evaluate(() => {
      const body = document.querySelector(".community-post-detail article")
      const text = body.innerText.replace(/\s+/g, " ").trim()
      return [text, [...body.querySelectorAll("a[href]")].map(a => a.href)]
    })
    if (fields[0].length > 110) reports[url] = createHash("sha256").update(JSON.stringify(fields)).digest("hex")
  } catch {
    // Leave this source unresolved. It must never be treated as unchanged.
  }
}
console.log("PICO_PUBLIC_JSON " + JSON.stringify({groups, reports}))
