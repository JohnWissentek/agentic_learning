#!/usr/bin/env python3
"""生成 attendance_audit_integration 的两张标准工程图纸（.drawio + .png + .pdf）：

1. 标准分层软件架构全景图（attendance_audit_软件架构全景图.drawio）
   - 覆盖 src/attendance_audit_integration/ 下全部 32 个非 __init__.py 源码模块
   - 严格按 6 层单向依赖绘制（与 tools/check_traceability.py 113 条依赖边对齐）
   - 清晰区分：入口层、门面层、🔴 红区核心（5.2% 代码）、🧠 v3 现役主力、
     📦 传统 v1/v2 与二期按需服务、⚙️ 共享规则计算层、🔌 基础设施与外部边界

2. OMG UML 2.5 标准行为状态机与流程图（attendance_audit_UML25_状态机与流程图.drawio）
   - 严格遵循 OMG UML 2.5 状态机图规范（● 入口 / ◉ 终止 / 圆角状态框 entry-do-exit /
     ◇ 条件分流含 [else] / 有界循环计数器自证 / 虚线正交并发区）
   - 完整反映 v0.8.4 现役生产代码（含 fcntl.flock 锁、国办三类日历、5 层硬算、
     4 只读工具、6 项客观验钞、局部熔断、双主体报表与 TEST_MODE 发信锁）
   - 每个状态与迁移均标注真实 Python 文件名与函数名，面向读者用直白中文解释

用法：
    python3 tools/gen_architecture_diagrams.py
"""

from __future__ import annotations

import html
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.dom import minidom

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_PKG = PROJECT_ROOT / "src" / "attendance_audit_integration"
OUT_DIR = PROJECT_ROOT / "src" / "architecture_diagrams"

ARCH_DRAWIO = OUT_DIR / "attendance_audit_软件架构全景图.drawio"
UML_DRAWIO = OUT_DIR / "attendance_audit_UML25_状态机与流程图.drawio"

DRAWIO_CLI_CANDIDATES = [
    "/Applications/draw.io.app/Contents/MacOS/draw.io",
    shutil.which("drawio") or "",
    shutil.which("draw.io") or "",
]


def count_module_lines() -> dict[str, int]:
    """实时统计 src/attendance_audit_integration 下全部 32 个非 __init__.py 模块行数。"""
    counts: dict[str, int] = {}
    for py_path in sorted(SRC_PKG.rglob("*.py")):
        if py_path.name == "__init__.py":
            continue
        rel = str(py_path.relative_to(SRC_PKG)).replace("\\", "/")
        counts[rel] = len(py_path.read_text(encoding="utf-8").splitlines())
    return counts


class DrawioCanvas:
    """轻量可复用的 Draw.io (mxGraph) XML 构造器，保证坐标精确与文本不裁切。"""

    def __init__(self, diagram_id: str, diagram_name: str, width: int, height: int) -> None:
        self.diagram_id = diagram_id
        self.diagram_name = diagram_name
        self.width = width
        self.height = height
        self._seq = 2
        self.root = ET.Element("root")
        ET.SubElement(self.root, "mxCell", id="0")
        ET.SubElement(self.root, "mxCell", id="1", parent="0")

    def next_id(self, prefix: str = "c") -> str:
        val = f"{prefix}_{self._seq}"
        self._seq += 1
        return val

    def add_vertex(
        self,
        value: str,
        x: float,
        y: float,
        w: float,
        h: float,
        style: str,
        parent: str = "1",
        cell_id: str | None = None,
    ) -> str:
        cid = cell_id or self.next_id("v")
        cell = ET.SubElement(
            self.root,
            "mxCell",
            id=cid,
            value=value,
            style=style,
            vertex="1",
            parent=parent,
        )
        ET.SubElement(
            cell,
            "mxGeometry",
            x=str(x),
            y=str(y),
            width=str(w),
            height=str(h),
            **{"as": "geometry"},
        )
        return cid

    def add_text(
        self,
        text: str,
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        font_size: int = 14,
        bold: bool = False,
        color: str = "#0f172a",
        align: str = "left",
        valign: str = "middle",
        parent: str = "1",
    ) -> str:
        fw = "1" if bold else "0"
        style = (
            f"text;html=1;strokeColor=none;fillColor=none;align={align};"
            f"verticalAlign={valign};whiteSpace=wrap;fontSize={font_size};"
            f"fontStyle={fw};fontColor={color};"
        )
        body = "<br/>".join(html.escape(line) for line in text.splitlines())
        return self.add_vertex(body, x, y, w, h, style, parent=parent)

    def add_badge(
        self,
        text: str,
        x: float,
        y: float,
        w: float,
        h: float,
        fill: str,
        stroke: str,
        font_color: str,
        *,
        font_size: int = 12,
    ) -> str:
        style = (
            f"rounded=1;arcSize=20;whiteSpace=wrap;html=1;fillColor={fill};"
            f"strokeColor={stroke};strokeWidth=1.6;fontSize={font_size};"
            f"fontStyle=1;fontColor={font_color};align=center;verticalAlign=middle;"
        )
        return self.add_vertex(html.escape(text), x, y, w, h, style)

    def add_container(
        self,
        title: str,
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        fill: str = "#ffffff",
        stroke: str = "#475569",
        font_color: str = "#0f172a",
        start_size: int = 36,
        font_size: int = 15,
        dashed: bool = False,
        parent: str = "1",
        cell_id: str | None = None,
    ) -> str:
        dash_part = "dashed=1;dashPattern=8 5;" if dashed else ""
        style = (
            f"swimlane;startSize={start_size};rounded=1;arcSize=3;fillColor={fill};"
            f"strokeColor={stroke};strokeWidth=2;{dash_part}"
            f"fontSize={font_size};fontStyle=1;fontColor={font_color};"
            f"align=left;spacingLeft=14;collapsible=0;html=1;"
        )
        return self.add_vertex(html.escape(title), x, y, w, h, style, parent=parent, cell_id=cell_id)

    def add_module_card(
        self,
        filename: str,
        line_count: int,
        role_title: str,
        bullets: list[str],
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        fill: str,
        stroke: str,
        title_color: str,
        badge_text: str = "",
        parent: str = "1",
        cell_id: str | None = None,
    ) -> str:
        badge_html = ""
        if badge_text:
            badge_html = (
                f' <span style="background:{stroke};color:#ffffff;padding:1px 6px;'
                f'border-radius:4px;font-size:11px;font-weight:700;">{html.escape(badge_text)}</span>'
            )
        header = (
            f'<div style="display:flex;justify-content:space-between;align-items:center;'
            f'padding:6px 10px 5px 10px;border-bottom:1.5px solid {stroke};'
            f'background:rgba(255,255,255,0.55);text-align:left;">'
            f'<span style="font-size:13.5px;font-weight:700;color:{title_color};">'
            f'{html.escape(filename)}{badge_html}</span>'
            f'<span style="font-size:11px;color:#475569;font-weight:600;">{line_count} 行</span>'
            f'</div>'
        )
        body_lines = [f"<b>{html.escape(role_title)}</b>"] + [html.escape(b) for b in bullets]
        body = (
            f'<div style="text-align:left;padding:6px 10px 6px 10px;font-size:12px;'
            f'color:#1e293b;line-height:1.42;">{"<br/>".join(body_lines)}</div>'
        )
        style = (
            f"rounded=1;arcSize=8;whiteSpace=wrap;html=1;fillColor={fill};"
            f"strokeColor={stroke};strokeWidth=1.8;verticalAlign=top;spacing=0;overflow=hidden;"
        )
        return self.add_vertex(header + body, x, y, w, h, style, parent=parent, cell_id=cell_id)

    def add_external_card(
        self,
        title: str,
        bullets: list[str],
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        fill: str = "#f8fafc",
        stroke: str = "#475569",
        title_color: str = "#0f172a",
        parent: str = "1",
        cell_id: str | None = None,
    ) -> str:
        header = (
            f'<div style="padding:6px 10px 5px 10px;border-bottom:1.5px dashed {stroke};'
            f'text-align:center;font-size:13.5px;font-weight:700;color:{title_color};">'
            f'{html.escape(title)}</div>'
        )
        body = (
            f'<div style="text-align:left;padding:6px 10px 6px 10px;font-size:12px;'
            f'color:#334155;line-height:1.42;">{"<br/>".join(html.escape(b) for b in bullets)}</div>'
        )
        style = (
            f"rounded=1;arcSize=8;whiteSpace=wrap;html=1;fillColor={fill};"
            f"strokeColor={stroke};strokeWidth=1.8;dashed=1;dashPattern=6 4;"
            f"verticalAlign=top;spacing=0;overflow=hidden;"
        )
        return self.add_vertex(header + body, x, y, w, h, style, parent=parent, cell_id=cell_id)

    def add_uml_state(
        self,
        title: str,
        subtitle: str,
        compartments: list[str],
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        fill: str,
        stroke: str,
        title_color: str,
        parent: str = "1",
        cell_id: str | None = None,
    ) -> str:
        sub_html = (
            f'<div style="font-size:11.5px;font-weight:600;color:#475569;margin-top:2px;">'
            f'{html.escape(subtitle)}</div>'
            if subtitle
            else ""
        )
        header = (
            f'<div style="text-align:center;padding:7px 10px 6px 10px;'
            f'border-bottom:1.6px solid {stroke};background:rgba(255,255,255,0.45);">'
            f'<div style="font-size:14.5px;font-weight:700;color:{title_color};">'
            f'{html.escape(title)}</div>{sub_html}</div>'
        )
        body_html = "<br/>".join(html.escape(line) for line in compartments)
        body = (
            f'<div style="text-align:left;padding:8px 12px 8px 12px;font-size:12.5px;'
            f'color:#1e293b;line-height:1.48;">{body_html}</div>'
        )
        style = (
            f"rounded=1;arcSize=10;whiteSpace=wrap;html=1;fillColor={fill};"
            f"strokeColor={stroke};strokeWidth=2;verticalAlign=top;spacing=0;overflow=hidden;"
        )
        return self.add_vertex(header + body, x, y, w, h, style, parent=parent, cell_id=cell_id)

    def add_initial(self, x: float, y: float, size: float = 30, parent: str = "1", cell_id: str | None = None) -> str:
        style = "ellipse;html=1;shape=startState;fillColor=#0f172a;strokeColor=#0f172a;"
        return self.add_vertex("", x, y, size, size, style, parent=parent, cell_id=cell_id)

    def add_final(self, x: float, y: float, size: float = 34, parent: str = "1", cell_id: str | None = None) -> str:
        style = "ellipse;html=1;shape=endState;fillColor=#0f172a;strokeColor=#0f172a;"
        return self.add_vertex("", x, y, size, size, style, parent=parent, cell_id=cell_id)

    def add_choice(self, x: float, y: float, size: float = 44, parent: str = "1", cell_id: str | None = None) -> str:
        style = "rhombus;whiteSpace=wrap;html=1;fillColor=#fffbeb;strokeColor=#b45309;strokeWidth=2.2;"
        return self.add_vertex("", x, y, size, size, style, parent=parent, cell_id=cell_id)

    def add_note(
        self,
        title: str,
        lines: list[str],
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        fill: str = "#fefce8",
        stroke: str = "#ca8a04",
        font_color: str = "#422006",
        parent: str = "1",
    ) -> str:
        body = (
            f'<div style="font-size:13px;font-weight:700;margin-bottom:4px;">{html.escape(title)}</div>'
            + "<br/>".join(html.escape(l) for l in lines)
        )
        style = (
            f"shape=note;whiteSpace=wrap;html=1;backgroundOutline=1;size=16;"
            f"fillColor={fill};strokeColor={stroke};strokeWidth=1.6;"
            f"fontSize=12.5;align=left;verticalAlign=top;spacingTop=8;"
            f"spacingLeft=12;spacingRight=14;fontColor={font_color};"
        )
        return self.add_vertex(body, x, y, w, h, style, parent=parent)

    def add_dashed_divider(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        vertical: bool = False,
        color: str = "#64748b",
        parent: str = "1",
    ) -> str:
        direction = "direction=south;" if vertical else ""
        style = f"line;strokeWidth=2;dashed=1;dashPattern=8 6;strokeColor={color};fillColor=none;html=1;{direction}"
        return self.add_vertex("", x, y, w, h, style, parent=parent)

    def add_edge(
        self,
        source: str,
        target: str,
        label: str = "",
        *,
        color: str = "#334155",
        width: float = 2.0,
        dashed: bool = False,
        arrow: str = "open",
        exit_xy: tuple[float, float] | None = None,
        entry_xy: tuple[float, float] | None = None,
        waypoints: list[tuple[float, float]] | None = None,
        label_pos: float = 0.0,
        label_offset: tuple[float, float] | None = None,
        font_size: int = 12,
        bold: bool = True,
        parent: str = "1",
    ) -> str:
        cid = self.next_id("e")
        end_fill = "0" if arrow == "open" else "1"
        dash_part = "dashed=1;dashPattern=6 4;" if dashed else ""
        fw = "1" if bold else "0"
        parts = [
            "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;html=1;",
            f"endArrow={arrow};endFill={end_fill};endSize=10;",
            f"strokeColor={color};strokeWidth={width};{dash_part}",
            f"fontSize={font_size};fontStyle={fw};fontColor={color};labelBackgroundColor=#ffffff;",
        ]
        if exit_xy:
            parts.append(f"exitX={exit_xy[0]};exitY={exit_xy[1]};exitDx=0;exitDy=0;")
        if entry_xy:
            parts.append(f"entryX={entry_xy[0]};entryY={entry_xy[1]};entryDx=0;entryDy=0;")
        style = "".join(parts)

        lbl_html = "<br/>".join(html.escape(line) for line in label.splitlines()) if label else ""
        cell = ET.SubElement(
            self.root,
            "mxCell",
            id=cid,
            value=lbl_html,
            style=style,
            edge="1",
            parent=parent,
            source=source,
            target=target,
        )
        geo_attrs = {"relative": "1", "as": "geometry"}
        if label:
            geo_attrs["x"] = str(label_pos)
        geo = ET.SubElement(cell, "mxGeometry", **geo_attrs)
        if waypoints:
            arr = ET.SubElement(geo, "Array", **{"as": "points"})
            for px, py in waypoints:
                ET.SubElement(arr, "mxPoint", x=str(px), y=str(py))
        if label_offset:
            ET.SubElement(geo, "mxPoint", x=str(label_offset[0]), y=str(label_offset[1]), **{"as": "offset"})
        elif label:
            ET.SubElement(geo, "mxPoint", **{"as": "offset"})
        return cid

    def to_xml(self) -> str:
        mxfile = ET.Element(
            "mxfile",
            host="app.diagrams.net",
            agent="gen_architecture_diagrams.py (attendance_audit_integration v0.8.4)",
            version="24.0.0",
        )
        diagram = ET.SubElement(mxfile, "diagram", id=self.diagram_id, name=self.diagram_name)
        model = ET.SubElement(
            diagram,
            "mxGraphModel",
            dx="1422",
            dy="820",
            grid="1",
            gridSize="10",
            guides="1",
            tooltips="1",
            connect="1",
            arrows="1",
            fold="1",
            page="1",
            pageScale="1",
            pageWidth=str(self.width),
            pageHeight=str(self.height),
            math="0",
            shadow="0",
            background="#ffffff",
        )
        model.append(self.root)
        raw = ET.tostring(mxfile, encoding="utf-8")
        return minidom.parseString(raw).toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")


# ==============================================================================
# 图 1：标准分层软件架构全景图（覆盖全部 32 个非 __init__.py 模块）
# ==============================================================================


def build_software_architecture_diagram(lines_map: dict[str, int]) -> DrawioCanvas:
    W, H = 3360, 2280
    c = DrawioCanvas("attendance-arch-v084", "标准分层软件架构全景图(32模块)", W, H)

    total_lines = sum(lines_map.values())
    red_lines = (
        lines_map["schemas.py"]
        + lines_map["prompts/audit_system.py"]
        + lines_map["verifier.py"]
    )
    red_pct = red_lines / total_lines * 100.0
    v3_lines = (
        lines_map["services/agentic_workflow.py"]
        + lines_map["services/agentic_baseline.py"]
        + lines_map["services/agentic_judge.py"]
        + lines_map["services/agentic_report.py"]
    )

    # --- 标题与图例 ---
    c.add_text(
        "attendance_audit_integration — 标准分层软件架构全景图（覆盖全部 32 个源码模块）",
        40,
        18,
        2050,
        42,
        font_size=26,
        bold=True,
        color="#0f172a",
    )
    c.add_text(
        f"源码总计 {len(lines_map)} 个模块 / {total_lines:,} 行（不含 __init__.py）｜严格自顶向下单向依赖、零循环依赖（tools/check_traceability.py 113 条边机器对账）｜现役主力：v3 纯只读智能体 + 红区三件套",
        40,
        64,
        2200,
        28,
        font_size=14,
        color="#475569",
    )

    c.add_badge("入口与门面层", 2290, 26, 155, 32, "#eff6ff", "#1d4ed8", "#1e3a8a")
    c.add_badge("红区核心(5.2%)", 2460, 26, 165, 32, "#fef2f2", "#dc2626", "#991b1b")
    c.add_badge("v3 现役主力", 2640, 26, 150, 32, "#f5f3ff", "#6d28d9", "#4c1d95")
    c.add_badge("传统v1/v2与二期", 2805, 26, 175, 32, "#fffbeb", "#d97706", "#92400e")
    c.add_badge("共享规则计算", 2995, 26, 155, 32, "#ecfeff", "#0891b2", "#155e75")
    c.add_badge("基础设施/外部", 3165, 26, 155, 32, "#ecfdf5", "#047857", "#064e3b")

    # ==========================================================================
    # 第 1 层：入口与运维层（4 个文件）
    # ==========================================================================
    c.add_container(
        "第 1 层｜系统入口与运维工具层（4 个模块 · 负责接收外部定时/HTTP触发，不含具体考勤算账逻辑）",
        40,
        110,
        3280,
        205,
        fill="#f8fafc",
        stroke="#1d4ed8",
        font_color="#1e3a8a",
    )

    m_cli = c.add_module_card(
        "cli.py",
        lines_map["cli.py"],
        "命令行与 Cron 定时入口（main）",
        [
            "• 现役主力子命令：agentic-weekly（周一/顺延）、agentic-monthly（25日）",
            "• 传统/运维子命令：daily / weekly / monthly / vacation-audit / expense-cross / check-expiry / sync-roster / init-db",
            "• 启动前调用 config.validate() 执行配置强校验（init-db 除外）",
        ],
        70,
        162,
        785,
        134,
        fill="#eff6ff",
        stroke="#1d4ed8",
        title_color="#1e3a8a",
        badge_text="主入口",
    )
    m_main = c.add_module_card(
        "main.py",
        lines_map["main.py"],
        "FastAPI 常驻 Web 服务入口（lifespan / verify_admin_token）",
        [
            "• 企微回调 /webhooks/approval：经 wxbiz_msg_crypt 解密验签并同步单条审批",
            "• 管理接口 /audit/*、/holidays、/test/*：强制 X-Admin-Token 403 鉴权",
            "• 健康检查 GET / 与节假日查询接口（供运维与云端看板使用）",
        ],
        885,
        162,
        785,
        134,
        fill="#eff6ff",
        stroke="#1d4ed8",
        title_color="#1e3a8a",
        badge_text="HTTP 服务",
    )
    m_mock = c.add_module_card(
        "mock_data_populator.py",
        lines_map["mock_data_populator.py"],
        "测试场景数据填充器（populate_test_data）",
        [
            "• 真实数据优先：复用 audit_engine 拉取真实企微打卡与日报数据",
            "• 仅为缺失的验收场景补齐模拟数据，并写入 test_data_provenance 溯源表",
            "• 仅供联调与测试环境使用，绝不在生产定时任务中自动触发",
        ],
        1700,
        162,
        785,
        134,
        fill="#f1f5f9",
        stroke="#475569",
        title_color="#0f172a",
        badge_text="联调工具",
    )
    m_diag = c.add_module_card(
        "diagnostics.py",
        lines_map["diagnostics.py"],
        "线上运维诊断包导出器（export）",
        [
            "• 一键收集脱敏后的运行日志、配置摘要与环境信息打包输出",
            "• 仅依赖 logger.py，与业务代码物理隔离，避免排查故障时引入副作用",
            "• 便于云服务器异常时快速导出完整排查现场",
        ],
        2515,
        162,
        775,
        134,
        fill="#f1f5f9",
        stroke="#475569",
        title_color="#0f172a",
        badge_text="运维工具",
    )

    # ==========================================================================
    # 第 2 层：统一门面路由层（1 个文件）
    # ==========================================================================
    c.add_container(
        "第 2 层｜统一业务门面层（1 个模块 · 承上启下，统一隔离入口层与内部各服务实现）",
        40,
        360,
        3280,
        150,
        fill="#f8fafc",
        stroke="#0369a1",
        font_color="#0c4a6e",
    )
    m_facade = c.add_module_card(
        "audit_engine.py",
        lines_map["audit_engine.py"],
        "AuditEngine 统一门面单例（run_live_agentic_audit / run_daily_audit / run_weekly_audit / run_monthly_audit / run_vacation_balance_audit）",
        [
            "• 向下统一路由：将现役主流程分发至 v3 智能体主航道（services/agentic_workflow.py），将传统与二期子任务分发至右侧 7 个按需服务",
            "• 向后兼容透传（re-export）：原样向外暴露 work_hours / holiday / payroll_cycle / geo / compensatory 五个纯规则计算模块，保证历史调用路径不断裂",
        ],
        210,
        405,
        2940,
        92,
        fill="#e0f2fe",
        stroke="#0369a1",
        title_color="#0c4a6e",
        badge_text="唯一业务总控门面",
    )

    # ==========================================================================
    # 第 3 层：红区契约 + v3 主航道 + 传统与二期服务（共 14 个文件）
    # ==========================================================================
    # --- 3A：红区三件套 ---
    c.add_container(
        f"第 3A 区｜红区核心（3 个模块 · {red_lines} 行 · 仅占 {red_pct:.1f}% 源码 · 人工审码重点）",
        40,
        585,
        790,
        615,
        fill="#fff5f5",
        stroke="#dc2626",
        font_color="#991b1b",
    )
    m_schemas = c.add_module_card(
        "schemas.py",
        lines_map["schemas.py"],
        "全系统强类型数据契约（16 个 Pydantic 模型与枚举）",
        [
            "• 枚举：AuditTriggerType、TrafficLight（红/黄/绿）、OvertimeCategory",
            "• 流转契约：RawEvidenceBundle → CaseDossier（冻结案卷）→ CaseVerdict（裁决）",
            "• 验钞与报表契约：VerificationResult、AnomalyCard、StandardAuditReport",
            "• 全仓禁止无类型裸字典乱传，模块边界靠这里一锤定音",
        ],
        96,
        638,
        708,
        165,
        fill="#fef2f2",
        stroke="#dc2626",
        title_color="#991b1b",
        badge_text="红区 1·数据结构",
    )
    m_prompt = c.add_module_card(
        "prompts/audit_system.py",
        lines_map["prompts/audit_system.py"],
        "集中式系统提示词与防注入隔离（wrap_untrusted_text）",
        [
            "• 集中定义大模型 18 条中文交叉研判指令与输出 JSON 结构要求",
            "• 严禁在业务代码中散落硬编码提示词，改规则只看这一个 48 行文件",
            "• wrap_untrusted_text() 用安全边界标签包裹外部审批/日报原文，防提示词注入",
        ],
        96,
        822,
        708,
        152,
        fill="#fef2f2",
        stroke="#dc2626",
        title_color="#991b1b",
        badge_text="红区 2·提示词",
    )
    m_verifier = c.add_module_card(
        "verifier.py",
        lines_map["verifier.py"],
        "阶段 3 客观验钞门禁与工具白名单（verify_verdicts）",
        [
            "• 6 项硬底线核验：单号真实、件数 1:1 匹配、法定假禁调休、销售禁补助、",
            "  月被动抵扣 ≤ 4h、餐补 ≤ 50 元 / 高温补助 ≤ 200 元",
            "• is_allowed_readonly_tool() 物理锁死 4 个只读查档工具，杜绝模型越权写企微",
        ],
        96,
        993,
        708,
        178,
        fill="#fef2f2",
        stroke="#dc2626",
        title_color="#991b1b",
        badge_text="红区 3·安全门禁",
    )

    # --- 3B：v3 纯只读智能体主航道 ---
    c.add_container(
        f"第 3B 区｜v3 纯只读智能体主航道（4 个模块 · {v3_lines:,} 行 · 现役生产主力）",
        860,
        585,
        1340,
        615,
        fill="#faf5ff",
        stroke="#6d28d9",
        font_color="#4c1d95",
    )
    m_wf = c.add_module_card(
        "services/agentic_workflow.py",
        lines_map["services/agentic_workflow.py"],
        "v3 端到端总控编排器（run_live_agentic_audit / run_agentic_audit_pipeline）",
        [
            "• 入口守门：fcntl.flock 并发防重锁 + 三级国办节假日日历（DB → cn_2026.json → chinese_calendar）",
            "• 数据装配：调用 wecom_api 只读拉数、复用 daily_audit 解析审批/日报、复用 vacation_audit 解析假期余额，并追踪 data_gaps 缺口",
            "• 串联执行：阶段 0~1 基数硬算 → 阶段 2~3 单脑研判验钞 → 阶段 3.5 终盘合并 → 阶段 4 渲染 → 原子落盘 baseline_state.json 与隔离发信",
        ],
        890,
        638,
        1280,
        152,
        fill="#ede9fe",
        stroke="#6d28d9",
        title_color="#4c1d95",
        badge_text="v3 总控编排",
    )

    m_base = c.add_module_card(
        "services/agentic_baseline.py",
        lines_map["services/agentic_baseline.py"],
        "阶段 0~1 基数与 5 层硬算",
        [
            "• resolve_audit_window()：锁周/月窗口与节假日顺延",
            "• plan_baseline_sync()：冷启动全年建档 / 增量同步",
            "• refresh_open_alerts()：回刷上期红黄灯自动销号",
            "• run_five_layer_hard_rules()：23 条 5 层代码硬算",
            "  （含 2.5/2.6/3.2/3.7/6.2/6.3/6.4/6.8 与 12 月预警）",
            "• finalize_hard_rules_with_verdicts()：阶段 3.5 终盘合并",
        ],
        890,
        860,
        408,
        312,
        fill="#f5f3ff",
        stroke="#7c3aed",
        title_color="#4c1d95",
        badge_text="阶段 0~1 & 3.5",
    )
    m_judge = c.add_module_card(
        "services/agentic_judge.py",
        lines_map["services/agentic_judge.py"],
        "阶段 2~3 单脑研判与验钞闭环",
        [
            "• BailianOpenAICaller：百炼 SSE 流式请求、35s 分片",
            "  超时、每 5s 心跳、qwen3.8-max 降级 qwen-max",
            "• 5 件案卷分批送审，防长文丢项",
            "• ReadonlyArchiveToolbox：4 个只读工具（步数 < 4）",
            "• 调 verifier.py 验钞，失败携上轮回答返工（< 2 次）",
            "• 超限或异常仅该案卷局部熔断转人工，不阻塞全员",
        ],
        1326,
        860,
        408,
        312,
        fill="#f5f3ff",
        stroke="#7c3aed",
        title_color="#4c1d95",
        badge_text="阶段 2~3",
    )
    m_report = c.add_module_card(
        "services/agentic_report.py",
        lines_map["services/agentic_report.py"],
        "阶段 4 标准多端报告渲染",
        [
            "• assemble_standard_report()：帕莫瑞/维思科物理分表",
            "• render_markdown_report()：固定 5 板块标准简报",
            "• render_excel_report()：原生 6 表台账（锁定列头）",
            "• render_pdf_report()：中文字体 PDF 管理层审阅版",
            "• filter_employee_personal_notices()：员工仅看本人",
            "• 存在拉数缺口时顶部强制挂 [DATA INCOMPLETE]",
        ],
        1762,
        860,
        408,
        312,
        fill="#f5f3ff",
        stroke="#7c3aed",
        title_color="#4c1d95",
        badge_text="阶段 4",
    )

    # --- 3C：传统 v1/v2 与二期按需服务（7 个文件） ---
    c.add_container(
        "第 3C 区｜传统 v1/v2 与二期按需服务（7 个模块 · 互不横向耦合，其中标 ★ 两项能力被 v3 复用）",
        2230,
        585,
        1090,
        615,
        fill="#fffbeb",
        stroke="#d97706",
        font_color="#92400e",
    )
    m_daily = c.add_module_card(
        "services/daily_audit.py",
        lines_map["services/daily_audit.py"],
        "传统日审服务 + 审批/日报解析器",
        [
            "• ★ 被 v3 复用：parse_approval_detail()、parse_journal_detail()",
            "• 传统日审：单日打卡拉取、工时/瞬移判定与日审邮件",
        ],
        2258,
        638,
        505,
        118,
        fill="#fef3c7",
        stroke="#d97706",
        title_color="#92400e",
        badge_text="★ v3 复用",
    )
    m_vac = c.add_module_card(
        "services/vacation_audit.py",
        lines_map["services/vacation_audit.py"],
        "假期余额同步与逾期堆积审计",
        [
            "• ★ 被 v3 复用：extract_hours_by_vacation_id() 余额解析",
            "• 独立巡检调休堆积、高年假、离职残留与 0 余额病假风险",
        ],
        2787,
        638,
        505,
        118,
        fill="#fef3c7",
        stroke="#d97706",
        title_color="#92400e",
        badge_text="★ v3 复用",
    )
    m_monthly = c.add_module_card(
        "services/monthly_audit.py",
        lines_map["services/monthly_audit.py"],
        "传统月审与封账服务（run_monthly_audit）",
        [
            "• 按上月 26~本月 25 日计薪周期核算并支持 --final 封账锁定",
            "• 调 compensatory / payroll_cycle / holiday 判定调休入账",
        ],
        2258,
        782,
        505,
        114,
        fill="#fffbeb",
        stroke="#d97706",
        title_color="#92400e",
        badge_text="传统月审",
    )
    m_weekly = c.add_module_card(
        "services/weekly_audit.py",
        lines_map["services/weekly_audit.py"],
        "传统周审汇总服务（run_weekly_audit）",
        [
            "• 按周聚合历史考勤异常并向管理层输出传统周报邮件",
            "• 仅依赖 payroll_cycle 与基础四件套（db/config/mail/logger）",
        ],
        2787,
        782,
        505,
        114,
        fill="#fffbeb",
        stroke="#d97706",
        title_color="#92400e",
        badge_text="传统周审",
    )
    m_expiry = c.add_module_card(
        "services/expiry_checker.py",
        lines_map["services/expiry_checker.py"],
        "F11 调休即将逾期催用服务",
        [
            "• check_compensatory_leave_expiry() 扫描未消耗调休余额",
            "• 催用邮件严格定向仅发项目经理，不直接推送给员工本人",
        ],
        2258,
        916,
        505,
        114,
        fill="#fffbeb",
        stroke="#d97706",
        title_color="#92400e",
        badge_text="专项巡检",
    )
    m_rsync = c.add_module_card(
        "services/roster_sync.py",
        lines_map["services/roster_sync.py"],
        "企微通讯录与花名册入库同步",
        [
            "• sync_employee_roster() 拉取企微通讯录并与本地 JSON 合并",
            "• 将人员部门、邮箱与司龄属性同步落库至 PostgreSQL",
        ],
        2787,
        916,
        505,
        114,
        fill="#fffbeb",
        stroke="#d97706",
        title_color="#92400e",
        badge_text="通讯录同步",
    )
    m_expense = c.add_module_card(
        "services/expense_cross_audit.py",
        lines_map["services/expense_cross_audit.py"],
        "二期 F15 金蝶差旅报销交叉审计（run_expense_cross_audit / decide_subsidy_entitlement）",
        [
            "• 通过 kingdee_client.py 只读拉取金蝶报销单，与库内企微外勤打卡交叉核对差旅补助资格；金蝶故障时优雅降级发告警，不阻塞考勤主流程",
        ],
        2258,
        1050,
        1034,
        122,
        fill="#ffedd5",
        stroke="#c2410c",
        title_color="#9a3412",
        badge_text="二期 F15 扩展",
    )

    # ==========================================================================
    # 第 4 层：共享业务规则纯计算层（6 个文件）
    # ==========================================================================
    c.add_container(
        "第 4 层｜共享业务规则纯计算层（6 个模块 · 沉淀公司考勤硬规则公式，被 v3 主航道与传统服务共同复用）",
        40,
        1235,
        3280,
        205,
        fill="#f0fdfa",
        stroke="#0891b2",
        font_color="#155e75",
    )
    l4_w, l4_gap = 515, 22
    l4_x0, l4_y, l4_h = 70, 1286, 134
    m_wh = c.add_module_card(
        "work_hours.py",
        lines_map["work_hours.py"],
        "动态工时判定（制度 3.1.1）",
        [
            "• evaluate_daily_work_hours()",
            "• 判定 8.5h/9.0h 动态跨度与缺勤分钟",
            "• 纯函数计算，仅读 config 工时常量",
        ],
        l4_x0 + 0 * (l4_w + l4_gap),
        l4_y,
        l4_w,
        l4_h,
        fill="#ecfeff",
        stroke="#0891b2",
        title_color="#155e75",
    )
    m_hol = c.add_module_card(
        "holiday.py",
        lines_map["holiday.py"],
        "节假日与大小周排班判定",
        [
            "• is_workday_db / is_statutory_holiday",
            "• is_employee_scheduled_workday()",
            "• 含年底 12-31 提醒维护来年日历邮件",
        ],
        l4_x0 + 1 * (l4_w + l4_gap),
        l4_y,
        l4_w,
        l4_h,
        fill="#ecfeff",
        stroke="#0891b2",
        title_color="#155e75",
    )
    m_pay = c.add_module_card(
        "payroll_cycle.py",
        lines_map["payroll_cycle.py"],
        "计薪周期与封账锁（26~25日）",
        [
            "• get_monthly_cycle_range()",
            "• is_payroll_period_locked / lock_...",
            "• 支撑月度 4h 抵扣累计与财务锁账",
        ],
        l4_x0 + 2 * (l4_w + l4_gap),
        l4_y,
        l4_w,
        l4_h,
        fill="#ecfeff",
        stroke="#0891b2",
        title_color="#155e75",
    )
    m_geo = c.add_module_card(
        "geo.py",
        lines_map["geo.py"],
        "GPS 球面距离测算（无依赖）",
        [
            "• calculate_haversine_distance()",
            "• 根据经纬度算两点公里数",
            "• 支撑打卡瞬移测速与外勤距离判定",
        ],
        l4_x0 + 3 * (l4_w + l4_gap),
        l4_y,
        l4_w,
        l4_h,
        fill="#ecfeff",
        stroke="#0891b2",
        title_color="#155e75",
    )
    m_comp = c.add_module_card(
        "compensatory.py",
        lines_map["compensatory.py"],
        "调休入账资格判定（无依赖）",
        [
            "• decide_compensatory_accrual()",
            "• 判定法定假/休息日加班是否可折调休",
            "• 纯函数零副作用，便于单测验证",
        ],
        l4_x0 + 4 * (l4_w + l4_gap),
        l4_y,
        l4_w,
        l4_h,
        fill="#ecfeff",
        stroke="#0891b2",
        title_color="#155e75",
    )
    m_roster = c.add_module_card(
        "roster.py",
        lines_map["roster.py"],
        "花名册 JSON 与外勤距规则",
        [
            "• load_employee_roster() 读本地 JSON",
            "• evaluate_outdoor_gps_distance()",
            "• 铁律：运行时禁止直接读 xlsx 文件",
        ],
        l4_x0 + 5 * (l4_w + l4_gap),
        l4_y,
        l4_w,
        l4_h,
        fill="#ecfeff",
        stroke="#0891b2",
        title_color="#155e75",
    )

    # ==========================================================================
    # 第 5 层：基础设施与外部集成适配层（7 个文件）
    # ==========================================================================
    c.add_container(
        "第 5 层｜基础设施与外部集成适配层（7 个模块 · 统一封装配置、数据库、企微、邮件、金蝶与日志脱敏）",
        40,
        1490,
        3280,
        220,
        fill="#f0fdf4",
        stroke="#047857",
        font_color="#064e3b",
    )
    l5_w, l5_gap = 444, 18
    l5_x0, l5_y, l5_h = 70, 1542, 148
    m_cfg = c.add_module_card(
        "config.py",
        lines_map["config.py"],
        "配置中心（Settings / validate）",
        [
            "• 加载 .env 与全部考勤硬阈值",
            "• TEST_MODE / 密钥启动强校验",
            "• 全仓配置唯一真源",
        ],
        l5_x0 + 0 * (l5_w + l5_gap),
        l5_y,
        l5_w,
        l5_h,
        fill="#ecfdf5",
        stroke="#047857",
        title_color="#064e3b",
    )
    m_db = c.add_module_card(
        "db.py",
        lines_map["db.py"],
        "PostgreSQL 数据访问层",
        [
            "• get_db_connection / init_db",
            "• 管理打卡/审批/节假日/审计表",
            "• 统一管理连接关闭与事务提交",
        ],
        l5_x0 + 1 * (l5_w + l5_gap),
        l5_y,
        l5_w,
        l5_h,
        fill="#ecfdf5",
        stroke="#047857",
        title_color="#064e3b",
    )
    m_wecom = c.add_module_card(
        "wecom_api.py",
        lines_map["wecom_api.py"],
        "企业微信只读 API 客户端",
        [
            "• WeComAPIClient（Token 缓存）",
            "• 拉打卡/审批/汇报/假期/通讯录",
            "• 显式超时与有界重试，零写接口",
        ],
        l5_x0 + 2 * (l5_w + l5_gap),
        l5_y,
        l5_w,
        l5_h,
        fill="#ecfdf5",
        stroke="#047857",
        title_color="#064e3b",
    )
    m_crypt = c.add_module_card(
        "wxbiz_msg_crypt.py",
        lines_map["wxbiz_msg_crypt.py"],
        "企微回调 AES 加解密器",
        [
            "• WXBizMsgCrypt / PKCS7Padding",
            "• Webhook 签名校验与报文解密",
            "• 仅由 main.py 回调入口调用",
        ],
        l5_x0 + 3 * (l5_w + l5_gap),
        l5_y,
        l5_w,
        l5_h,
        fill="#ecfdf5",
        stroke="#047857",
        title_color="#064e3b",
    )
    m_mail = c.add_module_card(
        "mail_sender.py",
        lines_map["mail_sender.py"],
        "SMTP 邮件渲染与安全发信",
        [
            "• send_html_email() 与附件打包",
            "• TEST_MODE=true 锁死收件人",
            "• 支持个人脱敏提醒与管理层简报",
        ],
        l5_x0 + 4 * (l5_w + l5_gap),
        l5_y,
        l5_w,
        l5_h,
        fill="#ecfdf5",
        stroke="#047857",
        title_color="#064e3b",
    )
    m_kd = c.add_module_card(
        "kingdee_client.py",
        lines_map["kingdee_client.py"],
        "金蝶云星空只读客户端（二期）",
        [
            "• KingdeeClient 登录与单据查询",
            "• 仅 F15 差旅报销交叉审计使用",
            "• 无写接口，异常时抛出受控错误",
        ],
        l5_x0 + 5 * (l5_w + l5_gap),
        l5_y,
        l5_w,
        l5_h,
        fill="#ecfdf5",
        stroke="#047857",
        title_color="#064e3b",
    )
    m_log = c.add_module_card(
        "logger.py",
        lines_map["logger.py"],
        "统一日志与敏感信息脱敏",
        [
            "• get_logger() / mask()",
            "• 自动打码 Token / Secret / 密码",
            "• 零内部依赖，居于依赖链最底层",
        ],
        l5_x0 + 6 * (l5_w + l5_gap),
        l5_y,
        l5_w,
        l5_h,
        fill="#ecfdf5",
        stroke="#047857",
        title_color="#064e3b",
    )

    # ==========================================================================
    # 第 6 层：外部系统与持久化存储边界
    # ==========================================================================
    c.add_container(
        "第 6 层｜外部系统与持久化边界（虚线框表示本程序边界之外的外部依赖；对企微与金蝶严格 100% 只读）",
        40,
        1770,
        3280,
        205,
        fill="#f8fafc",
        stroke="#64748b",
        font_color="#334155",
        dashed=True,
    )
    l6_w, l6_gap = 515, 22
    l6_x0, l6_y, l6_h = 70, 1824, 130
    ext_fs = c.add_external_card(
        "本地配置、日历与归档文件",
        [
            "• employee_roster.json（花名册）",
            "• cn_2026.json（国办三类节假日）",
            "• baseline_state.json 与 reports/ 归档",
        ],
        l6_x0 + 0 * (l6_w + l6_gap),
        l6_y,
        l6_w,
        l6_h,
    )
    ext_pg = c.add_external_card(
        "PostgreSQL 数据库",
        [
            "• 存 national_holidays（28 条法定/补班）",
            "• 存打卡、审批、假期余额、审计日志",
            "• 存 test_data_provenance 测试溯源",
        ],
        l6_x0 + 1 * (l6_w + l6_gap),
        l6_y,
        l6_w,
        l6_h,
    )
    ext_wecom = c.add_external_card(
        "企业微信 OpenAPI（100% 只读）",
        [
            "• 拉取打卡、5 类审批、6 类汇报与余额",
            "• 可选反向推送审批 Webhook 至 main.py",
            "• 铁律：绝不自动回写企微余额或代批",
        ],
        l6_x0 + 2 * (l6_w + l6_gap),
        l6_y,
        l6_w,
        l6_h,
        fill="#eff6ff",
        stroke="#2563eb",
        title_color="#1e3a8a",
    )
    ext_llm = c.add_external_card(
        "阿里云百炼 DashScope API",
        [
            "• qwen3.8-max（主）/ qwen-max（兜底）",
            "• SSE 流式输出 + 35s 超时 + 5s 心跳",
            "• 由 services/agentic_judge.py 直接调用",
        ],
        l6_x0 + 3 * (l6_w + l6_gap),
        l6_y,
        l6_w,
        l6_h,
        fill="#faf5ff",
        stroke="#7c3aed",
        title_color="#4c1d95",
    )
    ext_smtp = c.add_external_card(
        "企业邮箱 SMTP（腾讯企业邮）",
        [
            "• 按角色隔离分发管理层全量与员工个人提醒",
            "• 附带标准 6 表 Excel 与中文 PDF 附件",
            "• TEST_MODE=true 时强锁仅发测试邮箱",
        ],
        l6_x0 + 4 * (l6_w + l6_gap),
        l6_y,
        l6_w,
        l6_h,
    )
    ext_kd = c.add_external_card(
        "金蝶云星空 OpenAPI（二期只读）",
        [
            "• 仅 F15 差旅报销交叉审计读取报销单",
            "• 失败时降级跳过并告警，不阻塞主流程",
            "• 未配置 KINGDEE_* 环境变量时不启用",
        ],
        l6_x0 + 5 * (l6_w + l6_gap),
        l6_y,
        l6_w,
        l6_h,
    )

    # ==========================================================================
    # 核心依赖连线（干净简洁、严控不交叉、真实映射 AST 导入关系）
    # ==========================================================================
    # Layer 1 -> Layer 2
    c.add_edge(m_cli, m_facade, "命令行触发", color="#1d4ed8", exit_xy=(0.5, 1), entry_xy=(0.15, 0), label_offset=(0, -8))
    c.add_edge(m_main, m_facade, "HTTP/Webhook 调度", color="#1d4ed8", exit_xy=(0.5, 1), entry_xy=(0.42, 0), label_offset=(0, -8))
    c.add_edge(m_mock, m_facade, "复用真实拉数", color="#475569", dashed=True, exit_xy=(0.5, 1), entry_xy=(0.72, 0), label_offset=(0, -8))

    # Layer 2 -> Layer 3 (v3 主航道 + 传统服务 + 红区枚举)
    c.add_edge(
        m_facade,
        m_wf,
        "主航道：v3 纯只读智能体审计",
        color="#6d28d9",
        width=2.8,
        exit_xy=(0.45, 1),
        entry_xy=(0.5, 0),
        label_offset=(0, -14),
    )
    c.add_edge(
        m_facade,
        m_schemas,
        "引用触发枚举",
        color="#dc2626",
        dashed=True,
        exit_xy=(0.12, 1),
        entry_xy=(0.5, 0),
        waypoints=[(563, 545), (450, 545)],
        label_offset=(0, -14),
    )
    c.add_edge(
        m_facade,
        m_daily,
        "按需代理 7 个传统/二期服务",
        color="#d97706",
        exit_xy=(0.82, 1),
        entry_xy=(0.5, 0),
        waypoints=[(2620, 545), (2510, 545)],
        label_offset=(0, -14),
    )

    # Inside Layer 3B (v3 workflow orchestrator -> 3 stages)
    c.add_edge(m_wf, m_base, "阶段 0~1 & 3.5", color="#6d28d9", exit_xy=(0.16, 1), entry_xy=(0.5, 0), label_pos=-0.55, label_offset=(-58, 0))
    c.add_edge(m_wf, m_judge, "阶段 2~3 研判", color="#6d28d9", exit_xy=(0.5, 1), entry_xy=(0.5, 0), label_pos=-0.4, label_offset=(0, -4))
    c.add_edge(m_wf, m_report, "阶段 4 渲染", color="#6d28d9", exit_xy=(0.84, 1), entry_xy=(0.5, 0), label_pos=-0.4, label_offset=(48, -4))

    # 3B -> 3A (Red Zone usage)
    c.add_edge(
        m_wf,
        m_schemas,
        "强类型契约",
        color="#dc2626",
        exit_xy=(0, 0.5),
        entry_xy=(1, 0.5),
        label_offset=(0, -14),
    )
    c.add_edge(
        m_judge,
        m_prompt,
        "提示词/防注入",
        color="#dc2626",
        dashed=True,
        exit_xy=(0, 0.12),
        entry_xy=(1, 0.5),
        waypoints=[(1312, 897), (1312, 840), (842, 840), (842, 898)],
        label_pos=0.18,
        label_offset=(0, -12),
    )
    c.add_edge(
        m_judge,
        m_verifier,
        "6项验钞与工具白名单",
        color="#dc2626",
        width=2.2,
        exit_xy=(0, 0.72),
        entry_xy=(1, 0.5),
        waypoints=[(1312, 1085), (1312, 1185), (842, 1185), (842, 1082)],
        label_pos=0.0,
        label_offset=(0, -12),
    )
    c.add_edge(
        m_verifier,
        m_schemas,
        "引用\n契约",
        color="#dc2626",
        dashed=True,
        exit_xy=(0, 0.25),
        entry_xy=(0, 0.75),
        waypoints=[(68, 1037), (68, 762)],
        label_offset=(0, 0),
    )

    # 3B -> 3C (Reuse parsers cleanly without crossing 3C header)
    c.add_edge(
        m_wf,
        m_daily,
        "复用审批\n日报解析",
        color="#b45309",
        dashed=True,
        exit_xy=(1, 0.36),
        entry_xy=(0, 0.45),
        label_offset=(0, -16),
    )
    c.add_edge(
        m_wf,
        m_vac,
        "复用余额解析",
        color="#b45309",
        dashed=True,
        exit_xy=(1, 0.78),
        entry_xy=(0.5, 1),
        waypoints=[(2215, 756), (2215, 770), (3040, 770)],
        label_pos=0.35,
        label_offset=(0, -10),
    )

    # Layer 3 -> Layer 4 (Domain Rules)
    c.add_edge(
        m_base,
        m_wh,
        "5层硬算调用工时/日历/计薪/GPS",
        color="#0891b2",
        width=2.2,
        exit_xy=(0.25, 1),
        entry_xy=(0.5, 0),
        waypoints=[(992, 1218), (328, 1218)],
        label_offset=(0, -10),
    )
    c.add_edge(
        m_base,
        m_pay,
        "周期与排班规则",
        color="#0891b2",
        exit_xy=(0.65, 1),
        entry_xy=(0.5, 0),
        waypoints=[(1155, 1218), (1402, 1218)],
        label_offset=(0, -10),
    )
    c.add_edge(
        m_monthly,
        m_comp,
        "调休/花名册规则",
        color="#0891b2",
        dashed=True,
        exit_xy=(0, 0.5),
        entry_xy=(0.5, 0),
        waypoints=[(2215, 839), (2215, 1218), (2476, 1218)],
        label_pos=0.68,
        label_offset=(0, -10),
    )

    # Layer 4 -> Layer 5 (Infra backbone)
    c.add_edge(m_wh, m_cfg, "读工时阈值", color="#047857", exit_xy=(0.5, 1), entry_xy=(0.5, 0), label_offset=(0, -8))
    c.add_edge(m_hol, m_db, "读法定假表", color="#047857", exit_xy=(0.5, 1), entry_xy=(0.5, 0), label_offset=(0, -8))
    c.add_edge(m_roster, m_log, "脱敏日志底座", color="#047857", dashed=True, exit_xy=(0.5, 1), entry_xy=(0.5, 0), label_offset=(0, -8))
    c.add_edge(
        m_expense,
        m_kd,
        "F15 查金蝶",
        color="#c2410c",
        exit_xy=(0.72, 1),
        entry_xy=(0.5, 0),
        waypoints=[(3002, 1218), (3298, 1218), (3298, 1465), (2602, 1465)],
        label_pos=0.72,
        label_offset=(0, -10),
    )

    # Layer 5 -> Layer 6 (External Boundaries)
    c.add_edge(m_cfg, ext_fs, "读 .env / JSON / 归档", color="#475569", exit_xy=(0.5, 1), entry_xy=(0.5, 0), label_offset=(0, -8))
    c.add_edge(m_db, ext_pg, "SQL 读写", color="#047857", exit_xy=(0.5, 1), entry_xy=(0.5, 0), label_offset=(0, -8))
    c.add_edge(m_wecom, ext_wecom, "只读拉数", color="#2563eb", width=2.2, exit_xy=(0.5, 1), entry_xy=(0.35, 0), label_offset=(-24, -8))
    c.add_edge(m_crypt, ext_wecom, "回调验签解密", color="#2563eb", dashed=True, exit_xy=(0.5, 1), entry_xy=(0.7, 0), label_offset=(28, -8))
    c.add_edge(m_mail, ext_smtp, "按角色隔离发信", color="#047857", width=2.2, exit_xy=(0.5, 1), entry_xy=(0.5, 0), label_offset=(0, -8))
    c.add_edge(m_kd, ext_kd, "只读查报销单", color="#c2410c", dashed=True, exit_xy=(0.5, 1), entry_xy=(0.5, 0), label_offset=(0, -8))
    # Direct LLM channel routed strictly through clean vertical gutters (x=1670 in L4, x=1909 in L5)
    c.add_edge(
        m_judge,
        ext_llm,
        "SSE 流式调用大模型",
        color="#7c3aed",
        width=2.4,
        exit_xy=(0.5, 1),
        entry_xy=(0.5, 0),
        waypoints=[(1530, 1218), (1670, 1218), (1670, 1465), (1909, 1465), (1909, 1742), (1938, 1742)],
        label_pos=0.14,
        label_offset=(0, 0),
    )

    # ==========================================================================
    # 底部架构总纲与阅读指北便签
    # ==========================================================================
    c.add_note(
        "架构治理底线与「只读 5.2% 管住 95%」阅读策略",
        [
            f"1. 严格分层零环路：依赖严格从第 1 层流向第 5 层（第 3 层所有 services 之间无随意互调；仅 v3 总控 agentic_workflow.py 复用 daily_audit 与 vacation_audit 的纯解析函数），每次测试通过 tools/check_traceability.py 自动核对全部 113 条真实依赖边。",
            f"2. 红区三件套物理隔离：schemas.py（{lines_map['schemas.py']} 行）+ prompts/audit_system.py（{lines_map['prompts/audit_system.py']} 行）+ verifier.py（{lines_map['verifier.py']} 行）共 {red_lines} 行，仅占全仓 {red_pct:.1f}%，却完整锁死了全部数据结构、大模型审案规则、只读工具白名单与 6 项硬底线验钞门禁。",
            "3. 全仓 32 个模块分工清晰：日常生产核心跑左侧「第 1 层 cli.py → 第 2 层 audit_engine.py → 第 3A 红区 + 第 3B v3 主航道 → 第 4~5 层」；右侧第 3C 区保留传统 v1/v2 按需子命令与二期金蝶交叉审计，方便兼容与平滑演进。",
            "4. 生产安全红线：对企微与金蝶 100% 只读、并发 fcntl.flock 防重、所有外部请求显式超时、密钥统一经 logger.mask() 脱敏、发信默认受 TEST_MODE 硬隔离保护。",
        ],
        40,
        2010,
        3280,
        230,
        fill="#fefce8",
        stroke="#ca8a04",
        font_color="#422006",
    )

    return c


# ==============================================================================
# 图 2：OMG UML 2.5 标准行为状态机与端到端代码级流程图
# ==============================================================================


def build_uml25_state_machine_diagram() -> DrawioCanvas:
    W, H = 3640, 2180
    c = DrawioCanvas("attendance-uml25-v084", "OMG UML 2.5 行为状态机与代码级流程图", W, H)

    # --- 标题与严格 UML 2.5 图例 ---
    c.add_text(
        "attendance_audit_integration (v0.8.4) — OMG UML 2.5 标准行为状态机与源码级运行流程图",
        40,
        18,
        2350,
        42,
        font_size=26,
        bold=True,
        color="#0f172a",
    )
    c.add_text(
        "严格遵循 OMG UML 2.5 状态机标准（●=初始伪状态，◉=终止状态，圆角框=状态 entry/do/exit，◇=选择伪状态含互斥[条件]与[else]，虚线=正交并发区域）｜精确标注对应 Python 文件与函数名",
        40,
        64,
        2550,
        28,
        font_size=14,
        color="#475569",
    )

    c.add_badge("Python 确定性底盘", 2520, 26, 170, 32, "#eff6ff", "#1d4ed8", "#1e3a8a")
    c.add_badge("旗舰大模型研判", 2705, 26, 160, 32, "#f5f3ff", "#6d28d9", "#4c1d95")
    c.add_badge("红区客观验钞", 2880, 26, 150, 32, "#fef2f2", "#dc2626", "#991b1b")
    c.add_badge("报告渲染与隔离分发", 3045, 26, 185, 32, "#ecfdf5", "#047857", "#064e3b")
    c.add_badge("● 起点  ◉ 终点  ◇ 选择", 3245, 26, 195, 32, "#fffbeb", "#b45309", "#92400e")
    c.add_badge("虚线 = 正交并发区", 3455, 26, 145, 32, "#f8fafc", "#64748b", "#334155")

    # --- 最外层复合状态容器 ---
    c.add_container(
        "考勤智能体纯只读审计系统（全程 100% 只读，绝不回写企微）｜上方：正交区 A（v3 主审计状态机）  下方：正交区 B（并发定时/看门狗/常驻服务）",
        40,
        112,
        3560,
        2030,
        fill="#ffffff",
        stroke="#334155",
        font_color="#0f172a",
        start_size=40,
        font_size=16,
    )

    c.add_text(
        "正交区 A｜v3 纯只读智能体主审计生命周期（主控：services/agentic_workflow.py:run_live_agentic_audit() → run_agentic_audit_pipeline()）",
        70,
        162,
        2400,
        28,
        font_size=14.5,
        bold=True,
        color="#1e3a8a",
    )

    # ==========================================================================
    # 正交区 A — 第 1 排（自左向右）：抢锁 -> 日历窗口 -> 基数拉数 -> 5层硬算 -> 案卷路由
    # ==========================================================================
    init_a = c.add_initial(85, 298, 30)

    s_lock = c.add_uml_state(
        "并发防重加锁",
        "services/agentic_workflow.py:run_agentic_audit_pipeline()",
        [
            "entry / 定位运行锁文件 .agentic_audit.lock",
            "do / 调用 fcntl.flock(LOCK_EX | LOCK_NB) 非阻塞抢锁",
            "exit / 输出加锁状态（抢锁成功 / 已有实例在跑）",
        ],
        235,
        218,
        410,
        190,
        fill="#eff6ff",
        stroke="#1d4ed8",
        title_color="#1e3a8a",
    )

    ch_lock = c.add_choice(700, 291, 44)
    end_lock = c.add_final(705, 455, 34)

    s_win = c.add_uml_state(
        "阶段 0：窗口锁定与国办三类日历判定",
        "agentic_workflow.py:load_holiday_calendar_detail() · agentic_baseline.py:resolve_audit_window()",
        [
            "entry / 逐级加载三类日历：DB → cn_2026.json → chinese_calendar（法定3倍/调休休/补班）",
            "do / 锁定上周一~周日（周审）或上月26~本月25（月审）；周一遇法定假自动顺延至首个工作日",
            "exit / 输出本轮审计窗口、目标年份 YYYY 与 should_run 标志",
        ],
        885,
        210,
        545,
        205,
        fill="#eff6ff",
        stroke="#1d4ed8",
        title_color="#1e3a8a",
    )

    ch_win = c.add_choice(1510, 291, 44)
    end_win = c.add_final(1515, 455, 34)

    s_sync = c.add_uml_state(
        "阶段 0B：基数同步与企微只读拉数",
        "agentic_workflow.py:_fetch_live_wecom_bundle() · agentic_baseline.py:plan_baseline_sync()",
        [
            "entry / 读 baseline_state.json，判定冷启动全年建档（01-01至今）或增量扩充",
            "do / 经 wecom_api.py 只读拉打卡、5类审批（daily_audit 解析）、6类汇报与实时余额（vacation_audit 解析）",
            "exit / 汇总 RawEvidenceBundle；拉取若遇接口异常则写入 data_gaps 缺口列表",
        ],
        1710,
        210,
        610,
        205,
        fill="#e0f2fe",
        stroke="#0369a1",
        title_color="#0c4a6e",
    )

    s_hard = c.add_uml_state(
        "阶段 1：上期红黄灯回刷与 23 条 5 层硬算",
        "services/agentic_baseline.py:refresh_open_alerts() · run_five_layer_hard_rules()",
        [
            "entry / 用最新企微单据回刷上期未结红黄灯（已补证自动销号，超 5 工作日升红灯）",
            "do / 按 5 层顺序跑 23 条硬算：定主体排班 → 动态8.5h/9h工时 → 排队抵扣月上限4h →",
            "       查流程 2.5/2.6/3.2/3.7/6.2/6.3/6.4/6.8 → 对账余额与近 12 个月滚动预警",
            "exit / 冻结不可变案卷 CaseDossier；分离全绿灯员工与待研判案卷",
        ],
        2415,
        202,
        745,
        222,
        fill="#eff6ff",
        stroke="#1d4ed8",
        title_color="#1e3a8a",
    )

    ch_dossier = c.add_choice(3245, 291, 44)

    # Row 1 Transitions
    c.add_edge(init_a, s_lock, "/ 触发周审/月审", color="#1d4ed8", exit_xy=(1, 0.5), entry_xy=(0, 0.5), label_offset=(0, -14))
    c.add_edge(s_lock, ch_lock, "抢锁完成", color="#1d4ed8", exit_xy=(1, 0.5), entry_xy=(0, 0.5), label_offset=(0, -14))
    c.add_edge(
        ch_lock,
        end_lock,
        "[已有实例运行中]\n/ 记跳过日志",
        color="#64748b",
        exit_xy=(0.5, 1),
        entry_xy=(0.5, 0),
        label_offset=(-78, -2),
    )
    c.add_edge(
        ch_lock,
        s_win,
        "[else：抢锁成功]",
        color="#1d4ed8",
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.5),
        label_offset=(0, -14),
    )
    c.add_edge(s_win, ch_win, "窗口判定完", color="#1d4ed8", exit_xy=(1, 0.5), entry_xy=(0, 0.5), label_offset=(0, -14))
    c.add_edge(
        ch_win,
        end_win,
        "[非运行日 且 未传 --force]\n/ 休假静默跳过",
        color="#64748b",
        exit_xy=(0.5, 1),
        entry_xy=(0.5, 0),
        label_offset=(-96, -2),
    )
    c.add_edge(
        ch_win,
        s_sync,
        "[else：应执行 或 --force]",
        color="#0369a1",
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.5),
        label_offset=(0, -14),
    )
    c.add_edge(s_sync, s_hard, "证据包就绪", color="#1d4ed8", exit_xy=(1, 0.5), entry_xy=(0, 0.5), label_offset=(0, -14))
    c.add_edge(s_hard, ch_dossier, "硬算完成", color="#1d4ed8", exit_xy=(1, 0.5), entry_xy=(0, 0.5), label_offset=(0, -14))

    # ==========================================================================
    # 正交区 A — 第 2 排右侧：复合状态（阶段 2 单脑大模型研判 + 阶段 3 红区客观验钞）
    # ==========================================================================
    comp_llm = c.add_container(
        "阶段 2 & 3 复合状态｜单脑旗舰大模型分批研判 + 红区 6 项客观验钞闭环（services/agentic_judge.py · prompts/audit_system.py · verifier.py）",
        1695,
        560,
        1800,
        505,
        fill="#faf5ff",
        stroke="#6d28d9",
        font_color="#4c1d95",
        start_size=36,
        font_size=14.5,
    )

    init_llm = c.add_initial(1728, 694, 28)

    s_llm = c.add_uml_state(
        "阶段 2：单脑大模型分批交叉研判",
        "agentic_judge.py:_run_single_batch_judgement() · prompts/audit_system.py",
        [
            "entry / 每批最多 5 件案卷，用 wrap_untrusted_text() 包裹外部原文防注入",
            "do / 调用 qwen3.8-max 研判 18 条中文规则（加班实质、待命滞留、日报矛盾、晨会分工）",
            "exit / 查档步数 + 1；输出只读查档指令或结构化 CaseVerdict 草稿",
        ],
        1885,
        616,
        555,
        184,
        fill="#f5f3ff",
        stroke="#6d28d9",
        title_color="#4c1d95",
    )

    ch_tool = c.add_choice(2505, 686, 44)

    s_tool = c.add_uml_state(
        "按需调阅只读档案（4 个白名单工具）",
        "agentic_judge.py:ReadonlyArchiveToolbox · verifier.py:is_allowed_readonly_tool()",
        [
            "do / 仅允许 4 个只读工具：查完整日报 / 查审批详情 / 查前后打卡轨迹 / 查晨会原文",
            "exit / 将企微原始事实回贴模型上下文（物理上无任何写接口）",
        ],
        1885,
        864,
        555,
        142,
        fill="#eff6ff",
        stroke="#1d4ed8",
        title_color="#1e3a8a",
    )

    s_verify = c.add_uml_state(
        "阶段 3：Python 红区 6 项客观验钞",
        "verifier.py:verify_verdicts()",
        [
            "entry / 对照阶段 1 冻结案卷逐条核对模型草稿",
            "do / 严查 6 项硬底线：单号真实、件数 1:1、法定假禁调休、",
            "       销售禁补助、月被动抵扣 ≤ 4h、餐补 ≤ 50 / 高温补贴 ≤ 200",
            "exit / 输出 VerificationResult（全部通过 / 精确报错清单）",
        ],
        2748,
        616,
        575,
        184,
        fill="#fef2f2",
        stroke="#dc2626",
        title_color="#991b1b",
    )

    ch_verify = c.add_choice(3395, 686, 44)

    # Inside Composite State transitions
    c.add_edge(
        init_llm,
        s_llm,
        "/ 5件分批装号",
        color="#6d28d9",
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.5),
        label_offset=(0, -14),
    )
    c.add_edge(s_llm, ch_tool, "思考完", color="#6d28d9", exit_xy=(1, 0.5), entry_xy=(0, 0.5), label_offset=(0, -14))
    c.add_edge(
        ch_tool,
        s_tool,
        "[模型要求查原文 且 查档步数 < 4]",
        color="#b45309",
        exit_xy=(0.5, 1),
        entry_xy=(1, 0.5),
        waypoints=[(2527, 935)],
        label_pos=-0.22,
        label_offset=(102, 0),
    )
    c.add_edge(
        s_tool,
        s_llm,
        "原文返回 / 续审",
        color="#1d4ed8",
        exit_xy=(0, 0.5),
        entry_xy=(0.08, 1),
        waypoints=[(1840, 935), (1840, 830), (1929, 830)],
        label_pos=-0.35,
        label_offset=(-48, 0),
    )
    c.add_edge(
        ch_tool,
        s_verify,
        "[else：无需查档 或 查档步数 >= 4]\n/ 提交裁决草稿",
        color="#6d28d9",
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.5),
        label_offset=(0, -22),
    )
    c.add_edge(s_verify, ch_verify, "验钞完", color="#dc2626", exit_xy=(1, 0.5), entry_xy=(0, 0.5), label_offset=(0, -14))

    # Bounded retry loop from ch_verify back to s_llm
    c.add_edge(
        ch_verify,
        s_llm,
        "[验钞未通过 且 返工轮次 < 2] / 携上轮回答与报错清单定向重审，返工轮次 + 1",
        color="#b91c1c",
        width=2.2,
        exit_xy=(0.5, 1),
        entry_xy=(0.5, 1),
        waypoints=[(3417, 1038), (2665, 1038), (2665, 830), (2162, 830)],
        label_pos=-0.32,
        label_offset=(-185, -14),
    )

    # ==========================================================================
    # 正交区 A — 第 3 排（自右向左自然回流，零跨线！）：终盘合并 -> 报告渲染 -> 数据完整判定 -> 隔离分发 -> ◉
    # ==========================================================================
    s_final_merge = c.add_uml_state(
        "阶段 3.5：终盘口径合并",
        "services/agentic_baseline.py:finalize_hard_rules_with_verdicts()",
        [
            "entry / 汇合 5 层硬算结果与阶段 2/3 最终裁决",
            "do / 剔除被驳回的加班单，按裁决回写加班/补助工时与红黄灯级别",
            "exit / 锁定帕莫瑞与维思科双主体最终核算指标",
        ],
        2330,
        1185,
        660,
        195,
        fill="#eff6ff",
        stroke="#1d4ed8",
        title_color="#1e3a8a",
    )

    s_report = c.add_uml_state(
        "阶段 4：固定 5 板块简报 + 6 表 Excel + 中文 PDF 渲染",
        "services/agentic_report.py:assemble_standard_report() · render_markdown/excel/pdf_report()",
        [
            "entry / 剥离内部代码字段，按帕莫瑞与维思科双主体物理分表并锁定固定列头",
            "do / 生成固定 5 板块 Markdown 简报、6 表 Excel 台账与中文字体 PDF 报告并写入 reports/",
            "exit / 输出完整 StandardAuditReport 与附件路径",
        ],
        1435,
        1185,
        790,
        195,
        fill="#ecfdf5",
        stroke="#047857",
        title_color="#064e3b",
    )

    ch_gaps = c.add_choice(1290, 1260, 44)

    s_deliver = c.add_uml_state(
        "角色隔离分发与安全收尾",
        "agentic_workflow.py · agentic_report.py:filter_employee_personal_notices() · mail_sender.py",
        [
            "entry / 检查 TEST_MODE 开关（为 true 时硬锁仅发 TEST_RECIPIENT，抄送强制清空）",
            "do / 管理层收全量简报 + Excel + PDF；员工仅收本人脱敏提醒；输出完整审计留痕",
            "exit / 释放 fcntl.flock 进程并发锁，结束本轮只读审计",
        ],
        265,
        1185,
        740,
        195,
        fill="#ecfdf5",
        stroke="#047857",
        title_color="#064e3b",
    )

    end_main = c.add_final(95, 1265, 36)

    # --- 从 ch_dossier 分出的三条互斥分支（含 [else]）---
    c.add_edge(
        ch_dossier,
        comp_llm,
        "[存在待研判案卷 且 启用大模型]\n/ 返工轮次 = 0",
        color="#6d28d9",
        width=2.4,
        exit_xy=(0.5, 1),
        entry_xy=(0.87, 0),
        waypoints=[(3267, 465), (3261, 465)],
        label_offset=(125, -4),
    )
    c.add_edge(
        ch_dossier,
        s_final_merge,
        "[指定 --no-llm 降级模式] / 走 _deterministic_fallback_llm() 确定性兜底",
        color="#0369a1",
        exit_xy=(0.25, 0.75),
        entry_xy=(0.2, 0),
        waypoints=[(3256, 512), (1605, 512), (1605, 1122), (2462, 1122)],
        label_pos=-0.52,
        label_offset=(0, -14),
    )
    c.add_edge(
        ch_dossier,
        s_final_merge,
        "[else：全员满勤，0 件待研判案卷] / 跳过大模型直达终盘合并",
        color="#047857",
        exit_xy=(1, 0.5),
        entry_xy=(0.5, 0),
        waypoints=[(3575, 313), (3575, 1122), (2660, 1122)],
        label_pos=0.45,
        label_offset=(-185, -14),
    )

    # --- 从 ch_verify 离开复合状态到 s_final_merge（通过 + 熔断逃生，与外圈严格隔开 35px）---
    c.add_edge(
        ch_verify,
        s_final_merge,
        "[全部 6 项验钞通过] / 输出已验真裁决",
        color="#047857",
        width=2.2,
        exit_xy=(0.85, 0.85),
        entry_xy=(1, 0.35),
        waypoints=[(3508, 723), (3508, 1253)],
        label_pos=0.45,
        label_offset=(-145, -14),
    )
    c.add_edge(
        ch_verify,
        s_final_merge,
        "[else：返工轮次 >= 2 或 模型异常]\n/ 局部熔断：仅未通过案卷转人工核查",
        color="#dc2626",
        width=2.2,
        exit_xy=(1, 0.5),
        entry_xy=(1, 0.78),
        waypoints=[(3542, 708), (3542, 1337)],
        label_pos=0.65,
        label_offset=(-150, 16),
    )

    # --- Row 3 Right-to-Left transitions ---
    c.add_edge(s_final_merge, s_report, "指标锁定", color="#047857", exit_xy=(0, 0.5), entry_xy=(1, 0.5), label_offset=(0, -14))
    c.add_edge(s_report, ch_gaps, "渲染完成", color="#047857", exit_xy=(0, 0.5), entry_xy=(1, 0.5), label_offset=(0, -14))

    c.add_edge(
        ch_gaps,
        s_deliver,
        "[data_gaps 为空（拉数完整）]\n/ save_baseline_state() 原子落盘",
        color="#047857",
        width=2.2,
        exit_xy=(0.5, 0),
        entry_xy=(1, 0.25),
        waypoints=[(1312, 1234)],
        label_offset=(0, -28),
    )
    c.add_edge(
        ch_gaps,
        s_deliver,
        "[else：存在 data_gaps 拉数缺口]\n/ 跳过状态落盘 + 顶部挂 [DATA INCOMPLETE]",
        color="#b45309",
        width=2.2,
        exit_xy=(0.5, 1),
        entry_xy=(1, 0.78),
        waypoints=[(1312, 1337)],
        label_offset=(0, 26),
    )
    c.add_edge(
        s_deliver,
        end_main,
        "/ 报告推送归档完结",
        color="#047857",
        width=2.4,
        exit_xy=(0, 0.5),
        entry_xy=(1, 0.5),
        label_offset=(0, -14),
    )

    # --- 空白中左区放置精炼 UML 生产底线说明便签 ---
    c.add_note(
        "UML 2.5 状态机说明｜四大生产级安全护栏与自然闭环",
        [
            "1. 100% 只读自然闭环：自动化工作流在「角色隔离分发」后正常终止于 ◉，绝不自动扣减企微假期或替主管批单；员工补单、主管审批与人事调整完成后，下一轮阶段 1 的 refresh_open_alerts() 会自动拉取企微最新状态为已补证红黄灯销号。",
            "2. 双重有界循环自证：内层只读查档硬限制 [查档步数 < 4]，外层验钞返工硬限制 [返工轮次 < 2]，所有选择伪状态 ◇ 均配显式 [else] 逃生出口，从状态图结构上杜绝死循环与状态悬空。",
            "3. 数据不完整绝不推进游标：只要企微接口在本轮出现局部失败（data_gaps 非空），就跳过 baseline_state.json 原子更新并在报告顶部加挂 [DATA INCOMPLETE]，防止漏审数据被永久跳过。",
            "4. 局部熔断与发信锁：单批次大模型超时或复检仍错时，仅将未通过的个别案卷降级为人工核查，其余正常案卷照常交付；TEST_MODE=true 时强制锁死收件人仅发测试邮箱。",
        ],
        85,
        560,
        1420,
        465,
        fill="#fefce8",
        stroke="#ca8a04",
        font_color="#422006",
    )

    # ==========================================================================
    # 正交区 B：水平虚线分隔 + 3 个垂直虚线切分的并发伴随子区
    # ==========================================================================
    c.add_dashed_divider(55, 1518, 3530, 12, vertical=False, color="#64748b")
    c.add_text(
        "正交区 B｜独立并发伴随机制与按需支线（与上方 v3 主状态机正交并行，互不交叉阻塞）",
        70,
        1538,
        2400,
        28,
        font_size=14.5,
        bold=True,
        color="#334155",
    )

    # --- 并发子区 B1：定时触发守护 ---
    c.add_text(
        "并发子区 B1｜Docker Cron + cli.py 两档定时唤醒守护",
        85,
        1580,
        1020,
        26,
        font_size=13.5,
        bold=True,
        color="#064e3b",
    )
    b1_init = c.add_initial(95, 1758, 26)
    b1_wait = c.add_uml_state(
        "定时计划守候中",
        "cli.py:main() [agentic-weekly / agentic-monthly]",
        [
            "do / 守候每周一 09:00：触发上周周审（带 --auto-holiday-shift，",
            "       遇法定节假日自动顺延至本周首个工作日，不打扰员工）",
            "do / 守候每月 25 日 20:00：触发双主体财务统一月审（26~25日周期）",
            "exit / 派发主状态机触发事件并立即回到守候状态",
        ],
        210,
        1645,
        730,
        248,
        fill="#ecfdf5",
        stroke="#047857",
        title_color="#064e3b",
    )
    c.add_edge(b1_init, b1_wait, "/ 启动守候", color="#047857", exit_xy=(1, 0.5), entry_xy=(0, 0.5), label_offset=(0, -14))
    c.add_edge(
        b1_wait,
        b1_wait,
        "at(周一 09:00 或 25日 20:00)\n/ 派发主审计事件",
        color="#047857",
        exit_xy=(1, 0.3),
        entry_xy=(1, 0.72),
        waypoints=[(1055, 1720), (1055, 1824)],
        label_offset=(28, 0),
    )

    c.add_dashed_divider(1215, 1580, 12, 535, vertical=True, color="#94a3b8")

    # --- 并发子区 B2：百炼 SSE 流式看门狗 ---
    c.add_text(
        "并发子区 B2｜百炼大模型 SSE 流式看门狗（services/agentic_judge.py:BailianOpenAICaller）",
        1250,
        1580,
        1120,
        26,
        font_size=13.5,
        bold=True,
        color="#4c1d95",
    )
    b2_init = c.add_initial(1260, 1758, 26)
    b2_stream = c.add_uml_state(
        "SSE 流式接收与心跳监控",
        "BailianOpenAICaller._post_chat_stream()",
        [
            "entry / 默认首选 qwen3.8-max 发起流式请求（stream=True）",
            "do / 逐片读取增量文本；每 5 秒打印心跳日志防静默卡死；",
            "       严控单分片无数据超时上限 35 秒",
            "exit / 汇总完整 JSON 文本或捕获超时/网关异常",
        ],
        1380,
        1645,
        595,
        248,
        fill="#f5f3ff",
        stroke="#6d28d9",
        title_color="#4c1d95",
    )
    b2_ch = c.add_choice(2045, 1747, 44)
    b2_end_ok = c.add_final(2310, 1690, 32)
    b2_end_err = c.add_final(2310, 1815, 32)

    c.add_edge(b2_init, b2_stream, "/ 发起调用", color="#6d28d9", exit_xy=(1, 0.5), entry_xy=(0, 0.5), label_offset=(0, -14))
    c.add_edge(b2_stream, b2_ch, "本轮结束", color="#6d28d9", exit_xy=(1, 0.5), entry_xy=(0, 0.5), label_offset=(0, -14))
    c.add_edge(
        b2_ch,
        b2_end_ok,
        "[正常收完] / 返回JSON",
        color="#047857",
        exit_xy=(0.5, 0),
        entry_xy=(0, 0.5),
        waypoints=[(2067, 1706)],
        label_offset=(0, -14),
    )
    c.add_edge(
        b2_ch,
        b2_end_err,
        "[else：已降级仍失败]\n/ 抛异常转局部熔断",
        color="#dc2626",
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.5),
        waypoints=[(2120, 1769), (2120, 1831)],
        label_offset=(62, 16),
    )
    c.add_edge(
        b2_ch,
        b2_stream,
        "[35s超时或报错 且 未降级] / 自动切换兜底模型 qwen-max 重试",
        color="#b45309",
        exit_xy=(0.5, 1),
        entry_xy=(0.5, 1),
        waypoints=[(2067, 1985), (1678, 1985)],
        label_offset=(0, 16),
    )

    c.add_dashed_divider(2395, 1580, 12, 535, vertical=True, color="#94a3b8")

    # --- 并发子区 B3：FastAPI 常驻服务与传统/二期按需支线 ---
    c.add_text(
        "并发子区 B3｜FastAPI 常驻服务与传统/二期按需支线（main.py · audit_engine.py）",
        2430,
        1580,
        1120,
        26,
        font_size=13.5,
        bold=True,
        color="#1e3a8a",
    )
    b3_init = c.add_initial(2440, 1758, 26)
    b3_srv = c.add_uml_state(
        "HTTP 常驻监听与按需子命令待命",
        "main.py:lifespan() · verify_admin_token() · audit_engine.py",
        [
            "entry / init_db() 建表并挂载全部路由",
            "do / 企微回调 /webhooks/approval：经 wxbiz_msg_crypt 解密验签同步单条审批",
            "do / 管理接口 /audit/*、/holidays、/test/*：强制 X-Admin-Token 403 鉴权",
            "do / 按需子命令：daily / weekly / monthly / vacation-audit / expense-cross（金蝶 F15）",
        ],
        2545,
        1645,
        740,
        248,
        fill="#eff6ff",
        stroke="#1d4ed8",
        title_color="#1e3a8a",
    )
    c.add_edge(b3_init, b3_srv, "/ 服务启动", color="#1d4ed8", exit_xy=(1, 0.5), entry_xy=(0, 0.5), label_offset=(0, -14))
    c.add_edge(
        b3_srv,
        b3_srv,
        "收到回调/管理请求\n/ 验签鉴权并执行",
        color="#1d4ed8",
        exit_xy=(1, 0.3),
        entry_xy=(1, 0.72),
        waypoints=[(3405, 1720), (3405, 1824)],
        label_offset=(46, 0),
    )

    return c


def find_drawio_cli() -> str | None:
    for cand in DRAWIO_CLI_CANDIDATES:
        if cand and Path(cand).exists():
            return cand
    return None


def export_drawio(cli_bin: str, drawio_path: Path) -> tuple[Path, Path]:
    png_path = drawio_path.with_suffix(".png")
    pdf_path = drawio_path.with_suffix(".pdf")
    subprocess.run(
        [cli_bin, "-x", "-f", "png", "--scale", "1.5", "--border", "16", "-o", str(png_path), str(drawio_path)],
        check=True,
    )
    subprocess.run(
        [cli_bin, "-x", "-f", "pdf", "--crop", "--border", "16", "-o", str(pdf_path), str(drawio_path)],
        check=True,
    )
    return png_path, pdf_path


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    lines_map = count_module_lines()
    print(f"Scanned {len(lines_map)} Python modules ({sum(lines_map.values()):,} lines total)")

    arch_canvas = build_software_architecture_diagram(lines_map)
    ARCH_DRAWIO.write_text(arch_canvas.to_xml(), encoding="utf-8")
    print(f"Wrote {ARCH_DRAWIO}")

    uml_canvas = build_uml25_state_machine_diagram()
    UML_DRAWIO.write_text(uml_canvas.to_xml(), encoding="utf-8")
    print(f"Wrote {UML_DRAWIO}")

    cli_bin = find_drawio_cli()
    if not cli_bin:
        print("WARN: Draw.io CLI not found; skipped PNG/PDF export.", file=sys.stderr)
        return 0

    for path in (ARCH_DRAWIO, UML_DRAWIO):
        png_p, pdf_p = export_drawio(cli_bin, path)
        print(f"Exported {png_p.name} ({png_p.stat().st_size:,} bytes) & {pdf_p.name} ({pdf_p.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
