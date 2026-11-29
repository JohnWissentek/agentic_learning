"""PDF 报告渲染与英文邮件正文单元测试。"""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

import pytest

from attendance_audit_integration.config import settings
from attendance_audit_integration.schemas import (
    AnomalyCard,
    AuditTraceSummary,
    AuditTriggerType,
    CompanySummaryRow,
    EmployeePeriodRow,
    RawEvidenceBundle,
    StandardAuditReport,
    TrafficLight,
)
from attendance_audit_integration.services.agentic_report import (
    render_english_email_body,
    render_pdf_report,
)
from attendance_audit_integration.services.agentic_workflow import (
    _fetch_live_wecom_bundle,
    run_agentic_audit_pipeline,
)


def _sample_report() -> StandardAuditReport:
    return StandardAuditReport(
        audit_year=2026,
        trigger_type=AuditTriggerType.WEEKLY_MONDAY,
        audit_type_label="每周一上周周审",
        period_code="2026-W48",
        period_start=date(2026, 11, 23),
        period_end=date(2026, 11, 29),
        baseline_as_of=date(2026, 11, 29),
        generated_at=datetime(2026, 11, 30, 9, 0, 0),
        company_summaries=[
            CompanySummaryRow(
                company_name=settings.DEFAULT_COMPANY_A,
                headcount=9,
                green_count=9,
            ),
            CompanySummaryRow(
                company_name=settings.DEFAULT_COMPANY_B,
                headcount=10,
                green_count=9,
                red_count=1,
            ),
        ],
        anomalies=[
            AnomalyCard(
                badge="🔴 红灯",
                light=TrafficLight.RED,
                employee_name="石志同",
                company_name=settings.DEFAULT_COMPANY_B,
                department="技术支持",
                event_date=date(2026, 11, 28),
                category_title="现场加班申请与日报矛盾",
                rule_id="4.5",
                evidence=RawEvidenceBundle(
                    raw_punches="09:05 外勤(酒店) / 18:10 外勤(酒店)",
                    raw_approval_no="SP-PDF-001",
                    raw_approval_type="加班申请",
                    raw_approval_status="已通过",
                    raw_approval_reason="现场调试",
                    raw_daily_report="现场停电未进厂待命",
                ),
                verdict_reason="加班申报与日报内容矛盾，暂拦停计入调休。",
                action_owner="孔紫初 / 人事",
                recommended_action="核实当天实际情况",
                clearance_deadline="2026-12-07",
            )
        ],
        employee_rows=[
            EmployeePeriodRow(
                name="石志同",
                wecom_userid="ShiZhiTong",
                company_name=settings.DEFAULT_COMPANY_B,
                dept="技术支持",
                role_tag="全职·标准坐班",
                expected_days=5.0,
                actual_days=5.0,
                status_badge="🔴 红灯",
            )
        ],
        trace=AuditTraceSummary(
            baseline_status="2026 年度基数增量扩充完成",
            punch_count=190,
            approval_count=12,
            journal_count=38,
            quota_count=19,
        ),
    )


@pytest.mark.unit
def test_render_pdf_report_creates_valid_pdf(tmp_path: Path) -> None:
    report = _sample_report()
    out_pdf = render_pdf_report(report, tmp_path / "weekly_2026-W48.pdf")
    assert out_pdf.is_file()
    raw = out_pdf.read_bytes()
    assert raw.startswith(b"%PDF-")
    assert len(raw) > 2000


@pytest.mark.unit
def test_english_email_body_mentions_pdf_attachment_and_period() -> None:
    report = _sample_report()
    html_body = render_english_email_body(report)
    assert "Weekly Attendance Audit Report" in html_body
    assert "2026-11-23" in html_body and "2026-11-29" in html_body
    assert "PDF" in html_body
    assert "please refer to the attached PDF report" in html_body
    assert "Read-Only Audit Mode" in html_body


@pytest.mark.unit
def test_workflow_email_sends_english_body_with_pdf_first_attachment(tmp_path: Path) -> None:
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
    captured: dict = {}

    def _fake_send(subject, html_content, to_email, cc_list=None, attachments=None):
        captured["subject"] = subject
        captured["html_content"] = html_content
        captured["attachments"] = attachments
        return True

    with patch("attendance_audit_integration.mail_sender.send_html_email", side_effect=_fake_send):
        res = run_agentic_audit_pipeline(
            trigger_type=AuditTriggerType.WEEKLY_MONDAY,
            reference_date=date(2026, 11, 30),
            employees=employees,
            punches=[],
            approvals=[],
            reports=[],
            live_quotas={"LiWenYing": {"annual_h": 16.0, "comp_h": 0.0}},
            state_path=tmp_path / "state.json",
            reports_dir=tmp_path / "reports",
            send_email=True,
        )

    assert res["emails_sent"] == 1
    assert res["pdf_path"].is_file()
    assert "Attendance Audit Report" in captured["subject"]
    assert "please refer to the attached PDF report" in captured["html_content"]
    assert captured["attachments"][0] == res["pdf_path"]
    assert captured["attachments"][0].suffix == ".pdf"
    assert captured["attachments"][1] == res["excel_path"]


@pytest.mark.unit
def test_fetch_live_wecom_bundle_extracts_nested_vacation_quota_dicts() -> None:
    """回归测试：企微假期接口解析结果为 {id: {remaining_hours, ...}} 嵌套字典，不能直接 float(dict)。"""
    employees = [{"wecom_userid": "WangXu", "name": "王旭"}]
    fake_quota = [
        {"id": settings.WECOM_VACATION_ID_ANNUAL, "leftduration": 36000},
        {"id": settings.WECOM_VACATION_ID_COMPENSATORY, "leftduration": 790200},
    ]
    with (
        patch("attendance_audit_integration.services.agentic_workflow.wecom_client.fetch_punches", return_value=[]),
        patch("attendance_audit_integration.services.agentic_workflow.wecom_client.fetch_approval_ids", return_value=[]),
        patch("attendance_audit_integration.services.agentic_workflow.wecom_client.fetch_daily_reports", return_value=[]),
        patch(
            "attendance_audit_integration.services.agentic_workflow.wecom_client.fetch_user_vacation_quota",
            return_value=fake_quota,
        ),
    ):
        _, _, _, live_quotas = _fetch_live_wecom_bundle(
            employees=employees,
            sync_start=date(2026, 11, 23),
            sync_end=date(2026, 11, 29),
            journal_start=date(2026, 11, 23),
        )

    assert live_quotas["WangXu"]["annual_h"] == 10.0
    assert live_quotas["WangXu"]["comp_h"] == 219.5


@pytest.mark.unit
def test_coerce_verdicts_normalizes_scalar_short_id_and_uppercase_light() -> None:
    """回归测试：大模型偶发把单条单号返回为字符串或大写灯号时应自动规范化。"""
    from attendance_audit_integration.services.agentic_judge import _coerce_verdicts

    verdicts = _coerce_verdicts(
        [
            {
                "case_id": "CASE-001",
                "employee_name": "石志同",
                "event_date": "2026-11-28",
                "rule_id": "4.5",
                "light": "YELLOW",
                "category_title": "跨周末驻地休息待核定",
                "cited_short_ids": "202611210003",
                "recommended_comp_hours": None,
                "verdict_reason": "需人工核定",
            }
        ]
    )
    assert len(verdicts) == 1
    assert verdicts[0].light == TrafficLight.YELLOW
    assert verdicts[0].cited_short_ids == ["202611210003"]
    assert verdicts[0].recommended_comp_hours == 0.0


@pytest.mark.unit
def test_inactive_employees_excluded_and_test_mode_only_sends_to_john(tmp_path: Path) -> None:
    """已离职员工不入统计；在线测试期 TEST_MODE=True 严格只发 john.xu@palmarytech.com 且零抄送。"""
    employees = [
        {
            "wecom_userid": "WangNan",
            "name": "王楠",
            "company_name": settings.DEFAULT_COMPANY_A,
            "department": "项目部",
            "role": "项目经理",
            "status": "active",
        },
        {
            "wecom_userid": "LiuYe",
            "name": "刘页",
            "company_name": settings.DEFAULT_COMPANY_A,
            "department": "技术部",
            "role": "技术工程师",
            "status": "inactive",
        },
    ]
    captured: dict = {}

    def _fake_send(subject, html_content, to_email, cc_list=None, attachments=None):
        captured["to_email"] = to_email
        captured["cc_list"] = cc_list
        return True

    old_test_mode = settings.TEST_MODE
    old_test_rcpt = settings.TEST_RECIPIENT_EMAIL
    try:
        settings.TEST_MODE = True
        settings.TEST_RECIPIENT_EMAIL = "john.xu@palmarytech.com"
        with patch("attendance_audit_integration.mail_sender.send_html_email", side_effect=_fake_send):
            res = run_agentic_audit_pipeline(
                trigger_type=AuditTriggerType.WEEKLY_MONDAY,
                reference_date=date(2026, 11, 30),
                employees=employees,
                punches=[],
                approvals=[],
                reports=[],
                live_quotas={"WangNan": {"annual_h": 17.0, "comp_h": 13.5}},
                state_path=tmp_path / "state.json",
                reports_dir=tmp_path / "reports",
                send_email=True,
            )
    finally:
        settings.TEST_MODE = old_test_mode
        settings.TEST_RECIPIENT_EMAIL = old_test_rcpt

    names = [r.name for r in res["report"].employee_rows]
    assert names == ["王楠"]
    assert "刘页" not in names
    assert captured["to_email"] == "john.xu@palmarytech.com"
    assert captured["cc_list"] == []


@pytest.mark.unit
def test_clean_rich_text_strips_wecom_html_tags() -> None:
    """企微日报富文本中的 <div>/<br /> 标签应被清理干净。"""
    from attendance_audit_integration.services.agentic_report import _clean_rich_text

    raw = "<div>客户名称：香港垃圾焚烧发电厂</div><div>客户地点：香港荃湾区</div><br />现场调试完成"
    cleaned = _clean_rich_text(raw)
    assert "<div>" not in cleaned
    assert "<br" not in cleaned
    assert "客户地点：香港荃湾区" in cleaned
    assert "现场调试完成" in cleaned
