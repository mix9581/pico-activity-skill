// Only close agent-owned tabs created for this one public check.
const name = globalThis.picoPublicSpace
if (!name || !name.startsWith("PICO 活动维护")) throw new Error("任务空间不匹配")
const task = await useTaskSpace(name)
await task.finish({keep: []})
