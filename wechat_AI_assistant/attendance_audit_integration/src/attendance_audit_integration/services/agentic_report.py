"""Slice 3 实现：阶段 4 固定 5 板块标准报表装配、Markdown/6 表 Excel 渲染与角色隔离。

严格按 `docs/report_templates/REPORT_TEMPLATE_SPEC.md` 渲染：
- 固定 5 大板块 Markdown 简报（基于 Jinja2 模板 `docs/report_templates/audit_report_template.md`）；
- 固定 6 张标准工作表 `.xlsx` 台账（纯标准库 OOXML 生成，零第三方重依赖）；
- 严格角色隔离：员工个人通知仅含本人黄/红灯，绝不泄露他人数据、内部熔断态或超 32h 调休催休。
"""
from __future__ import annotations

import html as html_lib
import re
import zipfile
from datetime import date, datetime
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from jinja2 import Environment, FileSystemLoader

from attendance_audit_integration.config import ROOT_DIR, settings
from attendance_audit_integration.schemas import (
    AnomalyCard,
    AuditTraceSummary,
    AuditTriggerType,
    CaseDossier,
    CaseVerdict,
    CompanySummaryRow,
    EmployeePeriodRow,
    RawEvidenceBundle,
    StandardAuditReport,
    TrafficLight,
)

TEMPLATE_DIR = ROOT_DIR / "docs" / "report_templates"
MARKDOWN_TEMPLATE_NAME = "audit_report_template.md"

_TRIGGER_LABELS: dict[AuditTriggerType, str] = {
    AuditTriggerType.WEEKLY_MONDAY: "每周一上周周审",
    AuditTriggerType.MONTHLY_25TH: "每月 25 日财务统一月审",
    AuditTriggerType.MANUAL: "手动即时审计",
}

_TRIGGER_NOTES: dict[AuditTriggerType, str] = {
    AuditTriggerType.WEEKLY_MONDAY: "上周周一至周日，含周末加班与出差",
    AuditTriggerType.MONTHLY_25TH: "上月 26 日至本月 25 日计薪周期",
    AuditTriggerType.MANUAL: "管理员手动指定核对区间",
}

_LIGHT_BADGES: dict[TrafficLight, str] = {
    TrafficLight.RED: "🔴 红灯",
    TrafficLight.YELLOW: "🟡 黄灯",
    TrafficLight.MANUAL_REVIEW: "🔧 验钞熔断·转人工直审",
    TrafficLight.GREEN: "🟢 正常",
}


def _anomaly_sort_key(card: AnomalyCard) -> tuple[int, date, str]:
    if card.light == TrafficLight.RED and not card.is_overdue_5d:
        rank = 0
    elif card.is_overdue_5d:
        rank = 1
    elif card.light == TrafficLight.YELLOW:
        rank = 2
    else:
        rank = 3
    return (rank, card.event_date, card.employee_name)


def _clean_rich_text(text: str) -> str:
    """清理企微汇报富文本中携带的 <div> / <br /> 标签及固定“温馨提示”模板废话，保留干净正文。"""
    if not text:
        return ""
    s = re.sub(r"(?i)<\s*br\s*/?\s*>", "\n", str(text))
    s = re.sub(r"(?i)</\s*(div|p|li)\s*>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = html_lib.unescape(s)
    # 剥离企微《现场每日10分钟工作报告》末尾固定提示语，避免多日汇报重复刷屏
    s = re.sub(r"温馨提示[：:][\s\S]*?确保以下内容准确无误[。.]?", "", s)
    lines = [ln.strip() for ln in s.splitlines()]
    compact = "\n".join(ln for ln in lines if ln)
    return compact


def _coerce_evidence(raw: Any) -> RawEvidenceBundle:
    if isinstance(raw, RawEvidenceBundle):
        ev = raw
    elif isinstance(raw, dict):
        ev = RawEvidenceBundle.model_validate(raw)
    else:
        ev = RawEvidenceBundle()
    return ev.model_copy(
        update={
            "raw_approval_reason": _clean_rich_text(ev.raw_approval_reason) or ev.raw_approval_reason,
            "raw_daily_report": _clean_rich_text(ev.raw_daily_report) or ev.raw_daily_report,
            "raw_morning_brief": _clean_rich_text(ev.raw_morning_brief) or ev.raw_morning_brief,
        }
    )


def _coerce_light(raw: Any) -> TrafficLight:
    if isinstance(raw, TrafficLight):
        return raw
    s = str(raw or "yellow").lower()
    for member in TrafficLight:
        if member.value == s:
            return member
    return TrafficLight.YELLOW


def assemble_standard_report(
    audit_year: int,
    trigger_type: AuditTriggerType,
    period_code: str,
    period_start: date,
    period_end: date,
    baseline_as_of: date,
    generated_at: datetime,
    hard_rules_result: dict[str, Any],
    dossiers: list[CaseDossier],
    verdicts: list[CaseVerdict],
    alert_refresh_result: dict[str, Any],
    trace: AuditTraceSummary,
) -> StandardAuditReport:
    """将阶段 1–3 输出合并为严格强类型的 5 板块 StandardAuditReport。"""
    employee_rows: list[EmployeePeriodRow] = list(hard_rules_result.get("employee_rows") or [])
    emp_by_name = {r.name: r for r in employee_rows}
    emp_by_uid = {r.wecom_userid: r for r in employee_rows}
    dossier_by_id = {d.case_id: d for d in dossiers}

    anomalies: list[AnomalyCard] = []

    # 1. 收纳阶段 2/3 非绿灯裁决（绿灯绝不混入异常清单）
    for v in verdicts:
        if v.light == TrafficLight.GREEN:
            continue
        dossier = dossier_by_id.get(v.case_id)
        emp_row = emp_by_name.get(v.employee_name)
        company = (
            dossier.company_name
            if dossier
            else (emp_row.company_name if emp_row else settings.DEFAULT_COMPANY_B)
        )
        dept = dossier.department if dossier else (emp_row.dept if emp_row else "")
        evidence = _coerce_evidence(dossier.raw_evidence) if dossier else RawEvidenceBundle()
        anomalies.append(
            AnomalyCard(
                badge=_LIGHT_BADGES[v.light],
                light=v.light,
                employee_name=v.employee_name,
                company_name=company,
                department=dept,
                event_date=v.event_date,
                category_title=v.category_title,
                rule_id=v.rule_id,
                is_overdue_5d=False,
                evidence=evidence,
                verdict_reason=v.verdict_reason,
                action_owner=v.action_owner,
                recommended_action=v.recommended_action,
                clearance_deadline=v.clearance_deadline,
            )
        )

    # 2. 收纳阶段 1 纯代码硬算异常（疑似旷工 / 单侧缺卡 / 定位异常 / 审批流程不合规）
    for h in hard_rules_result.get("hard_anomalies") or []:
        h_light = _coerce_light(h.get("light", "yellow"))
        h_date = h.get("event_date")
        if isinstance(h_date, str):
            h_date = date.fromisoformat(h_date)
        anomalies.append(
            AnomalyCard(
                badge=_LIGHT_BADGES[h_light],
                light=h_light,
                employee_name=str(h.get("employee_name") or ""),
                company_name=str(h.get("company_name") or settings.DEFAULT_COMPANY_B),
                department=str(h.get("department") or ""),
                event_date=h_date or period_start,
                category_title=str(h.get("category_title") or ""),
                rule_id=str(h.get("rule_id") or ""),
                is_overdue_5d=False,
                evidence=_coerce_evidence(h.get("evidence")),
                verdict_reason=str(h.get("verdict_reason") or ""),
                action_owner=str(h.get("action_owner") or ""),
                recommended_action=str(h.get("recommended_action") or ""),
                clearance_deadline=str(h.get("clearance_deadline") or ""),
            )
        )

    # 3. 收纳上期超 5 工作日未清零遗留项
    overdue_items = list(alert_refresh_result.get("overdue_5d") or [])
    for item in overdue_items:
        emp_name = str(item.get("employee_name") or "")
        emp_uid = str(item.get("wecom_userid") or "")
        emp_row = emp_by_uid.get(emp_uid) or emp_by_name.get(emp_name)
        company = str(
            item.get("company_name")
            or (emp_row.company_name if emp_row else settings.DEFAULT_COMPANY_B)
        )
        dept = str(item.get("department") or (emp_row.dept if emp_row else ""))
        ev_date = item.get("event_date")
        if isinstance(ev_date, str):
            ev_date = date.fromisoformat(ev_date)
        anomalies.append(
            AnomalyCard(
                badge="⚠️ 超5日未清",
                light=_coerce_light(item.get("light", "yellow")),
                employee_name=emp_name,
                company_name=company,
                department=dept,
                event_date=ev_date or period_start,
                category_title=str(item.get("category_title") or "上期异常超 5 工作日未清零"),
                rule_id=str(item.get("rule_id") or "7.4"),
                is_overdue_5d=True,
                evidence=_coerce_evidence(item.get("evidence")),
                verdict_reason=str(item.get("verdict_reason") or "超过 5 个工作日尚未补证核销。"),
                action_owner=str(item.get("action_owner") or f"{emp_name} / 人事"),
                recommended_action=str(item.get("recommended_action") or "请尽快补交证明或由人事核实"),
                clearance_deadline=str(item.get("clearance_deadline") or "已超期"),
            )
        )

    anomalies.sort(key=_anomaly_sort_key)

    # 3. 按签约主体汇总 CompanySummaryRow（绝不混算）
    companies_order: list[str] = [settings.DEFAULT_COMPANY_A, settings.DEFAULT_COMPANY_B]
    for r in employee_rows:
        if r.company_name and r.company_name not in companies_order:
            companies_order.append(r.company_name)

    cleared_items = list(alert_refresh_result.get("cleared") or [])
    summaries: list[CompanySummaryRow] = []
    for comp in companies_order:
        c_rows = [r for r in employee_rows if r.company_name == comp]
        c_anoms = [a for a in anomalies if a.company_name == comp]
        red_names = {a.employee_name for a in c_anoms if a.light == TrafficLight.RED}
        yellow_names = {
            a.employee_name
            for a in c_anoms
            if a.light == TrafficLight.YELLOW and a.employee_name not in red_names
        }
        manual_names = {
            a.employee_name
            for a in c_anoms
            if a.light == TrafficLight.MANUAL_REVIEW
            and a.employee_name not in red_names
            and a.employee_name not in yellow_names
        }
        non_green = red_names | yellow_names | manual_names
        green_cnt = sum(1 for r in c_rows if r.name not in non_green)

        c_cleared = sum(
            1
            for cl in cleared_items
            if (
                cl.get("company_name") == comp
                or (
                    emp_by_uid.get(str(cl.get("wecom_userid") or ""))
                    and emp_by_uid[str(cl.get("wecom_userid") or "")].company_name == comp
                )
            )
        )
        c_overdue = sum(1 for a in c_anoms if a.is_overdue_5d)

        summaries.append(
            CompanySummaryRow(
                company_name=comp,
                headcount=len(c_rows),
                green_count=green_cnt,
                yellow_count=len(yellow_names),
                red_count=len(red_names),
                cleared_prev_count=c_cleared,
                overdue_5d_count=c_overdue,
                ot_weekday_h=round(sum(r.ot_weekday_h for r in c_rows), 2),
                ot_weekend_h=round(sum(r.ot_weekend_h for r in c_rows), 2),
                ot_holiday_h=round(sum(r.ot_holiday_h for r in c_rows), 2),
                trip_days=round(sum(r.trip_days for r in c_rows), 2),
                allowance_total_yuan=round(
                    sum(r.subsidy_yuan + r.meal_yuan + r.high_temp_yuan for r in c_rows), 2
                ),
            )
        )

    return StandardAuditReport(
        audit_year=audit_year,
        trigger_type=trigger_type,
        audit_type_label=_TRIGGER_LABELS[trigger_type],
        period_code=period_code,
        period_start=period_start,
        period_end=period_end,
        baseline_as_of=baseline_as_of,
        generated_at=generated_at,
        company_summaries=summaries,
        anomalies=anomalies,
        employee_rows=employee_rows,
        comp_over_32h=list(hard_rules_result.get("comp_over_32h") or []),
        quota_diffs=list(hard_rules_result.get("quota_diffs") or []),
        resigned_leftovers=list(hard_rules_result.get("resigned_leftovers") or []),
        vacation_config_issues=list(hard_rules_result.get("vacation_config_issues") or []),
        interview_list=list(hard_rules_result.get("interview_list") or []),
        missing_daily_reports=list(hard_rules_result.get("missing_daily_reports") or []),
        rolling_12m_warnings=list(hard_rules_result.get("rolling_12m_warnings") or []),
        trace=trace,
    )


def render_markdown_report(report: StandardAuditReport) -> str:
    """按固定 Jinja2 模板渲染 5 大板块 Markdown 简报，零未渲染变量残留。"""
    env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)), autoescape=False)
    tpl = env.get_template(MARKDOWN_TEMPLATE_NAME)

    total = CompanySummaryRow(
        company_name="两司合计",
        headcount=sum(s.headcount for s in report.company_summaries),
        green_count=sum(s.green_count for s in report.company_summaries),
        yellow_count=sum(s.yellow_count for s in report.company_summaries),
        red_count=sum(s.red_count for s in report.company_summaries),
        cleared_prev_count=sum(s.cleared_prev_count for s in report.company_summaries),
        overdue_5d_count=sum(s.overdue_5d_count for s in report.company_summaries),
        ot_weekday_h=round(sum(s.ot_weekday_h for s in report.company_summaries), 2),
        ot_weekend_h=round(sum(s.ot_weekend_h for s in report.company_summaries), 2),
        ot_holiday_h=round(sum(s.ot_holiday_h for s in report.company_summaries), 2),
        trip_days=round(sum(s.trip_days for s in report.company_summaries), 2),
        allowance_total_yuan=round(sum(s.allowance_total_yuan for s in report.company_summaries), 2),
    )

    anomalies_ctx = [
        {
            "badge": a.badge,
            "employee_name": a.employee_name,
            "company_name": a.company_name,
            "department": a.department,
            "event_date": a.event_date.isoformat(),
            "category_title": a.category_title,
            "rule_id": a.rule_id,
            "raw_punches": a.evidence.raw_punches,
            "raw_approval_no": a.evidence.raw_approval_no or "无对应已批单据",
            "raw_approval_type": a.evidence.raw_approval_type or "—",
            "raw_approval_status": a.evidence.raw_approval_status or "—",
            "raw_approval_submit_time": a.evidence.raw_approval_submit_time or "—",
            "raw_approval_range": a.evidence.raw_approval_range or "—",
            "raw_approval_nodes": a.evidence.raw_approval_nodes or "—",
            "raw_approval_reason": a.evidence.raw_approval_reason or "（无）",
            "raw_form_fields": a.evidence.raw_form_fields or "",
            "raw_daily_report": a.evidence.raw_daily_report or "未提交",
            "raw_service_report": a.evidence.raw_service_report or "不适用 / 未提交",
            "raw_morning_brief": a.evidence.raw_morning_brief or "无",
            "verdict_reason": a.verdict_reason,
            "action_owner": a.action_owner,
            "recommended_action": a.recommended_action,
            "clearance_deadline": a.clearance_deadline or "—",
        }
        for a in report.anomalies
    ]

    entity_ledgers = []
    for comp in (settings.DEFAULT_COMPANY_A, settings.DEFAULT_COMPANY_B):
        rows_ctx = []
        for r in report.employee_rows:
            if r.company_name != comp:
                continue
            ann_diff = round(r.expected_annual_h - r.live_annual_h, 2)
            cmp_diff = round(r.expected_comp_h - r.live_comp_h, 2)
            trip_str = (
                f"{r.trip_days}天｜补{r.subsidy_yuan}/饭{r.meal_yuan}/温{r.high_temp_yuan}"
                if r.trip_days > 0
                or (r.subsidy_yuan + r.meal_yuan + r.high_temp_yuan) > 0
                else "无"
            )
            rows_ctx.append(
                {
                    "name": r.name,
                    "dept": r.dept,
                    "role_tag": r.role_tag,
                    "expected_days": r.expected_days,
                    "actual_days": r.actual_days,
                    "reports_compare": (
                        f"{r.actual_reports}/{r.expected_reports}"
                        if r.expected_reports > 0
                        else "免交"
                    ),
                    "leave_breakdown": (
                        f"{r.annual_leave_h}/{r.comp_leave_h}/{r.sick_leave_h}/{r.personal_leave_h}/{r.other_leave_h}"
                    ),
                    "deducted_h": r.deducted_h,
                    "unpaid_absence_h": r.unpaid_absence_h,
                    "suspected_absent_days": r.suspected_absent_days,
                    "ot_breakdown": f"{r.ot_weekday_h}/{r.ot_weekend_h}/{r.ot_holiday_h}",
                    "trip_and_allowance": trip_str,
                    "quota_compare": (
                        f"年{r.expected_annual_h}/{r.live_annual_h}({ann_diff}) "
                        f"调{r.expected_comp_h}/{r.live_comp_h}({cmp_diff})"
                    ),
                    "status_badge": r.status_badge,
                }
            )
        entity_ledgers.append({"company_name": comp, "rows": rows_ctx})

    ctx = {
        "audit_type_label": report.audit_type_label,
        "period_code": report.period_code,
        "audit_year": report.audit_year,
        "baseline_as_of": report.baseline_as_of.isoformat(),
        "period_start": report.period_start.isoformat(),
        "period_end": report.period_end.isoformat(),
        "period_days_note": _TRIGGER_NOTES[report.trigger_type],
        "generated_at": report.generated_at.strftime("%Y-%m-%d %H:%M:%S"),
        "company_summaries": [s.model_dump() for s in report.company_summaries],
        "total": total.model_dump(),
        "anomalies": anomalies_ctx,
        "entity_ledgers": entity_ledgers,
        "comp_over_32h": [c.model_dump() for c in report.comp_over_32h],
        "quota_diffs": [d.model_dump() for d in report.quota_diffs],
        "health": {
            "resigned_leftovers": "；".join(report.resigned_leftovers) or "无",
            "vacation_config_issues": "；".join(report.vacation_config_issues) or "无",
            "interview_list": "；".join(report.interview_list) or "无",
            "missing_daily_reports": "；".join(report.missing_daily_reports) or "全员已齐",
            "rolling_12m_warnings": "；".join(report.rolling_12m_warnings) or "无",
        },
        "trace": report.trace.model_dump(),
        "data_gaps": list(report.data_gaps),
    }
    return tpl.render(**ctx)


# ── 纯标准库 OOXML (.xlsx) 6 表固定模板渲染器 ─────────────────────────────────

def _col_letter(idx_1based: int) -> str:
    res = ""
    n = idx_1based
    while n > 0:
        n, rem = divmod(n - 1, 26)
        res = chr(65 + rem) + res
    return res


def _styles_xml() -> str:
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


def _pad(
    cells: list[tuple[str | int | float, int]], total_cols: int, style: int
) -> list[tuple[str | int | float, int]]:
    out = list(cells)
    while len(out) < total_cols:
        out.append(("", style))
    return out


def _sheet_xml(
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
        f'<pane ySplit="{freeze_row}" topLeftCell="A{freeze_row + 1}" '
        f'activePane="bottomLeft" state="frozen"/>'
        f"</sheetView></sheetViews>"
        if freeze_row > 0
        else '<sheetViews><sheetView workbookViewId="0"/></sheetViews>'
    )
    rows_xml: list[str] = []
    for r_idx, (cells, height) in enumerate(rows, start=1):
        c_parts: list[str] = []
        for c_idx, (val, style_id) in enumerate(cells, start=1):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                c_parts.append(f'<c r="{ref}" s="{style_id}"><v>{val}</v></c>')
            else:
                text = escape(str(val))
                c_parts.append(
                    f'<c r="{ref}" t="inlineStr" s="{style_id}">'
                    f'<is><t xml:space="preserve">{text}</t></is></c>'
                )
        rows_xml.append(
            f'<row r="{r_idx}" ht="{height}" customHeight="1">{"".join(c_parts)}</row>'
        )

    merge_xml = (
        f'<mergeCells count="{len(merges)}">'
        + "".join(f'<mergeCell ref="{m}"/>' for m in merges)
        + "</mergeCells>"
        if merges
        else ""
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"{sheet_views}<cols>{cols_xml}</cols>"
        f'<sheetData>{"".join(rows_xml)}</sheetData>{merge_xml}</worksheet>'
    )


def _build_detail_sheet(title: str, note: str, rows: list[EmployeePeriodRow]) -> str:
    cols = [13, 14, 15, 10, 10, 12, 9, 9, 9, 9, 9, 13, 13, 11, 12, 12, 12, 24, 26, 16]
    headers = [
        ("员工姓名", 3), ("部门", 3), ("身份标签", 3), ("应出勤(天)", 3), ("实出勤(天)", 3),
        ("日报(实/应)", 3),
        ("年假(h)", 3), ("调休假(h)", 3), ("病假(h)", 3), ("事假(h)", 3), ("其他假(h)", 3),
        ("本月非公抵扣(≤4h)", 3), ("建议无酬缺勤(h)", 3), ("疑似旷工(天)", 3),
        ("平日加班150%(h)", 3), ("周末调休加班(h)", 3), ("法定加班300%(h)", 3),
        ("出差与补助/饭补/高温建议(元)", 3), ("应有 vs 现网余额(年假/调休差额)", 3), ("本期灯号", 3),
    ]
    data_rows: list[tuple[list[tuple[str | int | float, int]], float]] = [
        (_pad([(title, 1)], 20, 1), 32),
        (_pad([(note, 2)], 20, 2), 24),
        (headers, 36),
    ]
    for r in rows:
        ann_d = round(r.expected_annual_h - r.live_annual_h, 2)
        cmp_d = round(r.expected_comp_h - r.live_comp_h, 2)
        trip_txt = (
            f"出差{r.trip_days}天｜补{r.subsidy_yuan}/饭{r.meal_yuan}/温{r.high_temp_yuan}"
            if r.trip_days > 0 or (r.subsidy_yuan + r.meal_yuan + r.high_temp_yuan) > 0
            else "无"
        )
        quota_txt = (
            f"年{r.expected_annual_h}/{r.live_annual_h}({ann_d}) "
            f"调{r.expected_comp_h}/{r.live_comp_h}({cmp_d})"
        )
        rpt_txt = (
            f"{r.actual_reports}/{r.expected_reports}"
            if r.expected_reports > 0
            else "免交"
        )
        badge_style = 6 if "红" in r.status_badge else (7 if "黄" in r.status_badge else 8)
        data_rows.append(
            (
                [
                    (r.name, 4), (r.dept, 4), (r.role_tag, 4), (r.expected_days, 4),
                    (r.actual_days, 4), (rpt_txt, 4), (r.annual_leave_h, 4), (r.comp_leave_h, 4),
                    (r.sick_leave_h, 4), (r.personal_leave_h, 4), (r.other_leave_h, 4), (r.deducted_h, 4),
                    (r.unpaid_absence_h, 4), (r.suspected_absent_days, 4),
                    (r.ot_weekday_h, 4), (r.ot_weekend_h, 4), (r.ot_holiday_h, 4),
                    (trip_txt, 0), (quota_txt, 0), (r.status_badge, badge_style),
                ],
                28,
            )
        )
    return _sheet_xml(data_rows, cols, merges=["A1:T1", "A2:T2"], freeze_row=3)


def render_excel_report(report: StandardAuditReport, out_path: Path) -> Path:
    """按固定 6 张工作表结构生成真实合法 `.xlsx` 台账。"""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Sheet 1: 01_本期总览看板
    s1_cols = [24, 10, 10, 12, 12, 12, 13, 14, 14, 14, 12, 18]
    s1_rows: list[tuple[list[tuple[str | int | float, int]], float]] = [
        (_pad([(f"考勤审计报告 — 01 本期总览看板（{report.audit_type_label} · {report.period_code}）", 1)], 12, 1), 32),
        (
            _pad(
                [
                    (
                        f"年度：{report.audit_year}（基数截止 {report.baseline_as_of}）｜"
                        f"区间：{report.period_start} 至 {report.period_end}｜"
                        f"生成：{report.generated_at.strftime('%Y-%m-%d %H:%M:%S')}｜只读审计",
                        2,
                    )
                ],
                12,
                2,
            ),
            24,
        ),
        (
            [
                ("签约公司主体", 3), ("在职人数", 3), ("绿灯人数", 3), ("黄灯待补证", 3),
                ("红灯待复核", 3), ("上期已清零", 3), ("超5日未清零", 3), ("平日加班150%(h)", 3),
                ("周末调休(h)", 3), ("法定加班300%(h)", 3), ("出差总天数", 3),
                ("补贴/饭补/高温建议(元)", 3),
            ],
            34,
        ),
    ]
    for s in report.company_summaries:
        s1_rows.append(
            (
                [
                    (s.company_name, 0), (s.headcount, 4), (s.green_count, 8),
                    (s.yellow_count, 7), (s.red_count, 6), (s.cleared_prev_count, 4),
                    (s.overdue_5d_count, 6 if s.overdue_5d_count else 4),
                    (s.ot_weekday_h, 4), (s.ot_weekend_h, 4), (s.ot_holiday_h, 4),
                    (s.trip_days, 4), (s.allowance_total_yuan, 4),
                ],
                26,
            )
        )
    s1_rows.append(
        (
            [
                ("两司合计", 5),
                (sum(s.headcount for s in report.company_summaries), 5),
                (sum(s.green_count for s in report.company_summaries), 5),
                (sum(s.yellow_count for s in report.company_summaries), 5),
                (sum(s.red_count for s in report.company_summaries), 5),
                (sum(s.cleared_prev_count for s in report.company_summaries), 5),
                (sum(s.overdue_5d_count for s in report.company_summaries), 5),
                (round(sum(s.ot_weekday_h for s in report.company_summaries), 2), 5),
                (round(sum(s.ot_weekend_h for s in report.company_summaries), 2), 5),
                (round(sum(s.ot_holiday_h for s in report.company_summaries), 2), 5),
                (round(sum(s.trip_days for s in report.company_summaries), 2), 5),
                (round(sum(s.allowance_total_yuan for s in report.company_summaries), 2), 5),
            ],
            28,
        )
    )

    # Sheet 2: 02_异常案卷与原始证据
    s2_cols = [12, 11, 16, 14, 12, 20, 28, 34, 32, 30, 28, 14]
    s2_rows: list[tuple[list[tuple[str | int | float, int]], float]] = [
        (_pad([("02 高优先级异常案卷与原始证据（红灯 → 超5日未清零 → 黄灯 → 熔断转人工）", 1)], 12, 1), 32),
        (_pad([("每条异常均附完整原始打卡、企微审批单号与事由原文、现场/每日日报与晨会摘录。", 2)], 12, 2), 24),
        (
            [
                ("灯号状态", 3), ("员工姓名", 3), ("公司主体", 3), ("部门", 3), ("异常日期", 3),
                ("异常类别与规则号", 3), ("原始打卡记录", 3), ("原始审批记录（单号/节点/事由）", 3),
                ("原始汇报与晨会摘录", 3), ("系统判定理由", 3), ("建议人工处理动作", 3),
                ("清零截止日", 3),
            ],
            34,
        ),
    ]
    for a in report.anomalies:
        ev = a.evidence
        app_txt = (
            f"单号 {ev.raw_approval_no or '无'}｜{ev.raw_approval_type}｜{ev.raw_approval_status}｜"
            f"节点：{ev.raw_approval_nodes or '—'}｜事由：{ev.raw_approval_reason or '（无）'}"
        )
        rpt_txt = (
            f"日报：{ev.raw_daily_report}｜服务报告：{ev.raw_service_report}｜"
            f"晨会：{ev.raw_morning_brief}"
        )
        st_id = 6 if (a.light == TrafficLight.RED or a.is_overdue_5d) else 7
        s2_rows.append(
            (
                [
                    (a.badge, st_id), (a.employee_name, 4), (a.company_name, 4),
                    (a.department, 4), (a.event_date.isoformat(), 4),
                    (f"{a.category_title}（规则{a.rule_id}）", 0), (ev.raw_punches, 0),
                    (app_txt, 0), (rpt_txt, 0), (a.verdict_reason, 0),
                    (f"{a.action_owner}：{a.recommended_action}", 0),
                    (a.clearance_deadline or "—", 4),
                ],
                64,
            )
        )

    # Sheet 3 & 4: Dual-entity detail sheets
    palmary_rows = [r for r in report.employee_rows if r.company_name == settings.DEFAULT_COMPANY_A]
    wissentek_rows = [r for r in report.employee_rows if r.company_name == settings.DEFAULT_COMPANY_B]

    # Sheet 5: 05_管理层与人事专项提示
    s5_cols = [16, 16, 14, 14, 14, 14, 42]
    s5_rows: list[tuple[list[tuple[str | int | float, int]], float]] = [
        (_pad([("05 管理层与人事专项提示（仅内部可见，严禁发员工本人）", 1)], 7, 1), 32),
        (_pad([("含调休超 32h 名单（仅推项目经理）、企微余额差异表、假期体检与近 12 个月预警。", 10)], 7, 10), 24),
        (_pad([("一、调休余额超过 32 小时（4天）名单", 9)], 7, 9), 26),
        (
            [
                ("员工姓名", 3), ("公司主体", 3), ("部门", 3), ("当前调休(h)", 3),
                ("折合天数", 3), ("对接项目经理", 3), ("说明", 3),
            ],
            28,
        ),
    ]
    for c in report.comp_over_32h:
        s5_rows.append(
            (
                [
                    (c.name, 4), (c.company, 4), (c.dept, 4), (c.balance_h, 7),
                    (c.balance_days, 7), (c.pm_owner, 4), ("仅推项目经理与管理层，严禁发本人", 0),
                ],
                26,
            )
        )
    diff_sec_row = len(s5_rows) + 1
    s5_rows.append((_pad([("二、企微假期余额双向对账差异表（供人事后台核对调整）", 9)], 7, 9), 26))
    s5_rows.append(
        (
            [
                ("员工姓名", 3), ("公司主体", 3), ("假期类型", 3), ("应有余额(h)", 3),
                ("企微现网(h)", 3), ("差额(h)", 3), ("差异线索与单号", 3),
            ],
            28,
        )
    )
    for d in report.quota_diffs:
        s5_rows.append(
            (
                [
                    (d.name, 4), (d.company, 4), (d.leave_type, 4), (d.expected_h, 4),
                    (d.wecom_live_h, 4), (d.diff_h, 6), (d.reason_and_sp_nos, 0),
                ],
                26,
            )
        )
    health_sec_row = len(s5_rows) + 1
    s5_rows.append((_pad([("三、假期体检与近 12 个月红线/面谈预警", 9)], 7, 9), 26))
    for lbl, vals in (
        ("离职残留余额", report.resigned_leftovers),
        ("假期配置异常", report.vacation_config_issues),
        ("月抵扣超2次面谈名单", report.interview_list),
        ("缺交日常工作日报名单", report.missing_daily_reports),
        ("近12月红线预警", report.rolling_12m_warnings),
    ):
        s5_rows.append((_pad([(lbl, 5), ("；".join(vals) or "无", 0)], 7, 0), 26))

    # Sheet 6: 06_数据与验钞留痕
    tr = report.trace
    s6_cols = [28, 72]
    s6_rows: list[tuple[list[tuple[str | int | float, int]], float]] = [
        (_pad([("06 数据同步、上期回刷与阶段 3 客观验钞留痕", 1)], 2, 1), 32),
        ([("核验维度", 3), ("本期实测统计", 3)], 28),
        ([("年度基数底座状态", 5), (tr.baseline_status, 0)], 26),
        (
            [
                ("本期拉取数据量", 5),
                (
                    f"打卡 {tr.punch_count} 条｜审批 {tr.approval_count} 张｜"
                    f"汇报 {tr.journal_count} 份｜实时余额 {tr.quota_count} 人",
                    0,
                ),
            ],
            26,
        ),
        (
            [
                ("上期红黄灯回刷", 5),
                (
                    f"回刷 {tr.prev_open_total} 条 → 清零 {tr.prev_cleared} 条｜"
                    f"未清 {tr.prev_still_open} 条（超 5 工作日 {tr.prev_overdue_5d} 条）",
                    0,
                ),
            ],
            26,
        ),
        (
            [
                ("阶段 2 大模型研判", 5),
                (
                    f"送审 {tr.llm_case_count} 条（纯代码绿灯跳过 {tr.auto_green_count} 人）｜"
                    f"平均查档 {tr.avg_tool_steps} 步（上限 4 步）",
                    0,
                ),
            ],
            26,
        ),
        (
            [
                ("阶段 3 客观验钞", 5),
                (
                    f"首轮通过 {tr.verify_pass_first} 条｜返工修复通过 {tr.verify_pass_retry} 条｜"
                    f"局部熔断转人工 {tr.verify_circuit_break} 条",
                    0,
                ),
            ],
            26,
        ),
        ([("只读安全声明", 5), ("全程仅调用企微只读接口，写操作调用次数 = 0", 8)], 26),
    ]

    sheets: list[tuple[str, str]] = [
        ("01_本期总览看板", _sheet_xml(s1_rows, s1_cols, ["A1:L1", "A2:L2"], 3)),
        ("02_异常案卷与原始证据", _sheet_xml(s2_rows, s2_cols, ["A1:L1", "A2:L2"], 3)),
        (
            "03_逐人明细_帕莫瑞",
            _build_detail_sheet(
                f"03 全员逐人明细台账 — {settings.DEFAULT_COMPANY_A}",
                "与维恩科仪物理分表核算，补贴与无酬缺勤均为建议值。",
                palmary_rows,
            ),
        ),
        (
            "04_逐人明细_维恩科仪",
            _build_detail_sheet(
                f"04 全员逐人明细台账 — {settings.DEFAULT_COMPANY_B}",
                "与帕莫瑞物理分表核算，补贴与无酬缺勤均为建议值。",
                wissentek_rows,
            ),
        ),
        (
            "05_管理层与人事专项提示",
            _sheet_xml(
                s5_rows,
                s5_cols,
                [
                    "A1:G1",
                    "A2:G2",
                    "A3:G3",
                    f"A{diff_sec_row}:G{diff_sec_row}",
                    f"A{health_sec_row}:G{health_sec_row}",
                ],
                2,
            ),
        ),
        ("06_数据与验钞留痕", _sheet_xml(s6_rows, s6_cols, ["A1:B1"], 2)),
    ]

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
    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        "<sheets>"
        + "".join(
            f'<sheet name="{escape(name)}" sheetId="{i}" r:id="rId{i}"/>'
            for i, (name, _) in enumerate(sheets, start=1)
        )
        + "</sheets></workbook>"
    )
    wb_rels = (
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
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/styles.xml", _styles_xml())
        for i, (_, xml_str) in enumerate(sheets, start=1):
            zf.writestr(f"xl/worksheets/sheet{i}.xml", xml_str)

    return out_path


def filter_employee_personal_notices(
    report: StandardAuditReport,
) -> dict[str, list[AnomalyCard]]:
    """严格角色隔离：每位员工仅收到属于本人的黄/红灯卡片，绝不发他人数据、熔断态或超 32h 催休。"""
    grouped: dict[str, list[AnomalyCard]] = {}
    for card in report.anomalies:
        if card.light not in (TrafficLight.YELLOW, TrafficLight.RED):
            continue
        grouped.setdefault(card.employee_name, []).append(card)
    return grouped


def _pdf_safe(text: str) -> str:
    """转义 ReportLab Paragraph 标记并替换彩色 Emoji 为清晰中文标签，避免方框乱码。"""
    cleaned = (
        str(text or "")
        .replace("🔴 红灯", "[红灯]")
        .replace("🟡 黄灯", "[黄灯]")
        .replace("🟢 正常", "[正常]")
        .replace("⚠️ 超5日未清", "[超5日未清]")
        .replace("🔧 验钞熔断·转人工直审", "[转人工直审]")
        .replace("🔴", "[红灯]")
        .replace("🟡", "[黄灯]")
        .replace("🟢", "[正常]")
        .replace("⚠️", "[超期]")
        .replace("🔧", "[转人工]")
    )
    return escape(cleaned).replace("\n", "<br/>")


def _register_cjk_font() -> str:
    """优先注册并子集嵌入本机/容器真实中文字体（保证所有 PDF 阅读器 100% 清晰可见）。"""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfbase.ttfonts import TTFont

    registered = set(pdfmetrics.getRegisteredFontNames())
    if "AttendanceCJK" in registered:
        return "AttendanceCJK"

    font_candidates: list[tuple[str, int | None]] = [
        ("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc", 0),
        ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 0),
        ("/System/Library/Fonts/STHeiti Light.ttc", 0),
        ("/System/Library/Fonts/STHeiti Medium.ttc", 0),
        ("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", None),
    ]
    for path_str, sub_idx in font_candidates:
        if Path(path_str).is_file():
            try:
                if sub_idx is not None:
                    pdfmetrics.registerFont(TTFont("AttendanceCJK", path_str, subfontIndex=sub_idx))
                else:
                    pdfmetrics.registerFont(TTFont("AttendanceCJK", path_str))
                return "AttendanceCJK"
            except Exception:
                continue

    fallback = "STSong-Light"
    if fallback not in registered:
        pdfmetrics.registerFont(UnicodeCIDFont(fallback))
    return fallback


def render_pdf_report(report: StandardAuditReport, out_path: Path) -> Path:
    """按固定 5 板块标准模板渲染中文 PDF 审计报告（A4 横向，真实嵌入中文字体）。"""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    font_name = _register_cjk_font()

    s_title = ParagraphStyle(
        "PdfTitle", fontName=font_name, fontSize=16, leading=22, textColor=colors.HexColor("#0F172A")
    )
    s_meta = ParagraphStyle(
        "PdfMeta", fontName=font_name, fontSize=9, leading=13, textColor=colors.HexColor("#475569")
    )
    s_h2 = ParagraphStyle(
        "PdfH2",
        fontName=font_name,
        fontSize=12,
        leading=17,
        spaceBefore=10,
        spaceAfter=4,
        textColor=colors.HexColor("#1E3A8A"),
    )
    s_cell = ParagraphStyle(
        "PdfCell", fontName=font_name, fontSize=8, leading=11, textColor=colors.HexColor("#1E293B")
    )
    s_hdr = ParagraphStyle(
        "PdfHdr", fontName=font_name, fontSize=8, leading=11, textColor=colors.white
    )
    s_card = ParagraphStyle(
        "PdfCard", fontName=font_name, fontSize=8.5, leading=12.5, textColor=colors.HexColor("#1E293B")
    )

    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title=f"Attendance Audit Report ({report.period_code})",
    )

    story: list[Any] = []
    story.append(
        Paragraph(
            _pdf_safe(f"帕莫瑞 & 维恩科仪 考勤审计报告（{report.audit_type_label} · {report.period_code}）"),
            s_title,
        )
    )
    story.append(
        Paragraph(
            _pdf_safe(
                f"统计年度：{report.audit_year} 年（年度基数：{report.audit_year}-01-01 至 {report.baseline_as_of}）"
                f" ｜ 本期区间：{report.period_start} 至 {report.period_end}"
                f" ｜ 生成时间：{report.generated_at.strftime('%Y-%m-%d %H:%M:%S')}"
                " ｜ 模式：100% 只读审计（绝不自动改写企业微信）"
            ),
            s_meta,
        )
    )
    if report.data_gaps:
        gap_html = "<br/>".join(f"· {_pdf_safe(g)}" for g in report.data_gaps[:20])
        gap_tbl = Table(
            [[Paragraph(
                f"<b>⛔ 数据不完整：本期企业微信有 {len(report.data_gaps)} 处数据拉取失败，"
                f"以下结论不能直接用于核算工资、补贴或处分；本次未推进年度基数与抵扣账本。</b><br/>{gap_html}",
                s_card,
            )]],
            colWidths=[750],
        )
        gap_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FEE2E2")),
                    ("BOX", (0, 0), (-1, -1), 1.2, colors.HexColor("#DC2626")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(Spacer(1, 3 * mm))
        story.append(gap_tbl)
    story.append(Spacer(1, 5 * mm))

    def _styled_table(data: list[list[Any]], col_widths: list[float]) -> Table:
        tbl = Table(data, colWidths=col_widths, repeatRows=1)
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        return tbl

    def _pdf_clip(text: str, limit: int = 650) -> str:
        s = str(text or "")
        if len(s) <= limit:
            return s
        return s[:limit] + "…（完整原文见同名 Excel/MD 归档）"

    # ── 板块一：本期总览看板 ──────────────────────────────────────────────────
    story.append(Paragraph("一、本期总览看板", s_h2))
    sum_headers = [
        Paragraph(_pdf_safe(h), s_hdr)
        for h in [
            "签约公司主体", "在职", "绿灯", "黄灯", "红灯", "上期清零",
            "超5日未清", "平日加班(h)", "周末调休(h)", "法定加班(h)", "出差(天)", "补贴建议(元)",
        ]
    ]
    sum_rows: list[list[Any]] = [sum_headers]
    for s in report.company_summaries:
        sum_rows.append(
            [
                Paragraph(_pdf_safe(s.company_name), s_cell),
                Paragraph(str(s.headcount), s_cell),
                Paragraph(str(s.green_count), s_cell),
                Paragraph(str(s.yellow_count), s_cell),
                Paragraph(str(s.red_count), s_cell),
                Paragraph(str(s.cleared_prev_count), s_cell),
                Paragraph(str(s.overdue_5d_count), s_cell),
                Paragraph(str(s.ot_weekday_h), s_cell),
                Paragraph(str(s.ot_weekend_h), s_cell),
                Paragraph(str(s.ot_holiday_h), s_cell),
                Paragraph(str(s.trip_days), s_cell),
                Paragraph(str(s.allowance_total_yuan), s_cell),
            ]
        )
    sum_rows.append(
        [
            Paragraph("两司合计", s_cell),
            Paragraph(str(sum(s.headcount for s in report.company_summaries)), s_cell),
            Paragraph(str(sum(s.green_count for s in report.company_summaries)), s_cell),
            Paragraph(str(sum(s.yellow_count for s in report.company_summaries)), s_cell),
            Paragraph(str(sum(s.red_count for s in report.company_summaries)), s_cell),
            Paragraph(str(sum(s.cleared_prev_count for s in report.company_summaries)), s_cell),
            Paragraph(str(sum(s.overdue_5d_count for s in report.company_summaries)), s_cell),
            Paragraph(str(round(sum(s.ot_weekday_h for s in report.company_summaries), 2)), s_cell),
            Paragraph(str(round(sum(s.ot_weekend_h for s in report.company_summaries), 2)), s_cell),
            Paragraph(str(round(sum(s.ot_holiday_h for s in report.company_summaries), 2)), s_cell),
            Paragraph(str(round(sum(s.trip_days for s in report.company_summaries), 2)), s_cell),
            Paragraph(str(round(sum(s.allowance_total_yuan for s in report.company_summaries), 2)), s_cell),
        ]
    )
    story.append(
        _styled_table(
            sum_rows,
            [170, 40, 40, 40, 40, 52, 56, 62, 62, 62, 54, 72],
        )
    )

    # ── 板块二：高优先级异常案卷与原始证据（按项分行，支持自动跨页不爆框） ──────
    story.append(Paragraph("二、高优先级异常案卷明细（每条均附原始打卡、审批与日报证据）", s_h2))
    if not report.anomalies:
        story.append(Paragraph("本期无红/黄灯异常案卷，全员考勤与审批记录均正常。", s_card))
    else:
        for idx, a in enumerate(report.anomalies, start=1):
            ev = a.evidence
            card_rows = [
                [
                    Paragraph(
                        f"<b>{idx}. {_pdf_safe(a.badge)} {_pdf_safe(a.employee_name)}</b>"
                        f"（{_pdf_safe(a.company_name)} · {_pdf_safe(a.department)}）｜"
                        f"{a.event_date.isoformat()} ｜ {_pdf_safe(a.category_title)}（规则 {_pdf_safe(a.rule_id)}）",
                        s_card,
                    )
                ],
                [Paragraph(f"① 原始打卡：{_pdf_safe(_pdf_clip(ev.raw_punches, 600))}", s_card)],
                [
                    Paragraph(
                        f"② 原始审批：单号 {_pdf_safe(ev.raw_approval_no or '无')} ｜ {_pdf_safe(ev.raw_approval_type or '—')}"
                        f" ｜ {_pdf_safe(ev.raw_approval_status or '—')}"
                        f" ｜ 提交：{_pdf_safe(ev.raw_approval_submit_time or '—')}"
                        f" ｜ 时段：{_pdf_safe(ev.raw_approval_range or '—')}"
                        f" ｜ 审批链：{_pdf_safe(ev.raw_approval_nodes or '—')}"
                        + (f" ｜ 表单项：{_pdf_safe(ev.raw_form_fields)}" if ev.raw_form_fields else "")
                        + f" ｜ 事由原文：{_pdf_safe(_pdf_clip(ev.raw_approval_reason or '（无）', 300))}",
                        s_card,
                    )
                ],
                [
                    Paragraph(
                        f"③ 原始汇报：日报={_pdf_safe(_pdf_clip(ev.raw_daily_report, 650))}"
                        f" ｜ 服务报告={_pdf_safe(_pdf_clip(ev.raw_service_report, 200))}"
                        f" ｜ 晨会={_pdf_safe(_pdf_clip(ev.raw_morning_brief, 200))}",
                        s_card,
                    )
                ],
                [Paragraph(f"④ 判定理由：{_pdf_safe(_pdf_clip(a.verdict_reason, 650))}", s_card)],
                [
                    Paragraph(
                        f"⑤ 建议处理：{_pdf_safe(a.action_owner)} — {_pdf_safe(_pdf_clip(a.recommended_action, 500))}"
                        f"（截止日：{_pdf_safe(a.clearance_deadline or '—')}）",
                        s_card,
                    )
                ],
            ]
            bg = (
                colors.HexColor("#FEF2F2")
                if (a.light == TrafficLight.RED or a.is_overdue_5d)
                else colors.HexColor("#FFFBEB")
            )
            border = (
                colors.HexColor("#FCA5A5")
                if (a.light == TrafficLight.RED or a.is_overdue_5d)
                else colors.HexColor("#FCD34D")
            )
            card_tbl = Table(card_rows, colWidths=[750])
            card_tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), bg),
                        ("BOX", (0, 0), (-1, -1), 0.8, border),
                        ("LEFTPADDING", (0, 0), (-1, -1), 8),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                    ]
                )
            )
            story.append(card_tbl)
            story.append(Spacer(1, 3 * mm))

    # ── 板块三：全员逐人明细台账（双主体分表） ────────────────────────────────
    story.append(Paragraph("三、全员逐人明细台账（按公司主体分表）", s_h2))
    det_headers = [
        Paragraph(_pdf_safe(h), s_hdr)
        for h in [
            "姓名", "部门", "身份标签", "应/实出勤", "日报(实/应)", "请假(年/调/病/事/其他)",
            "月抵扣(≤4h)", "无酬缺勤(h)", "疑似旷工", "加班(平/周/法)",
            "出差与补贴建议", "应有 vs 现网余额", "灯号",
        ]
    ]
    for comp in (settings.DEFAULT_COMPANY_A, settings.DEFAULT_COMPANY_B):
        c_rows = [r for r in report.employee_rows if r.company_name == comp]
        story.append(Paragraph(_pdf_safe(f"● {comp}（共 {len(c_rows)} 人）"), s_meta))
        t_rows: list[list[Any]] = [det_headers]
        for r in c_rows:
            ann_d = round(r.expected_annual_h - r.live_annual_h, 2)
            cmp_d = round(r.expected_comp_h - r.live_comp_h, 2)
            trip_s = (
                f"{r.trip_days}天 补{r.subsidy_yuan}/饭{r.meal_yuan}/温{r.high_temp_yuan}"
                if r.trip_days > 0 or (r.subsidy_yuan + r.meal_yuan + r.high_temp_yuan) > 0
                else "无"
            )
            rpt_s = (
                f"{r.actual_reports}/{r.expected_reports}"
                if r.expected_reports > 0
                else "免交"
            )
            t_rows.append(
                [
                    Paragraph(_pdf_safe(r.name), s_cell),
                    Paragraph(_pdf_safe(r.dept), s_cell),
                    Paragraph(_pdf_safe(r.role_tag), s_cell),
                    Paragraph(f"{r.expected_days}/{r.actual_days}", s_cell),
                    Paragraph(rpt_s, s_cell),
                    Paragraph(
                        f"{r.annual_leave_h}/{r.comp_leave_h}/{r.sick_leave_h}/{r.personal_leave_h}/{r.other_leave_h}",
                        s_cell,
                    ),
                    Paragraph(str(r.deducted_h), s_cell),
                    Paragraph(str(r.unpaid_absence_h), s_cell),
                    Paragraph(str(r.suspected_absent_days), s_cell),
                    Paragraph(f"{r.ot_weekday_h}/{r.ot_weekend_h}/{r.ot_holiday_h}", s_cell),
                    Paragraph(_pdf_safe(trip_s), s_cell),
                    Paragraph(f"年{r.expected_annual_h}/{r.live_annual_h}({ann_d}) 调{r.expected_comp_h}/{r.live_comp_h}({cmp_d})", s_cell),
                    Paragraph(_pdf_safe(r.status_badge), s_cell),
                ]
            )
        story.append(_styled_table(t_rows, [42, 50, 58, 42, 42, 68, 46, 46, 40, 58, 84, 118, 56]))
        story.append(Spacer(1, 3 * mm))

    # ── 板块四：管理层与人事专项提示 ──────────────────────────────────────────
    story.append(Paragraph("四、管理层与人事专项提示（仅内部可见，严禁发员工本人）", s_h2))
    backlog_txt = (
        "；".join(f"{c.name}（{c.balance_h}h/{c.balance_days}天，对接 {c.pm_owner}）" for c in report.comp_over_32h)
        or "无"
    )
    diff_txt = (
        "；".join(
            f"{d.name} {d.leave_type} 应有{d.expected_h}h vs 现网{d.wecom_live_h}h（差{d.diff_h}h）"
            for d in report.quota_diffs
        )
        or "全部一致，无差异"
    )
    mgmt_rows = [
        [Paragraph("专项核查项", s_hdr), Paragraph("本期汇总结果", s_hdr)],
        [Paragraph("调休超 32h 名单（仅推 PM/管理层）", s_cell), Paragraph(_pdf_safe(backlog_txt), s_cell)],
        [Paragraph("企微余额双向对账差异", s_cell), Paragraph(_pdf_safe(_pdf_clip(diff_txt, 900)), s_cell)],
        [Paragraph("缺交日常工作日报名单（按人汇总）", s_cell), Paragraph(_pdf_safe(_pdf_clip("；".join(report.missing_daily_reports) or "全员已齐", 900)), s_cell)],
        [Paragraph("月抵扣超 2 次面谈名单", s_cell), Paragraph(_pdf_safe("；".join(report.interview_list) or "无"), s_cell)],
        [Paragraph("离职残留 / 假期配置 / 12 月预警", s_cell), Paragraph(_pdf_safe("；".join(report.resigned_leftovers + report.vacation_config_issues + report.rolling_12m_warnings) or "无"), s_cell)],
    ]
    story.append(_styled_table(mgmt_rows, [185, 565]))

    # ── 板块五：数据与验钞留痕 ────────────────────────────────────────────────
    tr = report.trace
    story.append(Paragraph("五、数据同步与客观验钞留痕附录", s_h2))
    trace_rows = [
        [Paragraph("留痕维度", s_hdr), Paragraph("本期实测统计", s_hdr)],
        [Paragraph("年度基数与同步数据量", s_cell), Paragraph(_pdf_safe(f"{tr.baseline_status} ｜ 打卡 {tr.punch_count} 条 / 审批 {tr.approval_count} 张 / 汇报 {tr.journal_count} 份 / 实时余额 {tr.quota_count} 人"), s_cell)],
        [Paragraph("上期红黄灯回刷与验钞结果", s_cell), Paragraph(_pdf_safe(f"回刷 {tr.prev_open_total} 条（清零 {tr.prev_cleared} / 超5日 {tr.prev_overdue_5d}）｜ 大模型送审 {tr.llm_case_count} 条（绿灯免审 {tr.auto_green_count} 人）｜ 首轮过 {tr.verify_pass_first} / 修复过 {tr.verify_pass_retry} / 熔断 {tr.verify_circuit_break}"), s_cell)],
    ]
    story.append(_styled_table(trace_rows, [185, 565]))

    doc.build(story)
    return out_path


def render_english_email_body(report: StandardAuditReport) -> str:
    """生成简洁规范的英文邮件正文，引导收件人查阅附件中的完整 PDF（与 Excel）审计报告。"""
    total_hc = sum(s.headcount for s in report.company_summaries)
    total_green = sum(s.green_count for s in report.company_summaries)
    total_yellow = sum(s.yellow_count for s in report.company_summaries)
    total_red = sum(s.red_count for s in report.company_summaries)
    tr = report.trace

    if report.trigger_type == AuditTriggerType.WEEKLY_MONDAY:
        cycle_en = "Weekly Attendance Audit Report (Previous Week)"
    elif report.trigger_type == AuditTriggerType.MONTHLY_25TH:
        cycle_en = "Monthly Finance Attendance Audit Report (Payroll Cycle)"
    else:
        cycle_en = "On-Demand Attendance Audit Report"

    gap_notice = (
        '<p style="background-color:#fee2e2;border:1px solid #dc2626;padding:10px;color:#991b1b;">'
        f"<strong>DATA INCOMPLETE:</strong> {len(report.data_gaps)} WeCom data fetch(es) failed for this period. "
        "The findings below must not be used for payroll, allowance or disciplinary decisions until the "
        "audit is re-run successfully. See the red banner at the top of the attached PDF for details.</p>"
        if report.data_gaps
        else ""
    )
    return f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif; color: #1e293b; line-height: 1.6; max-width: 680px; margin: 0 auto; padding: 16px;">
  <h2 style="color: #1e3a8a; border-bottom: 2px solid #2563eb; padding-bottom: 8px; margin-bottom: 14px;">
    {cycle_en} — {escape(report.period_code)}
  </h2>
  <p>Hello,</p>
  {gap_notice}
  <p>
    Please find attached the <strong>Attendance Audit Report (PDF)</strong> along with the supporting
    multi-sheet <strong>Excel workbook (.xlsx)</strong> covering the audit period
    <strong>{report.period_start.isoformat()}</strong> to <strong>{report.period_end.isoformat()}</strong>
    (based on the {report.audit_year} annual attendance baseline as of {report.baseline_as_of.isoformat()}).
  </p>
  <table style="border-collapse: collapse; width: 100%; margin: 16px 0; font-size: 13px;">
    <tr style="background-color: #1e3a8a; color: #ffffff;">
      <th style="padding: 8px; border: 1px solid #cbd5e1; text-align: left;">Metric</th>
      <th style="padding: 8px; border: 1px solid #cbd5e1; text-align: left;">Summary</th>
    </tr>
    <tr>
      <td style="padding: 8px; border: 1px solid #cbd5e1;"><strong>Active Headcount</strong></td>
      <td style="padding: 8px; border: 1px solid #cbd5e1;">{total_hc} employees (Palmary &amp; Wissentek)</td>
    </tr>
    <tr style="background-color: #f8fafc;">
      <td style="padding: 8px; border: 1px solid #cbd5e1;"><strong>Audit Status Breakdown</strong></td>
      <td style="padding: 8px; border: 1px solid #cbd5e1;">Green: {total_green} &nbsp;|&nbsp; Yellow (Action Needed): {total_yellow} &nbsp;|&nbsp; Red (Review Required): {total_red}</td>
    </tr>
    <tr>
      <td style="padding: 8px; border: 1px solid #cbd5e1;"><strong>Prior Open Alerts Refresh</strong></td>
      <td style="padding: 8px; border: 1px solid #cbd5e1;">Cleared: {tr.prev_cleared} &nbsp;|&nbsp; Overdue (&gt;5 workdays): {tr.prev_overdue_5d}</td>
    </tr>
    <tr style="background-color: #f8fafc;">
      <td style="padding: 8px; border: 1px solid #cbd5e1;"><strong>Generated At</strong></td>
      <td style="padding: 8px; border: 1px solid #cbd5e1;">{report.generated_at.strftime('%Y-%m-%d %H:%M:%S')} (Read-Only Audit Mode)</td>
    </tr>
  </table>
  <p>
    <strong>For full details</strong> — including dual-entity summaries, raw check-in/approval/report evidence
    for every flagged item, per-employee attendance ledgers, and HR/management action items —
    <strong>please refer to the attached PDF report</strong>.
  </p>
  <p style="font-size: 12px; color: #64748b; border-top: 1px dashed #cbd5e1; padding-top: 10px; margin-top: 24px;">
    This report was generated automatically in strict read-only mode. No WeCom records or leave balances were modified automatically.
  </p>
</body>
</html>"""
