"""第 2 批修复红灯测试（黑盒，依据《第 2 批修复契约与中文验收矩阵 2026-11-30》）。

覆盖 B-01 ~ B-12：
- B-01 国务院 2026 年放假安排接入（法定日与休息日分开）
- B-02 跨天假单按天拆分；已批外出抵扣当天工时
- B-03 出差工作日没有外勤打卡也没有日报 → 不计实出勤并出黄灯
- B-04 销售岗位按“岗位名含‘销售’”识别
- B-05 婚假、产假等不再并入事假
- B-06 新增硬算卡片（3.2 / 3.7 / 6.4 / 6.8 豁免）与 12 个月滚动预警
- B-07 验钞补金额上限；出差案卷允许周末在途调休
- B-08 大模型全部失败也照常出报告；返工时带上上一轮答案
- B-09 证据补齐与送审字段补齐
- B-10 只读查档工具真正可用
- B-11 报告一致性、告警分类与防并发
- B-12 HTTP 接口鉴权；删除外部测试邮箱兜底

只断言契约写明的可观察结果；仅对大模型、发信、后台任务等最外层做打桩。
"""
from __future__ import annotations

import copy
import fcntl
import json
import os
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable
from unittest.mock import MagicMock, patch

import pytest

import attendance_audit_integration as pkg
from attendance_audit_integration.config import settings
from attendance_audit_integration.schemas import (
    AuditTriggerType,
    CaseDossier,
    CaseVerdict,
    RawEvidenceBundle,
    TrafficLight,
)
from attendance_audit_integration.services.agentic_baseline import (
    resolve_audit_window,
    run_five_layer_hard_rules,
)
from attendance_audit_integration.services.agentic_workflow import run_agentic_audit_pipeline

# ───────────────────────────── 测试数据工具 ─────────────────────────────

P_START = date(2026, 11, 23)  # 周一
P_END = date(2026, 11, 29)  # 周日
TECH_DEPT = "产品开发与技术支持部"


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


def _punches_on(
    uid: str, days: list[date], start: str = "09:00", end: str = "17:30", loc: str = "纪家庙双创产业园"
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for d in days:
        rows.extend(_day_punches(uid, d, start, end, loc=loc))
    return rows


def _weekdays(monday: date) -> list[date]:
    return [monday + timedelta(days=i) for i in range(5)]


def _d(month: int, day: int, year: int = 2026) -> date:
    return date(year, month, day)


def _dt(month: int, day: int, hh: int = 0, mm: int = 0, year: int = 2026) -> datetime:
    return datetime(year, month, day, hh, mm)


def _row(report_or_rows: Any, uid: str):
    rows = getattr(report_or_rows, "employee_rows", report_or_rows)
    matched = [r for r in rows if r.wecom_userid.lower() == uid.lower()]
    assert matched, f"报告中找不到员工 {uid} 的台账行"
    return matched[0]


def _quotas(uid: str, annual: float = 40.0, comp: float = 0.0) -> dict[str, dict[str, float]]:
    return {uid: {"annual_h": annual, "comp_h": comp}}


def _approval(
    approval_no: str,
    uid: str,
    approval_type: str,
    start: datetime,
    end: datetime,
    duration: float,
    *,
    sub_type: str = "",
    reason: str = "工作需要",
    submit_time: datetime | None = None,
    approver_nodes: list[dict[str, Any]] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    row = {
        "approval_no": approval_no,
        "wecom_userid": uid,
        "approval_type": approval_type,
        "sub_type": sub_type or approval_type,
        "status": "approved",
        "start_time": start,
        "end_time": end,
        "duration_hours": duration,
        "reason_text": reason,
        "approver_nodes": approver_nodes
        if approver_nodes is not None
        else [{"userid": "XuHongWei", "name": "徐宏玮", "sp_status": 2}],
        "submit_time": submit_time or (start - timedelta(days=1)),
    }
    row.update(extra)
    return row


def _hard(
    employees: list[dict[str, Any]],
    punches: list[dict[str, Any]],
    approvals: list[dict[str, Any]],
    reports: list[dict[str, Any]] | None = None,
    start: date = P_START,
    end: date = P_END,
    **kwargs: Any,
) -> dict[str, Any]:
    uid = employees[0]["wecom_userid"]
    return run_five_layer_hard_rules(
        employees=employees,
        punches=punches,
        approvals=approvals,
        reports=reports or [],
        live_quotas=_quotas(uid),
        opening_quotas=_quotas(uid),
        period_start=start,
        period_end=end,
        **kwargs,
    )


def _cards(res: dict[str, Any], uid: str, rule_id: str) -> list[dict[str, Any]]:
    return [
        c
        for c in res["hard_anomalies"]
        if str(c["wecom_userid"]).lower() == uid.lower() and str(c["rule_id"]) == rule_id
    ]


def _evidence_text(card: dict[str, Any]) -> str:
    ev = card["evidence"]
    if isinstance(ev, RawEvidenceBundle):
        return json.dumps(ev.model_dump(), ensure_ascii=False)
    return json.dumps(ev, ensure_ascii=False, default=str)


def _run_pipeline(
    tmp_path: Path,
    reference: date,
    employees: list[dict[str, Any]],
    punches: list[dict[str, Any]],
    approvals: list[dict[str, Any]],
    reports: list[dict[str, Any]] | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    kwargs.setdefault("send_email", False)
    kwargs.setdefault("state_path", tmp_path / "state" / "baseline_state.json")
    kwargs.setdefault("reports_dir", tmp_path / "reports")
    uid = employees[0]["wecom_userid"]
    return run_agentic_audit_pipeline(
        trigger_type=AuditTriggerType.WEEKLY_MONDAY,
        reference_date=reference,
        employees=employees,
        punches=punches,
        approvals=approvals,
        reports=reports or [],
        live_quotas=_quotas(uid),
        **kwargs,
    )


def _extract_cases(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """从送审 messages 中找出案卷 JSON 列表（取第一条可解析的 user 消息）。"""
    for m in messages:
        if m.get("role") != "user":
            continue
        content = str(m.get("content", ""))
        candidates: list[str] = []
        if "：\n" in content:
            candidates.append(content.split("：\n", 1)[1])
        idx = content.find("[")
        if idx >= 0:
            candidates.append(content[idx:])
        for text in candidates:
            try:
                obj, _ = json.JSONDecoder().raw_decode(text.strip())
            except ValueError:
                continue
            if isinstance(obj, list) and obj and isinstance(obj[0], dict) and "case_id" in obj[0]:
                return obj
    raise AssertionError("测试桩无法从 messages 中解析出案卷 JSON")


def _pick(item: dict[str, Any], key: str) -> Any:
    if key in item:
        return item[key]
    nested = item.get("raw_evidence")
    if isinstance(nested, dict):
        return nested.get(key)
    return None


def _verdicts_for(items: list[dict[str, Any]], decide: Callable[[dict[str, Any]], dict[str, Any]]) -> list[dict]:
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
    return verdicts


def _make_fake_llm(decide: Callable[[dict[str, Any]], dict[str, Any]] | None = None):
    decide = decide or (lambda it: {})

    def _fake_llm(messages: list[dict[str, Any]]) -> dict[str, Any]:
        return {"action": "final", "verdicts": _verdicts_for(_extract_cases(messages), decide)}

    return _fake_llm


def _find_key(obj: Any, key: str) -> Any:
    """在状态文件 JSON 中递归查找某个键。"""
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            found = _find_key(v, key)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find_key(v, key)
            if found is not None:
                return found
    return None


NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"


def _xlsx_sheet_texts(xlsx_path: Path) -> dict[str, str]:
    """纯标准库读取 .xlsx，返回 {表名: 该表全部单元格文本拼接}。"""
    with zipfile.ZipFile(xlsx_path) as zf:
        names = zf.namelist()
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.findall(f"{{{NS_MAIN}}}si"):
                shared.append("".join(el.text or "" for el in si.iter() if el.tag.endswith("}t") or el.tag == "t"))
        rid_to_target: dict[str, str] = {}
        rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        for rel in rels.findall(f"{{{NS_PKG_REL}}}Relationship"):
            target = rel.attrib["Target"].lstrip("/")
            if not target.startswith("xl/"):
                target = f"xl/{target}"
            rid_to_target[rel.attrib["Id"]] = target
        wb = ET.fromstring(zf.read("xl/workbook.xml"))
        out: dict[str, str] = {}
        for sheet in wb.iter(f"{{{NS_MAIN}}}sheet"):
            sname = sheet.attrib["name"]
            rid = sheet.attrib[f"{{{NS_REL}}}id"]
            sroot = ET.fromstring(zf.read(rid_to_target[rid]))
            pieces: list[str] = []
            for c in sroot.iter(f"{{{NS_MAIN}}}c"):
                ctype = c.attrib.get("t", "")
                v = c.find(f"{{{NS_MAIN}}}v")
                if ctype == "s" and v is not None and v.text is not None:
                    pieces.append(shared[int(v.text)])
                elif ctype == "inlineStr":
                    pieces.append("".join(el.text or "" for el in c.iter() if el.tag.endswith("}t")))
                elif v is not None and v.text is not None:
                    pieces.append(v.text)
            out[sname] = "\n".join(pieces)
        return out


# ═══════════════════ B-01 国务院 2026 年放假安排接入 ═══════════════════

STATUTORY_2026 = {
    _d(1, 1), _d(2, 16), _d(2, 17), _d(2, 18), _d(2, 19), _d(4, 5), _d(5, 1),
    _d(5, 2), _d(6, 19), _d(9, 25), _d(10, 1), _d(10, 2), _d(10, 3),
}
MAKEUP_2026 = {_d(1, 4), _d(2, 14), _d(2, 28), _d(5, 9), _d(9, 20), _d(10, 10)}


def _detail_2026() -> dict[str, set[date]]:
    from attendance_audit_integration.services.agentic_workflow import load_holiday_calendar_detail

    return load_holiday_calendar_detail(date(2026, 1, 1), date(2026, 12, 31))


@pytest.mark.unit
def test_b01_场景1_全年明细_法定13天_调休上班6天_放假日完整() -> None:
    """B-01 场景1：load_holiday_calendar_detail(2026-01-01, 2026-12-31) →
    statutory_pay_days 恰为 13 天；makeup_workdays 恰为 6 天；off_days 含补假/调休休息日与全部法定日；10-08 不在 off_days。"""
    detail = _detail_2026()
    assert set(detail["statutory_pay_days"]) == STATUTORY_2026
    assert set(detail["makeup_workdays"]) == MAKEUP_2026
    off = set(detail["off_days"])
    must_off = {_d(1, 2), _d(2, 20), _d(2, 23), _d(4, 6), _d(5, 4), _d(5, 5), _d(10, 5), _d(10, 6), _d(10, 7)}
    assert must_off <= off
    assert STATUTORY_2026 <= off
    assert _d(10, 8) not in off
    assert not (off & MAKEUP_2026), "调休上班日不能同时是放假日"


@pytest.mark.unit
def test_b01_接口_load_holiday_calendar_与明细一致() -> None:
    """B-01 接口约束：load_holiday_calendar(start, end) 继续返回 (off_days, makeup_workdays)，与明细一致。"""
    from attendance_audit_integration.services.agentic_workflow import load_holiday_calendar

    detail = _detail_2026()
    off, makeups = load_holiday_calendar(date(2026, 1, 1), date(2026, 12, 31))
    assert set(off) == set(detail["off_days"])
    assert set(makeups) == set(detail["makeup_workdays"])


def _b01_overtime_row(ot_day: date):
    """非销售员工在 ot_day 已批加班 8h，传入 2026 明细，返回其台账行。"""
    detail = _detail_2026()
    uid = "QianFeng"
    emp = _emp(uid, "钱峰", department="项目部", role="项目经理")
    monday = ot_day - timedelta(days=ot_day.weekday())
    sunday = monday + timedelta(days=6)
    punches = _day_punches(uid, ot_day, "09:00", "17:00")
    approvals = [
        _approval(
            f"SP-OT-{ot_day.isoformat()}",
            uid,
            "overtime",
            datetime(ot_day.year, ot_day.month, ot_day.day, 9, 0),
            datetime(ot_day.year, ot_day.month, ot_day.day, 17, 0),
            8.0,
            sub_type="overtime",
            reason="项目节假日现场保障",
        )
    ]
    res = _hard(
        [emp],
        punches,
        approvals,
        start=monday,
        end=sunday,
        statutory_holidays=set(detail["off_days"]),
        makeup_workdays=set(detail["makeup_workdays"]),
        statutory_pay_days=set(detail["statutory_pay_days"]),
    )
    return _row(res["employee_rows"], uid)


@pytest.mark.unit
def test_b01_场景2_清明当日周日加班进法定300栏() -> None:
    """B-01 场景2：2026-04-05（周日，清明当日）已批加班 8h → ot_holiday_h == 8，ot_weekend_h == 0。"""
    row = _b01_overtime_row(_d(4, 5))
    assert row.ot_holiday_h == pytest.approx(8.0, abs=0.01)
    assert row.ot_weekend_h == pytest.approx(0.0, abs=0.01)


@pytest.mark.unit
def test_b01_场景3_清明补假周一加班进周末调休栏() -> None:
    """B-01 场景3：2026-04-06（周一补假）已批加班 8h → ot_weekend_h == 8，ot_holiday_h == 0。"""
    row = _b01_overtime_row(_d(4, 6))
    assert row.ot_weekend_h == pytest.approx(8.0, abs=0.01)
    assert row.ot_holiday_h == pytest.approx(0.0, abs=0.01)


@pytest.mark.unit
def test_b01_场景4_国庆10月3日周六法定加班进300栏() -> None:
    """B-01 场景4：2026-10-03（周六，国庆法定）已批加班 8h → ot_holiday_h == 8。"""
    row = _b01_overtime_row(_d(10, 3))
    assert row.ot_holiday_h == pytest.approx(8.0, abs=0.01)
    assert row.ot_weekend_h == pytest.approx(0.0, abs=0.01)


@pytest.mark.unit
def test_b01_场景5_国庆10月6日调休休息日加班进周末调休栏() -> None:
    """B-01 场景5：2026-10-06（周二，调休休息日）已批加班 8h → ot_weekend_h == 8。"""
    row = _b01_overtime_row(_d(10, 6))
    assert row.ot_weekend_h == pytest.approx(8.0, abs=0.01)
    assert row.ot_holiday_h == pytest.approx(0.0, abs=0.01)


@pytest.mark.unit
def test_b01_场景6_国庆后一周应出勤3天含周六补班() -> None:
    """B-01 场景6：区间 2026-10-05~10-11（传 off_days 与 makeups），员工 10-08、10-09、10-10 全天打卡 →
    expected_days == 3，suspected_absent_days == 0。"""
    detail = _detail_2026()
    uid = "ChenXi"
    emp = _emp(uid, "陈晞")
    punches = _punches_on(uid, [_d(10, 8), _d(10, 9), _d(10, 10)])
    res = _hard(
        [emp],
        punches,
        [],
        start=_d(10, 5),
        end=_d(10, 11),
        statutory_holidays=set(detail["off_days"]),
        makeup_workdays=set(detail["makeup_workdays"]),
    )
    row = _row(res["employee_rows"], uid)
    assert row.expected_days == pytest.approx(3.0, abs=0.01)
    assert row.suspected_absent_days == pytest.approx(0.0, abs=0.01)


@pytest.mark.unit
def test_b01_场景7_国庆假期内的周一10月5日不跑周审() -> None:
    """B-01 场景7：resolve_audit_window(WEEKLY_MONDAY, 2026-10-05, statutory_holidays=off_days) → should_run_today is False。"""
    detail = _detail_2026()
    res = resolve_audit_window(
        AuditTriggerType.WEEKLY_MONDAY, _d(10, 5), statutory_holidays=set(detail["off_days"])
    )
    assert res["should_run_today"] is False


@pytest.mark.unit
def test_b01_场景8_节后首个工作日10月8日补跑上周() -> None:
    """B-01 场景8：参考日 2026-10-08 → should_run_today is True，区间 2026-09-28~2026-10-04。"""
    detail = _detail_2026()
    res = resolve_audit_window(
        AuditTriggerType.WEEKLY_MONDAY, _d(10, 8), statutory_holidays=set(detail["off_days"])
    )
    assert res["should_run_today"] is True
    assert res["period_start"] == _d(9, 28)
    assert res["period_end"] == _d(10, 4)


# ═══════════════════ B-02 跨天假单按天拆分；已批外出抵扣 ═══════════════════


@pytest.mark.unit
def test_b02_场景1_跨天事假按天拆分不判旷工不扣抵扣() -> None:
    """B-02 场景1：已批事假 11-23 13:00 → 11-24 12:30（8h，unpaid_leave）；11-23 打卡 08:30/13:00，
    11-24 打卡 12:30/17:00；其余 3 个工作日全勤 → actual_days == 5，absent == 0，deducted_h == 0，personal_leave_h == 8。"""
    uid = "SunMei"
    emp = _emp(uid, "孙梅", department="运营支持部", role="行政")
    punches = _punches_on(uid, [_d(11, 25), _d(11, 26), _d(11, 27)])
    punches += _day_punches(uid, _d(11, 23), "08:30", "13:00")
    punches += _day_punches(uid, _d(11, 24), "12:30", "17:00")
    approvals = [
        _approval(
            "SP-LEAVE-CROSS",
            uid,
            "leave",
            _dt(11, 23, 13, 0),
            _dt(11, 24, 12, 30),
            8.0,
            sub_type="unpaid_leave",
            reason="家中有事",
        )
    ]
    row = _row(_hard([emp], punches, approvals)["employee_rows"], uid)
    assert row.actual_days == pytest.approx(5.0, abs=0.01)
    assert row.suspected_absent_days == pytest.approx(0.0, abs=0.01)
    assert row.deducted_h == pytest.approx(0.0, abs=0.01)
    assert row.personal_leave_h == pytest.approx(8.0, abs=0.01)


@pytest.mark.unit
def test_b02_补充_跨天假单每天只按重叠小时抵扣_不把整单8小时算到每一天() -> None:
    """B-02 补充（由“某天请假小时 = 假单与当天 08:30–17:00 重叠小时”推出）：同一张跨天事假
    11-23 13:00 → 11-24 12:30（8h），但 11-23 只打卡 08:30/12:00（在岗 3.5h + 当天假 4h = 7.5h）→
    当天缺 0.5h，进入被动抵扣：deducted_h == 0.5，unpaid_absence_h == 0，absent == 0，personal_leave_h == 8。
    若错误地把整单 8h 算到 11-23，则不会产生任何缺额。"""
    uid = "SunMei"
    emp = _emp(uid, "孙梅", department="运营支持部", role="行政")
    punches = _punches_on(uid, [_d(11, 25), _d(11, 26), _d(11, 27)])
    punches += _day_punches(uid, _d(11, 23), "08:30", "12:00")
    punches += _day_punches(uid, _d(11, 24), "12:30", "17:00")
    approvals = [
        _approval(
            "SP-LEAVE-CROSS2",
            uid,
            "leave",
            _dt(11, 23, 13, 0),
            _dt(11, 24, 12, 30),
            8.0,
            sub_type="unpaid_leave",
            reason="家中有事",
        )
    ]
    row = _row(_hard([emp], punches, approvals)["employee_rows"], uid)
    assert row.suspected_absent_days == pytest.approx(0.0, abs=0.01)
    assert row.deducted_h == pytest.approx(0.5, abs=0.01)
    assert row.unpaid_absence_h == pytest.approx(0.0, abs=0.01)
    assert row.personal_leave_h == pytest.approx(8.0, abs=0.01)


@pytest.mark.unit
def test_b02_场景2_已批外出抵扣当天工时且不计任何请假栏() -> None:
    """B-02 场景2：11-25 打卡 09:00/15:00，已批外出 11-25 15:00–18:00（3h）；其余工作日全勤 →
    deducted_h == 0，unpaid_absence_h == 0，actual_days == 5，各请假栏均为 0。"""
    uid = "SunMei"
    emp = _emp(uid, "孙梅", department="运营支持部", role="行政")
    punches = _punches_on(uid, [_d(11, 23), _d(11, 24), _d(11, 26), _d(11, 27)])
    punches += _day_punches(uid, _d(11, 25), "09:00", "15:00")
    approvals = [
        _approval(
            "SP-OUT-1125",
            uid,
            "outing",
            _dt(11, 25, 15, 0),
            _dt(11, 25, 18, 0),
            3.0,
            sub_type="outing",
            reason="去银行办理公司业务",
        )
    ]
    row = _row(_hard([emp], punches, approvals)["employee_rows"], uid)
    assert row.deducted_h == pytest.approx(0.0, abs=0.01)
    assert row.unpaid_absence_h == pytest.approx(0.0, abs=0.01)
    assert row.actual_days == pytest.approx(5.0, abs=0.01)
    assert row.annual_leave_h == pytest.approx(0.0, abs=0.01)
    assert row.comp_leave_h == pytest.approx(0.0, abs=0.01)
    assert row.sick_leave_h == pytest.approx(0.0, abs=0.01)
    assert row.personal_leave_h == pytest.approx(0.0, abs=0.01)
    assert row.other_leave_h == pytest.approx(0.0, abs=0.01)


# ═══════════════════ B-03 出差日无打卡无日报不计实出勤 + 6.2 黄灯 ═══════════════════


@pytest.mark.unit
def test_b03_出差日无打卡无日报不计实出勤并合并一张6_2黄灯卡() -> None:
    """B-03：已批出差 11-23 00:00 → 11-27 23:59；11-23、11-24 有打卡；11-25 仅有一份普通日报；
    11-26、11-27 无打卡无汇报 → actual_days == 3；hard_anomalies 中该员工 1 张 6.2 黄灯卡，证据含 11-26 与 11-27。"""
    uid = "SunHao"
    emp = _emp(uid, "孙浩", company=settings.DEFAULT_COMPANY_B, department="项目部", role="项目工程师")
    punches = _punches_on(uid, [_d(11, 23), _d(11, 24)], loc="天津市滨海新区客户现场")
    approvals = [
        _approval(
            "SP-TRIP-B03",
            uid,
            "business_trip",
            _dt(11, 23, 0, 0),
            _dt(11, 27, 23, 59),
            120.0,
            reason="客户现场调试 / 天津",
        )
    ]
    reports = [
        {
            "wecom_userid": uid,
            "report_date": _d(11, 25),
            "template_id": settings.WECOM_JOURNAL_TEMPLATES["general_daily_report"],
            "work_summary": "现场调试设备参数",
        }
    ]
    res = _hard([emp], punches, approvals, reports)
    row = _row(res["employee_rows"], uid)
    assert row.actual_days == pytest.approx(3.0, abs=0.01)
    cards = _cards(res, uid, "6.2")
    assert len(cards) == 1, "同一员工的出差无痕日应合并为 1 张 6.2 卡"
    assert cards[0]["light"] == "yellow"
    text = _evidence_text(cards[0])
    assert "11-26" in text and "11-27" in text


# ═══════════════════ B-04 岗位名含“销售”即销售排除 ═══════════════════


@pytest.mark.unit
def test_b04_销售代表周六加班不记任何加班栏且标销售排除() -> None:
    """B-04：岗位“销售代表”员工周六已批加班 8h → 三个加班栏均为 0；role_tag 含“销售排除”。"""
    uid = "ZhangLi"
    emp = _emp(uid, "张力", department="销售部", role="销售代表")
    punches = _punches_on(uid, _weekdays(P_START))
    punches += _day_punches(uid, _d(11, 28), "09:00", "17:00")
    approvals = [
        _approval(
            "SP-OT-SALES-1128", uid, "overtime", _dt(11, 28, 9, 0), _dt(11, 28, 17, 0), 8.0,
            sub_type="weekend", reason="周末陪同客户",
        )
    ]
    row = _row(_hard([emp], punches, approvals)["employee_rows"], uid)
    assert row.ot_weekend_h == pytest.approx(0.0, abs=0.01)
    assert row.ot_weekday_h == pytest.approx(0.0, abs=0.01)
    assert row.ot_holiday_h == pytest.approx(0.0, abs=0.01)
    assert "销售排除" in row.role_tag


# ═══════════════════ B-05 婚假不并入事假 ═══════════════════


@pytest.mark.unit
def test_b05_婚假计入其他假不计事假() -> None:
    """B-05：已批 sub_type="marriage_leave" 11-25 全天 8h → personal_leave_h == 0，other_leave_h == 8。"""
    uid = "LiNa"
    emp = _emp(uid, "李娜", department="财务部", role="会计")
    punches = _punches_on(uid, [_d(11, 23), _d(11, 24), _d(11, 26), _d(11, 27)])
    approvals = [
        _approval(
            "SP-MARRY-1125", uid, "leave", _dt(11, 25, 8, 30), _dt(11, 25, 17, 0), 8.0,
            sub_type="marriage_leave", reason="婚假",
        )
    ]
    row = _row(_hard([emp], punches, approvals)["employee_rows"], uid)
    assert row.personal_leave_h == pytest.approx(0.0, abs=0.01)
    assert row.other_leave_h == pytest.approx(8.0, abs=0.01)


# ═══════════════════ B-06 新增硬算卡片与 12 个月滚动预警 ═══════════════════


def _retro_leaves(uid: str, days: list[date]) -> list[dict[str, Any]]:
    """每天一张已通过的 2h 年假（08:30–10:30），提交时间都晚于开始时间（事后补办）。"""
    return [
        _approval(
            f"SP-RETRO-{d.isoformat()}",
            uid,
            "leave",
            datetime(d.year, d.month, d.day, 8, 30),
            datetime(d.year, d.month, d.day, 10, 30),
            2.0,
            sub_type="annual_leave",
            reason="早上临时有事",
            submit_time=datetime(d.year, d.month, d.day, 14, 0),
        )
        for d in days
    ]


def _retro_punches(uid: str, retro_days: list[date]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for d in _weekdays(P_START):
        rows += _day_punches(uid, d, "10:30" if d in retro_days else "09:00", "17:30")
    return rows


@pytest.mark.unit
def test_b06_3_2_三张事后补办单出一张黄灯卡() -> None:
    """B-06 3.2 三张补办：本期 3 张已通过请假单（开始日 11-23/24/25），submit_time 均晚于 start_time →
    hard_anomalies 中该员工 1 张 3.2 卡（黄灯）。"""
    uid = "ChenXi"
    emp = _emp(uid, "陈晞")
    days = [_d(11, 23), _d(11, 24), _d(11, 25)]
    res = _hard([emp], _retro_punches(uid, days), _retro_leaves(uid, days))
    cards = _cards(res, uid, "3.2")
    assert len(cards) == 1
    assert cards[0]["light"] == "yellow"


@pytest.mark.unit
def test_b06_3_2_两张事后补办单不出卡() -> None:
    """B-06 3.2 两张补办：同上但只有 2 张 → 无 3.2 卡（上限 EMERGENCY_RETRO_MAX_PER_MONTH=2，需 > 2）。"""
    uid = "ChenXi"
    emp = _emp(uid, "陈晞")
    days = [_d(11, 23), _d(11, 24)]
    res = _hard([emp], _retro_punches(uid, days), _retro_leaves(uid, days))
    assert _cards(res, uid, "3.2") == []


def _full_day_annual_1125(uid: str) -> dict[str, Any]:
    return _approval(
        "SP-ANNUAL-1125", uid, "leave", _dt(11, 25, 8, 30), _dt(11, 25, 17, 0), 8.0,
        sub_type="annual_leave", reason="休年假",
    )


@pytest.mark.unit
def test_b06_3_7_全天年假同日又有已批出差出审批冲突卡() -> None:
    """B-06 3.7：11-25 已批全天年假 8h，同日又有已批出差 → 有 3.7 卡（黄灯）。"""
    uid = "SunHao"
    emp = _emp(uid, "孙浩", department="项目部", role="项目工程师")
    punches = _punches_on(uid, [_d(11, 23), _d(11, 24), _d(11, 26), _d(11, 27)])
    approvals = [
        _full_day_annual_1125(uid),
        _approval(
            "SP-TRIP-1125", uid, "business_trip", _dt(11, 25, 0, 0), _dt(11, 25, 23, 59), 24.0,
            reason="客户现场 / 天津",
        ),
    ]
    cards = _cards(_hard([emp], punches, approvals), uid, "3.7")
    assert len(cards) >= 1
    assert all(c["light"] == "yellow" for c in cards)


@pytest.mark.unit
def test_b06_6_4_全天年假当天却打卡两次出卡() -> None:
    """B-06 6.4：11-25 已批全天年假 8h，当天打卡 09:00/17:30 → 有 6.4 卡（黄灯）。"""
    uid = "LiNa"
    emp = _emp(uid, "李娜", department="财务部", role="会计")
    punches = _punches_on(uid, _weekdays(P_START))
    cards = _cards(_hard([emp], punches, [_full_day_annual_1125(uid)]), uid, "6.4")
    assert len(cards) >= 1
    assert all(c["light"] == "yellow" for c in cards)


@pytest.mark.unit
def test_b06_6_8豁免_技术支持远程支持加班只需孔紫初审批() -> None:
    """B-06 6.8 豁免：技术支持员工王旭 11-30 提交的已通过加班单，overtime_type="售后非工作时间远程支持"，
    审批节点只有孔紫初 → 无 6.8 卡。"""
    uid = "WangXu"
    emp = _emp(uid, "王旭", company=settings.DEFAULT_COMPANY_B, department=TECH_DEPT, role="技术支持工程师")
    punches = _punches_on(uid, _weekdays(P_START))
    approvals = [
        _approval(
            "202611300002",
            uid,
            "overtime",
            _dt(11, 26, 18, 30),
            _dt(11, 26, 21, 30),
            3.0,
            sub_type="weekday",
            reason="处理客户设备故障",
            submit_time=_dt(11, 30, 9, 0),
            approver_nodes=[{"userid": "Kongzichu", "name": "孔紫初", "sp_status": 2}],
            overtime_type="售后非工作时间远程支持",
        )
    ]
    res = _hard([emp], punches, approvals)
    assert [c for c in res["hard_anomalies"] if str(c["rule_id"]) == "6.8"] == []


ROLL_UID = "WuQiang"
ROLL_NAME = "吴强"


@pytest.mark.unit
def test_b06_滚动预警_两周各一天旷工第2周写入12个月预警(tmp_path: Path) -> None:
    """B-06 12 个月滚动预警：同一状态文件，第 1 周（参考日 11-23）11-18 全天无打卡；
    第 2 周（参考日 11-30）11-25 全天无打卡 → 第 2 周 report.rolling_12m_warnings 有一条含该员工姓名。"""
    emp = _emp(ROLL_UID, ROLL_NAME)
    w1_days = [d for d in _weekdays(_d(11, 16)) if d != _d(11, 18)]
    w2_days = [d for d in _weekdays(_d(11, 23)) if d != _d(11, 25)]
    first = _run_pipeline(tmp_path, _d(11, 23), [emp], _punches_on(ROLL_UID, w1_days), [], llm_caller=None)
    assert first["report"].data_complete is True
    second = _run_pipeline(tmp_path, _d(11, 30), [emp], _punches_on(ROLL_UID, w2_days), [], llm_caller=None)
    warnings = second["report"].rolling_12m_warnings
    assert any(ROLL_NAME in w for w in warnings), f"第 2 周应出现 12 个月滚动预警，实际：{warnings}"


# ═══════════════════ B-07 验钞补金额上限；出差案卷周末在途调休 ═══════════════════


def _trip_dossier() -> CaseDossier:
    return CaseDossier(
        case_id="CASE-01",
        employee_name="孙浩",
        wecom_userid="SunHao",
        company_name=settings.DEFAULT_COMPANY_B,
        department="项目部",
        role="项目工程师",
        event_date=_d(11, 25),
        rule_candidates=["4.5"],
        available_short_ids=["SP-TRIP-1"],
        raw_evidence=RawEvidenceBundle(
            raw_approval_no="SP-TRIP-1",
            raw_approval_type="business_trip",
            raw_approval_status="approved",
        ),
    )


def _trip_verdict(**amounts: float) -> CaseVerdict:
    return CaseVerdict(
        case_id="CASE-01",
        employee_name="孙浩",
        event_date=_d(11, 25),
        rule_id="4.5",
        light=TrafficLight.GREEN,
        category_title="出差核验通过",
        cited_short_ids=["SP-TRIP-1"],
        verdict_reason="测试裁决。",
        action_owner="主管",
        recommended_action="无需处理。",
        **amounts,
    )


@pytest.mark.unit
def test_b07_场景1_出差补助150元超上限被验钞拦截() -> None:
    """B-07 场景1：对出差案卷的裁决给补助 150 元 → passed is False，错误码含 SUBSIDY_CAP_EXCEEDED。"""
    from attendance_audit_integration.verifier import verify_verdicts

    result = verify_verdicts([_trip_dossier()], [_trip_verdict(recommended_subsidy_yuan=150.0)])
    assert result.passed is False
    assert "SUBSIDY_CAP_EXCEEDED" in {e.check_code for e in result.errors}


@pytest.mark.unit
def test_b07_场景2_饭补120元超上限被验钞拦截() -> None:
    """B-07 场景2：饭补 120 元 → 错误码含 MEAL_CAP_EXCEEDED。"""
    from attendance_audit_integration.verifier import verify_verdicts

    result = verify_verdicts([_trip_dossier()], [_trip_verdict(recommended_meal_yuan=120.0)])
    assert result.passed is False
    assert "MEAL_CAP_EXCEEDED" in {e.check_code for e in result.errors}


@pytest.mark.unit
def test_b07_补充_高温津贴超上限被验钞拦截() -> None:
    """B-07 补充条款：recommended_high_temp_yuan > HIGH_TEMP_OUTDOOR_YUAN(100) → HIGH_TEMP_CAP_EXCEEDED。"""
    from attendance_audit_integration.verifier import verify_verdicts

    # 用 7 月（高温月）的案卷，排除“非高温月不得给津贴”这条既有规则的干扰
    summer = _trip_dossier().model_copy(
        update={"event_date": _d(7, 15), "is_summer_high_temp_month": True}
    )
    verdict = _trip_verdict(recommended_high_temp_yuan=150.0).model_copy(update={"event_date": _d(7, 15)})
    result = verify_verdicts([summer], [verdict])
    assert result.passed is False
    assert "HIGH_TEMP_CAP_EXCEEDED" in {e.check_code for e in result.errors}


@pytest.mark.unit
def test_b07_边界_补助饭补恰好100元不触发上限错误码() -> None:
    """B-07 边界：补助 100、饭补 100（等于上限，非“大于”）→ 不出现任何 *_CAP_EXCEEDED 错误码。"""
    from attendance_audit_integration.verifier import verify_verdicts

    result = verify_verdicts(
        [_trip_dossier()], [_trip_verdict(recommended_subsidy_yuan=100.0, recommended_meal_yuan=100.0)]
    )
    codes = {e.check_code for e in result.errors}
    assert not (codes & {"SUBSIDY_CAP_EXCEEDED", "MEAL_CAP_EXCEEDED", "HIGH_TEMP_CAP_EXCEEDED"})


@pytest.mark.unit
def test_b07_场景3_整周出差案卷周末在途16小时() -> None:
    """B-07 场景3：出差 11-23 → 11-29（本期 11-23~11-29）→ 该出差案卷 approved_overtime_hours == 16。"""
    uid = "SunHao"
    emp = _emp(uid, "孙浩", company=settings.DEFAULT_COMPANY_B, department="项目部", role="项目工程师")
    punches = _punches_on(uid, _weekdays(P_START), loc="天津市滨海新区客户现场")
    approvals = [
        _approval(
            "SP-TRIP-WEEK", uid, "business_trip", _dt(11, 23, 0, 0), _dt(11, 29, 23, 59), 168.0,
            reason="客户现场调试 / 天津",
        )
    ]
    res = _hard([emp], punches, approvals)
    trip_dossiers = [
        d for d in res["dossiers"]
        if d.wecom_userid.lower() == uid.lower() and d.raw_evidence.raw_approval_no == "SP-TRIP-WEEK"
    ]
    assert trip_dossiers, "整周出差应生成出差案卷"
    assert any(d.approved_overtime_hours == pytest.approx(16.0, abs=0.01) for d in trip_dossiers)


# ═══════════════════ B-08 大模型全部失败照常出报告；返工带上一轮答案 ═══════════════════


def _weekend_ot_setup(uid: str = "QianFeng", name: str = "钱峰"):
    emp = _emp(uid, name, department="项目部", role="项目经理")
    punches = _punches_on(uid, _weekdays(P_START))
    punches += _day_punches(uid, _d(11, 28), "09:00", "17:00")
    approvals = [
        _approval(
            "SP-OT-1128", uid, "overtime", _dt(11, 28, 9, 0), _dt(11, 28, 17, 0), 8.0,
            sub_type="weekend", reason="项目周末加班赶工",
        )
    ]
    return emp, punches, approvals


@pytest.mark.unit
def test_b08_场景1_大模型每次都抛异常仍出报告并给该员工卡片(tmp_path: Path) -> None:
    """B-08 场景1：pipeline 有 1 张加班案卷，llm_caller 每次都抛 RuntimeError →
    不抛异常；report 存在；该员工在 report.anomalies 中有黄灯或转人工卡片。"""
    emp, punches, approvals = _weekend_ot_setup()
    calls = {"n": 0}

    def _boom(messages: list[dict[str, Any]]) -> dict[str, Any]:
        calls["n"] += 1
        raise RuntimeError("百炼接口 503")

    res = _run_pipeline(tmp_path, _d(11, 30), [emp], punches, approvals, llm_caller=_boom)
    assert calls["n"] >= 1, "应当至少尝试调用一次大模型"
    report = res.get("report")
    assert report is not None
    cards = [
        a for a in report.anomalies
        if a.employee_name == "钱峰" and a.light in (TrafficLight.YELLOW, TrafficLight.MANUAL_REVIEW)
    ]
    assert cards, "大模型全部失败时，该员工的加班案卷应以黄灯或转人工卡片出现在报告中"


@pytest.mark.unit
def test_b08_场景2_验钞退回后第2次调用带上上一轮assistant答案(tmp_path: Path) -> None:
    """B-08 场景2：打桩大模型第 1 次故意给销售员工补助 100 元（触发验钞退回），第 2 次修正 →
    第 2 次调用收到的 messages 中至少一条 role == "assistant" 且内容含该 case_id。"""
    uid = "ZhaoYan"
    emp = _emp(uid, "赵燕", company=settings.DEFAULT_COMPANY_B, department="销售部", role="销售经理")
    punches = _punches_on(uid, [_d(11, 23), _d(11, 24), _d(11, 26), _d(11, 27)])
    punches += _day_punches(uid, _d(11, 25), "09:00", "17:30", loc="天津市滨海新区客户现场")
    approvals = [
        _approval(
            "SP-TRIP-SALES-1125", uid, "business_trip", _dt(11, 25, 0, 0), _dt(11, 25, 23, 59), 24.0,
            reason="拜访客户 / 天津",
        )
    ]
    captured: list[list[dict[str, Any]]] = []
    state = {"cases": None}

    def _llm(messages: list[dict[str, Any]]) -> dict[str, Any]:
        captured.append(copy.deepcopy(messages))
        if state["cases"] is None:
            state["cases"] = _extract_cases(messages)
        n = len(captured)

        def _decide(it: dict[str, Any]) -> dict[str, Any]:
            if it["employee_name"] == "赵燕" and n == 1:
                return {"recommended_subsidy_yuan": 100.0}
            return {"recommended_subsidy_yuan": 0.0}

        return {"action": "final", "verdicts": _verdicts_for(state["cases"], _decide)}

    _run_pipeline(tmp_path, _d(11, 30), [emp], punches, approvals, llm_caller=_llm)
    assert len(captured) >= 2, "销售员工给补助应触发验钞退回并发起第 2 次调用"
    sales_ids = [c["case_id"] for c in state["cases"] if c["employee_name"] == "赵燕"]
    assert sales_ids, "销售员工出差应生成送审案卷"
    second = captured[1]
    assistant_texts = [
        str(m.get("content", "")) for m in second if m.get("role") == "assistant"
    ]
    assert any(cid in t for t in assistant_texts for cid in sales_ids), (
        "第 2 次调用必须带上上一轮 assistant 答案（含该 case_id）"
    )


# ═══════════════════ B-09 证据补齐与送审字段补齐 ═══════════════════


def _b09_setup():
    uid = "WangXu"
    employees = [
        _emp(uid, "王旭", company=settings.DEFAULT_COMPANY_B, department=TECH_DEPT, role="技术支持工程师"),
        _emp("KongZiChu", "孔紫初", company=settings.DEFAULT_COMPANY_B, department=TECH_DEPT, role="技术支持主管"),
        _emp(
            "XuHongWei@ZhiNengGaoSuJingMiCeShi", "徐宏玮",
            company=settings.DEFAULT_COMPANY_B, department="总经办", role="总经理",
        ),
    ]
    punches: list[dict[str, Any]] = []
    for e in employees:
        punches += _punches_on(e["wecom_userid"], _weekdays(P_START))
    punches += _day_punches(uid, _d(11, 28), "09:00", "17:00", loc="天津市滨海新区客户现场")
    approvals = [
        _approval(
            "202611270001",
            uid,
            "overtime",
            _dt(11, 28, 9, 0),
            _dt(11, 28, 17, 0),
            8.0,
            sub_type="weekend",
            reason="客户设备周末停机检修",
            submit_time=_dt(11, 27, 18, 0),
            approver_nodes=[
                {"userid": "Kongzichu", "sp_status": 2},
                {"userid": "XuHongWei@ZhiNengGaoSuJingMiCeShi", "sp_status": 2},
            ],
            overtime_type="休息日客户现场",
        )
    ]
    return employees, punches, approvals


@pytest.mark.unit
def test_b09_场景1_加班案卷带提交时间_审批人姓名链_表单字段() -> None:
    """B-09 场景1：王旭加班单 submit_time=2026-11-27 18:00，节点 Kongzichu(2)、XuHongWei@...(2)，
    overtime_type="休息日客户现场" → 加班案卷 raw_approval_submit_time == "2026-11-27 18:00"；
    raw_approval_nodes 依次含“孔紫初”“徐宏玮”；raw_form_fields 含“休息日客户现场”。"""
    employees, punches, approvals = _b09_setup()
    res = run_five_layer_hard_rules(
        employees=employees,
        punches=punches,
        approvals=approvals,
        reports=[],
        live_quotas={e["wecom_userid"]: {"annual_h": 40.0, "comp_h": 0.0} for e in employees},
        opening_quotas={e["wecom_userid"]: {"annual_h": 40.0, "comp_h": 0.0} for e in employees},
        period_start=P_START,
        period_end=P_END,
    )
    ot = [d for d in res["dossiers"] if d.raw_evidence.raw_approval_no == "202611270001"]
    assert ot, "王旭的周末加班应生成加班案卷"
    ev = ot[0].raw_evidence
    assert ev.raw_approval_submit_time == "2026-11-27 18:00"
    assert "孔紫初" in ev.raw_approval_nodes and "徐宏玮" in ev.raw_approval_nodes
    assert ev.raw_approval_nodes.index("孔紫初") < ev.raw_approval_nodes.index("徐宏玮"), "须按审批顺序排列"
    assert "休息日客户现场" in ev.raw_form_fields


@pytest.mark.unit
def test_b09_场景2_送审消息案卷JSON含审批区间与表单字段(tmp_path: Path) -> None:
    """B-09 场景2：同上走 pipeline，打桩大模型捕获第 1 次 messages → 最后一条 user 消息里的案卷 JSON
    含 "raw_approval_range"（及其余 4 个送审字段），且文本含“休息日客户现场”。"""
    employees, punches, approvals = _b09_setup()
    captured: list[list[dict[str, Any]]] = []
    fake = _make_fake_llm()

    def _llm(messages: list[dict[str, Any]]) -> dict[str, Any]:
        captured.append(copy.deepcopy(messages))
        return fake(messages)

    _run_pipeline(tmp_path, _d(11, 30), employees, punches, approvals, llm_caller=_llm)
    assert captured, "有加班案卷时应调用大模型"
    user_msgs = [m for m in captured[0] if m.get("role") == "user"]
    assert user_msgs
    content = str(user_msgs[-1]["content"])
    for key in (
        "raw_approval_range",
        "raw_approval_submit_time",
        "raw_approval_nodes",
        "raw_service_report",
        "raw_form_fields",
    ):
        assert f'"{key}"' in content, f"送审案卷缺少字段 {key}"
    assert "休息日客户现场" in content


# ═══════════════════ B-10 只读查档工具真正可用 ═══════════════════


@pytest.mark.unit
def test_b10_场景1_未传工具箱时自动构建并能查回当天打卡地点(tmp_path: Path) -> None:
    """B-10 场景1：打桩大模型第 1 次返回 read_punch_timeline 工具调用（WangXu, 2026-11-28），第 2 次返回最终裁决 →
    第 2 次调用新增的 messages 中有一条含当天打卡地点“离岛区香港离岛”。"""
    uid = "WangXu"
    loc = "离岛区香港离岛"
    emp = _emp(uid, "王旭", company=settings.DEFAULT_COMPANY_B, department=TECH_DEPT, role="技术支持工程师")
    punches = _punches_on(uid, _weekdays(P_START))
    punches += _day_punches(uid, _d(11, 28), "09:00", "17:00", loc=loc)
    approvals = [
        _approval(
            "SP-OT-HK-1128", uid, "overtime", _dt(11, 28, 9, 0), _dt(11, 28, 17, 0), 8.0,
            sub_type="weekend", reason="香港客户现场支持",
            approver_nodes=[
                {"userid": "KongZiChu", "name": "孔紫初", "sp_status": 2},
                {"userid": "XuHongWei", "name": "徐宏玮", "sp_status": 2},
            ],
        )
    ]
    captured: list[list[dict[str, Any]]] = []
    state: dict[str, Any] = {"cases": None}

    def _llm(messages: list[dict[str, Any]]) -> dict[str, Any]:
        captured.append(copy.deepcopy(messages))
        if len(captured) == 1:
            state["cases"] = _extract_cases(messages)
            return {
                "action": "tool_call",
                "tool_name": "read_punch_timeline",
                "arguments": {"wecom_userid": uid, "date": "2026-11-28"},
            }
        return {"action": "final", "verdicts": _verdicts_for(state["cases"], lambda it: {})}

    _run_pipeline(tmp_path, _d(11, 30), [emp], punches, approvals, llm_caller=_llm)
    assert len(captured) >= 2, "工具调用后应再次调用大模型"
    first_len = len(captured[0])
    new_msgs = captured[1][first_len:]
    assert any(loc in str(m.get("content", "")) for m in new_msgs), (
        "工具结果中应含 11-28 当天打卡地点（说明工具箱已自动构建且数据来自本次传入的打卡）"
    )


@pytest.mark.unit
def test_b10_场景2_系统提示词写明工具调用格式() -> None:
    """B-10 场景2：AUDIT_SYSTEM_PROMPT 含 "tool_call" 与 "read_punch_timeline"。"""
    from attendance_audit_integration.prompts.audit_system import AUDIT_SYSTEM_PROMPT

    assert "tool_call" in AUDIT_SYSTEM_PROMPT
    assert "read_punch_timeline" in AUDIT_SYSTEM_PROMPT


# ═══════════════════ B-11 报告一致性、告警分类与防并发 ═══════════════════


@pytest.mark.unit
def test_b11_场景1_Excel逐人明细表头含日报实应(tmp_path: Path) -> None:
    """B-11 场景1：跑一次 pipeline，读取 Excel 03 表文本 → 含“日报(实/应)”。"""
    uid = "LiNa"
    emp = _emp(uid, "李娜", department="财务部", role="会计")
    res = _run_pipeline(tmp_path, _d(11, 30), [emp], _punches_on(uid, _weekdays(P_START)), [], llm_caller=None)
    sheets = _xlsx_sheet_texts(Path(res["excel_path"]))
    sheet03 = [name for name in sheets if name.startswith("03")]
    assert sheet03, f"Excel 中找不到 03 表，实际表名：{list(sheets)}"
    assert "日报(实/应)" in sheets[sheet03[0]]


@pytest.mark.unit
def test_b11_场景2_日报类告警记为missing_report且告警号不含周期编码(tmp_path: Path) -> None:
    """B-11 场景2：打桩大模型对出差案卷给黄灯、category_title="出差日报缺交待核实" →
    状态文件 open_alerts 中对应条目 alert_type == "missing_report"，alert_id 不含周期编码（如 2026-W48）。"""
    uid = "SunHao"
    emp = _emp(uid, "孙浩", company=settings.DEFAULT_COMPANY_B, department="项目部", role="项目工程师")
    punches = _punches_on(uid, [_d(11, 23), _d(11, 24), _d(11, 26), _d(11, 27)])
    punches += _day_punches(uid, _d(11, 25), "09:00", "17:30", loc="天津市滨海新区客户现场")
    approvals = [
        _approval(
            "SP-TRIP-ALERT-1125", uid, "business_trip", _dt(11, 25, 0, 0), _dt(11, 25, 23, 59), 24.0,
            reason="客户现场调试 / 天津",
        )
    ]

    def _decide(it: dict[str, Any]) -> dict[str, Any]:
        if it["employee_name"] == "孙浩":
            return {
                "light": TrafficLight.YELLOW.value,
                "category_title": "出差日报缺交待核实",
                "verdict_reason": "出差当天未见现场日报，需补交。",
                "recommended_action": "请员工补交出差当天日报。",
            }
        return {}

    state_path = tmp_path / "state" / "baseline_state.json"
    res = _run_pipeline(
        tmp_path, _d(11, 30), [emp], punches, approvals, llm_caller=_make_fake_llm(_decide), state_path=state_path
    )
    period_code = res["report"].period_code
    state = json.loads(state_path.read_text(encoding="utf-8"))
    alerts = _find_key(state, "open_alerts") or []
    mine = [a for a in alerts if str(a.get("wecom_userid", "")).lower() == uid.lower()]
    assert mine, "黄灯裁决应写入未结案告警台账"
    report_alerts = [a for a in mine if a.get("alert_type") == "missing_report"]
    assert report_alerts, f"标题含“日报”的告警应记为 missing_report，实际：{[a.get('alert_type') for a in mine]}"
    for a in report_alerts:
        assert period_code not in str(a["alert_id"])
        assert "2026-W48" not in str(a["alert_id"])


@pytest.mark.unit
def test_b11_场景3_状态锁被占用时直接跳过不出报告不发信(tmp_path: Path) -> None:
    """B-11 场景3：测试先用 fcntl.flock 对 <state_path>.lock 加排他锁，再调用 pipeline →
    返回 skipped is True 且 reason 含“正在运行”；不生成报告、不发信。"""
    uid = "LiNa"
    emp = _emp(uid, "李娜", department="财务部", role="会计")
    state_path = tmp_path / "state" / "baseline_state.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    reports_dir = tmp_path / "reports"
    lock_path = str(state_path) + ".lock"
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o644)
    send_mock = MagicMock(return_value=True)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with patch("attendance_audit_integration.mail_sender.send_html_email", send_mock):
            res = _run_pipeline(
                tmp_path,
                _d(11, 30),
                [emp],
                _punches_on(uid, _weekdays(P_START)),
                [],
                llm_caller=None,
                state_path=state_path,
                reports_dir=reports_dir,
                send_email=True,
            )
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
    assert res.get("skipped") is True
    assert "正在运行" in str(res.get("reason", ""))
    assert send_mock.call_count == 0, "锁被占用时不得发信"
    produced = [p for p in reports_dir.rglob("*") if p.is_file()] if reports_dir.exists() else []
    assert produced == [], f"锁被占用时不得生成报告文件，实际：{produced}"


# ═══════════════════ B-12 HTTP 接口鉴权；删除外部测试邮箱兜底 ═══════════════════


@pytest.fixture
def api_client(monkeypatch: pytest.MonkeyPatch):
    """FastAPI 测试客户端：不启动 lifespan；后台任务与发信全部打桩为记录器。"""
    import fastapi
    from fastapi.testclient import TestClient

    from attendance_audit_integration import main as main_mod

    bg_calls: list[Any] = []
    monkeypatch.setattr(
        fastapi.BackgroundTasks, "add_task", lambda self, func, *a, **k: bg_calls.append(func)
    )
    send_mock = MagicMock(return_value=True)
    monkeypatch.setattr(main_mod, "send_html_email", send_mock, raising=False)
    client = TestClient(main_mod.app)
    return client, send_mock, bg_calls


@pytest.mark.unit
def test_b12_场景1_未配置令牌时测试发信接口一律403(api_client, monkeypatch: pytest.MonkeyPatch) -> None:
    """B-12 场景1：ADMIN_API_TOKEN 为空，POST /test/send_email → 403（带空令牌头也 403），且不发信。"""
    client, send_mock, _ = api_client
    monkeypatch.setattr(settings, "ADMIN_API_TOKEN", "", raising=False)
    body = {"to_email": "someone@example.com"}
    r1 = client.post("/test/send_email", json=body)
    r2 = client.post("/test/send_email", json=body, headers={"X-Admin-Token": ""})
    assert r1.status_code == 403
    assert r2.status_code == 403
    assert send_mock.call_count == 0


@pytest.mark.unit
def test_b12_场景2_配置令牌后不带头403带正确头放行(api_client, monkeypatch: pytest.MonkeyPatch) -> None:
    """B-12 场景2：ADMIN_API_TOKEN="t0k"，不带头调 POST /audit/weekly → 403；错误令牌 → 403；
    带 X-Admin-Token: t0k → 非 403。"""
    client, _, bg_calls = api_client
    monkeypatch.setattr(settings, "ADMIN_API_TOKEN", "t0k", raising=False)
    r_none = client.post("/audit/weekly")
    assert r_none.status_code == 403
    r_wrong = client.post("/audit/weekly", headers={"X-Admin-Token": "wrong"})
    assert r_wrong.status_code == 403
    assert bg_calls == [], "鉴权失败时不得排入后台审计任务"
    r_ok = client.post("/audit/weekly", headers={"X-Admin-Token": "t0k"})
    assert r_ok.status_code != 403


@pytest.mark.unit
def test_b12_场景3_根路径不受鉴权影响(api_client, monkeypatch: pytest.MonkeyPatch) -> None:
    """B-12 场景3：GET / → 200（即使配置了令牌且不带头）。"""
    client, _, _ = api_client
    monkeypatch.setattr(settings, "ADMIN_API_TOKEN", "t0k", raising=False)
    assert client.get("/").status_code == 200


@pytest.mark.unit
def test_b12_场景4_daily_audit源码不含外部测试邮箱() -> None:
    """B-12 场景4：读取 services/daily_audit.py 源码 → 不含 pomeroy.com.cn。"""
    src = (Path(pkg.__file__).parent / "services" / "daily_audit.py").read_text(encoding="utf-8")
    assert "pomeroy.com.cn" not in src
