// Home page campaigns may live only in a pinned post on a hot topic page.
const name = globalThis.picoPublicSpace
const current = (await listTaskSpaces()).find(s => s.name === name)
const words = globalThis.picoForumTerms
if (!name?.startsWith("PICO 活动维护") || current?.ownership !== "agent" || !Array.isArray(words)) {
  throw new Error("请使用本轮巡查自己的任务空间")
}
const task = await useTaskSpace(name)
const tab = (await task.tabs()).find(t => t.label === "p1")
if (!tab || tab.openedBy === "unknown") throw new Error("不操作用户标签页")
const page = task.page("p1")
await page.goto("https://bbs.picoxr.com/")
await page.waitForFunction(() => !!document.querySelector(".community-hot-topic-name"), undefined, {timeout: 9000})
const topics = await page.evaluate(() =>
  [...document.querySelectorAll(".community-hot-topic-name")].slice(0, 10).map(node =>
    node.closest(".community-hot-topic-item")?.className.match(/(?:^|\s)community-hot-topic-item-(\d{16,22})(?:\s|$)/)?.[1] || null))
const posts = []
let read = 0
for (const id of new Set(topics)) {
  if (!id || !/^\d{16,22}$/.test(id)) continue
  try {
    const url = "https://bbs.picoxr.com/topic/" + id + "?filter=3"
    await page.goto(url)
    if (await page.url() !== url) continue
    await page.waitForFunction(() => !!document.querySelector(".post-title"), undefined, {timeout: 8000})
    const pinned = await page.evaluate(terms => {
      const result = []
      const cards = [...document.querySelectorAll(".post-title")].slice(0, 40)
      if (!cards.some(n => n.closest("[data-content-id]"))) throw new Error("未能识别帖子列表")
      for (const node of cards) {
        if (![...node.querySelectorAll(".post-tag")].some(t => t.innerText.trim() === "置顶")) continue
        const id = node.closest("[data-content-id]")?.dataset.contentId
        const title = (node.title || node.firstChild?.textContent || "").trim().replace(/\s+/g, " ").slice(0, 96)
        if (/^\d{16,22}$/.test(id) && terms.some(t => title.includes(t)) && !/[<>@]|\d{7,}/.test(title)) {
          result.push({url: "https://bbs.picoxr.com/post/" + id, title})
        }
      }
      return result
    }, words)
    read++
    posts.push(...pinned)
  } catch {
    // A missing topic is counted as unread. Keep other verified leads.
  }
}
console.log("PICO_TOPICS " + JSON.stringify({count: topics.length, read, posts}))
