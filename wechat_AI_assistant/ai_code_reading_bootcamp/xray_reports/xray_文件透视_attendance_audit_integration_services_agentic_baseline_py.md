# 🩻 代码 X 光透视报告：`wechat_AI_assistant/attendance_audit_integration/src/attendance_audit_integration/services/agentic_baseline.py`

- **扫描目标**：`/Users/john/Desktop/agentic_learning/wechat_AI_assistant/attendance_audit_integration/src/attendance_audit_integration/services/agentic_baseline.py`
- **复跑命令**：`python3 wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py wechat_AI_assistant/attendance_audit_integration/src/attendance_audit_integration/services/agentic_baseline.py`

```text
==============================================================================
📄 文件：/Users/john/Desktop/agentic_learning/wechat_AI_assistant/attendance_audit_integration/src/attendance_audit_integration/services/agentic_baseline.py
🏷️ 角色：🧠 核心流程编排 / 业务引擎 ｜ 共 1744 行
📝 职责：Slice 1 实现：阶段 0/0B 年度基数建档 + 阶段 1 增量回刷与 5 层 23 条纯代码硬算。
==============================================================================

📚 本文件用到的 Python 官方/第三方工具包（大白话中文词典，不怕英文单词）：
   · __future__ (annotations)       👉 【新语法兼容开关】允许写 str | None 等现代类型标注，不参与业务计算，读代码直接跳过
   · datetime (date, datetime, timedelta, timezone) 👉 【日期与时间日历】处理年月日（date）、具体时刻（datetime）、时区（timezone）和时间加减（timedelta）
   · typing (Any)                   👉 【类型标签贴纸（Any/Optional/Literal）】给变量贴上说明书标签，告诉读码人和 IDE 这里装的是什么类型的数据

🔗 本文件依赖了项目内这些模块（按 Cmd+点击 import 可跳转）：
   → attendance_audit_integration.config
   → attendance_audit_integration.geo
   → attendance_audit_integration.holiday
   → attendance_audit_integration.payroll_cycle
   → attendance_audit_integration.schemas
   → attendance_audit_integration.work_hours

⭐ 顶层对外主函数（没有下划线开头，先看这些！共 6 个）：
   L74  -L130  (  57行) resolve_audit_window()
       └─ 解析本次触发的年份、统计区间、周期编码及是否应在当天触发。
   L133 -L168  (  36行) plan_baseline_sync()
       └─ 阶段 0/0B：判定是否需要从 YYYY-01-01 全量冷启动，或增量扩充。
   L191 -L274  (  84行) extract_upgraded_approval_fields()
       └─ 解析 2026-11-29 升级后的企微 5 类审批新字段、附件数、提交时间与审批节点链。
   L391 -L472  (  82行) refresh_open_alerts()
       └─ 阶段 1 上期红黄灯回刷：已补通过审批/日报则清零，超 5 工作日标 overdue_5d=True。
   L768 -L1670 ( 903行) run_five_layer_hard_rules()
       └─ 阶段 1 核心引擎：按 5 层先后联动顺序执行纯代码硬规则。
   L1673-L1744 (  72行) finalize_hard_rules_with_verdicts()
       └─ 阶段 3 之后：把通过验钞的补贴金额回填台账；红灯/转人工的加班不计入加班栏与调休，并重算余额对账。

🔧 内部小帮手函数（下划线 `_` 开头，主流程看懂前先跳过！共 20 个）：
   L46  -L55   ( 10行) _is_regular_workday()  — （无说明）
   L58  -L71   ( 14行) _count_workdays_between()  — （无说明）
   L171 -L174  (  4行) _extract_title_text()  — （无说明）
   L177 -L188  ( 12行) _extract_selector_texts()  — （无说明）
   L277 -L282  (  6行) _approval_covers_date()  — （无说明）
   L285 -L315  ( 31行) _approval_day_hours()  — 计算一张已通过审批单在 target_day 当天有效覆盖的小时数（最多 8.0h）。
   L318 -L330  ( 13行) _classify_leave_bucket()  — 按假别归类为 annual / comp / sick / personal / other（婚假产假等归入 other，绝不并入事假）。
   L342 -L360  ( 19行) _format_approval_nodes()  — 按审批顺序列出审批人姓名（忽略 userid 大小写查找花名册，找不到保留 userid）与状态。
   L363 -L388  ( 26行) _format_approval_form_fields()  — 汇总 2026-11-29 升级后的企微表单结构化字段（加班类型/具备条件/出差性质/食宿/外出/补卡原因）。
   L475 -L477  (  3行) _punch_dt()  — （无说明）
   L480 -L487  (  8行) _is_real_punch()  — 过滤企微 getcheckindata 返回的“未打卡”占位记录（其时间仅为班次默认时间 08:30/17:00，非真实打卡）。
   L490 -L503  ( 14行) _report_label()  — （无说明）
   L506 -L526  ( 21行) _summarize_reports()  — 合并同一天或同一出差区间内的全部汇报，绝不丢弃第 2 份及以上日报，并同步返回服务报告签字状态。
   L529 -L556  ( 28行) _format_trip_punches()  — 汇总出差重叠区间内每日真实打卡轨迹，显式标出 0 打卡天数（防漏抓全周未打卡）。
   L559 -L566  (  8行) _is_in_lieu_rest_day()  — 调休形成的休息日（如国庆第 6~8 天）不属于法定节假日，加班走调休栏而非 300%。
   L569 -L576  (  8行) _approval_submit_time()  — （无说明）
   L579 -L644  ( 66行) _check_tech_support_two_level()  — 规则 6.8：技术支持部加班/出差单须“孔紫初初审 + 徐宏玮终审”（2026-11-29 流程改造后提交的单据才检查）。
   L647 -L677  ( 31行) _hard_card()  — （无说明）
   L680 -L752  ( 73行) _quota_for_employee()  — 第 5 层：按期初锚点 + 本期系统认定变动算应有余额，与企微实时余额双向比对。
   L755 -L765  ( 11行) _format_raw_punches()  — （无说明）

💡 建议读法：先看上面的「⭐ 对外主函数」和「🌐 HTTP 接口」，在 IDE 里按 Cmd+G 跳过去，遇到不懂的小函数再按 F12 钻进去。
```
