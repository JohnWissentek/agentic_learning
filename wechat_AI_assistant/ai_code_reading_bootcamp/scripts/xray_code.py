#!/usr/bin/env python3
"""离线代码 X 光机：零第三方依赖，一键看清任意 Python 文件、网页 HTML/JS 或整个项目目录的骨架。

用法示例（在仓库根目录运行）：
1. 透视整个项目目录（找入口 + 看文件角色 + 看模块谁调谁）：
   python3 wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py wechat_AI_assistant/attendance_audit_integration/src

2. 透视单个 Python 大文件（只看类、对外函数、内部小帮手、HTTP 路由和中文说明）：
   python3 wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py wechat_AI_assistant/attendance_audit_integration/src/attendance_audit_integration/services/agentic_baseline.py

3. 透视网页前端文件（拆出样式/页面骨架/脚本区间 + 列出所有 fetch 后端接口与核心函数）：
   python3 wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py wechat_AI_assistant/chairman_assistant/src/wechat_assistant/web/static/index.html
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", ".pytest_cache", ".ruff_cache"}


def _first_line(doc: str | None) -> str:
    if not doc:
        return "（无说明）"
    for line in doc.splitlines():
        cleaned = line.strip()
        if cleaned:
            return cleaned[:70] + ("…" if len(cleaned) > 70 else "")
    return "（无说明）"


def _decorator_routes(decorators: list[ast.expr]) -> list[str]:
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


def _guess_role(path: Path, text: str) -> tuple[int, str]:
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

    print("=" * 78)
    print(f"📄 文件：{path}")
    print(f"🏷️ 角色：{role} ｜ 共 {len(lines)} 行")
    print(f"📝 职责：{doc}")
    print("=" * 78)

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


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(0)
    target = Path(sys.argv[1]).expanduser().resolve()
    if not target.exists():
        print(f"❌ 找不到路径：{target}")
        sys.exit(1)
    if target.is_dir():
        xray_directory(target)
    elif target.suffix == ".py":
        xray_python_file(target)
    elif target.suffix in {".html", ".htm"}:
        xray_html_file(target)
    else:
        print(f"暂只支持目录、.py 和 .html 文件，当前输入：{target}")
        sys.exit(1)


if __name__ == "__main__":
    main()
