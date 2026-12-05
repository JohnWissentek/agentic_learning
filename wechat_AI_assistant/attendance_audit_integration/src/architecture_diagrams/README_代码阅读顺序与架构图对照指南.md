# `attendance_audit_integration` 代码阅读顺序与双架构图对照指南

本目录存放考勤审计系统（`src/attendance_audit_integration/`，共 **32 个核心 `.py` 模块 / 11,026 行代码**，不含空 `__init__.py`）的两张标准工程图纸：

| 图纸 | 说明 | 可编辑源文件 | 矢量打印版 | 高清大图 |
| :--- | :--- | :--- | :--- | :--- |
| **图 1：标准分层软件架构全景图** | 覆盖全部 32 个源码模块与外部系统边界，看清“谁调用谁、哪 5.2% 是最关键的红区代码” | [软件架构全景图.drawio](./attendance_audit_软件架构全景图.drawio) | [软件架构全景图.pdf](./attendance_audit_软件架构全景图.pdf) | [软件架构全景图.png](./attendance_audit_软件架构全景图.png) |
| **图 2：OMG UML 2.5 行为状态机与流程图** | 严格遵循 OMG UML 2.5 状态机标准，看清“程序从启动到发完邮件每一步怎么流转、怎么防死循环、怎么保安全” | [UML25_状态机与流程图.drawio](./attendance_audit_UML25_状态机与流程图.drawio) | [UML25_状态机与流程图.pdf](./attendance_audit_UML25_状态机与流程图.pdf) | [UML25_状态机与流程图.png](./attendance_audit_UML25_状态机与流程图.png) |

> **配套必读**：想先弄懂“为什么同时有 `cli.py` 和 `main.py`、为什么用外部定时任务、哪些是现役主力/哪些是历史包袱、如何做极简瘦身”，请先看 [架构设计决策白话说明.md](./%E6%9E%B6%E6%9E%84%E8%AE%BE%E8%AE%A1%E5%86%B3%E7%AD%96%E7%99%BD%E8%AF%9D%E8%AF%B4%E6%98%8E.md)。

> **如何随时重绘**：两张图由脚本 [tools/gen_architecture_diagrams.py](../../tools/gen_architecture_diagrams.py) 自动统计实时行数并生成。改完代码后在 `attendance_audit_integration` 根目录执行：
> ```bash
> python3 tools/gen_architecture_diagrams.py
> ```

---

## 一、 一眼看懂全局：精简软件分层图

系统严格遵守**从上往下单向调用、绝不循环互调**的铁律（每次测试都会用 `tools/check_traceability.py` 核对全部 113 条真实依赖边）：

```mermaid
flowchart TD
    L1["第 1 层｜入口与运维工具（4 文件）<br/>cli.py · main.py · mock_data_populator.py · diagnostics.py"]
    L2["第 2 层｜统一业务门面（1 文件）<br/>audit_engine.py"]
    L3A["第 3A 区｜红区核心（3 文件 · 570 行 · 5.2%）<br/>schemas.py · prompts/audit_system.py · verifier.py"]
    L3B["第 3B 区｜v3 纯只读智能体主航道（4 文件 · 现役主力）<br/>agentic_workflow · agentic_baseline · agentic_judge · agentic_report"]
    L3C["第 3C 区｜传统 v1/v2 与二期按需服务（7 文件）<br/>daily_audit★ · vacation_audit★ · monthly · weekly · expiry · roster_sync · expense_cross"]
    L4["第 4 层｜共享业务规则纯计算（6 文件）<br/>work_hours · holiday · payroll_cycle · geo · compensatory · roster"]
    L5["第 5 层｜基础设施与外部适配（7 文件）<br/>config · db · wecom_api · wxbiz_msg_crypt · mail_sender · kingdee_client · logger"]
    L6["外部边界｜企业微信只读 · 百炼大模型 · PostgreSQL · 企业邮箱 SMTP · 本地 JSON · 金蝶二期"]

    L1 --> L2
    L2 -->|"现役主航道"| L3B
    L2 -->|"传统/二期按需"| L3C
    L3B -->|"契约/提示词/6项验钞"| L3A
    L3B -.->|"复用审批/日报/余额解析"| L3C
    L3B --> L4
    L3C --> L4
    L4 --> L5
    L5 --> L6
```

---

## 二、 一眼看懂运行过程：OMG UML 2.5 核心状态机图

下面用严格 **OMG UML 2.5 `stateDiagram-v2`** 展示现役 v3 纯只读审计从启动到发完邮件的完整状态流转（并发守护、SSE 看门狗与 FastAPI 常驻支线见高清 `.pdf` / `.png` 下半区）：

```mermaid
stateDiagram-v2
    direction LR

    [*] --> 并发防重加锁 : / 触发周审或月审
    并发防重加锁 : do / fcntl.flock 非阻塞抢锁 (.agentic_audit.lock)

    state 抢锁裁决 <<choice>>
    并发防重加锁 --> 抢锁裁决
    抢锁裁决 --> [*] : [已有实例运行中] / 记跳过日志
    抢锁裁决 --> 窗口与国办日历判定 : [else：抢锁成功]

    窗口与国办日历判定 : entry / 逐级加载 DB → cn_2026.json → chinese_calendar
    窗口与国办日历判定 : do / 锁定上周或26~25周期，遇法定假自动顺延至首个工作日

    state 运行日裁决 <<choice>>
    窗口与国办日历判定 --> 运行日裁决
    运行日裁决 --> [*] : [非运行日 且 未传 --force] / 休假静默跳过
    运行日裁决 --> 基数同步与只读拉数 : [else：应执行 或 --force]

    基数同步与只读拉数 : do / 读 baseline_state.json，只读拉企微打卡/审批/汇报/余额，异常记 data_gaps
    基数同步与只读拉数 --> 回刷红黄灯与5层硬算 : 证据包就绪

    回刷红黄灯与5层硬算 : entry / 回刷上期未结红黄灯（已补证自动销号，超5日升红）
    回刷红黄灯与5层硬算 : do / 23条5层硬算与近12个月滚动预警，冻结 CaseDossier

    state 案卷路由 <<choice>>
    回刷红黄灯与5层硬算 --> 案卷路由
    案卷路由 --> 终盘口径合并 : [指定 --no-llm 降级模式] / 确定性兜底
    案卷路由 --> 终盘口径合并 : [else：0 件待研判案卷] / 跳过大模型
    案卷路由 --> 阶段2与3智能体研判闭环 : [存在待研判案卷 且 启用大模型] / 返工轮次 = 0

    state 阶段2与3智能体研判闭环 {
        [*] --> 单脑大模型分批研判 : / 5件分批装号
        单脑大模型分批研判 : entry / wrap_untrusted_text 包裹原文防注入
        单脑大模型分批研判 : do / qwen3.8-max 交叉研判 18 条中文规则
        state 查档裁决 <<choice>>
        单脑大模型分批研判 --> 查档裁决
        查档裁决 --> 按需只读查档 : [模型要求查原文 且 查档步数 < 4]
        按需只读查档 : do / 仅允许 4 个只读工具查原文，物理无写接口
        按需只读查档 --> 单脑大模型分批研判 : 原文返回 / 续审
        查档裁决 --> Python红区6项验钞 : [else：无需查档 或 查档步数 >= 4] / 提交草稿
        Python红区6项验钞 : do / 验单号真实、1:1件数、法定假禁调休、销售禁补助、月抵扣≤4h、餐补≤50/高补贴≤200
        state 验钞裁决 <<choice>>
        Python红区6项验钞 --> 验钞裁决
        验钞裁决 --> 单脑大模型分批研判 : [验钞未通过 且 返工轮次 < 2] / 携上轮回答与报错重审，返工轮次+1
        验钞裁决 --> [*] : [全部 6 项通过] / 输出已验真裁决
        验钞裁决 --> [*] : [else：返工轮次 >= 2 或 模型异常] / 局部熔断：仅未通过案卷转人工
    }

    阶段2与3智能体研判闭环 --> 终盘口径合并
    终盘口径合并 : do / finalize_hard_rules_with_verdicts 剔除驳回加班并锁定双主体指标
    终盘口径合并 --> 渲染5板块简报与6表Excel及PDF : 指标锁定
    渲染5板块简报与6表Excel及PDF : do / 帕莫瑞与维思科物理分表，输出 MD + Excel + 中文 PDF

    state 数据完整裁决 <<choice>>
    渲染5板块简报与6表Excel及PDF --> 数据完整裁决
    数据完整裁决 --> 角色隔离分发与释放锁 : [data_gaps 为空] / save_baseline_state 原子落盘
    数据完整裁决 --> 角色隔离分发与释放锁 : [else：存在拉数缺口] / 跳过落盘 + 顶部挂 [DATA INCOMPLETE]

    角色隔离分发与释放锁 : entry / TEST_MODE=true 时硬锁仅发测试邮箱
    角色隔离分发与释放锁 : do / 管理层收全量，员工仅收本人提醒
    角色隔离分发与释放锁 : exit / 释放 fcntl.flock 锁
    角色隔离分发与释放锁 --> [*] : / 本轮纯只读审计完结
```

---

## 三、 推荐 4 步读码顺序（先读 5.2% 红区，立刻拿捏全局）

千万不要按文件名字母表从头硬啃！跟着下面 4 步，花 20 分钟就能彻底看透整套 11,000 行代码：

1. **第 1 步｜看“总开关”怎么把程序叫起来（2 个文件，360 行）**
   - [cli.py](../attendance_audit_integration/cli.py)：看定时任务或手工命令行是怎么调用 `audit_engine` 的。
   - [audit_engine.py](../attendance_audit_integration/audit_engine.py)：看统一门面是怎么把活派发给现役 v3 主航道还是传统服务的。
2. **第 2 步｜精读“🔴 红区三件套”（仅 3 个文件，570 行，占全仓 5.2%）**
   - [schemas.py](../attendance_audit_integration/schemas.py)：看懂系统里流转的每一张“表格和单据”长什么样（`CaseDossier`、`CaseVerdict`、`StandardAuditReport`）。
   - [prompts/audit_system.py](../attendance_audit_integration/prompts/audit_system.py)：48 行看懂大模型审案的全部规矩和防注入隔离写法。
   - [verifier.py](../attendance_audit_integration/verifier.py)：看懂写死在代码里的 6 道客观验钞闸门和 4 个只读工具白名单。
3. **第 3 步｜顺着阶段 0 → 4 走一遍“🧠 v3 主航道”（4 个文件）**
   - 先看总控导演 [services/agentic_workflow.py](../attendance_audit_integration/services/agentic_workflow.py) 的 `_run_agentic_audit_pipeline_locked()`，一眼串起全过程；
   - 再按需钻进：阶段 0~1 硬算 [services/agentic_baseline.py](../attendance_audit_integration/services/agentic_baseline.py)、阶段 2~3 大模型审案 [services/agentic_judge.py](../attendance_audit_integration/services/agentic_judge.py)、阶段 4 出报告 [services/agentic_report.py](../attendance_audit_integration/services/agentic_report.py)。
4. **第 4 步｜把剩下 23 个文件当“工具字典”按需翻查**
   - 想核对某条具体公式（比如动态工时、法定假日、26~25 计薪周期、GPS 测距），直接去第 4 层找对应的小文件（大多只有 26~217 行，一眼看完）。
   - 想查企微怎么拉数、邮件怎么防误发、密码怎么打码，去第 5 层查对应适配模块即可。

---

## 四、 全部 32 个源码模块完整速查表（一个不漏）

### 第 1 层：系统入口与运维工具（4 个）

| 模块文件 | 行数 | 角色定位 | 核心类 / 函数 | 一句话大白话说明 |
| :--- | :---: | :--- | :--- | :--- |
| [cli.py](../attendance_audit_integration/cli.py) | 226 | 现役主入口 | `main()` | 命令行与 Cron 定时入口，支持 `agentic-weekly`、`agentic-monthly` 及传统/运维子命令 |
| [main.py](../attendance_audit_integration/main.py) | 327 | 常驻 Web 服务 | `lifespan()`, `verify_admin_token()`, `/webhooks/approval` | FastAPI HTTP 服务，处理企微审批回调推送、带 `X-Admin-Token` 403 门禁的管理与节假日接口 |
| [mock_data_populator.py](../attendance_audit_integration/mock_data_populator.py) | 420 | 联调工具 | `populate_test_data()` | 优先拉真实企微数据，仅为缺失测试场景补模拟数据并记溯源表 |
| [diagnostics.py](../attendance_audit_integration/diagnostics.py) | 102 | 运维工具 | `export()` | 一键打包运行日志与脱敏配置摘要，便于线上排障 |

### 第 2 层：统一业务门面（1 个）

| 模块文件 | 行数 | 角色定位 | 核心类 / 函数 | 一句话大白话说明 |
| :--- | :---: | :--- | :--- | :--- |
| [audit_engine.py](../attendance_audit_integration/audit_engine.py) | 134 | 唯一门面 | `AuditEngine` | 承上启下，把入口请求路由到 v3 主航道或传统服务，并透传 5 个纯规则模块 |

### 第 3A 区：🔴 红区核心（3 个 · 共 570 行 · 仅占 5.2%，人工必审）

| 模块文件 | 行数 | 角色定位 | 核心类 / 函数 | 一句话大白话说明 |
| :--- | :---: | :--- | :--- | :--- |
| [schemas.py](../attendance_audit_integration/schemas.py) | 226 | 红区·数据结构 | `CaseDossier`, `CaseVerdict`, `StandardAuditReport` 等 16 个模型 | 定义全系统所有强类型单据、枚举与报表格式，杜绝乱传裸字典 |
| [prompts/audit_system.py](../attendance_audit_integration/prompts/audit_system.py) | 48 | 红区·提示词 | `wrap_untrusted_text()` | 集中存放 18 条中文审案提示词，给外部审批/日报套防注入隔离标签 |
| [verifier.py](../attendance_audit_integration/verifier.py) | 296 | 红区·安全门禁 | `verify_verdicts()`, `is_allowed_readonly_tool()` | 阶段 3 客观验钞（6 项硬底线）并物理锁死 4 个只读查档工具 |

### 第 3B 区：🧠 v3 纯只读智能体主航道（4 个 · 共 4,840 行 · 现役主力）

| 模块文件 | 行数 | 角色定位 | 核心类 / 函数 | 一句话大白话说明 |
| :--- | :---: | :--- | :--- | :--- |
| [services/agentic_workflow.py](../attendance_audit_integration/services/agentic_workflow.py) | 1,107 | v3 总控编排 | `run_live_agentic_audit()`, `run_agentic_audit_pipeline()`, `load_holiday_calendar_detail()` | 负责进程并发锁、三级国办节假日加载、只读拉数、`data_gaps` 保护、串联四阶段、原子落盘与隔离发信 |
| [services/agentic_baseline.py](../attendance_audit_integration/services/agentic_baseline.py) | 1,744 | 阶段 0~1 & 3.5 | `resolve_audit_window()`, `refresh_open_alerts()`, `run_five_layer_hard_rules()`, `finalize_hard_rules_with_verdicts()` | 建全年基数、回刷上期红黄灯销号、跑 23 条 5 层硬算与 12 个月预警、终盘合并裁决 |
| [services/agentic_judge.py](../attendance_audit_integration/services/agentic_judge.py) | 621 | 阶段 2~3 | `BailianOpenAICaller`, `ReadonlyArchiveToolbox`, `run_agentic_judgement_with_verification()` | 5 件分批调 `qwen3.8-max`（SSE 35s 超时/5s 心跳/降级 `qwen-max`）、4 工具查档（`<4` 步）、验钞返工（`<2` 轮）与局部熔断 |
| [services/agentic_report.py](../attendance_audit_integration/services/agentic_report.py) | 1,368 | 阶段 4 渲染 | `assemble_standard_report()`, `render_markdown_report()`, `render_excel_report()`, `render_pdf_report()` | 按帕莫瑞/维思科双主体物理分表，生成固定 5 板块简报、6 表 Excel、中文 PDF 与员工脱敏提醒 |

### 第 3C 区：📦 传统 v1/v2 与二期按需服务（7 个 · 共 2,299 行）

| 模块文件 | 行数 | 角色定位 | 核心类 / 函数 | 一句话大白话说明 |
| :--- | :---: | :--- | :--- | :--- |
| [services/daily_audit.py](../attendance_audit_integration/services/daily_audit.py) | 904 | 传统日审 ★v3复用 | `parse_approval_detail()`, `parse_journal_detail()`, `sync_real_punches()` | 传统单日考勤审计；其审批与汇报解析函数被现役 v3 直接复用 |
| [services/vacation_audit.py](../attendance_audit_integration/services/vacation_audit.py) | 302 | 假期巡检 ★v3复用 | `extract_hours_by_vacation_id()`, `run_vacation_balance_audit()` | 企微假期余额同步与调休堆积/离职残留巡检；余额解析被 v3 复用 |
| [services/monthly_audit.py](../attendance_audit_integration/services/monthly_audit.py) | 479 | 传统月审 | `run_monthly_audit()` | 按上月 26~本月 25 日周期执行传统月审并支持 `--final` 封账 |
| [services/weekly_audit.py](../attendance_audit_integration/services/weekly_audit.py) | 152 | 传统周审 | `run_weekly_audit()` | 按周汇总历史考勤异常并发送传统周报邮件 |
| [services/expiry_checker.py](../attendance_audit_integration/services/expiry_checker.py) | 98 | F11 催用巡检 | `check_compensatory_leave_expiry()` | 扫描快到期调休余额，定向提醒项目经理（不发员工本人） |
| [services/roster_sync.py](../attendance_audit_integration/services/roster_sync.py) | 114 | 花名册同步 | `sync_employee_roster()` | 合并企微通讯录与本地 JSON 花名册并入库 |
| [services/expense_cross_audit.py](../attendance_audit_integration/services/expense_cross_audit.py) | 250 | 二期 F15 扩展 | `run_expense_cross_audit()`, `decide_subsidy_entitlement()` | 将金蝶差旅报销单与企微外勤打卡交叉对账，金蝶异常时降级告警 |

### 第 4 层：⚙️ 共享业务规则纯计算（6 个 · 共 531 行）

| 模块文件 | 行数 | 核心类 / 函数 | 一句话大白话说明 |
| :--- | :---: | :--- | :--- |
| [work_hours.py](../attendance_audit_integration/work_hours.py) | 111 | `WorkHoursVerdict`, `evaluate_daily_work_hours()` | 按公司制度 3.1.1 计算动态 8.5h / 9.0h 工时跨度与缺勤分钟 |
| [holiday.py](../attendance_audit_integration/holiday.py) | 217 | `is_workday_db()`, `is_statutory_holiday()`, `is_employee_scheduled_workday()` | 判断法定假日、调休补班与员工大小周排班，含年底维护日历提醒 |
| [payroll_cycle.py](../attendance_audit_integration/payroll_cycle.py) | 75 | `get_monthly_cycle_range()`, `is_payroll_period_locked()`, `lock_payroll_period()` | 计算上月 26~本月 25 日计薪周期并管理月度封账锁 |
| [geo.py](../attendance_audit_integration/geo.py) | 26 | `calculate_haversine_distance()` | 按经纬度算两点球面公里数，用于打卡瞬移测速与外勤测距 |
| [compensatory.py](../attendance_audit_integration/compensatory.py) | 28 | `decide_compensatory_accrual()` | 纯函数判定加班是否允许折算调休 |
| [roster.py](../attendance_audit_integration/roster.py) | 74 | `load_employee_roster()`, `evaluate_outdoor_gps_distance()` | 读取本地 JSON 花名册（铁律：运行时禁读 xlsx）与外勤距离判定 |

### 第 5 层：🔌 基础设施与外部集成适配（7 个 · 共 1,577 行）

| 模块文件 | 行数 | 核心类 / 函数 | 一句话大白话说明 |
| :--- | :---: | :--- | :--- |
| [config.py](../attendance_audit_integration/config.py) | 206 | `Settings`, `get()`, `validate()` | 读取 `.env` 环境变量、考勤阈值与 `TEST_MODE` 开关，启动强校验 |
| [db.py](../attendance_audit_integration/db.py) | 197 | `get_db_connection()`, `init_db()` | 管理 PostgreSQL 数据库连接、初始化全部业务表结构 |
| [wecom_api.py](../attendance_audit_integration/wecom_api.py) | 489 | `WeComAPIClient` | 企微只读 API 客户端（带 Token 缓存、显式超时与有界重试，零写接口） |
| [wxbiz_msg_crypt.py](../attendance_audit_integration/wxbiz_msg_crypt.py) | 67 | `WXBizMsgCrypt`, `PKCS7Padding` | 企业微信回调报文 AES 加解密与签名校验 |
| [mail_sender.py](../attendance_audit_integration/mail_sender.py) | 448 | `send_html_email()` 等模板函数 | SMTP 邮件与附件发送，`TEST_MODE=true` 时强制锁死收件人防误发 |
| [kingdee_client.py](../attendance_audit_integration/kingdee_client.py) | 105 | `KingdeeClient` | 二期 F15 金蝶云星空只读客户端（登录 + 查询报销单，无写接口） |
| [logger.py](../attendance_audit_integration/logger.py) | 65 | `get_logger()`, `mask()` | 全仓统一日志输出并对 Token/密钥/密码自动打码脱敏 |
