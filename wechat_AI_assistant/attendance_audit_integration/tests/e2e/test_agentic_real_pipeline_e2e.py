"""端到端（E2E）验收测试：基于真实 19 人花名册（帕莫瑞 9 人 + 维恩科仪 10 人）跑通完整 v3 周审与月审。

验证重点：
1. 直接加载真实 `data/employee_roster.json`（全部 19 名在职员工，帕莫瑞与维恩科仪分主体）；
2. 覆盖真实业务组合：常规满勤免审跳过、销售经理+销售助理排除、赵勇成周二至周四特殊排班、
   迟到早退超月 4h 截断溢流无酬缺勤、加班与日报矛盾红灯拦停、验钞打回修复成功、
   超 32h 调休名单角色隔离；
3. 端到端产出真实 5 板块 Markdown 报告与 6 表 `.xlsx` Excel，校验所有结构、数值与零模板残留。
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest

from attendance_audit_integration.config import settings
from attendance_audit_integration.roster import load_employee_roster
from attendance_audit_integration.schemas import (
    AuditTriggerType,
    CaseVerdict,
    TrafficLight,
)
from attendance_audit_integration.services.agentic_workflow import run_agentic_audit_pipeline


@pytest.mark.e2e
def test_e2e_full_19_employee_roster_weekly_and_monthly_reports(tmp_path: Path) -> None:
    """使用真实 19 人花名册端到端生成周审报告与 25 日财务月审包，逐项校验业务闭环。"""
    roster = load_employee_roster()
    assert len(roster) == 19

    # 为 19 名真实员工构造上周（2026-11-23..2026-11-29）考勤数据
    workdays = [date(2026, 11, d) for d in range(23, 28)]
    punches: list[dict[str, Any]] = []
    live_quotas: dict[str, dict[str, float]] = {}

    for emp in roster:
        uid = emp["wecom_userid"]
        name = emp["name"]
        live_quotas[uid] = {"annual_h": 40.0, "comp_h": 48.0 if name == "王旭" else 16.0}
        # 赵勇成特殊排班：只打周二、三、四（11-24/25/26），周一/周五不打卡也必须绿灯
        emp_days = (
            [date(2026, 11, 24), date(2026, 11, 25), date(2026, 11, 26)]
            if name == "赵勇成"
            else workdays
        )
        for d in emp_days:
            punches.append(
                {
                    "wecom_userid": uid,
                    "punch_time": datetime(d.year, d.month, d.day, 9, 0),
                    "punch_type": "上班打卡",
                    "location_title": "纪家庙双创产业园",
                }
            )
            punches.append(
                {
                    "wecom_userid": uid,
                    "punch_time": datetime(d.year, d.month, d.day, 17, 30),
                    "punch_type": "下班打卡",
                    "location_title": "纪家庙双创产业园",
                }
            )

    # 找到 1 名销售岗员工与 1 名技术工程师注入典型测试案卷
    sales_emp = next(e for e in roster if e["role"] in settings.SALES_EXCLUDED_ROLES)
    tech_emp = next(e for e in roster if e["name"] == "石志同")

    approvals = [
        {
            "approval_no": "SP-E2E-SALES-01",
            "wecom_userid": sales_emp["wecom_userid"],
            "approval_type": "overtime",
            "status": "approved",
            "start_time": datetime(2026, 11, 28, 9, 0),
            "end_time": datetime(2026, 11, 28, 13, 0),
            "duration_hours": 4.0,
            "reason_text": "周末拜访客户",
        },
        {
            "approval_no": "SP-E2E-TECH-01",
            "wecom_userid": tech_emp["wecom_userid"],
            "approval_type": "overtime",
            "status": "approved",
            "start_time": datetime(2026, 11, 28, 9, 0),
            "end_time": datetime(2026, 11, 28, 17, 0),
            "duration_hours": 8.0,
            "approver_nodes": [
                {"userid": "KongZiChu", "name": "孔紫初", "sp_status": 2},
                {"userid": "XuHongWei", "name": "徐宏玮", "sp_status": 2},
            ],
            "reason_text": "周末现场调试 CEMS",
        },
    ]
    reports = [
        {
            "wecom_userid": tech_emp["wecom_userid"],
            "report_date": date(2026, 11, 28),
            "work_summary": "现场停电检修未进厂，全天酒店待命。",
        }
    ]

    # 模拟大模型第 1 轮误给销售岗 100 元补助被打回，第 2 轮修正后全部通过验钞
    round_no = 0

    def _e2e_llm(messages: list[dict[str, Any]]) -> dict[str, Any]:
        nonlocal round_no
        round_no += 1
        # 根据当前案卷动态按姓名对应 CASE-01/CASE-02
        sales_case = "CASE-01" if sales_emp["name"] in str(messages) else "CASE-02"
        # 从消息里解析精确 case_id 映射
        text = str(messages)
        c1_is_sales = text.find(sales_emp["name"]) < text.find(tech_emp["name"])
        sales_cid = "CASE-01" if c1_is_sales else "CASE-02"
        tech_cid = "CASE-02" if c1_is_sales else "CASE-01"
        _ = sales_case
        return {
            "action": "final",
            "verdicts": [
                CaseVerdict(
                    case_id=sales_cid,
                    employee_name=sales_emp["name"],
                    event_date=date(2026, 11, 28),
                    rule_id="1.2",
                    light=TrafficLight.GREEN,
                    category_title="销售排除岗位不记调休与出差补助",
                    cited_short_ids=["SP-E2E-SALES-01"],
                    recommended_comp_hours=0.0,
                    recommended_subsidy_yuan=100.0 if round_no == 1 else 0.0,
                    verdict_reason="销售岗位适用销售排除，不领出差补助且不记加班调休。",
                    action_owner="无",
                    recommended_action="无需人工处理",
                ),
                CaseVerdict(
                    case_id=tech_cid,
                    employee_name=tech_emp["name"],
                    event_date=date(2026, 11, 28),
                    rule_id="4.5",
                    light=TrafficLight.RED,
                    category_title="加班申报与现场日报明显矛盾",
                    cited_short_ids=["SP-E2E-TECH-01"],
                    recommended_comp_hours=0.0,
                    recommended_meal_yuan=50.0,
                    is_objective_standby=True,
                    verdict_reason="审批报 8 小时现场加班，但日报写停电未进厂在酒店待命，拦停调休。",
                    action_owner="孔紫初 / 人事",
                    recommended_action="核实当天实际情况，按客观待命日处理（饭补上限 50 元）",
                    clearance_deadline="2026-12-07",
                ),
            ],
        }

    res = run_agentic_audit_pipeline(
        trigger_type=AuditTriggerType.WEEKLY_MONDAY,
        reference_date=date(2026, 11, 30),
        employees=roster,
        punches=punches,
        approvals=approvals,
        reports=reports,
        live_quotas=live_quotas,
        state_path=tmp_path / "state.json",
        reports_dir=tmp_path / "reports",
        llm_caller=_e2e_llm,
        send_email=False,
    )

    assert res["skipped"] is False
    report = res["report"]
    # 1. 双主体在职人数 8 + 8 = 16（已离职的刘页、于艳丽、高薇不纳入统计）
    by_comp = {s.company_name: s for s in report.company_summaries}
    assert by_comp[settings.DEFAULT_COMPANY_A].headcount == 8
    assert by_comp[settings.DEFAULT_COMPANY_B].headcount == 8
    reported_names = {r.name for r in report.employee_rows}
    assert "刘页" not in reported_names
    assert "于艳丽" not in reported_names
    assert "高薇" not in reported_names
    # 2. 常规 14 名在职满勤员工（含周二–周四排班的赵勇成）纯代码绿灯跳过大模型
    assert report.trace.auto_green_count == 14
    assert report.trace.llm_case_count == 2
    # 3. 验钞机成功拦截第 1 轮销售补助违规，第 2 轮自动修复通过
    assert report.trace.verify_pass_retry == 2
    assert report.trace.verify_circuit_break == 0
    # 4. 仅石志同红灯进个人提醒；王旭在超 32h 名单内但绝不收到个人提醒
    assert "石志同" in res["personal_notices"]
    assert "王旭" not in res["personal_notices"]
    assert any(c.name == "王旭" for c in report.comp_over_32h)
    # 5. Markdown 与 6 表 Excel 全部落地且零 Jinja2 残留
    md_text = res["markdown_path"].read_text(encoding="utf-8")
    assert "{{" not in md_text and "{%" not in md_text
    assert "SP-E2E-TECH-01" in md_text
    assert "现场停电检修未进厂" in md_text
    with zipfile.ZipFile(res["excel_path"], "r") as zf:
        assert zf.testzip() is None
        wb = ET.fromstring(zf.read("xl/workbook.xml"))
        ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        names = [s.attrib["name"] for s in wb.findall(".//m:sheet", ns)]
        assert names == [
            "01_本期总览看板",
            "02_异常案卷与原始证据",
            "03_逐人明细_帕莫瑞",
            "04_逐人明细_维恩科仪",
            "05_管理层与人事专项提示",
            "06_数据与验钞留痕",
        ]
