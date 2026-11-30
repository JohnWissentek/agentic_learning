"""现网实弹试跑 5 大真 Bug 回归测试（防复发）。"""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pytest

from attendance_audit_integration.config import settings
from attendance_audit_integration.schemas import AuditTriggerType
from attendance_audit_integration.services.agentic_baseline import (
    refresh_open_alerts,
    run_five_layer_hard_rules,
)
from attendance_audit_integration.services.agentic_workflow import run_agentic_audit_pipeline


@pytest.mark.unit
def test_wecom_missed_punch_placeholder_not_counted_as_attendance() -> None:
    """Bug 1 回归：企微 exception_type='未打卡' 占位行（08:30/17:00）绝不能被当成真实满勤打卡。"""
    employees = [
        {
            "wecom_userid": "LvXuDong",
            "name": "吕旭东",
            "company_name": settings.DEFAULT_COMPANY_A,
            "role": "销售经理",
            "status": "active",
        }
    ]
    fake_placeholders = []
    for d in range(23, 28):
        fake_placeholders.append(
            {
                "wecom_userid": "Lvxudong",
                "punch_time": datetime(2026, 11, d, 8, 30),
                "punch_type": "上班打卡",
                "exception_type": "未打卡",
            }
        )
        fake_placeholders.append(
            {
                "wecom_userid": "Lvxudong",
                "punch_time": datetime(2026, 11, d, 17, 0),
                "punch_type": "下班打卡",
                "exception_type": "未打卡",
            }
        )

    res = run_five_layer_hard_rules(
        employees=employees,
        punches=fake_placeholders,
        approvals=[],
        reports=[],
        live_quotas={"LvXuDong": {"annual_h": 88.0, "comp_h": 11.0}},
        opening_quotas={"LvXuDong": {"annual_h": 88.0, "comp_h": 11.0}},
        period_start=date(2026, 11, 23),
        period_end=date(2026, 11, 29),
    )
    row = res["employee_rows"][0]
    assert row.actual_days == 0.0
    assert row.suspected_absent_days == 5.0


@pytest.mark.unit
def test_cross_week_business_trip_overlap_days_punches_and_reports() -> None:
    """Bug 2 回归：跨周出差（11-22~11-28）必纳入本期重叠 6 天，不按 24h÷8 错算，且带全日报与 0 打卡提示。"""
    employees = [
        {
            "wecom_userid": "LvXuDong",
            "name": "吕旭东",
            "company_name": settings.DEFAULT_COMPANY_A,
            "role": "销售经理",
            "status": "active",
        }
    ]
    approvals = [
        {
            "approval_no": "202611220001",
            "wecom_userid": "Lvxudong",
            "approval_type": "business_trip",
            "status": "approved",
            "start_time": datetime(2026, 11, 22, 0, 0),
            "end_time": datetime(2026, 11, 28, 12, 0),
            "duration_hours": 168.0,
            "reason_text": "技术服务 / 香港",
        }
    ]
    reports = [
        {
            "wecom_userid": "Lvxudong",
            "report_date": date(2026, 11, 23),
            "template_id": settings.WECOM_JOURNAL_TEMPLATES["general_daily_report"],
            "work_summary": "日常联系客户",
        }
    ]
    res = run_five_layer_hard_rules(
        employees=employees,
        punches=[],
        approvals=approvals,
        reports=reports,
        live_quotas={"LvXuDong": {"annual_h": 88.0, "comp_h": 11.0}},
        opening_quotas={"LvXuDong": {"annual_h": 88.0, "comp_h": 11.0}},
        period_start=date(2026, 11, 23),
        period_end=date(2026, 11, 29),
    )
    row = res["employee_rows"][0]
    assert row.trip_days == 6.0  # 11-23..11-28 共 6 天，绝不是 168/8=21 天
    assert len(res["dossiers"]) == 1
    ev = res["dossiers"][0].raw_evidence
    assert "真实有效打卡 0 次" in ev.raw_punches
    assert "日常联系客户" in ev.raw_daily_report
    assert "其中现场专用汇报 0 份" in ev.raw_daily_report


@pytest.mark.unit
def test_overtime_merges_all_same_day_reports_and_flags_punch_span_shortfall() -> None:
    """Bug 3 回归：同日多份汇报全部合并（不丢第 2 份），且打卡跨度短于审批时长 >=1h 触发规则 6.4 提示。"""
    employees = [
        {
            "wecom_userid": "WangXu",
            "name": "王旭",
            "company_name": settings.DEFAULT_COMPANY_B,
            "role": "技术工程师",
            "status": "active",
        }
    ]
    punches = [
        {
            "wecom_userid": "WangXu",
            "punch_time": datetime(2026, 11, 28, 10, 36),
            "punch_type": "上班打卡",
            "location_title": "离岛区香港离岛",
        },
        {
            "wecom_userid": "WangXu",
            "punch_time": datetime(2026, 11, 28, 17, 9),
            "punch_type": "下班打卡",
            "location_title": "离岛区香港离岛",
        },
    ]
    approvals = [
        {
            "approval_no": "202611280001",
            "wecom_userid": "WangXu",
            "approval_type": "overtime",
            "status": "approved",
            "start_time": datetime(2026, 11, 28, 9, 0),
            "end_time": datetime(2026, 11, 28, 17, 0),
            "duration_hours": 8.0,
            "reason_text": "香港垃圾焚烧发电厂声波测温调试",
            "approver_nodes": [
                {"userid": "KongZiChu", "name": "孔紫初", "sp_status": 2},
                {"userid": "XuHongWei", "name": "徐宏玮", "sp_status": 2},
            ],
        }
    ]
    reports = [
        {
            "wecom_userid": "WangXu",
            "report_date": date(2026, 11, 28),
            "template_id": settings.WECOM_JOURNAL_TEMPLATES["field_service_report"],
            "is_service_report": True,
            "is_customer_signed": False,
            "work_summary": "设备调试服务记录",
        },
        {
            "wecom_userid": "WangXu",
            "report_date": date(2026, 11, 28),
            "template_id": settings.WECOM_JOURNAL_TEMPLATES["field_daily_report"],
            "is_service_report": False,
            "work_summary": "客户地点：香港荃湾区；完成温度配置",
        },
    ]
    res = run_five_layer_hard_rules(
        employees=employees,
        punches=punches,
        approvals=approvals,
        reports=reports,
        live_quotas={"WangXu": {"annual_h": 58.0, "comp_h": 219.5}},
        opening_quotas={"WangXu": {"annual_h": 58.0, "comp_h": 219.5}},
        period_start=date(2026, 11, 23),
        period_end=date(2026, 11, 29),
    )
    assert len(res["dossiers"]) == 1
    d = res["dossiers"][0]
    assert "6.4" in d.rule_candidates
    assert "规则6.4客观实测" in d.raw_evidence.raw_punches
    assert "设备调试服务记录" in d.raw_evidence.raw_daily_report
    assert "香港荃湾区" in d.raw_evidence.raw_daily_report
    assert "无客户签字" in d.raw_evidence.raw_service_report


@pytest.mark.unit
def test_conflict_alert_cannot_self_clear_with_same_approval_no() -> None:
    """Bug 4 回归：由某张已批加班/出差单触发的核验黄灯，绝不能被同一张单号自己清零。"""
    open_alerts = [
        {
            "alert_id": "ALT-2026-W48-王旭-2026-11-28-202611280001",
            "wecom_userid": "WangXu",
            "employee_name": "王旭",
            "event_date": date(2026, 11, 28),
            "created_date": date(2026, 11, 30),
            "alert_type": "conflict_or_verify",
            "source_approval_no": "202611280001",
        }
    ]
    fresh_approvals = [
        {
            "approval_no": "202611280001",
            "wecom_userid": "WangXu",
            "approval_type": "overtime",
            "status": "approved",
            "start_time": datetime(2026, 11, 28, 9, 0),
            "end_time": datetime(2026, 11, 28, 17, 0),
        }
    ]
    refreshed = refresh_open_alerts(
        open_alerts=open_alerts,
        fresh_approvals=fresh_approvals,
        fresh_reports=[],
        as_of_date=date(2026, 12, 1),
    )
    assert len(refreshed["cleared"]) == 0
    assert len(refreshed["still_open"]) == 1


@pytest.mark.unit
def test_option_a_missing_daily_reports_reported_in_section3_and_section4(tmp_path: Path) -> None:
    """Bug 5 / 方式 A 回归：陈晞全周缺 5 份日常日报，台账显示 0/5 且进板块四名单，不刷屏板块二。"""
    employees = [
        {
            "wecom_userid": "ChenXi",
            "name": "陈晞",
            "company_name": settings.DEFAULT_COMPANY_A,
            "role": "采购",
            "status": "active",
        }
    ]
    punches = []
    for d in range(23, 28):
        punches.append({"wecom_userid": "ChenXi", "punch_time": datetime(2026, 11, d, 9, 55), "punch_type": "上班打卡"})
        punches.append({"wecom_userid": "ChenXi", "punch_time": datetime(2026, 11, d, 18, 30), "punch_type": "下班打卡"})

    res = run_agentic_audit_pipeline(
        trigger_type=AuditTriggerType.WEEKLY_MONDAY,
        reference_date=date(2026, 11, 30),
        employees=employees,
        punches=punches,
        approvals=[],
        reports=[],
        live_quotas={"ChenXi": {"annual_h": 74.1, "comp_h": 0.0}},
        state_path=tmp_path / "state.json",
        reports_dir=tmp_path / "reports",
        send_email=False,
    )
    report = res["report"]
    row = report.employee_rows[0]
    assert row.expected_reports == 5
    assert row.actual_reports == 0
    assert len(report.anomalies) == 0  # 方式 A：坐班缺日报不刷屏板块二
    assert any("陈晞" in item and "应交 5 天 / 实交 0 天" in item for item in report.missing_daily_reports)
    md_text = res["markdown_path"].read_text(encoding="utf-8")
    assert "0/5" in md_text
    assert "本周缺交日常工作日报名单" in md_text
    assert res["pdf_path"].is_file()


@pytest.mark.unit
def test_pdf_renders_ultra_long_multi_day_trip_card_without_layout_error(tmp_path: Path) -> None:
    """回归测试：多天出差累计 5000 字长日报卡片在 ReportLab 中必须平稳分页，绝不报 LayoutError。"""
    from attendance_audit_integration.schemas import (
        AnomalyCard,
        AuditTraceSummary,
        RawEvidenceBundle,
        StandardAuditReport,
        TrafficLight,
    )
    from attendance_audit_integration.services.agentic_report import render_pdf_report

    huge_report = "香港垃圾焚烧发电厂调试记录，包含多日测量数据与沟通明细。" * 200
    report = StandardAuditReport(
        audit_year=2026,
        trigger_type=AuditTriggerType.WEEKLY_MONDAY,
        audit_type_label="每周一上周周审",
        period_code="2026-W48",
        period_start=date(2026, 11, 23),
        period_end=date(2026, 11, 29),
        baseline_as_of=date(2026, 11, 29),
        generated_at=datetime(2026, 11, 30, 9, 0),
        anomalies=[
            AnomalyCard(
                badge="🟡 黄灯",
                light=TrafficLight.YELLOW,
                employee_name="王旭",
                company_name=settings.DEFAULT_COMPANY_B,
                department="技术工程师",
                event_date=date(2026, 11, 23),
                category_title="多天出差超长日报核查",
                rule_id="5.3",
                evidence=RawEvidenceBundle(
                    raw_punches="08:33 离岛区香港离岛 " * 60,
                    raw_approval_no="202611210002",
                    raw_approval_type="出差申请",
                    raw_approval_status="已通过",
                    raw_approval_reason="香港电厂调试",
                    raw_daily_report=huge_report,
                ),
                verdict_reason="核验多天出差打卡与日报。",
                action_owner="主管",
                recommended_action="请核实。",
            )
        ],
        trace=AuditTraceSummary(baseline_status="ok"),
    )
    out = render_pdf_report(report, tmp_path / "long_card.pdf")
    assert out.is_file()
    assert out.read_bytes().startswith(b"%PDF-")


@pytest.mark.unit
def test_batch_judgement_splits_dossiers_into_chunks_and_aggregates_counts() -> None:
    """分包送审测试：8 件案卷按每批 5 件切分为 5+3 两批，累计统计 100% 准确。"""
    import json
    from attendance_audit_integration.schemas import CaseDossier, RawEvidenceBundle, TrafficLight
    from attendance_audit_integration.services.agentic_judge import (
        run_agentic_judgement_with_verification,
    )

    dossiers = [
        CaseDossier(
            case_id=f"CASE-{i:02d}",
            employee_name="王旭",
            wecom_userid="WangXu",
            company_name=settings.DEFAULT_COMPANY_B,
            department="技术部",
            role="技术工程师",
            event_date=date(2026, 11, 23),
            rule_candidates=["5.2"],
            available_short_ids=[f"CASE-{i:02d}", f"SP-{i:02d}"],
            raw_evidence=RawEvidenceBundle(raw_approval_no=f"SP-{i:02d}"),
        )
        for i in range(1, 9)
    ]
    batch_sizes_seen: list[int] = []

    def _fake_llm(messages):
        payload_text = messages[-1]["content"].split("：\n", 1)[1]
        items = json.loads(payload_text)
        batch_sizes_seen.append(len(items))
        return {
            "action": "final",
            "verdicts": [
                {
                    "case_id": it["case_id"],
                    "employee_name": it["employee_name"],
                    "event_date": it["event_date"],
                    "rule_id": "5.2",
                    "light": TrafficLight.YELLOW.value,
                    "category_title": "核实出差",
                    "cited_short_ids": [it["raw_approval_no"]],
                    "verdict_reason": "需人工核实。",
                    "action_owner": "主管",
                    "recommended_action": "请核实。",
                }
                for it in items
            ],
        }

    res = run_agentic_judgement_with_verification(
        dossiers=dossiers,
        llm_caller=_fake_llm,
        batch_size=5,
    )
    assert batch_sizes_seen == [5, 3]
    assert len(res["verdicts"]) == 8
    assert res["verify_pass_first"] == 8
    assert res["llm_calls"] == 2


@pytest.mark.unit
def test_bailian_streaming_caller_reassembles_sse_chunks() -> None:
    """流式心跳看门狗测试：SSE 分帧流式返回能正确拼接 JSON 并剥离代码块。"""
    import json
    from unittest.mock import MagicMock, patch
    from attendance_audit_integration.services.agentic_judge import BailianOpenAICaller

    sse_lines = [
        'data: {"choices":[{"delta":{"content":"```json\\n{\\"action\\":\\"final\\","}}]}',
        'data: {"choices":[{"delta":{"content":"\\"verdicts\\":[]}\\n```"}}]}',
        "data: [DONE]",
    ]
    fake_resp = MagicMock()
    fake_resp.raise_for_status.return_value = None
    fake_resp.iter_lines.return_value = iter(sse_lines)
    fake_resp.__enter__.return_value = fake_resp
    fake_resp.__exit__.return_value = False

    fake_client = MagicMock()
    fake_client.stream.return_value = fake_resp
    fake_client.__enter__.return_value = fake_client
    fake_client.__exit__.return_value = False

    captured_kwargs = {}

    def _capture_stream(method, url, **kwargs):
        captured_kwargs["method"] = method
        captured_kwargs["url"] = url
        captured_kwargs["json"] = kwargs.get("json")
        return fake_resp

    fake_client.stream.side_effect = _capture_stream

    caller = BailianOpenAICaller(
        api_key="test-key",
        model="qwen3.8-max",
        stream=True,
        chunk_timeout_seconds=35.0,
        heartbeat_interval_seconds=0.0,
    )
    with patch("attendance_audit_integration.services.agentic_judge.httpx.Client", return_value=fake_client):
        result = caller([{"role": "user", "content": "test json"}])

    assert result == {"action": "final", "verdicts": []}
    assert captured_kwargs["json"]["stream"] is True
    assert captured_kwargs["json"]["enable_thinking"] is False
