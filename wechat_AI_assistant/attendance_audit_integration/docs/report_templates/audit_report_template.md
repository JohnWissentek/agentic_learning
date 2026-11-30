# {{ company_group_name | default("帕莫瑞 & 维恩科仪") }}考勤审计报告（{{ audit_type_label }} · {{ period_code }}）

> **统计年度**：{{ audit_year }} 年（年度基数范围：`{{ audit_year }}-01-01` 至 `{{ baseline_as_of }}`）  
> **本期核对区间**：`{{ period_start }}` 至 `{{ period_end }}`（{{ period_days_note }}）  
> **报告生成时间**：{{ generated_at }}  
> **系统模式**：只读审计报告（本系统绝不自动修改企业微信数据，所有核销、补单与余额调整请按本报告人工处理，下次定时审计将自动回刷最新结果）
{% if data_gaps %}

> [!CAUTION]
> **⛔ 数据不完整：本期企业微信有 {{ data_gaps | length }} 处数据拉取失败，以下结论不能直接用于核算工资、补贴或处分。** 本次未推进年度基数与抵扣账本，修复网络/权限后请手动重跑。
{% for g in data_gaps -%}
> - {{ g }}
{% endfor %}
{% endif %}

---

## 一、本期总览看板

| 签约公司主体 | 在职人数 | 🟢 全绿灯 | 🟡 黄灯(待补证) | 🔴 红灯(待复核) | 上期已清零 | ⚠️ 超5日未清零 | 平日加班150%(h) | 周末调休加班(h) | 法定加班300%(h) | 出差总天数 | 补贴/饭补/高温建议合计(元) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
{% for s in company_summaries -%}
| **{{ s.company_name }}** | {{ s.headcount }} | {{ s.green_count }} | {{ s.yellow_count }} | {{ s.red_count }} | {{ s.cleared_prev_count }} | {{ s.overdue_5d_count }} | {{ s.ot_weekday_h }} | {{ s.ot_weekend_h }} | {{ s.ot_holiday_h }} | {{ s.trip_days }} | {{ s.allowance_total_yuan }} |
{% endfor -%}
| **两司合计** | **{{ total.headcount }}** | **{{ total.green_count }}** | **{{ total.yellow_count }}** | **{{ total.red_count }}** | **{{ total.cleared_prev_count }}** | **{{ total.overdue_5d_count }}** | **{{ total.ot_weekday_h }}** | **{{ total.ot_weekend_h }}** | **{{ total.ot_holiday_h }}** | **{{ total.trip_days }}** | **{{ total.allowance_total_yuan }}** |

---

## 二、高优先级异常案卷明细（每条均附完整原始证据）

> 排序规则：`🔴 红灯` → `⚠️ 超 5 工作日未清零遗留` → `🟡 黄灯` → `🔧 验钞熔断·转人工直审`。每条固定给出 **打卡 + 审批 + 汇报/晨会** 三方原始数据，不翻企微后台也能直接核实。

{% if anomalies | length == 0 -%}
本期无红/黄灯异常案卷，全员考勤与审批记录均正常。
{% else -%}
{% for item in anomalies -%}
### {{ loop.index }}. {{ item.badge }} {{ item.employee_name }}（{{ item.company_name }} · {{ item.department }}）｜{{ item.event_date }}｜{{ item.category_title }}（规则 {{ item.rule_id }}）

- **① 原始打卡记录**：{{ item.raw_punches }}
- **② 原始审批记录**：
  - 审批单号：`{{ item.raw_approval_no | default("无对应已批单据") }}`｜类型：{{ item.raw_approval_type | default("—") }}｜状态：{{ item.raw_approval_status | default("—") }}
  - 提交时间：{{ item.raw_approval_submit_time | default("—") }}｜审批起止：{{ item.raw_approval_range | default("—") }}
  - 审批节点记录：{{ item.raw_approval_nodes | default("—") }}{% if item.raw_form_fields %}｜表单项：{{ item.raw_form_fields }}{% endif %}
  - 申请人填写事由原文：> {{ item.raw_approval_reason | default("（无）") }}
- **③ 原始汇报与晨会记录**：
  - 现场/每日日报：{{ item.raw_daily_report | default("未提交") }}
  - 客户签字服务报告：{{ item.raw_service_report | default("不适用 / 未提交") }}
  - 晨会简报提及：{{ item.raw_morning_brief | default("无") }}
- **④ 系统判定理由**：{{ item.verdict_reason }}
- **⑤ 建议人工处理动作**：**{{ item.action_owner }}** — {{ item.recommended_action }}（清零截止日：`{{ item.clearance_deadline }}`）

{% endfor -%}
{% endif %}

---

## 三、全员逐人明细台账（按公司主体分表，前后周期列头 100% 固定）

{% for entity in entity_ledgers -%}
### 3.{{ loop.index }} {{ entity.company_name }}（共 {{ entity.rows | length }} 人）

| 姓名 | 部门 | 身份标签 | 应出勤(天) | 实出勤(天) | 日报(实/应) | 请假(年/调/病/事/其他,h) | 本月已抵扣(≤4h) | 建议无酬缺勤(h) | 疑似旷工(天) | 加班(平/周/法,h) | 出差(天)及补助/饭补/高温建议(元) | 年假/调休应有 vs 现网(差额h) | 本期灯号 |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
{% for r in entity.rows -%}
| {{ r.name }} | {{ r.dept }} | {{ r.role_tag }} | {{ r.expected_days }} | {{ r.actual_days }} | {{ r.reports_compare }} | {{ r.leave_breakdown }} | {{ r.deducted_h }} | {{ r.unpaid_absence_h }} | {{ r.suspected_absent_days }} | {{ r.ot_breakdown }} | {{ r.trip_and_allowance }} | {{ r.quota_compare }} | {{ r.status_badge }} |
{% endfor %}

{% endfor %}

---

## 四、管理层与人事专项提示（仅内部可见，严禁发员工本人）

### 4.1 调休余额超 32 小时（4 天）名单（仅推项目经理与管理层）
{% if comp_over_32h | length == 0 -%}
本期无调休余额超过 32 小时的在职员工。
{% else -%}
| 姓名 | 公司 | 部门 | 当前调休余额(h) | 折合天数 | 建议对接项目经理 |
| :--- | :--- | :--- | :---: | :---: | :--- |
{% for c in comp_over_32h -%}
| {{ c.name }} | {{ c.company }} | {{ c.dept }} | {{ c.balance_h }} | {{ c.balance_days }} | {{ c.pm_owner }} |
{% endfor -%}
{% endif %}

### 4.2 企微假期余额双向对账差异清单（供人事核对后在企微后台手动调整）
{% if quota_diffs | length == 0 -%}
系统独立台账与企微现网假期余额 100% 一致，无差异。
{% else -%}
| 姓名 | 公司 | 假期类型 | 系统应有余额(h) | 企微现网余额(h) | 差额(h) | 差异线索与涉及单号 |
| :--- | :--- | :--- | :---: | :---: | :---: | :--- |
{% for d in quota_diffs -%}
| {{ d.name }} | {{ d.company }} | {{ d.leave_type }} | {{ d.expected_h }} | {{ d.wecom_live_h }} | {{ d.diff_h }} | {{ d.reason_and_sp_nos }} |
{% endfor -%}
{% endif %}

### 4.3 假期体检与近 12 个月红线临近预警
- **离职人员残留余额**：{{ health.resigned_leftovers | default("无") }}
- **年假异常 / 首次工作时间缺失 / 病假 0 限额**：{{ health.vacation_config_issues | default("无") }}
- **当月非公缺口抵扣超 2 次（主管面谈名单）**：{{ health.interview_list | default("无") }}
- **本周缺交日常工作日报名单（按人汇总）**：{{ health.missing_daily_reports | default("全员已齐") }}
- **近 12 个月红线临近预警（旷工 ≥ 2 天 或 打卡异常 ≥ 3 次）**：{{ health.rolling_12m_warnings | default("无") }}

---

## 五、数据同步与客观验钞留痕附录

| 核验维度 | 本期实测统计 |
| :--- | :--- |
| **年度基数底座状态** | {{ trace.baseline_status }}（{{ audit_year }}-01-01 至 {{ baseline_as_of }}） |
| **本期增量拉取数据量** | 打卡 {{ trace.punch_count }} 条｜审批 {{ trace.approval_count }} 张｜汇报 {{ trace.journal_count }} 份｜实时余额 {{ trace.quota_count }} 人 |
| **上期红黄灯回刷结果** | 共回刷 {{ trace.prev_open_total }} 条 → 自动清零 {{ trace.prev_cleared }} 条｜仍未清零 {{ trace.prev_still_open }} 条（其中超 5 工作日 {{ trace.prev_overdue_5d }} 条） |
| **阶段 2 大模型研判统计** | 送审疑难案卷 {{ trace.llm_case_count }} 条（全绿灯免审跳过 {{ trace.auto_green_count }} 人次）｜平均调档步数 {{ trace.avg_tool_steps }} 步（上限 4 步） |
| **阶段 3 Python 客观验钞** | 首次通过 {{ trace.verify_pass_first }} 条｜返工修复后通过 {{ trace.verify_pass_retry }} 条（上限 2 轮）｜熔断转人工直审 {{ trace.verify_circuit_break }} 条 |
| **对应 Excel 台账文件** | `{{ trace.excel_archive_path }}` |
