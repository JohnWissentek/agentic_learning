"""Generate the strict OMG UML 2.5 Behavioral State Machine Diagram (.drawio) for wechat_AI_assistant v3.0.

Architecture: v3.0 Single-Brain Flagship Agent ("Model-First" Plan A)
- 3 clean core LangGraph nodes: context_intake -> flagship_brain (bounded <=2 objective guard loop) -> action_executor -> END
- 0 fast-router LLM calls, 0 second critic LLM calls
- 4 Minimal Deterministic Safety Chassis Pillars + 3 Objective Guardrails + Calendar Anchor Table + 0-LLM Emergency Buttons
- Strictly conforms to OMG UML 2.5 Behavioral State Machine Diagram notation:
  - Initial Pseudostate: solid black circle (`shape=startState`) — no incoming edge, unguarded outgoing edge.
  - Final State: bullseye double circle (`shape=endState`) — zero outgoing edges.
  - Simple / Composite States: rounded rectangles with `entry /`, `do /`, `exit /` compartments.
  - Choice Pseudostate: small hollow diamond (`rhombus`) with mutually exclusive `[guard]` branches + explicit `[else]`.
  - Transitions: solid orthogonal arrows with open arrowheads and `trigger [guard] / effect` syntax.
  - Bounded loop proof: `[触犯客观硬底线 且 自纠次数 < 2] / 自纠次数+1` and `[else：通过 或 自纠次数 >= 2]`.
  - Orthogonal Regions: dashed dividers separating concurrent background monitors from the main turn flow.
  - Plain business Chinese throughout (no raw code identifiers or programmer jargon).

Run:  uv run python scripts/gen_workflow_drawio.py
Then: "/Applications/draw.io.app/Contents/MacOS/draw.io" -x -f png -o docs/04-AI分拣工作流全景图_A0.png docs/04-AI分拣工作流全景图_A0.drawio
"""

from __future__ import annotations

import html
from pathlib import Path

OUT_PATH = Path(__file__).resolve().parents[1] / "docs" / "04-AI分拣工作流全景图_A0.drawio"
SRC_DIAG_DIR = Path(__file__).resolve().parents[1] / "src" / "architecture_diagrams"
SRC_DRAWIO_PATH = SRC_DIAG_DIR / "wechat_AI_assistant_UML25_软件架构状态机图.drawio"
SRC_HTML_PATH = SRC_DIAG_DIR / "_render_uml25.html"
SRC_PDF_PATH = SRC_DIAG_DIR / "wechat_AI_assistant_UML25_软件架构状态机图.pdf"
PAGE_W, PAGE_H = 4480, 2240

# --- Strict OMG UML 2.5 mxGraph styles ---
S_TITLE = "text;html=1;strokeColor=none;fillColor=none;align=left;verticalAlign=middle;fontSize=28;fontStyle=1;fontColor=#0f172a;"
S_SUBTITLE = "text;html=1;strokeColor=none;fillColor=none;align=left;verticalAlign=middle;fontSize=15;fontColor=#475569;"

S_INITIAL = "ellipse;html=1;shape=startState;fillColor=#0f172a;strokeColor=#0f172a;"
S_FINAL = "ellipse;html=1;shape=endState;fillColor=#0f172a;strokeColor=#0f172a;"
S_CHOICE = "rhombus;whiteSpace=wrap;html=1;fillColor=#fffbeb;strokeColor=#b45309;strokeWidth=2.5;"

S_COMPOSITE_MAIN = (
    "swimlane;startSize=40;rounded=1;arcSize=3;fillColor=#ffffff;strokeColor=#334155;"
    "strokeWidth=2.5;fontSize=17;fontStyle=1;fontColor=#0f172a;align=left;spacingLeft=16;"
)
S_COMPOSITE_TURN = (
    "swimlane;startSize=38;rounded=1;arcSize=3;fillColor=#f8fafc;strokeColor=#2563eb;"
    "strokeWidth=2.2;fontSize=16;fontStyle=1;fontColor=#1e3a8a;align=left;spacingLeft=14;"
)
S_COMPOSITE_BRAIN = (
    "swimlane;startSize=34;rounded=1;arcSize=4;fillColor=#faf5ff;strokeColor=#7c3aed;"
    "strokeWidth=2.2;fontSize=15;fontStyle=1;fontColor=#5b21b6;align=left;spacingLeft=12;"
)
S_COMPOSITE_EXEC = (
    "swimlane;startSize=34;rounded=1;arcSize=4;fillColor=#fff7ed;strokeColor=#c2410c;"
    "strokeWidth=2.2;fontSize=15;fontStyle=1;fontColor=#9a3412;align=left;spacingLeft=12;"
)

S_ORTHO_H = "line;strokeWidth=2;dashed=1;dashPattern=8 6;strokeColor=#64748b;fillColor=none;html=1;"
S_ORTHO_V = "line;strokeWidth=2;dashed=1;dashPattern=8 6;strokeColor=#94a3b8;fillColor=none;html=1;direction=south;"
S_REGION_LBL = "text;html=1;strokeColor=none;fillColor=none;align=left;verticalAlign=middle;fontSize=15;fontStyle=1;fontColor=#334155;"
S_STAGE_TAG = "text;html=1;strokeColor=none;fillColor=none;align=left;verticalAlign=middle;fontSize=14;fontStyle=1;fontColor=#475569;"

S_UML_NOTE = (
    "shape=note;whiteSpace=wrap;html=1;backgroundOutline=1;size=16;"
    "fillColor=#fefce8;strokeColor=#ca8a04;strokeWidth=1.5;"
    "fontSize=13;align=left;verticalAlign=top;spacingTop=8;spacingLeft=12;spacingRight=14;fontColor=#422006;"
)

PALETTES = {
    "idle": ("#f1f5f9", "#475569", "#0f172a"),
    "code": ("#eff6ff", "#1d4ed8", "#1e3a8a"),
    "llm": ("#f5f3ff", "#6d28d9", "#4c1d95"),
    "commit": ("#fff7ed", "#c2410c", "#7c2d12"),
    "bg": ("#ecfdf5", "#047857", "#064e3b"),
}

C_MAIN = "#1e40af"
C_BRAIN = "#6d28d9"
C_COMMIT = "#c2410c"
C_LOOP = "#b91c1c"
C_RET = "#475569"
C_BG = "#047857"

cells: list[str] = []
geom_map: dict[str, tuple[int, int, int, int]] = {}
html_divs: list[str] = []
svg_els: list[str] = []


def _parse_style_dict(style: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in style.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _esc(val: str) -> str:
    return html.escape(val, quote=True)


def add_raw(xml_snippet: str) -> None:
    cells.append(xml_snippet)


def add_text(cid: str, x: int, y: int, w: int, h: int, value: str, style: str) -> None:
    geom_map[cid] = (x, y, w, h)
    lines = "<br/>".join(html.escape(line) for line in value.splitlines())
    add_raw(
        f'<mxCell id="{cid}" value="{_esc(lines)}" style="{style}" vertex="1" parent="1">'
        f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>'
    )
    sd = _parse_style_dict(style)
    fs = sd.get("fontSize", "14")
    fc = sd.get("fontColor", "#0f172a")
    fw = "700" if sd.get("fontStyle") == "1" else "400"
    html_divs.append(
        f'<div style="position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px;'
        f'display:flex;align-items:center;font-size:{fs}px;font-weight:{fw};color:{fc};line-height:1.35;">'
        f'<div>{lines}</div></div>'
    )


def add_container(cid: str, x: int, y: int, w: int, h: int, title: str, style: str) -> None:
    geom_map[cid] = (x, y, w, h)
    add_raw(
        f'<mxCell id="{cid}" value="{_esc(title)}" style="{style}" vertex="1" parent="1">'
        f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>'
    )
    sd = _parse_style_dict(style)
    fill = sd.get("fillColor", "#ffffff")
    stroke = sd.get("strokeColor", "#334155")
    sw = sd.get("strokeWidth", "2")
    fs = sd.get("fontSize", "16")
    fc = sd.get("fontColor", "#0f172a")
    hh = int(sd.get("startSize", "36"))
    html_divs.append(
        f'<div style="position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px;'
        f'background:{fill};border:{sw}px solid {stroke};border-radius:12px;box-sizing:border-box;">'
        f'<div style="height:{hh}px;line-height:{hh}px;padding-left:14px;font-size:{fs}px;font-weight:700;'
        f'color:{fc};border-bottom:{sw}px solid {stroke};">{html.escape(title)}</div></div>'
    )


def add_state(
    cid: str,
    x: int,
    y: int,
    w: int,
    h: int,
    name: str,
    compartments: list[str],
    kind: str = "code",
) -> None:
    geom_map[cid] = (x, y, w, h)
    fill, stroke, title_color = PALETTES[kind]
    title_html = f"<b>{html.escape(name)}</b>"
    body_html = "<br/>".join(html.escape(line) for line in compartments)
    inner = (
        f'<div style="text-align:center;font-size:15px;color:{title_color};padding:6px 10px 6px 10px;'
        f'border-bottom:1.5px solid {stroke};">{title_html}</div>'
        f'<div style="text-align:left;font-size:13px;color:#1e293b;padding:8px 12px 8px 12px;line-height:1.48;">'
        f'{body_html}</div>'
    )
    style = (
        f"rounded=1;arcSize=10;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};"
        "strokeWidth=2;verticalAlign=top;spacing=0;"
    )
    add_raw(
        f'<mxCell id="{cid}" value="{_esc(inner)}" style="{style}" vertex="1" parent="1">'
        f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>'
    )
    html_divs.append(
        f'<div style="position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px;'
        f'background:{fill};border:2px solid {stroke};border-radius:12px;box-sizing:border-box;overflow:hidden;">'
        f'{inner}</div>'
    )


def add_initial(cid: str, x: int, y: int, size: int = 30) -> None:
    geom_map[cid] = (x, y, size, size)
    add_raw(
        f'<mxCell id="{cid}" value="" style="{S_INITIAL}" vertex="1" parent="1">'
        f'<mxGeometry x="{x}" y="{y}" width="{size}" height="{size}" as="geometry"/></mxCell>'
    )
    cx, cy, r = x + size / 2.0, y + size / 2.0, size / 2.0
    svg_els.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#0f172a"/>')


def add_final(cid: str, x: int, y: int, size: int = 34) -> None:
    geom_map[cid] = (x, y, size, size)
    add_raw(
        f'<mxCell id="{cid}" value="" style="{S_FINAL}" vertex="1" parent="1">'
        f'<mxGeometry x="{x}" y="{y}" width="{size}" height="{size}" as="geometry"/></mxCell>'
    )
    cx, cy, r = x + size / 2.0, y + size / 2.0, size / 2.0
    svg_els.append(f'<circle cx="{cx}" cy="{cy}" r="{r - 1.5}" fill="#ffffff" stroke="#0f172a" stroke-width="2.5"/>')
    svg_els.append(f'<circle cx="{cx}" cy="{cy}" r="{r * 0.55}" fill="#0f172a"/>')


def add_choice(cid: str, x: int, y: int, size: int = 44) -> None:
    geom_map[cid] = (x, y, size, size)
    add_raw(
        f'<mxCell id="{cid}" value="" style="{S_CHOICE}" vertex="1" parent="1">'
        f'<mxGeometry x="{x}" y="{y}" width="{size}" height="{size}" as="geometry"/></mxCell>'
    )
    cx, cy, h = x + size / 2.0, y + size / 2.0, size / 2.0
    pts = f"{cx},{cy - h} {cx + h},{cy} {cx},{cy + h} {cx - h},{cy}"
    svg_els.append(f'<polygon points="{pts}" fill="#fffbeb" stroke="#b45309" stroke-width="2.5"/>')


def add_note(cid: str, x: int, y: int, w: int, h: int, title: str, lines: list[str]) -> None:
    geom_map[cid] = (x, y, w, h)
    body = f"<b>{html.escape(title)}</b><br/>" + "<br/>".join(html.escape(l) for l in lines)
    add_raw(
        f'<mxCell id="{cid}" value="{_esc(body)}" style="{S_UML_NOTE}" vertex="1" parent="1">'
        f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>'
    )
    html_divs.append(
        f'<div style="position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px;'
        f'background:#fefce8;border:1.5px solid #ca8a04;border-radius:6px;padding:8px 12px;'
        f'font-size:13px;color:#422006;line-height:1.42;box-sizing:border-box;">{body}</div>'
    )


def add_line(cid: str, x: int, y: int, w: int, h: int, style: str) -> None:
    geom_map[cid] = (x, y, w, h)
    add_raw(
        f'<mxCell id="{cid}" value="" style="{style}" vertex="1" parent="1">'
        f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>'
    )
    sd = _parse_style_dict(style)
    sc = sd.get("strokeColor", "#64748b")
    if sd.get("direction") == "south":
        svg_els.append(
            f'<line x1="{x + w / 2.0}" y1="{y}" x2="{x + w / 2.0}" y2="{y + h}" '
            f'stroke="{sc}" stroke-width="2" stroke-dasharray="8 6"/>'
        )
    else:
        svg_els.append(
            f'<line x1="{x}" y1="{y + h / 2.0}" x2="{x + w}" y2="{y + h / 2.0}" '
            f'stroke="{sc}" stroke-width="2" stroke-dasharray="8 6"/>'
        )


def add_transition(
    eid: str,
    src: str,
    dst: str,
    label: str,
    color: str,
    *,
    exit_xy: tuple[float, float],
    entry_xy: tuple[float, float],
    points: list[tuple[int, int]] | None = None,
    width: float = 2.2,
    label_pos: float = 0.0,
    label_offset_y: int = -14,
) -> None:
    style = (
        "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;html=1;"
        "endArrow=open;endFill=0;endSize=10;"
        f"exitX={exit_xy[0]};exitY={exit_xy[1]};exitDx=0;exitDy=0;"
        f"entryX={entry_xy[0]};entryY={entry_xy[1]};entryDx=0;entryDy=0;"
        f"strokeColor={color};strokeWidth={width};"
        f"fontSize=13;fontStyle=1;fontColor={color};labelBackgroundColor=#ffffff;"
    )
    pts = ""
    if points:
        pts = '<Array as="points">' + "".join(f'<mxPoint x="{px}" y="{py}"/>' for px, py in points) + "</Array>"
    geo_attr = 'relative="1" as="geometry"'
    offset_xml = ""
    if label:
        geo_attr = f'x="{label_pos}" y="{label_offset_y}" relative="1" as="geometry"'
        offset_xml = '<mxPoint as="offset"/>'
    add_raw(
        f'<mxCell id="{eid}" value="{_esc(label)}" style="{style}" edge="1" parent="1" source="{src}" target="{dst}">'
        f"<mxGeometry {geo_attr}>{pts}{offset_xml}</mxGeometry></mxCell>"
    )

    sx, sy, sw, sh = geom_map[src]
    dx, dy, dw, dh = geom_map[dst]
    p_start = (sx + sw * exit_xy[0], sy + sh * exit_xy[1])
    p_end = (dx + dw * entry_xy[0], dy + dh * entry_xy[1])
    poly: list[tuple[float, float]] = [p_start]
    if points:
        for px, py in points:
            prev_x, prev_y = poly[-1]
            if abs(px - prev_x) > 1 and abs(py - prev_y) > 1:
                poly.append((px, prev_y))
            poly.append((float(px), float(py)))
        last_x, last_y = poly[-1]
        if abs(p_end[0] - last_x) > 1 and abs(p_end[1] - last_y) > 1:
            if entry_xy[0] in (0, 1):
                poly.append((last_x, p_end[1]))
            else:
                poly.append((p_end[0], last_y))
    else:
        if abs(p_end[0] - p_start[0]) > 1 and abs(p_end[1] - p_start[1]) > 1:
            mid_x = (p_start[0] + p_end[0]) / 2.0
            poly.append((mid_x, p_start[1]))
            poly.append((mid_x, p_end[1]))
    poly.append(p_end)

    pts_str = " ".join(f"{px:.1f},{py:.1f}" for px, py in poly)
    svg_els.append(
        f'<polyline points="{pts_str}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linejoin="round"/>'
    )
    # Open arrowhead at p_end
    if len(poly) >= 2:
        ax, ay = poly[-2]
        bx, by = poly[-1]
        import math
        ang = math.atan2(by - ay, bx - ax)
        alen = 11.0
        a1 = (bx - alen * math.cos(ang - 0.45), by - alen * math.sin(ang - 0.45))
        a2 = (bx - alen * math.cos(ang + 0.45), by - alen * math.sin(ang + 0.45))
        svg_els.append(
            f'<polyline points="{a1[0]:.1f},{a1[1]:.1f} {bx:.1f},{by:.1f} {a2[0]:.1f},{a2[1]:.1f}" '
            f'fill="none" stroke="{color}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/>'
        )
    if label:
        # Prefer the longest horizontal segment (>=60px) so horizontal text never sits on vertical edges
        best_idx = 0
        best_score = -1.0
        for i in range(len(poly) - 1):
            ax, ay = poly[i]
            bx, by = poly[i + 1]
            dx_s, dy_s = abs(bx - ax), abs(by - ay)
            seg_len = (dx_s ** 2 + dy_s ** 2) ** 0.5
            score = seg_len * (10.0 if (dx_s >= dy_s and dx_s >= 55.0) else 1.0)
            if score > best_score:
                best_score = score
                best_idx = i
        p1, p2 = poly[best_idx], poly[best_idx + 1]
        lx = (p1[0] + p2[0]) / 2.0
        ly = (p1[1] + p2[1]) / 2.0 + label_offset_y
        lbl_html = "<br/>".join(html.escape(l) for l in label.splitlines())
        html_divs.append(
            f'<div style="position:absolute;left:{lx:.1f}px;top:{ly:.1f}px;transform:translate(-50%,-50%);'
            f'background:rgba(255,255,255,0.94);padding:2px 6px;border-radius:4px;'
            f'font-size:13px;font-weight:700;color:{color};white-space:nowrap;text-align:center;line-height:1.25;z-index:5;">'
            f'{lbl_html}</div>'
        )


# ==============================================================================
# 0. TITLE & STRICT UML 2.5 LEGEND BAR
# ==============================================================================
add_text(
    "title", 40, 20, 2240, 44,
    "wechat_AI_assistant (src/wechat_assistant/) — OMG UML 2.5 软件架构与源码函数级状态机图",
    S_TITLE,
)
add_text(
    "subtitle", 40, 66, 2500, 30,
    "严格遵循 OMG UML 2.5 状态机标准（●=入口，◉=终止，圆角框=状态 entry/do/exit，◇=条件分流，虚线=正交并发区），每个状态框与迁移边均精确标注对应 Python 文件名、类名与函数名",
    S_SUBTITLE,
)

add_initial("lg_init", 2600, 34, 24)
add_text("lg_init_t", 2632, 26, 115, 40, "初始伪状态 ●", "text;html=1;strokeColor=none;fillColor=none;fontSize=13;align=left;verticalAlign=middle;")
add_final("lg_fin", 2755, 32, 28)
add_text("lg_fin_t", 2790, 26, 115, 40, "终止状态 ◉", "text;html=1;strokeColor=none;fillColor=none;fontSize=13;align=left;verticalAlign=middle;")
add_choice("lg_ch", 2912, 30, 32)
add_text("lg_ch_t", 2952, 26, 125, 40, "选择伪状态 ◇", "text;html=1;strokeColor=none;fillColor=none;fontSize=13;align=left;verticalAlign=middle;")
add_state("lg_code", 3085, 14, 185, 74, "确定性代码节点", ["do / context & tools (*.py)"], "code")
add_state("lg_llm", 3285, 14, 195, 74, "旗舰主脑节点", ["do / DashScopeLLMGateway"], "llm")
add_state("lg_commit", 3495, 14, 185, 74, "受控写库与落盘", ["entry / ApprovalToken.mint"], "commit")
add_note("lg_note", 3695, 14, 745, 74, "源码阅读顺序（src/wechat_assistant/）：先读 4 个红区契约文件，再顺看 3 节点主图", [
    "① schemas.py -> ② prompts/system_prompts.py -> ③ nodes/critic_rules.py -> ④ tools/guard.py -> ⑤ graph.py"
])

# ==============================================================================
# 1. TOP-LEVEL COMPOSITE STATE CONTAINER (7x24 Online System with 2 Orthogonal Regions)
# ==============================================================================
add_container(
    "sys_root", 40, 112, 4400, 2090,
    "FastAPI 宿主服务与首席幕僚引擎 — web/app.py:create_app() + graph.py:ChiefOfStaffEngine（含两个并发正交区域）",
    S_COMPOSITE_MAIN,
)

add_text(
    "reg_a_lbl", 64, 160, 2200, 30,
    "正交区域 A｜单轮消息处理主状态机 — graph.py:ChiefOfStaffEngine.handle_incoming_turn() -> _build_graph() [StateGraph(WorkflowState)]",
    S_REGION_LBL,
)

# Idle Wait State
add_initial("top_init", 68, 525, 30)
add_state(
    "s_idle", 120, 365, 290, 340,
    "待机监听态 (web/app.py & storage/db.py)",
    [
        "entry / web/app.py:create_app() 启动服务与 lifespan",
        "do / 微信回调: web/app.py:wecom_callback_post() -> intake/wecom_gateway.py:handle_callback_event()",
        "do / 驾驶舱API: web/app.py:get_overview() & create_item_api()",
        "do / 状态库: storage/db.py:Database (app.db + checkpoints.db 持久化)",
    ],
    "idle",
)
add_transition("t_top_init", "top_init", "s_idle", "", C_MAIN, exit_xy=(1, 0.5), entry_xy=(0, 0.47))

# ==============================================================================
# 2. COMPOSITE STATE: SINGLE TURN LIFECYCLE (v3.0 3-Node Architecture)
# ==============================================================================
add_container(
    "s_turn", 520, 200, 3880, 1450,
    "复合状态：单轮状态机执行周期 — graph.py:ChiefOfStaffEngine._handle_incoming_turn_inner() [3 节点 StateGraph: context_intake -> flagship_brain -> action_executor]",
    S_COMPOSITE_TURN,
)

add_transition(
    "t_idle_to_turn", "s_idle", "s_turn",
    "handle_incoming_turn(\nraw_text, sender, atts)",
    C_MAIN,
    exit_xy=(1, 0.45), entry_xy=(0, 0.22),
    points=[(465, 518), (465, 519)],
    label_pos=0.0, label_offset_y=-24,
)
add_transition(
    "t_turn_to_idle", "s_turn", "s_idle",
    "抵达 END ◉ / graph.py:_record_turn_pair() 写入 db.py:append_conversation_turn()，返回 reply_text 至待机态",
    C_RET,
    exit_xy=(0.15, 1), entry_xy=(0.5, 1),
    points=[(1102, 1682), (266, 1682)],
    label_pos=-0.42, label_offset_y=-16,
)

# --- NODE 1: Context Intake & Deterministic Fact Supply ---
add_text("lbl_n1", 555, 252, 680, 26, "【节点 1｜graph.py:_node_context_intake(state: WorkflowState) — 接入安全、附件解析与 4 层上下文装配】", S_STAGE_TAG)
add_initial("turn_init", 560, 508, 28)
add_state(
    "n1_intake", 620, 295, 560, 485,
    "Node 1: graph.py:_node_context_intake()",
    [
        "entry / 微信接入: intake/wecom_gateway.py:decrypt_callback_xml() -> QuietAggregator.push() [2s合批] -> _transcribe_voice()",
        "entry / 邮件接入: intake/mail_poller.py:_build_inbox_batch_prompt() + infer_email_role_hint() [读 config/mail_domains.json]",
        "do / 附件解析入库: graph.py:_ingest_attachments_and_source() -> storage/extractors.py:extract_document_pages() + storage/db.py:insert_raw_source() + tools/onedrive_tools.py:upload_bytes()",
        "do / 确定性日历表: graph.py:build_calendar_anchor_text() + tools/schedule_tools.py:calc_business_date(today, 3) [默认+3工作日截止]",
        "do / 4层上下文装配: context_assembler.py:ContextAssembler.assemble() + retrieve_long_horizon_evidence() [读 db.py: list_pending_proposals / list_items / get_latest_episode_summary]",
        "do / 预查排期密度: tools/schedule_tools.py:check_workload_and_schedule(self.db)",
        "exit / 0模型应急判断: graph.py:_emergency_button_decision(raw_text, ctx.pending_proposal)",
    ],
    "code",
)
add_transition("t_turn_init", "turn_init", "n1_intake", "", C_MAIN, exit_xy=(1, 0.5), entry_xy=(0, 0.48))

# Choice ◇ after Intake: 0-LLM Emergency Button vs Flagship Brain
add_choice("ch_intake", 1250, 508, 48)
add_transition("t_n1_ch", "n1_intake", "ch_intake", "_route_after_intake()", C_MAIN, exit_xy=(1, 0.5), entry_xy=(0, 0.5), label_offset_y=-16)

# --- NODE 2: Flagship Single-Brain Reasoning + 3 Objective Guardrails (Bounded <=2 Loop) ---
add_text("lbl_n2", 1450, 252, 1280, 26, "【节点 2｜graph.py:_node_flagship_brain(state: WorkflowState) — 单脑旗舰推理 + 原生 Tool Calling + 客观护栏】", S_STAGE_TAG)
add_container(
    "n2_brain_box", 1450, 295, 1340, 910,
    "复合状态：graph.py:_node_flagship_brain() [调用 config.py:DashScopeLLMGateway + prompts/system_prompts.py + nodes/critic_rules.py]",
    S_COMPOSITE_BRAIN,
)

add_transition(
    "t_ch_brain", "ch_intake", "n2_brain_box",
    '[else: emergency_decision is None]\n-> return "brain"',
    C_BRAIN,
    exit_xy=(1, 0.5), entry_xy=(0, 0.26),
    width=2.8, label_pos=0.0, label_offset_y=-24,
)

add_initial("b_init", 1485, 535, 26)
add_state(
    "n2_llm", 1545, 355, 560, 415,
    "1. 旗舰主脑推理与工具执行 — graph.py:_node_flagship_brain()",
    [
        "entry / 装载提示词与契约: prompts/system_prompts.py:FLAGSHIP_BRAIN_PROMPT + schemas.py:AgentDecision.model_json_schema()",
        "do / 调用百炼网关: config.py:DashScopeLLMGateway.generate_structured(tier='producer', model='qwen3.8-max', response_model=AgentDecision)",
        "do / 原生多轮 Tool Calling (config.py:_invoke_once, max_rounds<=5 -> graph.py:tool_exec):",
        "  • search_archive -> tools/memory_tools.py:hybrid_search() + db.py:search_conversation_turns()",
        "  • read_doc_pages -> tools/memory_tools.py:read_doc_pages() [db.py:get_source_pages]",
        "  • check_workload_and_schedule & calc_business_date -> tools/schedule_tools.py",
        "exit / JSON修复与校验: config.py:extract_and_repair_json() -> schemas.py:AgentDecision.model_validate()",
        "exit / 邮件会话与默认截止回填: graph.py:_backfill_mail_conversation_ids() + calc_business_date(base_d, 3)",
    ],
    "llm",
)
add_state(
    "n2_guard", 2180, 385, 450, 345,
    "2. 客观底盘三线安检 — nodes/critic_rules.py:objective_proposal_guard()",
    [
        "entry / 仅当 decision.mode == 'propose' 时执行纯 Python 校验 (0 模型调用):",
        "do / ① 日期合法性: planned_start_at / planned_end_at 符合 ISO YYYY-MM-DD 且 end >= start",
        "do / ② 邮件抄送通道锁: is_mail_origin=True 且 chairman_role=='cc_observer' 时禁填徐宏玮为 owner/assignee",
        "do / ③ 工时上限校验: list_type==ListType.WAITING_FOR 且 estimated_hours > 16.0h 时拦截报错",
        "exit / 返回 guard_issues: list[str]，并令 state['loop_count'] = loop_count + 1",
    ],
    "code",
)
add_choice("ch_guard", 2690, 526, 48)
add_final("b_fin", 2697, 815, 34)

add_transition("t_b_init", "b_init", "n2_llm", "", C_BRAIN, exit_xy=(1, 0.5), entry_xy=(0, 0.48))
add_transition("t_llm_guard", "n2_llm", "n2_guard", "输出 AgentDecision\n[mode=='propose']", C_BRAIN, exit_xy=(1, 0.5), entry_xy=(0, 0.5), label_offset_y=-22)
add_transition("t_guard_ch", "n2_guard", "ch_guard", "", C_BRAIN, exit_xy=(1, 0.5), entry_xy=(0, 0.5))

# Bounded loop proof inside Node 2 (routes cleanly around right side of b_fin)
add_transition(
    "t_guard_retry", "ch_guard", "n2_llm",
    '[len(guard_issues) > 0 and loop_count < 2] / 注入 state["guard_fix_note"] 自纠 -> _route_after_brain() return "retry"',
    C_LOOP,
    exit_xy=(1, 0.5), entry_xy=(0.5, 1),
    points=[(2766, 550), (2766, 1085), (1825, 1085)],
    width=2.6, label_pos=0.15, label_offset_y=-16,
)
add_transition(
    "t_guard_pass", "ch_guard", "b_fin",
    '[else: guard_issues 为空 或 loop_count >= 2]',
    C_BRAIN,
    exit_xy=(0.5, 1), entry_xy=(0.5, 0),
    label_pos=-0.1, label_offset_y=-14,
)

add_note(
    "n2_note", 1545, 815, 980, 185,
    "🔴 红区 4 大核心文件速查（优先阅读这 4 个文件即可掌握 95% 系统规矩）",
    [
        "• 1. src/wechat_assistant/schemas.py：定义 AgentDecision (7 种 mode)、TriageProposal、ActionMutation、TaskFieldUpdate、TaskNoteAppend、TaskStatusChange。",
        "• 2. src/wechat_assistant/prompts/system_prompts.py：定义 FLAGSHIP_BRAIN_PROMPT（唯一主脑提示词）、MAIL_DIGEST_ONLY_PROMPT、EPISODE_SUMMARY_PROMPT。",
        "• 3. src/wechat_assistant/nodes/critic_rules.py：定义 objective_proposal_guard()（3 条纯客观底盘护栏）。",
        "• 4. src/wechat_assistant/tools/guard.py：定义 ApprovalToken.mint() / verify() 与 before_tool_callback()（写库/写云盘 HMAC 验签门禁）。",
    ],
)

# --- NODE 3: Deterministic Action Executor & Concise Renderer ---
add_text("lbl_n3", 2955, 252, 1280, 26, "【节点 3｜graph.py:_node_action_executor(state: WorkflowState) — 令牌验签、原子落盘、OneDrive 归档与回复渲染】", S_STAGE_TAG)
add_container(
    "n3_exec_box", 2955, 295, 1410, 1295,
    "复合状态：graph.py:_node_action_executor() [调用 tools/guard.py + storage/db.py + tools/onedrive_tools.py]",
    S_COMPOSITE_EXEC,
)

# Emergency 0-LLM Bypass Transition from ch_intake -> n3_exec_box (routes cleanly along bottom corridor)
add_transition(
    "t_ch_emergency", "ch_intake", "n3_exec_box",
    '[emergency_decision is not None (命中 _emergency_button_decision: 1/2/0/撤销/看板/负荷)] -> return "execute" (0 LLM调用)',
    C_COMMIT,
    exit_xy=(0.5, 1), entry_xy=(0, 0.85),
    points=[(1274, 1396)],
    width=2.6, label_pos=-0.12, label_offset_y=-16,
)
# Normal completion transition from Node 2 -> Node 3
add_transition(
    "t_brain_exec", "n2_brain_box", "n3_exec_box",
    '_route_after_brain()\nreturn "execute"',
    C_COMMIT,
    exit_xy=(1, 0.42), entry_xy=(0, 0.30),
    width=2.8, label_offset_y=-22,
)

add_initial("e_init", 2988, 672, 26)
add_choice("ch_exec", 3060, 661, 48)
add_transition("t_e_init", "e_init", "ch_exec", "", C_COMMIT, exit_xy=(1, 0.5), entry_xy=(0, 0.5))

add_state(
    "e_commit", 3360, 355, 650, 255,
    "A. 审批原子落盘 — graph.py:commit_pending_proposal()",
    [
        "entry / 签发并验签令牌: tools/guard.py:ApprovalToken.mint() -> before_tool_callback('propose_list_mutations')",
        "do / SQLite 单事务落盘: storage/db.py:apply_proposal_atomic() [写 list_items / projects / commit_batches 24h撤销快照]",
        "do / 后台静默归档云盘: tools/onedrive_tools.py:OneDrive21VianetClient.upload_and_cleanup_local() + append_project_note() + sync_all_lists()",
        "exit / 拼接阿里云 ECS 驾驶舱链接: self.magic_link_factory() [https://assistant.fire-matrix.com/]",
    ],
    "commit",
)
add_state(
    "e_direct", 3360, 650, 650, 225,
    "B. 复合直接操作 — graph.py:_execute_direct_ops(decision: AgentDecision)",
    [
        "do / 字段修改: decision.field_updates -> storage/db.py:update_item_fields()",
        "do / 追加日志/评价: decision.note_appends -> db.py:append_task_comment() / append_task_ceo_evaluation() / append_task_timeline()",
        "do / 状态打卡与回滚: decision.status_changes -> db.py:start_item() / complete_item() | undo_last -> db.py:undo_last_commit()",
        "do / 查时间轴与同步: decision.view_timeline_ids -> db.py:get_item() | graph.py:_safe_sync_onedrive()",
    ],
    "commit",
)
add_state(
    "e_preview", 3360, 915, 650, 255,
    "C. 暂存并行待确认卡队列 — storage/db.py:save_pending_proposal()",
    [
        "entry / 脏落盘拦截: 若 confirm_and_commit=True 但 guard_issues 非空，拦截落盘返回 exec:blocked_dirty_commit",
        "do / 存入并行队列: storage/db.py:save_pending_proposal(thread_id, proposal_dict, replace_proposal_id=...)",
        "do / 渲染确认卡: graph.py:format_decision_card() + _format_remaining_pending_hint()",
        "exit / 返回 proposal_id 与待确认卡片文本 (exec:hitl_preview)",
    ],
    "code",
)
add_state(
    "e_reply", 3360, 1210, 650, 180,
    "D. 只读查询、驾驶舱链接与问答回复 — graph.py:_node_action_executor()",
    [
        "do / mode=='open_cockpit': 调用 self.magic_link_factory() 返回阿里云 ECS 驾驶舱链接 (exec:open_cockpit)",
        "do / mode=='show_workload': 调用 storage/db.py:get_daily_workload() + list_items() (exec:show_workload)",
        "do / 纯知会或问答: graph.py:_format_pure_fyi_message() 或返回 decision.reply_text (exec:reply)",
    ],
    "code",
)

# Shared Turn-End Output & Turn Recording State inside Node 3
add_state(
    "e_out", 4075, 685, 265, 335,
    "出口脱敏与写对话流 (config.py & graph.py)",
    [
        "entry / config.py:\n  assert_no_secrets_leaked()",
        "do / graph.py:_record_turn_pair()\n  -> db.py:append_conversation_turn()",
        "do / wecom_gateway.py:\n  send_app_push() -> _split_chunks()",
        "exit / graph.py:\n  _maybe_refresh_episode_summary()",
    ],
    "code",
)
add_final("turn_fin", 4193, 1085, 34)

add_transition(
    "t_ex_a", "ch_exec", "e_commit",
    "[mode=='confirm_pending'\n或 confirm_and_commit=True]", C_COMMIT,
    exit_xy=(0.5, 0), entry_xy=(0, 0.5),
    points=[(3084, 482)],
    label_pos=0.22, label_offset_y=-24,
)
add_transition(
    "t_ex_b", "ch_exec", "e_direct",
    "[mode=='direct_ops'\n或 mode=='discard_pending']", C_COMMIT,
    exit_xy=(1, 0.5), entry_xy=(0, 0.45),
    points=[(3215, 685), (3215, 751)],
    label_pos=0.25, label_offset_y=-24,
)
add_transition(
    "t_ex_c", "ch_exec", "e_preview",
    "[mode=='propose'\n且 confirm_and_commit=False]", C_MAIN,
    exit_xy=(0.75, 0.75), entry_xy=(0, 0.5),
    points=[(3155, 697), (3155, 1042)],
    label_pos=0.45, label_offset_y=-24,
)
add_transition(
    "t_ex_d", "ch_exec", "e_reply",
    "[else: mode in ('reply',\n'open_cockpit','show_workload')]", C_RET,
    exit_xy=(0.5, 1), entry_xy=(0, 0.5),
    points=[(3084, 1300)],
    label_pos=0.42, label_offset_y=-24,
)

add_transition("t_a_out", "e_commit", "e_out", "", C_COMMIT, exit_xy=(1, 0.5), entry_xy=(0.5, 0), points=[(4210, 482)])
add_transition("t_b_out", "e_direct", "e_out", "", C_COMMIT, exit_xy=(1, 0.5), entry_xy=(0, 0.25), points=[(4045, 762), (4045, 775)])
add_transition("t_c_out", "e_preview", "e_out", "", C_MAIN, exit_xy=(1, 0.5), entry_xy=(0, 0.75), points=[(4045, 1042), (4045, 935)])
add_transition("t_d_out", "e_reply", "e_out", "", C_RET, exit_xy=(1, 0.5), entry_xy=(0.25, 1), points=[(4148, 1300)])
add_transition("t_out_fin", "e_out", "turn_fin", "return WorkflowState", C_RET, exit_xy=(0.5, 1), entry_xy=(0.5, 0), label_offset_y=0)

# ==============================================================================
# 3. ORTHOGONAL REGION B (Concurrent Background Monitors & Schedulers)
# ==============================================================================
add_line("ortho_div_ab", 42, 1720, 4396, 10, S_ORTHO_H)
add_text(
    "reg_b_lbl", 64, 1742, 2200, 30,
    "正交区域 B｜后台并发伴随协程与守护线程（web/app.py & intake/mail_poller.py & graph.py，通过虚线正交隔离，不阻塞主状态机）",
    S_REGION_LBL,
)

# B1: Progress Heartbeat
add_text("lbl_b1", 80, 1785, 580, 24, "并发子区 B1｜web/app.py:run_turn_with_heartbeat() — 进度心跳协程", S_STAGE_TAG)
add_initial("b1_init", 84, 1930, 24)
add_state(
    "b1_watch", 136, 1848, 370, 185,
    "启动 _watcher() 协程 [web/app.py]",
    [
        "do / asyncio.to_thread(engine.handle_incoming_turn, progress_callback=...)",
        "note / 12s 内完成则 finally: done_evt.set() 静默退出",
    ],
    "bg",
)
add_state(
    "b1_beat", 790, 1848, 460, 185,
    "推送阶段进度心跳 [wecom_gateway.py]",
    [
        "do / gateway.send_app_push('⏳ 仍在处理中：当前正在【stage】')",
        "exit / done_evt.is_set() 为 True 时立即销毁计时协程",
    ],
    "bg",
)
add_transition("t_b1_init", "b1_init", "b1_watch", "", C_BG, exit_xy=(1, 0.5), entry_xy=(0, 0.5))
add_transition("t_b1_start", "b1_watch", "b1_beat", "after(12s) [not done_evt.is_set()]", C_BG, exit_xy=(1, 0.35), entry_xy=(0, 0.35), label_offset_y=-14)
add_transition("t_b1_loop", "b1_beat", "b1_beat", "after(25s) [not done_evt.is_set()]", C_BG, exit_xy=(0.75, 1), entry_xy=(0.25, 1), points=[(1135, 2105), (905, 2105)], label_offset_y=-14)
add_transition("t_b1_stop", "b1_beat", "b1_watch", "done_evt.set() / 销毁", C_RET, exit_xy=(0, 0.72), entry_xy=(1, 0.72), label_offset_y=16)

add_line("ortho_div_b12", 1325, 1785, 10, 380, S_ORTHO_V)

# B2: Daily Digest & Workday Hourly Mail Window
add_text("lbl_b2", 1370, 1785, 1100, 24, "并发子区 B2｜web/app.py:_daily_digest_scheduler() & intake/mail_poller.py:mail_hourly_scheduler_loop()", S_STAGE_TAG)
add_initial("b2_init", 1374, 1930, 24)
add_state(
    "b2_wait", 1425, 1845, 415, 195,
    "时钟轮询等待 [config.py:now_local()]",
    [
        "do / 每 30s 检查 Asia/Shanghai 时钟与 intake/mail_poller.py:active_mail_slot()",
        "do / db.py:is_external_seen() & get_mail_watermark() 幂等防重",
    ],
    "bg",
)
add_state(
    "b2_digest", 2180, 1820, 620, 130,
    "早晚简报推送 — web/app.py:build_daily_digest_message()",
    [
        "do / db.py:dashboard_overview() + engine.magic_link_factory() -> gateway.send_app_push()",
        "exit / db.py:mark_external_seen(day_key) + append_conversation_turn()",
    ],
    "bg",
)
add_state(
    "b2_mail", 2180, 1980, 620, 150,
    "整点邮件拉取汇总 — intake/mail_poller.py:run_mail_window_once()",
    [
        "do / load_mail_domain_groups('config/mail_domains.json') -> fetch_mail_folder_messages() [Graph Mail.Read]",
        "do / format_mail_digest_section() [逐封6要素] + engine.handle_incoming_turn(force_work_triage=True) -> set_mail_watermark()",
    ],
    "bg",
)
add_transition("t_b2_init", "b2_init", "b2_wait", "", C_BG, exit_xy=(1, 0.5), entry_xy=(0, 0.5))
add_transition("t_b2_dig", "b2_wait", "b2_digest", "at(工作日 08:30 / 18:00)", C_BG, exit_xy=(1, 0.25), entry_xy=(0, 0.5), points=[(2005, 1893), (2005, 1885)], label_offset_y=-14)
add_transition("t_b2_mail", "b2_wait", "b2_mail", "active_mail_slot() 命中 [08:30, 09..21整点]", C_BG, exit_xy=(1, 0.78), entry_xy=(0, 0.5), points=[(2005, 1997), (2005, 2055)], label_offset_y=-14)
add_transition("t_b2_dig_back", "b2_digest", "b2_wait", "", C_RET, exit_xy=(0.5, 0), entry_xy=(0.5, 0), points=[(2490, 1812), (1632, 1812)])
add_transition("t_b2_mail_back", "b2_mail", "b2_wait", "", C_RET, exit_xy=(0.5, 1), entry_xy=(0.5, 1), points=[(2490, 2154), (1632, 2154)])

add_line("ortho_div_b23", 2870, 1785, 10, 380, S_ORTHO_V)

# B3: Rolling Semantic Summary Background Upgrader
add_text("lbl_b3", 2915, 1785, 1100, 24, "并发子区 B3｜graph.py:_maybe_refresh_episode_summary() — 跨天滚动摘要后台升级线程", S_STAGE_TAG)
add_initial("b3_init", 2920, 1930, 24)
add_state(
    "b3_idle", 2972, 1848, 460, 185,
    "检查对话增量 [storage/db.py:get_turns_since()]",
    [
        "do / delta_turns = db.get_turns_since(thread_id, after_id=last_id, limit=24)",
        "note / len(delta_turns) >= 8 时先同步调用 db.upsert_episode_summary() 写保底摘要",
    ],
    "bg",
)
add_state(
    "b3_run", 3740, 1838, 650, 205,
    "守护线程语义升级 — graph.py:_upgrade_semantically()",
    [
        "do / gateway.generate_structured('fast', EPISODE_SUMMARY_PROMPT, EpisodeSummary) [qwen3.8-flash]",
        "do / storage/db.py:upsert_episode_summary(thread_id, ans.summary, max_id) [单调游标乐观锁]",
    ],
    "llm",
)
add_transition("t_b3_init", "b3_init", "b3_idle", "", C_BG, exit_xy=(1, 0.5), entry_xy=(0, 0.5))
add_transition("t_b3_go", "b3_idle", "b3_run", "len(delta_turns) >= 8 / threading.Thread.start()", C_BG, exit_xy=(1, 0.35), entry_xy=(0, 0.35), label_offset_y=-14)
add_transition("t_b3_done", "b3_run", "b3_idle", "upsert_episode_summary() 完成", C_RET, exit_xy=(0, 0.72), entry_xy=(1, 0.72), label_offset_y=16)


def build_xml() -> str:
    body = "\n        ".join(cells)
    return f"""<mxfile host="app.diagrams.net" modified="2026-11-25T13:20:00.000Z" agent="gen_workflow_drawio.py (v3.0 UML 2.5)" version="24.0.0">
  <diagram id="wechat-ai-uml25-v3" name="AI助理v3.0状态机全景图(UML2.5)">
    <mxGraphModel dx="1422" dy="794" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="{PAGE_W}" pageHeight="{PAGE_H}" math="0" shadow="0" background="#ffffff">
      <root>
        <mxCell id="0"/>
        <mxCell id="1" parent="0"/>
        {body}
      </root>
    </mxGraphModel>
  </diagram>
</mxfile>
"""


def build_html() -> str:
    divs = "\n    ".join(html_divs)
    svgs = "\n      ".join(svg_els)
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<title>董事长个人 AI 项目助理 v3.0 — OMG UML 2.5 行为状态机架构图</title>
<style>
  @page {{
    size: {PAGE_W}px {PAGE_H}px;
    margin: 0;
  }}
  * {{
    -webkit-print-color-adjust: exact !important;
    print-color-adjust: exact !important;
  }}
  html, body {{
    margin: 0;
    padding: 0;
    width: {PAGE_W}px;
    height: {PAGE_H}px;
    background: #ffffff;
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    overflow: hidden;
  }}
</style>
</head>
<body>
  <div style="position:relative;width:{PAGE_W}px;height:{PAGE_H}px;background:#ffffff;">
    {divs}
    <svg width="{PAGE_W}" height="{PAGE_H}" style="position:absolute;left:0;top:0;pointer-events:none;z-index:3;">
      {svgs}
    </svg>
  </div>
</body>
</html>
"""


def main() -> None:
    xml_content = build_xml()
    OUT_PATH.write_text(xml_content, encoding="utf-8")
    SRC_DIAG_DIR.mkdir(parents=True, exist_ok=True)
    SRC_DRAWIO_PATH.write_text(xml_content, encoding="utf-8")
    SRC_HTML_PATH.write_text(build_html(), encoding="utf-8")
    print(f"Wrote strict UML 2.5 v3.0 state machine diagram to {OUT_PATH} and {SRC_DRAWIO_PATH} ({len(cells)} mxCells)")


if __name__ == "__main__":
    main()
