"""v3 纯只读考勤智能体工作流端到端编排器。

串联全部 5 个阶段：
阶段 0/0B（年度基数判定与建档）
→ 阶段 1（增量拉取扩充基数、上期红黄灯回刷与 5 层 23 条硬算）
→ 阶段 2（单脑旗舰大模型 18 条中文交叉研判，查档 ≤ 4 步）
→ 阶段 3（Python 客观验钞复核，返工 ≤ 2 轮 + 局部熔断）
→ 阶段 4（按固定 5 板块模板输出 Markdown 简报与 6 表 Excel、角色隔离推送并归档）
→ 完结（全程 100% 只读，绝不自动改写企微）。
"""
from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from attendance_audit_integration import mail_sender
from attendance_audit_integration.config import ROOT_DIR, settings
from attendance_audit_integration.logger import get_logger
from attendance_audit_integration.roster import load_employee_roster
from attendance_audit_integration.schemas import (
    AnnualBaselineMeta,
    AuditTraceSummary,
    AuditTriggerType,
    CaseDossier,
    CaseVerdict,
    StandardAuditReport,
    TrafficLight,
)
from attendance_audit_integration.services.agentic_baseline import (
    extract_upgraded_approval_fields,
    plan_baseline_sync,
    refresh_open_alerts,
    resolve_audit_window,
    run_five_layer_hard_rules,
)
from attendance_audit_integration.services.agentic_judge import (
    BailianOpenAICaller,
    ReadonlyArchiveToolbox,
    run_agentic_judgement_with_verification,
)
from attendance_audit_integration.services.agentic_report import (
    assemble_standard_report,
    filter_employee_personal_notices,
    render_english_email_body,
    render_excel_report,
    render_markdown_report,
    render_pdf_report,
)
from attendance_audit_integration.services.daily_audit import (
    parse_approval_detail,
    parse_journal_detail,
)
from attendance_audit_integration.services.vacation_audit import extract_hours_by_vacation_id
from attendance_audit_integration.wecom_api import wecom_client

logger = get_logger(__name__)
_TZ_BEIJING = timezone(timedelta(hours=8))


def _default_state_path() -> Path:
    return ROOT_DIR / "data" / "agentic_state" / "baseline_state.json"


def _default_reports_dir() -> Path:
    return ROOT_DIR / "reports"


def load_baseline_state(state_path: Path) -> dict[str, Any]:
    """读取本地年度基数元信息与未结案红黄灯台账（不存在则返回空初始化结构）。"""
    if not state_path.is_file():
        return {"baseline_meta": None, "open_alerts": [], "opening_quotas": {}}
    raw = json.loads(state_path.read_text(encoding="utf-8"))
    meta_raw = raw.get("baseline_meta")
    meta = AnnualBaselineMeta.model_validate(meta_raw) if isinstance(meta_raw, dict) else None
    alerts = []
    for item in raw.get("open_alerts") or []:
        if not isinstance(item, dict):
            continue
        cloned = dict(item)
        for dk in ("event_date", "created_date"):
            if isinstance(cloned.get(dk), str):
                cloned[dk] = date.fromisoformat(cloned[dk])
        alerts.append(cloned)
    return {
        "baseline_meta": meta,
        "open_alerts": alerts,
        "opening_quotas": dict(raw.get("opening_quotas") or {}),
    }


def save_baseline_state(
    state_path: Path,
    baseline_meta: AnnualBaselineMeta,
    open_alerts: list[dict[str, Any]],
    opening_quotas: dict[str, dict[str, float]],
) -> None:
    """原子落盘年度基数元信息与未结案红黄灯台账。"""
    state_path.parent.mkdir(parents=True, exist_ok=True)
    serialized_alerts: list[dict[str, Any]] = []
    for item in open_alerts:
        row = {}
        for k, v in item.items():
            if isinstance(v, (date, datetime)):
                row[k] = v.isoformat()
            elif hasattr(v, "model_dump"):
                row[k] = v.model_dump(mode="json")
            else:
                row[k] = v
        serialized_alerts.append(row)

    payload = {
        "baseline_meta": baseline_meta.model_dump(mode="json"),
        "open_alerts": serialized_alerts,
        "opening_quotas": opening_quotas,
    }
    tmp_path = state_path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(state_path)


def _deterministic_fallback_llm(dossiers: list[CaseDossier]) -> list[CaseVerdict]:
    """未配置大模型 Key 或显式 --no-llm 时的确定性保守降级：不造幻觉，全部标黄/红待核。"""
    verdicts: list[CaseVerdict] = []
    for d in dossiers:
        if d.is_sales_excluded:
            verdicts.append(
                CaseVerdict(
                    case_id=d.case_id,
                    employee_name=d.employee_name,
                    event_date=d.event_date,
                    rule_id="1.2",
                    light=TrafficLight.GREEN,
                    category_title="销售排除岗位自动豁免补助与调休",
                    cited_short_ids=list(d.available_short_ids[:1]),
                    recommended_comp_hours=0.0,
                    recommended_subsidy_yuan=0.0,
                    verdict_reason="销售排除岗位不计出差补助与加班调休，已按制度自动豁免。",
                    action_owner="无",
                    recommended_action="无需人工处理",
                )
            )
            continue
        verdicts.append(
            CaseVerdict(
                case_id=d.case_id,
                employee_name=d.employee_name,
                event_date=d.event_date,
                rule_id=d.rule_candidates[0] if d.rule_candidates else "4.5",
                light=TrafficLight.YELLOW,
                category_title="待人工复核（纯代码降级模式）",
                cited_short_ids=list(d.available_short_ids[:1]),
                recommended_comp_hours=0.0,
                recommended_subsidy_yuan=0.0,
                verdict_reason="当前未启用大模型语义核验，已保留原始打卡、审批与日报证据供人工复核。",
                action_owner="主管 + 人事",
                recommended_action="请对照下方原始打卡、审批事由与日报人工核定",
                clearance_deadline=(d.event_date + timedelta(days=7)).isoformat(),
            )
        )
    return verdicts


def run_agentic_audit_pipeline(
    trigger_type: AuditTriggerType,
    reference_date: date,
    employees: list[dict[str, Any]],
    punches: list[dict[str, Any]],
    approvals: list[dict[str, Any]],
    reports: list[dict[str, Any]],
    live_quotas: dict[str, dict[str, float]],
    *,
    state_path: Path | None = None,
    reports_dir: Path | None = None,
    llm_caller: Callable[[list[dict[str, Any]]], dict[str, Any]] | None = None,
    toolbox: ReadonlyArchiveToolbox | None = None,
    statutory_holidays: set[date] | None = None,
    makeup_workdays: set[date] | None = None,
    manual_start: date | None = None,
    manual_end: date | None = None,
    force_run: bool = False,
    send_email: bool = False,
    now_dt: datetime | None = None,
) -> dict[str, Any]:
    """端到端执行 v3 考勤智能体工作流（纯只读，可完全离线做集成与端到端测试）。"""
    st_path = state_path or _default_state_path()
    rep_dir = reports_dir or _default_reports_dir()
    holidays = statutory_holidays or set()
    generated_at = now_dt or datetime.now()

    # ── 阶段 0：窗口解析与年度基数检查 ───────────────────────────────────────
    window = resolve_audit_window(
        trigger_type=trigger_type,
        reference_date=reference_date,
        statutory_holidays=holidays,
        manual_start=manual_start,
        manual_end=manual_end,
    )
    if not window["should_run_today"] and not force_run:
        return {
            "skipped": True,
            "reason": f"{reference_date} 非本次 {trigger_type.value} 触发日（已节假日顺延或未到日）",
            "window": window,
        }

    audit_year: int = window["audit_year"]
    period_start: date = window["period_start"]
    period_end: date = window["period_end"]
    period_code: str = window["period_code"]

    persisted = load_baseline_state(st_path)
    sync_plan = plan_baseline_sync(
        audit_year=audit_year,
        as_of_date=period_end,
        existing_meta=persisted["baseline_meta"],
    )

    opening_quotas: dict[str, dict[str, float]] = dict(persisted["opening_quotas"])
    # 首次建档、跨年建档，或有新入职/账号校准后的在职员工尚未录入期初锚点时，以企微现网核定值补齐
    for uid, q in live_quotas.items():
        if sync_plan["needs_full_init"] or uid not in opening_quotas:
            opening_quotas[uid] = dict(q)

    # ── 阶段 1：上期红黄灯回刷 + 5 层 23 条纯代码硬算 ─────────────────────────
    prev_open = list(persisted["open_alerts"])
    alert_refresh = refresh_open_alerts(
        open_alerts=prev_open,
        fresh_approvals=approvals,
        fresh_reports=reports,
        as_of_date=reference_date,
        statutory_holidays=holidays,
    )

    hard_rules = run_five_layer_hard_rules(
        employees=employees,
        punches=punches,
        approvals=approvals,
        reports=reports,
        live_quotas=live_quotas,
        opening_quotas=opening_quotas,
        period_start=period_start,
        period_end=period_end,
        statutory_holidays=holidays,
        makeup_workdays=makeup_workdays,
    )
    dossiers: list[CaseDossier] = hard_rules["dossiers"]

    # ── 阶段 2 & 3：单脑大模型研判 + Python 客观验钞与熔断 ────────────────────
    if not dossiers:
        judge_res = {
            "verdicts": [],
            "verify_pass_first": 0,
            "verify_pass_retry": 0,
            "verify_circuit_break": 0,
            "total_tool_steps": 0,
            "retries_used": 0,
            "llm_calls": 0,
        }
    elif llm_caller is None:
        fallback_verdicts = _deterministic_fallback_llm(dossiers)
        judge_res = {
            "verdicts": fallback_verdicts,
            "verify_pass_first": len(fallback_verdicts),
            "verify_pass_retry": 0,
            "verify_circuit_break": 0,
            "total_tool_steps": 0,
            "retries_used": 0,
            "llm_calls": 0,
        }
    else:
        judge_res = run_agentic_judgement_with_verification(
            dossiers=dossiers,
            llm_caller=llm_caller,
            toolbox=toolbox,
            max_tool_steps=settings.LLM_MAX_TOOL_STEPS,
            max_retries=settings.VERIFIER_MAX_RETRIES,
        )

    verdicts: list[CaseVerdict] = judge_res["verdicts"]

    # ── 阶段 4：固定 5 板块装配、MD + 6 表 Excel 渲染与归档 ────────────────────
    prefix = "weekly" if trigger_type == AuditTriggerType.WEEKLY_MONDAY else (
        "monthly" if trigger_type == AuditTriggerType.MONTHLY_25TH else "manual"
    )
    year_dir = rep_dir / str(audit_year)
    md_path = year_dir / f"{prefix}_{period_code}.md"
    xlsx_path = year_dir / f"{prefix}_{period_code}.xlsx"
    pdf_path = year_dir / f"{prefix}_{period_code}.pdf"

    avg_steps = (
        round(judge_res["total_tool_steps"] / len(dossiers), 2) if dossiers else 0.0
    )
    trace = AuditTraceSummary(
        baseline_status=(
            f"{audit_year} 年度基数首次全量建档完成"
            if sync_plan["needs_full_init"]
            else f"{audit_year} 年度基数增量扩充完成"
        ),
        punch_count=len(punches),
        approval_count=len(approvals),
        journal_count=len(reports),
        quota_count=len(live_quotas),
        prev_open_total=len(prev_open),
        prev_cleared=len(alert_refresh["cleared"]),
        prev_still_open=len(alert_refresh["still_open"]),
        prev_overdue_5d=len(alert_refresh["overdue_5d"]),
        llm_case_count=len(dossiers),
        auto_green_count=int(hard_rules["auto_green_count"]),
        avg_tool_steps=avg_steps,
        verify_pass_first=int(judge_res["verify_pass_first"]),
        verify_pass_retry=int(judge_res["verify_pass_retry"]),
        verify_circuit_break=int(judge_res["verify_circuit_break"]),
        excel_archive_path=str(xlsx_path),
    )

    report: StandardAuditReport = assemble_standard_report(
        audit_year=audit_year,
        trigger_type=trigger_type,
        period_code=period_code,
        period_start=period_start,
        period_end=period_end,
        baseline_as_of=period_end,
        generated_at=generated_at,
        hard_rules_result=hard_rules,
        dossiers=dossiers,
        verdicts=verdicts,
        alert_refresh_result=alert_refresh,
        trace=trace,
    )

    md_text = render_markdown_report(report)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(md_text, encoding="utf-8")
    render_excel_report(report, xlsx_path)
    render_pdf_report(report, pdf_path)

    # 持久化最新年度基数与未结案红黄灯，供下次周一/25 日自动回刷
    next_open_alerts: list[dict[str, Any]] = list(alert_refresh["still_open"])
    emp_uid_by_name = {str(e.get("name") or ""): str(e.get("wecom_userid") or "") for e in employees}
    for card in report.anomalies:
        if card.is_overdue_5d:
            continue
        if card.light in (TrafficLight.YELLOW, TrafficLight.RED):
            next_open_alerts.append(
                {
                    "alert_id": f"ALT-{period_code}-{card.employee_name}-{card.event_date}",
                    "wecom_userid": emp_uid_by_name.get(card.employee_name, ""),
                    "employee_name": card.employee_name,
                    "company_name": card.company_name,
                    "department": card.department,
                    "event_date": card.event_date,
                    "created_date": reference_date,
                    "alert_type": "missing_approval",
                    "light": card.light.value,
                    "category_title": card.category_title,
                    "rule_id": card.rule_id,
                    "evidence": card.evidence.model_dump(),
                    "verdict_reason": card.verdict_reason,
                    "action_owner": card.action_owner,
                    "recommended_action": card.recommended_action,
                    "clearance_deadline": card.clearance_deadline,
                }
            )

    active_headcount = sum(
        1 for e in employees if bool(e.get("is_active", e.get("status", "active") == "active"))
    )
    new_meta = AnnualBaselineMeta(
        audit_year=audit_year,
        baseline_start=date(audit_year, 1, 1),
        as_of_date=period_end,
        is_initialized=True,
        headcount=active_headcount,
    )
    save_baseline_state(st_path, new_meta, next_open_alerts, opening_quotas)

    # 角色隔离个人通知字典 + 英文正文邮件附带 PDF（主附件）与 Excel（在线测试期强制仅发 TEST_RECIPIENT_EMAIL）
    personal_notices = filter_employee_personal_notices(report)
    emails_sent = 0
    if send_email:
        subject = f"Attendance Audit Report ({period_code})"
        html_body = render_english_email_body(report)
        if settings.TEST_MODE:
            admin_to = settings.TEST_RECIPIENT_EMAIL
            admin_cc = []
        else:
            admin_to = settings.ADMIN_EMAILS[0] if settings.ADMIN_EMAILS else ""
            admin_cc = settings.ADMIN_EMAILS[1:] if len(settings.ADMIN_EMAILS) > 1 else []
        if admin_to and mail_sender.send_html_email(
            subject=subject,
            html_content=html_body,
            to_email=admin_to,
            cc_list=admin_cc,
            attachments=[pdf_path, xlsx_path],
        ):
            emails_sent += 1

    return {
        "skipped": False,
        "window": window,
        "sync_plan": sync_plan,
        "report": report,
        "markdown_path": md_path,
        "excel_path": xlsx_path,
        "pdf_path": pdf_path,
        "personal_notices": personal_notices,
        "emails_sent": emails_sent,
    }


def _fetch_live_wecom_bundle(
    employees: list[dict[str, Any]],
    sync_start: date,
    sync_end: date,
    journal_start: date | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, dict[str, float]]]:
    """只读拉取企微真实打卡、5 类审批、6 类汇报与实时假期余额（按 28 天分段并打印进度日志）。

    性能优化：冷启动拉全年（YYYY-01-01 至今）时，打卡/审批/实时余额拉全年度基数；
    6 类汇报正文按 `journal_start..sync_end`（本期窗口 + 未结案红黄灯窗口）按需拉取，
    避免把 1 月至今上千份历史日报详情全部串行拉一遍导致超时。
    """
    active_employees = [
        e for e in employees if bool(e.get("is_active", e.get("status", "active") == "active"))
    ]
    userids = [str(e.get("wecom_userid") or "") for e in active_employees if e.get("wecom_userid")]
    punches: list[dict[str, Any]] = []
    approvals: list[dict[str, Any]] = []
    reports: list[dict[str, Any]] = []
    live_quotas: dict[str, dict[str, float]] = {}
    j_start = journal_start or sync_start

    # 按 28 天切分拉取（企微打卡/审批接口单次最大支持 30 天）
    seg_start = sync_start
    while seg_start <= sync_end:
        seg_end = min(seg_start + timedelta(days=27), sync_end)
        logger.info("同步企微只读窗口: %s ~ %s", seg_start, seg_end)
        start_ts = int(
            datetime(seg_start.year, seg_start.month, seg_start.day, 0, 0, tzinfo=_TZ_BEIJING).timestamp()
        )
        end_ts = int(
            datetime(seg_end.year, seg_end.month, seg_end.day, 23, 59, 59, tzinfo=_TZ_BEIJING).timestamp()
        )

        # 1. 打卡
        for p in wecom_client.fetch_punches(start_ts, end_ts, userids):
            ct = p.get("checkin_time")
            dt = datetime.fromtimestamp(float(ct), _TZ_BEIJING).replace(tzinfo=None) if ct else None
            punches.append(
                {
                    "wecom_userid": p.get("userid", ""),
                    "punch_time": dt,
                    "punch_type": p.get("checkin_type", ""),
                    "location_title": p.get("location_title", ""),
                    "latitude": p["lat"] / 1_000_000.0 if p.get("lat") else None,
                    "longitude": p["lng"] / 1_000_000.0 if p.get("lng") else None,
                    "exception_type": p.get("exception_type"),
                }
            )

        # 2. 5 类审批（含 2026-11-29 升级字段与审批节点链）
        for tpl_id in settings.WECOM_APPROVAL_TEMPLATES.values():
            sp_nos = wecom_client.fetch_approval_ids(start_ts, end_ts, template_id=tpl_id)
            for sp_no in sp_nos:
                detail = wecom_client.fetch_approval_detail(sp_no)
                parsed = parse_approval_detail(detail)
                if parsed:
                    upgraded = extract_upgraded_approval_fields(detail)
                    parsed["approver_nodes"] = upgraded["approver_nodes"]
                    parsed["reason_text"] = upgraded["reason_text"] or parsed.get("reason") or ""
                    parsed["raw_payload"] = detail
                    approvals.append(parsed)

        # 3. 6 类汇报（仅在需要语义核验的窗口内拉取详情）
        if seg_end >= j_start:
            j_seg_start = max(seg_start, j_start)
            j_start_ts = int(
                datetime(
                    j_seg_start.year, j_seg_start.month, j_seg_start.day, 0, 0, tzinfo=_TZ_BEIJING
                ).timestamp()
            )
            for detail in wecom_client.fetch_daily_reports(j_start_ts, end_ts):
                parsed_r = parse_journal_detail(detail)
                if parsed_r:
                    reports.append(parsed_r)

        seg_start = seg_end + timedelta(days=1)

    logger.info(
        "企微同步完成: 打卡=%d 审批=%d 汇报=%d，开始拉取 %d 人实时假期余额",
        len(punches),
        len(approvals),
        len(reports),
        len(userids),
    )
    # 4. 实时假期余额（只读，extract_hours_by_vacation_id 返回 {vid: {remaining_hours, granted_hours, used_hours}}）
    for uid in userids:
        raw_q = wecom_client.fetch_user_vacation_quota(uid)
        by_id = extract_hours_by_vacation_id(raw_q)
        annual_item = by_id.get(settings.WECOM_VACATION_ID_ANNUAL)
        comp_item = by_id.get(settings.WECOM_VACATION_ID_COMPENSATORY)
        annual_h = (
            float(annual_item.get("remaining_hours", 0.0))
            if isinstance(annual_item, dict)
            else float(annual_item or 0.0)
        )
        comp_h = (
            float(comp_item.get("remaining_hours", 0.0))
            if isinstance(comp_item, dict)
            else float(comp_item or 0.0)
        )
        live_quotas[uid] = {
            "annual_h": annual_h,
            "comp_h": comp_h,
        }

    return punches, approvals, reports, live_quotas


def run_live_agentic_audit(
    trigger_type: AuditTriggerType,
    reference_date: date | None = None,
    *,
    force_run: bool = False,
    send_email: bool = True,
    use_llm: bool = True,
) -> dict[str, Any]:
    """生产 CLI 入口：读取真实花名册与企微现网只读数据，运行 v3 智能体工作流。"""
    ref_date = reference_date or date.today()
    st_path = _default_state_path()
    window = resolve_audit_window(trigger_type, ref_date)
    if not window["should_run_today"] and not force_run:
        return {"skipped": True, "window": window}

    employees = load_employee_roster()
    persisted = load_baseline_state(st_path)
    sync_plan = plan_baseline_sync(
        audit_year=window["audit_year"],
        as_of_date=window["period_end"],
        existing_meta=persisted["baseline_meta"],
    )
    open_dates = [
        a["event_date"]
        for a in persisted["open_alerts"]
        if isinstance(a.get("event_date"), date)
    ]
    journal_start = min([window["period_start"], *open_dates])
    effective_sync_start = min(sync_plan["sync_start"], window["period_start"])
    punches, approvals, reports, live_quotas = _fetch_live_wecom_bundle(
        employees=employees,
        sync_start=effective_sync_start,
        sync_end=sync_plan["sync_end"],
        journal_start=journal_start,
    )
    caller = BailianOpenAICaller() if (use_llm and settings.DASHSCOPE_API_KEY) else None
    return run_agentic_audit_pipeline(
        trigger_type=trigger_type,
        reference_date=ref_date,
        employees=employees,
        punches=punches,
        approvals=approvals,
        reports=reports,
        live_quotas=live_quotas,
        state_path=st_path,
        llm_caller=caller,
        force_run=force_run,
        send_email=send_email,
    )
