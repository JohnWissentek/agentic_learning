#!/usr/bin/env python3
"""Python 标准库与常用函数「官方级中文悬浮提示（Hover Docstring）」汉化脚本。

作用：
直接为当前工作区 Python 解释器（Python 3.13）的标准库源文件注入「三段式中文说明书」：
1. 【是什么】（模块/函数/类的角色定位）
2. 【功能作用】（大白话解释它解决什么问题）
3. 【常用方法】（真实代码里的标准用法示例）

特点：
- 只更新或补充 `\"\"\"...\"\"\"` 文档字符串（Docstring），100% 不触碰任何可执行代码逻辑；
- 保留原英文说明折叠在底部备查，上方直接展示清晰的中文卡片；
- 零插件、零网络依赖，Antigravity IDE 原生鼠标悬停（Hover）直接秒出中文！
"""
from __future__ import annotations

import ast
from pathlib import Path

STDLIB_DIR = Path("/Users/john/.local/share/uv/python/cpython-3.13.14-macos-aarch64-none/lib/python3.13")
MARKER = "【中文导读】"

# 1. 常用标准库模块级（Module-level）中文悬浮卡片
MODULE_DOCS: dict[str, str] = {
    "__future__.py": """【中文导读】Python 新语法特性兼容开关库（`__future__`）
- **是什么**：Python 官方内置的编译期语法开关模块（不是普通业务函数库）。
- **功能作用**：让当前文件提前启用新版本 Python 的语法规则（最常见的是 `from __future__ import annotations`）。
- **使用方法**：必须写在 `.py` 文件最顶部的第一行代码；读业务逻辑时 **100% 可以直接跳过**。""",

    "io.py": """【中文导读】内存读写与输入输出流模块（`io`）
- **是什么**：Python 官方负责“读写数据流（Stream）”的核心底层模块。
- **功能作用**：不用真的在硬盘上新建临时文件，就能直接在**内存**里开辟一个“虚拟记事本”（`io.StringIO` 存文字，`io.BytesIO` 存二进制如 PDF/Excel），速度极快且不留垃圾文件。
- **常用方法**：
  1. `buf = io.StringIO()`：在内存里新建一个空白文字草稿本
  2. `buf.write("你好")` 或配合 `redirect_stdout(buf)`：把文字写进草稿本
  3. `text = buf.getvalue()`：一次性取出草稿本里的全部文字""",

    "ast.py": """【中文导读】Python 抽象语法树拆解器（`ast` = Abstract Syntax Tree）
- **是什么**：Python 官方自带的“代码 X 光透视仪”。
- **功能作用**：**不运行代码**，直接把一段 Python 源码文本解析成一颗结构树，精准提取出里面有哪些类（`ClassDef`）、哪些函数（`FunctionDef`）、哪些导入（`Import`）以及各自的行号。
- **常用方法**：
  1. `tree = ast.parse(源码文本)`：把代码拆解成语法树
  2. `ast.walk(tree)`：遍历语法树里的每一个零件
  3. `ast.get_docstring(node)`：提取函数或类开头写的三引号说明文字""",

    "re/__init__.py": """【中文导读】正则表达式文本搜索与提取模块（`re` = Regular Expression）
- **是什么**：Python 官方的“高级文本放大镜与批量替换器”。
- **功能作用**：按你指定的格式规律（比如“找所有以 `/api/` 开头的网址”“找所有 11 位手机号”），在几千行的网页或日志里一秒抓取目标文字。
- **常用方法**：
  1. `re.search(规律, 文本)`：找第一个匹配的位置
  2. `re.findall(规律, 文本)` / `re.finditer(规律, 文本)`：把所有匹配的内容全抓出来
  3. `re.sub(规律, 新文字, 原文本)`：按规律批量替换（常用于密码/手机号脱敏）""",

    "sys.py": """【中文导读】Python 系统运行时与命令行传声筒（`sys` = System）
- **是什么**：负责跟当前运行的 Python 解释器本身对话的内置模块。
- **功能作用**：获取你在终端敲命令时传入的参数、控制程序正常或报错退出、查看模块搜索路径。
- **常用方法**：
  1. `sys.argv`：列表，装着你在终端敲命令时后面跟的参数（`sys.argv[1]` 就是第一个参数）
  2. `sys.exit(0)`：立刻结束程序（`0` 代表成功，非 `0` 代表报错失败）
  3. `sys.stdout.write(...)`：往终端屏幕上打印文字""",

    "contextlib.py": """【中文导读】上下文管理器与临时环境改道工具（`contextlib`）
- **是什么**：专门配合 `with ...:` 语句使用的“临时状态开关”工具箱。
- **功能作用**：在进入 `with` 代码块时临时开启某个设置（比如把屏幕输出改道、忽略特定错误），离开 `with` 块时**自动恢复原状**，绝不漏关。
- **常用方法**：
  1. `with redirect_stdout(buf):`：在这几行代码里，把所有 `print()` 打印的字临时引流进 `buf` 内存本子里
  2. `with suppress(FileNotFoundError):`：临时忽略“文件不存在”错误""",

    "pathlib/__init__.py": """【中文导读】现代文件与文件夹路径管家（`pathlib.Path`）
- **是什么**：Python 3 最推荐使用的文件路径操作库（替代老旧难读的 `os.path`）。
- **功能作用**：让你能像搭积木一样用斜杠 `/` 拼接文件夹路径，并自带查文件在不在、建文件夹、直接读写文件内容的快捷方法。
- **常用方法**：
  1. `p = Path("文件夹") / "子文件.md"`：用 `/` 安全拼接路径（自动兼容 Mac/Windows）
  2. `p.exists()` / `p.is_dir()` / `p.is_file()`：判断路径是否存在、是目录还是文件
  3. `p.read_text(encoding="utf-8")` / `p.write_text(内容)`：一行代码读出或写入整个文件
  4. `p.rglob("*.py")`：递归找出该文件夹下所有的 `.py` 文件""",

    "json/__init__.py": """【中文导读】JSON 数据格式转换器（`json`）
- **是什么**：负责在“Python 字典/列表”和“网络通用 JSON 字符串”之间互相翻译的官方模块。
- **功能作用**：大模型返回的结果、网页前端发来的请求、配置文件（`.json`）全都是 JSON 格式，全靠它来拆包和打包。
- **常用方法**：
  1. `data = json.loads(文本)`：把 JSON 字符串拆成 Python 字典（`dict`）
  2. `text = json.dumps(字典, ensure_ascii=False)`：把 Python 字典打包成 JSON 字符串（加 `ensure_ascii=False` 保持中文不被转成乱码）""",

    "os.py": """【中文导读】操作系统与环境变量接口（`os` = Operating System）
- **是什么**：Python 与电脑操作系统（macOS / Linux / Windows）打交道的基础模块。
- **功能作用**：在实际项目里，90% 的场景是用来读取环境变量（`.env` 里的密钥、开关、端口号）。
- **常用方法**：
  1. `os.getenv("DASHSCOPE_API_KEY", "默认值")`：安全读取环境变量，没配就返回默认值
  2. `os.environ["名字"]`：读取或修改当前进程的环境变量""",

    "logging/__init__.py": """【中文导读】后台运行日志记录仪（`logging`）
- **是什么**：企业级程序用来替代简陋 `print()` 的黑匣子记录系统。
- **功能作用**：自动给每条运行记录加上“精确时间、模块名、严重级别（INFO/WARNING/ERROR）”，方便服务器出问题时事后查账。
- **常用方法**：
  1. `logger = logging.getLogger(__name__)`：获取当前文件的专属记录仪
  2. `logger.info("正常进展")` / `logger.warning("警告：重试中")` / `logger.error("严重报错")`""",

    "datetime.py": """【中文导读】日期、时间与时区日历模块（`datetime`）
- **是什么**：处理年、月、日、时、分、秒以及时间差计算的官方日历库。
- **功能作用**：考勤算迟到分钟数、董事长助理算“3个工作日后截止日期”、定时任务看“现在是不是早上 08:30”全靠它。
- **常用方法**：
  1. `datetime.now()` / `date.today()`：获取此时此刻的时间 / 今天的日期
  2. `timedelta(days=3, hours=2)`：表示“3天零2个小时”的时间跨度，可直接跟日期做加减法
  3. `dt.strftime("%Y-%m-%d %H:%M")`：把时间格式化成人类好读的 `"2026-11-30 14:30"` 字符串""",

    "sqlite3/__init__.py": """【中文导读】本地轻量级关系型数据库（`sqlite3`）
- **是什么**：Python 内置的零配置 SQL 数据库引擎。
- **功能作用**：不需要单独装数据库服务器，直接把所有业务表格（如待办任务表、审计台账表、消息防重表）存在一个本地 `.db` 文件里，支持完整的 SQL 查询与事务保护。
- **常用方法**：
  1. `conn = sqlite3.connect("app.db")`：打开数据库文件
  2. `conn.execute("SELECT * FROM items WHERE id = ?", (item_id,))`：带参数安全执行 SQL""",

    "asyncio/__init__.py": """【中文导读】异步高并发调度引擎（`asyncio`）
- **是什么**：Python 用来管理 `async def` 异步函数的核心调度器。
- **功能作用**：当程序在等大模型思考（需要 5~10 秒）或等企微接口返回时，让程序不要傻等卡死，而是趁机去发心跳提示或响应其他网页请求。
- **常用方法**：
  1. `await asyncio.sleep(5)`：当前任务非阻塞等待 5 秒
  2. `await asyncio.to_thread(耗时函数)`：把普通耗时操作放到后台线程跑，不卡住主网页""",

    "typing.py": """【中文导读】代码类型标注说明书工具箱（`typing`）
- **是什么**：专门用来给变量和函数参数贴“数据类型标签”的模块。
- **功能作用**：不影响代码运行结果，纯粹是为了告诉读码人和 IDE：“这个变量里装的是字典还是列表、允许填哪几个固定词”。
- **常用标签**：
  1. `Any`：任意类型都可以
  2. `Literal["daily", "weekly"]`：规定只能填括号里列出的这几个固定词之一
  3. `Callable`：代表这里传进来的是一个可调用的函数""",
}

# 2. 模块内高频符号（变量 / 类 / 函数）的专属中文说明
SYMBOL_DOCS: dict[tuple[str, str], str] = {
    ("__future__.py", "annotations"): """【中文导读】现代类型标注延迟求值开关（`from __future__ import annotations`）
- **它是什么**：不是函数，而是文件顶部的**编译期语法开关**（`_Feature` 对象）。
- **功能作用**：
  1. 允许你在代码里直接写现代清爽的类型简写（例如 `str | None`、`list[Path]`、`dict[str, int]`）；
  2. 让 Python 先不急着在启动时执行类型标注，哪怕你在第 20 行引用了第 200 行才定义的类也不会报错。
- **使用方法**：固定放在 `.py` 文件最开头第一行；**读业务逻辑时 100% 直接略过即可！**""",

    ("contextlib.py", "redirect_stdout"): """【中文导读】标准输出临时改道器（`redirect_stdout`）
- **它是什么**：一个上下文管理器（配合 `with` 语句使用的工具类）。
- **功能作用**：正常情况下 `print()` 会把字直接打到终端屏幕上；用 `with redirect_stdout(草稿本):` 包住一段代码后，这段代码里所有 `print()` 打出来的字都会被**自动截获并存进草稿本（如 `io.StringIO`）**里。
- **使用方法**：
  ```python
  buf = io.StringIO()
  with redirect_stdout(buf):
      xray_directory(target)  # 里面所有的 print 都被装进了 buf
  text = buf.getvalue()       # 拿到全部打印文本，既能显示到屏幕，又能存成 .md 文件
  ```""",

    ("io.py", "StringIO"): """【中文导读】内存文本草稿本（`io.StringIO`）
- **它是什么**：在内存里模拟出来的一个“虚拟文本文件”类。
- **功能作用**：当你想把很多段 `print()` 输出拼成一篇完整的报告，又不想在硬盘上建临时文件时，用它在内存里接住所有文字，最后用 `.getvalue()` 一次性取出来。
- **使用方法**：
  1. `buf = io.StringIO()`：创建内存草稿本
  2. `buf.getvalue()`：取出里面攒下的全部字符串""",

    ("pathlib/_local.py", "Path"): """【中文导读】文件与目录路径对象（`pathlib.Path`）
- **它是什么**：代表电脑上一个文件路径或文件夹路径的核心类。
- **功能作用**：把原本枯燥的字符串路径变成一个带超能力的“路径管家”，自带拼路径、查存在、读文件、写文件、找子文件等全套方法。
- **常用方法**：
  - `Path(__file__).resolve().parent`：获取当前代码文件所在的文件夹绝对路径
  - `path.exists()` / `path.is_dir()` / `path.is_file()`：检查路径在不在、是文件夹还是文件
  - `path.read_text(encoding="utf-8")`：直接把整个文件内容读成字符串
  - `path.write_text(内容, encoding="utf-8")`：直接把字符串写进文件""",

    ("ast.py", "parse"): """【中文导读】将 Python 源码文本拆解为抽象语法树（`ast.parse`）
- **它是什么**：`ast` 模块最核心的入口函数。
- **功能作用**：**不运行代码**，把传入的 `.py` 源码字符串解析成一颗结构树（`ast.Module`），供后续遍历提取里面的类、函数、装饰器和 `import` 依赖。
- **使用方法**：`tree = ast.parse(源码字符串)`""",

    ("ast.py", "walk"): """【中文导读】遍历语法树中的所有代码节点（`ast.walk`）
- **它是什么**：`ast` 模块的树节点遍历函数。
- **功能作用**：把整棵代码语法树里大大小小的所有节点（无论是顶层函数还是嵌套在里面的子函数、`import` 语句）挨个掏出来给你检查。
- **使用方法**：`for node in ast.walk(tree): ...`""",

    ("ast.py", "get_docstring"): """【中文导读】提取函数、类或文件顶部的三引号说明文字（`ast.get_docstring`）
- **它是什么**：`ast` 模块的文档字符串提取函数。
- **功能作用**：把写在 `def 函数():`、`class 类:` 或文件最开头的 `'''中文说明'''` 干净地提取出来；如果没有写说明则返回 `None`。
- **使用方法**：`doc = ast.get_docstring(node)`""",
}


def _prepend_module_doc(file_path: Path, cn_doc: str) -> bool:
    if not file_path.is_file():
        return False
    text = file_path.read_text(encoding="utf-8")
    if MARKER in text:
        return False

    try:
        tree = ast.parse(text)
    except SyntaxError:
        return False

    if (
        tree.body
        and isinstance(tree.body[0], ast.Expr)
        and isinstance(tree.body[0].value, ast.Constant)
        and isinstance(tree.body[0].value.value, str)
    ):
        old_doc = tree.body[0].value.value
        new_doc = f"{cn_doc}\n\n---\n*(以下为 Python 官方原始英文说明)*\n{old_doc}"
        lines = text.splitlines(keepends=True)
        start_ln = tree.body[0].lineno - 1
        end_ln = (tree.body[0].end_lineno or tree.body[0].lineno)
        replacement = f'r"""{new_doc}"""\n'
        new_text = "".join(lines[:start_ln]) + replacement + "".join(lines[end_ln:])
    else:
        new_text = f'r"""{cn_doc}"""\n' + text

    file_path.write_text(new_text, encoding="utf-8")
    return True


def _inject_symbol_doc(file_path: Path, symbol_name: str, cn_doc: str) -> bool:
    if not file_path.is_file():
        return False
    text = file_path.read_text(encoding="utf-8")
    if cn_doc.splitlines()[0] in text:
        return False

    try:
        tree = ast.parse(text)
    except SyntaxError:
        return False

    lines = text.splitlines(keepends=True)
    for node in tree.body:
        # Case 1: 顶层变量赋值（如 __future__.py 里的 annotations = _Feature(...)）
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == symbol_name:
                    end_ln = node.end_lineno or node.lineno
                    doc_stmt = f'"""{cn_doc}"""\n'
                    new_text = "".join(lines[:end_ln]) + doc_stmt + "".join(lines[end_ln:])
                    file_path.write_text(new_text, encoding="utf-8")
                    return True
        # Case 2: 顶层函数或类定义（如 def parse / class StringIO / def redirect_stdout）
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == symbol_name:
            first_stmt = node.body[0] if node.body else None
            indent = "    "
            if (
                first_stmt
                and isinstance(first_stmt, ast.Expr)
                and isinstance(first_stmt.value, ast.Constant)
                and isinstance(first_stmt.value.value, str)
            ):
                old_doc = first_stmt.value.value
                new_doc = f"{cn_doc}\n\n---\n{old_doc}"
                start_ln = first_stmt.lineno - 1
                end_ln = first_stmt.end_lineno or first_stmt.lineno
                replacement = f'{indent}"""{new_doc}"""\n'
                new_text = "".join(lines[:start_ln]) + replacement + "".join(lines[end_ln:])
            else:
                insert_ln = (first_stmt.lineno - 1) if first_stmt else node.lineno
                replacement = f'{indent}"""{cn_doc}"""\n'
                new_text = "".join(lines[:insert_ln]) + replacement + "".join(lines[insert_ln:])
            file_path.write_text(new_text, encoding="utf-8")
            return True
    return False


def main() -> None:
    if not STDLIB_DIR.is_dir():
        print(f"❌ 未找到本地 Python 3.13 标准库目录：{STDLIB_DIR}")
        return

    mod_count = 0
    for rel_path, cn_doc in MODULE_DOCS.items():
        if _prepend_module_doc(STDLIB_DIR / rel_path, cn_doc):
            mod_count += 1
            print(f"✅ 已汉化模块悬浮说明：{rel_path}")

    sym_count = 0
    for (rel_path, sym_name), cn_doc in SYMBOL_DOCS.items():
        if _inject_symbol_doc(STDLIB_DIR / rel_path, sym_name, cn_doc):
            sym_count += 1
            print(f"✅ 已汉化符号悬浮说明：{rel_path} -> {sym_name}")

    # 同步给 pathlib/__init__.py 也注入 Path 说明（兼容不同跳转入口）
    _inject_symbol_doc(STDLIB_DIR / "pathlib/__init__.py", "Path", SYMBOL_DOCS[("pathlib/_local.py", "Path")])

    print(f"\n🎉 完成！共升级 {mod_count} 个核心模块、{sym_count} 个高频符号的原生中文悬浮说明。")


if __name__ == "__main__":
    main()
