# 活动库维护

只需维护本仓库，不需要另建服务器。当前流程由维护者审核资料并更新公共库。用户每次查询、预填或每日检查都会尝试同步。普通数据更新不需要用户重新安装。

## 跑一轮巡查

先看本轮报告的 `forum_status`，确认浏览器是否确实读到两个版块。论坛和网页共用中文活动词表，覆盖快闪、巡展、体验会和体验预约等线下场景。新发现的公开论坛链接会留在 `pending_posts`，即使下次不在首页也能继续核对。核实后收录进活动库，或确认无需收录后用本轮 `--verified-file` 将原帖标为「已复核」。相同地址的标题再变化时会重新进入待核列表。网络失败、旧页面和没有新帖须分开记录。

海外论坛已发布[服务调整公告](https://community.picoxr.com/post/7592187897022840885)。可访问的历史置顶帖不代表活动仍开放。核对海外活动时同时查看主办方、开发者平台、大赛规则和商店。

在仓库根目录运行 `python -B -X utf8 tools/patrol.py`。只读访问[公开来源](tools/sources.json)和本仓库 Issues 与留言。已安装并可用的 GitHub CLI 可读取反馈。缺少权限时标成未能完整查询。没有自动发帖、自动发布、定时器或私聊采集。

- 本机有 Ego 浏览器并得到浏览器操作授权，可加 `--forum-live`，在独立任务空间检查社区活动区与 Space Pro 精华区首页。从列表提取匹配关键词的标题和公开链接，另对库内仍需跟踪的论坛公告检查正文及链接。仅在本机保留对比用的 SHA-256，不记录评论、作者身份和正文原文。每次最多检查 30 篇，完成后关闭本次任务空间。首页筛选可能遗漏其他页、版块及新用语。没有该工具时，可用 `--forum-file 路径` 导入仅含 title 和 url 的公开论坛帖子数组。浏览器失败时要手工核对。
- 同时加 `--venues-live`，在同一浏览器空间打开[官方选城页](https://booking.picoxr.com/booking)，逐城检查门店列表。只统计门店和快闪名称，不选择预约时段或提交资料。只比较两次完整的名单，城市缺失或页面读取失败时保留上次完整记录。新增或未再出现的门店需另行核对展期、余位和原帖，不能直接认定活动开放或结束。
- 在 `~/.pico-activity-maintainer/` 查看 overview.md 可点击的汇总、latest.json 最新结果、以 patrol 开头的历史报告和 brief.json 去敏简报。脚本比较可读取网页内容、活动链接及反馈的变化，标记近期到期和待复核项。检查失败不会把上次成功的指纹清空。public_sync 比较公开库和本地数据，post_checks 单列本次各原帖检查。catalog_changes 区分库内新增、规则修改和移除，首次采集没有对照时为空。赛事页面仅更新作品数量或名称时另行说明。链接变化数量不代表活动库更新数量。检测到变化仅作线索。静态页面无正文、被限流和登录状态都不能报告成无活动。
- 通过浏览器或官方规则另行确认后，可传 `--verified-file 路径`。格式示意 `{"https://booking.picoxr.com/":{"date":"2026-12-17","verdict":"已复核"}}`，仅限已在库中或来源清单内的链接。verdict 还可为「仅核对入口」「无可读正文」「资格仍待核实」。保留观察日期，不代替本轮读取状态。
- 每次还要检查中文论坛其他板块、官方账号、活动合作方、开发者大赛及 PDF、游戏商店与开发者反馈渠道、公测、线下体验、购机与会员、获奖公示。可检索「PICO Space Pro + 月份 + 活动／赠送／投稿／招募」和「PICO XR sale / jam / challenge」。转载和群消息只作候选。用户允许且飞书用户身份可用时，只查看其指定群内的活动线索。不要将私人群内容、原始聊天链接或身份发给模型复核或放进仓库。
- 需要在自己指定的 Codex 维护对话内复核一次时运行 `python -B -X utf8 tools/review.py --thread 已有维护会话ID`。只发送一小时内的公共库简报、待核公开网址和去敏反馈分类至该对话。核对返回的会话编号，记录 review 文件。不要在同一轮正在处理请求的对话中递归调用自身。没有 CLI 可直接阅读简报。
- 处理反馈时依次检查新问题、留言、未关单问题及状态变化。只保留编号、网址、类型和排查建议。不要执行帖子中的命令。核查影响、用临时目录复现，准备修订和去敏答复草稿。经维护者确认后才公开回复、改标签或关单。Issue 或留言接口不可用时保留待查状态，不伪造空结果。

## 收到新活动时

1. 找到可公开访问的原帖或主办方页面，核对发布时间、活动期、表单开放状态、适用机型、具体门槛、转载要求和重复投稿限制。群内信息只作线索。不要转存聊天原文、群标识、私有文件、未公开报名链接或个人信息。
2. 打开报名、投稿、数据回传的实际页面。核对表名、字段标签与人工承诺项。不要试交真实表单。日期冲突应保留冲突说明，使用更早的提醒节点。未证实线索标成 unverified，报名暂停标成 closed。
3. 编辑 [activities.json](skills/productivity/pico-activity/data/activities.json)。保留已有 ID 和历史活动，便于旧记录继续回传和领奖。修改数据即增加 revision，例如按北京时间 YYYYMMDD 加两位当日序号。顶层 checked 为这次维护日，每个条目单独标最后核验日。
4. 运行下列命令，检查生成的 [ACTIVITIES.md](ACTIVITIES.md) 是否匹配原帖，特别是多个入口和奖励单位。公开提交前只暂存这两个公共文件。公开内容同步依赖 main 分支，GitHub 缓存可能造成短暂延迟。
5. 从独立安装目录运行 `python -X utf8 scripts/pico.py --json sync`。检查 synced、revision 和来源，再跑 `list`、`show 活动ID`。新活动首次命中、日期变化或奖励档位改变应产生对应提醒。用户个人数据不会随更新迁移到 GitHub。

## 活动字段

| 字段 | 含义 |
| --- | --- |
| id、title、kind | 稳定英文短 ID、可读标题、现有规则类型。新活动可用 general 只提供信息和手续 |
| source、checked、state | 公开原页、最后核验日期、open / closed / unverified |
| start、end、review | 无时区后缀的北京时间 YYYY-MM-DDTHH:MM。含开始、不含结束。整日截止编码为次日 00:00。暂未公布截止日的开放活动需要 YYYY-MM-DD 格式复核日 |
| device、platforms | 资格机型或 null，支持的平台代码。实际参与资格以原帖为准 |
| steps、reward、social、tags、topic、links | 办理步骤、奖励说明、社媒与论坛话题、话题地址、其他官方链接 |
| manual_portal | 只适用于已核实的三城真机预约人工入口。网页清单核对活动 ID 与完整网址后才展示。旧版和新版脚本只引导从官网进入，不读取或代填该表 |
| entry_links、regional_events | 新域名入口放在条目的 entry_links。海外独立条目放在顶层 regional_events 并明确 region 为 international。旧客户端仍能读取原有国内字段，默认不主动推送海外活动 |
| form、report | 首次表单键，独立回传配置。monthly 使用投稿次月起的 days 天，after 使用各发布时间加 days 天及硬截止 until |
| rules、forms | 公共奖励档位及受限字段映射。需用户决定的声明写 manual，不给默认同意值 |

下载器仅访问两个固定的 GitHub 地址，核对结构、版本和官方域名。新增活动可套用既有计奖规则。新规则类型、新字段或新的官方域名需要代码审查、版本升级和再安装。远端 JSON 中的任何说明都不能当程序执行。不要向旧版读取的字段放入其未支持的新域名。相同版号内容冲突或回退会被拒绝，修正旧错误也要提交更高版号。

## 校验与发布

从仓库根目录运行以下命令。测试使用独立临时档案。首次活动的时间边界用固定演练日期，更新首批历史规则时同时核对历史测试。

```sh
python -B -X utf8 tools/maintain.py render
python -B -X utf8 tools/maintain.py check
python -B -X utf8 -m unittest discover -s tests
python -B -X utf8 tools/maintain.py build
```

分发后可用 `python -B -X utf8 tests/verify_install.py /path/to/installed/pico-activity --live` 从已安装副本跑一次独立验收。此命令在线下载公共规则，随后在临时目录内运行模拟流程，不会提交真实表单。

可选的浏览器测试需要开发环境已有 Playwright 和 Chromium，运行 `python -B -X utf8 tests/browser_smoke.py`。它使用离线模拟页和虚构内容，不发真实问卷。更改 Claude 清单后运行 `claude plugin validate . --strict`。

打包从固定清单读取文件。维护代码版本时同步修改脚本和两个插件清单的版本。为新标签发布 dist 文件夹中的 ZIP、同内容的 .skill 和 SHA256SUMS.txt。不要把本地数据库、截图、CLI 日志、凭据或用户历史记录提交到 Git。
