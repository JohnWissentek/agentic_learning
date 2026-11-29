"""Generate OMG UML 2.5 Behavioral State Machine Draw.io diagram for the
Attendance Audit Agentic Workflow.

Strictly follows `.agents/rules/uml25_state_machine_diagrams.md` and
`.agents/skills/uml25-state-machine-diagram/references/uml25-langgraph-mapping.md`.
"""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from xml.dom import minidom

OUT_DRAWIO = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "docs",
    "diagrams",
    "attendance_agentic_workflow_uml25.drawio",
)

# Standard OMG UML 2.5 mxGraph styles
STYLE_INITIAL = "ellipse;html=1;shape=startState;fillColor=#111827;strokeColor=#111827;"
STYLE_FINAL = "ellipse;html=1;shape=endState;fillColor=#111827;strokeColor=#111827;"
STYLE_CHOICE = (
    "rhombus;whiteSpace=wrap;html=1;fillColor=#fffbeb;strokeColor=#b45309;"
    "strokeWidth=2;fontSize=12;"
)
STYLE_EDGE = (
    "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;"
    "html=1;endArrow=open;endFill=0;endSize=10;strokeWidth=2;strokeColor=#334155;"
    "fontSize=12;fontColor=#0f172a;labelBackgroundColor=#ffffff;"
)
STYLE_EDGE_LOOP = (
    "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;"
    "html=1;endArrow=open;endFill=0;endSize=10;strokeWidth=2;strokeColor=#b45309;"
    "fontSize=12;fontColor=#92400e;labelBackgroundColor=#ffffff;"
)
STYLE_EDGE_GOOD = (
    "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;"
    "html=1;endArrow=open;endFill=0;endSize=10;strokeWidth=2;strokeColor=#047857;"
    "fontSize=12;fontColor=#065f46;labelBackgroundColor=#ffffff;"
)
STYLE_EDGE_ESCAPE = (
    "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;"
    "html=1;endArrow=open;endFill=0;endSize=10;strokeWidth=2;strokeColor=#dc2626;"
    "fontSize=12;fontColor=#991b1b;labelBackgroundColor=#ffffff;"
)

STATE_THEMES = {
    "python": ("#eff6ff", "#1d4ed8", "#1e3a8a"),
    "llm": ("#f5f3ff", "#6d28d9", "#4c1d95"),
    "verify": ("#ecfdf5", "#047857", "#065f46"),
    "human": ("#fffbeb", "#b45309", "#78350f"),
    "composite_llm": ("#faf5ff", "#7c3aed", "#4c1d95"),
    "composite_root": ("#ffffff", "#475569", "#0f172a"),
}


class DrawioBuilder:
    def __init__(self) -> None:
        self._id = 2
        self.root = ET.Element("root")
        ET.SubElement(self.root, "mxCell", id="0")
        ET.SubElement(self.root, "mxCell", id="1", parent="0")

    def next_id(self, prefix: str = "n") -> str:
        val = f"{prefix}_{self._id}"
        self._id += 1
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

    def add_uml_state(
        self,
        title: str,
        body_lines: list[str],
        x: float,
        y: float,
        w: float,
        h: float,
        theme: str = "python",
        parent: str = "1",
        start_size: int = 34,
    ) -> str:
        fill, stroke, font_color = STATE_THEMES[theme]
        outer_style = (
            f"swimlane;fontStyle=1;align=center;verticalAlign=top;"
            f"childLayout=stackLayout;horizontal=1;startSize={start_size};"
            f"horizontalStack=0;resizeParent=1;resizeLast=1;collapsible=0;"
            f"marginBottom=0;rounded=1;arcSize=10;fillColor={fill};"
            f"strokeColor={stroke};strokeWidth=2;fontSize=14;fontColor={font_color};"
        )
        sid = self.add_vertex(title, x, y, w, h, outer_style, parent=parent)
        body_html = "<br/>".join(body_lines)
        inner_style = (
            "text;strokeColor=none;fillColor=none;align=left;verticalAlign=top;"
            "spacingLeft=10;spacingRight=10;spacingTop=6;overflow=hidden;rotatable=0;"
            "points=[[0,0.5],[1,0.5]];portConstraint=eastwest;whiteSpace=wrap;"
            "html=1;fontSize=12;fontColor=#1e293b;"
        )
        self.add_vertex(
            body_html, 0, start_size, w, h - start_size, inner_style, parent=sid
        )
        return sid

    def add_composite_state(
        self,
        title: str,
        x: float,
        y: float,
        w: float,
        h: float,
        theme: str = "composite_llm",
        parent: str = "1",
        start_size: int = 36,
    ) -> str:
        fill, stroke, font_color = STATE_THEMES[theme]
        style = (
            f"swimlane;startSize={start_size};rounded=1;arcSize=4;"
            f"fillColor={fill};strokeColor={stroke};strokeWidth=2;"
            f"fontSize=14;fontStyle=1;fontColor={font_color};collapsible=0;"
        )
        return self.add_vertex(title, x, y, w, h, style, parent=parent)

    def add_edge(
        self,
        source: str,
        target: str,
        label: str = "",
        style: str = STYLE_EDGE,
        parent: str = "1",
        waypoints: list[tuple[float, float]] | None = None,
        exit_xy: tuple[float, float] | None = None,
        entry_xy: tuple[float, float] | None = None,
        label_offset: tuple[float, float] | None = None,
    ) -> str:
        cid = self.next_id("e")
        eff_style = style
        if exit_xy:
            eff_style += f"exitX={exit_xy[0]};exitY={exit_xy[1]};exitDx=0;exitDy=0;"
        if entry_xy:
            eff_style += f"entryX={entry_xy[0]};entryY={entry_xy[1]};entryDx=0;entryDy=0;"
        cell = ET.SubElement(
            self.root,
            "mxCell",
            id=cid,
            value=label,
            style=eff_style,
            edge="1",
            parent=parent,
            source=source,
            target=target,
        )
        geom = ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})
        if label_offset:
            ET.SubElement(
                geom,
                "mxPoint",
                x=str(label_offset[0]),
                y=str(label_offset[1]),
                **{"as": "offset"},
            )
        if waypoints:
            arr = ET.SubElement(geom, "Array", **{"as": "points"})
            for px, py in waypoints:
                ET.SubElement(arr, "mxPoint", x=str(px), y=str(py))
        return cid

    def to_xml(self) -> str:
        mxfile = ET.Element(
            "mxfile",
            host="app.diagrams.net",
            agent="Antigravity-UML25-Generator",
            version="24.7.0",
        )
        diagram = ET.SubElement(
            mxfile,
            "diagram",
            id="attendance-agentic-uml25",
            name="考勤智能体工作流状态机 (UML 2.5)",
        )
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
            pageWidth="2280",
            pageHeight="1320",
            math="0",
            shadow="0",
            background="#ffffff",
        )
        model.append(self.root)
        rough = ET.tostring(mxfile, encoding="utf-8")
        return minidom.parseString(rough).toprettyxml(indent="  ", encoding="utf-8").decode(
            "utf-8"
        )


def build_diagram() -> str:
    b = DrawioBuilder()

    # ── Header Title & Legend ────────────────────────────────────────────────
    b.add_vertex(
        "<b>企业微信考勤智能体工作流状态机（OMG UML 2.5 行为状态机标准）</b>",
        40,
        20,
        1180,
        36,
        "text;html=1;strokeColor=none;fillColor=none;align=left;verticalAlign=middle;fontSize=20;fontColor=#0f172a;",
    )
    b.add_vertex(
        "分工原则：常规满勤由 Python 纯代码放行 · 疑难案卷由单脑大模型动态查证（≤4步）· 后置 Python 客观验钞复核（返工≤2轮+熔断）· 企微余额经确认后安全写回",
        40,
        58,
        1340,
        24,
        "text;html=1;strokeColor=none;fillColor=none;align=left;verticalAlign=middle;fontSize=13;fontColor=#475569;",
    )

    # Legend pills (top-right)
    legend_items = [
        ("Python 确定性底盘", 1420, "#eff6ff", "#1d4ed8", "#1e3a8a"),
        ("旗舰大模型研判", 1605, "#f5f3ff", "#6d28d9", "#4c1d95"),
        ("Python 客观验钞", 1770, "#ecfdf5", "#047857", "#065f46"),
        ("人类确认断点", 1935, "#fffbeb", "#b45309", "#78350f"),
        ("● 起点  ◉ 终点  ◇ 选择", 2080, "#f8fafc", "#64748b", "#334155"),
    ]
    widths = [170, 150, 150, 130, 160]
    for (text, lx, fill, stroke, fc), lw in zip(legend_items, widths):
        b.add_vertex(
            text,
            lx,
            28,
            lw,
            34,
            f"rounded=1;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};strokeWidth=1.5;fontSize=12;fontStyle=1;fontColor={fc};",
        )

    # ── Outer Composite State with 2 Orthogonal Regions ──────────────────────
    outer = b.add_composite_state(
        "考勤智能体审计系统（含主审计执行区 与 正交并发定时调度区）",
        40,
        100,
        2200,
        1180,
        theme="composite_root",
        start_size=38,
    )

    # ── REGION 1 (Main State Machine): y = 40 .. 945 inside outer ────────────
    # 1. Initial ●
    init_main = b.add_vertex("", 38, 195, 32, 32, STYLE_INITIAL, parent=outer)

    # 2. State S1: 数据同步与纯代码硬算
    s1 = b.add_uml_state(
        "阶段 1：数据同步与纯代码硬算（Python）",
        [
            "entry / 拉取企微打卡、5类审批(含新字段)、6类汇报、实时余额与花名册",
            "do / 精确计算有效工时、4h抵扣上限、2次补办、审批流合规性与余额台账",
            "exit / 冻结本轮不可变事实快照；分离全绿灯项与待研判案卷袋",
        ],
        200,
        120,
        385,
        180,
        theme="python",
        parent=outer,
    )
    b.add_edge(
        init_main,
        s1,
        "/ 锁定周期与<br/>触发类型",
        parent=outer,
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.5),
        label_offset=(0, -24),
    )

    # 3. Choice C1: 是否存在待研判案卷
    c1 = b.add_vertex("", 660, 192, 36, 36, STYLE_CHOICE, parent=outer)
    b.add_edge(
        s1,
        c1,
        "算账完成",
        parent=outer,
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.5),
        label_offset=(0, -16),
    )

    # 4. Composite State CS2: 智能体案卷研判（单脑 ReAct 循环）
    cs2 = b.add_composite_state(
        "阶段 2：智能体案卷研判（单脑旗舰大模型 · ReAct 动态查证循环）",
        890,
        80,
        740,
        350,
        theme="composite_llm",
        parent=outer,
        start_size=36,
    )
    b.add_edge(
        c1,
        cs2,
        "[有加班/出差/异常或<br/>晨会待审案卷]<br/>/ 修复次数 = 0",
        parent=outer,
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.371),
        label_offset=(0, -34),
    )

    # Inside CS2
    init_cs2 = b.add_vertex("", 24, 118, 26, 26, STYLE_INITIAL, parent=cs2)
    s2a = b.add_uml_state(
        "旗舰大模型综合研判",
        [
            "entry / 读取冻结案卷快照、审批事由与日报摘要",
            "do / 审加班必要性与现场条件、比对日报矛盾、核对晨会名单并分三灯",
            "exit / 查证步数 +1；输出查档请求或结构化裁决草稿",
        ],
        128,
        55,
        352,
        150,
        theme="llm",
        parent=cs2,
    )
    b.add_edge(
        init_cs2,
        s2a,
        "/ 装入短编号",
        parent=cs2,
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.5),
        label_offset=(0, -16),
    )

    c2 = b.add_vertex("", 545, 112, 36, 36, STYLE_CHOICE, parent=cs2)
    b.add_edge(
        s2a,
        c2,
        "思考完",
        parent=cs2,
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.5),
        label_offset=(0, -16),
    )

    final_cs2 = b.add_vertex("", 682, 114, 32, 32, STYLE_FINAL, parent=cs2)
    b.add_edge(
        c2,
        final_cs2,
        "[无需查档 或<br/>else: 步数 ≥ 4]<br/>/ 交出草稿",
        parent=cs2,
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.5),
        label_offset=(0, -34),
    )

    s2b = b.add_uml_state(
        "按需调阅只读档案（Python 工具车间）",
        [
            "do / 只读查库：完整日报、关联审批、前后打卡轨迹或晨会原文",
            "exit / 将真实原文贴回共享白板（物理无写权限）",
        ],
        128,
        242,
        385,
        92,
        theme="python",
        parent=cs2,
    )
    b.add_edge(
        c2,
        s2b,
        "[请求查原文 且<br/>查证步数 < 4]",
        style=STYLE_EDGE_LOOP,
        parent=cs2,
        exit_xy=(0.5, 1),
        entry_xy=(1, 0.5),
        waypoints=[(563, 288)],
        label_offset=(54, -22),
    )
    b.add_edge(
        s2b,
        s2a,
        "档案返回 /<br/>送回新事实",
        parent=cs2,
        exit_xy=(0, 0.5),
        entry_xy=(0.25, 1),
        waypoints=[(78, 288), (78, 224), (216, 224)],
        label_offset=(-18, 0),
    )

    # 5. State S3: Python 客观验钞复核
    s3 = b.add_uml_state(
        "阶段 3：Python 客观验钞复核",
        [
            "entry / 对照阶段 1 冻结事实快照逐项检验大模型输出",
            "do / 验 6 项硬事实：单号存在、件数 1:1、法定假禁调休、销售排除、4h/50元死线、无越权",
            "exit / 输出校验通过结论或精确报错清单",
        ],
        1735,
        120,
        420,
        190,
        theme="verify",
        parent=outer,
    )
    b.add_edge(
        cs2,
        s3,
        "提交研判<br/>草稿",
        parent=outer,
        exit_xy=(1, 0.386),
        entry_xy=(0, 0.5),
        label_offset=(0, -24),
    )

    # 6. Choice C3: 验钞复核判定
    c3 = b.add_vertex("", 1927, 425, 36, 36, STYLE_CHOICE, parent=outer)
    b.add_edge(
        s3,
        c3,
        "复核完成",
        parent=outer,
        exit_xy=(0.5, 1),
        entry_xy=(0.5, 0),
        label_offset=(36, 0),
    )

    # Guarded repair loop C3 -> CS2
    b.add_edge(
        c3,
        cs2,
        "[发现客观硬错 且 修复次数 < 2] / 保留原事实带精确报错退回定点修复，修复次数 +1",
        style=STYLE_EDGE_LOOP,
        parent=outer,
        exit_xy=(0, 0.5),
        entry_xy=(0.65, 1),
        waypoints=[(1371, 443)],
        label_offset=(0, 22),
    )

    # 7. State S4: 报表渲染与分渠道推送
    s4 = b.add_uml_state(
        "阶段 4：报表渲染与分渠道推送（Python）",
        [
            "entry / 剥离内部代码字段，按帕莫瑞与维恩科仪分主体排版",
            "do / 生成大白话周报、25日财务审计包、员工黄灯补证提醒与余额草稿",
            "exit / 归档完整审计轨迹日志",
        ],
        1240,
        595,
        420,
        170,
        theme="python",
        parent=outer,
    )

    # Bypass from C1 -> S4 (all green, skip LLM)
    b.add_edge(
        c1,
        s4,
        "[else (全员常规满勤)] / 跳过大模型直接汇总",
        style=STYLE_EDGE_GOOD,
        parent=outer,
        exit_xy=(0.5, 1),
        entry_xy=(0.25, 0),
        waypoints=[(678, 520), (1345, 520)],
        label_offset=(0, -16),
    )

    # C3 -> S4 (Pass)
    b.add_edge(
        c3,
        s4,
        "[全部客观校验通过] / 合并算账与研判结论",
        style=STYLE_EDGE_GOOD,
        parent=outer,
        exit_xy=(0.5, 1),
        entry_xy=(1, 0.3),
        waypoints=[(1945, 646)],
        label_offset=(-25, -16),
    )

    # C3 -> S4 (Circuit breaker escape: >= 2 retries)
    b.add_edge(
        c3,
        s4,
        "[else (修复次数 ≥ 2)]<br/>/ 熔断：仅未通过项<br/>标为转人工直审",
        style=STYLE_EDGE_ESCAPE,
        parent=outer,
        exit_xy=(1, 0.5),
        entry_xy=(1, 0.78),
        waypoints=[(2100, 443), (2100, 728)],
        label_offset=(-58, 12),
    )

    # 8. Choice C4: 是否涉及写回企微余额或月度封账
    c4 = b.add_vertex("", 1090, 662, 36, 36, STYLE_CHOICE, parent=outer)
    b.add_edge(
        s4,
        c4,
        "报告生成",
        parent=outer,
        exit_xy=(0, 0.5),
        entry_xy=(1, 0.5),
        label_offset=(0, -16),
    )

    # Final State ◉ for non-write-back / rejected path
    final_notify = b.add_vertex("", 1091, 875, 34, 34, STYLE_FINAL, parent=outer)
    b.add_edge(
        c4,
        final_notify,
        "[仅周五晚提醒且不改余额]<br/>/ 发送异常提醒与周报",
        parent=outer,
        exit_xy=(0.5, 1),
        entry_xy=(0.5, 0),
    )

    # 9. Wait State S5: 等待负责人/人事确认
    s5 = b.add_uml_state(
        "等待负责人 / 人事确认（人工断点）",
        [
            "entry / 推送待确认余额变动对比表与 25 日月审汇总",
            "do / 挂起等待人工核对并下达确认指令（绝不静默改数）",
        ],
        635,
        610,
        330,
        140,
        theme="human",
        parent=outer,
    )
    b.add_edge(
        c4,
        s5,
        "[else (需写回余额或<br/>25日封账)] / 推待确认表",
        parent=outer,
        exit_xy=(0, 0.5),
        entry_xy=(1, 0.5),
        label_offset=(0, -30),
    )

    # Reject / revise escape from S5 -> final_notify
    b.add_edge(
        s5,
        final_notify,
        "收到驳回或修改意见 / 保留台账草稿等待重审",
        style=STYLE_EDGE_ESCAPE,
        parent=outer,
        exit_xy=(0.5, 1),
        entry_xy=(0, 0.5),
        waypoints=[(800, 892)],
    )

    # 10. State S6: 确定性安全写回与月度封账
    s6 = b.add_uml_state(
        "阶段 5：确定性安全写回与封账（Python）",
        [
            "entry / 先读企微现网最新余额并校验期间无并发请假",
            "do / 调用 setoneuserquota 批量写回并附审计流水号；写封账锁",
            "exit / 立即回读企微余额复核一致，通知财务与人事归档",
        ],
        130,
        595,
        375,
        170,
        theme="python",
        parent=outer,
    )
    b.add_edge(
        s5,
        s6,
        "收到确认指令<br/>[身份与清单核验通过]",
        style=STYLE_EDGE_GOOD,
        parent=outer,
        exit_xy=(0, 0.5),
        entry_xy=(1, 0.5),
        label_offset=(0, -28),
    )

    # 11. Final State ◉ for completed write-back
    final_done = b.add_vertex("", 40, 663, 34, 34, STYLE_FINAL, parent=outer)
    b.add_edge(
        s6,
        final_done,
        "/ 归档完结",
        parent=outer,
        exit_xy=(0, 0.5),
        entry_xy=(1, 0.5),
        label_offset=(0, -20),
    )

    # ── ORTHOGONAL REGION DIVIDER (UML 2.5 Dashed Horizontal Line) ───────────
    b.add_vertex(
        "",
        10,
        960,
        2180,
        10,
        "line;strokeWidth=2;dashed=1;dashPattern=8 6;strokeColor=#64748b;fillColor=none;",
        parent=outer,
    )
    b.add_vertex(
        "<b>正交并发区域：定时调度守护器（独立并发运行，到点自动触发上方主状态机）</b>",
        25,
        976,
        900,
        26,
        "text;html=1;strokeColor=none;fillColor=none;align=left;verticalAlign=middle;fontSize=13;fontColor=#475569;",
        parent=outer,
    )

    # Left Orthogonal Sub-flow: Weekly Friday 19:00
    init_wk = b.add_vertex("", 55, 1055, 28, 28, STYLE_INITIAL, parent=outer)
    s_wk = b.add_uml_state(
        "每周定时守护：周五晚全员周审",
        [
            "do / 等待周五 19:00 触发（核对本周一至周五打卡、审批合规与日报对齐）",
            "exit / 派发周审事件启动主状态机（黄/红灯推本人与主管，5 工作日内清零）",
        ],
        155,
        1015,
        540,
        112,
        theme="python",
        parent=outer,
        start_size=30,
    )
    b.add_edge(
        init_wk,
        s_wk,
        "/ 启动<br/>周调度",
        parent=outer,
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.5),
        label_offset=(0, -24),
    )
    b.add_edge(
        s_wk,
        s_wk,
        "at(每周五 19:00)<br/>/ 触发一轮周审并继续守候",
        parent=outer,
        exit_xy=(1, 0.32),
        entry_xy=(1, 0.76),
        waypoints=[(755, 1051), (755, 1100)],
        label_offset=(100, 0),
    )

    # Vertical dashed separator between weekly and monthly orthogonal sub-regions
    b.add_vertex(
        "",
        1095,
        975,
        10,
        190,
        "line;direction=south;strokeWidth=1.5;dashed=1;dashPattern=6 6;strokeColor=#94a3b8;fillColor=none;",
        parent=outer,
    )

    # Right Orthogonal Sub-flow: Monthly 25th 20:00
    init_mo = b.add_vertex("", 1140, 1055, 28, 28, STYLE_INITIAL, parent=outer)
    s_mo = b.add_uml_state(
        "每月定时守护：25 日财务统一月审与封账",
        [
            "do / 等待每月 25 日 20:00 触发（锁定上月 26 日至本月 25 日计薪周期）",
            "exit / 派发月审事件启动主状态机（出帕莫瑞/维恩科仪双表 + 余额写回确认）",
        ],
        1240,
        1015,
        560,
        112,
        theme="python",
        parent=outer,
        start_size=30,
    )
    b.add_edge(
        init_mo,
        s_mo,
        "/ 启动<br/>月调度",
        parent=outer,
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.5),
        label_offset=(0, -24),
    )
    b.add_edge(
        s_mo,
        s_mo,
        "at(每月 25 日 20:00)<br/>/ 触发一轮月审并继续守候",
        parent=outer,
        exit_xy=(1, 0.32),
        entry_xy=(1, 0.76),
        waypoints=[(1860, 1051), (1860, 1100)],
        label_offset=(100, 0),
    )

    return b.to_xml()


def main() -> None:
    os.makedirs(os.path.dirname(OUT_DRAWIO), exist_ok=True)
    xml_text = build_diagram()
    with open(OUT_DRAWIO, "w", encoding="utf-8") as f:
        f.write(xml_text)
    print(f"Wrote UML 2.5 Draw.io diagram: {OUT_DRAWIO} ({len(xml_text)} bytes)")


if __name__ == "__main__":
    main()
