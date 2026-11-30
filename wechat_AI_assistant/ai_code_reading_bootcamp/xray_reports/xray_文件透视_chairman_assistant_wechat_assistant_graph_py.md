# 🩻 代码 X 光透视报告：`wechat_AI_assistant/chairman_assistant/src/wechat_assistant/graph.py`

- **扫描目标**：`/Users/john/Desktop/agentic_learning/wechat_AI_assistant/chairman_assistant/src/wechat_assistant/graph.py`
- **复跑命令**：`python3 wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py wechat_AI_assistant/chairman_assistant/src/wechat_assistant/graph.py`

```text
==============================================================================
📄 文件：/Users/john/Desktop/agentic_learning/wechat_AI_assistant/chairman_assistant/src/wechat_assistant/graph.py
🏷️ 角色：🧠 核心流程编排 / 业务引擎 ｜ 共 1615 行
📝 职责：v3.0 Single-Brain Flagship Agent (Model-First, Plan A) over a 3-node L…
==============================================================================

📚 本文件用到的 Python 官方/第三方工具包（大白话中文词典，不怕英文单词）：
   · __future__ (annotations)       👉 【新语法兼容开关】允许写 str | None 等现代类型标注，不参与业务计算，读代码直接跳过
   · json                           👉 【JSON数据转换器】把 Python 字典转成网络通用的 JSON 文本（dumps），或反过来解析（loads）
   · logging                        👉 【运行日志记录仪】在后台记录程序干了什么、哪里报了警告（warning）或错误（error），方便排查故障
   · re                             👉 【正则表达式文本放大镜】按特定格式规律（如手机号、日期、网址接口）在长文本里精准搜索或替换
   · sqlite3                        👉 【本地轻量数据库】无需安装数据库软件，直接把所有业务表存进单个 .db 文件（如 app.db）并支持 SQL 查询
   · threading                      👉 【多线程并发锁】常用 Lock() 给数据库或共享变量加锁，防止两个请求同时改乱数据
   · uuid                           👉 【全球唯一编号生成器】生成一串绝不重复的随机 ID（如任务单号、消息追踪号）
   · weakref                        👉 【外部/系统工具库】提供底层通用能力支持
   · datetime (date, timedelta)     👉 【日期与时间日历】处理年月日（date）、具体时刻（datetime）、时区（timezone）和时间加减（timedelta）
   · pathlib (Path)                 👉 【文件与路径管家（Path）】用 `/` 直观拼接文件夹路径，并提供 .exists() 查存在、.read_text() 读文件
   · typing (Any, Callable, TypedDict) 👉 【类型标签贴纸（Any/Optional/Literal）】给变量贴上说明书标签，告诉读码人和 IDE 这里装的是什么类型的数据
   · langgraph.checkpoint.sqlite (SqliteSaver) 👉 【智能体状态机编排框架】把 AI 工作流画成“节点（干活步骤）+ 边（流转条件）”的受控流程图
   · pydantic (BaseModel, Field)    👉 【数据契约与安检门（BaseModel）】强行检查传入的数据字段对不对、类型合不合格，不合格当场拦截报错

🔗 本文件依赖了项目内这些模块（按 Cmd+点击 import 可跳转）：
   → wechat_assistant.config
   → wechat_assistant.context_assembler
   → wechat_assistant.nodes.critic_rules
   → wechat_assistant.prompts.system_prompts
   → wechat_assistant.schemas
   → wechat_assistant.storage.db
   → wechat_assistant.storage.extractors
   → wechat_assistant.tools.guard
   → wechat_assistant.tools.memory_tools
   → wechat_assistant.tools.onedrive_tools
   → wechat_assistant.tools.schedule_tools

📦 类 / 数据结构定义（共 3 个）：
   L57  -L60   (  4行) class EpisodeSummary(BaseModel)
       └─ Semantic rolling cross-day summary produced asynchronously.
   L63  -L89   ( 27行) class WorkflowState(TypedDict)
   L428 -L1615 (1188行) class ChiefOfStaffEngine
       └─ v3.0 Single-Brain Flagship Agent orchestrating DB, tools, OneDrive, an…
       · L434 -L458  [内部步骤] __init__()  — （无说明）
       · L460 -L462  [对外方法] close()  — Close the internal SQLite checkpointer connection cleanly.
       · L464 -L470  [内部步骤] _emit_progress()  — （无说明）
       · L473 -L483  [内部步骤] _cleanup_pending_files()  — （无说明）
       · L485 -L494  [内部步骤] _record_latest_call()  — （无说明）
       · L496 -L507  [内部步骤] _safe_sync_onedrive()  — （无说明）
       · L509 -L556  [内部步骤] _ingest_attachments_and_source()  — （无说明）
       · L560 -L590  [内部步骤] _record_turn_pair()  — （无说明）
       · L592 -L641  [内部步骤] _maybe_refresh_episode_summary()  — （无说明）
       · L645 -L704  [内部步骤] _node_context_intake()  — （无说明）
       · L708 -L944  [内部步骤] _node_flagship_brain()  — （无说明）
       · L948 -L1109 [内部步骤] _execute_direct_ops()  — （无说明）
       · L1111-L1315 [内部步骤] _node_action_executor()  — （无说明）
       · L1320-L1323 [内部步骤] _route_after_intake()  — （无说明）
       · L1326-L1330 [内部步骤] _route_after_brain()  — （无说明）
       · L1332-L1350 [内部步骤] _build_graph()  — （无说明）
       · L1354-L1481 [对外方法] commit_pending_proposal()  — Mint ApprovalToken, pass before_tool_callback, commit SQLite atomicall…
       · L1485-L1512 [对外方法] handle_incoming_turn()  — Unified thread-safe turn entry point.
       · L1514-L1615 [内部步骤] _handle_incoming_turn_inner()  — （无说明）

⭐ 顶层对外主函数（没有下划线开头，先看这些！共 2 个）：
   L95  -L120  (  26行) build_calendar_anchor_text()
       └─ Build deterministic calendar fact table so relative dates ('昨天'/'本周五'/…
   L182 -L306  ( 125行) format_decision_card()
       └─ Format a clean, concise v3.0 flat independent task-card HITL preview f…

🔧 内部小帮手函数（下划线 `_` 开头，主流程看懂前先跳过！共 7 个）：
   L150 -L154  (  5行) _short_ts()  — （无说明）
   L157 -L164  (  8行) _format_party_flow()  — （无说明）
   L167 -L179  ( 13行) _filter_real_citations()  — Keep only genuine document/email citations, stripping internal system …
   L309 -L325  ( 17行) _format_pure_fyi_message()  — Format a read-only pure-FYI mail/message summary without creating a bl…
   L338 -L353  ( 16行) _extract_trusted_mail_conv_map()  — Parse `MAIL-k -> conversationId` ONLY from trusted system metadata blo…
   L356 -L392  ( 37行) _backfill_mail_conversation_ids()  — Deterministically resolve `MAIL-k` refs and backfill real Graph `conve…
   L399 -L425  ( 27行) _emergency_button_decision()  — Pure single-button offline emergency controls (Model-First: ZERO natur…

💡 建议读法：先看上面的「⭐ 对外主函数」和「🌐 HTTP 接口」，在 IDE 里按 Cmd+G 跳过去，遇到不懂的小函数再按 F12 钻进去。
```
