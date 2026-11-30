"""🔴 红区数据契约：考勤智能体工作流全链路强类型定义（Pydantic v2）。"""
from __future__ import annotations

from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, Field


class AuditTriggerType(str, Enum):
    WEEKLY_MONDAY = "weekly_monday"
    MONTHLY_25TH = "monthly_25th"
    MANUAL = "manual"


class TrafficLight(str, Enum):
    GREEN = "green"
    YELLOW = "yellow"
    RED = "red"
    MANUAL_REVIEW = "manual_review"


class OvertimeCategory(str, Enum):
    WEEKDAY_150 = "weekday_150"
    WEEKEND_COMP = "weekend_comp"
    HOLIDAY_300 = "holiday_300"
    EXCLUDED_SALES = "excluded_sales"


class AnnualBaselineMeta(BaseModel):
    audit_year: int
    baseline_start: date
    as_of_date: date
    is_initialized: bool = False
    headcount: int = 0


class RawEvidenceBundle(BaseModel):
    raw_punches: str = "无打卡记录"
    raw_approval_no: str = ""
    raw_approval_type: str = ""
    raw_approval_status: str = ""
    raw_approval_submit_time: str = ""
    raw_approval_range: str = ""
    raw_approval_nodes: str = ""
    raw_approval_reason: str = ""
    raw_form_fields: str = ""
    raw_daily_report: str = "未提交"
    raw_service_report: str = "不适用 / 未提交"
    raw_morning_brief: str = "无"


class CaseDossier(BaseModel):
    case_id: str = Field(..., description="短编号，如 CASE-01")
    employee_name: str
    wecom_userid: str
    company_name: str
    department: str
    role: str
    is_sales_excluded: bool = False
    event_date: date
    rule_candidates: list[str] = Field(default_factory=list)
    available_short_ids: list[str] = Field(default_factory=list)
    is_statutory_holiday: bool = False
    is_summer_high_temp_month: bool = False
    approved_overtime_hours: float = 0.0
    month_passive_offset_used_h: float = 0.0
    raw_evidence: RawEvidenceBundle = Field(default_factory=RawEvidenceBundle)


class CaseVerdict(BaseModel):
    case_id: str
    employee_name: str
    event_date: date
    rule_id: str
    light: TrafficLight
    category_title: str
    cited_short_ids: list[str] = Field(default_factory=list)
    recommended_comp_hours: float = Field(default=0.0, ge=0.0)
    recommended_passive_offset_h: float = Field(default=0.0, ge=0.0)
    recommended_subsidy_yuan: float = Field(default=0.0, ge=0.0)
    recommended_meal_yuan: float = Field(default=0.0, ge=0.0)
    recommended_high_temp_yuan: float = Field(default=0.0, ge=0.0)
    is_objective_standby: bool = False
    is_air_conditioned_indoor: bool = False
    verdict_reason: str
    action_owner: str
    recommended_action: str
    clearance_deadline: str = ""


class VerificationError(BaseModel):
    case_id: str
    check_code: str
    message: str


class VerificationResult(BaseModel):
    passed: bool
    errors: list[VerificationError] = Field(default_factory=list)


class AnomalyCard(BaseModel):
    badge: str
    light: TrafficLight
    employee_name: str
    company_name: str
    department: str
    event_date: date
    category_title: str
    rule_id: str
    is_overdue_5d: bool = False
    evidence: RawEvidenceBundle
    verdict_reason: str
    action_owner: str
    recommended_action: str
    clearance_deadline: str = ""


class EmployeePeriodRow(BaseModel):
    name: str
    wecom_userid: str
    company_name: str
    dept: str
    role_tag: str
    expected_days: float = 0.0
    actual_days: float = 0.0
    expected_reports: int = 0
    actual_reports: int = 0
    annual_leave_h: float = 0.0
    comp_leave_h: float = 0.0
    sick_leave_h: float = 0.0
    personal_leave_h: float = 0.0
    other_leave_h: float = 0.0
    deducted_h: float = 0.0
    unpaid_absence_h: float = 0.0
    suspected_absent_days: float = 0.0
    ot_weekday_h: float = 0.0
    ot_weekend_h: float = 0.0
    ot_holiday_h: float = 0.0
    trip_days: float = 0.0
    subsidy_yuan: float = 0.0
    meal_yuan: float = 0.0
    high_temp_yuan: float = 0.0
    expected_annual_h: float = 0.0
    live_annual_h: float = 0.0
    expected_comp_h: float = 0.0
    live_comp_h: float = 0.0
    status_badge: str = "🟢 正常"


class CompanySummaryRow(BaseModel):
    company_name: str
    headcount: int = 0
    green_count: int = 0
    yellow_count: int = 0
    red_count: int = 0
    cleared_prev_count: int = 0
    overdue_5d_count: int = 0
    ot_weekday_h: float = 0.0
    ot_weekend_h: float = 0.0
    ot_holiday_h: float = 0.0
    trip_days: float = 0.0
    allowance_total_yuan: float = 0.0


class QuotaDiffRow(BaseModel):
    name: str
    company: str
    leave_type: str
    expected_h: float
    wecom_live_h: float
    diff_h: float
    reason_and_sp_nos: str


class CompBacklogRow(BaseModel):
    name: str
    company: str
    dept: str
    balance_h: float
    balance_days: float
    pm_owner: str


class AuditTraceSummary(BaseModel):
    baseline_status: str
    punch_count: int = 0
    approval_count: int = 0
    journal_count: int = 0
    quota_count: int = 0
    prev_open_total: int = 0
    prev_cleared: int = 0
    prev_still_open: int = 0
    prev_overdue_5d: int = 0
    llm_case_count: int = 0
    auto_green_count: int = 0
    avg_tool_steps: float = 0.0
    verify_pass_first: int = 0
    verify_pass_retry: int = 0
    verify_circuit_break: int = 0
    excel_archive_path: str = ""


class StandardAuditReport(BaseModel):
    audit_year: int
    trigger_type: AuditTriggerType
    audit_type_label: str
    period_code: str
    period_start: date
    period_end: date
    baseline_as_of: date
    generated_at: datetime
    company_summaries: list[CompanySummaryRow] = Field(default_factory=list)
    anomalies: list[AnomalyCard] = Field(default_factory=list)
    employee_rows: list[EmployeePeriodRow] = Field(default_factory=list)
    comp_over_32h: list[CompBacklogRow] = Field(default_factory=list)
    quota_diffs: list[QuotaDiffRow] = Field(default_factory=list)
    resigned_leftovers: list[str] = Field(default_factory=list)
    vacation_config_issues: list[str] = Field(default_factory=list)
    interview_list: list[str] = Field(default_factory=list)
    missing_daily_reports: list[str] = Field(default_factory=list)
    rolling_12m_warnings: list[str] = Field(default_factory=list)
    data_gaps: list[str] = Field(default_factory=list)
    data_complete: bool = True
    trace: AuditTraceSummary
