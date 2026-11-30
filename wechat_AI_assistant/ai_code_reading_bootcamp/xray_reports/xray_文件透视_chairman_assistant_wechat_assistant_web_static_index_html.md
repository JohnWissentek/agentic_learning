# 🩻 代码 X 光透视报告：`wechat_AI_assistant/chairman_assistant/src/wechat_assistant/web/static/index.html`

- **扫描目标**：`/Users/john/Desktop/agentic_learning/wechat_AI_assistant/chairman_assistant/src/wechat_assistant/web/static/index.html`
- **复跑命令**：`python3 wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py wechat_AI_assistant/chairman_assistant/src/wechat_assistant/web/static/index.html`

```text
==============================================================================
🌐 网页前端文件：/Users/john/Desktop/agentic_learning/wechat_AI_assistant/chairman_assistant/src/wechat_assistant/web/static/index.html ｜ 共 2803 行
==============================================================================

📐 三段式解剖（读网页绝不从第 1 行读 CSS 样式！）：
   1. 外观样式区 <style>  ：L7 - L1321（1315 行）→ 改颜色/排版才看，平时直接折叠跳过！
   2. 页面骨架区 <body>   ：L1323 - L1509（187 行）→ 按钮、表格、弹窗长什么样
   3. 交互大脑区 <script> ：L1510 - L2801（1292 行）→ 点按钮后发什么请求、怎么刷新画面（重点！）

🔌 网页向后端发起的接口请求（共 21 处，用这些路径去后端 app.py 搜！）：
   L1664 -> /api/auth/request-code
   L1676 -> /api/auth/verify-code
   L1690 -> /api/auth/logout
   L1698 -> /api/sync/onedrive
   L1949 -> /api/items/${id}
   L1959 -> /api/items/${id}/complete
   L1962 -> /api/items/${id}
   L1973 -> /api/items
   L1986 -> /api/items/${res.created_ids[0]}/complete
   L1996 -> /api/items/${id}
   L2033 -> /api/items/${id}/complete
   L2035 -> /api/items/${id}/start
   L2037 -> /api/items/${id}
   L2040 -> /api/items/${id}
   L2090 -> /api/items/${id}
   L2172 -> /api/items
   L2224 -> /api/items/${id}/promote
   L2331 -> /api/items/${id}
   L2755 -> /api/items/${itemId}/note
   L2782 -> /api/dashboard/overview
   L2788 -> /api/auth/me

⚡ 核心交互与启动函数（共 63 个函数，精选 25 个主入口/异步交互）：
   L1637 async function api(url, opts = {})
   L1661 async function requestCode()
   L1669 async function verifyCode()
   L1689 async function logout()
   L1694 async function syncOneDrive(btn)
   L1780 function renderActiveView()
   L1805 function renderMainTable(root)
   L1947 async function patchField(id, field, val)
   L1957 async function toggleItemDone(id, checked)
   L1968 async function quickAddItem(inputEl, listType, markDone)
   L1995 async function deleteItem(id)
   L2030 async function applyStatus(id, key, curListType)
   L2053 async function applyPriority(id, p)
   L2065 async function applyDomain(id, rawDomain)
   L2086 async function saveTimeline(id)
   L2169 async function submitNewItem()
   L2223 async function submitPromote(id)
   L2239 function renderGanttView(root)
   L2327 async function onUp()
   L2350 function renderWorkloadView(root)
   L2406 function renderAnalyticsView(root)
   L2624 function renderTaskDrawer()
   L2744 async function submitDrawerNote(itemId)
   L2781 async function loadOverview()
   L2787 async function boot()
   ... 其余 38 个页面小工具函数已省略，可在 IDE 按 Cmd+Shift+O 搜索。
```
