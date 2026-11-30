# 🩻 代码 X 光透视报告：`wechat_AI_assistant/chairman_assistant/src`

- **扫描目标**：`/Users/john/Desktop/agentic_learning/wechat_AI_assistant/chairman_assistant/src`
- **复跑命令**：`python3 wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py wechat_AI_assistant/chairman_assistant/src`

```text
====================================================================================
🗺️  项目目录 X 光地图：/Users/john/Desktop/agentic_learning/wechat_AI_assistant/chairman_assistant/src
📊 共扫描 16 个核心源码/网页文件，总计 11191 行
====================================================================================

🚪 入口文件（程序从这里启动或接请求）
  · wechat_assistant/web/static/index.html            2803 行 | （网页前端页面）
  · wechat_assistant/web/app.py                        794 行 | Embedded FastAPI Chief-of-Staff Cockpit Web App & WeCom HTTPS Callback…
      └─ 调用了：config, graph, mail_poller, wecom_gateway, schemas, db +2

🔴 红区核心（数据结构 / 提示词 / 安全门禁，先看！）
  · wechat_assistant/schemas.py                        338 行 | Core Pydantic v2 domain schemas for the Chief-of-Staff workflow (v2.0 …
  · wechat_assistant/prompts/system_prompts.py          75 行 | Centralized v3.0 Single-Brain Flagship Agent prompts (Model-First, Pla…
  · wechat_assistant/tools/guard.py                     56 行 | Ch.18 tool permission guard enforcing human approval tokens on state m…

⚙️ 总开关配置（环境变量、阈值、名单）
  · wechat_assistant/config.py                         501 行 | Runtime configuration, Shanghai timezone helpers, secret leak guard, c…

🧠 核心流程编排 / 业务引擎
  · wechat_assistant/graph.py                         1615 行 | v3.0 Single-Brain Flagship Agent (Model-First, Plan A) over a 3-node L…
      └─ 调用了：config, context_assembler, critic_rules, system_prompts, schemas, db +5

🔌 外部对接 / 数据落盘 / 报告输出
  · wechat_assistant/storage/db.py                    1749 行 | Lightweight SQLite 3-layer memory store, dynamic priority engine, work…
      └─ 调用了：config, schemas
  · wechat_assistant/intake/mail_poller.py            1304 行 | Read-only Global/HK M365 Outlook Graph Mail hourly workday window poll…
      └─ 调用了：config, system_prompts, schemas, db, onedrive_tools

🧰 工具与辅助模块
  · wechat_assistant/intake/wecom_gateway.py           778 行 | WeCom Scheme B unified HTTPS callback, KF merged_msg sync, 8s quiet ag…
      └─ 调用了：config
  · wechat_assistant/context_assembler.py              403 行 | 4-layer Multi-Horizon Context Assembler for continuous & discontinuous…
      └─ 调用了：config, db, memory_tools
  · wechat_assistant/tools/onedrive_tools.py           300 行 | Group 4 21Vianet OneDrive Graph Client and pure Markdown 4-list board …
      └─ 调用了：config, schemas, db
  · wechat_assistant/storage/extractors.py             229 行 | Page-level document text extractors for PDF, Word, Excel, ZIP, CSV/tex…
  · wechat_assistant/nodes/critic_rules.py             138 行 | v3.0 Pure Objective Chassis Guardrails (Model-First, zero false-positi…
      └─ 调用了：schemas
  · wechat_assistant/tools/schedule_tools.py            64 行 | Group 2 Scheduling Tools: deterministic business dates and daily sched…
      └─ 调用了：db
  · wechat_assistant/tools/memory_tools.py              44 行 | Group 1 Memory Tools: hybrid FTS5+LIKE search, cited page reading, and…
      └─ 调用了：db

💡 建议阅读顺序：按上面分组从上往下看 —— 先看 🚪入口 → 再看 🔴红区 → 再看 ⚙️配置 → 最后按需追进 🧠核心流程。
```
