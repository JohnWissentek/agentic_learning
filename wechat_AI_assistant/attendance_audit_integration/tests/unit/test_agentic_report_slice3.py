"""Slice 3 独立黑盒契约测试：阶段 4 固定 5 板块标准报表装配、Markdown/6 表 Excel 渲染与角色隔离。

严格基于红区契约（schemas.py / config.py / agentic_report.py 公开签名）与
docs/report_templates/REPORT_TEMPLATE_SPEC.md 及 5 条中文验收场景编写。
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
    AnomalyCard,
    AuditTraceSummary,
    AuditTriggerType,
    CaseDossier,
    CaseVerdict,
    CompBacklogRow,
    CompanySummaryRow,
    EmployeePeriodRow,
    QuotaDiffRow,
    RawEvidenceBundle,
    StandardAuditReport,
    TrafficLight,
)
from attendance_audit_integration.services.agentic_report import (
    assemble_standard_report,
    filter_employee_personal_notices,
    render_excel_report,
    render_markdown_report,
)

COMPANY_PALMARY = settings.DEFAULT_COMPANY_A
COMPANY_WISSENTEK = settings.DEFAULT_COMPANY_B

EXPECTED_FIVE_SECTIONS = [
    "一、本期总览看板",
    "二、高优先级异常案卷明细",
    "三、全员逐人明细台账",
    "四、管理层与人事专项提示",
    "五、数据同步与客观验钞留痕附录",
]

EXPECTED_SIX_SHEET_NAMES = [
    "01_本期总览看板",
    "02_异常案卷与原始证据",
    "03_逐人明细_帕莫瑞",
    "04_逐人明细_维恩科仪",
    "05_管理层与人事专项提示",
    "06_数据与验钞留痕",
]

NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_REL_DOC = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_REL_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"


# ---------------------------------------------------------------------------
# 测试夹具与 OOXML 解析辅助函数（纯标准库，不依赖特定 Excel 写入库实现）
# ---------------------------------------------------------------------------


def _build_rich_inputs() -> dict[str, Any]:
    """构造覆盖双主体、4 级异常排序、绿灯排除、超 32h 与对账差异的完整输入集。"""
    employee_rows = [
        # 帕莫瑞（2 人）：陈晞全绿灯（但在超 32h 名单内），刘家明黄灯
        EmployeePeriodRow(
            name="陈晞",
            wecom_userid="ChenXi",
            company_name=COMPANY_PALMARY,
            dept="业务支持和资源管理部",
            role_tag="运营支持",
            expected_days=5.0,
            actual_days=5.0,
            ot_weekday_h=3.0,
            ot_weekend_h=0.0,
            ot_holiday_h=0.0,
            trip_days=0.5,
            subsidy_yuan=100.0,
            meal_yuan=50.0,
            high_temp_yuan=0.0,
            expected_annual_h=24.0,
            live_annual_h=24.0,
            expected_comp_h=44.0,
            live_comp_h=44.0,
            status_badge="🟢 正常",
        ),
        EmployeePeriodRow(
            name="刘家明",
            wecom_userid="LiuJiaMing",
            company_name=COMPANY_PALMARY,
            dept="销售部",
            role_tag="销售经理",
            expected_days=5.0,
            actual_days=4.5,
            ot_weekday_h=0.0,
            ot_weekend_h=4.0,
            ot_holiday_h=0.0,
            trip_days=1.0,
            subsidy_yuan=100.0,
            meal_yuan=50.0,
            high_temp_yuan=0.0,
            expected_annual_h=16.0,
            live_annual_h=16.0,
            expected_comp_h=0.0,
            live_comp_h=0.0,
            status_badge="🟡 黄灯",
        ),
        # 维恩科仪（4 人）：李文颖绿灯裁决，石志同红灯，牛海庆熔断转人工，赵勇成超 5 日遗留
        EmployeePeriodRow(
            name="李文颖",
            wecom_userid="LiWenYing",
            company_name=COMPANY_WISSENTEK,
            dept="产品开发与技术支持部",
            role_tag="研发工程师",
            expected_days=5.0,
            actual_days=5.0,
            ot_weekday_h=2.0,
            ot_weekend_h=0.0,
            ot_holiday_h=0.0,
            trip_days=0.0,
            subsidy_yuan=0.0,
            meal_yuan=0.0,
            high_temp_yuan=0.0,
            expected_annual_h=24.0,
            live_annual_h=24.0,
            expected_comp_h=8.0,
            live_comp_h=8.0,
            status_badge="🟢 正常",
        ),
        EmployeePeriodRow(
            name="石志同",
            wecom_userid="ShiZhiTong",
            company_name=COMPANY_WISSENTEK,
            dept="产品开发与技术支持部",
            role_tag="技术支持工程师",
            expected_days=5.0,
            actual_days=5.0,
            ot_weekday_h=3.0,
            ot_weekend_h=8.0,
            ot_holiday_h=8.0,
            trip_days=2.0,
            subsidy_yuan=400.0,
            meal_yuan=100.0,
            high_temp_yuan=100.0,
            expected_annual_h=16.0,
            live_annual_h=16.0,
            expected_comp_h=40.0,
            live_comp_h=48.0,
            status_badge="🔴 红灯",
        ),
        EmployeePeriodRow(
            name="牛海庆",
            wecom_userid="NiuHaiQing",
            company_name=COMPANY_WISSENTEK,
            dept="产品开发与技术支持部",
            role_tag="技术支持工程师",
            expected_days=5.0,
            actual_days=5.0,
            ot_weekday_h=0.0,
            ot_weekend_h=0.0,
            ot_holiday_h=0.0,
            trip_days=1.0,
            subsidy_yuan=200.0,
            meal_yuan=50.0,
            high_temp_yuan=0.0,
            expected_annual_h=16.0,
            live_annual_h=16.0,
            expected_comp_h=16.0,
            live_comp_h=16.0,
            status_badge="🔧 转人工",
        ),
        EmployeePeriodRow(
            name="赵勇成",
            wecom_userid="ZhaoYongCheng",
            company_name=COMPANY_WISSENTEK,
            dept="产品开发与技术支持部",
            role_tag="技术支持工程师",
            expected_days=3.0,
            actual_days=3.0,
            ot_weekday_h=0.0,
            ot_weekend_h=0.0,
            ot_holiday_h=0.0,
            trip_days=0.0,
            subsidy_yuan=0.0,
            meal_yuan=0.0,
            high_temp_yuan=0.0,
            expected_annual_h=8.0,
            live_annual_h=8.0,
            expected_comp_h=12.0,
            live_comp_h=12.0,
            status_badge="⚠️ 超5日遗留",
        ),
    ]

    ev_red = RawEvidenceBundle(
        raw_punches="09:05 外勤打卡(华电电厂) / 17:10 外勤打卡(酒店附近)",
        raw_approval_no="202611270088",
        raw_approval_type="加班申请",
        raw_approval_status="已通过",
        raw_approval_submit_time="2026-11-27 18:30",
        raw_approval_range="2026-11-28 09:00 ~ 17:00（8h）",
        raw_approval_nodes="孔紫初(已通过) → 徐宏玮(已通过)",
        raw_approval_reason="周六现场全天调试磨煤机传感器",
        raw_daily_report="现场日报摘录：周六上午抵达酒店待命，现场停工未施工",
        raw_service_report="未提交客户签字服务报告",
        raw_morning_brief="晨会提及：石志同电厂待命等待业主通知",
    )
    ev_yellow = RawEvidenceBundle(
        raw_punches="09:12 办公打卡(纪家庙双创产业园) / 缺下班卡",
        raw_approval_no="202611260041",
        raw_approval_type="外出申请",
        raw_approval_status="已通过",
        raw_approval_submit_time="2026-11-26 14:15",
        raw_approval_range="2026-11-26 14:30 ~ 18:00",
        raw_approval_nodes="杨丽丽(已通过)",
        raw_approval_reason="拜访北京客户沟通标书细节，返程忘记补卡",
        raw_daily_report="每日日报摘录：下午外出见客户，沟通合同条款",
        raw_service_report="不适用",
        raw_morning_brief="无",
    )
    ev_manual = RawEvidenceBundle(
        raw_punches="08:50 外勤打卡(电厂检修间) / 18:20 外勤打卡(电厂大门)",
        raw_approval_no="202611250099",
        raw_approval_type="出差申请",
        raw_approval_status="已通过",
        raw_approval_submit_time="2026-11-24 10:00",
        raw_approval_range="2026-11-25 08:30 ~ 18:30",
        raw_approval_nodes="孔紫初(已通过) → 徐宏玮(已通过)",
        raw_approval_reason="现场高温环境抢修并协助客户验收",
        raw_daily_report="现场日报摘录：上午室内控制室调试，下午室外锅炉区接线",
        raw_service_report="已附客户签字照片 1 张",
        raw_morning_brief="晨会提及：牛海庆赴电厂处理紧急故障",
    )
    ev_green = RawEvidenceBundle(
        raw_punches="08:55 办公打卡(纪家庙双创产业园) / 17:40 办公打卡(纪家庙双创产业园)",
        raw_approval_no="202611240012",
        raw_approval_type="加班申请",
        raw_approval_status="已通过",
        raw_approval_submit_time="2026-11-24 17:35",
        raw_approval_range="2026-11-24 18:00 ~ 20:00",
        raw_approval_nodes="王楠(已通过)",
        raw_approval_reason="版本发布前联调修复",
        raw_daily_report="研发日报摘录：完成联调并提交代码",
        raw_service_report="不适用",
        raw_morning_brief="无",
    )
    ev_overdue = RawEvidenceBundle(
        raw_punches="09:00 办公打卡(纪家庙双创产业园) / 缺下班卡",
        raw_approval_no="无对应已批单据",
        raw_approval_type="补卡缺失",
        raw_approval_status="未提交",
        raw_approval_submit_time="—",
        raw_approval_range="2026-11-16 09:00 ~ 17:30",
        raw_approval_nodes="—",
        raw_approval_reason="上期缺下班卡，超 5 工作日未补单",
        raw_daily_report="未提交",
        raw_service_report="不适用 / 未提交",
        raw_morning_brief="无",
    )

    dossiers = [
        CaseDossier(
            case_id="CASE-MANUAL",
            employee_name="牛海庆",
            wecom_userid="NiuHaiQing",
            company_name=COMPANY_WISSENTEK,
            department="产品开发与技术支持部",
            role="技术支持工程师",
            event_date=date(2026, 11, 25),
            rule_candidates=["4.2.3"],
            available_short_ids=["P01", "A01", "R01"],
            raw_evidence=ev_manual,
        ),
        CaseDossier(
            case_id="CASE-YELLOW",
            employee_name="刘家明",
            wecom_userid="LiuJiaMing",
            company_name=COMPANY_PALMARY,
            department="销售部",
            role="销售经理",
            is_sales_excluded=True,
            event_date=date(2026, 11, 26),
            rule_candidates=["3.1.1"],
            available_short_ids=["P02", "A02", "R02"],
            raw_evidence=ev_yellow,
        ),
        CaseDossier(
            case_id="CASE-GREEN",
            employee_name="李文颖",
            wecom_userid="LiWenYing",
            company_name=COMPANY_WISSENTEK,
            department="产品开发与技术支持部",
            role="研发工程师",
            event_date=date(2026, 11, 24),
            rule_candidates=["4.1"],
            available_short_ids=["P03", "A03", "R03"],
            raw_evidence=ev_green,
        ),
        CaseDossier(
            case_id="CASE-RED",
            employee_name="石志同",
            wecom_userid="ShiZhiTong",
            company_name=COMPANY_WISSENTEK,
            department="产品开发与技术支持部",
            role="技术支持工程师",
            event_date=date(2026, 11, 28),
            rule_candidates=["4.5"],
            available_short_ids=["P04", "A04", "R04"],
            raw_evidence=ev_red,
        ),
    ]

    # 刻意乱序传入：MANUAL_REVIEW → YELLOW → GREEN → RED，检验排序与绿灯过滤
    verdicts = [
        CaseVerdict(
            case_id="CASE-MANUAL",
            employee_name="牛海庆",
            event_date=date(2026, 11, 25),
            rule_id="4.2.3",
            light=TrafficLight.MANUAL_REVIEW,
            category_title="验钞熔断·室内外高温判定转人工直审",
            cited_short_ids=["P01", "A01", "R01"],
            verdict_reason="连续两轮验钞未通过，转人事与主管人工复核室外高温补贴资格。",
            action_owner="人事 / 孔紫初",
            recommended_action="核实当天室外作业时长后人工确认高温补助",
            clearance_deadline="2026-12-07",
        ),
        CaseVerdict(
            case_id="CASE-YELLOW",
            employee_name="刘家明",
            event_date=date(2026, 11, 26),
            rule_id="3.1.1",
            light=TrafficLight.YELLOW,
            category_title="外出缺下班卡待补证",
            cited_short_ids=["P02", "A02"],
            verdict_reason="下午外出拜访客户但缺少返程下班卡，需补充说明或补卡审批。",
            action_owner="刘家明",
            recommended_action="5 个工作日内在企微补交打卡补卡审批",
            clearance_deadline="2026-12-07",
        ),
        CaseVerdict(
            case_id="CASE-GREEN",
            employee_name="李文颖",
            event_date=date(2026, 11, 24),
            rule_id="4.1",
            light=TrafficLight.GREEN,
            category_title="常规加班核验通过",
            cited_short_ids=["P03", "A03", "R03"],
            verdict_reason="打卡、加班审批与研发日报三方一致，绿灯放行。",
            action_owner="无",
            recommended_action="无需人工处理",
            clearance_deadline="",
        ),
        CaseVerdict(
            case_id="CASE-RED",
            employee_name="石志同",
            event_date=date(2026, 11, 28),
            rule_id="4.5",
            light=TrafficLight.RED,
            category_title="加班申报与现场日报矛盾",
            cited_short_ids=["P04", "A04", "R04"],
            verdict_reason="申请 8h 现场调试加班，但现场日报显示全天酒店待命未施工。",
            action_owner="孔紫初 / 徐宏玮",
            recommended_action="复核是否改为客观待命 50 元饭补并撤销 8h 调休",
            clearance_deadline="2026-12-07",
        ),
    ]

    comp_over_32h = [
        CompBacklogRow(
            name="陈晞",
            company=COMPANY_PALMARY,
            dept="业务支持和资源管理部",
            balance_h=44.0,
            balance_days=5.5,
            pm_owner="徐宏玮",
        ),
        CompBacklogRow(
            name="石志同",
            company=COMPANY_WISSENTEK,
            dept="产品开发与技术支持部",
            balance_h=40.0,
            balance_days=5.0,
            pm_owner="孔紫初",
        ),
    ]

    quota_diffs = [
        QuotaDiffRow(
            name="石志同",
            company=COMPANY_WISSENTEK,
            leave_type="调休假",
            expected_h=40.0,
            wecom_live_h=48.0,
            diff_h=-8.0,
            reason_and_sp_nos="待复核加班单 202611270088 尚未撤销",
        ),
    ]

    hard_rules_result = {
        "employee_rows": employee_rows,
        "dossiers": dossiers,
        "comp_over_32h": comp_over_32h,
        "quota_diffs": quota_diffs,
        "auto_green_count": 1,
        "interview_list": ["小王（本月非公缺口抵扣 3 次，需主管面谈）"],
        "resigned_leftovers": ["刘页（已离职，调休残留 61.5h）"],
        "vacation_config_issues": ["张三（首次参加工作时间缺失，年假基数待核）"],
        "rolling_12m_warnings": ["赵勇成（近 12 个月打卡异常达 3 次）"],
    }

    alert_refresh_result = {
        "cleared": [
            {
                "alert_id": "ALT-CLR-01",
                "wecom_userid": "LiWenYing",
                "employee_name": "李文颖",
                "company_name": COMPANY_WISSENTEK,
                "department": "产品开发与技术支持部",
                "event_date": date(2026, 11, 20),
                "light": "yellow",
            }
        ],
        "still_open": [],
        "overdue_5d": [
            {
                "alert_id": "ALT-OVERDUE-01",
                "wecom_userid": "ZhaoYongCheng",
                "employee_name": "赵勇成",
                "company_name": COMPANY_WISSENTEK,
                "department": "产品开发与技术支持部",
                "event_date": date(2026, 11, 16),
                "created_date": date(2026, 11, 16),
                "alert_type": "missing_approval",
                "light": "yellow",
                "overdue_5d": True,
                "category_title": "超5工作日未补证遗留",
                "rule_id": "6.1",
                "evidence": ev_overdue,
                "verdict_reason": "上期缺卡预警已超过 5 个工作日仍未补交审批单。",
                "action_owner": "赵勇成 / 人事",
                "recommended_action": "立即补单或由人事按缺勤口径处理",
                "clearance_deadline": "已超期(原截止 2026-11-23)",
            }
        ],
    }

    trace = AuditTraceSummary(
        baseline_status="已完成年度基数同步",
        punch_count=128,
        approval_count=14,
        journal_count=32,
        quota_count=6,
        prev_open_total=2,
        prev_cleared=1,
        prev_still_open=1,
        prev_overdue_5d=1,
        llm_case_count=4,
        auto_green_count=1,
        avg_tool_steps=1.75,
        verify_pass_first=2,
        verify_pass_retry=1,
        verify_circuit_break=1,
        excel_archive_path="reports/2026/weekly_2026-W48.xlsx",
    )

    return {
        "audit_year": 2026,
        "trigger_type": AuditTriggerType.WEEKLY_MONDAY,
        "period_code": "2026-W48",
        "period_start": date(2026, 11, 23),
        "period_end": date(2026, 11, 29),
        "baseline_as_of": date(2026, 11, 29),
        "generated_at": datetime(2026, 11, 30, 9, 5, 0),
        "hard_rules_result": hard_rules_result,
        "dossiers": dossiers,
        "verdicts": verdicts,
        "alert_refresh_result": alert_refresh_result,
        "trace": trace,
    }


def _build_direct_standard_report() -> StandardAuditReport:
    """直接按红区 Schema 构造 StandardAuditReport，供渲染与角色隔离测试独立调用。"""
    raw = _build_rich_inputs()
    dossiers_by_id = {d.case_id: d for d in raw["dossiers"]}
    overdue_item = raw["alert_refresh_result"]["overdue_5d"][0]

    anomalies = [
        AnomalyCard(
            badge="🔴 红灯",
            light=TrafficLight.RED,
            employee_name="石志同",
            company_name=COMPANY_WISSENTEK,
            department="产品开发与技术支持部",
            event_date=date(2026, 11, 28),
            category_title="加班申报与现场日报矛盾",
            rule_id="4.5",
            is_overdue_5d=False,
            evidence=dossiers_by_id["CASE-RED"].raw_evidence,
            verdict_reason="申请 8h 现场调试加班，但现场日报显示全天酒店待命未施工。",
            action_owner="孔紫初 / 徐宏玮",
            recommended_action="复核是否改为客观待命 50 元饭补并撤销 8h 调休",
            clearance_deadline="2026-12-07",
        ),
        AnomalyCard(
            badge="⚠️ 超5日遗留",
            light=TrafficLight.YELLOW,
            employee_name="赵勇成",
            company_name=COMPANY_WISSENTEK,
            department="产品开发与技术支持部",
            event_date=date(2026, 11, 16),
            category_title="超5工作日未补证遗留",
            rule_id="6.1",
            is_overdue_5d=True,
            evidence=overdue_item["evidence"],
            verdict_reason=overdue_item["verdict_reason"],
            action_owner=overdue_item["action_owner"],
            recommended_action=overdue_item["recommended_action"],
            clearance_deadline=overdue_item["clearance_deadline"],
        ),
        AnomalyCard(
            badge="🟡 黄灯",
            light=TrafficLight.YELLOW,
            employee_name="刘家明",
            company_name=COMPANY_PALMARY,
            department="销售部",
            event_date=date(2026, 11, 26),
            category_title="外出缺下班卡待补证",
            rule_id="3.1.1",
            is_overdue_5d=False,
            evidence=dossiers_by_id["CASE-YELLOW"].raw_evidence,
            verdict_reason="下午外出拜访客户但缺少返程下班卡，需补充说明或补卡审批。",
            action_owner="刘家明",
            recommended_action="5 个工作日内在企微补交打卡补卡审批",
            clearance_deadline="2026-12-07",
        ),
        AnomalyCard(
            badge="🔧 验钞熔断·转人工直审",
            light=TrafficLight.MANUAL_REVIEW,
            employee_name="牛海庆",
            company_name=COMPANY_WISSENTEK,
            department="产品开发与技术支持部",
            event_date=date(2026, 11, 25),
            category_title="验钞熔断·室内外高温判定转人工直审",
            rule_id="4.2.3",
            is_overdue_5d=False,
            evidence=dossiers_by_id["CASE-MANUAL"].raw_evidence,
            verdict_reason="连续两轮验钞未通过，转人事与主管人工复核室外高温补贴资格。",
            action_owner="人事 / 孔紫初",
            recommended_action="核实当天室外作业时长后人工确认高温补助",
            clearance_deadline="2026-12-07",
        ),
    ]

    company_summaries = [
        CompanySummaryRow(
            company_name=COMPANY_PALMARY,
            headcount=2,
            green_count=1,
            yellow_count=1,
            red_count=0,
            cleared_prev_count=0,
            overdue_5d_count=0,
            ot_weekday_h=3.0,
            ot_weekend_h=4.0,
            ot_holiday_h=0.0,
            trip_days=1.5,
            allowance_total_yuan=300.0,
        ),
        CompanySummaryRow(
            company_name=COMPANY_WISSENTEK,
            headcount=4,
            green_count=1,
            yellow_count=1,
            red_count=1,
            cleared_prev_count=1,
            overdue_5d_count=1,
            ot_weekday_h=5.0,
            ot_weekend_h=8.0,
            ot_holiday_h=8.0,
            trip_days=3.0,
            allowance_total_yuan=850.0,
        ),
    ]

    hrr = raw["hard_rules_result"]
    return StandardAuditReport(
        audit_year=raw["audit_year"],
        trigger_type=raw["trigger_type"],
        audit_type_label="周一上周周审",
        period_code=raw["period_code"],
        period_start=raw["period_start"],
        period_end=raw["period_end"],
        baseline_as_of=raw["baseline_as_of"],
        generated_at=raw["generated_at"],
        company_summaries=company_summaries,
        anomalies=anomalies,
        employee_rows=hrr["employee_rows"],
        comp_over_32h=hrr["comp_over_32h"],
        quota_diffs=hrr["quota_diffs"],
        resigned_leftovers=hrr["resigned_leftovers"],
        vacation_config_issues=hrr["vacation_config_issues"],
        interview_list=hrr["interview_list"],
        rolling_12m_warnings=hrr["rolling_12m_warnings"],
        trace=raw["trace"],
    )


def _build_zero_anomaly_report() -> StandardAuditReport:
    """构造全员绿灯、零异常、零超 32h、零余额差异的空期标准报表。"""
    rows = [
        EmployeePeriodRow(
            name="陈晞",
            wecom_userid="ChenXi",
            company_name=COMPANY_PALMARY,
            dept="业务支持和资源管理部",
            role_tag="运营支持",
            expected_days=5.0,
            actual_days=5.0,
            expected_annual_h=24.0,
            live_annual_h=24.0,
            expected_comp_h=8.0,
            live_comp_h=8.0,
            status_badge="🟢 正常",
        ),
        EmployeePeriodRow(
            name="李文颖",
            wecom_userid="LiWenYing",
            company_name=COMPANY_WISSENTEK,
            dept="产品开发与技术支持部",
            role_tag="研发工程师",
            expected_days=5.0,
            actual_days=5.0,
            expected_annual_h=16.0,
            live_annual_h=16.0,
            expected_comp_h=4.0,
            live_comp_h=4.0,
            status_badge="🟢 正常",
        ),
    ]
    return StandardAuditReport(
        audit_year=2026,
        trigger_type=AuditTriggerType.WEEKLY_MONDAY,
        audit_type_label="周一上周周审",
        period_code="2026-W49",
        period_start=date(2026, 11, 30),
        period_end=date(2026, 12, 6),
        baseline_as_of=date(2026, 12, 6),
        generated_at=datetime(2026, 12, 7, 9, 0, 0),
        company_summaries=[
            CompanySummaryRow(company_name=COMPANY_PALMARY, headcount=1, green_count=1),
            CompanySummaryRow(company_name=COMPANY_WISSENTEK, headcount=1, green_count=1),
        ],
        anomalies=[],
        employee_rows=rows,
        comp_over_32h=[],
        quota_diffs=[],
        resigned_leftovers=[],
        vacation_config_issues=[],
        interview_list=[],
        rolling_12m_warnings=[],
        trace=AuditTraceSummary(
            baseline_status="已完成年度基数同步",
            punch_count=20,
            approval_count=0,
            journal_count=10,
            quota_count=2,
            auto_green_count=2,
            excel_archive_path="reports/2026/weekly_2026-W49.xlsx",
        ),
    )


def _inspect_ooxml_workbook(xlsx_path: Path) -> tuple[list[str], dict[str, str]]:
    """以纯 stdlib 验证 .xlsx 所有 XML 合法性，返回 (有序表名列表, {表名: 拼接文本})。"""
    assert xlsx_path.exists(), f"Excel 文件未生成: {xlsx_path}"
    assert xlsx_path.stat().st_size > 0, "Excel 文件为空"
    assert zipfile.is_zipfile(xlsx_path), "生成的 .xlsx 不是合法 ZIP/OOXML 文件"

    with zipfile.ZipFile(xlsx_path, "r") as zf:
        assert zf.testzip() is None, "ZIP 压缩包 CRC 校验失败"
        names = zf.namelist()
        assert "xl/workbook.xml" in names, "缺少 xl/workbook.xml"

        # 逐个校验包内全部 XML / .rels 文件可无错解析
        xml_members = [n for n in names if n.endswith(".xml") or n.endswith(".rels")]
        assert len(xml_members) >= 3
        for member in xml_members:
            ET.fromstring(zf.read(member))

        # 读取共享字符串表（若存在）
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in names:
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.findall(f"{{{NS_MAIN}}}si"):
                pieces = [
                    el.text or ""
                    for el in si.iter()
                    if el.tag == f"{{{NS_MAIN}}}t" or el.tag == "t"
                ]
                shared_strings.append("".join(pieces))

        # 读取工作簿关系映射 rId -> worksheet 路径
        rid_to_target: dict[str, str] = {}
        rels_path = "xl/_rels/workbook.xml.rels"
        if rels_path in names:
            rels_root = ET.fromstring(zf.read(rels_path))
            for rel in rels_root.findall(f"{{{NS_REL_PKG}}}Relationship"):
                rid = rel.attrib["Id"]
                target = rel.attrib["Target"].lstrip("/")
                if not target.startswith("xl/"):
                    target = f"xl/{target}"
                rid_to_target[rid] = target

        # 按 xl/workbook.xml 声明顺序提取全部 sheet 名称与单元格文本
        wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
        sheet_names: list[str] = []
        sheet_texts: dict[str, str] = {}

        for sheet_el in wb_root.findall(f".//{{{NS_MAIN}}}sheet"):
            name = sheet_el.attrib["name"]
            rid = sheet_el.attrib.get(f"{{{NS_REL_DOC}}}id", "")
            sheet_names.append(name)

            target_xml = rid_to_target.get(rid, "")
            cell_values: list[str] = []
            if target_xml and target_xml in names:
                ws_root = ET.fromstring(zf.read(target_xml))
                for cell in ws_root.findall(f".//{{{NS_MAIN}}}c"):
                    cell_type = cell.attrib.get("t", "")
                    if cell_type == "s":
                        v_el = cell.find(f"{{{NS_MAIN}}}v")
                        if v_el is not None and v_el.text is not None:
                            idx = int(v_el.text)
                            cell_values.append(shared_strings[idx])
                    elif cell_type == "inlineStr":
                        is_el = cell.find(f"{{{NS_MAIN}}}is")
                        if is_el is not None:
                            txt = "".join(
                                el.text or ""
                                for el in is_el.iter()
                                if el.tag == f"{{{NS_MAIN}}}t" or el.tag == "t"
                            )
                            cell_values.append(txt)
                    else:
                        v_el = cell.find(f"{{{NS_MAIN}}}v")
                        if v_el is not None and v_el.text is not None:
                            cell_values.append(v_el.text)
            sheet_texts[name] = "\n".join(cell_values)

    return sheet_names, sheet_texts


# ---------------------------------------------------------------------------
# 场景 1：双主体分表汇总与异常卡片严格排序 + 原始证据完整保留
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestAssembleStandardReport:
    def test_dual_company_summaries_strictly_isolated_without_cross_mixing(self):
        """帕莫瑞与维恩科仪必须分别汇总到各自 CompanySummaryRow，人数/加班/出差/补贴绝不混算。"""
        inputs = _build_rich_inputs()
        report = assemble_standard_report(**inputs)

        assert isinstance(report, StandardAuditReport)
        assert report.audit_year == 2026
        assert report.period_code == "2026-W48"
        assert isinstance(report.audit_type_label, str) and report.audit_type_label.strip()

        by_company = {s.company_name: s for s in report.company_summaries}
        assert set(by_company.keys()) == {COMPANY_PALMARY, COMPANY_WISSENTEK}

        palmary = by_company[COMPANY_PALMARY]
        assert palmary.headcount == 2
        assert palmary.green_count == 1
        assert palmary.yellow_count == 1
        assert palmary.red_count == 0
        assert palmary.cleared_prev_count == 0
        assert palmary.overdue_5d_count == 0
        assert palmary.ot_weekday_h == pytest.approx(3.0)
        assert palmary.ot_weekend_h == pytest.approx(4.0)
        assert palmary.ot_holiday_h == pytest.approx(0.0)
        assert palmary.trip_days == pytest.approx(1.5)
        assert palmary.allowance_total_yuan == pytest.approx(300.0)

        wissentek = by_company[COMPANY_WISSENTEK]
        assert wissentek.headcount == 4
        assert wissentek.red_count == 1
        assert wissentek.cleared_prev_count == 1
        assert wissentek.overdue_5d_count == 1
        assert wissentek.ot_weekday_h == pytest.approx(5.0)
        assert wissentek.ot_weekend_h == pytest.approx(8.0)
        assert wissentek.ot_holiday_h == pytest.approx(8.0)
        assert wissentek.trip_days == pytest.approx(3.0)
        assert wissentek.allowance_total_yuan == pytest.approx(850.0)

    def test_anomalies_strictly_sorted_red_overdue_yellow_manual_and_green_excluded(self):
        """异常卡片必须按 RED → overdue_5d → YELLOW → MANUAL_REVIEW 排序，且 GREEN 不得混入。"""
        inputs = _build_rich_inputs()
        report = assemble_standard_report(**inputs)

        assert len(report.anomalies) == 4
        assert all(card.light != TrafficLight.GREEN for card in report.anomalies)
        assert all(card.employee_name != "李文颖" for card in report.anomalies)

        # 严格校验 4 级排序：RED → overdue_5d → YELLOW → MANUAL_REVIEW
        first, second, third, fourth = report.anomalies

        assert first.light == TrafficLight.RED
        assert first.is_overdue_5d is False
        assert first.employee_name == "石志同"

        assert second.is_overdue_5d is True
        assert second.employee_name == "赵勇成"

        assert third.light == TrafficLight.YELLOW
        assert third.is_overdue_5d is False
        assert third.employee_name == "刘家明"

        assert fourth.light == TrafficLight.MANUAL_REVIEW
        assert fourth.is_overdue_5d is False
        assert fourth.employee_name == "牛海庆"

    def test_anomaly_cards_preserve_complete_raw_evidence_fields(self):
        """每条异常卡片必须完整保留原始打卡、企微审批单号、事由原文与日报摘录。"""
        inputs = _build_rich_inputs()
        report = assemble_standard_report(**inputs)

        by_emp = {card.employee_name: card for card in report.anomalies}

        red_ev = by_emp["石志同"].evidence
        assert red_ev.raw_punches == "09:05 外勤打卡(华电电厂) / 17:10 外勤打卡(酒店附近)"
        assert red_ev.raw_approval_no == "202611270088"
        assert red_ev.raw_approval_reason == "周六现场全天调试磨煤机传感器"
        assert "现场停工未施工" in red_ev.raw_daily_report

        yellow_ev = by_emp["刘家明"].evidence
        assert yellow_ev.raw_punches == "09:12 办公打卡(纪家庙双创产业园) / 缺下班卡"
        assert yellow_ev.raw_approval_no == "202611260041"
        assert "返程忘记补卡" in yellow_ev.raw_approval_reason
        assert "下午外出见客户" in yellow_ev.raw_daily_report

        manual_ev = by_emp["牛海庆"].evidence
        assert manual_ev.raw_approval_no == "202611250099"
        assert "电厂检修间" in manual_ev.raw_punches
        assert "室外锅炉区接线" in manual_ev.raw_daily_report


# ---------------------------------------------------------------------------
# 场景 2：固定 5 板块 Markdown 模板渲染完整自洽
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRenderMarkdownReport:
    def test_markdown_contains_all_five_fixed_sections_in_order_and_no_jinja_residue(self):
        """Markdown 必须按序包含 5 大固定板块标题，且绝无未渲染的 Jinja2 语法残留。"""
        report = _build_direct_standard_report()
        md = render_markdown_report(report)

        assert isinstance(md, str) and len(md.strip()) > 200

        positions = []
        for heading in EXPECTED_FIVE_SECTIONS:
            pos = md.find(heading)
            assert pos != -1, f"渲染结果缺少固定板块标题: {heading}"
            positions.append(pos)
        assert positions == sorted(positions), "5 大固定板块标题顺序不正确"

        # 绝不得残留未渲染的 Jinja2 变量或控制标签
        for forbidden_token in ("{{", "}}", "{%", "%}"):
            assert forbidden_token not in md, f"检测到未渲染 Jinja2 残留: {forbidden_token}"

    def test_markdown_includes_raw_evidence_dual_ledgers_comp_over_32h_and_quota_diffs(self):
        """Markdown 必须包含原始审批单号、打卡时间、双主体分表、超 32h 名单与余额差异表。"""
        report = _build_direct_standard_report()
        md = render_markdown_report(report)

        # 原始证据要素（审批单号、打卡时间、事由原文、日报摘录）
        assert "202611270088" in md
        assert "09:05 外勤打卡(华电电厂)" in md
        assert "周六现场全天调试磨煤机传感器" in md
        assert "现场停工未施工" in md
        assert "202611260041" in md
        assert "09:12 办公打卡(纪家庙双创产业园)" in md

        # 双主体分表均出现（板块一与板块三）
        assert md.count(COMPANY_PALMARY) >= 2
        assert md.count(COMPANY_WISSENTEK) >= 2

        # 板块二异常排序：RED(石志同) → overdue_5d(赵勇成) → YELLOW(刘家明) → MANUAL(牛海庆)
        sec2_start = md.index("二、高优先级异常案卷明细")
        sec3_start = md.index("三、全员逐人明细台账")
        sec2_text = md[sec2_start:sec3_start]
        idx_red = sec2_text.index("石志同")
        idx_overdue = sec2_text.index("赵勇成")
        idx_yellow = sec2_text.index("刘家明")
        idx_manual = sec2_text.index("牛海庆")
        assert idx_red < idx_overdue < idx_yellow < idx_manual

        # 板块四管理专项：超 32h 名单 + 企微余额差异表
        sec4_start = md.index("四、管理层与人事专项提示")
        sec5_start = md.index("五、数据同步与客观验钞留痕附录")
        sec4_text = md[sec4_start:sec5_start]
        assert "陈晞" in sec4_text
        assert "44.0" in sec4_text
        assert "石志同" in sec4_text
        assert "48.0" in sec4_text
        assert "-8.0" in sec4_text
        assert "待复核加班单 202611270088" in sec4_text

        # 板块五数据与验钞留痕
        sec5_text = md[sec5_start:]
        assert "已完成年度基数同步" in sec5_text
        assert "reports/2026/weekly_2026-W48.xlsx" in sec5_text


# ---------------------------------------------------------------------------
# 场景 3：真实 6 表标准 Excel (.xlsx) 生成与 XML 完整性核验
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRenderExcelReport:
    def test_excel_valid_ooxml_zip_xml_parseable_and_six_fixed_sheet_names_in_order(
        self, tmp_path: Path
    ):
        """生成真实 .xlsx，所有内部 XML 可无错解析，且严格按序包含全部 6 张固定表名。"""
        report = _build_direct_standard_report()
        out_path = tmp_path / "test_report.xlsx"

        returned = render_excel_report(report, out_path)
        assert returned == out_path

        sheet_names, _ = _inspect_ooxml_workbook(out_path)
        assert sheet_names == EXPECTED_SIX_SHEET_NAMES

    def test_excel_isolates_company_sheets_and_preserves_raw_evidence_in_anomaly_sheet(
        self, tmp_path: Path
    ):
        """帕莫瑞与维恩科仪员工物理隔离在不同工作表，异常证据表包含原始审批单号与打卡文本。"""
        report = _build_direct_standard_report()
        out_path = tmp_path / "test_report.xlsx"

        render_excel_report(report, out_path)
        _, sheet_texts = _inspect_ooxml_workbook(out_path)

        # 03_逐人明细_帕莫瑞：只含帕莫瑞员工，绝不含维恩科仪员工
        palmary_sheet = sheet_texts["03_逐人明细_帕莫瑞"]
        for name in ("陈晞", "刘家明"):
            assert name in palmary_sheet, f"帕莫瑞明细表缺少员工: {name}"
        for other in ("李文颖", "石志同", "牛海庆", "赵勇成"):
            assert other not in palmary_sheet, f"维恩科仪员工误混入帕莫瑞明细表: {other}"

        # 04_逐人明细_维恩科仪：只含维恩科仪员工，绝不含帕莫瑞员工
        wissentek_sheet = sheet_texts["04_逐人明细_维恩科仪"]
        for name in ("李文颖", "石志同", "牛海庆", "赵勇成"):
            assert name in wissentek_sheet, f"维恩科仪明细表缺少员工: {name}"
        for other in ("陈晞", "刘家明"):
            assert other not in wissentek_sheet, f"帕莫瑞员工误混入维恩科仪明细表: {other}"

        # 02_异常案卷与原始证据：必须保留原始审批单号、原始打卡、事由原文与日报
        anomaly_sheet = sheet_texts["02_异常案卷与原始证据"]
        assert "202611270088" in anomaly_sheet
        assert "09:05 外勤打卡(华电电厂)" in anomaly_sheet
        assert "周六现场全天调试磨煤机传感器" in anomaly_sheet
        assert "现场停工未施工" in anomaly_sheet
        assert "202611260041" in anomaly_sheet
        assert "09:12 办公打卡(纪家庙双创产业园)" in anomaly_sheet

        # 01 总览、05 管理层专项、06 留痕附录均含核心业务内容
        overview_sheet = sheet_texts["01_本期总览看板"]
        assert COMPANY_PALMARY in overview_sheet
        assert COMPANY_WISSENTEK in overview_sheet

        mgmt_sheet = sheet_texts["05_管理层与人事专项提示"]
        assert "陈晞" in mgmt_sheet
        assert "石志同" in mgmt_sheet
        assert "202611270088" in mgmt_sheet

        trace_sheet = sheet_texts["06_数据与验钞留痕"]
        assert "已完成年度基数同步" in trace_sheet


# ---------------------------------------------------------------------------
# 场景 4：角色隔离绝对禁令
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestFilterEmployeePersonalNotices:
    def test_personal_notices_strictly_contain_own_yellow_or_red_cards_only(self):
        """每位员工只收到属于本人的黄/红灯异常卡片，严禁跨人泄露或推送熔断内部状态。"""
        report = _build_direct_standard_report()
        notices = filter_employee_personal_notices(report)

        assert isinstance(notices, dict)
        # 具备黄/红灯的员工：石志同(RED)、赵勇成(overdue_5d/YELLOW)、刘家明(YELLOW)
        assert set(notices.keys()) == {"石志同", "赵勇成", "刘家明"}

        # 熔断转人工直审（MANUAL_REVIEW）属于内部复核态，不得推送给员工本人
        assert "牛海庆" not in notices
        # 全绿灯员工不得收到任何个人提醒
        assert "李文颖" not in notices

        for emp_name, cards in notices.items():
            assert len(cards) >= 1
            for card in cards:
                assert isinstance(card, AnomalyCard)
                assert card.employee_name == emp_name, (
                    f"发生跨员工数据泄露：{emp_name} 的通知中混入了 {card.employee_name} 的卡片"
                )
                assert card.light in (TrafficLight.YELLOW, TrafficLight.RED)

    def test_all_green_employee_in_comp_over_32h_receives_zero_personal_notice(self):
        """绝对禁令：全绿灯员工即使在 comp_over_32h 名单内，也绝不得收到任何个人催休提醒。"""
        report = _build_direct_standard_report()

        # 先确认前置条件：陈晞确实在 comp_over_32h（44.0h）里，且石志同同时在 comp_over_32h 与红灯里
        backlog_names = {c.name for c in report.comp_over_32h}
        assert "陈晞" in backlog_names
        assert "石志同" in backlog_names

        notices = filter_employee_personal_notices(report)

        # 陈晞全绿灯无异常，绝不可收到任何提醒（包括超 32h 催休）
        assert "陈晞" not in notices

        # 石志同虽然也在 comp_over_32h 中，但个人通知里只允许出现他自己的红灯异常卡片，
        # 绝不可混入任何调休超 32h 催休卡片或文本
        shi_cards = notices["石志同"]
        assert len(shi_cards) == 1
        assert shi_cards[0].light == TrafficLight.RED
        assert shi_cards[0].rule_id == "4.5"
        combined_text = (
            f"{shi_cards[0].category_title} {shi_cards[0].verdict_reason} "
            f"{shi_cards[0].recommended_action}"
        )
        assert "32" not in combined_text
        assert "催休" not in combined_text


# ---------------------------------------------------------------------------
# 场景 5：零异常空期边界场景
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestZeroAnomalyEmptyPeriodBoundary:
    def test_zero_anomaly_period_renders_markdown_excel_and_empty_notices_cleanly(
        self, tmp_path: Path
    ):
        """全员绿灯、anomalies=[]、comp_over_32h=[]、quota_diffs=[] 时全链路渲染不报错。"""
        report = _build_zero_anomaly_report()

        # 1) 个人通知应为空字典
        notices = filter_employee_personal_notices(report)
        assert notices == {}

        # 2) Markdown 正常渲染，5 大固定板块齐全且无 Jinja2 残留
        md = render_markdown_report(report)
        assert isinstance(md, str) and len(md.strip()) > 100
        for heading in EXPECTED_FIVE_SECTIONS:
            assert heading in md, f"零异常期 Markdown 缺少固定板块: {heading}"
        for forbidden_token in ("{{", "}}", "{%", "%}"):
            assert forbidden_token not in md
        assert "陈晞" in md
        assert "李文颖" in md

        # 3) 6 表 Excel 正常生成、XML 完整合法、6 张表名齐全且双主体隔离
        out_path = tmp_path / "empty_period_report.xlsx"
        returned = render_excel_report(report, out_path)
        assert returned == out_path

        sheet_names, sheet_texts = _inspect_ooxml_workbook(out_path)
        assert sheet_names == EXPECTED_SIX_SHEET_NAMES
        assert "陈晞" in sheet_texts["03_逐人明细_帕莫瑞"]
        assert "李文颖" not in sheet_texts["03_逐人明细_帕莫瑞"]
        assert "李文颖" in sheet_texts["04_逐人明细_维恩科仪"]
        assert "陈晞" not in sheet_texts["04_逐人明细_维恩科仪"]
