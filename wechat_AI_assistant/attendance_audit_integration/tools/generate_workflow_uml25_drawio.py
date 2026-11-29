"""Generate OMG UML 2.5 Behavioral State Machine Draw.io diagram (v3) for the
Attendance Audit Agentic Workflow.

v3 simplifications confirmed by owner:
- 100% read-only audit workflow: terminates cleanly at Phase 4 standard report
  generation, delivery & archive (no suspended human write-back breakpoint).
- 2 concurrent scheduled daemons (Monday 09:00 previous-week audit + Monthly
  25th 20:00 finance audit; daily refresh merged into each run's Phase 1).
- Explicit 23-rule Python 5-layer calculation vs 18-rule LLM semantic cross-audit.
- Plain everyday Chinese guards (no compressed jargon).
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
STYLE_NOTE = (
    "shape=note;whiteSpace=wrap;html=1;backgroundOutline=1;size=16;"
    "fillColor=#f8fafc;strokeColor=#94a3b8;strokeWidth=1.5;align=left;"
    "verticalAlign=top;spacingLeft=12;spacingRight=12;spacingTop=10;"
    "fontSize=12;fontColor=#334155;"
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
    "baseline": ("#e0f2fe", "#0369a1", "#0c4a6e"),
    "python": ("#eff6ff", "#1d4ed8", "#1e3a8a"),
    "llm": ("#f5f3ff", "#6d28d9", "#4c1d95"),
    "verify": ("#ecfdf5", "#047857", "#065f46"),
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
            id="attendance-agentic-uml25-v3",
            name="考勤智能体工作流状态机 (UML 2.5 · v3只读精简版)",
        )
        model = ET.SubElement(
            diagram,
            "mxGraphModel",
            dx="1600",
            dy="860",
            grid="1",
            gridSize="10",
            guides="1",
            tooltips="1",
            connect="1",
            arrows="1",
            fold="1",
            page="1",
            pageScale="1",
            pageWidth="2540",
            pageHeight="1180",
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
        "<b>企业微信考勤智能体工作流状态机（OMG UML 2.5 标准 · v3 纯只读精简版）</b>",
        40,
        18,
        1320,
        36,
        "text;html=1;strokeColor=none;fillColor=none;align=left;verticalAlign=middle;fontSize=20;fontColor=#0f172a;",
    )
    b.add_vertex(
        "运行主线：先判年份建全年基数 → 每次启动拉齐增量并回刷上期红黄灯 → 23条Python硬算 + 18条大模型研判 + 客观验钞 → 按固定5板块模板出报告完结（100%只读，绝不改企微）",
        40,
        56,
        1540,
        24,
        "text;html=1;strokeColor=none;fillColor=none;align=left;verticalAlign=middle;fontSize=13;fontColor=#475569;",
    )

    # Legend pills (top-right)
    legend_items = [
        ("年度基数底座", 1630, "#e0f2fe", "#0369a1", "#0c4a6e", 130),
        ("Python 确定性底盘", 1775, "#eff6ff", "#1d4ed8", "#1e3a8a", 160),
        ("旗舰大模型研判", 1950, "#f5f3ff", "#6d28d9", "#4c1d95", 145),
        ("Python 客观验钞", 2110, "#ecfdf5", "#047857", "#065f46", 145),
        ("● 起点  ◉ 终点  ◇ 选择", 2270, "#f8fafc", "#64748b", "#334155", 190),
    ]
    for text, lx, fill, stroke, fc, lw in legend_items:
        b.add_vertex(
            text,
            lx,
            26,
            lw,
            34,
            f"rounded=1;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};strokeWidth=1.5;fontSize=12;fontStyle=1;fontColor={fc};",
        )

    # ── Outer Composite State with 2 Orthogonal Regions ──────────────────────
    outer = b.add_composite_state(
        "考勤智能体只读审计系统（上方：主审计状态机执行区  ｜  下方虚线正交区：周一 09:00 周审 与 每月 25 日 20:00 月审并发守护）",
        40,
        96,
        2460,
        1045,
        theme="composite_root",
        start_size=38,
    )

    # ══════════════════════════════════════════════════════════════════════════
    # REGION 1 (Main State Machine): y = 45 .. 780 inside outer
    # ══════════════════════════════════════════════════════════════════════════

    # 0. Initial ●
    init_main = b.add_vertex("", 26, 134, 30, 30, STYLE_INITIAL, parent=outer)

    # 0A. State S0: 年度判定与基数检查
    s0 = b.add_uml_state(
        "阶段 0：年度判定与基数检查（Python）",
        [
            "entry / 判定当前自然年份 YYYY 与本次触发类型（周审/月审/手动）",
            "do / 检查本地库：当年年度基数台账是否已完整建档",
            "exit / 输出年度基数状态（未建档 / 已就绪）",
        ],
        148,
        74,
        302,
        150,
        theme="baseline",
        parent=outer,
    )
    b.add_edge(
        init_main,
        s0,
        "/ 锁定年份与<br/>触发周期",
        parent=outer,
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.5),
        label_offset=(0, -24),
    )

    # 0B. Choice C0: 年度基数是否已建档
    c0 = b.add_vertex("", 510, 131, 36, 36, STYLE_CHOICE, parent=outer)
    b.add_edge(
        s0,
        c0,
        "检查完",
        parent=outer,
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.5),
        label_offset=(0, -16),
    )

    # 0C. State S0_init: 全年基数冷启动全量建档
    s0_init = b.add_uml_state(
        "阶段 0B：全年基数冷启动全量建档（Python）",
        [
            "entry / 加载当年法定假日历、花名册司龄与人事核定期初余额",
            "do / 全量拉取 YYYY-01-01 至今打卡、5类审批、6类汇报与实时余额；接续近12个月异常累计",
            "exit / 固化《YYYY年度考勤基数底座》（年假/调休/请假/近12个月总账）",
        ],
        148,
        306,
        405,
        168,
        theme="baseline",
        parent=outer,
    )
    b.add_edge(
        c0,
        s0_init,
        "[首次启动 或 跨入新年度，基数未建档]",
        style=STYLE_EDGE_LOOP,
        parent=outer,
        exit_xy=(0.5, 1),
        entry_xy=(0.5, 0),
        waypoints=[(528, 268), (350, 268)],
        label_offset=(0, -15),
    )

    # 1. State S1: 全量增量同步、上期回刷与 23 条纯代码硬算
    s1 = b.add_uml_state(
        "阶段 1：增量扩充、上期回刷与 23 条硬算（Python）",
        [
            "entry / 拉齐上次至今全部新打卡/审批/汇报/余额扩充全年基数；回刷上期红黄灯（已补证清零，超5日标红）",
            "do / 按 5 层联动顺序跑完 23 条纯代码规则：定主体与排班→算单日工时→排队扣月4h上限→查流程合规→对账余额",
            "exit / 落盘最新年度基数；冻结本轮不可变事实快照；分离全绿灯与 18 类待研判案卷",
        ],
        662,
        58,
        420,
        204,
        theme="python",
        parent=outer,
    )
    b.add_edge(
        c0,
        s1,
        "[else (本年度<br/>基数已就绪)]",
        style=STYLE_EDGE_GOOD,
        parent=outer,
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.446),
        label_offset=(0, -26),
    )
    b.add_edge(
        s0_init,
        s1,
        "年度基数建档完成 /<br/>接续本轮同步",
        parent=outer,
        exit_xy=(1, 0.5),
        entry_xy=(0.22, 1),
        waypoints=[(754, 390)],
        label_offset=(-30, 24),
    )

    # 2. Choice C1: 是否存在待研判案卷
    c1 = b.add_vertex("", 1146, 142, 36, 36, STYLE_CHOICE, parent=outer)
    b.add_edge(
        s1,
        c1,
        "硬算完",
        parent=outer,
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.5),
        label_offset=(0, -16),
    )

    # 3. Composite State CS2: 智能体案卷研判（单脑 ReAct 循环）
    cs2 = b.add_composite_state(
        "阶段 2：智能体案卷研判（单脑旗舰大模型 · 18 条中文交叉分析）",
        1320,
        58,
        665,
        348,
        theme="composite_llm",
        parent=outer,
        start_size=36,
    )
    b.add_edge(
        c1,
        cs2,
        "[有加班/出差/异常<br/>或晨会待审案卷]<br/>/ 修复次数 = 0",
        parent=outer,
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.293),
        label_offset=(0, -34),
    )

    # Inside CS2
    init_cs2 = b.add_vertex("", 18, 114, 26, 26, STYLE_INITIAL, parent=cs2)
    s2a = b.add_uml_state(
        "旗舰大模型综合研判",
        [
            "entry / 读取冻结案卷快照、审批事由、日报摘要与全年基数背景",
            "do / 审加班5项实质条件、出差4h与待命/滞留、比对日报矛盾、核对晨会并分三灯",
            "exit / 查证步数 +1；输出查档请求或结构化裁决草稿",
        ],
        112,
        52,
        335,
        152,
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

    c2 = b.add_vertex("", 502, 109, 36, 36, STYLE_CHOICE, parent=cs2)
    b.add_edge(
        s2a,
        c2,
        "思考完",
        parent=cs2,
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.5),
        label_offset=(0, -16),
    )

    final_cs2 = b.add_vertex("", 618, 111, 32, 32, STYLE_FINAL, parent=cs2)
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
        112,
        240,
        358,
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
        waypoints=[(520, 286)],
        label_offset=(54, -22),
    )
    b.add_edge(
        s2b,
        s2a,
        "档案返回 /<br/>送回新事实",
        parent=cs2,
        exit_xy=(0, 0.5),
        entry_xy=(0.25, 1),
        waypoints=[(66, 286), (66, 222), (196, 222)],
        label_offset=(-18, 0),
    )

    # 4. State S3: Python 客观验钞复核 (plain Chinese, zero jargon!)
    s3 = b.add_uml_state(
        "阶段 3：Python 客观验钞复核",
        [
            "entry / 对照阶段 1 冻结事实快照逐项检验大模型输出",
            "do / 验 6 项硬红线：单号人名真实、件数 1:1、法定假禁调休、销售不给补助调休、月抵扣不超 4h、待命饭补不超 50 元、物理只读无越权",
            "exit / 输出校验通过结论或精确报错清单",
        ],
        2065,
        82,
        372,
        214,
        theme="verify",
        parent=outer,
    )
    b.add_edge(
        cs2,
        s3,
        "提交研判<br/>草稿",
        parent=outer,
        exit_xy=(1, 0.376),
        entry_xy=(0, 0.5),
        label_offset=(0, -24),
    )

    # 5. Choice C3: 验钞复核判定
    c3 = b.add_vertex("", 2233, 418, 36, 36, STYLE_CHOICE, parent=outer)
    b.add_edge(
        s3,
        c3,
        "复核完成",
        parent=outer,
        exit_xy=(0.5, 1),
        entry_xy=(0.5, 0),
        label_offset=(36, 0),
    )

    # Guarded repair loop C3 -> CS2 (max 2 rounds)
    b.add_edge(
        c3,
        cs2,
        "[发现客观硬错 且 修复次数 < 2] / 保留原事实带精确报错退回定点修复，修复次数 +1",
        style=STYLE_EDGE_LOOP,
        parent=outer,
        exit_xy=(0, 0.5),
        entry_xy=(0.65, 1),
        waypoints=[(1752, 436)],
        label_offset=(-15, 20),
    )

    # 6. State S4: 按标准固定模板生成报告、推送与归档 (Clean Final Stage!)
    s4 = b.add_uml_state(
        "阶段 4：按固定 5 板块标准模板出报告、推送与归档（Python）",
        [
            "entry / 剥离内部代码字段，按帕莫瑞与维恩科仪物理分表并锁定固定列头",
            "do / 渲染可读简报 + 6表 Excel 台账（总览看板 + 带完整原始打卡/审批/日报证据的红黄灯 + 双主体逐人明细 + 管理专项 + 验钞留痕）",
            "exit / 按角色隔离推送（负责人/人事/财务看全量，员工仅看本人提醒）；按年/周/月本地归档",
        ],
        1255,
        575,
        595,
        185,
        theme="python",
        parent=outer,
    )

    # Bypass C1 -> S4 (All green, skip LLM)
    b.add_edge(
        c1,
        s4,
        "[else (全员常规满勤，无待研判案卷)] / 跳过大模型直接套模板汇总",
        style=STYLE_EDGE_GOOD,
        parent=outer,
        exit_xy=(0.5, 1),
        entry_xy=(0.24, 0),
        waypoints=[(1164, 515), (1398, 515)],
        label_offset=(185, -16),
    )

    # C3 -> S4 (Pass)
    b.add_edge(
        c3,
        s4,
        "[全部客观校验通过] / 合并算账与研判结论",
        style=STYLE_EDGE_GOOD,
        parent=outer,
        exit_xy=(0.5, 1),
        entry_xy=(1, 0.30),
        waypoints=[(2251, 631)],
        label_offset=(-90, -16),
    )

    # C3 -> S4 (Circuit breaker escape: >= 2 retries)
    b.add_edge(
        c3,
        s4,
        "[else (修复次数 ≥ 2)] / 熔断：仅未通过项标为转人工直审并附原始证据",
        style=STYLE_EDGE_ESCAPE,
        parent=outer,
        exit_xy=(1, 0.5),
        entry_xy=(1, 0.78),
        waypoints=[(2422, 436), (2422, 719)],
        label_offset=(-155, 18),
    )

    # 7. Single Clean Final State ◉
    final_done = b.add_vertex("", 970, 649, 36, 36, STYLE_FINAL, parent=outer)
    b.add_edge(
        s4,
        final_done,
        "报告推送并归档完结<br/>/ 后续由人工按报告处理",
        style=STYLE_EDGE_GOOD,
        parent=outer,
        exit_xy=(0, 0.5),
        entry_xy=(1, 0.5),
        label_offset=(0, -30),
    )

    # Standard OMG UML 2.5 Comment/Note explaining the Read-Only Boundary & Natural Closed Loop
    b.add_vertex(
        "<b>【UML 说明：只读边界与自然闭环】</b><br/>"
        "1. <b>全程 100% 只读</b>：自动化工作流在阶段 4 输出标准报告后即完结，绝不自动改企微余额、绝不自动批单或扣薪。<br/>"
        "2. <b>人机分工清晰</b>：报告发出后，由员工补单、主管审单、人事核查并在企微后台调整余额、财务按两司分表算薪封账。<br/>"
        "3. <b>下次自动闭环</b>：下周一 09:00 或 25 日 20:00（以及随时手动触发）再跑时，阶段 1 会自动拉取企微最新改动，自动刷新全年基数并给已补证红黄灯消警销号。",
        148,
        575,
        740,
        170,
        STYLE_NOTE,
        parent=outer,
    )

    # ══════════════════════════════════════════════════════════════════════════
    # REGION 2 (Orthogonal Concurrent Scheduler — 2 Clean Daemons): y = 785 .. 1035
    # ══════════════════════════════════════════════════════════════════════════
    b.add_vertex(
        "",
        10,
        782,
        2440,
        10,
        "line;strokeWidth=2;dashed=1;dashPattern=8 6;strokeColor=#64748b;fillColor=none;",
        parent=outer,
    )
    b.add_vertex(
        "<b>正交并发区域：两档定时调度守护器（独立并发运行，到点触发上方主状态机；已合并基数扩充与上期红黄灯回刷，另支持随时手动触发一次）</b>",
        25,
        798,
        1420,
        26,
        "text;html=1;strokeColor=none;fillColor=none;align=left;verticalAlign=middle;fontSize=13;fontColor=#475569;",
        parent=outer,
    )

    # Sub-region 2A: Weekly Monday 09:00 Previous-Week Audit (with baseline expansion & alert refresh)
    init_wk = b.add_vertex("", 48, 916, 28, 28, STYLE_INITIAL, parent=outer)
    s_wk = b.add_uml_state(
        "每周定时守护：周一 09:00 上周全员周审（含增量基数扩充与上期清零回刷）",
        [
            "do / 守候每周一 09:00（遇法定节假日自动顺延至本周首个工作日 09:00，不再周五打扰人）",
            "do / 启动后先拉齐上次至今全部新数据扩充全年基数、回刷上期红黄灯清零状态，再完整审计上一周周一至周日（含周末加班出差）",
            "exit / 派发周审事件启动主状态机（周一上班即推送标准周报与本人异常卡片，留足本周 5 工作日处理）",
        ],
        148,
        842,
        790,
        176,
        theme="python",
        parent=outer,
        start_size=30,
    )
    b.add_edge(
        init_wk,
        s_wk,
        "/ 启动<br/>周审",
        parent=outer,
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.5),
        label_offset=(0, -24),
    )
    b.add_edge(
        s_wk,
        s_wk,
        "at(每周一 09:00)<br/>/ 触发上周周审<br/>并继续守候",
        parent=outer,
        exit_xy=(1, 0.30),
        entry_xy=(1, 0.72),
        waypoints=[(1005, 895), (1005, 969)],
        label_offset=(78, 0),
    )

    # Vertical dashed divider between Weekly & Monthly
    b.add_vertex(
        "",
        1225,
        832,
        10,
        196,
        "line;direction=south;strokeWidth=1.5;dashed=1;dashPattern=6 6;strokeColor=#94a3b8;fillColor=none;",
        parent=outer,
    )

    # Sub-region 2B: Monthly 25th 20:00 Finance Unified Audit
    init_mo = b.add_vertex("", 1268, 916, 28, 28, STYLE_INITIAL, parent=outer)
    s_mo = b.add_uml_state(
        "每月定时守护：25 日 20:00 财务统一月审（双主体标准算薪台账包）",
        [
            "do / 守候每月 25 日 20:00（锁定上月 26 日至本月 25 日计薪周期）",
            "do / 启动后先拉齐截至 25 日全量增量数据、回刷红黄灯状态，并对齐刷新后的全年基数与近 12 个月累计",
            "exit / 派发月审事件启动主状态机（输出帕莫瑞/维恩科仪双主体标准月审包与企微余额差异表，供人事财务线下核对封账）",
        ],
        1368,
        842,
        790,
        176,
        theme="python",
        parent=outer,
        start_size=30,
    )
    b.add_edge(
        init_mo,
        s_mo,
        "/ 启动<br/>月审",
        parent=outer,
        exit_xy=(1, 0.5),
        entry_xy=(0, 0.5),
        label_offset=(0, -24),
    )
    b.add_edge(
        s_mo,
        s_mo,
        "at(每月 25 日 20:00)<br/>/ 触发财务月审<br/>并继续守候",
        parent=outer,
        exit_xy=(1, 0.30),
        entry_xy=(1, 0.72),
        waypoints=[(2225, 895), (2225, 969)],
        label_offset=(82, 0),
    )

    return b.to_xml()


def main() -> None:
    os.makedirs(os.path.dirname(OUT_DRAWIO), exist_ok=True)
    xml_text = build_diagram()
    with open(OUT_DRAWIO, "w", encoding="utf-8") as f:
        f.write(xml_text)
    print(f"Wrote UML 2.5 Draw.io diagram (v3): {OUT_DRAWIO} ({len(xml_text)} bytes)")


if __name__ == "__main__":
    main()
