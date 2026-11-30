#!/usr/bin/env python3
"""离线代码 X 光机：零第三方依赖，一键看清任意 Python 文件、网页 HTML/JS 或整个项目目录的骨架。
运行后不仅在终端打印，还会自动将结果保存为 Markdown 报告至 ai_code_reading_bootcamp/xray_reports/ 目录下。

用法示例（在仓库根目录运行）：
1. 透视整个项目目录（找入口 + 看文件角色 + 看模块谁调谁）：
   python3 wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py wechat_AI_assistant/attendance_audit_integration/src

2. 透视单个 Python 大文件（只看类、对外函数、内部小帮手、HTTP 路由和中文说明）：
   python3 wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py wechat_AI_assistant/attendance_audit_integration/src/attendance_audit_integration/services/agentic_baseline.py

3. 透视网页前端文件（拆出样式/页面骨架/脚本区间 + 列出所有 fetch 后端接口与核心函数）：
   python3 wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py wechat_AI_assistant/chairman_assistant/src/wechat_assistant/web/static/index.html
"""
from __future__ import annotations  # 【新语法开关】允许直接写 str | None 等现代类型标注（读业务时直接跳过）

import ast  # 【代码语法拆解器】不运行代码，把 .py 拆成“有哪些类、函数、行号”的户口本
import io  # 【内存草稿本】用 io.StringIO() 在内存里暂存原本要打印到屏幕上的文字
import re  # 【正则文本放大镜】按规律在网页或代码里批量搜索网址接口（如 fetch('/api/...')）
import sys  # 【系统与命令行传声筒】用 sys.argv 读取你在终端敲命令时后面跟的文件路径
from contextlib import redirect_stdout  # 【打印改道器】把 print() 的输出临时引流进内存草稿本，方便同时存文件
from pathlib import Path  # 【文件与路径管家】拼接文件夹路径、判断文件存不存在、读取文件内容

# 扫描目录时自动跳过的非业务文件夹（虚拟环境、缓存、Git历史等）
SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", ".pytest_cache", ".ruff_cache"}
BOOTCAMP_DIR = Path(__file__).resolve().parent.parent
REPORTS_DIR = BOOTCAMP_DIR / "xray_reports"
REPO_ROOT = BOOTCAMP_DIR.parent.parent

# 高频 Python 官方库与第三方库大白话词典（专治各种看不懂的顶部英文 import）
STDLIB_AND_3RDPARTY_GLOSSARY: dict[str, str] = {
    "__future__": "【新语法兼容开关】允许写 str | None 等现代类型标注，不参与业务计算，读代码直接跳过",
    "ast": "【代码语法拆解器】Python自带，不运行代码即可把 .py 拆成类、函数、行号的结构树",
    "asyncio": "【异步并发管家】让程序在等待微信/网页/大模型回复时不卡死，能同时干别的活（配合 async/await 使用）",
    "collections": "【高级容器工具箱】提供带默认值的字典（defaultdict）、计数器（Counter）等省事的数据盒子",
    "contextlib": "【上下文与临时改道工具】常用于 with 语句块（如 redirect_stdout 临时把屏幕打印引流到内存）",
    "copy": "【数据复印机】把字典或列表完整复印一份，防止改新数据时不小心把旧数据也改掉",
    "csv": "【CSV表格读写器】读取或生成可用 Excel 打开的逗号分隔表格文件",
    " dataclasses": "【轻量数据包】用 @dataclass 自动生成只装数据的简单类",
    "dataclasses": "【轻量数据包】用 @dataclass 自动生成只装数据的简单类，省去手写初始化代码",
    "datetime": "【日期与时间日历】处理年月日（date）、具体时刻（datetime）、时区（timezone）和时间加减（timedelta）",
    "decimal": "【高精度金额计算器】算钱或工时专用，避免普通小数（float）出现 0.1+0.2=0.300000004 的误差",
    "enum": "【固定选项清单（枚举）】规定某个字段只能从固定的几个词里选（如优先级只能选 P0/P1/P2）",
    "fastapi": "【现代网站后端框架】用 @app.get / @app.post 把普通 Python 函数变成网页和企微能访问的 HTTP 接口",
    "functools": "【函数增强工具箱】常用 lru_cache 给函数加缓存（算过一次的结果直接记住，下次不重算）",
    "hashlib": "【数字指纹生成器】用 SHA256/MD5 给文本或密码生成唯一指纹（常用于消息防重、验签）",
    "hmac": "【防伪签名核验器】用密钥校验企业微信或网页发来的请求是不是本人发的、有没有被篡改",
    "html": "【网页特殊字符转义器】把 < > & 转成安全字符，防止拼接网页或报告时格式错乱",
    "httpx": "【外部网络请求客户端】在 Python 代码里主动向外部发 HTTP 请求（如调企微 API、调大模型接口）",
    "inspect": "【函数自检放大镜】在运行时查看一个函数有哪些参数、定义在哪个文件",
    "io": "【内存读写草稿本】不用真在硬盘建文件，直接在内存里模拟一个文本本子（StringIO）或字节本子（BytesIO）",
    "itertools": "【循环组合工具箱】高效拼接、分组或排列组合多个列表",
    "jinja2": "【网页与报告填空模板】把数据填进预先写好占位符（{{变量}}）的 HTML 或文本模板里",
    "json": "【JSON数据转换器】把 Python 字典转成网络通用的 JSON 文本（dumps），或反过来解析（loads）",
    "langgraph": "【智能体状态机编排框架】把 AI 工作流画成“节点（干活步骤）+ 边（流转条件）”的受控流程图",
    "logging": "【运行日志记录仪】在后台记录程序干了什么、哪里报了警告（warning）或错误（error），方便排查故障",
    "math": "【数学计算工具箱】提供三角函数（算 GPS 经纬度距离）、向上/向下取整等数学公式",
    "msal": "【微软官方登录认证库】专门用来获取世纪互联 OneDrive 的访问令牌（Access Token）",
    "openai": "【大模型统一调用客户端】用来连接阿里云百炼（Qwen）或 OpenAI 发送提示词并接收大模型回答",
    "openpyxl": "【Excel工作簿读写器】专门生成、读取和美化 .xlsx 格式的多工作表 Excel 报表",
    "os": "【操作系统接口】主要用 os.getenv('名字') 读取电脑环境变量里的密码、密钥或开关配置",
    "pathlib": "【文件与路径管家（Path）】用 `/` 直观拼接文件夹路径，并提供 .exists() 查存在、.read_text() 读文件",
    "psycopg2": "【PostgreSQL数据库连接器】用来连接生产环境 PostgreSQL 数据库执行 SQL 读写",
    "pydantic": "【数据契约与安检门（BaseModel）】强行检查传入的数据字段对不对、类型合不合格，不合格当场拦截报错",
    "pydantic_settings": "【配置安检门】自动从 .env 文件读取配置项并用 Pydantic 规则校验类型",
    "pypdf": "【PDF文档读取器】从 PDF 附件或报告里提取文字内容",
    "pytest": "【自动化测试裁判】运行 tests/ 下的测试用例，检查代码结果是否符合预期（assert 断言）",
    "re": "【正则表达式文本放大镜】按特定格式规律（如手机号、日期、网址接口）在长文本里精准搜索或替换",
    "reportlab": "【PDF排版印刷机】用纯代码绘制带中文字体、表格、红黄绿配色的正式 PDF 报告",
    "requests": "【传统网络请求库】向外部网址发 GET/POST 请求获取数据（功能与 httpx 类似）",
    "shutil": "【文件夹搬运工】批量复制、移动或删除整个文件夹",
    "sqlite3": "【本地轻量数据库】无需安装数据库软件，直接把所有业务表存进单个 .db 文件（如 app.db）并支持 SQL 查询",
    " secrets": "【安全随机数生成器】生成黑客猜不到的随机验证码或登录 Token",
    "secrets": "【安全随机数生成器】生成黑客猜不到的 6 位随机验证码或安全签名令牌",
    " subprocess": "【外部命令调用器】在 Python 里替你敲一条终端命令并拿回结果",
    "subprocess": "【外部命令调用器】在 Python 代码里替你执行一条终端命令并拿回结果",
    "sys": "【Python系统传声筒】读取终端命令行参数（sys.argv）、控制程序退出码（sys.exit）",
    "tempfile": "【临时文件管家】创建用完即删的临时文件或临时目录，不留垃圾",
    "threading": "【多线程并发锁】常用 Lock() 给数据库或共享变量加锁，防止两个请求同时改乱数据",
    "time": "【秒表与时间戳】获取当前秒级时间戳（time.time()）或让程序暂停几秒（time.sleep()）",
    "traceback": "【报错现场快照】程序出错时，把“具体死在哪一行、被谁调用的”完整错误栈打印出来",
    "typing": "【类型标签贴纸（Any/Optional/Literal）】给变量贴上说明书标签，告诉读码人和 IDE 这里装的是什么类型的数据",
    "unittest": "【测试模拟假人（unittest.mock）】在测试时假扮微信接口或大模型，不花真钱也不发真消息就能测逻辑",
    "urllib": "【网址编码与拆解器】把网址里的中文转成安全的 %E4%B8%AD 编码，或拆解网址参数",
    "uuid": "【全球唯一编号生成器】生成一串绝不重复的随机 ID（如任务单号、消息追踪号）",
    "uvicorn": "【网站启动发动机】把 FastAPI 写好的后端程序真正挂到端口（如 8000）上对外提供服务",
    "xml": "【XML报文解析器】解析企业微信回调发来的 `<xml>...</xml>` 格式加密消息",
    "xmltodict": "【XML转字典神器】把企业微信复杂的 XML 格式数据一键变成 Python 最好处理的字典（dict）",
    "zipfile": "【ZIP压缩包拆解器】解压或打包 .zip 文件（Word .docx 底层其实也是 zip 包）",
}


def _first_line(doc: str | None) -> str:
    """提取函数或文件顶部中文说明（docstring）的第一句有效文字，超长自动截断。"""
    if not doc:
        return "（无说明）"
    for line in doc.splitlines():
        cleaned = line.strip()
        if cleaned:
            return cleaned[:70] + ("…" if len(cleaned) > 70 else "")
    return "（无说明）"


def _decorator_routes(decorators: list[ast.expr]) -> list[str]:
    """扫描函数头顶的 @app.get / @app.post 等装饰器，提取对外暴露的 HTTP 网址接口。"""
    routes: list[str] = []
    for dec in decorators:
        if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
            method = dec.func.attr.upper()
            if method in {"GET", "POST", "PUT", "PATCH", "DELETE", "WEBSOCKET"}:
                path_arg = ""
                if dec.args and isinstance(dec.args[0], ast.Constant) and isinstance(dec.args[0].value, str):
                    path_arg = dec.args[0].value
                routes.append(f"{method} {path_arg}")
    return routes


def _collect_local_imports(tree: ast.Module, root_pkgs: set[str]) -> list[str]:
    """从 AST 语法树中筛选出当前文件调用了本项目内部的哪些模块（过滤掉第三方库）。"""
    found: list[str] = []
    seen: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            top = node.module.split(".")[0]
            if top in root_pkgs or node.level > 0:
                if node.module not in seen:
                    seen.add(node.module)
                    found.append(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in root_pkgs and alias.name not in seen:
                    seen.add(alias.name)
                    found.append(alias.name)
    return found


def _collect_external_imports_glossary(tree: ast.Module, root_pkgs: set[str]) -> list[tuple[str, str]]:
    """提取本文件顶部 import 的 Python 官方库与第三方库，并自动匹配大白话中文解释。"""
    results: list[tuple[str, str]] = []
    seen_top: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            top = node.module.split(".")[0]
            if top in root_pkgs or top in seen_top:
                continue
            seen_top.add(top)
            imported_names = ", ".join(a.name for a in node.names[:4])
            if len(node.names) > 4:
                imported_names += "…"
            label = f"{node.module} ({imported_names})"
            desc = STDLIB_AND_3RDPARTY_GLOSSARY.get(top, "【外部/系统工具库】提供底层通用能力支持")
            results.append((label, desc))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in root_pkgs or top in seen_top:
                    continue
                seen_top.add(top)
                desc = STDLIB_AND_3RDPARTY_GLOSSARY.get(top, "【外部/系统工具库】提供底层通用能力支持")
                results.append((alias.name, desc))
    return results


def _guess_role(path: Path, text: str) -> tuple[int, str]:
    """根据文件名自动判定代码角色并打上 1~6 阅读优先级（🚪入口 -> 🔴红区 -> ⚙️配置 -> 🧠核心流程）。"""
    name = path.name.lower()
    rel = str(path).lower()
    if name in {"cli.py", "main.py", "app.py", "index.html", "run_weekly_cli.py", "sync_cli.py"}:
        return (1, "🚪 入口文件（程序从这里启动或接请求）")
    if name in {"schemas.py", "types.py", "models.py", "guard.py", "verifier.py"} or "prompts/" in rel or name == "prompts.py":
        return (2, "🔴 红区核心（数据结构 / 提示词 / 安全门禁，先看！）")
    if name in {"config.py", "settings.py"}:
        return (3, "⚙️ 总开关配置（环境变量、阈值、名单）")
    if "workflow" in name or "graph" in name or "engine" in name or "baseline" in name or "judge" in name:
        return (4, "🧠 核心流程编排 / 业务引擎")
    if "report" in name or "mail" in name or "pdf" in name or "db.py" == name or "storage" in name or "api" in name:
        return (5, "🔌 外部对接 / 数据落盘 / 报告输出")
    return (6, "🧰 工具与辅助模块")


def xray_python_file(path: Path, root_pkgs: set[str] | None = None) -> None:
    """透视单个 Python 文件：用 AST 语法树拆出内部依赖、HTTP 路由、类定义、对外主函数与内部小帮手。"""
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        print(f"❌ 语法解析失败：{path} ({exc})")
        return

    pkgs = root_pkgs or {"attendance_audit_integration", "wechat_assistant"}
    _, role = _guess_role(path, text)
    doc = _first_line(ast.get_docstring(tree))
    imports = _collect_local_imports(tree, pkgs)
    ext_glossary = _collect_external_imports_glossary(tree, pkgs)

    print("=" * 78)
    print(f"📄 文件：{path}")
    print(f"🏷️ 角色：{role} ｜ 共 {len(lines)} 行")
    print(f"📝 职责：{doc}")
    print("=" * 78)

    if ext_glossary:
        print("\n📚 本文件用到的 Python 官方/第三方工具包（大白话中文词典，不怕英文单词）：")
        for mod_label, mod_desc in ext_glossary:
            print(f"   · {mod_label:<30s} 👉 {mod_desc}")

    if imports:
        print("\n🔗 本文件依赖了项目内这些模块（按 Cmd+点击 import 可跳转）：")
        for imp in imports:
            print(f"   → {imp}")

    # 扫描所有 HTTP 路由（包括嵌套在 create_app() 里的 FastAPI 路由）
    all_routes: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for rt in _decorator_routes(node.decorator_list):
                all_routes.append((node.lineno, rt, node.name))
    if all_routes:
        all_routes.sort(key=lambda x: x[0])
        print(f"\n🌐 本文件对外暴露的网页/HTTP 接口（共 {len(all_routes)} 个）：")
        for lineno, rt, fname in all_routes:
            print(f"   L{lineno:<4d} {rt:<38s} -> {fname}()")

    classes: list[ast.ClassDef] = []
    public_funcs: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    private_funcs: list[ast.FunctionDef | ast.AsyncFunctionDef] = []

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            classes.append(node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("_"):
                private_funcs.append(node)
            else:
                public_funcs.append(node)

    if classes:
        print(f"\n📦 类 / 数据结构定义（共 {len(classes)} 个）：")
        for cls in classes:
            end_ln = getattr(cls, "end_lineno", cls.lineno)
            span = end_ln - cls.lineno + 1
            bases = [ast.unparse(b) for b in cls.bases] if hasattr(ast, "unparse") else []
            base_tag = f"({', '.join(bases)})" if bases else ""
            print(f"   L{cls.lineno:<4d}-L{end_ln:<4d} ({span:>3d}行) class {cls.name}{base_tag}")
            cdoc = _first_line(ast.get_docstring(cls))
            if cdoc != "（无说明）":
                print(f"       └─ {cdoc}")
            methods = [n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            for m in methods:
                m_end = getattr(m, "end_lineno", m.lineno)
                m_tag = "对外方法" if not m.name.startswith("_") else "内部步骤"
                print(f"       · L{m.lineno:<4d}-L{m_end:<4d} [{m_tag}] {m.name}()  — {_first_line(ast.get_docstring(m))}")

    if public_funcs:
        print(f"\n⭐ 顶层对外主函数（没有下划线开头，先看这些！共 {len(public_funcs)} 个）：")
        for fn in public_funcs:
            end_ln = getattr(fn, "end_lineno", fn.lineno)
            span = end_ln - fn.lineno + 1
            prefix = "async " if isinstance(fn, ast.AsyncFunctionDef) else ""
            print(f"   L{fn.lineno:<4d}-L{end_ln:<4d} ({span:>4d}行) {prefix}{fn.name}()")
            print(f"       └─ {_first_line(ast.get_docstring(fn))}")

    if private_funcs:
        print(f"\n🔧 内部小帮手函数（下划线 `_` 开头，主流程看懂前先跳过！共 {len(private_funcs)} 个）：")
        for fn in private_funcs:
            end_ln = getattr(fn, "end_lineno", fn.lineno)
            span = end_ln - fn.lineno + 1
            print(f"   L{fn.lineno:<4d}-L{end_ln:<4d} ({span:>3d}行) {fn.name}()  — {_first_line(ast.get_docstring(fn))}")

    print("\n💡 建议读法：先看上面的「⭐ 对外主函数」和「🌐 HTTP 接口」，在 IDE 里按 Cmd+G 跳过去，遇到不懂的小函数再按 F12 钻进去。")


def xray_html_file(path: Path) -> None:
    """透视单个网页 HTML 文件：定位 <style>/<body>/<script> 三段行号区间，并提取所有后端 API 请求与核心 JS 函数。"""
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    style_start = style_end = body_start = script_start = script_end = None
    fetches: list[tuple[int, str]] = []
    funcs: list[tuple[int, str]] = []

    for i, line in enumerate(lines, start=1):
        low = line.lower()
        if "<style" in low and style_start is None:
            style_start = i
        if "</style>" in low and style_end is None:
            style_end = i
        if "<body" in low and body_start is None:
            body_start = i
        if "<script" in low and script_start is None:
            script_start = i
        if "</script>" in low:
            script_end = i

        for m in re.finditer(r"""(?:fetch|api)\(\s*([`'"])(/[^`'"\)]+)\1""", line):
            fetches.append((i, m.group(2)))
        m_fn = re.match(r"^\s*((?:async\s+)?function\s+[A-Za-z0-9_$]+\s*\([^)]*\))", line)
        if m_fn:
            funcs.append((i, m_fn.group(1)))

    print("=" * 78)
    print(f"🌐 网页前端文件：{path} ｜ 共 {len(lines)} 行")
    print("=" * 78)
    print("\n📐 三段式解剖（读网页绝不从第 1 行读 CSS 样式！）：")
    if style_start and style_end:
        print(f"   1. 外观样式区 <style>  ：L{style_start} - L{style_end}（{style_end - style_start + 1} 行）→ 改颜色/排版才看，平时直接折叠跳过！")
    if body_start and script_start:
        print(f"   2. 页面骨架区 <body>   ：L{body_start} - L{script_start - 1}（{script_start - body_start} 行）→ 按钮、表格、弹窗长什么样")
    if script_start and script_end:
        print(f"   3. 交互大脑区 <script> ：L{script_start} - L{script_end}（{script_end - script_start + 1} 行）→ 点按钮后发什么请求、怎么刷新画面（重点！）")

    if fetches:
        print(f"\n🔌 网页向后端发起的接口请求（共 {len(fetches)} 处，用这些路径去后端 app.py 搜！）：")
        seen_line: set[tuple[int, str]] = set()
        for ln, url in fetches:
            if (ln, url) in seen_line:
                continue
            seen_line.add((ln, url))
            print(f"   L{ln:<4d} -> {url}")

    if funcs:
        # 优先展示所有 async 交互函数以及 boot/init/load 主入口，确保不会被截断
        key_funcs = [
            (ln, sig) for ln, sig in funcs
            if sig.startswith("async ") or any(k in sig.lower() for k in ("boot(", "init(", "load", "submit", "render"))
        ]
        show_list = key_funcs if key_funcs else funcs[:35]
        print(f"\n⚡ 核心交互与启动函数（共 {len(funcs)} 个函数，精选 {len(show_list)} 个主入口/异步交互）：")
        for ln, sig in show_list:
            print(f"   L{ln:<4d} {sig}")
        if len(funcs) > len(show_list):
            print(f"   ... 其余 {len(funcs) - len(show_list)} 个页面小工具函数已省略，可在 IDE 按 Cmd+Shift+O 搜索。")


def xray_directory(root: Path) -> None:
    """透视整个项目目录：扫描全部源码与网页文件，按「入口 -> 红区 -> 配置 -> 核心流程」分组并展示调用关系。"""
    files: list[Path] = []
    for p in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if p.is_file() and p.suffix in {".py", ".html"} and p.name != "__init__.py":
            files.append(p)

    # 自动识别本目录下的顶层包名
    root_pkgs = {"attendance_audit_integration", "wechat_assistant"}
    for child in root.iterdir():
        if child.is_dir() and (child / "__init__.py").is_file():
            root_pkgs.add(child.name)

    items: list[tuple[int, str, Path, int, str, list[str]]] = []
    total_lines = 0
    for f in files:
        text = f.read_text(encoding="utf-8", errors="replace")
        line_cnt = len(text.splitlines())
        total_lines += line_cnt
        rank, role = _guess_role(f, text)
        doc = "（网页前端页面）"
        imps: list[str] = []
        if f.suffix == ".py":
            try:
                tree = ast.parse(text)
                doc = _first_line(ast.get_docstring(tree))
                imps = _collect_local_imports(tree, root_pkgs)
            except SyntaxError:
                doc = "（语法解析跳过）"
        items.append((rank, role, f, line_cnt, doc, imps))

    items.sort(key=lambda x: (x[0], -x[3]))
    print("=" * 84)
    print(f"🗺️  项目目录 X 光地图：{root}")
    print(f"📊 共扫描 {len(files)} 个核心源码/网页文件，总计 {total_lines} 行")
    print("=" * 84)

    current_role = ""
    for _, role, f, line_cnt, doc, imps in items:
        if role != current_role:
            current_role = role
            print(f"\n{role}")
        rel = f.relative_to(root)
        print(f"  · {str(rel):<48s} {line_cnt:>5d} 行 | {doc}")
        if imps:
            short_imps = [i.split(".")[-1] for i in imps[:6]]
            more = f" +{len(imps) - 6}" if len(imps) > 6 else ""
            print(f"      └─ 调用了：{', '.join(short_imps)}{more}")

    print("\n💡 建议阅读顺序：按上面分组从上往下看 —— 先看 🚪入口 → 再看 🔴红区 → 再看 ⚙️配置 → 最后按需追进 🧠核心流程。")


def _build_report_filename(target: Path, custom_out: str | None = None) -> Path:
    """根据扫描目标路径自动生成干净、去重的 Markdown 报告保存路径（默认存入 xray_reports/）。"""
    if custom_out:
        out_path = Path(custom_out).expanduser()
        if not out_path.is_absolute():
            out_path = (REPORTS_DIR / out_path) if len(out_path.parts) == 1 else out_path.resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        return out_path

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    try:
        rel = target.relative_to(REPO_ROOT)
        raw_parts = [p for p in rel.parts if p not in {"wechat_AI_assistant", "src"}]
    except ValueError:
        raw_parts = [target.name]

    # 去除相邻重复的包名（如 attendance_audit_integration/src/attendance_audit_integration/...）
    parts: list[str] = []
    for p in raw_parts:
        if not parts or parts[-1] != p:
            parts.append(p)

    slug = "_".join(parts).replace(".", "_") if parts else target.name
    kind = "目录地图" if target.is_dir() else "文件透视"
    return REPORTS_DIR / f"xray_{kind}_{slug}.md"


def _save_markdown_report(target: Path, raw_output: str, out_path: Path) -> None:
    """将终端输出的透视结果包装成带标题和复跑命令的 Markdown 文档并写入磁盘。"""
    try:
        display_target = str(target.relative_to(REPO_ROOT))
    except ValueError:
        display_target = str(target)

    md_content = (
        f"# 🩻 代码 X 光透视报告：`{display_target}`\n\n"
        f"- **扫描目标**：`{target}`\n"
        f"- **复跑命令**：`python3 wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py {display_target}`\n\n"
        f"```text\n{raw_output.rstrip()}\n```\n"
    )
    out_path.write_text(md_content, encoding="utf-8")


def main() -> None:
    """命令行总入口：解析目标路径与保存参数，分派给目录/Python/HTML 透视函数，并同步落盘 Markdown 报告。"""
    args = sys.argv[1:]
    if not args or args[0] in {"-h", "--help"}:
        print(__doc__)
        sys.exit(0)

    no_save = False
    custom_out: str | None = None
    filtered_args: list[str] = []
    i = 0
    while i < len(args):
        if args[i] == "--no-save":
            no_save = True
            i += 1
        elif args[i] in {"-o", "--output"} and i + 1 < len(args):
            custom_out = args[i + 1]
            i += 2
        else:
            filtered_args.append(args[i])
            i += 1

    if not filtered_args:
        print(__doc__)
        sys.exit(0)

    target = Path(filtered_args[0]).expanduser().resolve()
    if not target.exists():
        print(f"❌ 找不到路径：{target}")
        sys.exit(1)

    buf = io.StringIO()
    with redirect_stdout(buf):
        if target.is_dir():
            xray_directory(target)
        elif target.suffix == ".py":
            xray_python_file(target)
        elif target.suffix in {".html", ".htm"}:
            xray_html_file(target)
        else:
            print(f"暂只支持目录、.py 和 .html 文件，当前输入：{target}")
            sys.exit(1)

    output_text = buf.getvalue()
    sys.stdout.write(output_text)

    if not no_save:
        out_path = _build_report_filename(target, custom_out)
        _save_markdown_report(target, output_text, out_path)
        try:
            rel_out = out_path.relative_to(REPO_ROOT)
        except ValueError:
            rel_out = out_path
        print(f"\n💾 X 光透视报告已自动保存至：{rel_out}")


if __name__ == "__main__":
    main()
