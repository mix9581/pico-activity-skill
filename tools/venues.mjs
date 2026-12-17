// Read only city and store lists in the existing public-source browser space.
const name = globalThis.picoPublicSpace
const space = (await listTaskSpaces()).find(s => s.name === name)
if (!name?.startsWith("PICO 活动维护") || space?.ownership !== "agent") {
  throw new Error("未持有本次巡查的任务空间")
}
const task = await useTaskSpace(name)
const tab = (await task.tabs()).find(t => t.label === "p1")
if (!tab || tab.openedBy === "unknown") throw new Error("不操作用户标签页")
const page = task.page("p1")
const entry = "https://booking.picoxr.com/booking"
async function openCities() {
  await page.goto(entry)
  await page.waitForFunction(() => document.body.innerText.includes("选择预约城市") &&
    [...document.querySelectorAll("button")].some(b => /^[\u4e00-\u9fff]{1,10}市$/.test(b.innerText.trim())),
    undefined, {timeout: 8000})
  if ((await page.url()) !== entry) throw new Error("预约页入口变化")
  return page.snapshot({scope: "full_page"})
}
let snapshot = await openCities()
const cities = await page.evaluate(() => [...document.querySelectorAll("button")]
  .map(b => b.innerText.trim()).filter(s => /^[\u4e00-\u9fff]{1,10}市$/.test(s)))
if (!cities.length || cities.length > 30 || new Set(cities).size !== cities.length) {
  throw new Error("选城列表待核")
}
const results = {}
for (const city of cities) {
  if (city !== cities[0]) snapshot = await openCities()
  if (!snapshot.includes(city) || !snapshot.includes("下一步")) throw new Error("选城控件变化")
  await page.click('loc=role:button[name="' + city + '"]')
  if ((await page.url()) !== entry || !await page.evaluate(() => document.body.innerText.includes("选择预约城市"))) {
    throw new Error("离开选城页，停止只读核对")
  }
  await page.click('loc=role:button[name="下一步"]')
  // Never select a store, time slot, account or form. Do not retain contacts or addresses.
  const loaded = await page.waitForFunction(() => document.body.innerText.includes("选择预约门店") &&
    document.body.innerText.includes("营业时间"), undefined, {timeout: 8000}).catch(() => false)
  if ((await page.url()) !== entry) throw new Error("门店列表入口变化")
  results[city] = loaded ? await page.evaluate(() => {
    const lines = document.body.innerText.split("\n").map(s => s.trim()).filter(Boolean)
    const names = lines.flatMap((text, i) => /^详细地址[:：]/.test(text) && i ? [lines[i - 1]] : [])
    if (!names.length || names.length !== lines.filter(s => s.startsWith("营业时间")).length) return null
    const popups = names.filter(s => /快闪|巡展|体验展|体验会|pop[- ]?up/i.test(s))
    if (popups.some(s => !/^[\u4e00-\u9fffA-Za-z0-9 ·（）()&.-]{2,60}$/.test(s) || /\d{6}/.test(s))) return null
    return {count: names.length, popups}
  }) : null
}
console.log("PICO_VENUES_JSON " + JSON.stringify(results))
