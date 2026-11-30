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

import fcntl
import json
import os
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
    finalize_hard_rules_with_verdicts,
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


def _holiday_calendar_from_library(start: date, end: date) -> dict[str, set[date]]:
    """用 chinese_calendar 推算闭区间内的放假日、调休上班日与法定 300% 节假日。"""
    off_days: set[date] = set()
    makeups: set[date] = set()
    statutory_pay: set[date] = set()
    try:
        from chinese_calendar import get_holiday_detail, is_holiday, is_in_lieu, is_workday
    except ImportError:
        logger.error("未安装 chinesecalendar，且无官方日历文件与数据库记录：本期按普通周历计算")
        return {"off_days": off_days, "makeup_workdays": makeups, "statutory_pay_days": statutory_pay}
    cur = start
    while cur <= end:
        try:
            if is_holiday(cur) and (cur.weekday() < 5 or get_holiday_detail(cur)[1]):
                off_days.add(cur)
                if not is_in_lieu(cur):
                    statutory_pay.add(cur)
            elif cur.weekday() >= 5 and is_workday(cur):
                makeups.add(cur)
        except Exception as exc:  # 超出库覆盖年份时记录并跳过
            logger.warning("chinese_calendar 无法判定 %s：%s", cur, exc)
        cur += timedelta(days=1)
    return {"off_days": off_days, "makeup_workdays": makeups, "statutory_pay_days": statutory_pay}


def _holiday_calendar_from_json(year: int, start: date, end: date) -> dict[str, set[date]] | None:
    """读取权威国务院年度放假文件 data/holiday_calendar/cn_{year}.json（若存在）。"""
    path = ROOT_DIR / "data" / "holiday_calendar" / f"cn_{year}.json"
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        entries = raw.get("days") or []
        off_days: set[date] = set()
        makeups: set[date] = set()
        statutory_pay: set[date] = set()
        for item in entries:
            if not isinstance(item, dict) or not item.get("date"):
                continue
            d_val = date.fromisoformat(str(item["date"]))
            if not (start <= d_val <= end):
                continue
            dtype = str(item.get("type") or "").strip()
            if dtype == "statutory":
                off_days.add(d_val)
                statutory_pay.add(d_val)
            elif dtype in ("substitute_rest", "in_lieu_rest"):
                off_days.add(d_val)
            elif dtype == "makeup_workday":
                makeups.add(d_val)
        return {
            "off_days": off_days,
            "makeup_workdays": makeups,
            "statutory_pay_days": statutory_pay,
        }
    except Exception as exc:
        logger.warning("读取官方日历文件 %s 失败（%s），继续回退", path, exc)
        return None


def _holiday_calendar_from_db(start: date, end: date) -> dict[str, set[date]] | None:
    """从数据库 national_holidays 表读取区间节假日记录；不可用或无记录返回 None。"""
    try:
        from attendance_audit_integration.db import get_db_connection

        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT holiday_date, day_type FROM national_holidays "
                "WHERE holiday_date BETWEEN %s AND %s;",
                (start, end),
            )
            rows = cur.fetchall()
        finally:
            conn.close()
        if not rows:
            return None
        off_days: set[date] = set()
        makeups: set[date] = set()
        statutory_pay: set[date] = set()
        try:
            from chinese_calendar import is_in_lieu
        except ImportError:
            is_in_lieu = None
        for row in rows:
            d_val, d_type = (
                (row["holiday_date"], row["day_type"])
                if isinstance(row, dict)
                else (row[0], row[1])
            )
            if isinstance(d_val, datetime):
                d_val = d_val.date()
            if str(d_type) == "holiday":
                off_days.add(d_val)
                in_lieu = False
                if is_in_lieu is not None:
                    try:
                        in_lieu = bool(is_in_lieu(d_val))
                    except Exception:
                        in_lieu = False
                if not in_lieu:
                    statutory_pay.add(d_val)
            elif str(d_type) == "workday":
                makeups.add(d_val)
        return {
            "off_days": off_days,
            "makeup_workdays": makeups,
            "statutory_pay_days": statutory_pay,
        }
    except Exception as exc:
        logger.warning("读取 national_holidays 失败（%s），回退 chinese_calendar 推算", exc)
        return None


def load_holiday_calendar_detail(start: date, end: date) -> dict[str, set[date]]:
    """返回闭区间 [start, end] 内的 {"off_days", "makeup_workdays", "statutory_pay_days"}，绝不抛异常。

    按年份优先顺序：
    1. 权威文件 `data/holiday_calendar/cn_{year}.json`（精确区分 statutory / substitute_rest / in_lieu_rest / makeup_workday）；
    2. 数据库 `national_holidays` 表；
    3. `chinese_calendar` 推算。
    """
    off_days: set[date] = set()
    makeups: set[date] = set()
    statutory_pay: set[date] = set()
    if end < start:
        return {"off_days": off_days, "makeup_workdays": makeups, "statutory_pay_days": statutory_pay}

    for year in range(start.year, end.year + 1):
        y_start = max(start, date(year, 1, 1))
        y_end = min(end, date(year, 12, 31))
        part = _holiday_calendar_from_json(year, y_start, y_end)
        if part is None:
            part = _holiday_calendar_from_db(y_start, y_end)
        if part is None:
            part = _holiday_calendar_from_library(y_start, y_end)
        off_days.update(part["off_days"])
        makeups.update(part["makeup_workdays"])
        statutory_pay.update(part["statutory_pay_days"])

    return {
        "off_days": off_days,
        "makeup_workdays": makeups,
        "statutory_pay_days": statutory_pay,
    }


def load_holiday_calendar(start: date, end: date) -> tuple[set[date], set[date]]:
    """返回闭区间 [start, end] 内的 (放假日集合, 调休上班日集合)，与 load_holiday_calendar_detail 保持一致。"""
    detail = load_holiday_calendar_detail(start, end)
    return detail["off_days"], detail["makeup_workdays"]


def build_readonly_toolbox(
    punches: list[dict[str, Any]],
    approvals: list[dict[str, Any]],
    reports: list[dict[str, Any]],
) -> ReadonlyArchiveToolbox:
    """构建绑定本次只读原始数据的 4 工具查档工具箱（供阶段 2 大模型按需调用）。"""
    morning_tpl_id = settings.WECOM_JOURNAL_TEMPLATES.get("morning_briefing", "")

    def _parse_d(raw: Any) -> date | None:
        if isinstance(raw, date) and not isinstance(raw, datetime):
            return raw
        if isinstance(raw, datetime):
            return raw.date()
        if isinstance(raw, str) and raw.strip():
            try:
                return date.fromisoformat(raw.strip()[:10])
            except ValueError:
                return None
        return None

    def read_punch_timeline(wecom_userid: str = "", date: str = "", **_kwargs: Any) -> str:
        uid_l = str(wecom_userid or "").strip().lower()
        target_d = _parse_d(date)
        matched: list[tuple[datetime, dict[str, Any]]] = []
        for p in punches:
            if uid_l and str(p.get("wecom_userid") or "").strip().lower() != uid_l:
                continue
            dt = p.get("punch_time") or p.get("clock_time")
            if not isinstance(dt, datetime):
                continue
            if target_d is not None and dt.date() != target_d:
                continue
            matched.append((dt, p))
        matched.sort(key=lambda x: x[0])
        if not matched:
            return f"未找到 {wecom_userid or '该员工'} 在 {date or '指定日期'} 的打卡记录。"
        lines = []
        for dt, p in matched:
            ptype = p.get("punch_type") or p.get("clock_type") or "打卡"
            loc = p.get("location_title") or p.get("location_name") or "未记录定位"
            exc = str(p.get("exception_type") or "").strip()
            exc_part = f" [异常:{exc}]" if exc else ""
            lines.append(f"{dt.strftime('%Y-%m-%d %H:%M')} {ptype} | 定位：{loc}{exc_part}")
        return "\n".join(lines)

    def read_approval_detail(
        approval_no: str = "", wecom_userid: str = "", date: str = "", **_kwargs: Any
    ) -> str:
        sp_q = str(approval_no or "").strip()
        uid_l = str(wecom_userid or "").strip().lower()
        target_d = _parse_d(date)
        matched = []
        for a in approvals:
            if sp_q:
                if str(a.get("approval_no") or "").strip() == sp_q:
                    matched.append(a)
                continue
            if uid_l and str(a.get("wecom_userid") or "").strip().lower() != uid_l:
                continue
            if target_d is not None:
                st = a.get("start_time")
                et = a.get("end_time") or st
                if isinstance(st, datetime) and isinstance(et, datetime):
                    if not (st.date() <= target_d <= et.date()):
                        continue
            matched.append(a)
        if not matched:
            return f"未找到匹配的审批记录（单号={sp_q or '—'}，员工={wecom_userid or '—'}，日期={date or '—'}）。"
        lines = []
        for a in matched:
            st = a.get("start_time")
            et = a.get("end_time")
            sub = a.get("submit_time")
            lines.append(
                f"单号：{a.get('approval_no') or '—'} | 类型：{a.get('approval_type') or '—'}"
                f"({a.get('sub_type') or '—'}) | 状态：{a.get('status') or '—'}"
                f" | 提交：{sub.strftime('%Y-%m-%d %H:%M') if isinstance(sub, datetime) else '—'}"
                f" | 起止：{st.strftime('%Y-%m-%d %H:%M') if isinstance(st, datetime) else '—'}"
                f" ~ {et.strftime('%Y-%m-%d %H:%M') if isinstance(et, datetime) else '—'}"
                f" | 时长：{a.get('duration_hours') or 0}h"
                f" | 事由：{a.get('reason_text') or a.get('reason') or '（无）'}"
            )
        return "\n".join(lines)

    def read_report_detail(wecom_userid: str = "", date: str = "", **_kwargs: Any) -> str:
        uid_l = str(wecom_userid or "").strip().lower()
        target_d = _parse_d(date)
        matched = []
        for r in reports:
            if str(r.get("template_id") or "") == morning_tpl_id:
                continue
            if uid_l and str(r.get("wecom_userid") or "").strip().lower() != uid_l:
                continue
            if target_d is not None and r.get("report_date") != target_d:
                continue
            matched.append(r)
        if not matched:
            return f"未找到 {wecom_userid or '该员工'} 在 {date or '指定日期'} 的工作汇报。"
        lines = []
        for r in matched:
            sign = ""
            if r.get("is_service_report"):
                sign = "（客户已签字）" if r.get("is_customer_signed") else "（无客户签字）"
            lines.append(
                f"[{r.get('report_date')}] {sign}{str(r.get('work_summary') or '已提交').strip()}"
            )
        return "\n".join(lines)

    def read_morning_brief(wecom_userid: str = "", date: str = "", **_kwargs: Any) -> str:
        target_d = _parse_d(date)
        matched = []
        for r in reports:
            if str(r.get("template_id") or "") != morning_tpl_id:
                continue
            if target_d is not None and r.get("report_date") != target_d:
                continue
            matched.append(r)
        if not matched:
            return f"未找到 {date or '指定日期'} 的晨会简报记录。"
        return "\n".join(
            f"[{r.get('report_date')}] {str(r.get('work_summary') or '').strip()}"
            for r in matched
        )

    return ReadonlyArchiveToolbox(
        handlers={
            "read_punch_timeline": read_punch_timeline,
            "read_approval_detail": read_approval_detail,
            "read_report_detail": read_report_detail,
            "read_morning_brief": read_morning_brief,
        }
    )


def load_baseline_state(state_path: Path) -> dict[str, Any]:
    """读取本地年度基数元信息与未结案红黄灯台账（不存在则返回空初始化结构）。"""
    if not state_path.is_file():
        return {
            "baseline_meta": None,
            "open_alerts": [],
            "opening_quotas": {},
            "offset_ledger": {},
            "attendance_event_ledger": {},
            "quota_anchors": {},
        }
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
    opening_legacy = dict(raw.get("opening_quotas") or {})
    anchors = dict(raw.get("quota_anchors") or {})
    if not anchors and opening_legacy and meta is not None:
        # 兼容旧版状态文件：旧期初快照视为上次审计截止日的锚点
        anchors[meta.as_of_date.isoformat()] = opening_legacy
    return {
        "baseline_meta": meta,
        "open_alerts": alerts,
        "opening_quotas": opening_legacy,
        "offset_ledger": dict(raw.get("offset_ledger") or {}),
        "attendance_event_ledger": dict(raw.get("attendance_event_ledger") or {}),
        "quota_anchors": anchors,
    }


def save_baseline_state(
    state_path: Path,
    baseline_meta: AnnualBaselineMeta,
    open_alerts: list[dict[str, Any]],
    opening_quotas: dict[str, dict[str, float]],
    offset_ledger: dict[str, dict[str, dict[str, float]]] | None = None,
    quota_anchors: dict[str, dict[str, dict[str, float]]] | None = None,
    attendance_event_ledger: dict[str, dict[str, str]] | None = None,
) -> None:
    """原子落盘年度基数元信息、未结案红黄灯、计薪周期抵扣账本、12 个月考勤异常账本与假期期初锚点。"""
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
        "offset_ledger": offset_ledger or {},
        "attendance_event_ledger": attendance_event_ledger or {},
        "quota_anchors": quota_anchors or {},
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
    statutory_pay_days: set[date] | None = None,
    manual_start: date | None = None,
    manual_end: date | None = None,
    force_run: bool = False,
    send_email: bool = False,
    now_dt: datetime | None = None,
    data_gaps: list[str] | None = None,
) -> dict[str, Any]:
    """端到端执行 v3 考勤智能体工作流（纯只读，可完全离线做集成与端到端测试）。

    - 运行前对 `<state_path>.lock` 加排他非阻塞文件锁，防止两个定时任务并发踩踏状态文件；
    - `data_gaps`：企微拉数失败清单；非空时报告标注“数据不完整”、邮件主题加 [DATA INCOMPLETE]，且不写状态文件。
    """
    gaps: list[str] = [str(g) for g in (data_gaps or []) if str(g).strip()]
    st_path = state_path or _default_state_path()
    rep_dir = reports_dir or _default_reports_dir()
    holidays = statutory_holidays or set()
    generated_at = now_dt or datetime.now()

    st_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = f"{st_path}.lock"
    lock_fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(lock_fd)
        logger.warning("状态锁 %s 已被占用，跳过本次并发执行", lock_path)
        return {
            "skipped": True,
            "reason": "已有另一个考勤审计任务正在运行，本次自动跳过以防并发冲突",
        }

    try:
        return _run_agentic_audit_pipeline_locked(
            trigger_type=trigger_type,
            reference_date=reference_date,
            employees=employees,
            punches=punches,
            approvals=approvals,
            reports=reports,
            live_quotas=live_quotas,
            st_path=st_path,
            rep_dir=rep_dir,
            llm_caller=llm_caller,
            toolbox=toolbox,
            holidays=holidays,
            makeup_workdays=makeup_workdays,
            statutory_pay_days=statutory_pay_days,
            manual_start=manual_start,
            manual_end=manual_end,
            force_run=force_run,
            send_email=send_email,
            generated_at=generated_at,
            gaps=gaps,
        )
    finally:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
        finally:
            os.close(lock_fd)


def _run_agentic_audit_pipeline_locked(
    *,
    trigger_type: AuditTriggerType,
    reference_date: date,
    employees: list[dict[str, Any]],
    punches: list[dict[str, Any]],
    approvals: list[dict[str, Any]],
    reports: list[dict[str, Any]],
    live_quotas: dict[str, dict[str, float]],
    st_path: Path,
    rep_dir: Path,
    llm_caller: Callable[[list[dict[str, Any]]], dict[str, Any]] | None,
    toolbox: ReadonlyArchiveToolbox | None,
    holidays: set[date],
    makeup_workdays: set[date] | None,
    statutory_pay_days: set[date] | None,
    manual_start: date | None,
    manual_end: date | None,
    force_run: bool,
    send_email: bool,
    generated_at: datetime,
    gaps: list[str],
) -> dict[str, Any]:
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

    # 假期期初锚点：取“本期开始日前一天”那次审计落盘的企微实时余额；没有连续锚点则本期不报差额
    quota_anchors: dict[str, dict[str, dict[str, float]]] = dict(persisted["quota_anchors"])
    anchor_key = (period_start - timedelta(days=1)).isoformat()
    has_quota_anchor = anchor_key in quota_anchors
    opening_quotas: dict[str, dict[str, float]] = (
        {k: dict(v) for k, v in quota_anchors[anchor_key].items()} if has_quota_anchor else {}
    )
    if has_quota_anchor:
        for uid, q in live_quotas.items():
            # 新入职或刚校准账号、上期锚点里没有的员工，以实时余额补齐（本期对其不报差额）
            opening_quotas.setdefault(uid, dict(q))
    offset_ledger: dict[str, dict[str, dict[str, float]]] = {
        k: dict(v) for k, v in persisted["offset_ledger"].items()
    }
    attendance_event_ledger: dict[str, dict[str, str]] = {
        k: dict(v) for k, v in persisted["attendance_event_ledger"].items()
    }

    # ── 阶段 1：上期红黄灯回刷 + 5 层纯代码硬算 ──────────────────────────────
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
        statutory_pay_days=statutory_pay_days,
        offset_ledger=offset_ledger,
        attendance_event_ledger=attendance_event_ledger,
        has_quota_anchor=has_quota_anchor,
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
        active_toolbox = (
            toolbox if toolbox is not None else build_readonly_toolbox(punches, approvals, reports)
        )
        judge_res = run_agentic_judgement_with_verification(
            dossiers=dossiers,
            llm_caller=llm_caller,
            toolbox=active_toolbox,
            max_tool_steps=settings.LLM_MAX_TOOL_STEPS,
            max_retries=settings.VERIFIER_MAX_RETRIES,
            batch_size=settings.LLM_BATCH_SIZE,
        )

    verdicts: list[CaseVerdict] = judge_res["verdicts"]
    # 阶段 3 之后：通过验钞的补贴金额回填台账；红灯/转人工加班剔出加班栏与调休，重算余额对账
    hard_rules = finalize_hard_rules_with_verdicts(hard_rules, dossiers, verdicts)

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
    report = report.model_copy(update={"data_gaps": list(gaps), "data_complete": not gaps})
    if gaps:
        logger.error("本期企微拉数存在 %d 处缺口，报告标注数据不完整且不推进状态：%s", len(gaps), gaps[:5])

    md_text = render_markdown_report(report)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(md_text, encoding="utf-8")
    render_excel_report(report, xlsx_path)
    render_pdf_report(report, pdf_path)

    # 持久化最新年度基数与未结案红黄灯（alert_id 不含周期编码防周审/月审重复记账；日报类必记 missing_report）
    next_open_alerts: list[dict[str, Any]] = list(alert_refresh["still_open"])
    seen_alert_ids = {str(a.get("alert_id") or "") for a in next_open_alerts}
    emp_uid_by_name = {str(e.get("name") or ""): str(e.get("wecom_userid") or "") for e in employees}
    for card in report.anomalies:
        if card.is_overdue_5d:
            continue
        if card.light in (TrafficLight.YELLOW, TrafficLight.RED):
            aid = f"ALT-{card.employee_name}-{card.event_date}-{card.rule_id}-{card.evidence.raw_approval_no or 'NONE'}"
            if aid in seen_alert_ids:
                continue
            seen_alert_ids.add(aid)
            src_sp = str(card.evidence.raw_approval_no or "").strip()
            if "日报" in card.category_title:
                a_type = "missing_report"
            elif src_sp and src_sp != "无":
                a_type = "conflict_or_verify"
            else:
                a_type = "missing_approval"
            next_open_alerts.append(
                {
                    "alert_id": aid,
                    "wecom_userid": emp_uid_by_name.get(card.employee_name, ""),
                    "employee_name": card.employee_name,
                    "company_name": card.company_name,
                    "department": card.department,
                    "event_date": card.event_date,
                    "created_date": reference_date,
                    "alert_type": a_type,
                    "source_approval_no": src_sp,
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
    if not gaps:
        # 计薪周期抵扣账本：覆盖本期日期的条目（重跑幂等），只保留近 120 天
        period_isos = {
            (period_start + timedelta(days=i)).isoformat()
            for i in range((period_end - period_start).days + 1)
        }
        prune_before = (period_end - timedelta(days=120)).isoformat()
        new_ledger: dict[str, dict[str, dict[str, float]]] = {}
        for led_uid, entries in offset_ledger.items():
            kept = {
                d_iso: e
                for d_iso, e in (entries or {}).items()
                if d_iso not in period_isos and d_iso >= prune_before
            }
            if kept:
                new_ledger[led_uid] = kept
        for led_uid, entries in (hard_rules.get("offset_day_entries") or {}).items():
            new_ledger.setdefault(led_uid, {}).update(entries)

        # 12 个月考勤异常账本（旷工 / 单侧缺卡）：覆盖本期日期（重跑幂等），保留近 400 天
        prune_events_before = (period_end - timedelta(days=400)).isoformat()
        new_event_ledger: dict[str, dict[str, str]] = {}
        for led_uid, entries in attendance_event_ledger.items():
            kept_ev = {
                d_iso: ev
                for d_iso, ev in (entries or {}).items()
                if d_iso not in period_isos and d_iso >= prune_events_before
            }
            if kept_ev:
                new_event_ledger[led_uid] = kept_ev
        for led_uid, entries in (hard_rules.get("attendance_event_entries") or {}).items():
            new_event_ledger.setdefault(led_uid, {}).update(entries)

        # 假期期初锚点：本期截止日的企微实时余额，供下期滚动比对；只保留近 120 天
        new_anchors = {
            k: v for k, v in quota_anchors.items() if k >= prune_before
        }
        new_anchors[period_end.isoformat()] = {k: dict(v) for k, v in live_quotas.items()}
        save_baseline_state(
            st_path,
            new_meta,
            next_open_alerts,
            {k: dict(v) for k, v in live_quotas.items()},
            offset_ledger=new_ledger,
            quota_anchors=new_anchors,
            attendance_event_ledger=new_event_ledger,
        )

    # 角色隔离个人通知字典 + 英文正文邮件附带 PDF（主附件）与 Excel（在线测试期强制仅发 TEST_RECIPIENT_EMAIL）
    personal_notices = filter_employee_personal_notices(report)
    emails_sent = 0
    if send_email:
        subject = f"Attendance Audit Report ({period_code})"
        if gaps:
            subject = f"[DATA INCOMPLETE] {subject}"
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


def _attach_upgraded_fields(parsed: dict[str, Any], detail: dict[str, Any]) -> dict[str, Any]:
    """把 2026-11-29 升级后的企微审批节点、提交时间与表单结构化字段挂到解析后的审批字典上。"""
    upgraded = extract_upgraded_approval_fields(detail)
    parsed["approver_nodes"] = upgraded["approver_nodes"]
    parsed["submit_time"] = upgraded["submit_time"]
    parsed["reason_text"] = upgraded["reason_text"] or parsed.get("reason") or ""
    for field_key in (
        "overtime_type",
        "project_customer",
        "onsite_conditions",
        "trip_nature",
        "meal_covered",
        "outing_type",
        "correction_reason_type",
    ):
        parsed[field_key] = upgraded[field_key]
    parsed["raw_payload"] = detail
    return parsed


def _fetch_live_wecom_bundle(
    employees: list[dict[str, Any]],
    sync_start: date,
    sync_end: date,
    journal_start: date | None = None,
    approval_start: date | None = None,
    data_gaps: list[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, dict[str, float]]]:
    """只读拉取企微真实打卡、5 类审批、6 类汇报与实时假期余额（按 28 天分段并打印进度日志）。

    性能优化与跨周完整性：
    - 审批单支持按 `approval_start` 往前多回看 28 天并按 `approval_no` 去重，确保跨周/跨月出差与请假单绝不漏抓；
    - 打卡按 `sync_start..sync_end` 拉取；
    - 6 类汇报正文按 `journal_start..sync_end` 按需拉取，避免冷启动拉取上千份历史日报超时。
    """
    active_employees = [
        e for e in employees if bool(e.get("is_active", e.get("status", "active") == "active"))
    ]
    userids = [str(e.get("wecom_userid") or "") for e in active_employees if e.get("wecom_userid")]
    punches: list[dict[str, Any]] = []
    approvals: list[dict[str, Any]] = []
    seen_sp_nos: set[str] = set()
    reports: list[dict[str, Any]] = []
    live_quotas: dict[str, dict[str, float]] = {}
    j_start = journal_start or sync_start
    a_start = min(approval_start or sync_start, sync_start)

    # 1. 若审批回看起点早于打卡同步起点，先补拉 [a_start .. sync_start - 1] 的跨周审批单
    if a_start < sync_start:
        look_start = a_start
        look_limit = sync_start - timedelta(days=1)
        while look_start <= look_limit:
            look_end = min(look_start + timedelta(days=27), look_limit)
            logger.info("回看跨周审批窗口: %s ~ %s", look_start, look_end)
            ls_ts = int(
                datetime(look_start.year, look_start.month, look_start.day, 0, 0, tzinfo=_TZ_BEIJING).timestamp()
            )
            le_ts = int(
                datetime(look_end.year, look_end.month, look_end.day, 23, 59, 59, tzinfo=_TZ_BEIJING).timestamp()
            )
            for tpl_id in settings.WECOM_APPROVAL_TEMPLATES.values():
                for sp_no in wecom_client.fetch_approval_ids(ls_ts, le_ts, template_id=tpl_id, errors=data_gaps):
                    if sp_no in seen_sp_nos:
                        continue
                    seen_sp_nos.add(sp_no)
                    detail = wecom_client.fetch_approval_detail(sp_no, errors=data_gaps)
                    parsed = parse_approval_detail(detail)
                    if parsed:
                        approvals.append(_attach_upgraded_fields(parsed, detail))
            look_start = look_end + timedelta(days=1)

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
        for p in wecom_client.fetch_punches(start_ts, end_ts, userids, errors=data_gaps):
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
            sp_nos = wecom_client.fetch_approval_ids(start_ts, end_ts, template_id=tpl_id, errors=data_gaps)
            for sp_no in sp_nos:
                if sp_no in seen_sp_nos:
                    continue
                seen_sp_nos.add(sp_no)
                detail = wecom_client.fetch_approval_detail(sp_no, errors=data_gaps)
                parsed = parse_approval_detail(detail)
                if parsed:
                    approvals.append(_attach_upgraded_fields(parsed, detail))

        # 3. 6 类汇报（仅在需要语义核验的窗口内拉取详情）
        if seg_end >= j_start:
            j_seg_start = max(seg_start, j_start)
            j_start_ts = int(
                datetime(
                    j_seg_start.year, j_seg_start.month, j_seg_start.day, 0, 0, tzinfo=_TZ_BEIJING
                ).timestamp()
            )
            for detail in wecom_client.fetch_daily_reports(j_start_ts, end_ts, errors=data_gaps):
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
        raw_q = wecom_client.fetch_user_vacation_quota(uid, errors=data_gaps)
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
    # P0-1 / B-01：接入官方年度节假日日历（同时兼容测试桩单独覆写 load_holiday_calendar）
    cal_start = ref_date - timedelta(days=45)
    cal_end = ref_date + timedelta(days=7)
    holidays, makeups = load_holiday_calendar(cal_start, cal_end)
    cal_detail = load_holiday_calendar_detail(cal_start, cal_end)
    statutory_pay_days: set[date] | None = (
        cal_detail["statutory_pay_days"]
        if (holidays == cal_detail["off_days"] and makeups == cal_detail["makeup_workdays"])
        else None
    )
    window = resolve_audit_window(trigger_type, ref_date, statutory_holidays=holidays)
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
    approval_lookback_start = min(effective_sync_start, window["period_start"] - timedelta(days=28))
    data_gaps: list[str] = []
    punches, approvals, reports, live_quotas = _fetch_live_wecom_bundle(
        employees=employees,
        sync_start=effective_sync_start,
        sync_end=sync_plan["sync_end"],
        journal_start=journal_start,
        approval_start=approval_lookback_start,
        data_gaps=data_gaps,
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
        statutory_holidays=holidays,
        makeup_workdays=makeups,
        statutory_pay_days=statutory_pay_days,
        force_run=force_run,
        send_email=send_email,
        data_gaps=data_gaps,
    )
