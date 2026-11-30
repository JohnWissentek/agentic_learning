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
from attendance_audit_integration.payroll_cycle import get_payroll_cycle_start
from attendance_audit_integration.schemas import (
    AnnualBaselineMeta,
    AuditTriggerType,
    CaseDossier,
    CaseVerdict,
    CompBacklogRow,
    EmployeePeriodRow,
    QuotaDiffRow,
    RawEvidenceBundle,
    TrafficLight,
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


def _approval_day_hours(
    app: dict[str, Any],
    target_day: date,
    *,
    window_end_hm: tuple[int, int] = (17, 0),
) -> float:
    """计算一张已通过审批单在 target_day 当天有效覆盖的小时数（最多 8.0h）。

    - 单日单据（起止在同一天）：优先取显式 duration_hours（上限 8.0h），缺失时按区间重叠计算；
    - 跨天单据：按单据起止时间与当天 08:30–17:00（外出单至 18:30）的重叠小时计算，封顶 8.0h。
    """
    st = app.get("start_time")
    et = app.get("end_time") or st
    if not isinstance(st, datetime) or not isinstance(et, datetime):
        return 0.0
    if not (st.date() <= target_day <= et.date()):
        return 0.0
    if st.date() == et.date():
        dur = float(app.get("duration_hours") or 0.0)
        if dur > 0.0:
            return round(min(dur, settings.FULL_DAY_HOURS), 2)
    win_start = datetime(target_day.year, target_day.month, target_day.day, 8, 30)
    win_end = datetime(
        target_day.year, target_day.month, target_day.day, window_end_hm[0], window_end_hm[1]
    )
    ov_start = max(st, win_start)
    ov_end = min(et, win_end)
    if ov_end <= ov_start:
        return 0.0
    hrs = (ov_end - ov_start).total_seconds() / 3600.0
    return round(min(hrs, settings.FULL_DAY_HOURS), 2)


def _classify_leave_bucket(sub_type: str, reason: str = "") -> str:
    """按假别归类为 annual / comp / sick / personal / other（婚假产假等归入 other，绝不并入事假）。"""
    sub = str(sub_type or "").lower()
    txt = f"{sub} {reason}"
    if "annual" in sub or "年假" in txt:
        return "annual"
    if "comp" in sub or "调休" in txt or "倒休" in txt:
        return "comp"
    if "sick" in sub or "病假" in txt:
        return "sick"
    if "personal" in sub or "unpaid" in sub or "事假" in txt:
        return "personal"
    return "other"


_SP_STATUS_LABELS: dict[int, str] = {
    1: "审批中",
    2: "已同意",
    3: "已驳回",
    4: "已转审",
    10: "会签中",
}


def _format_approval_nodes(app: dict[str, Any], name_by_uid: dict[str, str]) -> str:
    """按审批顺序列出审批人姓名（忽略 userid 大小写查找花名册，找不到保留 userid）与状态。"""
    nodes = app.get("approver_nodes")
    if nodes is None and isinstance(app.get("raw_payload"), dict):
        nodes = extract_upgraded_approval_fields(app["raw_payload"]).get("approver_nodes")
    if not nodes:
        return ""
    parts: list[str] = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        uid = str(node.get("userid") or "").strip()
        disp = str(node.get("name") or "").strip() or name_by_uid.get(uid.lower()) or uid
        if not disp:
            continue
        st_code = int(node.get("sp_status", 2) or 0)
        st_lbl = _SP_STATUS_LABELS.get(st_code, f"状态{st_code}")
        parts.append(f"{disp}（{st_lbl}）")
    return " → ".join(parts)


def _format_approval_form_fields(app: dict[str, Any]) -> str:
    """汇总 2026-11-29 升级后的企微表单结构化字段（加班类型/具备条件/出差性质/食宿/外出/补卡原因）。"""
    upgraded: dict[str, Any] = {}
    if isinstance(app.get("raw_payload"), dict) and app["raw_payload"]:
        upgraded = extract_upgraded_approval_fields(app["raw_payload"])
    specs = (
        ("加班类型", "overtime_type"),
        ("关联项目/客户", "project_customer"),
        ("现场具备条件", "onsite_conditions"),
        ("出差性质", "trip_nature"),
        ("食宿是否包餐", "meal_covered"),
        ("外出类型", "outing_type"),
        ("补卡原因类型", "correction_reason_type"),
    )
    parts: list[str] = []
    for label, key in specs:
        val = app.get(key)
        if not val:
            val = upgraded.get(key)
        if isinstance(val, list):
            joined = "、".join(str(x).strip() for x in val if str(x).strip())
            if joined:
                parts.append(f"{label}：{joined}")
        elif val is not None and str(val).strip():
            parts.append(f"{label}：{str(val).strip()}")
    return "；".join(parts)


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
        uid = str(alert.get("wecom_userid") or "")
        uid_lower = uid.lower()
        ev_date = alert.get("event_date")
        created_date = alert.get("created_date") or ev_date
        alert_type = str(alert.get("alert_type") or "")
        source_sp_no = str(alert.get("source_approval_no") or "")

        is_cleared = False
        if "report" in alert_type:
            for rpt in fresh_reports:
                if (
                    str(rpt.get("wecom_userid") or "").lower() == uid_lower
                    and rpt.get("report_date") == ev_date
                ):
                    is_cleared = True
                    break
        elif alert_type == "conflict_or_verify":
            # 冲突/核验类红黄灯绝不能被引发告警的同一张审批单“自己清零自己”
            if source_sp_no:
                matched_source = [
                    a for a in fresh_approvals if str(a.get("approval_no") or "") == source_sp_no
                ]
                if matched_source and all(
                    str(a.get("status", "")).lower() != "approved" for a in matched_source
                ):
                    is_cleared = True
            if not is_cleared:
                for app in approved_list:
                    sp = str(app.get("approval_no") or "")
                    if (
                        str(app.get("wecom_userid") or "").lower() == uid_lower
                        and _approval_covers_date(app, ev_date)
                        and (not source_sp_no or sp != source_sp_no)
                    ):
                        is_cleared = True
                        break
        else:
            for app in approved_list:
                if (
                    str(app.get("wecom_userid") or "").lower() == uid_lower
                    and _approval_covers_date(app, ev_date)
                ):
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


def _is_real_punch(p: dict[str, Any]) -> bool:
    """过滤企微 getcheckindata 返回的“未打卡”占位记录（其时间仅为班次默认时间 08:30/17:00，非真实打卡）。"""
    if _punch_dt(p) is None:
        return False
    exc = str(p.get("exception_type") or "")
    if "未打卡" in exc:
        return False
    return True


def _report_label(r: dict[str, Any]) -> str:
    tpl_id = str(r.get("template_id") or "")
    if r.get("is_service_report") or tpl_id == settings.WECOM_JOURNAL_TEMPLATES.get("field_service_report"):
        sign_tag = "客户已签字" if r.get("is_customer_signed") else "客户未签字"
        return f"现场技术支持工作报告({sign_tag})"
    if tpl_id == settings.WECOM_JOURNAL_TEMPLATES.get("field_daily_report"):
        return "现场每日10分钟工作报告"
    if tpl_id == settings.WECOM_JOURNAL_TEMPLATES.get("rd_maintenance_daily"):
        return "研发/返厂维护日报"
    if tpl_id == settings.WECOM_JOURNAL_TEMPLATES.get("finance_daily_report"):
        return "财务工作简报"
    if tpl_id == settings.WECOM_JOURNAL_TEMPLATES.get("morning_briefing"):
        return "晨会简报"
    return "每日工作日报"


def _summarize_reports(day_reports: list[dict[str, Any]], include_date: bool = False) -> tuple[str, str]:
    """合并同一天或同一出差区间内的全部汇报，绝不丢弃第 2 份及以上日报，并同步返回服务报告签字状态。"""
    if not day_reports:
        return "未提交", "不适用 / 未提交"
    parts: list[str] = []
    svc_states: list[str] = []
    for r in sorted(day_reports, key=lambda x: (str(x.get("report_date") or ""), str(x.get("template_id") or ""))):
        lbl = _report_label(r)
        d_prefix = f"{r.get('report_date')} " if include_date and r.get("report_date") else ""
        summary = str(r.get("work_summary") or "已提交").strip()
        if len(summary) > 800:
            summary = summary[:800] + "…"
        parts.append(f"【{d_prefix}{lbl}】{summary}")
        if r.get("is_service_report") or str(r.get("template_id") or "") == settings.WECOM_JOURNAL_TEMPLATES.get("field_service_report"):
            svc_states.append(
                f"{r.get('report_date') or ''}已签字"
                if r.get("is_customer_signed")
                else f"{r.get('report_date') or ''}已提交但无客户签字"
            )
    svc_text = "；".join(svc_states) if svc_states else "不适用 / 未提交"
    return "\n".join(parts), svc_text


def _format_trip_punches(
    emp_punches: list[dict[str, Any]],
    overlap_days: list[date],
) -> str:
    """汇总出差重叠区间内每日真实打卡轨迹，显式标出 0 打卡天数（防漏抓全周未打卡）。"""
    by_day: dict[date, list[dict[str, Any]]] = {}
    for p in emp_punches:
        dt = _punch_dt(p)
        if dt and dt.date() in overlap_days:
            by_day.setdefault(dt.date(), []).append(p)
    no_punch_days = [d for d in overlap_days if not by_day.get(d)]
    total_real = sum(len(v) for v in by_day.values())
    if total_real == 0:
        return (
            f"【出差打卡核查：本期出差 {len(overlap_days)} 天"
            f"（{overlap_days[0]} ~ {overlap_days[-1]}）真实有效打卡 0 次（全部未打卡）】"
        )
    segments: list[str] = []
    if no_punch_days:
        miss_s = "、".join(d.strftime("%m-%d") for d in no_punch_days)
        segments.append(
            f"【出差打卡核查：本期 {len(overlap_days)} 天中有 {len(no_punch_days)} 天无任何真实打卡（{miss_s}）】"
        )
    for d in overlap_days:
        dps = by_day.get(d)
        if dps:
            segments.append(f"{d.strftime('%m-%d')}: {_format_raw_punches(dps)}")
    return " ｜ ".join(segments)


def _is_in_lieu_rest_day(d: date) -> bool:
    """调休形成的休息日（如国庆第 6~8 天）不属于法定节假日，加班走调休栏而非 300%。"""
    try:
        from chinese_calendar import is_in_lieu

        return bool(is_in_lieu(d))
    except Exception:
        return False


def _approval_submit_time(app: dict[str, Any]) -> datetime | None:
    st = app.get("submit_time")
    if isinstance(st, datetime):
        return st
    raw = app.get("raw_payload")
    if isinstance(raw, dict) and raw:
        return extract_upgraded_approval_fields(raw).get("submit_time")
    return None


def _check_tech_support_two_level(
    emp_name: str,
    emp_uid: str,
    app: dict[str, Any],
) -> dict[str, Any] | None:
    """规则 6.8：技术支持部加班/出差单须“孔紫初初审 + 徐宏玮终审”（2026-11-29 流程改造后提交的单据才检查）。"""
    tech_ids_lower = {x.lower() for x in TECH_SUPPORT_TWO_LEVEL_IDS}
    if emp_name not in TECH_SUPPORT_TWO_LEVEL_NAMES and emp_uid.lower() not in tech_ids_lower:
        return None
    if app.get("approval_type") not in ("overtime", "business_trip"):
        return None

    submit_dt = _approval_submit_time(app)
    effective = date.fromisoformat(settings.TECH_SUPPORT_TWO_LEVEL_EFFECTIVE_DATE)
    if submit_dt is not None and submit_dt.date() < effective:
        # 流程改造（2026-11-29）前提交的单据按旧流程审批，不追溯；取不到提交时间的单据保守照查
        return None

    nodes = app.get("approver_nodes")
    if nodes is None and isinstance(app.get("raw_payload"), dict):
        nodes = extract_upgraded_approval_fields(app["raw_payload"])["approver_nodes"]
    nodes = nodes or []

    approved = [n for n in nodes if int(n.get("sp_status", 2) or 0) == 2]
    approved_ids = {str(n.get("userid") or "").strip().lower() for n in approved}
    approved_names = {str(n.get("name") or "").strip() for n in approved}
    first_ids = {x.lower() for x in settings.TECH_SUPPORT_FIRST_APPROVER_IDS}
    final_ids = {x.lower() for x in settings.TECH_SUPPORT_FINAL_APPROVER_IDS}
    has_kong = bool(approved_ids & first_ids) or bool(
        approved_names & set(settings.TECH_SUPPORT_FIRST_APPROVER_NAMES)
    )
    has_xu = bool(approved_ids & final_ids) or bool(
        approved_names & set(settings.TECH_SUPPORT_FINAL_APPROVER_NAMES)
    )
    # 规则 6.8 豁免：技术支持部售后远程支持、周末发货协同类加班单，仅需孔紫初审批即可，不要求徐宏玮终审
    require_xu = True
    if app.get("approval_type") == "overtime":
        ot_type = str(app.get("overtime_type") or "")
        reason_txt = str(app.get("reason_text") or app.get("reason") or "")
        if not ot_type and isinstance(app.get("raw_payload"), dict) and app["raw_payload"]:
            up = extract_upgraded_approval_fields(app["raw_payload"])
            ot_type = str(up.get("overtime_type") or "")
            if not reason_txt:
                reason_txt = str(up.get("reason_text") or "")
        exempt_probe = f"{ot_type} {reason_txt}"
        if "远程" in exempt_probe or "发货" in exempt_probe:
            require_xu = False

    if has_kong and (has_xu or not require_xu):
        return None

    missing = []
    if not has_kong:
        missing.append("孔紫初初审")
    if require_xu and not has_xu:
        missing.append("徐宏玮终审")
    type_label = "加班" if app.get("approval_type") == "overtime" else "出差"
    return {
        "rule_id": "6.8",
        "approval_no": str(app.get("approval_no") or ""),
        "approval_type_label": type_label,
        "wecom_userid": emp_uid,
        "employee_name": emp_name,
        "missing": missing,
        "reason": f"技术支持部{type_label}单缺失{'与'.join(missing)}",
    }


def _hard_card(
    *,
    name: str,
    uid: str,
    company: str,
    dept: str,
    event_date: date,
    light: str,
    category_title: str,
    rule_id: str,
    evidence: RawEvidenceBundle,
    verdict_reason: str,
    action_owner: str,
    recommended_action: str,
    clearance_deadline: str,
) -> dict[str, Any]:
    return {
        "employee_name": name,
        "wecom_userid": uid,
        "company_name": company,
        "department": dept,
        "event_date": event_date,
        "light": light,
        "category_title": category_title,
        "rule_id": rule_id,
        "evidence": evidence,
        "verdict_reason": verdict_reason,
        "action_owner": action_owner,
        "recommended_action": recommended_action,
        "clearance_deadline": clearance_deadline,
    }


def _quota_for_employee(
    *,
    name: str,
    company: str,
    dept: str,
    pm_owner: str,
    open_q: dict[str, float],
    live_q: dict[str, float],
    has_anchor: bool,
    annual_leave_h: float,
    comp_leave_h: float,
    ot_weekend_h: float,
    deducted_h: float,
) -> dict[str, Any]:
    """第 5 层：按期初锚点 + 本期系统认定变动算应有余额，与企微实时余额双向比对。"""
    live_annual = float(live_q.get("annual_h", 0.0))
    live_comp = float(live_q.get("comp_h", 0.0))
    diffs: list[QuotaDiffRow] = []
    if not has_anchor:
        # 无连续期初锚点：本期不报差额，应有余额直接取实时余额（下期起滚动比对）
        expected_annual, expected_comp = live_annual, live_comp
    else:
        open_annual = float(open_q.get("annual_h", live_annual))
        open_comp = float(open_q.get("comp_h", live_comp))
        expected_annual = round(open_annual - annual_leave_h, 2)
        expected_comp = round(open_comp + ot_weekend_h - comp_leave_h - deducted_h, 2)
        if abs(expected_comp - live_comp) > 1e-6:
            diffs.append(
                QuotaDiffRow(
                    name=name,
                    company=company,
                    leave_type="调休假(id=4)",
                    expected_h=expected_comp,
                    wecom_live_h=live_comp,
                    diff_h=round(expected_comp - live_comp, 2),
                    reason_and_sp_nos=(
                        f"上期末企微{open_comp}h + 本期核准调休{ot_weekend_h}h "
                        f"- 本期已休{comp_leave_h}h - 本期迟到早退抵扣{deducted_h}h = {expected_comp}h"
                    ),
                )
            )
        if abs(expected_annual - live_annual) > 1e-6:
            diffs.append(
                QuotaDiffRow(
                    name=name,
                    company=company,
                    leave_type="年假(id=1)",
                    expected_h=expected_annual,
                    wecom_live_h=live_annual,
                    diff_h=round(expected_annual - live_annual, 2),
                    reason_and_sp_nos=(
                        f"上期末企微{open_annual}h - 本期已休{annual_leave_h}h = {expected_annual}h"
                    ),
                )
            )
    backlog = None
    if expected_comp > settings.VACATION_COMP_BACKLOG_WARN_HOURS:
        backlog = CompBacklogRow(
            name=name,
            company=company,
            dept=dept,
            balance_h=expected_comp,
            balance_days=round(expected_comp / 8.0, 2),
            pm_owner=pm_owner,
        )
    return {
        "expected_annual": expected_annual,
        "live_annual": live_annual,
        "expected_comp": expected_comp,
        "live_comp": live_comp,
        "diffs": diffs,
        "backlog": backlog,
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
    statutory_pay_days: set[date] | None = None,
    prior_month_offset_used_h: dict[str, float] | None = None,
    prior_month_offset_count: dict[str, int] | None = None,
    offset_ledger: dict[str, dict[str, dict[str, float]]] | None = None,
    attendance_event_ledger: dict[str, dict[str, str]] | None = None,
    has_quota_anchor: bool = True,
) -> dict[str, Any]:
    """阶段 1 核心引擎：按 5 层先后联动顺序执行纯代码硬规则。

    - `statutory_pay_days` 传入时，仅法定节假日当天加班进 300% 栏，补假/调休休息日/普通周末进调休栏；
    - 被动抵扣按计薪周期（上月 26 日 ~ 本月 25 日）累计，`offset_ledger` 保证重跑幂等；
    - `attendance_event_ledger` 记录近 12 个月疑似旷工与单侧缺卡日期，触发 12 个月滚动预警。
    """
    holidays = statutory_holidays or set()
    makeups = makeup_workdays or set()
    prior_used = prior_month_offset_used_h or {}
    prior_cnt = prior_month_offset_count or {}
    ledger_all = offset_ledger or {}
    event_ledger_all = attendance_event_ledger or {}
    cap_h = settings.PASSIVE_OFFSET_MONTHLY_CAP_HOURS

    def _is_statutory_pay_day(d: date) -> bool:
        if statutory_pay_days is not None:
            return d in statutory_pay_days
        return d in holidays and not _is_in_lieu_rest_day(d)

    # 花名册 userid(小写) -> 姓名映射（覆盖所有员工 + 配置审批人，供审批节点链解析姓名）
    name_by_uid: dict[str, str] = {}
    for uid_cfg in settings.TECH_SUPPORT_FIRST_APPROVER_IDS:
        name_by_uid[uid_cfg.lower()] = settings.TECH_SUPPORT_FIRST_APPROVER_NAMES[0]
    for uid_cfg in settings.TECH_SUPPORT_FINAL_APPROVER_IDS:
        name_by_uid[uid_cfg.lower()] = settings.TECH_SUPPORT_FINAL_APPROVER_NAMES[0]
    for e in employees:
        eu = str(e.get("wecom_userid") or "").strip()
        en = str(e.get("name") or "").strip()
        if eu and en:
            name_by_uid[eu.lower()] = en

    # ── 第 1 层：定主体、排班、销售排除、剔除作废审批单 ─────────────────────
    valid_approvals = [
        a for a in approvals if str(a.get("status", "")).lower() == "approved"
    ]

    employee_rows: list[EmployeePeriodRow] = []
    dossiers: list[CaseDossier] = []
    comp_over_32h: list[CompBacklogRow] = []
    quota_diffs: list[QuotaDiffRow] = []
    interview_list: list[str] = []
    missing_daily_reports: list[str] = []
    rolling_12m_warnings: list[str] = []
    compliance_violations: list[dict[str, Any]] = []
    hard_anomalies: list[dict[str, Any]] = []
    offset_day_entries: dict[str, dict[str, dict[str, float]]] = {}
    attendance_event_entries: dict[str, dict[str, str]] = {}
    overtime_case_meta: dict[str, dict[str, Any]] = {}
    quota_inputs: dict[str, dict[str, Any]] = {}
    auto_green_count = 0
    case_seq = 1

    morning_tpl_id = settings.WECOM_JOURNAL_TEMPLATES.get("morning_briefing", "")

    all_days: list[date] = []
    cur = period_start
    while cur <= period_end:
        all_days.append(cur)
        cur += timedelta(days=1)
    period_day_set = set(all_days)

    for emp in employees:
        uid = str(emp.get("wecom_userid") or "")
        name = str(emp.get("name") or "")
        company = str(emp.get("company_name") or emp.get("company") or "")
        dept = str(emp.get("department") or emp.get("role") or "")
        role = str(emp.get("role") or "")
        is_active = bool(emp.get("is_active", emp.get("status", "active") == "active"))
        if not is_active:
            # 已离职员工不纳入本期在职考勤统计、人数汇总与逐人明细表
            continue
        pm_owner = str(emp.get("pm_owner") or "孔紫初")

        is_sales = ("销售" in role) or (role in settings.SALES_EXCLUDED_ROLES)
        is_exempt = name in settings.EXCLUDED_NAMES or uid in settings.EXCLUDED_USERIDS

        uid_lower = uid.lower()
        emp_punches = [
            p
            for p in punches
            if str(p.get("wecom_userid") or "").lower() == uid_lower and _is_real_punch(p)
        ]
        emp_apps = [a for a in valid_approvals if str(a.get("wecom_userid") or "").lower() == uid_lower]
        emp_reports = [r for r in reports if str(r.get("wecom_userid") or "").lower() == uid_lower]
        submitted_report_dates = {
            r.get("report_date")
            for r in emp_reports
            if isinstance(r.get("report_date"), date)
            and str(r.get("template_id") or "") != morning_tpl_id
        }

        # ── 第 2 & 3 层：逐日算工时并按日期先后排队扣月 4h 上限 ──────────────
        expected_days = 0.0
        actual_days = 0.0
        expected_report_dates: set[date] = set()
        annual_leave_h = 0.0
        comp_leave_h = 0.0
        sick_leave_h = 0.0
        personal_leave_h = 0.0
        other_leave_h = 0.0
        suspected_absent_days = 0.0
        period_deducted_h = 0.0
        period_unpaid_h = 0.0
        has_any_issue = False
        absent_days_info: list[tuple[date, str]] = []
        single_punch_info: list[tuple[date, str]] = []
        teleport_info: list[str] = []
        unverified_trip_days: list[tuple[date, str]] = []
        conflict_leave_days: list[tuple[date, list[str], list[str]]] = []
        leave_with_punch_days: list[tuple[date, list[str], str]] = []
        emp_violations: list[dict[str, Any]] = []
        emp_offset_entries: dict[str, dict[str, float]] = {}

        # 计薪周期累计账本：历史条目（早于本期开始日）按周期汇总已用额度与次数
        cycle_state: dict[date, dict[str, float]] = {}
        for led_uid, entries in ledger_all.items():
            if str(led_uid).lower() != uid_lower:
                continue
            for d_iso, entry in (entries or {}).items():
                try:
                    d_val = date.fromisoformat(str(d_iso))
                except ValueError:
                    continue
                if d_val >= period_start:
                    continue
                cs = get_payroll_cycle_start(d_val)
                st_c = cycle_state.setdefault(cs, {"used": 0.0, "count": 0.0})
                st_c["used"] = round(st_c["used"] + float(entry.get("deducted_h", 0.0) or 0.0), 2)
                st_c["count"] += 1
        if uid in prior_used or uid in prior_cnt:
            cs0 = get_payroll_cycle_start(period_start)
            st0 = cycle_state.setdefault(cs0, {"used": 0.0, "count": 0.0})
            st0["used"] = round(st0["used"] + float(prior_used.get(uid, 0.0)), 2)
            st0["count"] += int(prior_cnt.get(uid, 0))
        touched_cycles: set[date] = set()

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
                            teleport_info.append(
                                f"{day.strftime('%m-%d')} {t1.strftime('%H:%M')}→{t2.strftime('%H:%M')} "
                                f"相距约{round(dist_km)}公里（约{round(dist_km / hrs_diff)}公里/小时）"
                            )

            # B-02：按天拆分请假小时（不把跨天整单时长重复算到每一天）
            day_leaves = [
                a for a in emp_apps
                if a.get("approval_type") == "leave" and _approval_covers_date(a, day)
            ]
            day_leave_pairs = [(a, _approval_day_hours(a, day)) for a in day_leaves]
            approved_leave_h = round(
                min(sum(h for _, h in day_leave_pairs), settings.FULL_DAY_HOURS), 2
            )

            # 规则 3.7：同一天既有全天已批请假（≥8h），又有已批加班或出差 → 审批冲突黄灯
            if approved_leave_h >= settings.FULL_DAY_HOURS:
                conflicts = [
                    a for a in emp_apps
                    if a.get("approval_type") in ("overtime", "business_trip")
                    and _approval_covers_date(a, day)
                ]
                if conflicts:
                    has_any_issue = True
                    leave_nos = [str(a.get("approval_no") or "") for a in day_leaves if a.get("approval_no")]
                    conf_nos = [str(a.get("approval_no") or "") for a in conflicts if a.get("approval_no")]
                    conflict_leave_days.append((day, leave_nos, conf_nos))

            # 本期各假种小时累计（应出勤工作日累加；或单日假明确落在当日）
            for app, hrs_day in day_leave_pairs:
                if hrs_day <= 0.0:
                    continue
                st_a = app.get("start_time")
                et_a = app.get("end_time") or st_a
                is_single_day = isinstance(st_a, datetime) and isinstance(et_a, datetime) and st_a.date() == et_a.date()
                if not sched_wd and not is_single_day:
                    continue
                bucket = _classify_leave_bucket(
                    str(app.get("sub_type") or ""),
                    str(app.get("reason_text") or app.get("reason") or ""),
                )
                if bucket == "annual":
                    annual_leave_h = round(annual_leave_h + hrs_day, 2)
                elif bucket == "comp":
                    comp_leave_h = round(comp_leave_h + hrs_day, 2)
                elif bucket == "sick":
                    sick_leave_h = round(sick_leave_h + hrs_day, 2)
                elif bucket == "personal":
                    personal_leave_h = round(personal_leave_h + hrs_day, 2)
                else:
                    other_leave_h = round(other_leave_h + hrs_day, 2)

            if not sched_wd or not is_active:
                continue
            expected_days += 1.0
            if is_exempt:
                actual_days += 1.0
                continue

            day_trips = [
                a for a in emp_apps
                if a.get("approval_type") == "business_trip" and _approval_covers_date(a, day)
            ]
            day_outings = [
                a for a in emp_apps
                if a.get("approval_type") == "outing" and _approval_covers_date(a, day)
            ]
            approved_outing_h = round(
                min(
                    sum(_approval_day_hours(a, day, window_end_hm=(18, 30)) for a in day_outings),
                    settings.FULL_DAY_HOURS,
                ),
                2,
            )
            approved_offset_h = round(
                min(approved_leave_h + approved_outing_h, settings.FULL_DAY_HOURS), 2
            )

            if approved_leave_h < settings.FULL_DAY_HOURS:
                expected_report_dates.add(day)

            if approved_leave_h >= settings.FULL_DAY_HOURS:
                # 规则 6.4：全天请假（≥8h）当天却有 ≥2 次真实打卡 → 黄灯核实
                if len(day_punches) >= 2:
                    has_any_issue = True
                    leave_nos = [str(a.get("approval_no") or "") for a in day_leaves if a.get("approval_no")]
                    leave_with_punch_days.append((day, leave_nos, _format_raw_punches(day_punches)))
                actual_days += 1.0
                continue

            if day_trips:
                # B-03：出差应出勤工作日须有至少 1 次真实打卡或至少 1 份非晨会汇报，才计入实出勤
                if len(day_punches) >= 1 or day in submitted_report_dates:
                    actual_days += 1.0
                else:
                    has_any_issue = True
                    trip_sp = str(day_trips[0].get("approval_no") or "")
                    unverified_trip_days.append((day, trip_sp))
                continue

            if approved_offset_h >= settings.FULL_DAY_HOURS:
                actual_days += 1.0
                continue

            if len(day_punches) == 0:
                if approved_offset_h < settings.HALF_DAY_LEAVE_HOURS:
                    suspected_absent_days += 1.0
                    has_any_issue = True
                    absent_days_info.append((day, "全天无真实打卡且无全天请假/出差审批"))
                    continue
                shortfall = max(settings.FULL_DAY_HOURS - approved_offset_h, 0.0)
                status_str = "pending_reconciliation"
            elif len(day_punches) == 1:
                has_any_issue = True
                single_punch_info.append((day, _format_raw_punches(day_punches)))
                continue
            else:
                first_dt = _punch_dt(day_punches[0])
                last_dt = _punch_dt(day_punches[-1])
                assert first_dt is not None and last_dt is not None
                verdict = evaluate_daily_work_hours(
                    workday=day,
                    first_punch=first_dt,
                    last_punch=last_dt,
                    approved_partial_leave_hours=approved_offset_h,
                )
                shortfall = verdict.shortfall_hours
                status_str = verdict.status

            if status_str == "normal":
                actual_days += 1.0
            elif status_str == "absent":
                suspected_absent_days += 1.0
                has_any_issue = True
                absent_days_info.append((day, _format_raw_punches(day_punches)))
            else:
                actual_days += 1.0
                has_any_issue = True
                cs = get_payroll_cycle_start(day)
                touched_cycles.add(cs)
                st_c = cycle_state.setdefault(cs, {"used": 0.0, "count": 0.0})
                remaining_cap = max(cap_h - st_c["used"], 0.0)
                deducted = round(min(shortfall, remaining_cap), 2)
                overflow = round(max(shortfall - deducted, 0.0), 2)
                st_c["used"] = round(st_c["used"] + deducted, 2)
                st_c["count"] += 1
                period_deducted_h = round(period_deducted_h + deducted, 2)
                period_unpaid_h = round(period_unpaid_h + overflow, 2)
                emp_offset_entries[day.isoformat()] = {
                    "deducted_h": deducted,
                    "shortfall_h": round(shortfall, 2),
                }

        if emp_offset_entries:
            offset_day_entries[uid] = emp_offset_entries
        for cs in sorted(touched_cycles):
            st_c = cycle_state[cs]
            if st_c["count"] > settings.PASSIVE_OFFSET_TALK_THRESHOLD_COUNT:
                cycle_end = (cs + timedelta(days=40)).replace(day=25)
                interview_list.append(
                    f"{name}（计薪周期 {cs.isoformat()}~{cycle_end.isoformat()} 内迟到早退等非公缺口已达 "
                    f"{int(st_c['count'])} 次，周期累计抵扣 {st_c['used']}h；本期建议无酬缺勤 {period_unpaid_h}h）"
                )

        # ── B-06 规则 3.2：事后补办审批单按计薪周期累计超 2 次（> EMERGENCY_RETRO_MAX_PER_MONTH）──
        retro_by_cycle: dict[date, list[dict[str, Any]]] = {}
        for app in emp_apps:
            st_a = app.get("start_time")
            sub_a = _approval_submit_time(app)
            if isinstance(st_a, datetime) and isinstance(sub_a, datetime) and sub_a > st_a:
                cs_a = get_payroll_cycle_start(st_a.date())
                retro_by_cycle.setdefault(cs_a, []).append(app)
        retro_exceeded_apps: list[dict[str, Any]] = []
        for cs_a, r_apps in sorted(retro_by_cycle.items()):
            has_in_period = any(
                isinstance(a.get("start_time"), datetime)
                and period_start <= a["start_time"].date() <= period_end
                for a in r_apps
            )
            if has_in_period and len(r_apps) > settings.EMERGENCY_RETRO_MAX_PER_MONTH:
                retro_exceeded_apps.extend(r_apps)
                has_any_issue = True

        # ── B-06 近 12 个月滚动预警（365 天内疑似旷工 ≥ 2 或单侧缺卡 ≥ 3）──
        emp_event_entries: dict[str, str] = {}
        for d_abs, _ in absent_days_info:
            emp_event_entries[d_abs.isoformat()] = "absent"
        for d_sp, _ in single_punch_info:
            emp_event_entries[d_sp.isoformat()] = "single_punch"
        if emp_event_entries:
            attendance_event_entries[uid] = emp_event_entries
        cutoff_12m = period_end - timedelta(days=365)
        merged_12m: dict[str, str] = {}
        for led_uid, ev_map in event_ledger_all.items():
            if str(led_uid).lower() != uid_lower:
                continue
            for d_iso, ev_kind in (ev_map or {}).items():
                try:
                    d_val = date.fromisoformat(str(d_iso))
                except ValueError:
                    continue
                if cutoff_12m <= d_val <= period_end and d_val not in period_day_set:
                    merged_12m[d_iso] = str(ev_kind)
        merged_12m.update(emp_event_entries)
        absent_12m = sum(1 for v in merged_12m.values() if v == "absent")
        single_12m = sum(1 for v in merged_12m.values() if v == "single_punch")
        if absent_12m >= 2 or single_12m >= 3:
            rolling_12m_warnings.append(
                f"{name}（近 12 个月累计疑似旷工 {absent_12m} 天、单侧缺卡 {single_12m} 次，"
                "已临近制度红线，请主管与人事跟进核实）"
            )

        def _cycle_used(d: date) -> float:
            return float(cycle_state.get(get_payroll_cycle_start(d), {}).get("used", 0.0))

        # ── 方式 A：全员工作日报缺交统计（统计非免打卡员工每个非全天请假工作日的日报提交）──
        expected_reports = len(expected_report_dates)
        missing_rpt_dates = sorted(expected_report_dates - submitted_report_dates)
        actual_reports = expected_reports - len(missing_rpt_dates)
        if missing_rpt_dates:
            miss_str = "、".join(d.strftime("%m-%d") for d in missing_rpt_dates)
            missing_daily_reports.append(
                f"{name}（{dept or role}，应交 {expected_reports} 天 / 实交 {actual_reports} 天，"
                f"缺交 {len(missing_rpt_dates)} 天：{miss_str}）"
            )

        # ── 第 4 层：加班三栏分类 + 6.8 合规检查 + 装配 18 类疑难案卷 ──────────
        ot_weekday_h = 0.0
        ot_weekend_h = 0.0
        ot_holiday_h = 0.0
        trip_days = 0.0
        counted_trip_dates: set[date] = set()

        for app in emp_apps:
            atype = str(app.get("approval_type") or "")
            st = app.get("start_time")
            et = app.get("end_time") or st
            if not isinstance(st, datetime):
                continue
            start_d = st.date()
            end_d = et.date() if isinstance(et, datetime) else start_d
            if end_d < period_start or start_d > period_end:
                continue

            if atype == "overtime":
                ev_date = start_d
                if not (period_start <= ev_date <= period_end):
                    continue
                violation = _check_tech_support_two_level(name, uid, app)
                if violation:
                    violation["event_date"] = ev_date
                    compliance_violations.append(violation)
                    emp_violations.append(violation)
                    has_any_issue = True

                has_any_issue = True
                hrs = float(app.get("duration_hours") or 0.0)
                is_stat = _is_statutory_pay_day(ev_date)
                base_wd = _is_regular_workday(ev_date, holidays, makeups)

                ot_bucket: str | None
                if is_sales:
                    # 销售排除岗位（2026-11-30 拍板 D-2）：平日 150%、法定 300% 与周末调休一律不记
                    ot_bucket = None
                elif is_stat:
                    ot_holiday_h = round(ot_holiday_h + hrs, 2)
                    ot_bucket = "holiday"
                elif is_employee_overtime_comp_day(ev_date, name, base_wd, is_stat):
                    ot_weekend_h = round(ot_weekend_h + hrs, 2)
                    ot_bucket = "weekend"
                else:
                    ot_weekday_h = round(ot_weekday_h + hrs, 2)
                    ot_bucket = "weekday"
                overtime_case_meta[f"CASE-{case_seq:02d}"] = {
                    "wecom_userid": uid,
                    "bucket": ot_bucket,
                    "hours": hrs,
                }

                sp_no = str(app.get("approval_no") or f"SP-{case_seq:02d}")
                day_p = sorted(
                    [p for p in emp_punches if (_punch_dt(p) and _punch_dt(p).date() == ev_date)],
                    key=lambda x: _punch_dt(x) or datetime.min,
                )
                day_r = [
                    r
                    for r in emp_reports
                    if r.get("report_date") == ev_date
                    and str(r.get("template_id") or "") != morning_tpl_id
                ]
                reason_str = str(app.get("reason_text") or app.get("reason") or "")
                rule_cands = ["4.1", "4.5"]
                raw_punch_str = _format_raw_punches(day_p)

                # 规则 6.4 客观实测：审批加班时长比实际打卡跨度多出 >= 1.0h 时注入硬事实提示
                if len(day_p) >= 2:
                    p_first, p_last = _punch_dt(day_p[0]), _punch_dt(day_p[-1])
                    if p_first and p_last:
                        span_h = round(max((p_last - p_first).total_seconds() / 3600.0, 0.0), 2)
                        if hrs - span_h >= 1.0:
                            rule_cands.append("6.4")
                            raw_punch_str = (
                                f"【规则6.4客观实测：审批加班 {hrs}h，实际有效打卡跨度仅 {span_h}h，"
                                f"短缺 {round(hrs - span_h, 2)}h】{raw_punch_str}"
                            )
                elif hrs >= 1.0 and len(day_p) == 0:
                    rule_cands.append("6.4")
                    raw_punch_str = f"【规则6.4客观实测：审批加班 {hrs}h，当天真实有效打卡 0 次】无打卡记录"

                rpt_text, svc_text = _summarize_reports(day_r, include_date=False)
                submit_dt = _approval_submit_time(app)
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
                        rule_candidates=rule_cands,
                        available_short_ids=[f"CASE-{case_seq:02d}", sp_no],
                        is_statutory_holiday=is_stat,
                        is_summer_high_temp_month=ev_date.month in settings.HIGH_TEMP_MONTHS,
                        approved_overtime_hours=hrs,
                        month_passive_offset_used_h=_cycle_used(ev_date),
                        raw_evidence=RawEvidenceBundle(
                            raw_punches=raw_punch_str,
                            raw_approval_no=sp_no,
                            raw_approval_type="加班申请",
                            raw_approval_status="已通过",
                            raw_approval_submit_time=submit_dt.strftime("%Y-%m-%d %H:%M") if submit_dt else "",
                            raw_approval_range=f"{st.strftime('%Y-%m-%d %H:%M')} – "
                            f"{et.strftime('%H:%M') if isinstance(et, datetime) else ''}",
                            raw_approval_nodes=_format_approval_nodes(app, name_by_uid),
                            raw_approval_reason=reason_str,
                            raw_form_fields=_format_approval_form_fields(app),
                            raw_daily_report=rpt_text,
                            raw_service_report=svc_text,
                        ),
                    )
                )
                case_seq += 1

            elif atype == "business_trip":
                violation = _check_tech_support_two_level(name, uid, app)
                if violation:
                    violation["event_date"] = max(start_d, period_start)
                    compliance_violations.append(violation)
                    emp_violations.append(violation)
                    has_any_issue = True

                has_any_issue = True
                hrs = float(app.get("duration_hours") or 8.0)
                ov_start = max(start_d, period_start)
                ov_end = min(end_d, period_end)
                overlap_days = [
                    ov_start + timedelta(days=i)
                    for i in range((ov_end - ov_start).days + 1)
                ]
                if start_d == end_d and 0.0 < hrs <= 4.0 and ov_start not in counted_trip_dates:
                    trip_days = round(trip_days + 0.5, 2)
                    counted_trip_dates.add(ov_start)
                else:
                    new_days = [d for d in overlap_days if d not in counted_trip_dates]
                    trip_days = round(trip_days + float(len(new_days)), 2)
                    counted_trip_dates.update(new_days)

                # B-07：出差案卷允许周末/非应出勤日在途调休上限 = 8 × 重叠非应出勤天数
                trip_non_workdays = sum(
                    1
                    for d in overlap_days
                    if not is_employee_scheduled_workday(
                        d, name, _is_regular_workday(d, holidays, makeups)
                    )
                )
                trip_transit_ot_h = round(settings.FULL_DAY_HOURS * trip_non_workdays, 2)

                sp_no = str(app.get("approval_no") or f"SP-{case_seq:02d}")
                trip_punches_str = _format_trip_punches(emp_punches, overlap_days)
                trip_rpts = [
                    r
                    for r in emp_reports
                    if isinstance(r.get("report_date"), date)
                    and ov_start <= r["report_date"] <= ov_end
                    and str(r.get("template_id") or "") != morning_tpl_id
                ]
                rpt_days = {r["report_date"] for r in trip_rpts}
                miss_trip_rpts = [d for d in overlap_days if d not in rpt_days]
                rpt_body, svc_text = _summarize_reports(trip_rpts, include_date=True)
                field_tpl_ids = {
                    settings.WECOM_JOURNAL_TEMPLATES.get("field_daily_report", ""),
                    settings.WECOM_JOURNAL_TEMPLATES.get("field_service_report", ""),
                }
                field_cnt = sum(
                    1
                    for r in trip_rpts
                    if r.get("is_service_report") or str(r.get("template_id") or "") in field_tpl_ids
                )
                header_notes: list[str] = [
                    f"【出差汇报核查：本期重叠 {len(overlap_days)} 天（{ov_start} ~ {ov_end}），"
                    f"共交汇报 {len(trip_rpts)} 份（其中现场专用汇报 {field_cnt} 份）】"
                ]
                if miss_trip_rpts:
                    miss_s = "、".join(d.strftime("%m-%d") for d in miss_trip_rpts)
                    header_notes.append(f"【缺交日报日期：{miss_s}】")
                full_trip_rpt = " ".join(header_notes) + "\n" + rpt_body

                trip_reason = str(app.get("reason_text") or app.get("reason") or "")
                submit_dt = _approval_submit_time(app)
                dossiers.append(
                    CaseDossier(
                        case_id=f"CASE-{case_seq:02d}",
                        employee_name=name,
                        wecom_userid=uid,
                        company_name=company,
                        department=dept,
                        role=role,
                        is_sales_excluded=is_sales,
                        event_date=ov_start,
                        rule_candidates=["5.2", "5.3", "5.4", "5.6", "5.7", "6.2"],
                        available_short_ids=[f"CASE-{case_seq:02d}", sp_no],
                        is_statutory_holiday=_is_statutory_pay_day(ov_start),
                        is_summer_high_temp_month=ov_start.month in settings.HIGH_TEMP_MONTHS,
                        approved_overtime_hours=trip_transit_ot_h,
                        month_passive_offset_used_h=_cycle_used(ov_start),
                        raw_evidence=RawEvidenceBundle(
                            raw_punches=trip_punches_str,
                            raw_approval_no=sp_no,
                            raw_approval_type="出差申请",
                            raw_approval_status="已通过",
                            raw_approval_submit_time=submit_dt.strftime("%Y-%m-%d %H:%M") if submit_dt else "",
                            raw_approval_range=(
                                f"{start_d.isoformat()} ~ {end_d.isoformat()}"
                                f"（本期重叠 {len(overlap_days)} 天：{ov_start} ~ {ov_end}）"
                            ),
                            raw_approval_nodes=_format_approval_nodes(app, name_by_uid),
                            raw_approval_reason=trip_reason,
                            raw_form_fields=_format_approval_form_fields(app),
                            raw_daily_report=full_trip_rpt,
                            raw_service_report=svc_text,
                        ),
                    )
                )
                case_seq += 1

        # ── 硬算异常卡片（2.5 / 2.6 / 3.2 / 3.7 / 6.2 / 6.3 / 6.4 / 6.8）──────
        deadline = (period_end + timedelta(days=8)).isoformat()
        if absent_days_info:
            dates_s = "、".join(d.strftime("%m-%d") for d, _ in absent_days_info)
            hard_anomalies.append(
                _hard_card(
                    name=name, uid=uid, company=company, dept=dept,
                    event_date=absent_days_info[0][0], light="yellow",
                    category_title=f"疑似旷工 {len(absent_days_info)} 天（待人事核实门禁/监控）",
                    rule_id="2.5",
                    evidence=RawEvidenceBundle(
                        raw_punches="；".join(f"{d.isoformat()}：{txt}" for d, txt in absent_days_info),
                        raw_approval_no="",
                        raw_approval_type="无对应全天请假/出差审批",
                    ),
                    verdict_reason=(
                        f"{dates_s} 为应出勤工作日，当天没有已通过的全天请假或出差审批，"
                        "实际工作加已批短假不足 4 小时或全天无打卡。按制度须先核实门禁、监控与当天工作记录，"
                        "单凭打卡不能直接定旷工。"
                    ),
                    action_owner="人事 + 直属主管",
                    recommended_action="核实当天实际在岗情况；确属漏办手续的请本人在企微补交请假/外出/出差审批。",
                    clearance_deadline=deadline,
                )
            )
        if single_punch_info:
            dates_s = "、".join(d.strftime("%m-%d") for d, _ in single_punch_info)
            hard_anomalies.append(
                _hard_card(
                    name=name, uid=uid, company=company, dept=dept,
                    event_date=single_punch_info[0][0], light="yellow",
                    category_title=f"单侧缺卡 {len(single_punch_info)} 天（待补卡/核实）",
                    rule_id="2.6",
                    evidence=RawEvidenceBundle(
                        raw_punches="；".join(f"{d.isoformat()}：{txt}" for d, txt in single_punch_info),
                    ),
                    verdict_reason=(
                        f"{dates_s} 当天只有 1 次真实打卡，无法计算在岗时长。"
                        "坐班员工须先查门禁/监控还原在岗时长；外勤/出差漏卡须凭行程或现场凭证补卡。"
                    ),
                    action_owner="本人 + 直属主管",
                    recommended_action="外勤漏卡请提交补卡申请并附凭证；坐班客观故障请报备故障核销。",
                    clearance_deadline=deadline,
                )
            )
        if unverified_trip_days:
            dates_s = "、".join(d.strftime("%m-%d") for d, _ in unverified_trip_days)
            first_trip_d, first_trip_sp = unverified_trip_days[0]
            hard_anomalies.append(
                _hard_card(
                    name=name, uid=uid, company=company, dept=dept,
                    event_date=first_trip_d, light="yellow",
                    category_title=f"出差工作日无外勤打卡也无工作汇报（{len(unverified_trip_days)} 天待核实）",
                    rule_id="6.2",
                    evidence=RawEvidenceBundle(
                        raw_punches=f"出差无外勤打卡日期：{dates_s}",
                        raw_approval_no=first_trip_sp,
                        raw_approval_type="出差申请",
                        raw_approval_status="已通过",
                        raw_daily_report=f"以下出差工作日未见任何工作汇报：{dates_s}",
                    ),
                    verdict_reason=(
                        f"{dates_s} 虽有已批出差单覆盖，但当天既没有任何真实外勤打卡，"
                        "也未提交任何工作日报/现场报告，暂不计入实出勤天数，需核实当天实际行程与工作留痕。"
                    ),
                    action_owner="本人 + 直属主管",
                    recommended_action="请补交对应日期现场日报或行程凭证，核实无误后再按实出勤核算。",
                    clearance_deadline=deadline,
                )
            )
        if retro_exceeded_apps:
            retro_sorted = sorted(
                retro_exceeded_apps,
                key=lambda a: a.get("start_time") or datetime.min,
            )
            retro_nos = [str(a.get("approval_no") or "") for a in retro_sorted if a.get("approval_no")]
            retro_desc = "；".join(
                f"{a.get('approval_no') or '无单号'}（开始 {a['start_time'].strftime('%m-%d %H:%M')}，"
                f"提交 {_approval_submit_time(a).strftime('%m-%d %H:%M') if _approval_submit_time(a) else '—'}）"
                for a in retro_sorted
                if isinstance(a.get("start_time"), datetime)
            )
            first_ev = next(
                (
                    a["start_time"].date()
                    for a in retro_sorted
                    if isinstance(a.get("start_time"), datetime)
                    and period_start <= a["start_time"].date() <= period_end
                ),
                period_start,
            )
            hard_anomalies.append(
                _hard_card(
                    name=name, uid=uid, company=company, dept=dept,
                    event_date=first_ev, light="yellow",
                    category_title=f"事后补办审批单超次（本周期累计 {len(retro_sorted)} 张，上限 {settings.EMERGENCY_RETRO_MAX_PER_MONTH} 张）",
                    rule_id="3.2",
                    evidence=RawEvidenceBundle(
                        raw_approval_no=retro_nos[0] if retro_nos else "",
                        raw_approval_type="事后补办审批单汇总",
                        raw_approval_status="已通过",
                        raw_approval_reason=retro_desc,
                    ),
                    verdict_reason=(
                        f"同一计薪周期内事后补办（提交时间晚于开始时间）的审批单累计 {len(retro_sorted)} 张，"
                        f"超过制度每月最多 {settings.EMERGENCY_RETRO_MAX_PER_MONTH} 张的紧急补办上限，需主管与人事核实。"
                    ),
                    action_owner="直属主管 + 人事",
                    recommended_action="核实超次补办原因并提醒提前规范走审批；非客观突发情况不再按免责补办处理。",
                    clearance_deadline=deadline,
                )
            )
        if conflict_leave_days:
            dates_s = "、".join(d.strftime("%m-%d") for d, _, _ in conflict_leave_days)
            first_cd, l_nos, c_nos = conflict_leave_days[0]
            detail_s = "；".join(
                f"{d.strftime('%m-%d')} 请假({','.join(ln) or '—'}) 与 加班/出差({','.join(cn) or '—'}) 重叠"
                for d, ln, cn in conflict_leave_days
            )
            hard_anomalies.append(
                _hard_card(
                    name=name, uid=uid, company=company, dept=dept,
                    event_date=first_cd, light="yellow",
                    category_title="审批单冲突：全天请假与同日加班/出差重叠",
                    rule_id="3.7",
                    evidence=RawEvidenceBundle(
                        raw_approval_no=(c_nos[0] if c_nos else (l_nos[0] if l_nos else "")),
                        raw_approval_type="请假与加班/出差冲突",
                        raw_approval_status="已通过",
                        raw_approval_reason=detail_s,
                    ),
                    verdict_reason=(
                        f"{dates_s} 同一天同时存在已通过的全天请假（≥8 小时）和已通过的加班/出差单，"
                        "日程逻辑互相矛盾，需撤销错误单据后再核算考勤与余额。"
                    ),
                    action_owner="本人 + 人事",
                    recommended_action="请核对当天实际是休假还是出差/加班，并在企微撤销错误的那张审批单。",
                    clearance_deadline=deadline,
                )
            )
        if leave_with_punch_days:
            dates_s = "、".join(d.strftime("%m-%d") for d, _, _ in leave_with_punch_days)
            first_ld, l_nos, _ = leave_with_punch_days[0]
            hard_anomalies.append(
                _hard_card(
                    name=name, uid=uid, company=company, dept=dept,
                    event_date=first_ld, light="yellow",
                    category_title="全天请假当天仍有完整打卡（待核实是否销假）",
                    rule_id="6.4",
                    evidence=RawEvidenceBundle(
                        raw_punches="；".join(f"{d.isoformat()}：{pt}" for d, _, pt in leave_with_punch_days),
                        raw_approval_no=l_nos[0] if l_nos else "",
                        raw_approval_type="请假申请",
                        raw_approval_status="已通过",
                    ),
                    verdict_reason=(
                        f"{dates_s} 已有全天（≥8 小时）已批请假单，但当天仍有至少 2 次真实打卡记录，"
                        "请核实是否实际照常上班而忘记在企微销假。"
                    ),
                    action_owner="本人 + 人事",
                    recommended_action="如当天实际在岗，请尽快办理销假以免误扣年假/调休余额。",
                    clearance_deadline=deadline,
                )
            )
        if teleport_info:
            hard_anomalies.append(
                _hard_card(
                    name=name, uid=uid, company=company, dept=dept,
                    event_date=period_start, light="yellow",
                    category_title="定位异常·相邻打卡移动速度超 350 公里/小时（转 IT 排查）",
                    rule_id="6.3",
                    evidence=RawEvidenceBundle(raw_punches="；".join(teleport_info)),
                    verdict_reason="相邻两次打卡的距离与时间推算出的移动速度明显超出正常交通工具，需 IT 先排除手机故障或信号漂移。",
                    action_owner="IT + 人事",
                    recommended_action="IT 出具排查结论；排查期间不计入打卡异常累计。",
                    clearance_deadline=deadline,
                )
            )
        if emp_violations:
            sp_list = "、".join(v["approval_no"] for v in emp_violations if v.get("approval_no"))
            first_v = min(emp_violations, key=lambda v: v.get("event_date") or period_start)
            hard_anomalies.append(
                _hard_card(
                    name=name, uid=uid, company=company, dept=dept,
                    event_date=first_v.get("event_date") or period_start, light="red",
                    category_title="审批流程不合规：技术支持部加班/出差单缺两级审批",
                    rule_id="6.8",
                    evidence=RawEvidenceBundle(
                        raw_approval_no=first_v.get("approval_no", ""),
                        raw_approval_type=f"{first_v.get('approval_type_label', '')}申请",
                        raw_approval_status="已通过",
                        raw_approval_reason="；".join(
                            f"{v['approval_no']}：{v['reason']}" for v in emp_violations
                        ),
                    ),
                    verdict_reason=(
                        f"单号 {sp_list} 已通过，但审批节点缺少规定的“孔紫初初审 → 徐宏玮终审”。"
                        "在补齐审批前，相关加班不计入调休、出差补助暂缓。"
                    ),
                    action_owner="主管 + 人事",
                    recommended_action="请按规定审批链重新走审批或由缺失的审批人在企微补批。",
                    clearance_deadline=deadline,
                )
            )

        # ── 第 5 层：应有余额汇总、双向对账差异表、在职超 32h 调休名单 ─────────
        open_q = dict(opening_quotas.get(uid) or {})
        live_q = dict(live_quotas.get(uid) or {})
        quota_inputs[uid] = {
            "name": name,
            "company": company,
            "dept": dept,
            "pm_owner": pm_owner,
            "open_q": open_q,
            "live_q": live_q,
            "has_anchor": has_quota_anchor,
        }
        q_res = _quota_for_employee(
            name=name, company=company, dept=dept, pm_owner=pm_owner,
            open_q=open_q, live_q=live_q, has_anchor=has_quota_anchor,
            annual_leave_h=annual_leave_h, comp_leave_h=comp_leave_h,
            ot_weekend_h=ot_weekend_h, deducted_h=period_deducted_h,
        )
        quota_diffs.extend(q_res["diffs"])
        if q_res["backlog"] is not None:
            comp_over_32h.append(q_res["backlog"])
        expected_annual = q_res["expected_annual"]
        live_annual = q_res["live_annual"]
        expected_comp = q_res["expected_comp"]
        live_comp = q_res["live_comp"]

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
                expected_reports=expected_reports,
                actual_reports=actual_reports,
                annual_leave_h=round(annual_leave_h, 2),
                comp_leave_h=round(comp_leave_h, 2),
                sick_leave_h=round(sick_leave_h, 2),
                personal_leave_h=round(personal_leave_h, 2),
                other_leave_h=round(other_leave_h, 2),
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
        "missing_daily_reports": missing_daily_reports,
        "rolling_12m_warnings": rolling_12m_warnings,
        "compliance_violations": compliance_violations,
        "hard_anomalies": hard_anomalies,
        "offset_day_entries": offset_day_entries,
        "attendance_event_entries": attendance_event_entries,
        "overtime_case_meta": overtime_case_meta,
        "quota_inputs": quota_inputs,
    }


def finalize_hard_rules_with_verdicts(
    hard_rules_result: dict[str, Any],
    dossiers: list[CaseDossier],
    verdicts: list[CaseVerdict],
) -> dict[str, Any]:
    """阶段 3 之后：把通过验钞的补贴金额回填台账；红灯/转人工的加班不计入加班栏与调休，并重算余额对账。"""
    result = dict(hard_rules_result)
    rows: list[EmployeePeriodRow] = list(result.get("employee_rows") or [])
    idx_by_uid = {r.wecom_userid.lower(): i for i, r in enumerate(rows)}
    dossier_by_id = {d.case_id: d for d in dossiers}
    meta = result.get("overtime_case_meta") or {}

    money: dict[int, dict[str, float]] = {}
    ot_removed: dict[int, dict[str, float]] = {}
    for v in verdicts:
        d = dossier_by_id.get(v.case_id)
        if d is None:
            continue
        idx = idx_by_uid.get(str(d.wecom_userid or "").lower())
        if idx is None:
            continue
        if v.light in (TrafficLight.GREEN, TrafficLight.YELLOW):
            acc = money.setdefault(idx, {"subsidy": 0.0, "meal": 0.0, "high_temp": 0.0})
            acc["subsidy"] += float(v.recommended_subsidy_yuan or 0.0)
            acc["meal"] += float(v.recommended_meal_yuan or 0.0)
            acc["high_temp"] += float(v.recommended_high_temp_yuan or 0.0)
        elif v.light in (TrafficLight.RED, TrafficLight.MANUAL_REVIEW):
            m = meta.get(v.case_id)
            if m and m.get("bucket"):
                acc2 = ot_removed.setdefault(idx, {"weekday": 0.0, "weekend": 0.0, "holiday": 0.0})
                acc2[m["bucket"]] += float(m.get("hours") or 0.0)

    for idx, acc in money.items():
        r = rows[idx]
        rows[idx] = r.model_copy(
            update={
                "subsidy_yuan": round(r.subsidy_yuan + acc["subsidy"], 2),
                "meal_yuan": round(r.meal_yuan + acc["meal"], 2),
                "high_temp_yuan": round(r.high_temp_yuan + acc["high_temp"], 2),
            }
        )

    if ot_removed:
        quota_inputs = result.get("quota_inputs") or {}
        for idx, rem in ot_removed.items():
            r = rows[idx]
            new_weekend = round(max(r.ot_weekend_h - rem["weekend"], 0.0), 2)
            update: dict[str, Any] = {
                "ot_weekday_h": round(max(r.ot_weekday_h - rem["weekday"], 0.0), 2),
                "ot_weekend_h": new_weekend,
                "ot_holiday_h": round(max(r.ot_holiday_h - rem["holiday"], 0.0), 2),
            }
            qi = quota_inputs.get(r.wecom_userid)
            if qi is not None:
                q_res = _quota_for_employee(
                    name=qi["name"], company=qi["company"], dept=qi["dept"], pm_owner=qi["pm_owner"],
                    open_q=qi["open_q"], live_q=qi["live_q"], has_anchor=qi["has_anchor"],
                    annual_leave_h=r.annual_leave_h, comp_leave_h=r.comp_leave_h,
                    ot_weekend_h=new_weekend, deducted_h=r.deducted_h,
                )
                update["expected_comp_h"] = q_res["expected_comp"]
                update["expected_annual_h"] = q_res["expected_annual"]
                result["quota_diffs"] = [
                    q for q in (result.get("quota_diffs") or []) if q.name != r.name
                ] + q_res["diffs"]
                result["comp_over_32h"] = [
                    c for c in (result.get("comp_over_32h") or []) if c.name != r.name
                ] + ([q_res["backlog"]] if q_res["backlog"] is not None else [])
            rows[idx] = r.model_copy(update=update)

    result["employee_rows"] = rows
    return result
