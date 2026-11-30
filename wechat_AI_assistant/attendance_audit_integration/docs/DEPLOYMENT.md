# 部署与运维指南（DEPLOYMENT.md）

> **系统名称**：`attendance_audit_integration`（企业微信考勤审计集成系统 · v3 纯只读智能体工作流）  
> **最后校准**：2026-11-30（与阿里云 ECS `39.104.202.152` 现网部署、PDF 中文字体挂载、`TZ=Asia/Shanghai`、两档定时任务及在线测试期邮件锁定完全对齐）  
> **安全红线**：本文档禁止包含真实密钥、数据库密码或业务 Token；所有生产凭证一律保存在服务器本地 `.env`（已被 `.gitignore` 忽略）。

---

## 1. 运行环境与架构

- **生产/试运行服务器**：阿里云 ECS `39.104.202.152`（SSH 端口 `7511`，部署目录 `/root/wecom_addon_dev/attendance_audit_integration`）
- **容器形态**：单容器 `wecom-attendance-app`（镜像 `wecom-attendance-app:v3`，Python 3.9-slim，`TZ=Asia/Shanghai`，宿主机回环映射 `127.0.0.1:8088 -> 8000`）+ 宿主机 Cron 调用 CLI
- **中文字体与 PDF 渲染依赖**：宿主机须安装开源中文字体 `fonts-wqy-microhei`（`/usr/share/fonts/truetype/wqy/wqy-microhei.ttc`）并只读挂载 `/usr/share/fonts:/usr/share/fonts:ro` 进容器；`pyproject.toml` 锁定 `reportlab>=4.0.0,<5.0`（适配 Python 3.9，支持 TrueType 中文子集嵌入）
- **依赖服务**：
  - 共享 PostgreSQL 容器（外部 Docker 网络 `docker_wissentek`）
  - 企业微信 OpenAPI（ECS 出口 IP `39.104.202.152` 已在企微「企业可信 IP」白名单）
  - 阿里云百炼 DashScope OpenAI 兼容接口（`qwen3.8-max` 自动传 `enable_thinking: false` + SSE 流式帧间 35 秒看门狗心跳 + 每批 5 件分包送审进度日志，异常自动降级 `qwen-max`）
  - 企业邮箱 SMTP（在线测试期 `TEST_MODE=true` 双重锁定仅发 `john.xu@palmarytech.com`、零抄送）
  - 金蝶云星空 Web API（二阶段可选，阶段一留空自动降级跳过）

---

## 2. 环境变量配置（`.env`）

以项目根目录 [`.env.example`](../.env.example) 为准复制生成 `.env`：

```ini
# --- 企业微信 API（必填）---
WECOM_CORPID=<your_corpid>
WECOM_SECRET=<your_app_secret>
WECOM_AGENT_ID=<your_agent_id>

# --- 企微审批事件回调加解密（可选；缺失时回调接口降级返回 503，不影响日/周/月审）---
WECOM_TOKEN=<your_callback_token>
WECOM_ENCODING_AES_KEY=<your_43_char_aes_key>

# --- 企微汇报/日报模板 ID（可选；用于 F4 出差日报拉取）---
WECOM_DAILY_REPORT_TEMPLATE_ID=<your_journal_template_id>

# --- PostgreSQL 数据库连接（必填）---
DATABASE_URL=postgresql://<db_user>:<db_password>@<db_host>:5432/wecom_attendance

# --- SMTP 邮件配置（变量名以 config.py 为准）---
SMTP_SERVER=smtp.exmail.qq.com
SMTP_PORT=465
SMTP_USERNAME=<your_smtp_user>
SMTP_PASSWORD=<your_smtp_password>
SMTP_SENDER=<your_sender_email>
SMTP_SENDER_NAME=考勤审计助手
SMTP_USE_TLS=false
SMTP_USE_SSL=true

# --- 旗舰大模型只读研判配置（阿里云百炼 DashScope OpenAI 兼容接口；留空时仅跑纯代码降级模式）---
DASHSCOPE_API_KEY=<复用共用百炼 Key，禁止硬编码进源码>
DASHSCOPE_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_MODEL=qwen3.8-max
LLM_FALLBACK_MODEL=qwen-max
LLM_TIMEOUT_SECONDS=120
LLM_STREAM_CHUNK_TIMEOUT_SECONDS=35
LLM_HEARTBEAT_INTERVAL_SECONDS=5
LLM_BATCH_SIZE=5

# --- HTTP 管理/运维接口鉴权令牌（留空时 /audit/*、/test/*、POST/DELETE /holidays* 一律返回 403，不影响 Cron CLI 与企微回调）---
ADMIN_API_TOKEN=

# --- 测试模式拦截（试运行务必保持 true，确认真实报告无误后再切 false）---
TEST_MODE=true
TEST_RECIPIENT_EMAIL=<test_receiver_email>

# --- 本地花名册 JSON（默认 data/employee_roster.json）---
# EMPLOYEE_ROSTER_PATH=

# --- 金蝶云星空只读接入（二阶段 F15，一阶段留空）---
KINGDEE_BASE_URL=
KINGDEE_ACCT_ID=
KINGDEE_USERNAME=
KINGDEE_APP_ID=
KINGDEE_APP_SECRET=
# KINGDEE_EXPENSE_FORM_ID=ER_ExpenseRequest

LOG_LEVEL=INFO
```

> 抄送白名单（`ADMIN_EMAILS`、`PM_EMAILS`、`F11_CC_EMAILS`）与考核排除名单（`EXCLUDED_NAMES`）当前定义在 `src/attendance_audit_integration/config.py`，修改人员时需同步更新 `docs/PRD.md`。

---

## 3. 真实数据库表结构（`src/attendance_audit_integration/db.py`）

执行 `init-db`（或容器启动 `lifespan`）会自动幂等创建以下 **12 张表**：

| 表名 | 用途 | 关键幂等/唯一键 |
|---|---|---|
| `employees` | 员工花名册映射（企微通讯录 + 本地 JSON 邮箱） | `wecom_userid` UNIQUE |
| `attendance_logs` | 原始打卡流水（上下班/外勤、经纬度、`exception_type`、`raw_payload`） | `(wecom_userid, clock_time, clock_type)` |
| `approvals` | 审批单据（请假/出差/加班/补卡，状态与时长） | `approval_no` UNIQUE |
| `field_work_reports` | 出差/现场工作日报（含 `raw_payload`） | `report_no` UNIQUE |
| `service_reports` | 客户手写签字技术服务报告 | `report_no` UNIQUE |
| `daily_attendance` | 每日审计结果表（首末打卡、状态、异常标记与原因） | `(wecom_userid, attendance_date)` |
| `compensatory_leave_details` | 调休工时入账/消耗/有效期流水明细 | `id` |
| `vacation_balances` | 员工年假/调休余额汇总（`remaining` 自动计算列） | `(wecom_userid, leave_type)` |
| `national_holidays` | 法定节假日与调班工作日日历（人工维护） | `holiday_date` UNIQUE |
| `audit_logs` | 人工调账与审计操作不可篡改日志 | `id` |
| `test_data_provenance` | 测试造数溯源登记表（仅登记 mock 行，防止污染真实数据） | `(table_name, record_pk)` |
| `payroll_period_locks` | 薪资周期（上月26日–本月25日）月审终审封账锁 | `(period_start, period_end)` |

---

## 4. 构建、启动与初始化

> **ECS 实操注意**：当前阿里云 ECS 宿主机旧版 `docker-compose` v1（客户端 API 1.43）与新版 Docker Daemon（最低 1.44）不兼容，生产重建请直接使用原生 `docker build` + `docker run`（务必挂载 `./reports`、`./data`、`./.env` 与 `/usr/share/fonts:ro`，并传 `-e TZ=Asia/Shanghai`）。

```bash
# 0. 首次在宿主机安装中文字体（保证容器内生成 PDF 中文清晰不乱码）
apt-get update && apt-get install -y fonts-wqy-microhei

# 1. 构建并重启容器（容器名：wecom-attendance-app，绑定 127.0.0.1:8088）
cd /root/wecom_addon_dev/attendance_audit_integration
docker build -t wecom-attendance-app:v3 .
docker stop wecom-attendance-app || true
docker rm wecom-attendance-app || true
docker run -d \
  --name wecom-attendance-app \
  --restart unless-stopped \
  --network docker_wissentek \
  -e TZ=Asia/Shanghai \
  -p 127.0.0.1:8088:8000 \
  --env-file /root/wecom_addon_dev/attendance_audit_integration/.env \
  -v /root/wecom_addon_dev/attendance_audit_integration/.env:/app/.env \
  -v /root/wecom_addon_dev/attendance_audit_integration/logs:/app/logs \
  -v /root/wecom_addon_dev/attendance_audit_integration/data:/app/data \
  -v /root/wecom_addon_dev/attendance_audit_integration/reports:/app/reports \
  -v /root/wecom_addon_dev/attendance_audit_integration/sql:/app/sql:ro \
  -v /usr/share/fonts:/usr/share/fonts:ro \
  wecom-attendance-app:v3

# 2. 检查健康状态与北京时区
curl -fsS http://127.0.0.1:8088/
docker exec wecom-attendance-app python -c "from datetime import datetime; print(datetime.now())"

# 3. 首次建表与同步花名册（历史表仍保留兼容）
#    每年初请播种法定节假日日历（周审/月审会读取 national_holidays；表里没有当期数据时自动用 chinesecalendar 推算并写日志警告）
#    curl -X POST http://127.0.0.1:8088/holidays/seed/2027
docker exec wecom-attendance-app python -m attendance_audit_integration.cli init-db
docker exec wecom-attendance-app python -m attendance_audit_integration.cli sync-roster
```

---

## 5. CLI 命令与 Crontab 生产调度

真实 CLI 入口为 `python -m attendance_audit_integration.cli`（定义在 `src/attendance_audit_integration/cli.py`）：

| 子命令 | 说明 | 示例 |
|---|---|---|
| `agentic-weekly [--date YYYY-MM-DD] [--force] [--no-email] [--no-llm]` | **v3 主力周审命令**：内置法定节假日自动顺延（周一为节假日则顺延至本周首个工作日，非触发日自动跳过）；产出英文邮件 + 中文 PDF 主附件 + 6 表 Excel + MD 归档 | `... cli agentic-weekly`（手动重跑加 `--force`） |
| `agentic-monthly [--date YYYY-MM-DD] [--force] [--no-email] [--no-llm]` | **v3 主力月审命令**：每月 25 日执行，锁定上月 26 日至本月 25 日计薪周期 | `... cli agentic-monthly` |
| `init-db` | 初始化 PostgreSQL 表结构 | `... cli init-db` |
| `sync-roster` | 同步企微通讯录与本地 JSON 花名册 | `... cli sync-roster` |
| `vacation-audit [--no-email]` | 只读拉取企微假期配置与全员余额，检出调休堆积/年假偏高/离职残留/病假 0 限额风险 | `... cli vacation-audit` |
| `daily` / `weekly` / `monthly` / `check-expiry` / `expense-cross` | 历史 v0.7 兼容子命令与二阶段金蝶骨架命令（不再挂入 Crontab） | `... cli expense-cross` |

当前已部署生效的 ECS 宿主机 Crontab（与 v3 UML 2.5 状态机图及 `PRD.md` 完全对齐——**已取消每日轮询，仅保留两档定时守护 + 手动随时触发**；注意 `agentic-weekly` 默认内置法定节假日顺延，**无需额外参数**）：

```cron
# ＝＝＝＝＝ 企微考勤审计 v3 智能体定时任务（纯只读） ＝＝＝＝＝
# 1. 每周一 09:00 上周周审（周一遇法定节假日自动顺延至本周首个工作日，非触发日自动静默跳过）
0 9 * * 1-5 docker exec wecom-attendance-app python -m attendance_audit_integration.cli agentic-weekly >> /root/wecom_addon_dev/attendance_audit_integration/logs/cron_agentic.log 2>&1
# 2. 每月 25 日 20:00 财务发薪月审（上月 26 日至本月 25 日）
0 20 25 * * docker exec wecom-attendance-app python -m attendance_audit_integration.cli agentic-monthly >> /root/wecom_addon_dev/attendance_audit_integration/logs/cron_agentic.log 2>&1

# （随时按需手动重跑一次，如人事刚在企微后台调完余额想立即复核）：
# docker exec wecom-attendance-app python -m attendance_audit_integration.cli agentic-weekly --force
```

> **在线测试期发信说明**：当前 ECS `.env` 保持 `TEST_MODE=true`、`TEST_RECIPIENT_EMAIL=john.xu@palmarytech.com`，工作流层与邮件层双重锁定仅发给 `john.xu@palmarytech.com`（抄送为空）。待负责人确认多周试运行无误并明确批准后，再将 `TEST_MODE` 改为 `false` 切入正式收件名单。

---

## 6. HTTP 服务接口（`src/attendance_audit_integration/main.py`）

容器暴露 `8000` 端口，提供以下主要端点：

- `GET /`：健康检查
- `GET /webhooks/approval` & `POST /webhooks/approval`：企业微信审批状态变更回调（`sys_approval_change`）
- `POST /audit/run`：手动触发日审或月审终审
- `POST /audit/weekly`、`POST /audit/monthly`、`POST /audit/check_expiry`、`POST /audit/vacation`：手动触发周审/月审/调休催用/企微假期余额与堆积审计
- `GET/POST/DELETE /holidays`、`POST /holidays/seed/{year}`、`POST /holidays/annual_reminder`：法定节假日日历维护
- `POST /test/send_email`：测试 SMTP 连通性

---

## 7. 诊断与本地测试

```bash
# 导出脱敏自检诊断包
docker exec wecom-attendance-app python -m attendance_audit_integration.diagnostics

# 本地运行单元测试（含架构图↔代码溯源对账门禁）
PYTHONPATH=src pytest -m unit
```
