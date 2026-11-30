# 第 3 课：Python 与网页代码速成词典（第 2 小时后 30 分钟 ～ 第 3 小时前 30 分钟）

> **本课目标**：你不打算当专职程序员，不需要背几百页 Python 教材。你项目里 **95% 的代码翻来覆去只用了下面这 15 个语法、8 个命名习惯和 6 个逻辑套路**。把这页当“随身查字典”，高铁上过一遍，以后遇到怪符号回来查就行。

---

## 一、先看懂程序员的「起名潜规则」（不用读函数体，光看名字就懂七八成）

程序员给东西起名字非常死板，这反而是你的大福利——看到形状就知道它是干嘛的：

| 名字长什么样 | 代表什么身份 | 你项目里的真例子 |
| :--- | :--- | :--- |
| **`_单下划线开头`** | **内部小帮手**（只在当前文件里用，外面不调它；**初次读代码先跳过！**） | `_format_raw_punches()`、`_approval_day_hours()` |
| **`全大写_下划线`** | **死规矩常量**（写死的阈值、配置名，运行中不改） | `PASSIVE_OFFSET_MONTHLY_CAP_HOURS = 4.0`、`ADMIN_EMAILS` |
| **`每个单词首字母大写`** | **数据模板 / 蓝图（`class`）**，像一张空白表格模板 | `CaseDossier`、`EmployeePeriodRow`、`ChiefOfStaffEngine` |
| **`全小写_下划线`** | **函数（动作）或变量（具体数据）** | `run_five_layer_hard_rules`、`period_start` |
| **`is_` / `has_` 开头** | **判断题**，结果永远只有「是（`True`）」或「否（`False`）」 | `is_sales`、`is_statutory_holiday`、`has_quota_anchor` |
| **`get_` / `load_` / `fetch_` / `read_`** | **只读拿数据**（不改东西，放心看） | `load_holiday_calendar`、`fetch_punches`、`read_punch_timeline` |
| **`build_` / `make_` / `format_` / `render_`** | **拼装/排版**（把数据拼成文字、HTML、Excel、PDF） | `render_pdf_report`、`format_decision_card` |
| **`check_` / `verify_` / `validate_`** | **安检门 / 验钞机**（专门挑错、拦风险） | `verify_verdicts`、`_check_tech_support_two_level` |
| **`save_` / `sync_` / `commit_` / `send_`** | **动真格的写操作**（落盘、改库、发邮件，审计重点盯这些！） | `save_baseline_state`、`commit_pending_proposal`、`send_html_email` |

---

## 二、你项目里天天见的 15 个 Python 特殊语法（全部用你自己的真代码举例）

### 1. `from A import B` —— “借外部工具”
```python
from attendance_audit_integration.verifier import verify_verdicts
```
**大白话**：从本项目的 `verifier.py` 文件里，把 `verify_verdicts` 这个验钞函数借过来用。  
**读码技巧**：打开任何文件先扫最上面 10～30 行 `from ... import ...`，立刻知道**这个文件依赖了哪些同事**；按 `Cmd+点击` 可以直接飞去那个文件。

---

### 2. `def 函数名(参数: 类型 = 默认值) -> 返回类型:` —— “一台带说明书的加工机”
看你考勤项目 `agentic_workflow.py` 里的真实函数头：
```python
def load_holiday_calendar(start: date, end: date) -> tuple[set[date], set[date]]:
```
拆开看一点都不吓人：
- `def`：开始定义一个函数（加工机）。
- `start: date, end: date`：入口要喂两个日期（`: date` 只是给人和 IDE 看的类型标签，不是计算符号）。
- `-> tuple[set[date], set[date]]`：出口会吐出「一对集合」（放假日集合，补班日集合）。
- 看到参数里夹着一个孤零零的 `*`（比如 `def run_agentic_audit_pipeline(..., *, force_run: bool = False)`）：意思只是“星号后面的开关参数，调用时必须写清名字 `force_run=True`，防止传错顺序”。

---

### 3. `str | None` —— “可能是文字，也可能是空的”
```python
statutory_pay_days: set[date] | None = None
```
**大白话**：竖线 `|` 就是中文里的**「或者」**。意思是“这个参数可以传一个日期集合，也可以不传（默认 `None`，表示空/没有）”。旧写法叫 `Optional[str]`，意思完全一样。

---

### 4. `f"...{变量}..."` —— “填空题字符串”
```python
f"单号 {sp_no} 审批加班 {hrs}h，实际打卡仅 {span_h}h"
```
**大白话**：引号前面多了一个 `f`，花括号 `{}` 里的变量会自动替换成真实数值，拼成一句完整的话。

---

### 5. Python 里 4 种装数据的“盒子”（认清括号形状就行！）

| 盒子符号 | 英文名 | 生活比喻 | 特点与常见操作 |
| :--- | :--- | :--- | :--- |
| **`[a, b, c]`** | `list`（列表） | **排好队的清单** | 有顺序、可重复；`len(x)` 算有几条，`x[0]` 拿第 1 条，`x[-1]` 拿最后 1 条，`x.append(新)` 往队尾加 |
| **`{"姓名": "王旭", "工时": 8}`** | `dict`（字典） | **Excel 一行 / 档案袋** | 按「标签名（键）」取「内容（值）」；`d["姓名"]` 或安全写法 `d.get("姓名", "默认")` |
| **`{date(4,5), date(5,1)}`** | `set`（集合） | **自动去重的花名册** | 自动去重；`if day in holidays:` 判断某天在不在放假名单里，速度极快；`A & B` 求交集，`A - B` 求差集 |
| **`("销售经理", "销售助理")`** | `tuple`（元组） | **塑封锁死的清单** | 和列表很像，但创建后不能增删修改，常用来放固定名单 |

---

### 6. `class 名字(BaseModel):` —— “带安检的标准化表单”
看你 `schemas.py` 第 52 行：
```python
class CaseDossier(BaseModel):
    case_id: str
    employee_name: str
    is_sales_excluded: bool = False
    approved_overtime_hours: float = 0.0
```
**大白话**：这是 Pydantic 库提供的“强校验表单”。以后整个程序里传来传去的“考勤案卷”，必须严格按这张表填字段；少填必填项或把数字填成乱码，程序当场报错拦住，防止带着脏数据往下算。

---

### 7. `class` 里的 `self` —— “我自己”
看你《董事长助理》`graph.py` 第 428 行：
```python
class ChiefOfStaffEngine:
    def __init__(self, settings, db):
        self.settings = settings
        self.db = db

    def handle_incoming_turn(self, message):
        self.db.save(...)
```
**大白话**：
- `class` 是一张「岗位说明书」，`__init__` 是**员工入职办手续**（把配置 `settings` 和数据库 `db` 领到自己工位上存成 `self.settings`、`self.db`）。
- 后面每个方法括号里第一个参数 `self`，永远指**“我自己这个实例”**，调用时不需要传它，你在读代码时把它心里默念成“本引擎自己的”就行。

---

### 8. `@` 开头挂在函数头上的那一行（装饰器）—— “给函数贴封条/挂分机号”
看你考勤项目 `main.py` 第 176 行：
```python
@app.post("/audit/weekly", dependencies=[Depends(verify_admin_token)])
def run_weekly_audit(background_tasks: BackgroundTasks):
```
**大白话**：`@` 不是什么神秘运算，就是给下面这个函数**贴一块功能铭牌**：
- `@app.post("/audit/weekly", ...)` = 把这个函数挂到网址 `POST /audit/weekly` 上，且进来之前必须先过 `verify_admin_token` 门卫查令牌！
- `@pytest.mark.unit` = 给这条测试贴个“单元测试”标签。

---

### 9. 列表/字典推导式 —— “一行过滤筛选器”（新手最容易看懵的语法！）
看你 `agentic_baseline.py` 第 806 行：
```python
valid_approvals = [
    a for a in approvals if str(a.get("status", "")).lower() == "approved"
]
```
**记住 3 段拆解法（倒着读！）**：
1. 先看中间 `for a in approvals`：把 `approvals` 里的每一张审批单依次拿出来，临时叫它 `a`；
2. 再看后面 `if ... == "approved"`：只留下状态等于 `"approved"`（已通过）的；
3. 最后看最前面 `a`：把留下的 `a` 装进新列表 `valid_approvals`。

整句翻译成人话就一句：**“从所有审批单里，挑出已通过的单子。”**  
如果是 `{r.wecom_userid.lower(): i for i, r in enumerate(rows)}`（花括号带冒号），就是把清单做成一本「按工号查行号的速查字典」。

---

### 10. `.get("键", 默认值)` 和 `a or b or ""` —— “防空兜底链”
```python
reason_str = str(app.get("reason_text") or app.get("reason") or "")
```
**大白话**：
- `app.get("reason_text")`：去字典里拿 `"reason_text"`，拿不到返回空（不会崩溃）；
- `or` 连起来的意思是：**“优先用第 1 个有内容的；要是空的就用第 2 个；再空就给空字符串 `""`。”**

---

### 11. `try / except / finally` —— “先干活、出错兜底、最后必收尾”
```python
try:
    return self._post_chat(self.model, messages)
except Exception as primary_err:
    logger.warning("主模型失败，降级备选模型")
    return self._post_chat(self.fallback_model, messages)
```
**大白话**：
- `try:` 先正常调用主模型 `qwen3.8-max`；
- `except Exception as primary_err:` 万一网络超时或报错，抓过来记条警告日志，自动改调备选模型 `qwen-max`；
- 如果后面还有 `finally:`：不管上面成功还是报错，**最后都必须执行**（比如关闭数据库连接、释放文件锁）。

---

### 12. `with ... as ...:` —— “自动借、自动还”
```python
with httpx.Client(timeout=timeout) as client:
    ...
```
**大白话**：跟借会议室一样，进缩进块时自动打开网络连接/文件，走出缩进块时**自动帮你关掉释放**，防止忘了关把服务器内存撑爆。

---

### 13. `async def` 和 `await` —— “餐厅点菜不干等”
在你的《董事长助理》`web/app.py` 和 `index.html` 里经常看到：
```python
async def force_sync_onedrive():
    urls = await asyncio.to_thread(od_client.sync_all_lists, store)
    return {"synced": True, "urls": urls}
```
**大白话**：同步 OneDrive 可能要等 5 秒。加上 `async` 和 `await`，意思是“发出去等它干活的这 5 秒里，前台服务员先去接别的消息，别把整个网站卡死；等它干完了再回来接着往下走”。**读业务逻辑时，把 `async` 和 `await` 直接忽略掉，按普通顺序往下读就行！**

---

### 14. 缩进（4 个空格）决定「谁归谁管」
Python 不用大括号 `{}` 分段落，全靠**行首缩进**！
```python
if is_sales:
    ot_bucket = None          # 缩进在 if 里面：只有销售才执行这行
print("每个人都执行这行")       # 退回外面了：不管是不是销售都会执行
```
**IDE 技巧**：Antigravity 里每层缩进都有一条淡淡的竖线，顺着竖线往下看就能知道一个 `if` 或 `for` 循环到哪一行结束。

---

### 15. `if __name__ == "__main__":` —— “亲自点名才开工”
```python
if __name__ == "__main__":
    main()
```
**大白话**：只有你在终端直接运行 `python -m attendance_audit_integration.cli` 时，这段才会执行；如果别的文件只是 `import cli` 借用里面的东西，这段不会自动跑。**见到这行，你就知道这个文件可以直接运行！**

---

## 三、你项目里反复出现的 6 种「基础算法与逻辑套路」

你之前觉得“看不懂里面的基本算法流程”，其实你的业务系统里**几乎没有高数/竞赛算法**，99% 都是下面这 6 个生活常识套路：

1. **套路 1：早退出（先剔除例外，再算正常）**
   ```python
   if not is_active:
       continue          # 离职员工直接跳过，不管后面 500 行！
   if is_exempt:
       actual_days += 1.0
       continue          # 免打卡高管直接记出勤，跳过！
   ```
   **读法**：看到 `continue`（跳过本轮，看下一个人/下一天）或 `return`（直接交卷离开函数），就不用再往下脑补了，思路立刻清爽。

2. **套路 2：区间重叠公式（算跨天假、跨周出差的神公式）**
   ```python
   ov_start = max(st, win_start)   # 两个开始时间取“更晚”的那个
   ov_end = min(et, win_end)       # 两个结束时间取“更早”的那个
   if ov_end <= ov_start:
       return 0.0                  # 没重叠
   hours = (ov_end - ov_start).total_seconds() / 3600.0
   ```
   **大白话**：你项目里算“跨天请假落在今天几点到几点”、“跨周出差落在本周哪几天”，全靠这 2 行 `max` 和 `min`。

3. **套路 3：花名册建索引（以空间换时间）**
   ```python
   name_by_uid = {e["wecom_userid"].lower(): e["name"] for e in employees}
   ```
   **大白话**：先把员工表整理成「小写工号 → 中文姓名」的通讯录，后面查 1,000 张审批单的审批人姓名时，直接 `name_by_uid.get(uid.lower())` 瞬间查出，不用每次遍历全体员工。

4. **套路 4：去重集合防重复统计**
   ```python
   seen_sp_nos: set[str] = set()
   if sp_no in seen_sp_nos:
       continue
   seen_sp_nos.add(sp_no)
   ```
   **大白话**：企微拉审批回看 28 天再拉本周，同一张单可能拉到两次；拿一个小本子 `seen_sp_nos` 记下看过的单号，见过就跳过。

5. **套路 5：按分组建小账本（`setdefault`）**
   ```python
   st_c = cycle_state.setdefault(cs, {"used": 0.0, "count": 0.0})
   st_c["used"] += deducted
   st_c["count"] += 1
   ```
   **大白话**：按每个计薪周期起始日 `cs`（如 `2026-10-26`、`2026-11-26`）建一本独立小账本，没有就新开一本初始为 0，有就直接往里记账。

6. **套路 6：有界重试 + 熔断兜底**
   ```python
   for attempt in range(max_retries + 1):   # 最多 1 次首审 + 2 次返工 = 3 轮封顶
       ...
       if v_res.passed:
           return ...
   # 超过上限跳出循环 → 局部熔断转人工，绝不死循环！
   ```

---

## 四、网页前端 `index.html` 的 5 个骨架零件（看懂你的董事长驾驶舱）

打开 `chairman_assistant/src/wechat_assistant/web/static/index.html`（2,803 行）时，只要认得这 5 块，立刻不再迷路：

1. **`<style> ... </style>`（第 7–1100 行左右）**：管颜色、字号、圆角、阴影。**查业务 Bug 时 100% 折叠跳过！**
2. **`<body> ... </body>`（中间部分）**：页面骨架。看到 `<button onclick="syncOneDrive(this)">` 就懂了——**点这个按钮会去执行下面 `<script>` 里叫 `syncOneDrive` 的函数！**
3. **`<script> ... </script>`（第 1510–2803 行）**：真正的网页大脑（JavaScript）。语法和 Python 几乎互通：`function` 就是 `def`，`const/let` 是定义变量，`if / for` 只是改用大括号 `{}` 而不是缩进。
4. **`fetch("/api/...", { method: "POST", body: JSON.stringify(...) })`**：网页给 Python 后端打电话的唯一渠道（把数据打包成 JSON 文本发过去）。
5. **`boot()`（第 2787 行）**：网页刚打开时自动执行的第 1 个函数——先问后端 `/api/auth/me`「我登录没？」，登录了就调 `loadOverview()` 拉所有任务卡片画到屏幕上。

---

### 🎯 本课自查（不用死记，能答上来 3 条就过关）
1. 看到 `_approval_day_hours()` 开头有个下划线，说明它是什么角色？（内部小帮手，主流程看懂前先跳过）
2. 看到 `[r for r in rows if r.company_name == comp]`，用大白话怎么读？（从 `rows` 里挑出公司名等于 `comp` 的那些行）
3. 在 `index.html` 里看到 `fetch("/api/items", { method: "POST" })`，怎么 3 秒找到对应的 Python 后端代码？（复制 `/api/items` 按 `Cmd+Shift+F` 去搜 `@app.post("/api/items")`）

接下来就是最过瘾的 **[第 4 课：实战演练——亲手顺通《考勤审计》与《董事长助理》](04_实战演练_顺通考勤审计与董事长助理.md)**！
