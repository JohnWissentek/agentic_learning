# 微信 / 企业微信 AI 助理项目群（`wechat_AI_assistant`）

本目录统筹 3 个相互独立、平级管理的企业微信 / 微信生态 AI 自动化项目，以及 1 套结合本项目源码的离线读码实战营：

| 子目录 | 定位 | 部署主机 / 运行方式 | 入口文档 |
| :--- | :--- | :--- | :--- |
| [`chairman_assistant/`](chairman_assistant/README.md) | **个人 AI 董事长助理（v3.0 单脑旗舰 PMO 幕僚）**：微信双口回调、Outlook 只读整点汇总、OneDrive 私有库归档与内嵌项目管理驾驶舱 | 阿里云 `firematrix`（单进程 `wechat-agent.service`） | [README](chairman_assistant/README.md) |
| [`attendance_audit_integration/`](attendance_audit_integration/README.md) | **企业微信考勤与假期审计集成系统（v0.8.4 一阶段）**：企微打卡流水、5 类假勤审批、6 类汇报/签字现场报告与假期余额/倒休堆积审计（二阶段联动金蝶 Agent） | 阿里云共享机 `39.104.202.152`（Docker `wecom-attendance-app`） | [README](attendance_audit_integration/README.md) · [审计与升级方案](attendance_audit_integration/docs/AUDIT_AND_UPGRADE_PLAN.md) |
| [`wecom_report_agentic_analysis/`](wecom_report_agentic_analysis/docs/01_FEASIBILITY_AND_ARCHITECTURE_BLUEPRINT.md) | **企业微信工作汇报 Agentic 智能分析系统**：跨模板日报/现场技术支持报告抽取、结构化分析与自动化简报生成 | 独立项目（详见子目录文档） | [可行性与架构蓝图](wecom_report_agentic_analysis/docs/01_FEASIBILITY_AND_ARCHITECTURE_BLUEPRINT.md) |
| [`ai_code_reading_bootcamp/`](ai_code_reading_bootcamp/README.md) | **4 小时高铁实战营：零基础读懂自己的代码**：Antigravity IDE 原生读码武器、5 类入口地图、Python/网页语法速查词典、双项目跟车演练与离线「代码 X 光机」脚本 | 本机离线学习与实操 | [4 小时学习路线图](ai_code_reading_bootcamp/README.md) |

---

## 本地开发说明

- 每个子项目在各自目录内维护独立的 `.venv` 与 `.env`（均已被根仓库 `.gitignore` 忽略，禁止提交）。
- 根目录 [.vscode/settings.json](../.vscode/settings.json) 与 [pyrightconfig.json](../pyrightconfig.json) 已指向 3 个子项目的 `src/` 路径。
