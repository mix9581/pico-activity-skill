# PICO 活动助手 · pico-activity

给使用 PICO Space Pro 的玩家和创作者。问一句“今天我能参加什么”，查看原帖、报名表、视频要求和最晚行动日期。发完作品，把链接交给助手，它会对照投稿表和回传时间，按你核实的播放量估算奖励。

[查看活动和投稿入口](ACTIVITIES.md) · [安装与常见问题](docs/productivity/pico-activity.md) · [验证记录](docs/verification.md) · [维护活动库](MAINTAINING.md)

[v1.1.0 发行包](https://github.com/mix9581/pico-activity-skill/releases/tag/v1.1.0) 支持安装引导和提醒交接。旧版仍能同步国内活动，升级技能后才能使用新功能。

这是独立的中文社区项目，与 PICO 官方无隶属关系。公开规则有变动时，以活动原帖和当前问卷为准。

## 安装

**把下面这句话发给能安装 Skill 的 AI**

> 请从 https://github.com/mix9581/pico-activity-skill 安装 PICO 活动助手 pico-activity，完整安装 skills/productivity/pico-activity 文件夹。装好就在这次对话里启动引导，问我保存哪些资料、每天几点和在哪儿提醒。经我同意再帮我配置定时并试发一条。不要代我交表或发布反馈。

想手动导入，可以下载 [ZIP 技能包](https://github.com/mix9581/pico-activity-skill/releases/latest/download/pico-activity.zip) 或 [Kimi 技能文件](https://github.com/mix9581/pico-activity-skill/releases/latest/download/pico-activity.skill)。只安装一次即可。活动数据在查询和每日检查时更新。

支持 Agent Skills 且有 Node.js 的环境可在目标项目中运行以下命令，按界面选择客户端和安装范围。

```sh
npx skills add mix9581/pico-activity-skill --skill pico-activity
```

Claude Code 也可以用仓库内的插件市场作为备用入口。

```sh
claude plugin marketplace add mix9581/pico-activity-skill
claude plugin install pico-activity@pico-activity-market
```

### 各个客户端怎么选

| 环境 | 安装方式 | 状态 |
| --- | --- | --- |
| Kimi Work | 在聊天中给出仓库地址，或在桌面技能页上传上方技能文件。[官方说明](https://www.kimi.com/features/skills) | 此次桌面端停在登录页 |
| Kimi Code CLI | 项目内放在 `.agents/skills/pico-activity/`，或使用用户技能目录。[官方说明](https://www.kimi.com/code/docs/kimi-code-cli/customization/skills.html) | 本机 CLI 实测通过 |
| DeepSeek Harness | 在项目根目录放入 `.agents/skills/pico-activity/`，打开该项目的新会话 | 本机 headless 实测通过 |
| Antigravity | 使用项目 `.agents/skills/pico-activity/` 或全局 `~/.gemini/config/skills/pico-activity/`。[官方说明](https://antigravity.google/docs/skills/) | 本机 CLI 实测通过 |
| WorkBuddy | 技能页点「添加技能」再点「上传技能」，选择 ZIP 包。[官方说明](https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/FAQ) | 提供适配说明 |
| Codex | 让技能安装器从上方仓库的 `skills/productivity/pico-activity` 安装，或复制到 `~/.agents/skills/pico-activity/` | 已实测通用安装、首次建档与私聊试收 |
| Claude Code | 使用上面的通用安装或插件市场 | 已校验两个插件清单 |
| 其他支持 SKILL.md 的助手 | 导入完整文件夹。没有脚本环境时可直接查询[活动清单](ACTIVITIES.md) | 能力取决于客户端 |

手动解压后，目标目录下应直接看到 `SKILL.md`、`data/`、`scripts/` 和 `references/`。不要只复制一份说明。若未发现技能，打开新会话或重新加载客户端。[在 GitHub 搜索 PICO 活动 Skill](https://github.com/search?q=PICO%20%E6%B4%BB%E5%8A%A8%20Skill&type=repositories) 时请认准维护者 mix9581。只搜中文名能否命中由各平台收录情况决定，分享时请带上完整仓库地址。

## 第一次使用

通过上面的安装口令请 AI 在安装后立即开始。只导入压缩包的客户端可能要重新加载，在首次调用技能时才能提问。可以说「启动 PICO 活动助手」。支持定时、能访问本机档案并向本人私聊投递的客户端，可以在你选好时间、明确同意后由 AI 直接配置。你无需编写定时命令。

- **可跳过建档**。只记机型也能用。重开对话后仅追问需要的资料。
- **可只试收一次**。选每天提醒后，助手应回读真实任务、核对时区和下次运行，再单独验证试收。只看到「待宿主配置或核验」时，不保证每天自动送达。
- **可随时改动**。说「改成每天晚上八点」「暂停提醒」「恢复提醒」或「关闭提醒」。默认有变化才提醒，也可以要求每日奖励摘要。
- **遇到问题**。助手先排查，再询问你是否愿意在 [GitHub Issues](https://github.com/mix9581/pico-activity-skill/issues) 反馈。先展示公开内容和发布位置，逐次同意后才发帖或留言。GitHub 账号本身公开。详见[反馈流程](skills/productivity/pico-activity/references/feedback.md)。

## 从第一次查询到领奖

1. **查活动**。说“我的设备是 PICO Space Pro，哪些活动最晚今天要开始？”助手会区分进行中、预告、待核实和已结束的项目。已公布的投稿表与回传表分别列出。
2. **一次建档**。说“带我找 UID，记住我的机型和常用平台”。用户确认后按需保存 PICO UID、PICO 昵称、论坛昵称、机型、创作者账号和常用平台。可以跳过或删除。
3. **接收提醒**。说“每天北京时间 9 点检查新活动，提前七天提醒我，顺便估算已有作品的奖励”。AI 在客户端支持且获授权时直接配置和核验。[提醒模板和去重说明](skills/productivity/pico-activity/references/reminders.md) 可直接使用。安装 Skill 本身不会让关机的电脑自动推送。
4. **回填投稿**。发来作品链接和发布时间。助手确认规则、预览表单、提示漏项。获准后可在有浏览器能力的环境内协助预填。最终发布和提交分别确认。
5. **回传和领取**。按平台核对播放量、观察时间和截图。助手提示什么时候可以回传、差多少播放升档、获奖后何时领取。卡、现金、积分和按作品归集的基金分别显示。

只做信息查询和参与手续。选题、脚本、拍摄、剪辑和推广文案由创作者自己决定。

## 在本机验证

在完整技能文件夹内运行。核心功能只需要 Python 3.9 以上标准库，Windows 也可使用 `py -3`。

```sh
python -X utf8 scripts/pico.py --offline --json demo
python -X utf8 scripts/pico.py welcome
python -X utf8 scripts/pico.py sync
python -X utf8 scripts/pico.py list
python -X utf8 scripts/pico.py show unbox
```

演练用虚构资料和固定时间，在临时目录模拟打卡提醒、补表、回传、领奖。没有实际奖金或真实投稿。真实查询使用北京时间。完整命令见[操作手册](skills/productivity/pico-activity/references/commands.md)。

## 数据和隐私

- 活动资料由维护者统一更新 [JSON 数据](skills/productivity/pico-activity/data/activities.json)。同步时客户端仅请求 GitHub 的固定公共地址，核验失败会保留已通过检查的本地版本并显示提示。规则数据同步不会自动安装或执行远程程序。
- 首选 GitHub Raw，失败时再试 GitHub API。匿名 API 可能被限流。若两者都不可用，先用 `--offline list` 看已核验的本地快照或查阅[网页清单](ACTIVITIES.md)，恢复联网后重新 `sync`。无需提供 GitHub 密码或令牌。
- 默认档案位于本机 `~/.pico-activity/private.sqlite3`。数据库没有额外加密。使用共享设备、云端运行器或多人聊天前，先核实可见范围。用户本人同意后才查看原值或将资料填入第三方表单。请勿在 Issue 中贴 UID、作品链接、截图或账户凭据。
- 多个客户端在同一个系统账号、同一个本地目录下可共用记录。云端和不同电脑之间不会自动同步私人数据。只建议一个宿主负责定时发送。

## User-invoked

暂无仅限用户显式触发的技能。

## Model-invoked

- [pico-activity](skills/productivity/pico-activity/SKILL.md) 引导建档和提醒设置，跟踪 PICO 活动、报名投稿、回传与领奖，协助反馈。
