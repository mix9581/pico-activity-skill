**把下面这句话发给能安装 Skill 的 AI**

> 请从 https://github.com/mix9581/pico-activity-skill 安装 PICO 活动助手 pico-activity，完整安装 skills/productivity/pico-activity 文件夹。先运行离线 demo 验收，再同步活动。问我是否需要保存个人资料和每日提醒，不要直接提交任何表单。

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
