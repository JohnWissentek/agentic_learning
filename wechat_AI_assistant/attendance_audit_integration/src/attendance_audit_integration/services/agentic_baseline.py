"""Slice 1 实现：阶段 0/0B 年度基数建档 + 阶段 1 增量回刷与 5 层 23 条纯代码硬算。

严格遵守 `docs/RULES_EXECUTION_MATRIX.md` 定义的 5 层先后计算联动顺序：
第 1 层（定主体/销售排除/排班/剔除作废单）
→ 第 2 层（单日动态工时与缺口/旷工/单侧缺卡/瞬移检测）
→ 第 3 层（按日期先后排队扣月 4h 上限、溢流无酬缺勤、超 2 次面谈与事后补办）
→ 第 4 层（加班/出差与出勤互查、6.8 审批流合规审计、装配 18 类疑难案卷袋）
→ 第 5 层（汇总年度应有余额、企微现网双向对账差异表、在职超 32h 调休名单）。
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from attendance_audit_integration.config import settings
from attendance_audit_integration.geo import calculate_haversine_distance
from attendance_audit_integration.holiday import (
    is_employee_overtime_comp_day,
    is_employee_scheduled_workday,
)
from attendance_audit_integration.schemas import (
    AnnualBaselineMeta,
    AuditTriggerType,
    CaseDossier,
    CompBacklogRow,
    EmployeePeriodRow,
    QuotaDiffRow,
    RawEvidenceBundle,
)
from attendance_audit_integration.work_hours import evaluate_daily_work_hours

_TZ_BEIJING = timezone(timedelta(hours=8))

# 技术支持部须走“孔紫初初审 → 徐宏玮终审”两级审批的人员（2026-11-29 企微后台实盘固化）
TECH_SUPPORT_TWO_LEVEL_NAMES: frozenset[str] = frozenset(
    {"牛海庆", "石志同", "赵勇成", "王旭"}
)
TECH_SUPPORT_TWO_LEVEL_IDS: frozenset[str] = frozenset(
    {"NiuHaiQing", "ShiZhiTong", "ZhaoYongCheng", "WangXu"}
)


def _is_regular_workday(
    day: date,
    holidays: set[date],
    makeup_workdays: set[date] | None = None,
) -> bool:
    if day in holidays:
        return False
    if makeup_workdays and day in makeup_workdays:
        return True
    return day.weekday() < 5


def _count_workdays_between(
    start_exclusive: date,
    end_inclusive: date,
    holidays: set[date],
) -> int:
    if end_inclusive <= start_exclusive:
        return 0
    count = 0
    curr = start_exclusive + timedelta(days=1)
    while curr <= end_inclusive:
        if _is_regular_workday(curr, holidays):
            count += 1
        curr += timedelta(days=1)
    return count


def resolve_audit_window(
    trigger_type: AuditTriggerType,
    reference_date: date,
    statutory_holidays: set[date] | None = None,
    manual_start: date | None = None,
    manual_end: date | None = None,
) -> dict[str, Any]:
    """解析本次触发的年份、统计区间、周期编码及是否应在当天触发。"""
    holidays = statutory_holidays or set()

    if trigger_type == AuditTriggerType.WEEKLY_MONDAY:
        week_monday = reference_date - timedelta(days=reference_date.weekday())
        prev_monday = week_monday - timedelta(days=7)
        prev_sunday = week_monday - timedelta(days=1)

        first_workday: date | None = None
        for offset in range(7):
            candidate = week_monday + timedelta(days=offset)
            if _is_regular_workday(candidate, holidays):
                first_workday = candidate
                break

        should_run = first_workday is not None and reference_date == first_workday
        iso_year, iso_week, _ = prev_monday.isocalendar()
        return {
            "audit_year": reference_date.year,
            "period_start": prev_monday,
            "period_end": prev_sunday,
            "period_code": f"{iso_year}-W{iso_week:02d}",
            "should_run_today": should_run,
        }

    if trigger_type == AuditTriggerType.MONTHLY_25TH:
        should_run = reference_date.day == 25
        if reference_date.month == 1:
            period_start = date(reference_date.year - 1, 12, 26)
        else:
            period_start = date(reference_date.year, reference_date.month - 1, 26)
        period_end = date(reference_date.year, reference_date.month, 25)
        return {
            "audit_year": reference_date.year,
            "period_start": period_start,
            "period_end": period_end,
            "period_code": f"{reference_date.year}-{reference_date.month:02d}",
            "should_run_today": should_run,
        }

    # MANUAL
    end_d = manual_end or reference_date
    start_d = manual_start or (end_d - timedelta(days=6))
    return {
        "audit_year": end_d.year,
        "period_start": start_d,
        "period_end": end_d,
        "period_code": f"MANUAL-{start_d.isoformat()}_{end_d.isoformat()}",
        "should_run_today": True,
    }


def plan_baseline_sync(
    audit_year: int,
    as_of_date: date,
    existing_meta: AnnualBaselineMeta | None,
) -> dict[str, Any]:
    """阶段 0/0B：判定是否需要从 YYYY-01-01 全量冷启动，或增量扩充。"""
    if existing_meta is None:
        return {
            "needs_full_init": True,
            "sync_start": date(audit_year, 1, 1),
            "sync_end": as_of_date,
            "reason": f"首次启动：{audit_year} 年度基数尚未建档，需全量拉取当年数据",
        }
    if existing_meta.audit_year != audit_year:
        return {
            "needs_full_init": True,
            "sync_start": date(audit_year, 1, 1),
            "sync_end": as_of_date,
            "reason": (
                f"跨入新年度（{existing_meta.audit_year} -> {audit_year}），"
                f"需重建 {audit_year} 年度基数底座"
            ),
        }
    if not existing_meta.is_initialized:
        return {
            "needs_full_init": True,
            "sync_start": date(audit_year, 1, 1),
            "sync_end": as_of_date,
            "reason": f"{audit_year} 年度基数建档未完成，需重新全量拉取",
        }
    return {
        "needs_full_init": False,
        "sync_start": existing_meta.as_of_date,
        "sync_end": as_of_date,
        "reason": f"{audit_year} 年度基数已就绪，执行增量扩充",
    }


def _extract_title_text(ctrl: dict[str, Any]) -> str:
    titles = ctrl.get("title") or []
    parts = [str(t.get("text") or "").strip() for t in titles if isinstance(t, dict)]
    return "".join(parts)


def _extract_selector_texts(val: dict[str, Any]) -> list[str]:
    selector = val.get("selector") or {}
    options = selector.get("options") or []
    texts: list[str] = []
    for opt in options:
        if not isinstance(opt, dict):
            continue
        for item in opt.get("value") or []:
            txt = str(item.get("text") or "").strip()
            if txt:
                texts.append(txt)
    return texts


def extract_upgraded_approval_fields(raw_payload: dict[str, Any]) -> dict[str, Any]:
    """解析 2026-11-29 升级后的企微 5 类审批新字段、附件数、提交时间与审批节点链。"""
    result: dict[str, Any] = {
        "overtime_type": "",
        "project_customer": "",
        "onsite_conditions": [],
        "trip_nature": "",
        "meal_covered": "",
        "outing_type": "",
        "correction_reason_type": "",
        "attachment_count": 0,
        "submit_time": None,
        "approver_nodes": [],
        "reason_text": "",
    }
    if not isinstance(raw_payload, dict) or not raw_payload:
        return result

    apply_ts = raw_payload.get("apply_time")
    if apply_ts:
        result["submit_time"] = datetime.fromtimestamp(
            float(apply_ts), _TZ_BEIJING
        ).replace(tzinfo=None)

    approver_nodes: list[dict[str, Any]] = []
    for rec in raw_payload.get("sp_record") or []:
        if not isinstance(rec, dict):
            continue
        for det in rec.get("details") or []:
            if not isinstance(det, dict):
                continue
            uid = str((det.get("approver") or {}).get("userid") or "").strip()
            sptime_raw = det.get("sptime")
            sptime_dt = (
                datetime.fromtimestamp(float(sptime_raw), _TZ_BEIJING).replace(tzinfo=None)
                if sptime_raw
                else None
            )
            approver_nodes.append(
                {
                    "userid": uid,
                    "sp_status": det.get("sp_status", rec.get("sp_status")),
                    "speech": str(det.get("speech") or "").strip(),
                    "sptime": sptime_dt,
                }
            )
    result["approver_nodes"] = approver_nodes

    reasons: list[str] = []
    contents = (raw_payload.get("apply_data") or {}).get("contents") or []
    for ctrl in contents:
        if not isinstance(ctrl, dict):
            continue
        ctype = str(ctrl.get("control") or "")
        title = _extract_title_text(ctrl)
        val = ctrl.get("value") or {}

        if ctype == "Selector":
            chosen = _extract_selector_texts(val)
            first_choice = chosen[0] if chosen else ""
            if "加班类型" in title:
                result["overtime_type"] = first_choice
            elif "现场加班具备条件" in title or "具备条件" in title:
                result["onsite_conditions"] = chosen
            elif "出差性质" in title:
                result["trip_nature"] = first_choice
            elif "食宿" in title:
                result["meal_covered"] = first_choice
            elif "外出类型" in title:
                result["outing_type"] = first_choice
            elif "补卡原因类型" in title:
                result["correction_reason_type"] = first_choice
        elif ctype in ("Text", "Textarea"):
            text_val = str(val.get("text") or "").strip()
            if "关联项目" in title or "客户名称" in title:
                result["project_customer"] = text_val
            elif text_val:
                reasons.append(text_val)
        elif ctype == "File":
            files = val.get("files") or []
            result["attachment_count"] += len(files)

    result["reason_text"] = "；".join(reasons)
    return result


def _approval_covers_date(approval: dict[str, Any], target_date: date) -> bool:
    st = approval.get("start_time")
    et = approval.get("end_time") or st
    if not isinstance(st, datetime) or not isinstance(et, datetime):
        return False
    return st.date() <= target_date <= et.date()


def refresh_open_alerts(
    open_alerts: list[dict[str, Any]],
    fresh_approvals: list[dict[str, Any]],
    fresh_reports: list[dict[str, Any]],
    as_of_date: date,
    statutory_holidays: set[date] | None = None,
) -> dict[str, Any]:
    """阶段 1 上期红黄灯回刷：已补通过审批/日报则清零，超 5 工作日标 overdue_5d=True。"""
    holidays = statutory_holidays or set()
    approved_list = [a for a in fresh_approvals if str(a.get("status", "")).lower() == "approved"]

    cleared: list[dict[str, Any]] = []
    still_open: list[dict[str, Any]] = []
    overdue_5d: list[dict[str, Any]] = []

    for alert in open_alerts:
        uid = alert.get("wecom_userid")
        ev_date = alert.get("event_date")
        created_date = alert.get("created_date") or ev_date
        alert_type = str(alert.get("alert_type") or "")

        is_cleared = False
        if "report" in alert_type:
            for rpt in fresh_reports:
                if rpt.get("wecom_userid") == uid and rpt.get("report_date") == ev_date:
                    is_cleared = True
                    break
        else:
            for app in approved_list:
                if app.get("wecom_userid") == uid and _approval_covers_date(app, ev_date):
                    is_cleared = True
                    break

        item = dict(alert)
        if is_cleared:
            item["cleared"] = True
            item["overdue_5d"] = False
            cleared.append(item)
            continue

        elapsed_workdays = _count_workdays_between(created_date, as_of_date, holidays)
        if elapsed_workdays > 5:
            item["overdue_5d"] = True
            overdue_5d.append(item)
            still_open.append(item)
        else:
            item["overdue_5d"] = False
            still_open.append(item)

    return {
        "cleared": cleared,
        "still_open": still_open,
        "overdue_5d": overdue_5d,
    }


def _punch_dt(p: dict[str, Any]) -> datetime | None:
    dt = p.get("punch_time") or p.get("clock_time")
    return dt if isinstance(dt, datetime) else None


def _check_tech_support_two_level(
    emp_name: str,
    emp_uid: str,
    app: dict[str, Any],
) -> dict[str, Any] | None:
    if emp_name not in TECH_SUPPORT_TWO_LEVEL_NAMES and emp_uid not in TECH_SUPPORT_TWO_LEVEL_IDS:
        return None
    if app.get("approval_type") not in ("overtime", "business_trip"):
        return None

    nodes = app.get("approver_nodes")
    if nodes is None and isinstance(app.get("raw_payload"), dict):
        nodes = extract_upgraded_approval_fields(app["raw_payload"])["approver_nodes"]
    nodes = nodes or []

    approved_ids = {
        str(n.get("userid") or "")
        for n in nodes
        if int(n.get("sp_status", 2)) == 2
    }
    approved_names = {
        str(n.get("name") or "")
        for n in nodes
        if int(n.get("sp_status", 2)) == 2
    }
    has_kong = "KongZiChu" in approved_ids or "孔紫初" in approved_names
    has_xu = "XuHongWei" in approved_ids or "徐宏玮" in approved_names
    if has_kong and has_xu:
        return None

    missing = []
    if not has_kong:
        missing.append("孔紫初初审")
    if not has_xu:
        missing.append("徐宏玮终审")
    return {
        "rule_id": "6.8",
        "approval_no": app.get("approval_no", ""),
        "wecom_userid": emp_uid,
        "employee_name": emp_name,
        "reason": f"技术支持部{app.get('approval_type')}单缺失{'与'.join(missing)}",
    }


def _format_raw_punches(day_punches: list[dict[str, Any]]) -> str:
    if not day_punches:
        return "无打卡记录"
    parts = []
    for p in sorted(day_punches, key=lambda x: _punch_dt(x) or datetime.min):
        dt = _punch_dt(p)
        t_str = dt.strftime("%H:%M") if dt else "??:??"
        ptype = p.get("punch_type") or p.get("clock_type") or "打卡"
        loc = p.get("location_title") or p.get("location_name") or ""
        parts.append(f"{t_str} {ptype}({loc})" if loc else f"{t_str} {ptype}")
    return "；".join(parts)


def run_five_layer_hard_rules(
    employees: list[dict[str, Any]],
    punches: list[dict[str, Any]],
    approvals: list[dict[str, Any]],
    reports: list[dict[str, Any]],
    live_quotas: dict[str, dict[str, float]],
    opening_quotas: dict[str, dict[str, float]],
    period_start: date,
    period_end: date,
    statutory_holidays: set[date] | None = None,
    makeup_workdays: set[date] | None = None,
    prior_month_offset_used_h: dict[str, float] | None = None,
    prior_month_offset_count: dict[str, int] | None = None,
) -> dict[str, Any]:
    """阶段 1 核心引擎：按 5 层先后联动顺序执行 23 条纯代码硬规则。"""
    holidays = statutory_holidays or set()
    makeups = makeup_workdays or set()
    prior_used = prior_month_offset_used_h or {}
    prior_cnt = prior_month_offset_count or {}

    # ── 第 1 层：定主体、排班、销售排除、剔除作废审批单 ─────────────────────
    valid_approvals = [
        a for a in approvals if str(a.get("status", "")).lower() == "approved"
    ]

    employee_rows: list[EmployeePeriodRow] = []
    dossiers: list[CaseDossier] = []
    comp_over_32h: list[CompBacklogRow] = []
    quota_diffs: list[QuotaDiffRow] = []
    interview_list: list[str] = []
    compliance_violations: list[dict[str, Any]] = []
    auto_green_count = 0
    case_seq = 1

    all_days: list[date] = []
    cur = period_start
    while cur <= period_end:
        all_days.append(cur)
        cur += timedelta(days=1)

    for emp in employees:
        uid = str(emp.get("wecom_userid") or "")
        name = str(emp.get("name") or "")
        company = str(emp.get("company_name") or emp.get("company") or "")
        dept = str(emp.get("department") or "")
        role = str(emp.get("role") or "")
        is_active = bool(emp.get("is_active", emp.get("status", "active") == "active"))
        if not is_active:
            # 已离职员工不纳入本期在职考勤统计、人数汇总与逐人明细表
            continue
        pm_owner = str(emp.get("pm_owner") or "孔紫初")

        is_sales = role in settings.SALES_EXCLUDED_ROLES
        is_exempt = name in settings.EXCLUDED_NAMES or uid in settings.EXCLUDED_USERIDS

        uid_lower = uid.lower()
        emp_punches = [p for p in punches if str(p.get("wecom_userid") or "").lower() == uid_lower]
        emp_apps = [a for a in valid_approvals if str(a.get("wecom_userid") or "").lower() == uid_lower]
        emp_reports = [r for r in reports if str(r.get("wecom_userid") or "").lower() == uid_lower]

        # ── 第 2 & 3 层：逐日算工时并按日期先后排队扣月 4h 上限 ──────────────
        expected_days = 0.0
        actual_days = 0.0
        annual_leave_h = 0.0
        comp_leave_h = 0.0
        sick_leave_h = 0.0
        personal_leave_h = 0.0
        suspected_absent_days = 0.0
        month_offset_used = float(prior_used.get(uid, 0.0))
        month_offset_cnt = int(prior_cnt.get(uid, 0))
        period_deducted_h = 0.0
        period_unpaid_h = 0.0
        has_any_issue = False

        # 统计本期已批请假小时（按类型分栏）
        for app in emp_apps:
            if app.get("approval_type") == "leave":
                st = app.get("start_time")
                if isinstance(st, datetime) and period_start <= st.date() <= period_end:
                    hrs = float(app.get("duration_hours") or 0.0)
                    sub = str(app.get("sub_type") or "")
                    if "annual" in sub:
                        annual_leave_h += hrs
                    elif "comp" in sub:
                        comp_leave_h += hrs
                    elif "sick" in sub:
                        sick_leave_h += hrs
                    else:
                        personal_leave_h += hrs

        for day in all_days:
            base_wd = _is_regular_workday(day, holidays, makeups)
            sched_wd = is_employee_scheduled_workday(day, name, base_wd)
            day_punches = [p for p in emp_punches if (_punch_dt(p) and _punch_dt(p).date() == day)]
            day_punches.sort(key=lambda x: _punch_dt(x) or datetime.min)

            # 6.3 瞬移检测（>350km/h，转 IT 排查）
            for i in range(1, len(day_punches)):
                p1, p2 = day_punches[i - 1], day_punches[i]
                t1, t2 = _punch_dt(p1), _punch_dt(p2)
                lat1, lng1 = p1.get("latitude"), p1.get("longitude")
                lat2, lng2 = p2.get("latitude"), p2.get("longitude")
                if t1 and t2 and all(v is not None for v in (lat1, lng1, lat2, lng2)):
                    hrs_diff = (t2 - t1).total_seconds() / 3600.0
                    if hrs_diff > 0:
                        dist_km = calculate_haversine_distance(
                            float(lat1), float(lng1), float(lat2), float(lng2)
                        )
                        if dist_km / hrs_diff > 350.0:
                            has_any_issue = True

            if not sched_wd or not is_active:
                continue
            expected_days += 1.0
            if is_exempt:
                actual_days += 1.0
                continue

            day_leaves = [
                a for a in emp_apps
                if a.get("approval_type") == "leave" and _approval_covers_date(a, day)
            ]
            day_trips = [
                a for a in emp_apps
                if a.get("approval_type") == "business_trip" and _approval_covers_date(a, day)
            ]
            approved_leave_h = sum(float(a.get("duration_hours") or 0.0) for a in day_leaves)

            if approved_leave_h >= settings.FULL_DAY_HOURS or day_trips:
                actual_days += 1.0
                continue

            if len(day_punches) == 0:
                suspected_absent_days += 1.0
                has_any_issue = True
                continue
            if len(day_punches) == 1:
                has_any_issue = True
                continue

            first_dt = _punch_dt(day_punches[0])
            last_dt = _punch_dt(day_punches[-1])
            assert first_dt is not None and last_dt is not None

            # 半天请假且工作区间不跨越午休时，净工时 = 打卡跨度 + 已批短假（避免重扣 0.5h 午休）
            if approved_leave_h >= 4.0 and (first_dt.hour >= 13 or last_dt.hour <= 12):
                span_h = max((last_dt - first_dt).total_seconds() / 3600.0, 0.0)
                shortfall = max(settings.FULL_DAY_HOURS - approved_leave_h - span_h, 0.0)
                status_str = "normal" if shortfall == 0.0 else "pending_reconciliation"
            else:
                verdict = evaluate_daily_work_hours(
                    workday=day,
                    first_punch=first_dt,
                    last_punch=last_dt,
                    approved_partial_leave_hours=approved_leave_h,
                )
                shortfall = verdict.shortfall_hours
                status_str = verdict.status

            if status_str == "normal":
                actual_days += 1.0
            elif status_str == "absent":
                suspected_absent_days += 1.0
                has_any_issue = True
            else:
                actual_days += 1.0
                has_any_issue = True
                remaining_cap = max(
                    settings.PASSIVE_OFFSET_MONTHLY_CAP_HOURS - month_offset_used, 0.0
                )
                deducted = min(shortfall, remaining_cap)
                overflow = max(shortfall - deducted, 0.0)
                month_offset_used = round(month_offset_used + deducted, 2)
                month_offset_cnt += 1
                period_deducted_h = round(period_deducted_h + deducted, 2)
                period_unpaid_h = round(period_unpaid_h + overflow, 2)

        if month_offset_cnt > settings.PASSIVE_OFFSET_TALK_THRESHOLD_COUNT:
            interview_list.append(
                f"{name}（当月非公抵扣已达 {month_offset_cnt} 次，"
                f"累计抵扣 {period_deducted_h}h，建议无酬缺勤 {period_unpaid_h}h）"
            )

        # ── 第 4 层：加班三栏分类 + 6.8 合规检查 + 装配 18 类疑难案卷 ──────────
        ot_weekday_h = 0.0
        ot_weekend_h = 0.0
        ot_holiday_h = 0.0
        trip_days = 0.0

        for app in emp_apps:
            atype = str(app.get("approval_type") or "")
            st = app.get("start_time")
            et = app.get("end_time") or st
            if not isinstance(st, datetime):
                continue
            ev_date = st.date()
            if not (period_start <= ev_date <= period_end):
                continue

            violation = _check_tech_support_two_level(name, uid, app)
            if violation:
                compliance_violations.append(violation)
                has_any_issue = True

            if atype == "overtime":
                has_any_issue = True
                hrs = float(app.get("duration_hours") or 0.0)
                is_stat = ev_date in holidays
                base_wd = _is_regular_workday(ev_date, holidays, makeups)

                if is_sales:
                    # 销售排除岗位绝不记调休或普通加班
                    pass
                elif is_stat:
                    ot_holiday_h = round(ot_holiday_h + hrs, 2)
                elif is_employee_overtime_comp_day(ev_date, name, base_wd, is_stat):
                    ot_weekend_h = round(ot_weekend_h + hrs, 2)
                else:
                    ot_weekday_h = round(ot_weekday_h + hrs, 2)

                sp_no = str(app.get("approval_no") or f"SP-{case_seq:02d}")
                day_p = [
                    p for p in emp_punches if (_punch_dt(p) and _punch_dt(p).date() == ev_date)
                ]
                day_r = [r for r in emp_reports if r.get("report_date") == ev_date]
                reason_str = str(app.get("reason_text") or app.get("reason") or "")
                dossiers.append(
                    CaseDossier(
                        case_id=f"CASE-{case_seq:02d}",
                        employee_name=name,
                        wecom_userid=uid,
                        company_name=company,
                        department=dept,
                        role=role,
                        is_sales_excluded=is_sales,
                        event_date=ev_date,
                        rule_candidates=["4.1", "4.5"],
                        available_short_ids=[f"CASE-{case_seq:02d}", sp_no],
                        is_statutory_holiday=is_stat,
                        is_summer_high_temp_month=ev_date.month in settings.HIGH_TEMP_MONTHS,
                        approved_overtime_hours=hrs,
                        month_passive_offset_used_h=month_offset_used,
                        raw_evidence=RawEvidenceBundle(
                            raw_punches=_format_raw_punches(day_p),
                            raw_approval_no=sp_no,
                            raw_approval_type="加班申请",
                            raw_approval_status="已通过",
                            raw_approval_range=f"{st.strftime('%Y-%m-%d %H:%M')} – "
                            f"{et.strftime('%H:%M') if isinstance(et, datetime) else ''}",
                            raw_approval_reason=reason_str,
                            raw_daily_report=(
                                str(day_r[0].get("work_summary") or "已提交")
                                if day_r
                                else "未提交"
                            ),
                        ),
                    )
                )
                case_seq += 1

            elif atype == "business_trip":
                has_any_issue = True
                hrs = float(app.get("duration_hours") or 8.0)
                trip_days = round(trip_days + max(hrs / 8.0, 0.5), 2)
                sp_no = str(app.get("approval_no") or f"SP-{case_seq:02d}")
                day_p = [
                    p for p in emp_punches if (_punch_dt(p) and _punch_dt(p).date() == ev_date)
                ]
                trip_reason = str(app.get("reason_text") or app.get("reason") or "")
                dossiers.append(
                    CaseDossier(
                        case_id=f"CASE-{case_seq:02d}",
                        employee_name=name,
                        wecom_userid=uid,
                        company_name=company,
                        department=dept,
                        role=role,
                        is_sales_excluded=is_sales,
                        event_date=ev_date,
                        rule_candidates=["5.3", "5.4", "5.6", "5.7"],
                        available_short_ids=[f"CASE-{case_seq:02d}", sp_no],
                        is_statutory_holiday=ev_date in holidays,
                        is_summer_high_temp_month=ev_date.month in settings.HIGH_TEMP_MONTHS,
                        approved_overtime_hours=0.0,
                        month_passive_offset_used_h=month_offset_used,
                        raw_evidence=RawEvidenceBundle(
                            raw_punches=_format_raw_punches(day_p),
                            raw_approval_no=sp_no,
                            raw_approval_type="出差申请",
                            raw_approval_status="已通过",
                            raw_approval_reason=trip_reason,
                        ),
                    )
                )
                case_seq += 1

        # ── 第 5 层：应有余额汇总、双向对账差异表、在职超 32h 调休名单 ─────────
        open_q = opening_quotas.get(uid) or {}
        live_q = live_quotas.get(uid) or {}
        open_annual = float(open_q.get("annual_h", 0.0))
        open_comp = float(open_q.get("comp_h", 0.0))
        live_annual = float(live_q.get("annual_h", open_annual))
        live_comp = float(live_q.get("comp_h", open_comp))

        expected_annual = round(open_annual - annual_leave_h, 2)
        expected_comp = round(open_comp + ot_weekend_h - comp_leave_h - period_deducted_h, 2)

        if abs(expected_comp - live_comp) > 1e-6:
            quota_diffs.append(
                QuotaDiffRow(
                    name=name,
                    company=company,
                    leave_type="调休假(id=4)",
                    expected_h=expected_comp,
                    wecom_live_h=live_comp,
                    diff_h=round(expected_comp - live_comp, 2),
                    reason_and_sp_nos=(
                        f"期初{open_comp}h + 核准调休{ot_weekend_h}h "
                        f"- 已休{comp_leave_h}h - 抵扣{period_deducted_h}h = {expected_comp}h"
                    ),
                )
            )
        if abs(expected_annual - live_annual) > 1e-6:
            annual_reason = f"期初{open_annual}h - 已休{annual_leave_h}h = {expected_annual}h"
            quota_diffs.append(
                QuotaDiffRow(
                    name=name,
                    company=company,
                    leave_type="年假(id=1)",
                    expected_h=expected_annual,
                    wecom_live_h=live_annual,
                    diff_h=round(expected_annual - live_annual, 2),
                    reason_and_sp_nos=annual_reason,
                )
            )

        if is_active and expected_comp > settings.VACATION_COMP_BACKLOG_WARN_HOURS:
            comp_over_32h.append(
                CompBacklogRow(
                    name=name,
                    company=company,
                    dept=dept,
                    balance_h=expected_comp,
                    balance_days=round(expected_comp / 8.0, 2),
                    pm_owner=pm_owner,
                )
            )

        role_tag = "全职·销售排除" if is_sales else ("免打卡" if is_exempt else "全职·标准坐班")
        if not has_any_issue and is_active:
            auto_green_count += 1

        employee_rows.append(
            EmployeePeriodRow(
                name=name,
                wecom_userid=uid,
                company_name=company,
                dept=dept,
                role_tag=role_tag,
                expected_days=expected_days,
                actual_days=actual_days,
                annual_leave_h=round(annual_leave_h, 2),
                comp_leave_h=round(comp_leave_h, 2),
                sick_leave_h=round(sick_leave_h, 2),
                personal_leave_h=round(personal_leave_h, 2),
                deducted_h=period_deducted_h,
                unpaid_absence_h=period_unpaid_h,
                suspected_absent_days=suspected_absent_days,
                ot_weekday_h=ot_weekday_h,
                ot_weekend_h=ot_weekend_h,
                ot_holiday_h=ot_holiday_h,
                trip_days=trip_days,
                expected_annual_h=expected_annual,
                live_annual_h=live_annual,
                expected_comp_h=expected_comp,
                live_comp_h=live_comp,
                status_badge="🟢 正常" if not has_any_issue else "🟡 待核/有案卷",
            )
        )

    return {
        "employee_rows": employee_rows,
        "dossiers": dossiers,
        "auto_green_count": auto_green_count,
        "comp_over_32h": comp_over_32h,
        "quota_diffs": quota_diffs,
        "interview_list": interview_list,
        "compliance_violations": compliance_violations,
    }
