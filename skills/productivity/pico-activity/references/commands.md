# 操作手册

脚本只用 Python 3.9 以上标准库。从 Skill 目录执行 `python -X utf8 scripts/pico.py --help`。也可用脚本绝对路径。Windows 常见命令为 `py -3 -X utf8`，macOS 或 Linux 常用 `python3`。参数顺序为全局选项、子命令、子命令参数。

| 命令 | 用途 |
| --- | --- |
| `--json welcome`、`--json setup` | 引导进度与脱敏资料、按用户选择写入。具体 JSON 见[提醒与交付](reminders.md) |
| `--json handoff`、`--json bind` | 与授权宿主交接、登记实际回读的任务信息 |
| `--json notify --trial`、`--json notify --request 版本` | 用户要求的单次试收、检查当前版本的定时投递。实际发出才 ack |
| `--json feedback prepare`、`feedback discard 草稿号` | 查重并预览、放弃反馈。详见[反馈处理](feedback.md) |
| `--json sync` | 拉取最新活动并显示 revision、核验日、来源和 warning。synced 为 false 时只使用了本地数据 |
| `list`、`list --international`、`list --all`、`show unbox` | 国内、含海外、含归档的清单、单活动详情 |
| `profile`、`save` | 查看脱敏档案和缺项、合并标准输入的 JSON 对象 |
| `put unbox a1` | 合并标准输入中的记录，活动内的代号 a1 自行设定，不放真实姓名或手机号 |
| `preview unbox a1`、`preview unbox a1 --report` | 生成投稿或截图回传草稿。经本人授权才加 `--reveal` |
| `sources unbox a1` | 查看该条记录的各平台播放量、观察时间和截图状态。经本人明确授权后加 `--reveal` 取回作品地址 |
| `summary` | 根据已记录数据给出条件估算和实际到账记录，不主动抓取个人页面 |
| `--json daily`、`ack 批次号` | 检查所有新事项、确认本批已送达。详见[提醒说明](reminders.md) |
| `--offline demo` | 临时目录模拟全过程，和用户真实档案隔离 |
| `forget profile --confirm`、`forget unbox a1 --confirm`、`forget all --confirm` | 用户明确要求时删除本地档案、一条记录或全部数据。先说明影响并核实对象 |

全局选项 `--offline` 禁止在线同步，`--json` 返回结构化结果，`--home 目录` 设置本地私有目录。默认位置为 `~/.pico-activity/private.sqlite3`。演练可在另一个全新的临时目录下使用 `--at 2026-12-17T12:00`，不要在真实档案目录里模拟时间。

## 输入

以下为不可投稿的虚构值。save 和 put 只接受 UTF-8 JSON 标准输入。请通过可保密的管道或宿主提供的安全输入方式传入，勿把个人原值放入命令行、共享对话、公开仓库或永久日志。Windows PowerShell 5 如出现中文乱码，先把当前会话的 `$OutputEncoding` 设为 UTF-8。

```json
{"uid":"000000000","pico_name":"演练昵称","forum_name":"演练论坛名","device":"PICO Space Pro","creator":"示例创作者","platforms":["bili","douyin"],"accounts":{"bili":"演练账号"}}
```

平台代码为 douyin 抖音、bili B站、red 小红书、wechat 微信视频号、wechat_article 微信公众号。既有字段可传 null 清空，或只写新增项。

```json
{"stage":"published","title":"演练稿","post":"https://bbs.picoxr.com/post/000000","seconds":185,"channels":{"bili":{"url":"https://www.bilibili.com/video/DEMO_ONLY","published":"2026-12-17T10:00","views":950}}}
```

按平台合并更新，`{"channels":{"bili":{"views":1000}}}` 自动记当前观察时间。补录历史数据可传 observed。数量为整数，时间按北京时间 YYYY-MM-DDTHH:MM。必要时单独记录 work_id、images、featured、proof_ready，或每个平台的 proof 和 reported。凭证字段只存布尔状态。圣诞作品全渠道已核实的合计用 entry_views，非个人单条视频播放量。打卡日期传已有全部有效日期，如 `{"days":["2026-12-17","2026-12-18"]}`，不自行假设看够了时长。

## 进度

- draft 准备中，published 已发布待填表。选择不参与可建一条 skipped 记录，清除它即可恢复该活动提醒。无表单的活动按实际参加事实登记。
- submitted 已成功报名或投稿，reported 已全部回传，awarded 已获奖，paid 已到账。这些进度只记录已经发生的事实。看到成功回执时传 `"evidence":"receipt"`，用户明确告知完成时传 `"evidence":"user"`。不能为通过检查虚构证据。
- 可用 `{"stage":"submitted","evidence":"user","submitted_on":"2026-12-17"}` 补记。未指定日期时默认今天，历史投稿务必补真实日期。获奖时加 `"claim_by":"2027-02-23"` 等已知的最后领奖日。paid 需加 received，内容仅含金额、积分或奖品。
- 同月低播放参与奖按本机已登记的投稿顺序试算，缺少记录会影响额度判断。VibeLab 体验奖按已提交且有 work_id 的独立条目合计，不能把同一合计乘以稿件数。所有估算都须复核资格和官方结果。
