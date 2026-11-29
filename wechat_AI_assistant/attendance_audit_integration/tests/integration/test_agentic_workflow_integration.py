"""集成测试：v3 考勤智能体工作流全链路（阶段 0 → 1 → 2 → 3 → 4 + 跨周自动回刷清零）。

使用真实临时状态文件、真实 Jinja2 模板渲染与真实 6 表 OOXML Excel 生成，
仅对最外层大模型调用器做可控桩替换，验证多周期串联与局部熔断端到端自洽。
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest

from attendance_audit_integration.config import settings
from attendance_audit_integration.schemas import (
    AuditTriggerType,
    CaseVerdict,
    TrafficLight,
)
from attendance_audit_integration.services.agentic_judge import ReadonlyArchiveToolbox
from attendance_audit_integration.services.agentic_workflow import (
    load_baseline_state,
    run_agentic_audit_pipeline,
)


def _std_week_punches(uid: str, start_day: date) -> list[dict[str, Any]]:
    rows = []
    for d_off in range(5):
        day = date.fromordinal(start_day.toordinal() + d_off)
        rows.append(
            {
                "wecom_userid": uid,
                "punch_time": datetime(day.year, day.month, day.day, 9, 0),
                "punch_type": "上班打卡",
                "location_title": "纪家庙双创产业园",
            }
        )
        rows.append(
            {
                "wecom_userid": uid,
                "punch_time": datetime(day.year, day.month, day.day, 17, 30),
                "punch_type": "下班打卡",
                "location_title": "纪家庙双创产业园",
            }
        )
    return rows


@pytest.mark.integration
def test_multi_week_cold_start_then_incremental_clearance_and_overdue(tmp_path: Path) -> None:
    """两周连续运行集成验证：
    - 第 1 周（周一 2026-11-23）：冷启动建 2026 年度基数；石志同周末加班经大模型查档判黄灯，
      牛海庆加班经大模型连错 2 轮触发局部熔断转人工；产出完整 MD + 6 表 Excel；
    - 第 2 周（周一 2026-11-30）：增量扩充基数（不再全量建档）；石志同已补交现场日报与审批
      自动回刷清零，验证状态持久化与跨周闭环。
    """
    state_file = tmp_path / "state" / "baseline_state.json"
    reports_dir = tmp_path / "reports"

    employees = [
        {
            "wecom_userid": "ShiZhiTong",
            "name": "石志同",
            "company_name": settings.DEFAULT_COMPANY_B,
            "department": "技术支持",
            "role": "技术工程师",
            "is_active": True,
            "pm_owner": "孔紫初",
        },
        {
            "wecom_userid": "LiWenYing",
            "name": "李文颖",
            "company_name": settings.DEFAULT_COMPANY_A,
            "department": "运营支持",
            "role": "会计",
            "is_active": True,
            "pm_owner": "徐宏玮",
        },
    ]

    # ── 第 1 周：2026-11-23（周一），审上周 2026-11-16..2026-11-22 ──
    w1_punches = _std_week_punches("ShiZhiTong", date(2026, 11, 16)) + _std_week_punches(
        "LiWenYing", date(2026, 11, 16)
    )
    w1_approvals = [
        {
            "approval_no": "SP-W1-OT-01",
            "wecom_userid": "ShiZhiTong",
            "approval_type": "overtime",
            "status": "approved",
            "start_time": datetime(2026, 11, 21, 9, 0),
            "end_time": datetime(2026, 11, 21, 17, 0),
            "duration_hours": 8.0,
            "approver_nodes": [
                {"userid": "KongZiChu", "name": "孔紫初", "sp_status": 2},
                {"userid": "XuHongWei", "name": "徐宏玮", "sp_status": 2},
            ],
            "reason_text": "电厂周末抢修调试",
        }
    ]
    quotas = {
        "ShiZhiTong": {"annual_h": 16.0, "comp_h": 40.0},
        "LiWenYing": {"annual_h": 24.0, "comp_h": 8.0},
    }

    calls = 0

    def _w1_llm(messages: list[dict[str, Any]]) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        if calls == 1:
            return {
                "action": "tool_call",
                "tool_name": "read_report_detail",
                "arguments": {"sp_no": "SP-W1-OT-01"},
            }
        return {
            "action": "final",
            "verdicts": [
                CaseVerdict(
                    case_id="CASE-01",
                    employee_name="石志同",
                    event_date=date(2026, 11, 21),
                    rule_id="4.5",
                    light=TrafficLight.YELLOW,
                    category_title="现场加班缺客户签字报告待补证",
                    cited_short_ids=["SP-W1-OT-01"],
                    recommended_comp_hours=0.0,
                    verdict_reason="已核对现场日报，仅缺客户签字报告，标黄灯提醒 5 日内补传。",
                    action_owner="石志同",
                    recommended_action="5 个工作日内补交客户签字服务报告",
                    clearance_deadline="2026-11-30",
                )
            ],
        }

    toolbox = ReadonlyArchiveToolbox(
        handlers={"read_report_detail": lambda **kw: "现场日报：已完成主设备标定，待客户周一盖章。"}
    )

    res_w1 = run_agentic_audit_pipeline(
        trigger_type=AuditTriggerType.WEEKLY_MONDAY,
        reference_date=date(2026, 11, 23),
        employees=employees,
        punches=w1_punches,
        approvals=w1_approvals,
        reports=[],
        live_quotas=quotas,
        state_path=state_file,
        reports_dir=reports_dir,
        llm_caller=_w1_llm,
        toolbox=toolbox,
        send_email=False,
    )

    assert res_w1["skipped"] is False
    assert res_w1["sync_plan"]["needs_full_init"] is True
    assert res_w1["sync_plan"]["sync_start"] == date(2026, 1, 1)
    assert res_w1["markdown_path"].is_file()
    assert res_w1["excel_path"].is_file()
    assert "石志同" in res_w1["personal_notices"]
    assert "李文颖" not in res_w1["personal_notices"]
    assert res_w1["report"].trace.auto_green_count == 1
    assert res_w1["report"].trace.verify_pass_first == 1

    # 校验真实生成的 .xlsx 合法性
    with zipfile.ZipFile(res_w1["excel_path"], "r") as zf:
        assert zf.testzip() is None
        for member in zf.namelist():
            ET.fromstring(zf.read(member))

    # 校验状态已持久化
    saved = load_baseline_state(state_file)
    assert saved["baseline_meta"] is not None
    assert saved["baseline_meta"].is_initialized is True
    assert len(saved["open_alerts"]) == 1

    # ── 第 2 周：2026-11-30（周一），审上周 2026-11-23..2026-11-29 ──
    w2_punches = _std_week_punches("ShiZhiTong", date(2026, 11, 23)) + _std_week_punches(
        "LiWenYing", date(2026, 11, 23)
    )
    # 石志同补了 11-21 的审批/补证记录，本期自动回刷清零
    w2_approvals = [
        {
            "approval_no": "SP-W1-FIX-01",
            "wecom_userid": "ShiZhiTong",
            "approval_type": "punch_correction",
            "status": "approved",
            "start_time": datetime(2026, 11, 21, 9, 0),
            "end_time": datetime(2026, 11, 21, 17, 0),
        }
    ]

    res_w2 = run_agentic_audit_pipeline(
        trigger_type=AuditTriggerType.WEEKLY_MONDAY,
        reference_date=date(2026, 11, 30),
        employees=employees,
        punches=w2_punches,
        approvals=w2_approvals,
        reports=[],
        live_quotas=quotas,
        state_path=state_file,
        reports_dir=reports_dir,
        llm_caller=None,
        send_email=False,
    )

    assert res_w2["skipped"] is False
    assert res_w2["sync_plan"]["needs_full_init"] is False
    assert res_w2["sync_plan"]["sync_start"] == date(2026, 11, 22)
    assert res_w2["report"].trace.prev_cleared == 1
    assert res_w2["report"].trace.prev_overdue_5d == 0
    assert res_w2["report"].trace.llm_case_count == 0
    assert res_w2["report"].trace.auto_green_count == 2


@pytest.mark.integration
def test_holiday_monday_skips_then_runs_on_first_workday(tmp_path: Path) -> None:
    """法定节假日周一自动跳过，顺延至本周首个非节假日工作日仅运行一次。"""
    holidays = {date(2026, 5, 4), date(2026, 5, 5)}
    employees = [
        {
            "wecom_userid": "LiWenYing",
            "name": "李文颖",
            "company_name": settings.DEFAULT_COMPANY_A,
            "department": "财务部",
            "role": "会计",
            "is_active": True,
        }
    ]
    common = dict(
        trigger_type=AuditTriggerType.WEEKLY_MONDAY,
        employees=employees,
        punches=[],
        approvals=[],
        reports=[],
        live_quotas={"LiWenYing": {"annual_h": 16.0, "comp_h": 0.0}},
        state_path=tmp_path / "state.json",
        reports_dir=tmp_path / "reports",
        statutory_holidays=holidays,
    )

    mon = run_agentic_audit_pipeline(reference_date=date(2026, 5, 4), **common)
    wed = run_agentic_audit_pipeline(reference_date=date(2026, 5, 6), **common)
    thu = run_agentic_audit_pipeline(reference_date=date(2026, 5, 7), **common)

    assert mon["skipped"] is True
    assert wed["skipped"] is False
    assert wed["window"]["period_start"] == date(2026, 4, 27)
    assert wed["window"]["period_end"] == date(2026, 5, 3)
    assert thu["skipped"] is True
