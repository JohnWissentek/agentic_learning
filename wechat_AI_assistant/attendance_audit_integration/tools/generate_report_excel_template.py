"""Generate a REAL, styled, multi-sheet Excel (.xlsx) standard report template
for the Attendance Audit Agentic Workflow with ZERO third-party dependencies.

Produces `docs/report_templates/attendance_audit_report_template.xlsx` with 6
fixed worksheets strictly matching `REPORT_TEMPLATE_SPEC.md`, ready to open in
Microsoft Excel, WPS, or Apple Numbers.
"""

from __future__ import annotations

import os
import zipfile
from xml.sax.saxutils import escape

OUT_XLSX = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "docs",
    "report_templates",
    "attendance_audit_report_template.xlsx",
)

# Style indices in xl/styles.xml:
# 0: default body (wrap, left, vcenter, thin border)
# 1: banner title (bold 14pt white on deep navy #1E3A8A)
# 2: subtitle / meta bar (10pt italic dark slate on #EFF6FF)
# 3: table header (bold 10pt white on #2563EB, center, wrap, border)
# 4: body center (wrap, center, vcenter, thin border)
# 5: total/summary bold row (bold, center, #F1F5F9 fill, border)
# 6: red alert badge (bold #991B1B on #FEE2E2, center, border)
# 7: yellow alert badge (bold #92400E on #FEF3C7, center, border)
# 8: green ok badge (bold #065F46 on #D1FAE5, center, border)
# 9: section sub-header (bold 11pt #0F172A on #E2E8F0, left)
# 10: warning note banner (bold 10pt #9A3412 on #FFF7ED, left, wrap)


def _col_letter(idx_1based: int) -> str:
    res = ""
    n = idx_1based
    while n > 0:
        n, rem = divmod(n - 1, 26)
        res = chr(65 + rem) + res
    return res


def _build_styles_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <fonts count="7">
    <font><sz val="10"/><color rgb="FF1E293B"/><name val="PingFang SC"/></font>
    <font><b/><sz val="14"/><color rgb="FFFFFFFF"/><name val="PingFang SC"/></font>
    <font><sz val="10"/><color rgb="FF334155"/><name val="PingFang SC"/></font>
    <font><b/><sz val="10"/><color rgb="FFFFFFFF"/><name val="PingFang SC"/></font>
    <font><b/><sz val="10"/><color rgb="FF0F172A"/><name val="PingFang SC"/></font>
    <font><b/><sz val="10"/><color rgb="FF991B1B"/><name val="PingFang SC"/></font>
    <font><b/><sz val="10"/><color rgb="FF92400E"/><name val="PingFang SC"/></font>
  </fonts>
  <fills count="10">
    <fill><patternFill patternType="none"/></fill>
    <fill><patternFill patternType="gray125"/></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FF1E3A8A"/><bgColor indexed="64"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFEFF6FF"/><bgColor indexed="64"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FF2563EB"/><bgColor indexed="64"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFF1F5F9"/><bgColor indexed="64"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFFEE2E2"/><bgColor indexed="64"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFFEF3C7"/><bgColor indexed="64"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFD1FAE5"/><bgColor indexed="64"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFE2E8F0"/><bgColor indexed="64"/></patternFill></fill>
  </fills>
  <borders count="2">
    <border><left/><right/><top/><bottom/><diagonal/></border>
    <border>
      <left style="thin"><color rgb="FFCBD5E1"/></left>
      <right style="thin"><color rgb="FFCBD5E1"/></right>
      <top style="thin"><color rgb="FFCBD5E1"/></top>
      <bottom style="thin"><color rgb="FFCBD5E1"/></bottom>
      <diagonal/>
    </border>
  </borders>
  <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
  <cellXfs count="11">
    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" applyAlignment="1" applyBorder="1"><alignment horizontal="left" vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="1" fillId="2" borderId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment horizontal="left" vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="2" fillId="3" borderId="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="left" vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="3" fillId="4" borderId="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" applyAlignment="1" applyBorder="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="4" fillId="5" borderId="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="5" fillId="6" borderId="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="6" fillId="7" borderId="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="4" fillId="8" borderId="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="4" fillId="9" borderId="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="left" vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="6" fillId="7" borderId="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="left" vertical="center" wrapText="1"/></xf>
  </cellXfs>
</styleSheet>"""


def _build_sheet_xml(
    rows: list[tuple[list[tuple[str | int | float, int]], float]],
    col_widths: list[float],
    merges: list[str] | None = None,
    freeze_row: int = 3,
) -> str:
    cols_xml = "".join(
        f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>'
        for i, w in enumerate(col_widths, start=1)
    )
    sheet_views = (
        f'<sheetViews><sheetView workbookViewId="0">'
        f'<pane ySplit="{freeze_row}" topLeftCell="A{freeze_row + 1}" activePane="bottomLeft" state="frozen"/>'
        f"</sheetView></sheetViews>"
        if freeze_row > 0
        else '<sheetViews><sheetView workbookViewId="0"/></sheetViews>'
    )
    rows_xml_parts: list[str] = []
    for r_idx, (cells, height) in enumerate(rows, start=1):
        cell_xml_parts: list[str] = []
        for c_idx, (val, style_id) in enumerate(cells, start=1):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                cell_xml_parts.append(f'<c r="{ref}" s="{style_id}"><v>{val}</v></c>')
            else:
                text = escape(str(val))
                cell_xml_parts.append(
                    f'<c r="{ref}" t="inlineStr" s="{style_id}"><is><t xml:space="preserve">{text}</t></is></c>'
                )
        rows_xml_parts.append(
            f'<row r="{r_idx}" ht="{height}" customHeight="1">{"".join(cell_xml_parts)}</row>'
        )

    merge_xml = ""
    if merges:
        merge_tags = "".join(f'<mergeCell ref="{m}"/>' for m in merges)
        merge_xml = f'<mergeCells count="{len(merges)}">{merge_tags}</mergeCells>'

    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"{sheet_views}"
        f"<cols>{cols_xml}</cols>"
        f'<sheetData>{"".join(rows_xml_parts)}</sheetData>'
        f"{merge_xml}"
        "</worksheet>"
    )


def _pad(cells: list[tuple[str | int | float, int]], total_cols: int, style: int) -> list[tuple[str | int | float, int]]:
    out = list(cells)
    while len(out) < total_cols:
        out.append(("", style))
    return out


def build_workbook_sheets() -> list[tuple[str, str]]:
    sheets: list[tuple[str, str]] = []

    # ── Sheet 1: 01_本期总览看板 ─────────────────────────────────────────────
    cols1 = [22, 11, 11, 13, 13, 12, 14, 14, 14, 14, 12, 18]
    s1_rows = [
        (_pad([("帕莫瑞 & 维恩科仪 考勤审计标准报表模板 — 01 本期总览看板", 1)], 12, 1), 32),
        (
            _pad(
                [
                    (
                        "统计年度：2026 年（年度基数：2026-01-01 至 2026-11-29）｜ 审计类型：每周一上周周审 / 每月25日财务月审 ｜ 模式：100%只读审计（所有行数据为演示示例）",
                        2,
                    )
                ],
                12,
                2,
            ),
            26,
        ),
        (
            [
                ("签约公司主体", 3),
                ("在职人数", 3),
                ("绿灯人数", 3),
                ("黄灯待补证", 3),
                ("红灯待复核", 3),
                ("上期已清零", 3),
                ("超5日未清零", 3),
                ("平日加班150%(h)", 3),
                ("周末调休(h)", 3),
                ("法定加班300%(h)", 3),
                ("出差总天数", 3),
                ("补贴/饭补/高温建议(元)", 3),
            ],
            34,
        ),
        (
            [
                ("北京帕莫瑞科技有限公司（示例）", 0),
                (8, 4),
                (6, 8),
                (1, 7),
                (1, 6),
                (2, 4),
                (0, 4),
                (2.0, 4),
                (8.0, 4),
                (0.0, 4),
                (5.0, 4),
                (950, 4),
            ],
            26,
        ),
        (
            [
                ("维恩科仪（北京）机械自动化（示例）", 0),
                (14, 4),
                (11, 8),
                (2, 7),
                (1, 6),
                (3, 4),
                (1, 6),
                (4.0, 4),
                (12.0, 4),
                (0.0, 4),
                (9.0, 4),
                (1650, 4),
            ],
            26,
        ),
        (
            [
                ("两司合计（示例）", 5),
                (22, 5),
                (17, 5),
                (3, 5),
                (2, 5),
                (5, 5),
                (1, 5),
                (6.0, 5),
                (20.0, 5),
                (0.0, 5),
                (14.0, 5),
                (2600, 5),
            ],
            28,
        ),
    ]
    sheets.append(
        (
            "01_本期总览看板",
            _build_sheet_xml(s1_rows, cols1, merges=["A1:L1", "A2:L2"], freeze_row=3),
        )
    )

    # ── Sheet 2: 02_异常案卷与原始证据 ───────────────────────────────────────
    cols2 = [11, 11, 14, 12, 12, 18, 28, 34, 34, 30, 28, 14]
    s2_rows = [
        (_pad([("02 高优先级异常案卷与原始证据（排序：红灯 → 超5日未清零 → 黄灯 → 熔断转人工）", 1)], 12, 1), 32),
        (
            _pad(
                [
                    (
                        "强制要求：每条异常必须带齐原始打卡时刻与定位、企微审批单号与事由原文、现场/每日日报与晨会摘录，让人不登后台即可直接核实处理。",
                        2,
                    )
                ],
                12,
                2,
            ),
            26,
        ),
        (
            [
                ("灯号状态", 3),
                ("员工姓名", 3),
                ("公司主体", 3),
                ("部门", 3),
                ("异常日期", 3),
                ("异常类别与规则号", 3),
                ("原始打卡记录（时刻/类型/定位）", 3),
                ("原始审批记录（单号/提交时间/节点/事由原文）", 3),
                ("原始汇报与晨会摘录（日报/服务报告签字/晨会）", 3),
                ("系统判定理由", 3),
                ("建议人工处理动作与责任人", 3),
                ("清零截止日", 3),
            ],
            36,
        ),
        (
            [
                ("🔴 红灯", 6),
                ("【示例】张工", 4),
                ("维恩科仪", 4),
                ("技术支持", 4),
                ("2026-11-28", 4),
                ("加班与日报矛盾（规则4.5）", 0),
                ("09:05 外勤打卡（某某酒店）；18:10 外勤打卡（某某酒店）；无电厂现场定位", 0),
                ("单号 202611280001｜加班申请(周末现场 6h)｜已通过(孔紫初→徐宏玮)｜事由原文：「现场赶工调试CEMS设备」", 0),
                ("《现场每日10分钟报告》已交，原文摘录：「今日业主停电检修，未进厂，全天在酒店待命」；无客户签字报告", 0),
                ("申请 6 小时现场加班，但当天打卡均在酒店且本人日报明确写明停电未进厂待命，前后矛盾，拦停计入调休。", 0),
                ("主管(孔紫初)+人事核实：确认属实后驳回/作废调休计入，按客观待命日核算（饭补上限50元）。", 0),
                ("2026-12-04", 4),
            ],
            78,
        ),
        (
            [
                ("🟡 黄灯", 7),
                ("【示例】李工", 4),
                ("帕莫瑞", 4),
                ("技术支持", 4),
                ("2026-11-27", 4),
                ("缺客户签字待补替代说明（规则5.3）", 0),
                ("08:15 外勤（XX电厂门口，含水印照）；17:35 外勤（XX电厂门口）", 0),
                ("单号 202611250008｜出差申请(现场调试)｜已通过(孔紫初→徐宏玮)｜事由原文：「XX电厂年度标定」", 0),
                ("《现场每日10分钟报告》已交（写明完成3台探头标定）；《现场技术支持工作报告》暂缺客户签字，未见24小时报备记录", 0),
                ("打卡与日报证实满勤在岗，仅缺客户签字与24小时替代说明，暂标黄灯提醒补证，不克扣真实车票住宿费。", 0),
                ("员工本人：5个工作日内补传客户签字报告或微信/邮件确认截图供客服与人事核销。", 0),
                ("2026-12-04", 4),
            ],
            74,
        ),
        (
            [
                ("⚠️ 超5日未清", 6),
                ("【示例】赵同事", 4),
                ("维恩科仪", 4),
                ("运营支持", 4),
                ("2026-11-19", 4),
                ("单侧缺卡超5日未核销（规则2.6/7.4）", 0),
                ("09:12 办公室打卡；下午无下班打卡记录", 0),
                ("无对应补卡或请假审批单（上周周一提醒后至今未提交）", 0),
                ("《每日工作日报》已交（17:45提交）；晨会简报无请假记录", 0),
                ("单侧缺卡且超5个工作日未提故障核销或补假，按规则升级提醒主管与人事查门禁核实。", 0),
                ("主管+人事：核查11月19日门禁/监控记录，决定故障核销、补假抵扣或记入打卡异常累计。", 0),
                ("已超期", 6),
            ],
            66,
        ),
    ]
    sheets.append(
        (
            "02_异常案卷与原始证据",
            _build_sheet_xml(s2_rows, cols2, merges=["A1:L1", "A2:L2"], freeze_row=3),
        )
    )

    # ── Sheet 3 & 4: 03_逐人明细_帕莫瑞 / 04_逐人明细_维恩科仪 ────────────────
    detail_cols = [13, 12, 16, 10, 10, 9, 9, 9, 9, 13, 13, 11, 12, 12, 12, 22, 24, 16]
    detail_headers = [
        ("员工姓名", 3),
        ("部门", 3),
        ("身份与排班标签", 3),
        ("应出勤(天)", 3),
        ("实出勤(天)", 3),
        ("年假(h)", 3),
        ("调休假(h)", 3),
        ("病假(h)", 3),
        ("事假(h)", 3),
        ("本月非公抵扣(≤4h)", 3),
        ("建议无酬缺勤(h)", 3),
        ("疑似旷工(天)", 3),
        ("平日加班150%(h)", 3),
        ("周末加班调休(h)", 3),
        ("法定加班300%(h)", 3),
        ("出差(天)与补助/饭补/高温建议(元)", 3),
        ("应有余额 vs 企微现网(年假/调休差额h)", 3),
        ("本期灯号与备注", 3),
    ]

    s3_rows = [
        (_pad([("03 全员逐人明细台账 — 北京帕莫瑞科技有限公司（前后周期固定 18 列）", 1)], 18, 1), 32),
        (_pad([("说明：所有列头在周审与月审中保持 100% 一致；补贴与无酬缺勤均为系统建议值，由财务核对后并入帕莫瑞工资代扣个税。", 2)], 18, 2), 26),
        (detail_headers, 38),
        (
            [
                ("【示例】李工", 4),
                ("技术支持", 4),
                ("全职·标准坐班", 4),
                (5, 4),
                (5, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (8.0, 4),
                (0, 4),
                ("出差3天｜补助300/饭补260/高温0", 0),
                ("年假40 vs 40(0)｜调休24 vs 24(0)", 0),
                ("🟡 黄灯：缺客户签字", 7),
            ],
            30,
        ),
        (
            [
                ("【示例】王销售", 4),
                ("销售部", 4),
                ("全职·销售排除", 4),
                (5, 4),
                (5, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                ("出差2天｜销售排除(补助0)/饭补180/高温0", 0),
                ("年假40 vs 40(0)｜调休0 vs 0(0)", 0),
                ("🟢 正常", 8),
            ],
            30,
        ),
    ]
    sheets.append(
        (
            "03_逐人明细_帕莫瑞",
            _build_sheet_xml(s3_rows, detail_cols, merges=["A1:R1", "A2:R2"], freeze_row=3),
        )
    )

    s4_rows = [
        (_pad([("04 全员逐人明细台账 — 维恩科仪（北京）机械自动化设备有限公司（固定 18 列）", 1)], 18, 1), 32),
        (_pad([("说明：与帕莫瑞严格分开算账与发薪，绝不跨公司混发；特殊排班员工按专属工作日历核算。", 2)], 18, 2), 26),
        (detail_headers, 38),
        (
            [
                ("【示例】张工", 4),
                ("技术支持", 4),
                ("全职·标准坐班", 4),
                (5, 4),
                (5, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                ("出差2天(含待命1天)｜补助200/饭补150/高温0", 0),
                ("年假40 vs 40(0)｜调休16 vs 16(0)", 0),
                ("🔴 红灯：加班与日报矛盾", 6),
            ],
            30,
        ),
        (
            [
                ("【示例】小王", 4),
                ("产品开发", 4),
                ("全职·标准坐班", 4),
                (5, 4),
                (5, 4),
                (0, 4),
                (4.0, 4),
                (0, 4),
                (0, 4),
                (4.0, 7),
                (1.5, 6),
                (0, 4),
                (0, 4),
                (0, 4),
                (0, 4),
                ("无出差", 4),
                ("年假40 vs 40(0)｜调休8 vs 12(-4.0差异)", 7),
                ("🟡 超4h转缺勤+第3次面谈", 7),
            ],
            30,
        ),
    ]
    sheets.append(
        (
            "04_逐人明细_维恩科仪",
            _build_sheet_xml(s4_rows, detail_cols, merges=["A1:R1", "A2:R2"], freeze_row=3),
        )
    )

    # ── Sheet 5: 05_管理层与人事专项提示 ─────────────────────────────────────
    cols5 = [16, 14, 14, 14, 16, 16, 40]
    s5_rows = [
        (_pad([("05 管理层与人事专项提示（严禁转发员工本人）", 1)], 7, 1), 32),
        (_pad([("包含：调休超32小时名单（仅推项目经理/管理层）、企微余额差异表、离职与假期体检、近12个月红线临近预警。", 10)], 7, 10), 26),
        (_pad([("一、调休余额超过 32 小时（4天）名单 — 仅推项目经理与管理层，严禁发员工本人", 9)], 7, 9), 26),
        (
            [
                ("员工姓名", 3),
                ("公司主体", 3),
                ("部门", 3),
                ("当前调休余额(h)", 3),
                ("折合天数", 3),
                ("对接项目经理", 3),
                ("管理建议", 3),
            ],
            28,
        ),
        (
            [
                ("【示例】陈工", 4),
                ("维恩科仪", 4),
                ("技术支持", 4),
                (48.0, 7),
                (6.0, 7),
                ("孔紫初", 4),
                ("6个月内优先安排淡季调休，降低积压风险", 0),
            ],
            26,
        ),
        (_pad([("二、企微假期余额双向对账差异表 — 供人事核对后在企微后台手动调整", 9)], 7, 9), 26),
        (
            [
                ("员工姓名", 3),
                ("公司主体", 3),
                ("假期类型", 3),
                ("系统应有余额(h)", 3),
                ("企微现网余额(h)", 3),
                ("差额(h)", 3),
                ("差异原因与涉及审批单号", 3),
            ],
            28,
        ),
        (
            [
                ("【示例】小王", 4),
                ("维恩科仪", 4),
                ("调休假(id=4)", 4),
                (8.0, 4),
                (12.0, 4),
                (-4.0, 6),
                ("本月迟到抵扣4.0h尚未在企微后台扣除（见单号/缺口台账）", 0),
            ],
            28,
        ),
        (_pad([("三、假期配置体检 & 近 12 个月红线临近与主管面谈预警", 9)], 7, 9), 26),
        (
            [
                ("预警类别", 3),
                ("员工姓名", 3),
                ("公司主体", 3),
                ("当前累计值", 3),
                ("制度红线", 3),
                ("责任部门", 3),
                ("建议动作", 3),
            ],
            28,
        ),
        (
            [
                ("月非公抵扣超2次", 7),
                ("【示例】小王", 4),
                ("维恩科仪", 4),
                ("当月 3 次(共5.5h)", 7),
                ("超 2 次须面谈", 4),
                ("直属主管", 4),
                ("安排合规关注面谈并留存记录（规则3.3）", 0),
            ],
            26,
        ),
        (
            [
                ("近12月打卡异常临红线", 6),
                ("【示例】赵同事", 4),
                ("维恩科仪", 4),
                ("近12月 3 次", 6),
                ("3次警告/6次解除", 4),
                ("人事部", 4),
                ("核实客观证据后按阶梯发书面警告并面谈（规则7.2）", 0),
            ],
            26,
        ),
    ]
    sheets.append(
        (
            "05_管理层与人事专项提示",
            _build_sheet_xml(
                s5_rows,
                cols5,
                merges=["A1:G1", "A2:G2", "A3:G3", "A6:G6", "A9:G9"],
                freeze_row=2,
            ),
        )
    )

    # ── Sheet 6: 06_数据与验钞留痕 ───────────────────────────────────────────
    cols6 = [28, 72]
    s6_rows = [
        (_pad([("06 数据同步、上期回刷与阶段 3 客观验钞留痕（证明报告真实可信）", 1)], 2, 1), 32),
        (
            [
                ("留痕核验项", 3),
                ("本期实测记录（示例）", 3),
            ],
            28,
        ),
        ([("年度基数底座状态", 5), ("2026 年度基数已建档（2026-01-01 至 2026-11-29），本期增量扩充完成", 0)], 26),
        ([("本期同步原始数据条数", 5), ("打卡流水 248 条｜假勤审批 19 张｜工作汇报 64 份｜实时假期余额 22 人", 0)], 26),
        ([("上期红黄灯回刷结果", 5), ("回刷上期未结案 6 条 → 自动清零销号 5 条｜超 5 工作日仍未清零 1 条（已升级标红）", 0)], 26),
        ([("阶段 2 大模型研判统计", 5), ("全绿灯纯代码放行 17 人（未调用大模型）｜送审疑难案卷 5 条｜平均查档 1.6 步（上限 4 步）", 0)], 26),
        ([("阶段 3 Python 客观验钞", 5), ("首次通过 4 条｜返工修复后通过 1 条（上限 2 轮）｜熔断转人工直审 0 条", 0)], 26),
        ([("只读安全审计证明", 5), ("本次全程仅调用只读查询接口，企微写操作调用次数 = 0", 8)], 26),
    ]
    sheets.append(
        (
            "06_数据与验钞留痕",
            _build_sheet_xml(s6_rows, cols6, merges=["A1:B1"], freeze_row=2),
        )
    )

    return sheets


def write_xlsx(out_path: str) -> None:
    sheets = build_workbook_sheets()
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        + "".join(
            f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            for i in range(1, len(sheets) + 1)
        )
        + "</Types>"
    )

    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )

    wb_sheets_xml = "".join(
        f'<sheet name="{escape(name)}" sheetId="{i}" r:id="rId{i}"/>'
        for i, (name, _) in enumerate(sheets, start=1)
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<sheets>{wb_sheets_xml}</sheets>"
        "</workbook>"
    )

    wb_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(
            f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
            for i in range(1, len(sheets) + 1)
        )
        + f'<Relationship Id="rId{len(sheets) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        + "</Relationships>"
    )

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels_xml)
        zf.writestr("xl/styles.xml", _build_styles_xml())
        for i, (_, xml_content) in enumerate(sheets, start=1):
            zf.writestr(f"xl/worksheets/sheet{i}.xml", xml_content)


def main() -> None:
    write_xlsx(OUT_XLSX)
    print(f"Wrote standard Excel template: {OUT_XLSX} ({os.path.getsize(OUT_XLSX)} bytes)")


if __name__ == "__main__":
    main()
