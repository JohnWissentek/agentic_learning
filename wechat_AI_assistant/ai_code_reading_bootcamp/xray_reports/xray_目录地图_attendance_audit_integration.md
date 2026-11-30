# 🩻 代码 X 光透视报告：`wechat_AI_assistant/attendance_audit_integration/src`

- **扫描目标**：`/Users/john/Desktop/agentic_learning/wechat_AI_assistant/attendance_audit_integration/src`
- **复跑命令**：`python3 wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py wechat_AI_assistant/attendance_audit_integration/src`

```text
====================================================================================
🗺️  项目目录 X 光地图：/Users/john/Desktop/agentic_learning/wechat_AI_assistant/attendance_audit_integration/src
📊 共扫描 32 个核心源码/网页文件，总计 10993 行
====================================================================================

🚪 入口文件（程序从这里启动或接请求）
  · attendance_audit_integration/main.py               327 行 | （无说明）
      └─ 调用了：attendance_audit_integration, db, audit_engine, mail_sender, logger, wxbiz_msg_crypt
  · attendance_audit_integration/cli.py                193 行 | CLI 入口：供 Cron / 运维触发日周月审与库初始化。
      └─ 调用了：audit_engine, config, db, logger, schemas

🔴 红区核心（数据结构 / 提示词 / 安全门禁，先看！）
  · attendance_audit_integration/verifier.py           296 行 | 🔴 红区客观验钞机（阶段 3 纯函数安全门禁实现）。
      └─ 调用了：config, schemas
  · attendance_audit_integration/schemas.py            226 行 | 🔴 红区数据契约：考勤智能体工作流全链路强类型定义（Pydantic v2）。
  · attendance_audit_integration/prompts/audit_system.py    48 行 | 🔴 红区集中式系统提示词：考勤智能体阶段 2 案卷研判专用。

⚙️ 总开关配置（环境变量、阈值、名单）
  · attendance_audit_integration/config.py             206 行 | 配置加载（框架标准件）。
      └─ 调用了：logger

🧠 核心流程编排 / 业务引擎
  · attendance_audit_integration/services/agentic_baseline.py  1744 行 | Slice 1 实现：阶段 0/0B 年度基数建档 + 阶段 1 增量回刷与 5 层 23 条纯代码硬算。
      └─ 调用了：config, geo, holiday, payroll_cycle, schemas, work_hours
  · attendance_audit_integration/services/agentic_workflow.py  1107 行 | v3 纯只读考勤智能体工作流端到端编排器。
      └─ 调用了：attendance_audit_integration, config, logger, roster, schemas, agentic_baseline +6
  · attendance_audit_integration/services/agentic_judge.py   621 行 | Slice 2 实现：阶段 2 单脑大模型 ReAct 查档研判 + 阶段 3 客观验钞返工与局部熔断。
      └─ 调用了：config, logger, audit_system, schemas, verifier
  · attendance_audit_integration/audit_engine.py       134 行 | 考勤审计引擎门面（Facade）。
      └─ 调用了：compensatory, geo, holiday, payroll_cycle, schemas, agentic_workflow +8

🔌 外部对接 / 数据落盘 / 报告输出
  · attendance_audit_integration/services/agentic_report.py  1368 行 | Slice 3 实现：阶段 4 固定 5 板块标准报表装配、Markdown/6 表 Excel 渲染与角色隔离。
      └─ 调用了：config, schemas
  · attendance_audit_integration/wecom_api.py          489 行 | 企微 OpenAPI 客户端：token 缓存与打卡/通讯录/审批/日报拉取（PRD §5 外部依赖）。
      └─ 调用了：config, logger
  · attendance_audit_integration/mail_sender.py        448 行 | （无说明）
      └─ 调用了：config, logger
  · attendance_audit_integration/db.py                 197 行 | （无说明）
      └─ 调用了：config, logger

🧰 工具与辅助模块
  · attendance_audit_integration/services/daily_audit.py   904 行 | 日审服务（PRD v0.5 F1/F2 / §4.1–4.2；制度 2026-08-21 版）。
      └─ 调用了：attendance_audit_integration, config, db, geo, holiday, logger +3
  · attendance_audit_integration/services/monthly_audit.py   479 行 | 月审服务（PRD F3/F4/F5/F6/F14 / §4.4–4.5）。
      └─ 调用了：attendance_audit_integration, compensatory, config, db, holiday, logger +1
  · attendance_audit_integration/mock_data_populator.py   420 行 | 测试数据填充：真实优先，缺口才造假（见 docs/pseudocode/mock_data_populator.md）。
      └─ 调用了：audit_engine, db, logger
  · attendance_audit_integration/services/vacation_audit.py   302 行 | 假期余额与逾期堆积审计服务（v0.7 一阶段，只读同步与告警，严禁静默扣减）。
      └─ 调用了：attendance_audit_integration, config, db, logger, wecom_api
  · attendance_audit_integration/services/expense_cross_audit.py   250 行 | 金蝶差旅报销交叉审计服务（F15；PRD v0.5 §4.2-12；制度 4.2.3）。
      └─ 调用了：attendance_audit_integration, config, db, kingdee_client, logger
  · attendance_audit_integration/holiday.py            217 行 | 国家法定节假日日历判定与种子填充（PRD F9 / §4.1）。
      └─ 调用了：attendance_audit_integration, config, db, logger
  · attendance_audit_integration/services/weekly_audit.py   152 行 | 周审服务（PRD F3 / §4.3）。
      └─ 调用了：attendance_audit_integration, config, db, logger, payroll_cycle
  · attendance_audit_integration/services/roster_sync.py   114 行 | 员工花名册同步服务（PRD F8）。
      └─ 调用了：config, db, logger, roster, wecom_api
  · attendance_audit_integration/work_hours.py         111 行 | 动态工时判定（制度 2026-08-21 版 3.1.1/3.1.2/3.1.5.2；PRD v0.5 §4.2-1）。
      └─ 调用了：config
  · attendance_audit_integration/kingdee_client.py     105 行 | 金蝶云星空 Web API 只读客户端（F15；PRD v0.5 §4.2-12）。
      └─ 调用了：config, logger
  · attendance_audit_integration/diagnostics.py        102 行 | 一键诊断包（框架标准件，对应 05_LOGGING_STANDARD 第5节 / 00 总纲 4.5）。
      └─ 调用了：logger
  · attendance_audit_integration/services/expiry_checker.py    98 行 | 调休过期检查服务（PRD F7 / E7）。
      └─ 调用了：attendance_audit_integration, config, db, logger
  · attendance_audit_integration/payroll_cycle.py       75 行 | 薪资周期日期计算与封账管理（PRD §4.1 / F14 / E18）。
      └─ 调用了：logger
  · attendance_audit_integration/roster.py              74 行 | 本地员工花名册：从 JSON 加载姓名/邮箱等（不再使用 xlsx）。
      └─ 调用了：config, logger
  · attendance_audit_integration/wxbiz_msg_crypt.py     67 行 | （无说明）
  · attendance_audit_integration/logger.py              65 行 | 统一日志配置（框架标准件，一般无需修改）。
  · attendance_audit_integration/compensatory.py        28 行 | 调休入账决策（PRD F5/F6 / E5/E6）。
  · attendance_audit_integration/geo.py                 26 行 | 地理空间计算：Haversine 大圆距离（审计用于瞬移检测 F2/E12 与 GPS 围栏 F13/E14）。

💡 建议阅读顺序：按上面分组从上往下看 —— 先看 🚪入口 → 再看 🔴红区 → 再看 ⚙️配置 → 最后按需追进 🧠核心流程。
```
