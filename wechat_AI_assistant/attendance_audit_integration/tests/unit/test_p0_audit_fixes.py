"""P0 修复红灯测试（黑盒，依据《P0 修复红区契约与中文验收矩阵 2026-11-30》）。

覆盖：
- P0-1 法定节假日日历接入生产入口 run_live_agentic_audit
- P0-2 被动抵扣按计薪周期（26 日 ~ 次月 25 日）累计，跨周不清零、重跑幂等
- P0-3 午休只在碰到中午时扣；有已批请假不判旷工
- P0-4 假期期初锚点按期滚动（不再积累假差额）
- P0-5 企微拉数失败必须暴露，不得静默
- P0-6 代码算出的异常进报告；金额回填；红灯加班不计调休

只断言契约写明的可观察结果；仅对企微网关、发信、大模型等最外层做打桩。
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable
from unittest.mock import MagicMock, patch

import httpx
import pytest

from attendance_audit_integration.config import settings
from attendance_audit_integration.schemas import (
    AuditTriggerType,
    RawEvidenceBundle,
    TrafficLight,
)
from attendance_audit_integration.services.agentic_baseline import run_five_layer_hard_rules
from attendance_audit_integration.services.agentic_workflow import run_agentic_audit_pipeline
from attendance_audit_integration.work_hours import evaluate_daily_work_hours

WF = "attendance_audit_integration.services.agentic_workflow"


# ───────────────────────────── 测试数据工具 ─────────────────────────────


def _emp(
    uid: str,
    name: str,
    company: str | None = None,
    department: str = "采购部",
    role: str = "采购",
) -> dict[str, Any]:
    return {
        "wecom_userid": uid,
        "name": name,
        "company_name": company or settings.DEFAULT_COMPANY_A,
        "department": department,
        "role": role,
        "status": "active",
    }


def _day_punches(
    uid: str, day: date, start: str, end: str | None, loc: str = "纪家庙双创产业园"
) -> list[dict[str, Any]]:
    sh, sm = (int(x) for x in start.split(":"))
    rows = [
        {
            "wecom_userid": uid,
            "punch_time": datetime(day.year, day.month, day.day, sh, sm),
            "punch_type": "上班打卡",
            "location_title": loc,
            "exception_type": "",
        }
    ]
    if end is not None:
        eh, em = (int(x) for x in end.split(":"))
        rows.append(
            {
                "wecom_userid": uid,
                "punch_time": datetime(day.year, day.month, day.day, eh, em),
                "punch_type": "下班打卡",
                "location_title": loc,
                "exception_type": "",
            }
        )
    return rows


def _punches_on(uid: str, days: list[date], start: str, end: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for d in days:
        rows.extend(_day_punches(uid, d, start, end))
    return rows


def _weekdays(monday: date) -> list[date]:
    return [monday + timedelta(days=i) for i in range(5)]


def _row(report_or_rows: Any, uid: str):
    rows = getattr(report_or_rows, "employee_rows", report_or_rows)
    matched = [r for r in rows if r.wecom_userid.lower() == uid.lower()]
    assert matched, f"报告中找不到员工 {uid} 的台账行"
    return matched[0]


def _company(report, company_name: str):
    matched = [c for c in report.company_summaries if c.company_name == company_name]
    assert matched, f"公司总览中找不到 {company_name}"
    return matched[0]


def _is_comp_row(qrow) -> bool:
    return "调休" in qrow.leave_type or "comp" in qrow.leave_type.lower()


def _quotas(uid: str, annual: float, comp: float) -> dict[str, dict[str, float]]:
    return {uid: {"annual_h": annual, "comp_h": comp}}


def _run_pipeline(
    tmp_path: Path,
    reference: date,
    employees: list[dict[str, Any]],
    punches: list[dict[str, Any]],
    approvals: list[dict[str, Any]],
    live_quotas: dict[str, dict[str, float]],
    **kwargs: Any,
) -> dict[str, Any]:
    kwargs.setdefault("send_email", False)
    return run_agentic_audit_pipeline(
        trigger_type=AuditTriggerType.WEEKLY_MONDAY,
        reference_date=reference,
        employees=employees,
        punches=punches,
        approvals=approvals,
        reports=[],
        live_quotas=live_quotas,
        state_path=tmp_path / "state" / "baseline_state.json",
        reports_dir=tmp_path / "reports",
        **kwargs,
    )


def _make_fake_llm(decide: Callable[[dict[str, Any]], dict[str, Any]]):
    """按送审案卷 case_id 原样回填裁决；decide(item) 返回需要覆盖的裁决字段。"""

    def _pick(item: dict[str, Any], key: str) -> Any:
        if key in item:
            return item[key]
        nested = item.get("raw_evidence")
        if isinstance(nested, dict):
            return nested.get(key)
        return None

    def _fake_llm(messages: list[dict[str, Any]]) -> dict[str, Any]:
        payload_text = messages[-1]["content"].split("：\n", 1)[1]
        items = json.loads(payload_text)
        verdicts = []
        for it in items:
            short_ids = it.get("available_short_ids") or []
            sp_no = _pick(it, "raw_approval_no")
            cited = [sp_no] if sp_no else short_ids[:1]
            candidates = it.get("rule_candidates") or ["4.5"]
            verdict = {
                "case_id": it["case_id"],
                "employee_name": it["employee_name"],
                "event_date": it["event_date"],
                "rule_id": candidates[0],
                "light": TrafficLight.GREEN.value,
                "category_title": "案卷核验",
                "cited_short_ids": cited,
                "verdict_reason": "测试桩裁决。",
                "action_owner": "主管",
                "recommended_action": "无需处理。",
            }
            verdict.update(decide(it))
            verdicts.append(verdict)
        return {"action": "final", "verdicts": verdicts}

    return _fake_llm


# ═══════════════════════════ P0-1 节假日日历接入生产入口 ═══════════════════════════


def _run_live(
    tmp_path: Path,
    reference: date,
    employees: list[dict[str, Any]],
    punches: list[dict[str, Any]],
    holidays: set[date],
    makeups: set[date],
    *,
    force_run: bool = False,
) -> tuple[dict[str, Any], MagicMock, MagicMock]:
    from attendance_audit_integration.services.agentic_workflow import run_live_agentic_audit

    uid = employees[0]["wecom_userid"]

    def _fake_bundle(employees, sync_start, sync_end, journal_start=None, approval_start=None, data_gaps=None):
        return list(punches), [], [], _quotas(uid, 40.0, 0.0)

    bundle_mock = MagicMock(side_effect=_fake_bundle)
    calendar_mock = MagicMock(return_value=(set(holidays), set(makeups)))
    with (
        patch(f"{WF}.load_employee_roster", return_value=list(employees)),
        patch(f"{WF}._fetch_live_wecom_bundle", bundle_mock),
        patch(f"{WF}.load_holiday_calendar", calendar_mock, create=True),
        patch(f"{WF}._default_state_path", return_value=tmp_path / "state" / "live_state.json"),
        patch(f"{WF}._default_reports_dir", return_value=tmp_path / "reports"),
    ):
        res = run_live_agentic_audit(
            AuditTriggerType.WEEKLY_MONDAY,
            reference,
            force_run=force_run,
            send_email=False,
            use_llm=False,
        )
    return res, bundle_mock, calendar_mock


@pytest.mark.unit
def test_p0_1_场景1_节假日当天无打卡不算旷工(tmp_path: Path) -> None:
    """P0-1 场景1：参考日 2026-11-30，节假日={11-24}，11-23/25/26/27 全天打卡、11-24 无打卡 →
    suspected_absent_days == 0，expected_days == 4。"""
    emp = _emp("ChenXi", "陈晞")
    days = [date(2026, 11, 23), date(2026, 11, 25), date(2026, 11, 26), date(2026, 11, 27)]
    punches = _punches_on("ChenXi", days, "09:00", "17:30")

    res, _, calendar_mock = _run_live(
        tmp_path, date(2026, 11, 30), [emp], punches, holidays={date(2026, 11, 24)}, makeups=set()
    )

    assert calendar_mock.called, "生产入口必须调用 load_holiday_calendar 获取节假日"
    assert res["skipped"] is False
    row = _row(res["report"], "ChenXi")
    assert row.suspected_absent_days == pytest.approx(0.0, abs=0.01)
    assert row.expected_days == pytest.approx(4.0, abs=0.01)


@pytest.mark.unit
def test_p0_1_场景2_补班周六无打卡算应出勤并疑似旷工(tmp_path: Path) -> None:
    """P0-1 场景2：同场景1，再加补班日={11-28 周六}，11-28 无打卡 →
    expected_days == 5，suspected_absent_days == 1。"""
    emp = _emp("ChenXi", "陈晞")
    days = [date(2026, 11, 23), date(2026, 11, 25), date(2026, 11, 26), date(2026, 11, 27)]
    punches = _punches_on("ChenXi", days, "09:00", "17:30")

    res, _, calendar_mock = _run_live(
        tmp_path,
        date(2026, 11, 30),
        [emp],
        punches,
        holidays={date(2026, 11, 24)},
        makeups={date(2026, 11, 28)},
    )

    assert calendar_mock.called
    row = _row(res["report"], "ChenXi")
    assert row.expected_days == pytest.approx(5.0, abs=0.01)
    assert row.suspected_absent_days == pytest.approx(1.0, abs=0.01)


@pytest.mark.unit
def test_p0_1_场景3_周一法定节假日跳过且不拉企微数据(tmp_path: Path) -> None:
    """P0-1 场景3：参考日 2026-11-30，节假日={11-30}，force_run=False → skipped=True，不拉企微数据。"""
    emp = _emp("ChenXi", "陈晞")

    res, bundle_mock, calendar_mock = _run_live(
        tmp_path, date(2026, 11, 30), [emp], [], holidays={date(2026, 11, 30)}, makeups=set()
    )

    assert calendar_mock.called
    assert res["skipped"] is True
    assert bundle_mock.call_count == 0, "节假日跳过时不得拉取企微数据"


@pytest.mark.unit
def test_p0_1_场景4_周一放假顺延到周二正常执行且区间不变(tmp_path: Path) -> None:
    """P0-1 场景4：参考日 2026-12-01（周二），节假日={11-30} → 正常执行，
    审计区间仍为 2026-11-23 ~ 2026-11-29。"""
    emp = _emp("ChenXi", "陈晞")
    punches = _punches_on("ChenXi", _weekdays(date(2026, 11, 23)), "09:00", "17:30")

    res, bundle_mock, calendar_mock = _run_live(
        tmp_path, date(2026, 12, 1), [emp], punches, holidays={date(2026, 11, 30)}, makeups=set()
    )

    assert calendar_mock.called
    assert res["skipped"] is False
    assert bundle_mock.call_count >= 1
    assert res["report"].period_start == date(2026, 11, 23)
    assert res["report"].period_end == date(2026, 11, 29)


@pytest.mark.unit
def test_p0_1_接口_load_holiday_calendar_返回节假日与补班日且不抛异常() -> None:
    """P0-1 新增接口：load_holiday_calendar(start, end) 返回 (法定节假日集合, 补班工作日集合)，
    覆盖闭区间；数据库不可用时回退 chinese_calendar，任何情况下不抛异常。
    以 2025 年国庆为例：10-01 是法定节假日，09-28（周日）与 10-11（周六）是补班日。"""
    from attendance_audit_integration.services.agentic_workflow import load_holiday_calendar

    holidays, makeups = load_holiday_calendar(date(2025, 9, 27), date(2025, 10, 12))

    assert isinstance(holidays, set) and isinstance(makeups, set)
    assert date(2025, 10, 1) in holidays
    assert date(2025, 9, 28) in makeups
    assert date(2025, 10, 11) in makeups
    assert date(2025, 10, 1) not in makeups


# ═══════════════════════ P0-2 被动抵扣按计薪周期累计 ═══════════════════════

P02_UID = "ZhaoLei"
P02_NAME = "赵磊"


def _p02_week(tmp_path: Path, reference: date, monday: date) -> dict[str, Any]:
    emp = _emp(P02_UID, P02_NAME)
    punches = _punches_on(P02_UID, _weekdays(monday), "10:30", "18:30")
    return _run_pipeline(
        tmp_path,
        reference,
        [emp],
        punches,
        [],
        _quotas(P02_UID, 40.0, 0.0),
        llm_caller=None,
    )


@pytest.mark.unit
def test_p0_2_第1周_每天缺半小时全部被动抵扣(tmp_path: Path) -> None:
    """P0-2 第1周：参考日 11-09，区间 11-02~11-08，每个工作日 10:30–18:30（每天缺 0.5h）→
    deducted_h == 2.5，unpaid_absence_h == 0.0。"""
    res = _p02_week(tmp_path, date(2026, 11, 9), date(2026, 11, 2))
    row = _row(res["report"], P02_UID)
    assert row.deducted_h == pytest.approx(2.5, abs=0.01)
    assert row.unpaid_absence_h == pytest.approx(0.0, abs=0.01)


@pytest.mark.unit
def test_p0_2_第2周_计薪周期额度跨周累计超出转无酬并进面谈名单(tmp_path: Path) -> None:
    """P0-2 第2周：参考日 11-16，区间 11-09~11-15，同样打卡（同一状态文件接着第1周）→
    deducted_h == 1.5，unpaid_absence_h == 1.0，interview_list 含该员工姓名。"""
    _p02_week(tmp_path, date(2026, 11, 9), date(2026, 11, 2))
    res = _p02_week(tmp_path, date(2026, 11, 16), date(2026, 11, 9))
    report = res["report"]
    row = _row(report, P02_UID)
    assert row.deducted_h == pytest.approx(1.5, abs=0.01)
    assert row.unpaid_absence_h == pytest.approx(1.0, abs=0.01)
    assert any(P02_NAME in item for item in report.interview_list)


@pytest.mark.unit
def test_p0_2_第2周重跑_同一状态文件结果不变不重复累计(tmp_path: Path) -> None:
    """P0-2 第2周重跑：用同一状态文件再跑一次第2周 → 结果与第一次第2周完全相同。"""
    _p02_week(tmp_path, date(2026, 11, 9), date(2026, 11, 2))
    first = _p02_week(tmp_path, date(2026, 11, 16), date(2026, 11, 9))
    second = _p02_week(tmp_path, date(2026, 11, 16), date(2026, 11, 9))

    r1 = _row(first["report"], P02_UID)
    r2 = _row(second["report"], P02_UID)
    assert r2.deducted_h == pytest.approx(1.5, abs=0.01)
    assert r2.unpaid_absence_h == pytest.approx(1.0, abs=0.01)
    assert r2.deducted_h == pytest.approx(r1.deducted_h, abs=0.01)
    assert r2.unpaid_absence_h == pytest.approx(r1.unpaid_absence_h, abs=0.01)
    assert any(P02_NAME in item for item in second["report"].interview_list)


@pytest.mark.unit
def test_p0_2_第4周_跨计薪周期25日前归旧周期26日起新周期清零(tmp_path: Path) -> None:
    """P0-2 第4周：前面已跑 11-02~11-15，参考日 11-30，区间 11-23~11-29，同样打卡 →
    11-23/24/25 属旧周期（已满 4h，全部转无酬 1.5h）；11-26/27 属新周期（抵扣 1.0h）→
    deducted_h == 1.0，unpaid_absence_h == 1.5。"""
    _p02_week(tmp_path, date(2026, 11, 9), date(2026, 11, 2))
    _p02_week(tmp_path, date(2026, 11, 16), date(2026, 11, 9))
    res = _p02_week(tmp_path, date(2026, 11, 30), date(2026, 11, 23))
    row = _row(res["report"], P02_UID)
    assert row.deducted_h == pytest.approx(1.0, abs=0.01)
    assert row.unpaid_absence_h == pytest.approx(1.5, abs=0.01)


# ═══════════════════ P0-3 午休只在碰到中午时扣；已批请假不判旷工 ═══════════════════

WD = date(2026, 8, 27)


def _at(hhmm: str) -> datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime(WD.year, WD.month, WD.day, h, m)


@pytest.mark.unit
def test_p0_3_场景1_下午14点到18点20不扣午休待核对() -> None:
    """P0-3 场景1：14:00–18:20，无请假 → 不扣午休，actual_work_hours ≈ 4.33，pending_reconciliation。"""
    v = evaluate_daily_work_hours(WD, _at("14:00"), _at("18:20"))
    assert v.actual_work_hours == pytest.approx(4.33, abs=0.01)
    assert v.status == "pending_reconciliation"


@pytest.mark.unit
def test_p0_3_场景2_下午14点到18点30实际4点5小时待核对() -> None:
    """P0-3 场景2：14:00–18:30，无请假 → actual_work_hours == 4.5，pending_reconciliation。"""
    v = evaluate_daily_work_hours(WD, _at("14:00"), _at("18:30"))
    assert v.actual_work_hours == pytest.approx(4.5, abs=0.01)
    assert v.status == "pending_reconciliation"


@pytest.mark.unit
def test_p0_3_场景3_下午14点到17点不足4小时判旷工() -> None:
    """P0-3 场景3：14:00–17:00，无请假 → actual_work_hours == 3.0，absent。"""
    v = evaluate_daily_work_hours(WD, _at("14:00"), _at("17:00"))
    assert v.actual_work_hours == pytest.approx(3.0, abs=0.01)
    assert v.status == "absent"


@pytest.mark.unit
def test_p0_3_场景4_已批上午假4小时下午到岗不判旷工() -> None:
    """P0-3 场景4：已批上午假 4h，12:45–17:00 → 不判旷工，status == normal。"""
    v = evaluate_daily_work_hours(WD, _at("12:45"), _at("17:00"), approved_partial_leave_hours=4.0)
    assert v.status != "absent"
    assert v.status == "normal"


@pytest.mark.unit
def test_p0_3_场景5_10点到18点30扣半小时午休满8小时() -> None:
    """P0-3 场景5：10:00–18:30 → normal，presence_span_hours == 8.5，actual_work_hours == 8.0。"""
    v = evaluate_daily_work_hours(WD, _at("10:00"), _at("18:30"))
    assert v.status == "normal"
    assert v.presence_span_hours == pytest.approx(8.5, abs=0.01)
    assert v.actual_work_hours == pytest.approx(8.0, abs=0.01)
    assert v.shortfall_hours == pytest.approx(0.0, abs=0.01)


@pytest.mark.unit
def test_p0_3_场景6_10点36到17点09缺1点95小时待核对() -> None:
    """P0-3 场景6：10:36–17:09 → pending_reconciliation，shortfall_hours ≈ 1.95。"""
    v = evaluate_daily_work_hours(WD, _at("10:36"), _at("17:09"))
    assert v.status == "pending_reconciliation"
    assert v.shortfall_hours == pytest.approx(1.95, abs=0.01)


@pytest.mark.unit
def test_p0_3_场景7_早到8点10从8点30起算缺0点17小时() -> None:
    """P0-3 场景7：08:10–16:50 → 从 08:30 起算，shortfall_hours ≈ 0.17。"""
    v = evaluate_daily_work_hours(WD, _at("08:10"), _at("16:50"))
    assert v.effective_start == _at("08:30")
    assert v.shortfall_hours == pytest.approx(0.17, abs=0.01)


@pytest.mark.unit
def test_p0_3_场景8_已批上午假2小时仍扣午休应在岗6点5小时() -> None:
    """P0-3 场景8：已批上午假 2h，12:00–18:30 → normal，required_presence_hours == 6.5。"""
    v = evaluate_daily_work_hours(WD, _at("12:00"), _at("18:30"), approved_partial_leave_hours=2.0)
    assert v.status == "normal"
    assert v.required_presence_hours == pytest.approx(6.5, abs=0.01)


@pytest.mark.unit
def test_p0_3_场景9_午休满1小时顺延到19点应在岗9小时() -> None:
    """P0-3 场景9：10:00–19:00，lunch_hours_taken=1.0 → normal，required_presence_hours == 9.0，
    有效下班 19:00。"""
    v = evaluate_daily_work_hours(WD, _at("10:00"), _at("19:00"), lunch_hours_taken=1.0)
    assert v.status == "normal"
    assert v.required_presence_hours == pytest.approx(9.0, abs=0.01)
    assert v.effective_end == _at("19:00")


@pytest.mark.unit
def test_p0_3_引擎侧_已批半天假下午到岗不算疑似旷工且计入出勤() -> None:
    """P0-3 引擎侧：11-24 已批请假 08:30–12:30（4h），当天打卡 12:45 与 17:00 →
    suspected_absent_days == 0，且该日计入 actual_days（其余 4 天全勤，actual_days 应大于 4）。"""
    uid = "SunMei"
    emp = _emp(uid, "孙梅", department="运营支持部", role="行政")
    other_days = [date(2026, 11, 23), date(2026, 11, 25), date(2026, 11, 26), date(2026, 11, 27)]
    punches = _punches_on(uid, other_days, "09:00", "17:30")
    punches += _day_punches(uid, date(2026, 11, 24), "12:45", "17:00")
    approvals = [
        {
            "approval_no": "SP-LEAVE-1124",
            "wecom_userid": uid,
            "approval_type": "leave",
            "sub_type": "annual_leave",
            "status": "approved",
            "start_time": datetime(2026, 11, 24, 8, 30),
            "end_time": datetime(2026, 11, 24, 12, 30),
            "duration_hours": 4.0,
            "reason_text": "上午家中有事",
            "approver_nodes": [{"userid": "XuHongWei", "name": "徐宏玮", "sp_status": 2}],
            "submit_time": datetime(2026, 11, 23, 18, 0),
        }
    ]
    res = run_five_layer_hard_rules(
        employees=[emp],
        punches=punches,
        approvals=approvals,
        reports=[],
        live_quotas=_quotas(uid, 76.0, 0.0),
        opening_quotas=_quotas(uid, 80.0, 0.0),
        period_start=date(2026, 11, 23),
        period_end=date(2026, 11, 29),
    )
    row = _row(res["employee_rows"], uid)
    assert row.suspected_absent_days == pytest.approx(0.0, abs=0.01)
    assert row.actual_days > 4.0 + 0.01, "11-24 半天假 + 下午到岗应计入实际出勤天数"


# ═══════════════════════ P0-4 假期期初锚点按期滚动 ═══════════════════════

P04_UID = "ZhouJie"
P04_NAME = "周杰"


def _p04_week(
    tmp_path: Path,
    reference: date,
    monday: date,
    live_comp: float,
    approvals: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    emp = _emp(P04_UID, P04_NAME, department="项目部", role="项目经理")
    punches = _punches_on(P04_UID, _weekdays(monday), "09:00", "17:30")
    return _run_pipeline(
        tmp_path,
        reference,
        [emp],
        punches,
        approvals or [],
        _quotas(P04_UID, 80.0, live_comp),
        llm_caller=None,
    )


def _comp_leave_4h_on_1111() -> list[dict[str, Any]]:
    return [
        {
            "approval_no": "SP-COMP-1111",
            "wecom_userid": P04_UID,
            "approval_type": "leave",
            "sub_type": "compensatory_leave",
            "status": "approved",
            "start_time": datetime(2026, 11, 11, 8, 30),
            "end_time": datetime(2026, 11, 11, 12, 30),
            "duration_hours": 4.0,
            "reason_text": "调休半天",
            "approver_nodes": [{"userid": "XuHongWei", "name": "徐宏玮", "sp_status": 2}],
            "submit_time": datetime(2026, 11, 10, 18, 0),
        }
    ]


def _comp_diffs(report) -> list:
    return [q for q in report.quota_diffs if q.name == P04_NAME and _is_comp_row(q)]


@pytest.mark.unit
def test_p0_4_第1周_无连续锚点不报假期差额(tmp_path: Path) -> None:
    """P0-4 第1周：参考日 11-09，实时调休 40h，无连续锚点 → quota_diffs 为空。"""
    res = _p04_week(tmp_path, date(2026, 11, 9), date(2026, 11, 2), live_comp=40.0)
    assert res["report"].quota_diffs == []


@pytest.mark.unit
def test_p0_4_第2周_已批调休4小时实时36小时无差异(tmp_path: Path) -> None:
    """P0-4 第2周：参考日 11-16，本周已批调休假 4h，实时调休 36h → 调休无差异（应有 40−4=36）。"""
    _p04_week(tmp_path, date(2026, 11, 9), date(2026, 11, 2), live_comp=40.0)
    res = _p04_week(
        tmp_path, date(2026, 11, 16), date(2026, 11, 9), live_comp=36.0, approvals=_comp_leave_4h_on_1111()
    )
    assert _comp_diffs(res["report"]) == []
    row = _row(res["report"], P04_UID)
    assert row.expected_comp_h == pytest.approx(36.0, abs=0.01)


@pytest.mark.unit
def test_p0_4_第3周_无变动不累积假差额(tmp_path: Path) -> None:
    """P0-4 第3周：参考日 11-23，无任何变动，实时调休 36h → 调休无差异（不会累积假差额）。"""
    _p04_week(tmp_path, date(2026, 11, 9), date(2026, 11, 2), live_comp=40.0)
    _p04_week(
        tmp_path, date(2026, 11, 16), date(2026, 11, 9), live_comp=36.0, approvals=_comp_leave_4h_on_1111()
    )
    res = _p04_week(tmp_path, date(2026, 11, 23), date(2026, 11, 16), live_comp=36.0)
    assert _comp_diffs(res["report"]) == []
    row = _row(res["report"], P04_UID)
    assert row.expected_comp_h == pytest.approx(36.0, abs=0.01)


@pytest.mark.unit
def test_p0_4_另一条线_已批调休4小时但实时仍40小时报差额负4(tmp_path: Path) -> None:
    """P0-4 另一条线：第2周已批调休 4h，但实时仍是 40h → 调休差额 diff_h == -4.0。"""
    _p04_week(tmp_path, date(2026, 11, 9), date(2026, 11, 2), live_comp=40.0)
    res = _p04_week(
        tmp_path, date(2026, 11, 16), date(2026, 11, 9), live_comp=40.0, approvals=_comp_leave_4h_on_1111()
    )
    diffs = _comp_diffs(res["report"])
    assert len(diffs) == 1
    assert diffs[0].diff_h == pytest.approx(-4.0, abs=0.01)


# ═══════════════════════ P0-5 企微拉数失败必须暴露 ═══════════════════════


@pytest.mark.unit
def test_p0_5_场景1_打卡接口网络异常返回空列表并记录错误() -> None:
    """P0-5 场景1：打桩 _retry_request 抛 httpx.ConnectError，调用 fetch_punches(..., errors=errs)
    → 返回 []，errs 非空。"""
    from attendance_audit_integration.wecom_api import WeComAPIClient, wecom_client

    errs: list[str] = []
    start_ts = int(datetime(2026, 11, 23).timestamp())
    end_ts = int(datetime(2026, 11, 29, 23, 59, 59).timestamp())
    with (
        patch.object(WeComAPIClient, "get_access_token", return_value="fake-token"),
        patch(
            "attendance_audit_integration.wecom_api._retry_request",
            side_effect=httpx.ConnectError("network down"),
        ),
    ):
        result = wecom_client.fetch_punches(start_ts, end_ts, ["WangXu"], errors=errs)

    assert result == []
    assert len(errs) >= 1
    assert all(isinstance(e, str) and e for e in errs)


@pytest.mark.unit
def test_p0_5_补充_拉数汇总把接口失败信息追加到data_gaps() -> None:
    """P0-5 补充（契约 _fetch_live_wecom_bundle 条款）：各接口通过 errors 报告的失败信息，
    必须汇总追加到 data_gaps；仍返回 4 元组。"""
    from attendance_audit_integration.services.agentic_workflow import _fetch_live_wecom_bundle

    def _failing_punches(*args: Any, errors: list[str] | None = None, **kwargs: Any) -> list:
        if errors is not None:
            errors.append("打卡接口拉取失败：网络不可达")
        return []

    gaps: list[str] = []
    with (
        patch(f"{WF}.wecom_client.fetch_punches", side_effect=_failing_punches),
        patch(f"{WF}.wecom_client.fetch_approval_ids", return_value=[]),
        patch(f"{WF}.wecom_client.fetch_daily_reports", return_value=[]),
        patch(f"{WF}.wecom_client.fetch_user_vacation_quota", return_value=[]),
    ):
        out = _fetch_live_wecom_bundle(
            employees=[{"wecom_userid": "WangXu", "name": "王旭"}],
            sync_start=date(2026, 11, 23),
            sync_end=date(2026, 11, 29),
            journal_start=date(2026, 11, 23),
            data_gaps=gaps,
        )

    assert len(out) == 4
    assert any("打卡接口拉取失败" in g for g in gaps)


@pytest.mark.unit
def test_p0_5_场景2_有数据缺口时报告标注不完整邮件加前缀且不写状态文件(tmp_path: Path) -> None:
    """P0-5 场景2：pipeline 传入 data_gaps=[打卡接口失败]，send_email=True（打桩发信）→
    report.data_complete is False；MD 含“数据不完整”；邮件主题以 [DATA INCOMPLETE] 开头；
    state_path 文件不存在。"""
    gap = "打卡接口 2026-11-23~2026-11-29 拉取失败"
    state_path = tmp_path / "state" / "baseline_state.json"
    captured: dict[str, Any] = {}

    def _fake_send(subject, html_content, to_email, cc_list=None, attachments=None):
        captured["subject"] = subject
        return True

    with patch("attendance_audit_integration.mail_sender.send_html_email", side_effect=_fake_send):
        res = run_agentic_audit_pipeline(
            trigger_type=AuditTriggerType.WEEKLY_MONDAY,
            reference_date=date(2026, 11, 30),
            employees=[_emp("LiWenYing", "李文颖", department="财务部", role="会计")],
            punches=[],
            approvals=[],
            reports=[],
            live_quotas=_quotas("LiWenYing", 16.0, 0.0),
            state_path=state_path,
            reports_dir=tmp_path / "reports",
            send_email=True,
            data_gaps=[gap],
        )

    report = res["report"]
    assert report.data_complete is False
    assert gap in report.data_gaps
    md_text = res["markdown_path"].read_text(encoding="utf-8")
    assert "数据不完整" in md_text
    assert gap in md_text
    assert "subject" in captured, "有缺口时仍应发信（主题带不完整前缀）"
    assert captured["subject"].startswith("[DATA INCOMPLETE]")
    assert not state_path.exists(), "数据不完整时不得写状态文件"


@pytest.mark.unit
@pytest.mark.parametrize("gaps_arg", ["omit", "empty"])
def test_p0_5_场景3_无缺口时数据完整并正常写状态文件(tmp_path: Path, gaps_arg: str) -> None:
    """P0-5 场景3：无缺口（不传 data_gaps 或传空列表）→ report.data_complete is True，状态文件正常写出。"""
    state_path = tmp_path / "state" / "baseline_state.json"
    extra: dict[str, Any] = {} if gaps_arg == "omit" else {"data_gaps": []}
    res = run_agentic_audit_pipeline(
        trigger_type=AuditTriggerType.WEEKLY_MONDAY,
        reference_date=date(2026, 11, 30),
        employees=[_emp("LiWenYing", "李文颖", department="财务部", role="会计")],
        punches=_punches_on("LiWenYing", _weekdays(date(2026, 11, 23)), "09:00", "17:30"),
        approvals=[],
        reports=[],
        live_quotas=_quotas("LiWenYing", 16.0, 0.0),
        state_path=state_path,
        reports_dir=tmp_path / "reports",
        send_email=False,
        **extra,
    )
    report = res["report"]
    assert report.data_complete is True
    assert report.data_gaps == []
    assert state_path.is_file()


# ═══════════════ P0-6 硬算异常进报告；金额回填；红灯加班不计调休 ═══════════════


@pytest.mark.unit
def test_p0_6_场景A_周六加班被判红灯不计周末加班也不计调休(tmp_path: Path) -> None:
    """P0-6 场景A：员工 A 周六（非法定）已批加班 8h，大模型判红灯 →
    A 行 ot_weekend_h == 0.0；expected_comp_h 不含这 8h。
    （先跑上一周建立调休期初锚点 20h，本周实时调休仍为 20h → 应有调休应为 20h 而非 28h。）"""
    uid = "QianFeng"
    emp = _emp(uid, "钱峰", department="项目部", role="项目经理")

    _run_pipeline(
        tmp_path,
        date(2026, 11, 23),
        [emp],
        _punches_on(uid, _weekdays(date(2026, 11, 16)), "09:00", "17:30"),
        [],
        _quotas(uid, 40.0, 20.0),
        llm_caller=None,
    )

    punches = _punches_on(uid, _weekdays(date(2026, 11, 23)), "09:00", "17:30")
    punches += _day_punches(uid, date(2026, 11, 28), "09:00", "17:00")
    approvals = [
        {
            "approval_no": "SP-OT-A-1128",
            "wecom_userid": uid,
            "approval_type": "overtime",
            "sub_type": "weekend",
            "status": "approved",
            "start_time": datetime(2026, 11, 28, 9, 0),
            "end_time": datetime(2026, 11, 28, 17, 0),
            "duration_hours": 8.0,
            "reason_text": "项目周末加班赶工",
            "approver_nodes": [{"userid": "XuHongWei", "name": "徐宏玮", "sp_status": 2}],
            "submit_time": datetime(2026, 11, 27, 18, 0),
        }
    ]

    def _decide(item: dict[str, Any]) -> dict[str, Any]:
        if item["employee_name"] == "钱峰":
            return {
                "light": TrafficLight.RED.value,
                "category_title": "加班证据不成立",
                "verdict_reason": "加班事由与当天日报矛盾，不予认定。",
                "recommended_comp_hours": 0.0,
            }
        return {}

    res = _run_pipeline(
        tmp_path,
        date(2026, 11, 30),
        [emp],
        punches,
        approvals,
        _quotas(uid, 40.0, 20.0),
        llm_caller=_make_fake_llm(_decide),
    )
    row = _row(res["report"], uid)
    assert row.ot_weekend_h == pytest.approx(0.0, abs=0.01)
    assert row.expected_comp_h == pytest.approx(20.0, abs=0.01)


@pytest.mark.unit
def test_p0_6_场景B_出差绿灯补助饭补回填到员工行与公司总览(tmp_path: Path) -> None:
    """P0-6 场景B：员工 B 出差一天，大模型判绿灯，补助 100、饭补 80 →
    B 行 subsidy_yuan == 100、meal_yuan == 80；其公司总览 allowance_total_yuan == 180。"""
    uid = "SunHao"
    emp = _emp(uid, "孙浩", company=settings.DEFAULT_COMPANY_B, department="项目部", role="项目工程师")
    punches = _punches_on(
        uid, [date(2026, 11, 23), date(2026, 11, 24), date(2026, 11, 26), date(2026, 11, 27)], "09:00", "17:30"
    )
    punches += _day_punches(uid, date(2026, 11, 25), "09:00", "17:30", loc="天津市滨海新区客户现场")
    approvals = [
        {
            "approval_no": "SP-TRIP-B-1125",
            "wecom_userid": uid,
            "approval_type": "business_trip",
            "sub_type": "business_trip",
            "status": "approved",
            "start_time": datetime(2026, 11, 25, 0, 0),
            "end_time": datetime(2026, 11, 25, 23, 59),
            "duration_hours": 24.0,
            "reason_text": "客户现场调试 / 天津",
            "approver_nodes": [{"userid": "XuHongWei", "name": "徐宏玮", "sp_status": 2}],
            "submit_time": datetime(2026, 11, 24, 18, 0),
        }
    ]

    def _decide(item: dict[str, Any]) -> dict[str, Any]:
        if item["employee_name"] == "孙浩":
            return {
                "light": TrafficLight.GREEN.value,
                "category_title": "出差核验通过",
                "recommended_subsidy_yuan": 100.0,
                "recommended_meal_yuan": 80.0,
            }
        return {}

    res = _run_pipeline(
        tmp_path,
        date(2026, 11, 30),
        [emp],
        punches,
        approvals,
        _quotas(uid, 40.0, 0.0),
        llm_caller=_make_fake_llm(_decide),
    )
    report = res["report"]
    row = _row(report, uid)
    assert row.subsidy_yuan == pytest.approx(100.0, abs=0.01)
    assert row.meal_yuan == pytest.approx(80.0, abs=0.01)
    assert _company(report, settings.DEFAULT_COMPANY_B).allowance_total_yuan == pytest.approx(180.0, abs=0.01)


@pytest.mark.unit
def test_p0_6_场景C_工作日全天无打卡生成旷工卡片且不计绿灯(tmp_path: Path) -> None:
    """P0-6 场景C：员工 C 工作日（11-25）全天无打卡、无请假 →
    report.anomalies 中有 C 的 2.5 卡片；C 所在公司 green_count 不包含 C。"""
    uid = "WuQiang"
    emp = _emp(uid, "吴强", company=settings.DEFAULT_COMPANY_A, department="采购部", role="采购")
    punches = _punches_on(
        uid, [date(2026, 11, 23), date(2026, 11, 24), date(2026, 11, 26), date(2026, 11, 27)], "09:00", "17:30"
    )
    res = _run_pipeline(
        tmp_path,
        date(2026, 11, 30),
        [emp],
        punches,
        [],
        _quotas(uid, 40.0, 0.0),
        llm_caller=None,
    )
    report = res["report"]
    cards = [a for a in report.anomalies if a.employee_name == "吴强" and a.rule_id == "2.5"]
    assert len(cards) >= 1
    summary = _company(report, settings.DEFAULT_COMPANY_A)
    assert summary.headcount == 1
    assert summary.green_count == 0


@pytest.mark.unit
def test_p0_6_硬算卡片_2_5疑似旷工按员工合并一张卡并列出全部日期() -> None:
    """P0-6 (a) 类型表 2.5：同一员工 11-24、11-26 两天全天无打卡 →
    hard_anomalies 中只有 1 张 rule_id=2.5 黄灯卡，event_date 取最早 11-24，证据列出两天，字段齐全。"""
    uid = "WuQiang"
    emp = _emp(uid, "吴强")
    punches = _punches_on(uid, [date(2026, 11, 23), date(2026, 11, 25), date(2026, 11, 27)], "09:00", "17:30")
    res = run_five_layer_hard_rules(
        employees=[emp],
        punches=punches,
        approvals=[],
        reports=[],
        live_quotas=_quotas(uid, 40.0, 0.0),
        opening_quotas=_quotas(uid, 40.0, 0.0),
        period_start=date(2026, 11, 23),
        period_end=date(2026, 11, 29),
    )
    cards = [c for c in res["hard_anomalies"] if c["wecom_userid"] == uid and c["rule_id"] == "2.5"]
    assert len(cards) == 1
    card = cards[0]
    required_keys = {
        "employee_name", "wecom_userid", "company_name", "department", "event_date", "light",
        "category_title", "rule_id", "evidence", "verdict_reason", "action_owner",
        "recommended_action", "clearance_deadline",
    }
    assert required_keys <= set(card.keys())
    assert card["light"] == "yellow"
    assert card["event_date"] == date(2026, 11, 24)
    assert isinstance(card["evidence"], RawEvidenceBundle)
    evidence_text = json.dumps(card["evidence"].model_dump(), ensure_ascii=False)
    assert "11-24" in evidence_text and "11-26" in evidence_text


@pytest.mark.unit
def test_p0_6_硬算卡片_2_6单侧缺卡生成黄灯卡() -> None:
    """P0-6 (a) 类型表 2.6：某工作日（11-25）仅 1 次真实打卡 → hard_anomalies 中有该员工 rule_id=2.6 黄灯卡。"""
    uid = "ChenXi"
    emp = _emp(uid, "陈晞")
    days = [date(2026, 11, 23), date(2026, 11, 24), date(2026, 11, 26), date(2026, 11, 27)]
    punches = _punches_on(uid, days, "09:00", "17:30")
    punches += _day_punches(uid, date(2026, 11, 25), "09:00", None)
    res = run_five_layer_hard_rules(
        employees=[emp],
        punches=punches,
        approvals=[],
        reports=[],
        live_quotas=_quotas(uid, 40.0, 0.0),
        opening_quotas=_quotas(uid, 40.0, 0.0),
        period_start=date(2026, 11, 23),
        period_end=date(2026, 11, 29),
    )
    cards = [c for c in res["hard_anomalies"] if c["wecom_userid"] == uid and c["rule_id"] == "2.6"]
    assert len(cards) == 1
    assert cards[0]["light"] == "yellow"
    assert cards[0]["event_date"] == date(2026, 11, 25)


def _tech_support_ot_result(approver_nodes: list[dict[str, Any]], submit_time: datetime) -> list[dict]:
    uid = "WangXu"
    emp = _emp(
        uid, "王旭", company=settings.DEFAULT_COMPANY_B, department="产品开发与技术支持部", role="技术支持工程师"
    )
    punches = _punches_on(uid, _weekdays(date(2026, 11, 23)), "09:00", "17:30")
    approvals = [
        {
            "approval_no": "202611300001",
            "wecom_userid": uid,
            "approval_type": "overtime",
            "sub_type": "weekday",
            "status": "approved",
            "start_time": datetime(2026, 11, 26, 18, 30),
            "end_time": datetime(2026, 11, 26, 21, 30),
            "duration_hours": 3.0,
            "reason_text": "现场设备调试延时",
            "approver_nodes": approver_nodes,
            "submit_time": submit_time,
        }
    ]
    res = run_five_layer_hard_rules(
        employees=[emp],
        punches=punches,
        approvals=approvals,
        reports=[],
        live_quotas=_quotas(uid, 58.0, 20.0),
        opening_quotas=_quotas(uid, 58.0, 20.0),
        period_start=date(2026, 11, 23),
        period_end=date(2026, 11, 29),
    )
    return [c for c in res["hard_anomalies"] if c["rule_id"] == "6.8"]


@pytest.mark.unit
def test_p0_6_场景6_8_两级审批齐全且大小写不同不产生红灯卡() -> None:
    """P0-6 6.8 场景1：王旭 2026-11-30 提交的已通过加班单，审批节点 Kongzichu(2) 与
    XuHongWei@ZhiNengGaoSuJingMiCeShi(2) → 不产生 6.8 卡片（忽略大小写、认徐宏玮长账号）。"""
    cards = _tech_support_ot_result(
        [
            {"userid": "Kongzichu", "name": "孔紫初", "sp_status": 2},
            {"userid": "XuHongWei@ZhiNengGaoSuJingMiCeShi", "name": "徐宏玮", "sp_status": 2},
        ],
        datetime(2026, 11, 30, 9, 0),
    )
    assert cards == []


@pytest.mark.unit
def test_p0_6_场景6_8_缺孔紫初初审产生1张红灯卡() -> None:
    """P0-6 6.8 场景2：同上但只有 XuHongWei@ZhiNengGaoSuJingMiCeShi(2) → 产生 1 张 6.8 红灯卡片。"""
    cards = _tech_support_ot_result(
        [{"userid": "XuHongWei@ZhiNengGaoSuJingMiCeShi", "name": "徐宏玮", "sp_status": 2}],
        datetime(2026, 11, 30, 9, 0),
    )
    assert len(cards) == 1
    assert cards[0]["light"] == "red"
    assert cards[0]["wecom_userid"].lower() == "wangxu"


@pytest.mark.unit
def test_p0_6_场景6_8_流程改造前提交的单据不追溯() -> None:
    """P0-6 6.8 场景3：只有徐宏玮，但提交时间为 2026-11-20 → 不产生 6.8 卡片。"""
    cards = _tech_support_ot_result(
        [{"userid": "XuHongWei@ZhiNengGaoSuJingMiCeShi", "name": "徐宏玮", "sp_status": 2}],
        datetime(2026, 11, 20, 9, 0),
    )
    assert cards == []
