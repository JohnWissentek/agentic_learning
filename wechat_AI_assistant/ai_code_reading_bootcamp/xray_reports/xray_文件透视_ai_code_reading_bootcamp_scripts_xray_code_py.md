# 🩻 代码 X 光透视报告：`wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py`

- **扫描目标**：`/Users/john/Desktop/agentic_learning/wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py`
- **复跑命令**：`python3 wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py`

```text
==============================================================================
📄 文件：/Users/john/Desktop/agentic_learning/wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py
🏷️ 角色：🧰 工具与辅助模块 ｜ 共 490 行
📝 职责：离线代码 X 光机：零第三方依赖，一键看清任意 Python 文件、网页 HTML/JS 或整个项目目录的骨架。
==============================================================================

📚 本文件用到的 Python 官方/第三方工具包（大白话中文词典，不怕英文单词）：
   · __future__ (annotations)       👉 【新语法兼容开关】允许写 str | None 等现代类型标注，不参与业务计算，读代码直接跳过
   · ast                            👉 【代码语法拆解器】Python自带，不运行代码即可把 .py 拆成类、函数、行号的结构树
   · io                             👉 【内存读写草稿本】不用真在硬盘建文件，直接在内存里模拟一个文本本子（StringIO）或字节本子（BytesIO）
   · re                             👉 【正则表达式文本放大镜】按特定格式规律（如手机号、日期、网址接口）在长文本里精准搜索或替换
   · sys                            👉 【Python系统传声筒】读取终端命令行参数（sys.argv）、控制程序退出码（sys.exit）
   · contextlib (redirect_stdout)   👉 【上下文与临时改道工具】常用于 with 语句块（如 redirect_stdout 临时把屏幕打印引流到内存）
   · pathlib (Path)                 👉 【文件与路径管家（Path）】用 `/` 直观拼接文件夹路径，并提供 .exists() 查存在、.read_text() 读文件

⭐ 顶层对外主函数（没有下划线开头，先看这些！共 4 个）：
   L182 -L272  (  91行) xray_python_file()
       └─ 透视单个 Python 文件：用 AST 语法树拆出内部依赖、HTTP 路由、类定义、对外主函数与内部小帮手。
   L275 -L333  (  59行) xray_html_file()
       └─ 透视单个网页 HTML 文件：定位 <style>/<body>/<script> 三段行号区间，并提取所有后端 API 请求与核心 JS …
   L336 -L387  (  52行) xray_directory()
       └─ 透视整个项目目录：扫描全部源码与网页文件，按「入口 -> 红区 -> 配置 -> 核心流程」分组并展示调用关系。
   L433 -L486  (  54行) main()
       └─ 命令行总入口：解析目标路径与保存参数，分派给目录/Python/HTML 透视函数，并同步落盘 Markdown 报告。

🔧 内部小帮手函数（下划线 `_` 开头，主流程看懂前先跳过！共 7 个）：
   L93  -L101  (  9行) _first_line()  — 提取函数或文件顶部中文说明（docstring）的第一句有效文字，超长自动截断。
   L104 -L115  ( 12行) _decorator_routes()  — 扫描函数头顶的 @app.get / @app.post 等装饰器，提取对外暴露的 HTTP 网址接口。
   L118 -L135  ( 18行) _collect_local_imports()  — 从 AST 语法树中筛选出当前文件调用了本项目内部的哪些模块（过滤掉第三方库）。
   L138 -L162  ( 25行) _collect_external_imports_glossary()  — 提取本文件顶部 import 的 Python 官方库与第三方库，并自动匹配大白话中文解释。
   L165 -L179  ( 15行) _guess_role()  — 根据文件名自动判定代码角色并打上 1~6 阅读优先级（🚪入口 -> 🔴红区 -> ⚙️配置 -> 🧠核心流程）。
   L390 -L414  ( 25行) _build_report_filename()  — 根据扫描目标路径自动生成干净、去重的 Markdown 报告保存路径（默认存入 xray_reports/）。
   L417 -L430  ( 14行) _save_markdown_report()  — 将终端输出的透视结果包装成带标题和复跑命令的 Markdown 文档并写入磁盘。

💡 建议读法：先看上面的「⭐ 对外主函数」和「🌐 HTTP 接口」，在 IDE 里按 Cmd+G 跳过去，遇到不懂的小函数再按 F12 钻进去。
```
