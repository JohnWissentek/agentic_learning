# `src/` 源码阅读顺序与 UML 2.5 软件架构状态机图对照指南

本目录（`src/architecture_diagrams/`）存放 `wechat_AI_assistant` 的 **OMG UML 2.5 标准行为状态机架构图** 及其 PDF 矢量导出件：
- **Draw.io 源文件**：`wechat_AI_assistant_UML25_软件架构状态机图.drawio`
- **高清矢量 PDF 图纸**：`wechat_AI_assistant_UML25_软件架构状态机图.pdf`

---

## 一、 最佳阅读方法：「只读 10% 红区，管住 95% 全局」

整个 `src/wechat_assistant/` 共 17 个 Python 源文件，严格采用 **「🔴 红区核心契约隔离 + 🟡 黄区 3 节点单脑编排 + 🟢 绿区底盘与存储」** 分层设计。无需从头到尾硬啃几千行代码，按以下 **4 步顺序** 阅读最高效：

### 第一步：先读 4 个 🔴 红区文件（约 10 分钟，掌握全部规矩与安全底线）

| 阅读顺序 | 文件路径 | 核心职责（看什么） |
| :---: | :--- | :--- |
| **1** | `src/wechat_assistant/schemas.py` | **数据总契约**：看 `AgentDecision`（唯一主脑输出的 7 种决策模式 `mode`）、`TriageProposal`（待确认提案卡，含 `mail_digests` 逐封摘要）、`ActionMutation`（扁平独立任务卡 1～7 栏与 `source_channel` 来源标签）、`TaskFieldUpdate / TaskNoteAppend / TaskStatusChange`。 |
| **2** | `src/wechat_assistant/prompts/system_prompts.py` | **唯一主脑提示词**：看 `FLAGSHIP_BRAIN_PROMPT`（如何查《确定性日历锚点表》、多确认卡并行队列、1 步改卡并落盘、复合 `direct_ops`、微信 vs Outlook 角色铁律、零技术黑话要求）。 |
| **3** | `src/wechat_assistant/nodes/critic_rules.py` | **3 条纯客观底盘护栏**：看 `objective_proposal_guard()`（① 公历日期合法且截止不早于开始；② 显式邮件抄送项禁派董事长；③ 客观工时上限）。 |
| **4** | `src/wechat_assistant/tools/guard.py` | **落盘安全门禁**：看 `ApprovalToken`（HMAC-SHA256 一次性人类确认令牌）与 `before_tool_callback()`（无令牌物理拒绝写库或写云盘）。 |

---

### 第二步：对照 PDF 状态机图，顺读 🟡 黄区主干编排（约 15 分钟）

打开本目录下的 **`wechat_AI_assistant_UML25_软件架构状态机图.pdf`**，对照阅读 `src/wechat_assistant/graph.py`：

| 阅读顺序 | 文件路径与关键函数 | 对应 UML 2.5 状态机图区域 | 核心逻辑 |
| :---: | :--- | :--- | :--- |
| **5** | `src/wechat_assistant/graph.py`<br>`build_calendar_anchor_text()`<br>`_build_graph()` | **正交区域 A 总览** | 极简 3 节点 `StateGraph`：`context_intake` → `flagship_brain`（唯一有界回环 `<= 2` 轮）→ `action_executor` → `END`。 |
| **6** | `src/wechat_assistant/context_assembler.py`<br>+ `graph.py:_node_context_intake()` | **节点 1：上下文装配与事实供给中** + `应急按钮分流 ◇` | 附件前置按页提取入库、生成上海时区《确定性日历锚点表》（含新任务默认 3 个工作日截止）、装配 4 层上下文（跨天滚动摘要、近 30 轮对话、多张并行待确认卡队列、全部在途任务快照）；检查是否命中 0 模型单字应急按钮（`1`/`2`/`0`/`撤销`/`看板`/`负荷`）。 |
| **7** | `src/wechat_assistant/graph.py`<br>`_node_flagship_brain()` | **节点 2：旗舰单脑推理与客观护栏** | 调用唯一旗舰主脑 `qwen3.8-max`（0 次小模型路由、0 次二审大模型），原生多轮调用 4 个只读工具（`search_archive`、`read_doc_pages`、`check_workload_and_schedule`、`calc_business_date`）产出 `AgentDecision`，并过 3 条客观护栏。 |
| **8** | `src/wechat_assistant/graph.py`<br>`_node_action_executor()`<br>`commit_pending_proposal()`<br>`_execute_direct_ops()` | **节点 3：受控执行、原子落盘与精简回复**（A / B / C / D 四分支） | **分支 A**：验签 `ApprovalToken` → SQLite 单事务原子落盘与 24h 撤销快照 → 后台静默归档附件至世纪互联 OneDrive → **向微信返回阿里云 ECS 驾驶舱链接**；<br>**分支 B**：单轮复合修改任务字段、按时间戳追加备注日志（`comments`）/ CEO 评价 / 进展、打卡或撤销；<br>**分支 C**：存入多卡并行待确认队列并渲染极简确认卡；<br>**分支 D**：纯知会、闭卷问答或只读查询回复。 |

---

### 第三步：读双通道接入层与只读工具（约 10 分钟）

| 阅读顺序 | 文件路径 | 对应 UML 2.5 状态机图区域 | 核心职责 |
| :---: | :--- | :--- | :--- |
| **9** | `src/wechat_assistant/intake/wecom_gateway.py` | **节点 1 微信入口 & 节点 3 微信推送出口** | 企业微信 AES 加解密、单人白名单过滤、2 秒静默合批、语音转写，以及 `1100 字节 / ≤650 字符` 按 `\n\n` 整块原子分页推送。 |
| **10** | `src/wechat_assistant/intake/mail_poller.py` | **并发子区 B2：整点 Outlook 只读汇总** | 读取 `config/mail_domains.json` 白名单域名、物理只读拉取收发件、推断董事长角色（主送/抄送/审批）、可信元数据与不可信正文物理分框、渲染逐封 6 要素明细并触发并行出卡。 |
| **11** | `src/wechat_assistant/tools/memory_tools.py`<br>`src/wechat_assistant/tools/schedule_tools.py` | **节点 2 的 4 个只读工具** | SQLite FTS5 + LIKE 双路混合检索、按页读取历史文档、工作日日期推算与未来 14 天排期密度检查。 |
| **12** | `src/wechat_assistant/tools/onedrive_tools.py` | **节点 1 / 节点 3 后台云盘归档** | 世纪互联 OneDrive/SharePoint（`Sites.Selected` 仅限 `chairman-vault`）附件分片上传、临时缓存清理与 5 份 `.md` 备份重绘。 |

---

### 第四步：读 🟢 绿区基础设施（配置、SQLite 存储与阿里云 Web 驾驶舱）

| 阅读顺序 | 文件路径 | 核心职责 |
| :---: | :--- | :--- |
| **13** | `src/wechat_assistant/config.py` | 环境变量加载、上海时区工具、百炼 OpenAI 兼容网关（主备自动切换与 Token 账本）、全出口密钥泄漏拦截（`assert_no_secrets_leaked`）。 |
| **14** | `src/wechat_assistant/storage/extractors.py` | PDF / Word / Excel / CSV / ZIP 附件按页安全解析（防 ZIP 炸弹与损坏文件崩溃）。 |
| **15** | `src/wechat_assistant/storage/db.py` | SQLite WAL 模式数据库：多待确认卡并行队列、单事务原子落盘、24h 撤销快照、按时间戳追加任务备注日志（`comments`）/ 沟通时间轴（`timeline`）/ CEO 评价（`ceo_evaluation`）、邮件防重水位与全文检索。 |
| **16** | `src/wechat_assistant/web/app.py`<br>`src/wechat_assistant/web/static/index.html` | **部署在阿里云 ECS 上的项目管理驾驶舱（Dashboard）**：微信 6 位验证码登录鉴权、12s/25s 长耗时进度心跳（并发子区 B1）、早晚简报调度（并发子区 B2）、看板视图与**右侧任务日志抽屉（Task Updates Drawer）**。 |
