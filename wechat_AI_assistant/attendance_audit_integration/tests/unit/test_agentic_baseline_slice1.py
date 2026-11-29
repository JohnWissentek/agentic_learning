"""Slice 1 独立黑盒契约测试：阶段 0/0B 年度基数建档 + 阶段 1 增量回刷与 5 层 23 条纯代码硬算。

严格基于红区契约（schemas.py / config.py / agentic_baseline.py 公开签名）与 7 条中文验收场景编写。
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest

from attendance_audit_integration.config import settings
from attendance_audit_integration.schemas import (
    AnnualBaselineMeta,
    AuditTriggerType,
    CaseDossier,
    CompBacklogRow,
    EmployeePeriodRow,
    QuotaDiffRow,
)
from attendance_audit_integration.services.agentic_baseline import (
    extract_upgraded_approval_fields,
    plan_baseline_sync,
    refresh_open_alerts,
    resolve_audit_window,
    run_five_layer_hard_rules,
)

TZ_SHANGHAI = timezone(timedelta(hours=8))
COMPANY_WISSENTEK = settings.DEFAULT_COMPANY_B
COMPANY_PALMARY = settings.DEFAULT_COMPANY_A


def _make_full_day_punches(
    userid: str,
    work_dates: list[date],
    start_hm: tuple[int, int] = (9, 0),
    end_hm: tuple[int, int] = (17, 30),
) -> list[dict[str, Any]]:
    """为指定工作日生成标准上下班双卡记录（09:00-17:30，净工时 8.0h）。"""
    records: list[dict[str, Any]] = []
    for day in work_dates:
        records.append(
            {
                "wecom_userid": userid,
                "punch_time": datetime(day.year, day.month, day.day, start_hm[0], start_hm[1]),
                "punch_type": "checkin",
                "location_title": "纪家庙双创产业园",
            }
        )
        records.append(
            {
                "wecom_userid": userid,
                "punch_time": datetime(day.year, day.month, day.day, end_hm[0], end_hm[1]),
                "punch_type": "checkout",
                "location_title": "纪家庙双创产业园",
            }
        )
    return records


def _row_by_userid(rows: list[EmployeePeriodRow], userid: str) -> EmployeePeriodRow:
    matches = [r for r in rows if r.wecom_userid == userid]
    assert len(matches) == 1, f"期望找到唯一员工行 {userid}，实际找到 {len(matches)} 条"
    return matches[0]


# ---------------------------------------------------------------------------
# 场景 1：周一 09:00 节假日自动顺延与 25 日计薪月窗口
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestResolveAuditWindow:
    def test_weekly_monday_normal_runs_and_audits_previous_week(self):
        """正常周一触发周审，锁定上一周周一至周日。"""
        res = resolve_audit_window(
            trigger_type=AuditTriggerType.WEEKLY_MONDAY,
            reference_date=date(2026, 11, 30),
            statutory_holidays=set(),
        )
        assert res["should_run_today"] is True
        assert res["audit_year"] == 2026
        assert res["period_start"] == date(2026, 11, 23)
        assert res["period_end"] == date(2026, 11, 29)
        assert isinstance(res["period_code"], str) and "2026" in res["period_code"]

    def test_weekly_monday_holiday_postpones_to_first_workday_without_duplicate(self):
        """周一遇法定节假日则顺延至本周首个非节假日工作日，且次日不再重复触发。"""
        may_holidays = {
            date(2026, 5, 1),
            date(2026, 5, 2),
            date(2026, 5, 3),
            date(2026, 5, 4),  # 周一（放假）
            date(2026, 5, 5),  # 周二（放假）
        }

        mon_res = resolve_audit_window(
            AuditTriggerType.WEEKLY_MONDAY, date(2026, 5, 4), statutory_holidays=may_holidays
        )
        tue_res = resolve_audit_window(
            AuditTriggerType.WEEKLY_MONDAY, date(2026, 5, 5), statutory_holidays=may_holidays
        )
        wed_res = resolve_audit_window(
            AuditTriggerType.WEEKLY_MONDAY, date(2026, 5, 6), statutory_holidays=may_holidays
        )
        thu_res = resolve_audit_window(
            AuditTriggerType.WEEKLY_MONDAY, date(2026, 5, 7), statutory_holidays=may_holidays
        )

        assert mon_res["should_run_today"] is False
        assert tue_res["should_run_today"] is False
        assert wed_res["should_run_today"] is True
        assert wed_res["audit_year"] == 2026
        assert wed_res["period_start"] == date(2026, 4, 27)
        assert wed_res["period_end"] == date(2026, 5, 3)
        assert thu_res["should_run_today"] is False

    def test_monthly_25th_locks_salary_month_and_cross_year_january(self):
        """每月 25 日锁定上月 26 日至本月 25 日计薪周期，支持 1 月跨年窗口。"""
        nov = resolve_audit_window(AuditTriggerType.MONTHLY_25TH, date(2026, 11, 25))
        assert nov["should_run_today"] is True
        assert nov["audit_year"] == 2026
        assert nov["period_start"] == date(2026, 10, 26)
        assert nov["period_end"] == date(2026, 11, 25)
        assert nov["period_code"] == "2026-11"

        jan = resolve_audit_window(AuditTriggerType.MONTHLY_25TH, date(2026, 1, 25))
        assert jan["should_run_today"] is True
        assert jan["audit_year"] == 2026
        assert jan["period_start"] == date(2025, 12, 26)
        assert jan["period_end"] == date(2026, 1, 25)
        assert jan["period_code"] == "2026-01"

        non_25th = resolve_audit_window(AuditTriggerType.MONTHLY_25TH, date(2026, 11, 24))
        assert non_25th["should_run_today"] is False

    def test_manual_trigger_respects_explicit_range(self):
        """手动触发可自由指定起止日期并立即执行。"""
        res = resolve_audit_window(
            trigger_type=AuditTriggerType.MANUAL,
            reference_date=date(2026, 11, 29),
            manual_start=date(2026, 11, 10),
            manual_end=date(2026, 11, 18),
        )
        assert res["should_run_today"] is True
        assert res["audit_year"] == 2026
        assert res["period_start"] == date(2026, 11, 10)
        assert res["period_end"] == date(2026, 11, 18)


# ---------------------------------------------------------------------------
# 场景 2：阶段 0/0B 年度基数冷启动与跨年重建
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPlanBaselineSync:
    def test_cold_start_and_year_rollover_trigger_full_annual_init(self):
        """无历史基数、未完成初始化或跨入新年度时，强制从当年 1 月 1 日全量建档。"""
        cold = plan_baseline_sync(
            audit_year=2026,
            as_of_date=date(2026, 11, 29),
            existing_meta=None,
        )
        assert cold["needs_full_init"] is True
        assert cold["sync_start"] == date(2026, 1, 1)
        assert cold["sync_end"] == date(2026, 11, 29)
        assert isinstance(cold["reason"], str) and cold["reason"].strip()

        prev_year_meta = AnnualBaselineMeta(
            audit_year=2025,
            baseline_start=date(2025, 1, 1),
            as_of_date=date(2025, 12, 29),
            is_initialized=True,
            headcount=16,
        )
        rollover = plan_baseline_sync(
            audit_year=2026,
            as_of_date=date(2026, 1, 5),
            existing_meta=prev_year_meta,
        )
        assert rollover["needs_full_init"] is True
        assert rollover["sync_start"] == date(2026, 1, 1)
        assert rollover["sync_end"] == date(2026, 1, 5)

        uninit_meta = AnnualBaselineMeta(
            audit_year=2026,
            baseline_start=date(2026, 1, 1),
            as_of_date=date(2026, 11, 22),
            is_initialized=False,
            headcount=16,
        )
        uninit = plan_baseline_sync(
            audit_year=2026,
            as_of_date=date(2026, 11, 29),
            existing_meta=uninit_meta,
        )
        assert uninit["needs_full_init"] is True
        assert uninit["sync_start"] == date(2026, 1, 1)

    def test_initialized_same_year_runs_incremental_sync(self):
        """当年已建档时走增量同步，从上次截止日期起拉齐至本次截止日。"""
        meta = AnnualBaselineMeta(
            audit_year=2026,
            baseline_start=date(2026, 1, 1),
            as_of_date=date(2026, 11, 22),
            is_initialized=True,
            headcount=16,
        )
        inc = plan_baseline_sync(
            audit_year=2026,
            as_of_date=date(2026, 11, 29),
            existing_meta=meta,
        )
        assert inc["needs_full_init"] is False
        assert inc["sync_start"] == date(2026, 11, 22)
        assert inc["sync_end"] == date(2026, 11, 29)


# ---------------------------------------------------------------------------
# 场景 3：2026-11-29 企微新审批字段解析
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestExtractUpgradedApprovalFields:
    def test_extract_overtime_upgraded_fields_attachments_and_approvers(self):
        """解析升级后的加班单 5 项新字段、附件数、提交时间与两级审批节点链。"""
        apply_ts = int(datetime(2026, 11, 27, 18, 30, tzinfo=TZ_SHANGHAI).timestamp())
        sp1_ts = int(datetime(2026, 11, 27, 19, 10, tzinfo=TZ_SHANGHAI).timestamp())
        sp2_ts = int(datetime(2026, 11, 27, 20, 5, tzinfo=TZ_SHANGHAI).timestamp())

        payload = {
            "sp_no": "202611270088",
            "sp_name": "加班申请",
            "sp_status": 2,
            "apply_time": apply_ts,
            "applyer": {"userid": "ShiZhiTong"},
            "sp_record": [
                {
                    "sp_status": 2,
                    "approverattr": 1,
                    "details": [
                        {
                            "approver": {"userid": "KongZiChu"},
                            "speech": "同意，现场具备施工条件",
                            "sp_status": 2,
                            "sptime": sp1_ts,
                        }
                    ],
                },
                {
                    "sp_status": 2,
                    "approverattr": 1,
                    "details": [
                        {
                            "approver": {"userid": "XuHongWei"},
                            "speech": "批准",
                            "sp_status": 2,
                            "sptime": sp2_ts,
                        }
                    ],
                },
            ],
            "apply_data": {
                "contents": [
                    {
                        "control": "Selector",
                        "title": [{"text": "加班类型", "lang": "zh_CN"}],
                        "value": {
                            "selector": {
                                "type": "single",
                                "options": [
                                    {"key": "opt-1", "value": [{"text": "现场项目紧急加班"}]}
                                ],
                            }
                        },
                    },
                    {
                        "control": "Text",
                        "title": [{"text": "关联项目与客户名称", "lang": "zh_CN"}],
                        "value": {"text": "华能某电厂 #2 机组测温联调"},
                    },
                    {
                        "control": "Selector",
                        "title": [{"text": "现场加班具备条件确认", "lang": "zh_CN"}],
                        "value": {
                            "selector": {
                                "type": "multi",
                                "options": [
                                    {"key": "c1", "value": [{"text": "现场已具备施工/调试条件"}]},
                                    {"key": "c2", "value": [{"text": "业主/客户允许周末加班"}]},
                                    {"key": "c3", "value": [{"text": "现场配合人员到位"}]},
                                ],
                            }
                        },
                    },
                    {
                        "control": "Textarea",
                        "title": [{"text": "加班事由", "lang": "zh_CN"}],
                        "value": {"text": "业主停炉窗口仅限本周末，需完成探头标定"},
                    },
                    {
                        "control": "File",
                        "title": [{"text": "佐证附件", "lang": "zh_CN"}],
                        "value": {
                            "files": [
                                {"file_id": "file_confirm_01"},
                                {"file_id": "file_plan_02"},
                            ]
                        },
                    },
                ]
            },
        }

        parsed = extract_upgraded_approval_fields(payload)
        assert parsed["overtime_type"] == "现场项目紧急加班"
        assert parsed["project_customer"] == "华能某电厂 #2 机组测温联调"
        assert parsed["onsite_conditions"] == [
            "现场已具备施工/调试条件",
            "业主/客户允许周末加班",
            "现场配合人员到位",
        ]
        assert parsed["attachment_count"] == 2
        assert isinstance(parsed["submit_time"], datetime)
        assert (
            parsed["submit_time"].year,
            parsed["submit_time"].month,
            parsed["submit_time"].day,
            parsed["submit_time"].hour,
            parsed["submit_time"].minute,
        ) == (2026, 11, 27, 18, 30)
        assert [n["userid"] for n in parsed["approver_nodes"]] == ["KongZiChu", "XuHongWei"]
        assert "探头标定" in parsed["reason_text"]

    def test_extract_trip_outing_and_punch_correction_fields(self):
        """准确提取出差性质、食宿承担、外出类型与补卡原因类型。"""
        trip_payload = {
            "apply_data": {
                "contents": [
                    {
                        "control": "Selector",
                        "title": [{"text": "出差性质", "lang": "zh_CN"}],
                        "value": {
                            "selector": {
                                "type": "single",
                                "options": [{"value": [{"text": "客户现场安装/调试"}]}],
                            }
                        },
                    },
                    {
                        "control": "Selector",
                        "title": [{"text": "食宿是否由主办方/客户承担", "lang": "zh_CN"}],
                        "value": {
                            "selector": {
                                "type": "single",
                                "options": [{"value": [{"text": "否（全部自理）"}]}],
                            }
                        },
                    },
                    {
                        "control": "File",
                        "title": [{"text": "附件", "lang": "zh_CN"}],
                        "value": {"files": [{"file_id": "trip_notice_01"}]},
                    },
                ]
            }
        }
        trip = extract_upgraded_approval_fields(trip_payload)
        assert trip["trip_nature"] == "客户现场安装/调试"
        assert trip["meal_covered"] == "否（全部自理）"
        assert trip["attachment_count"] == 1

        outing_payload = {
            "apply_data": {
                "contents": [
                    {
                        "control": "Selector",
                        "title": [{"text": "外出类型", "lang": "zh_CN"}],
                        "value": {
                            "selector": {
                                "type": "single",
                                "options": [{"value": [{"text": "中午离园就餐"}]}],
                            }
                        },
                    }
                ]
            }
        }
        outing = extract_upgraded_approval_fields(outing_payload)
        assert outing["outing_type"] == "中午离园就餐"

        corr_payload = {
            "apply_data": {
                "contents": [
                    {
                        "control": "Selector",
                        "title": [{"text": "补卡原因类型", "lang": "zh_CN"}],
                        "value": {
                            "selector": {
                                "type": "single",
                                "options": [{"value": [{"text": "出差漏卡"}]}],
                            }
                        },
                    }
                ]
            }
        }
        corr = extract_upgraded_approval_fields(corr_payload)
        assert corr["correction_reason_type"] == "出差漏卡"

    def test_extract_empty_payload_returns_safe_defaults(self):
        """空或残缺审批报文不应报错，返回安全空默认值。"""
        parsed = extract_upgraded_approval_fields({})
        assert parsed["onsite_conditions"] == []
        assert parsed["attachment_count"] == 0
        assert parsed["submit_time"] is None
        assert parsed["approver_nodes"] == []


# ---------------------------------------------------------------------------
# 场景 4：上期红黄灯回刷自动清零与超 5 工作日升级
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRefreshOpenAlerts:
    def test_refresh_clears_covered_alerts_and_escalates_overdue_5d(self):
        """已补审批/现场日报自动清零，驳回单不清零，超 5 工作日标 overdue_5d=True。"""
        open_alerts = [
            {
                "alert_id": "ALT-001",
                "wecom_userid": "WangXu",
                "employee_name": "王旭",
                "event_date": date(2026, 11, 20),
                "created_date": date(2026, 11, 23),
                "alert_type": "missing_approval",
                "light": "yellow",
            },
            {
                "alert_id": "ALT-002",
                "wecom_userid": "ShiZhiTong",
                "employee_name": "石志同",
                "event_date": date(2026, 11, 21),
                "created_date": date(2026, 11, 23),
                "alert_type": "missing_field_report",
                "light": "yellow",
            },
            {
                "alert_id": "ALT-003",
                "wecom_userid": "NiuHaiQing",
                "employee_name": "牛海庆",
                "event_date": date(2026, 11, 25),
                "created_date": date(2026, 11, 25),
                "alert_type": "missing_approval",
                "light": "yellow",
            },
            {
                "alert_id": "ALT-004",
                "wecom_userid": "ZhaoYongCheng",
                "employee_name": "赵勇成",
                "event_date": date(2026, 11, 16),
                "created_date": date(2026, 11, 16),
                "alert_type": "missing_approval",
                "light": "yellow",
            },
        ]
        fresh_approvals = [
            {
                "approval_no": "SP-CORR-001",
                "wecom_userid": "WangXu",
                "approval_type": "punch_correction",
                "status": "approved",
                "start_time": datetime(2026, 11, 20, 9, 0),
                "end_time": datetime(2026, 11, 20, 17, 30),
            },
            {
                "approval_no": "SP-REJ-003",
                "wecom_userid": "NiuHaiQing",
                "approval_type": "leave",
                "status": "rejected",  # 已驳回绝不得清零
                "start_time": datetime(2026, 11, 25, 9, 0),
                "end_time": datetime(2026, 11, 25, 17, 30),
            },
        ]
        fresh_reports = [
            {
                "journal_uuid": "JRN-FIELD-002",
                "wecom_userid": "ShiZhiTong",
                "report_date": date(2026, 11, 21),
                "template_type": "field_daily_report",
            }
        ]

        res = refresh_open_alerts(
            open_alerts=open_alerts,
            fresh_approvals=fresh_approvals,
            fresh_reports=fresh_reports,
            as_of_date=date(2026, 11, 30),
            statutory_holidays=set(),
        )

        cleared_ids = {item["alert_id"] for item in res["cleared"]}
        still_open_ids = {item["alert_id"] for item in res["still_open"]}
        overdue_by_id = {item["alert_id"]: item for item in res["overdue_5d"]}

        assert cleared_ids == {"ALT-001", "ALT-002"}
        assert "ALT-003" in still_open_ids
        assert "ALT-003" not in overdue_by_id
        assert "ALT-004" in overdue_by_id
        assert overdue_by_id["ALT-004"]["overdue_5d"] is True

    def test_refresh_overdue_5d_excludes_statutory_holidays(self):
        """5 个工作日计时必须剔除法定节假日，避免节假日期间误升级。"""
        alert = [
            {
                "alert_id": "ALT-HOL-01",
                "wecom_userid": "WangXu",
                "employee_name": "王旭",
                "event_date": date(2026, 11, 20),
                "created_date": date(2026, 11, 20),
                "alert_type": "missing_approval",
                "light": "yellow",
            }
        ]
        # 11-20（周五）至 11-30（周一）中间有 6 个常规工作日：23,24,25,26,27,30
        no_hol = refresh_open_alerts(
            alert, [], [], as_of_date=date(2026, 11, 30), statutory_holidays=set()
        )
        assert len(no_hol["overdue_5d"]) == 1
        assert no_hol["overdue_5d"][0]["overdue_5d"] is True

        # 若 26、27 日为法定假日，则仅过 4 个工作日（未超 5 工作日）
        with_hol = refresh_open_alerts(
            alert,
            [],
            [],
            as_of_date=date(2026, 11, 30),
            statutory_holidays={date(2026, 11, 26), date(2026, 11, 27)},
        )
        assert with_hol["overdue_5d"] == []
        assert len(with_hol["still_open"]) == 1


# ---------------------------------------------------------------------------
# 场景 5：5 层联动硬算核心边界（月 4h 截断 + 超 2 次面谈 + 销售排除 + 全绿灯零案卷）
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestFiveLayerCoreBoundaries:
    def test_monthly_4h_passive_offset_cap_overflow_and_interview_list(self):
        """小王 3 次轻度缺口（2.0+1.5+2.0h）：4.0h 抵扣、1.5h 溢流无酬缺勤并进面谈名单。"""
        employees = [
            {
                "wecom_userid": "XiaoWang",
                "name": "小王",
                "company_name": COMPANY_WISSENTEK,
                "department": "产品开发与技术支持部",
                "role": "研发工程师",
                "is_active": True,
                "pm_owner": "王楠",
            }
        ]
        # 周期 2026-11-02（周一）至 2026-11-06（周五）：3 天轻度缺口（均 >= 4h），2 天满勤
        punches = [
            *_make_full_day_punches("XiaoWang", [date(2026, 11, 2)], (9, 0), (15, 30)),  # 缺 2.0h
            *_make_full_day_punches("XiaoWang", [date(2026, 11, 3)], (9, 0), (17, 30)),  # 满勤
            *_make_full_day_punches("XiaoWang", [date(2026, 11, 4)], (9, 0), (16, 0)),   # 缺 1.5h
            *_make_full_day_punches("XiaoWang", [date(2026, 11, 5)], (9, 0), (17, 30)),  # 满勤
            *_make_full_day_punches("XiaoWang", [date(2026, 11, 6)], (9, 0), (15, 30)),  # 缺 2.0h
        ]
        opening_quotas = {"XiaoWang": {"annual_h": 16.0, "comp_h": 12.0}}
        live_quotas = {"XiaoWang": {"annual_h": 16.0, "comp_h": 12.0}}

        res = run_five_layer_hard_rules(
            employees=employees,
            punches=punches,
            approvals=[],
            reports=[],
            live_quotas=live_quotas,
            opening_quotas=opening_quotas,
            period_start=date(2026, 11, 2),
            period_end=date(2026, 11, 6),
        )

        row = _row_by_userid(res["employee_rows"], "XiaoWang")
        assert row.deducted_h == pytest.approx(4.0)
        assert row.unpaid_absence_h == pytest.approx(1.5)
        assert row.suspected_absent_days == 0.0
        # 第 5 层联动：应有余额只扣 4.0h（绝不多扣溢流的 1.5h）
        assert row.expected_comp_h == pytest.approx(8.0)
        assert any("小王" in item for item in res["interview_list"])

    def test_sales_excluded_roles_get_zero_weekend_comp_and_flagged_in_dossier(self):
        """销售经理与销售助理即使获批周末加班，绝不记调休小时，案卷标注 is_sales_excluded=True。"""
        assert "销售经理" in settings.SALES_EXCLUDED_ROLES
        assert "销售助理" in settings.SALES_EXCLUDED_ROLES

        employees = [
            {
                "wecom_userid": "LiuJiaMing",
                "name": "刘家明",
                "company_name": COMPANY_PALMARY,
                "department": "销售部",
                "role": "销售经理",
                "is_active": True,
                "pm_owner": "杨丽丽",
            },
            {
                "wecom_userid": "ZhangZhuLi",
                "name": "张助理",
                "company_name": COMPANY_PALMARY,
                "department": "销售部",
                "role": "销售助理",
                "is_active": True,
                "pm_owner": "杨丽丽",
            },
        ]
        workdays = [date(2026, 11, d) for d in range(2, 7)]
        punches = (
            _make_full_day_punches("LiuJiaMing", workdays)
            + _make_full_day_punches("ZhangZhuLi", workdays)
            + _make_full_day_punches("LiuJiaMing", [date(2026, 11, 7)], (9, 0), (17, 0))
            + _make_full_day_punches("ZhangZhuLi", [date(2026, 11, 7)], (9, 0), (17, 0))
        )
        approvals = [
            {
                "approval_no": "SP-SALES-OT-1",
                "wecom_userid": "LiuJiaMing",
                "approval_type": "overtime",
                "status": "approved",
                "start_time": datetime(2026, 11, 7, 9, 0),
                "end_time": datetime(2026, 11, 7, 17, 0),
                "duration_hours": 8.0,
                "approver_nodes": [{"userid": "YangLiLi", "sp_status": 2}],
                "reason_text": "周末拜访客户",
            },
            {
                "approval_no": "SP-SALES-OT-2",
                "wecom_userid": "ZhangZhuLi",
                "approval_type": "overtime",
                "status": "approved",
                "start_time": datetime(2026, 11, 7, 9, 0),
                "end_time": datetime(2026, 11, 7, 17, 0),
                "duration_hours": 8.0,
                "approver_nodes": [{"userid": "YangLiLi", "sp_status": 2}],
                "reason_text": "协助销售标书整理",
            },
        ]
        quotas = {
            "LiuJiaMing": {"annual_h": 24.0, "comp_h": 0.0},
            "ZhangZhuLi": {"annual_h": 16.0, "comp_h": 0.0},
        }

        res = run_five_layer_hard_rules(
            employees=employees,
            punches=punches,
            approvals=approvals,
            reports=[],
            live_quotas=quotas,
            opening_quotas=quotas,
            period_start=date(2026, 11, 2),
            period_end=date(2026, 11, 8),
        )

        for uid in ("LiuJiaMing", "ZhangZhuLi"):
            row = _row_by_userid(res["employee_rows"], uid)
            assert row.ot_weekend_h == 0.0
            assert row.expected_comp_h == 0.0

            dossiers = [d for d in res["dossiers"] if d.wecom_userid == uid]
            assert len(dossiers) >= 1
            assert all(isinstance(d, CaseDossier) and d.is_sales_excluded is True for d in dossiers)

    def test_regular_full_attendance_employee_auto_green_without_dossier(self):
        """常规满勤无异常员工直接纯代码绿灯放行，不生成 CaseDossier（0 次大模型调用）。"""
        employees = [
            {
                "wecom_userid": "LiWenYing",
                "name": "李文颖",
                "company_name": COMPANY_WISSENTEK,
                "department": "产品开发与技术支持部",
                "role": "研发工程师",
                "is_active": True,
                "pm_owner": "王楠",
            }
        ]
        workdays = [date(2026, 11, d) for d in range(2, 7)]
        punches = _make_full_day_punches("LiWenYing", workdays)
        quotas = {"LiWenYing": {"annual_h": 24.0, "comp_h": 8.0}}

        res = run_five_layer_hard_rules(
            employees=employees,
            punches=punches,
            approvals=[],
            reports=[],
            live_quotas=quotas,
            opening_quotas=quotas,
            period_start=date(2026, 11, 2),
            period_end=date(2026, 11, 6),
        )

        assert res["auto_green_count"] == 1
        assert res["dossiers"] == []
        row = _row_by_userid(res["employee_rows"], "LiWenYing")
        assert row.deducted_h == 0.0
        assert row.unpaid_absence_h == 0.0
        assert row.suspected_absent_days == 0.0


# ---------------------------------------------------------------------------
# 场景 6：法定节假日加班禁转调休 + 审批流程 6.8 合规拦截 + 作废单剔除
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestHolidayOvertimeComplianceAndVoidFilter:
    def test_rejected_and_cancelled_approvals_excluded_in_layer1(self):
        """已驳回与已撤销审批单必须在第 1 层彻底剔除，不得计入工时或加班。"""
        employees = [
            {
                "wecom_userid": "WangXu",
                "name": "王旭",
                "company_name": COMPANY_WISSENTEK,
                "department": "产品开发与技术支持部",
                "role": "技术支持工程师",
                "is_active": True,
                "pm_owner": "孔紫初",
            }
        ]
        # 周二仅干 6.0h（少 2.0h），其余 4 天满勤
        punches = [
            *_make_full_day_punches("WangXu", [date(2026, 11, 2)], (9, 0), (17, 30)),
            *_make_full_day_punches("WangXu", [date(2026, 11, 3)], (9, 0), (15, 30)),
            *_make_full_day_punches("WangXu", [date(2026, 11, 4)], (9, 0), (17, 30)),
            *_make_full_day_punches("WangXu", [date(2026, 11, 5)], (9, 0), (17, 30)),
            *_make_full_day_punches("WangXu", [date(2026, 11, 6)], (9, 0), (17, 30)),
        ]
        approvals = [
            {
                "approval_no": "SP-VOID-OT-WKND",
                "wecom_userid": "WangXu",
                "approval_type": "overtime",
                "status": "rejected",
                "start_time": datetime(2026, 11, 7, 9, 0),
                "end_time": datetime(2026, 11, 7, 17, 0),
                "duration_hours": 8.0,
            },
            {
                "approval_no": "SP-VOID-OT-WKDY",
                "wecom_userid": "WangXu",
                "approval_type": "overtime",
                "status": "cancelled",
                "start_time": datetime(2026, 11, 4, 18, 0),
                "end_time": datetime(2026, 11, 4, 22, 0),
                "duration_hours": 4.0,
            },
            {
                "approval_no": "SP-VOID-LEAVE",
                "wecom_userid": "WangXu",
                "approval_type": "leave",
                "sub_type": "annual_leave",
                "status": "cancelled",
                "start_time": datetime(2026, 11, 3, 15, 30),
                "end_time": datetime(2026, 11, 3, 17, 30),
                "duration_hours": 2.0,
            },
        ]
        quotas = {"WangXu": {"annual_h": 16.0, "comp_h": 16.0}}

        res = run_five_layer_hard_rules(
            employees=employees,
            punches=punches,
            approvals=approvals,
            reports=[],
            live_quotas=quotas,
            opening_quotas=quotas,
            period_start=date(2026, 11, 2),
            period_end=date(2026, 11, 8),
        )

        row = _row_by_userid(res["employee_rows"], "WangXu")
        assert row.ot_weekend_h == 0.0
        assert row.ot_weekday_h == 0.0
        assert row.annual_leave_h == 0.0
        assert row.comp_leave_h == 0.0
        # 撤销的请假单已剔除，周二 2.0h 缺口必须如实计入抵扣
        assert row.deducted_h == pytest.approx(2.0)

    def test_statutory_holiday_overtime_goes_to_holiday_300_never_weekend_comp(self):
        """法定节假日加班（哪怕落在周六）必须归入 ot_holiday_h（300%），绝不计入 ot_weekend_h。"""
        employees = [
            {
                "wecom_userid": "ShiZhiTong",
                "name": "石志同",
                "company_name": COMPANY_WISSENTEK,
                "department": "产品开发与技术支持部",
                "role": "技术支持工程师",
                "is_active": True,
                "pm_owner": "孔紫初",
            }
        ]
        national_day_holidays = {
            date(2026, 10, 1),
            date(2026, 10, 2),
            date(2026, 10, 3),  # 国庆法定假日且恰逢周六
        }
        punches = _make_full_day_punches("ShiZhiTong", [date(2026, 10, 3)], (9, 0), (17, 0))
        approvals = [
            {
                "approval_no": "SP-NAT-OT-1",
                "wecom_userid": "ShiZhiTong",
                "approval_type": "overtime",
                "sub_type": "weekend_comp",  # 刻意伪装成周末调休，规则必须强制拦住
                "status": "approved",
                "start_time": datetime(2026, 10, 3, 9, 0),
                "end_time": datetime(2026, 10, 3, 17, 0),
                "duration_hours": 8.0,
                "approver_nodes": [
                    {"userid": "KongZiChu", "name": "孔紫初", "sp_status": 2},
                    {"userid": "XuHongWei", "name": "徐宏玮", "sp_status": 2},
                ],
                "reason_text": "国庆现场应急抢修",
            }
        ]
        quotas = {"ShiZhiTong": {"annual_h": 16.0, "comp_h": 10.0}}

        res = run_five_layer_hard_rules(
            employees=employees,
            punches=punches,
            approvals=approvals,
            reports=[],
            live_quotas=quotas,
            opening_quotas=quotas,
            period_start=date(2026, 10, 1),
            period_end=date(2026, 10, 3),
            statutory_holidays=national_day_holidays,
        )

        row = _row_by_userid(res["employee_rows"], "ShiZhiTong")
        assert row.ot_holiday_h == pytest.approx(8.0)
        assert row.ot_weekend_h == 0.0
        assert row.expected_comp_h == pytest.approx(10.0)
        dossiers = [d for d in res["dossiers"] if d.wecom_userid == "ShiZhiTong"]
        assert len(dossiers) >= 1
        assert any(d.is_statutory_holiday is True for d in dossiers)

    def test_tech_support_rule_6_8_missing_two_level_approval_flagged(self):
        """技术支持部（牛海庆/石志同/赵勇成/王旭）加班或出差缺孔紫初→徐宏玮两级审批，必记违规。"""
        employees = [
            {
                "wecom_userid": "NiuHaiQing",
                "name": "牛海庆",
                "company_name": COMPANY_WISSENTEK,
                "department": "产品开发与技术支持部",
                "role": "技术支持工程师",
                "is_active": True,
                "pm_owner": "孔紫初",
            },
            {
                "wecom_userid": "WangXu",
                "name": "王旭",
                "company_name": COMPANY_WISSENTEK,
                "department": "产品开发与技术支持部",
                "role": "技术支持工程师",
                "is_active": True,
                "pm_owner": "孔紫初",
            },
            {
                "wecom_userid": "ShiZhiTong",
                "name": "石志同",
                "company_name": COMPANY_WISSENTEK,
                "department": "产品开发与技术支持部",
                "role": "技术支持工程师",
                "is_active": True,
                "pm_owner": "孔紫初",
            },
        ]
        workdays = [date(2026, 11, d) for d in range(2, 7)]
        punches = (
            _make_full_day_punches("NiuHaiQing", workdays)
            + _make_full_day_punches("WangXu", workdays)
            + _make_full_day_punches("ShiZhiTong", workdays)
        )
        approvals = [
            {
                "approval_no": "SP-OT-MISSING-XU",
                "wecom_userid": "NiuHaiQing",
                "approval_type": "overtime",
                "status": "approved",
                "start_time": datetime(2026, 11, 7, 9, 0),
                "end_time": datetime(2026, 11, 7, 17, 0),
                "duration_hours": 8.0,
                "approver_nodes": [{"userid": "KongZiChu", "name": "孔紫初", "sp_status": 2}],
            },
            {
                "approval_no": "SP-TRIP-MISSING-KONG",
                "wecom_userid": "WangXu",
                "approval_type": "business_trip",
                "status": "approved",
                "start_time": datetime(2026, 11, 4, 8, 30),
                "end_time": datetime(2026, 11, 5, 17, 30),
                "duration_hours": 16.0,
                "approver_nodes": [{"userid": "XuHongWei", "name": "徐宏玮", "sp_status": 2}],
            },
            {
                "approval_no": "SP-OT-COMPLETE",
                "wecom_userid": "ShiZhiTong",
                "approval_type": "overtime",
                "status": "approved",
                "start_time": datetime(2026, 11, 7, 9, 0),
                "end_time": datetime(2026, 11, 7, 17, 0),
                "duration_hours": 8.0,
                "approver_nodes": [
                    {"userid": "KongZiChu", "name": "孔紫初", "sp_status": 2},
                    {"userid": "XuHongWei", "name": "徐宏玮", "sp_status": 2},
                ],
            },
        ]
        quotas = {
            "NiuHaiQing": {"annual_h": 16.0, "comp_h": 16.0},
            "WangXu": {"annual_h": 16.0, "comp_h": 16.0},
            "ShiZhiTong": {"annual_h": 16.0, "comp_h": 16.0},
        }

        res = run_five_layer_hard_rules(
            employees=employees,
            punches=punches,
            approvals=approvals,
            reports=[],
            live_quotas=quotas,
            opening_quotas=quotas,
            period_start=date(2026, 11, 2),
            period_end=date(2026, 11, 8),
        )

        violations = res["compliance_violations"]
        flagged_sp_nos = {v.get("approval_no") for v in violations}
        assert "SP-OT-MISSING-XU" in flagged_sp_nos
        assert "SP-TRIP-MISSING-KONG" in flagged_sp_nos
        assert "SP-OT-COMPLETE" not in flagged_sp_nos


# ---------------------------------------------------------------------------
# 场景 7：余额双向对账差异与超 32h 调休名单（第 5 层）
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestLayer5ReconciliationAndCompBacklog:
    def test_quota_diff_reconciliation_and_comp_over_32h_active_only(self):
        """第 5 层双向对账产出准确 QuotaDiffRow；仅在职且调休 > 32.0h 进入 comp_over_32h。"""
        employees = [
            {
                "wecom_userid": "WangXu",
                "name": "王旭",
                "company_name": COMPANY_WISSENTEK,
                "department": "产品开发与技术支持部",
                "role": "技术支持工程师",
                "is_active": True,
                "pm_owner": "孔紫初",
            },
            {
                "wecom_userid": "ChenXi",
                "name": "陈晞",
                "company_name": COMPANY_PALMARY,
                "department": "业务支持和资源管理部",
                "role": "运营支持",
                "is_active": True,
                "pm_owner": "徐宏玮",
            },
            {
                "wecom_userid": "LiuYe",
                "name": "刘页",
                "company_name": COMPANY_WISSENTEK,
                "department": "产品开发与技术支持部",
                "role": "已离职工程师",
                "is_active": False,  # 离职残留人员不得进入在职超 32h 催休名单
                "pm_owner": "孔紫初",
            },
        ]
        workdays = [date(2026, 11, d) for d in range(2, 7)]
        # 王旭 11-02 上午请调休假 4h，下午 13:30-17:30 干满 4h；其余 4 天满勤
        punches = (
            _make_full_day_punches("WangXu", [date(2026, 11, 2)], (13, 30), (17, 30))
            + _make_full_day_punches("WangXu", workdays[1:])
            + _make_full_day_punches("ChenXi", workdays)
        )
        approvals = [
            {
                "approval_no": "SP-COMP-LEAVE-1",
                "wecom_userid": "WangXu",
                "approval_type": "leave",
                "sub_type": "compensatory_leave",
                "status": "approved",
                "start_time": datetime(2026, 11, 2, 9, 0),
                "end_time": datetime(2026, 11, 2, 13, 0),
                "duration_hours": 4.0,
            }
        ]
        opening_quotas = {
            "WangXu": {"annual_h": 16.0, "comp_h": 44.0},   # 扣 4.0h 后应有 40.0h
            "ChenXi": {"annual_h": 16.0, "comp_h": 32.0},   # 刚好 32.0h（边界不超 32h）
            "LiuYe": {"annual_h": 0.0, "comp_h": 61.5},     # 离职人员
        }
        live_quotas = {
            "WangXu": {"annual_h": 16.0, "comp_h": 48.0},   # 现网多出 8.0h，差额 -8.0h
            "ChenXi": {"annual_h": 16.0, "comp_h": 32.0},   # 现网一致，无差异
            "LiuYe": {"annual_h": 0.0, "comp_h": 61.5},
        }

        res = run_five_layer_hard_rules(
            employees=employees,
            punches=punches,
            approvals=approvals,
            reports=[],
            live_quotas=live_quotas,
            opening_quotas=opening_quotas,
            period_start=date(2026, 11, 2),
            period_end=date(2026, 11, 6),
        )

        # 1) 余额双向对账差异
        wang_diffs = [
            q for q in res["quota_diffs"]
            if isinstance(q, QuotaDiffRow) and q.name == "王旭"
        ]
        assert len(wang_diffs) == 1
        assert wang_diffs[0].expected_h == pytest.approx(40.0)
        assert wang_diffs[0].wecom_live_h == pytest.approx(48.0)
        assert wang_diffs[0].diff_h == pytest.approx(-8.0)
        assert all(q.name != "陈晞" for q in res["quota_diffs"])

        # 2) 超 32h 调休名单（仅在职员工，严格 > 32.0h）
        backlog_names = {b.name for b in res["comp_over_32h"]}
        assert "王旭" in backlog_names
        assert "陈晞" not in backlog_names
        assert "刘页" not in backlog_names

        wang_backlog = [
            b for b in res["comp_over_32h"]
            if isinstance(b, CompBacklogRow) and b.name == "王旭"
        ][0]
        assert wang_backlog.balance_h > settings.VACATION_COMP_BACKLOG_WARN_HOURS
        assert wang_backlog.balance_days == pytest.approx(wang_backlog.balance_h / 8.0)
        assert wang_backlog.pm_owner == "孔紫初"
