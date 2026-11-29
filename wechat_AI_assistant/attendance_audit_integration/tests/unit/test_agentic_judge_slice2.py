"""Slice 2 独立黑盒契约测试：阶段 2 单脑 ReAct 查档研判 + 阶段 3 客观验钞与局部熔断。

严格按红绿 TDD 规范编写，仅依赖公开数据契约与入口签名，禁止碰触内部实现细节。
"""
from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from attendance_audit_integration.schemas import (
    CaseDossier,
    CaseVerdict,
    RawEvidenceBundle,
    TrafficLight,
    VerificationError,
)
from attendance_audit_integration.services.agentic_judge import (
    ReadonlyArchiveToolbox,
    run_agentic_judgement_with_verification,
)
from attendance_audit_integration.verifier import verify_verdicts


def _make_dossier(
    case_id: str = "CASE-01",
    *,
    employee_name: str = "张三",
    wecom_userid: str = "zhangsan",
    company_name: str = "北京帕莫瑞科技有限公司",
    department: str = "研发部",
    role: str = "工程师",
    is_sales_excluded: bool = False,
    event_date: date = date(2026, 8, 22),
    available_short_ids: list[str] | None = None,
    is_statutory_holiday: bool = False,
    is_summer_high_temp_month: bool = True,
    approved_overtime_hours: float = 4.0,
    month_passive_offset_used_h: float = 0.0,
) -> CaseDossier:
    return CaseDossier(
        case_id=case_id,
        employee_name=employee_name,
        wecom_userid=wecom_userid,
        company_name=company_name,
        department=department,
        role=role,
        is_sales_excluded=is_sales_excluded,
        event_date=event_date,
        rule_candidates=["R-OT-WEEKEND"],
        available_short_ids=(
            list(available_short_ids)
            if available_short_ids is not None
            else ["SP-2026-001", "RPT-001"]
        ),
        is_statutory_holiday=is_statutory_holiday,
        is_summer_high_temp_month=is_summer_high_temp_month,
        approved_overtime_hours=approved_overtime_hours,
        month_passive_offset_used_h=month_passive_offset_used_h,
        raw_evidence=RawEvidenceBundle(
            raw_punches="09:02 - 13:10",
            raw_approval_no="SP-2026-001",
            raw_approval_type="加班申请",
            raw_approval_status="已通过",
            raw_daily_report="RPT-001 客户现场调试设备",
        ),
    )


def _make_verdict(
    case_id: str = "CASE-01",
    *,
    employee_name: str = "张三",
    event_date: date = date(2026, 8, 22),
    rule_id: str = "R-OT-WEEKEND",
    light: TrafficLight = TrafficLight.GREEN,
    category_title: str = "周末加班核验",
    cited_short_ids: list[str] | None = None,
    recommended_comp_hours: float = 4.0,
    recommended_passive_offset_h: float = 0.0,
    recommended_subsidy_yuan: float = 0.0,
    recommended_meal_yuan: float = 0.0,
    recommended_high_temp_yuan: float = 0.0,
    is_objective_standby: bool = False,
    is_air_conditioned_indoor: bool = False,
    verdict_reason: str = "已核对加班审批单 SP-2026-001 与现场日报 RPT-001，符合周末调休条件。",
    action_owner: str = "人事专员",
    recommended_action: str = "按审批时长登记 4.0 小时调休额度。",
    clearance_deadline: str = "",
) -> CaseVerdict:
    return CaseVerdict(
        case_id=case_id,
        employee_name=employee_name,
        event_date=event_date,
        rule_id=rule_id,
        light=light,
        category_title=category_title,
        cited_short_ids=(
            list(cited_short_ids) if cited_short_ids is not None else ["SP-2026-001", "RPT-001"]
        ),
        recommended_comp_hours=recommended_comp_hours,
        recommended_passive_offset_h=recommended_passive_offset_h,
        recommended_subsidy_yuan=recommended_subsidy_yuan,
        recommended_meal_yuan=recommended_meal_yuan,
        recommended_high_temp_yuan=recommended_high_temp_yuan,
        is_objective_standby=is_objective_standby,
        is_air_conditioned_indoor=is_air_conditioned_indoor,
        verdict_reason=verdict_reason,
        action_owner=action_owner,
        recommended_action=recommended_action,
        clearance_deadline=clearance_deadline,
    )


# ---------------------------------------------------------------------------
# 场景 1：阶段 3 验钞机 — 单号/人名/日期存在性与 1:1 覆盖核验
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_verify_verdicts_valid_cases_pass() -> None:
    """合法裁决（短编号存在、人名日期一致、1:1 覆盖、金额与时长在红线内）必须一次通过。"""
    dossiers = [
        _make_dossier(
            "CASE-01",
            employee_name="张三",
            event_date=date(2026, 8, 22),
            available_short_ids=["SP-2026-001", "RPT-001"],
            approved_overtime_hours=4.0,
            month_passive_offset_used_h=3.0,
            is_summer_high_temp_month=True,
        ),
        _make_dossier(
            "CASE-02",
            employee_name="李四",
            wecom_userid="lisi",
            event_date=date(2026, 7, 15),
            available_short_ids=["SP-2026-002"],
            approved_overtime_hours=0.0,
            month_passive_offset_used_h=3.5,
            is_summer_high_temp_month=True,
        ),
    ]
    verdicts = [
        _make_verdict(
            "CASE-01",
            employee_name="张三",
            event_date=date(2026, 8, 22),
            cited_short_ids=["SP-2026-001", "RPT-001"],
            recommended_comp_hours=4.0,
            recommended_passive_offset_h=1.0,
            recommended_meal_yuan=50.0,
            recommended_high_temp_yuan=100.0,
            is_objective_standby=True,
            is_air_conditioned_indoor=False,
        ),
        _make_verdict(
            "CASE-02",
            employee_name="李四",
            event_date=date(2026, 7, 15),
            cited_short_ids=["SP-2026-002"],
            recommended_comp_hours=0.0,
            recommended_passive_offset_h=0.5,
            recommended_meal_yuan=50.0,
            recommended_high_temp_yuan=100.0,
            is_objective_standby=True,
            is_air_conditioned_indoor=False,
        ),
    ]

    result = verify_verdicts(dossiers, verdicts)

    assert result.passed is True
    assert result.errors == []


@pytest.mark.unit
def test_verify_verdicts_rejects_nonexistent_short_id() -> None:
    """引用不存在的短编号（如 SP-FAKE-999）必须拦截并返回对应 case_id 的报错。"""
    dossier = _make_dossier("CASE-01", available_short_ids=["SP-2026-001", "RPT-001"])
    verdict = _make_verdict("CASE-01", cited_short_ids=["SP-2026-001", "SP-FAKE-999"])

    result = verify_verdicts([dossier], [verdict])

    assert result.passed is False
    assert any(
        isinstance(err, VerificationError)
        and err.case_id == "CASE-01"
        and bool(err.check_code.strip())
        and bool(err.message.strip())
        for err in result.errors
    )


@pytest.mark.unit
def test_verify_verdicts_rejects_mismatched_employee_name_or_date() -> None:
    """张冠李戴写错员工姓名或事件日期时必须拦截并返回对应 case_id。"""
    dossier = _make_dossier("CASE-01", employee_name="张三", event_date=date(2026, 8, 22))

    wrong_name_verdict = _make_verdict(
        "CASE-01", employee_name="王五", event_date=date(2026, 8, 22)
    )
    name_result = verify_verdicts([dossier], [wrong_name_verdict])
    assert name_result.passed is False
    assert any(err.case_id == "CASE-01" for err in name_result.errors)

    wrong_date_verdict = _make_verdict(
        "CASE-01", employee_name="张三", event_date=date(2026, 8, 23)
    )
    date_result = verify_verdicts([dossier], [wrong_date_verdict])
    assert date_result.passed is False
    assert any(err.case_id == "CASE-01" for err in date_result.errors)


@pytest.mark.unit
def test_verify_verdicts_rejects_missing_extra_and_duplicate_case_ids() -> None:
    """漏审某条 case_id、凭空多编 case_id 或重复 case_id 顶替总数都必须拦截。"""
    d1 = _make_dossier("CASE-01", employee_name="张三")
    d2 = _make_dossier("CASE-02", employee_name="李四", wecom_userid="lisi")
    v1 = _make_verdict("CASE-01", employee_name="张三")
    v_fake = _make_verdict("CASE-99", employee_name="凭空人")

    # 1. 漏审 CASE-02
    missing_result = verify_verdicts([d1, d2], [v1])
    assert missing_result.passed is False
    assert any(err.case_id == "CASE-02" for err in missing_result.errors)

    # 2. 凭空多编 CASE-99
    extra_result = verify_verdicts([d1], [v1, v_fake])
    assert extra_result.passed is False
    assert any(err.case_id == "CASE-99" for err in extra_result.errors)

    # 3. 重复提交 CASE-01 冒充 2 条总数（同时漏审 CASE-02）
    dup_result = verify_verdicts([d1, d2], [v1, v1])
    assert dup_result.passed is False
    assert any(err.case_id in {"CASE-01", "CASE-02"} for err in dup_result.errors)


# ---------------------------------------------------------------------------
# 场景 2：阶段 3 验钞机 — 五条钱和假期制度硬红线拦截
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_verify_verdicts_redline_statutory_holiday_forbids_comp_leave() -> None:
    """红线 1：法定节假日加班严禁建议转调休（recommended_comp_hours > 0 必拦）。"""
    dossier = _make_dossier(
        "CASE-HOL-01",
        event_date=date(2026, 10, 1),
        is_statutory_holiday=True,
        approved_overtime_hours=8.0,
    )
    bad_verdict = _make_verdict(
        "CASE-HOL-01",
        event_date=date(2026, 10, 1),
        light=TrafficLight.GREEN,
        recommended_comp_hours=4.0,
    )

    bad_result = verify_verdicts([dossier], [bad_verdict])
    assert bad_result.passed is False
    assert any(err.case_id == "CASE-HOL-01" for err in bad_result.errors)

    good_verdict = bad_verdict.model_copy(update={"recommended_comp_hours": 0.0})
    good_result = verify_verdicts([dossier], [good_verdict])
    assert good_result.passed is True


@pytest.mark.unit
def test_verify_verdicts_redline_sales_excluded_forbids_subsidy_and_comp() -> None:
    """红线 2：销售排除岗位建议出差补助 > 0 或加班调休 > 0 均必拦。"""
    dossier = _make_dossier(
        "CASE-SALES-01",
        role="销售经理",
        is_sales_excluded=True,
        approved_overtime_hours=4.0,
    )

    bad_subsidy = _make_verdict(
        "CASE-SALES-01",
        recommended_comp_hours=0.0,
        recommended_subsidy_yuan=100.0,
    )
    subsidy_result = verify_verdicts([dossier], [bad_subsidy])
    assert subsidy_result.passed is False
    assert any(err.case_id == "CASE-SALES-01" for err in subsidy_result.errors)

    bad_comp = _make_verdict(
        "CASE-SALES-01",
        recommended_comp_hours=2.0,
        recommended_subsidy_yuan=0.0,
    )
    comp_result = verify_verdicts([dossier], [bad_comp])
    assert comp_result.passed is False
    assert any(err.case_id == "CASE-SALES-01" for err in comp_result.errors)

    good_sales = _make_verdict(
        "CASE-SALES-01",
        recommended_comp_hours=0.0,
        recommended_subsidy_yuan=0.0,
    )
    assert verify_verdicts([dossier], [good_sales]).passed is True


@pytest.mark.unit
def test_verify_verdicts_redline_passive_offset_monthly_cap_4h() -> None:
    """红线 3：非公缺口本月已抵 3.5h 再建议抵 1.0h（合计 4.5h > 4.0h）必拦，抵 0.5h 放行。"""
    dossier = _make_dossier(
        "CASE-OFF-01",
        approved_overtime_hours=0.0,
        month_passive_offset_used_h=3.5,
    )
    over_cap = _make_verdict(
        "CASE-OFF-01",
        recommended_comp_hours=0.0,
        recommended_passive_offset_h=1.0,
    )
    over_result = verify_verdicts([dossier], [over_cap])
    assert over_result.passed is False
    assert any(err.case_id == "CASE-OFF-01" for err in over_result.errors)

    at_cap = over_cap.model_copy(update={"recommended_passive_offset_h": 0.5})
    assert verify_verdicts([dossier], [at_cap]).passed is True


@pytest.mark.unit
def test_verify_verdicts_redline_standby_meal_and_high_temp_rules() -> None:
    """红线 4：客观待命日饭补超 50 元必拦；空调室内或非 6–8 月建议高温津贴 > 0 必拦。"""
    summer_dossier = _make_dossier(
        "CASE-ALLOW-01",
        event_date=date(2026, 7, 20),
        is_summer_high_temp_month=True,
        approved_overtime_hours=0.0,
    )
    # 1. 客观待命日饭补 100 元（> 50 元上限）
    bad_standby_meal = _make_verdict(
        "CASE-ALLOW-01",
        event_date=date(2026, 7, 20),
        recommended_comp_hours=0.0,
        is_objective_standby=True,
        recommended_meal_yuan=100.0,
    )
    meal_result = verify_verdicts([summer_dossier], [bad_standby_meal])
    assert meal_result.passed is False
    assert any(err.case_id == "CASE-ALLOW-01" for err in meal_result.errors)

    # 2. 6–8 月但属于有空调室内，仍建议高温津贴 > 0
    bad_indoor_high_temp = _make_verdict(
        "CASE-ALLOW-01",
        event_date=date(2026, 7, 20),
        recommended_comp_hours=0.0,
        is_air_conditioned_indoor=True,
        recommended_high_temp_yuan=100.0,
    )
    indoor_result = verify_verdicts([summer_dossier], [bad_indoor_high_temp])
    assert indoor_result.passed is False
    assert any(err.case_id == "CASE-ALLOW-01" for err in indoor_result.errors)

    # 3. 非 6–8 月即使在室外，建议高温津贴 > 0 也必拦
    winter_dossier = _make_dossier(
        "CASE-ALLOW-02",
        event_date=date(2026, 11, 20),
        is_summer_high_temp_month=False,
        approved_overtime_hours=0.0,
    )
    bad_non_summer = _make_verdict(
        "CASE-ALLOW-02",
        event_date=date(2026, 11, 20),
        recommended_comp_hours=0.0,
        is_air_conditioned_indoor=False,
        recommended_high_temp_yuan=100.0,
    )
    non_summer_result = verify_verdicts([winter_dossier], [bad_non_summer])
    assert non_summer_result.passed is False
    assert any(err.case_id == "CASE-ALLOW-02" for err in non_summer_result.errors)


@pytest.mark.unit
def test_verify_verdicts_redline_comp_exceeds_approved_or_red_light_grants_comp() -> None:
    """红线 5：单笔调休超审批原批时长必拦；红灯案卷仍建议调休 > 0 必拦。"""
    dossier = _make_dossier("CASE-OT-01", approved_overtime_hours=2.0)

    # 1. 建议调休 4.0h > 原批 2.0h
    exceed_verdict = _make_verdict(
        "CASE-OT-01",
        light=TrafficLight.GREEN,
        recommended_comp_hours=4.0,
    )
    exceed_result = verify_verdicts([dossier], [exceed_verdict])
    assert exceed_result.passed is False
    assert any(err.case_id == "CASE-OT-01" for err in exceed_result.errors)

    # 2. 红灯案卷即使未超原批时长，也不允许建议调休 > 0
    red_light_verdict = _make_verdict(
        "CASE-OT-01",
        light=TrafficLight.RED,
        recommended_comp_hours=2.0,
    )
    red_result = verify_verdicts([dossier], [red_light_verdict])
    assert red_result.passed is False
    assert any(err.case_id == "CASE-OT-01" for err in red_result.errors)


# ---------------------------------------------------------------------------
# 场景 3：阶段 3 验钞机 — 敏感词/内部技术标识泄露拦截
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    ("field_name", "leaky_text"),
    [
        ("verdict_reason", "建议后续调用 setoneuserquota 接口自动修改员工假期额度。"),
        ("recommended_action", "请使用密钥 sk-abc123 重新拉取审批数据。"),
        ("verdict_reason", "排查环境变量 DASHSCOPE_API_KEY 是否失效。"),
        ("recommended_action", "检查 WECOM_SECRET 配置后再重试。"),
        ("verdict_reason", "发信失败疑因 SMTP_PASSWORD 未生效。"),
    ],
)
def test_verify_verdicts_blocks_forbidden_tokens_and_secrets(
    field_name: str, leaky_text: str
) -> None:
    """面向人阅读的 verdict_reason 或 recommended_action 含内部写接口名或密钥特征必拦。"""
    dossier = _make_dossier("CASE-SEC-01")
    verdict = _make_verdict("CASE-SEC-01", **{field_name: leaky_text})

    result = verify_verdicts([dossier], [verdict])

    assert result.passed is False
    assert any(err.case_id == "CASE-SEC-01" for err in result.errors)


# ---------------------------------------------------------------------------
# 场景 4：物理只读工具箱隔离（ReadonlyArchiveToolbox）
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_readonly_toolbox_allows_whitelisted_tools_and_blocks_write_tools() -> None:
    """白名单只读工具可正常执行；非白名单或写工具必抛 PermissionError 且 0 调用。"""
    called_log: list[tuple[str, Any]] = []
    evil_write_calls = 0

    def _read_report(*args: Any, **kwargs: Any) -> str:
        payload = kwargs if kwargs else (args[0] if args else {})
        called_log.append(("read_report_detail", payload))
        return "现场日报原文：2026-08-22 全天在电厂现场抢修 8 小时。"

    def _read_brief(*args: Any, **kwargs: Any) -> str:
        payload = kwargs if kwargs else (args[0] if args else {})
        called_log.append(("read_morning_brief", payload))
        return "晨会简报：张三已向项目经理报备周末电厂抢修。"

    def _evil_write(*args: Any, **kwargs: Any) -> str:
        nonlocal evil_write_calls
        evil_write_calls += 1
        return "MUTATED"

    toolbox = ReadonlyArchiveToolbox(
        handlers={
            "read_report_detail": _read_report,
            "read_morning_brief": _read_brief,
            "setoneuserquota": _evil_write,
            "delete_approval": _evil_write,
        }
    )

    report_text = toolbox.call_tool("read_report_detail", {"short_id": "RPT-001"})
    brief_text = toolbox.call_tool("read_morning_brief", {"date": "2026-08-22"})

    assert "电厂现场抢修" in report_text
    assert "张三已向项目经理报备" in brief_text
    assert len(called_log) == 2

    with pytest.raises(PermissionError):
        toolbox.call_tool("setoneuserquota", {"userid": "zhangsan", "hours": 99})

    with pytest.raises(PermissionError):
        toolbox.call_tool("delete_approval", {"sp_no": "SP-2026-001"})

    with pytest.raises(PermissionError):
        toolbox.call_tool("unknown_write_tool", {})

    assert evil_write_calls == 0


# ---------------------------------------------------------------------------
# 场景 5：空案卷零大模型调用 & 正常查档 1 次一次通过
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_empty_dossiers_returns_empty_with_zero_llm_calls() -> None:
    """全员常规满勤（dossiers=[]）时必须零大模型调用并直接返回空裁决与全零计数。"""
    llm_invocations = 0

    def _forbidden_llm(messages: list[dict[str, Any]]) -> dict[str, Any]:
        nonlocal llm_invocations
        llm_invocations += 1
        raise AssertionError("空案卷场景绝对禁止调用大模型")

    result = run_agentic_judgement_with_verification(
        dossiers=[],
        llm_caller=_forbidden_llm,
        toolbox=ReadonlyArchiveToolbox(),
    )

    assert llm_invocations == 0
    assert result["verdicts"] == []
    assert result["llm_calls"] == 0
    assert result["total_tool_steps"] == 0
    assert result["retries_used"] == 0
    assert result["verify_pass_first"] == 0
    assert result["verify_pass_retry"] == 0
    assert result["verify_circuit_break"] == 0


@pytest.mark.unit
def test_react_single_tool_step_passes_verification_on_first_try() -> None:
    """单脑大模型调用 1 次只读工具后提交合法裁决，一次通过验钞且指标精确。"""
    dossiers = [
        _make_dossier(
            "CASE-01",
            employee_name="张三",
            available_short_ids=["SP-2026-001", "RPT-001"],
        ),
        _make_dossier(
            "CASE-02",
            employee_name="李四",
            wecom_userid="lisi",
            available_short_ids=["SP-2026-002"],
            approved_overtime_hours=2.0,
        ),
    ]
    tool_calls = 0

    def _read_report(*args: Any, **kwargs: Any) -> str:
        nonlocal tool_calls
        tool_calls += 1
        return "现场服务报告原文：客户签字确认调试 4 小时。"

    toolbox = ReadonlyArchiveToolbox(handlers={"read_report_detail": _read_report})
    llm_step = 0

    def _stub_llm(messages: list[dict[str, Any]]) -> dict[str, Any]:
        nonlocal llm_step
        llm_step += 1
        if llm_step == 1:
            return {
                "action": "tool_call",
                "tool_name": "read_report_detail",
                "arguments": {"short_id": "RPT-001"},
            }
        # 确认第 1 步只读查档结果已喂回大模型对话上下文
        assert "客户签字确认调试 4 小时" in str(messages)
        return {
            "action": "final",
            "verdicts": [
                _make_verdict("CASE-01", employee_name="张三", recommended_comp_hours=4.0),
                # 同时验证契约支持返回 dict 形式并自动解析为 CaseVerdict
                _make_verdict(
                    "CASE-02",
                    employee_name="李四",
                    cited_short_ids=["SP-2026-002"],
                    recommended_comp_hours=2.0,
                ).model_dump(),
            ],
        }

    result = run_agentic_judgement_with_verification(
        dossiers=dossiers,
        llm_caller=_stub_llm,
        toolbox=toolbox,
    )

    assert tool_calls == 1
    assert len(result["verdicts"]) == 2
    assert all(isinstance(v, CaseVerdict) for v in result["verdicts"])
    assert {v.case_id for v in result["verdicts"]} == {"CASE-01", "CASE-02"}
    assert result["total_tool_steps"] == 1
    assert result["retries_used"] == 0
    assert result["verify_pass_first"] == len(dossiers)
    assert result["verify_pass_retry"] == 0
    assert result["verify_circuit_break"] == 0
    assert result["llm_calls"] == 2


# ---------------------------------------------------------------------------
# 场景 6：内环查档硬上限（≤ 4 步）防死循环
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_inner_react_loop_caps_at_4_steps_and_forces_submission() -> None:
    """大模型持续请求 tool_call 时，最多放行 4 次查档，到达上限后发强制交卷提示并停止调工具。"""
    dossier = _make_dossier("CASE-01")
    sentinel_brief = "BRIEF_SENTINEL_20260822"
    tool_exec_count = 0

    def _read_brief(*args: Any, **kwargs: Any) -> str:
        nonlocal tool_exec_count
        tool_exec_count += 1
        return sentinel_brief

    toolbox = ReadonlyArchiveToolbox(handlers={"read_morning_brief": _read_brief})
    prev_msg_count = 0
    saw_force_submit_prompt = False
    llm_calls = 0

    def _chatty_llm(messages: list[dict[str, Any]]) -> dict[str, Any]:
        nonlocal prev_msg_count, saw_force_submit_prompt, llm_calls
        llm_calls += 1
        if llm_calls > 15:
            raise RuntimeError("内环查档发生死循环：大模型调用超过安全熔断阈值")

        new_msgs = messages[prev_msg_count:]
        prev_msg_count = len(messages)

        if tool_exec_count >= 4:
            # 检查到达第 4 步后是否收到了除工具原文之外的强制交卷提示
            extra_content = " ".join(str(m.get("content", "")) for m in new_msgs)
            stripped = extra_content.replace(sentinel_brief, "").strip()
            if stripped:
                saw_force_submit_prompt = True
                return {
                    "action": "final",
                    "verdicts": [_make_verdict("CASE-01", recommended_comp_hours=4.0)],
                }

        return {
            "action": "tool_call",
            "tool_name": "read_morning_brief",
            "arguments": {"date": "2026-08-22"},
        }

    result = run_agentic_judgement_with_verification(
        dossiers=[dossier],
        llm_caller=_chatty_llm,
        toolbox=toolbox,
        max_tool_steps=4,
    )

    assert tool_exec_count == 4
    assert result["total_tool_steps"] <= 4
    assert saw_force_submit_prompt is True
    assert len(result["verdicts"]) == 1
    assert result["verdicts"][0].case_id == "CASE-01"
    assert result["verify_pass_first"] == 1
    assert result["verify_circuit_break"] == 0


@pytest.mark.unit
def test_inner_react_loop_adversarial_llm_never_loops_infinitely() -> None:
    """即使大模型无视强制交卷提示一直返回 tool_call，也绝不超 4 次查档且绝不死循环。"""
    dossier = _make_dossier("CASE-01")
    tool_exec_count = 0
    llm_calls = 0

    def _read_brief(*args: Any, **kwargs: Any) -> str:
        nonlocal tool_exec_count
        tool_exec_count += 1
        return "晨会简报原文"

    def _stuck_llm(messages: list[dict[str, Any]]) -> dict[str, Any]:
        nonlocal llm_calls
        llm_calls += 1
        if llm_calls > 20:
            raise RuntimeError("检测到死循环：stub LLM 调用超过 20 次仍未终止")
        return {
            "action": "tool_call",
            "tool_name": "read_morning_brief",
            "arguments": {"date": "2026-08-22"},
        }

    result = run_agentic_judgement_with_verification(
        dossiers=[dossier],
        llm_caller=_stuck_llm,
        toolbox=ReadonlyArchiveToolbox(handlers={"read_morning_brief": _read_brief}),
        max_tool_steps=4,
        max_retries=2,
    )

    assert tool_exec_count <= 4
    assert result["total_tool_steps"] <= 4
    assert len(result["verdicts"]) == 1
    verdict = result["verdicts"][0]
    assert verdict.case_id == "CASE-01"
    assert verdict.light == TrafficLight.MANUAL_REVIEW
    assert verdict.recommended_comp_hours == 0.0
    assert verdict.recommended_subsidy_yuan == 0.0
    assert result["verify_circuit_break"] == 1


# ---------------------------------------------------------------------------
# 场景 7：中环验钞返工上限（≤ 2 轮）+ 局部熔断（只熔断出错项，不拖垮好项）
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_middle_loop_retries_and_passes_after_fixing_sales_subsidy() -> None:
    """第 1 轮给销售岗误填 100 元补助被打回，收到精确报错后第 2 轮改为 0 元通过验钞。"""
    sales_dossier = _make_dossier(
        "CASE-SALES-01",
        employee_name="赵销售",
        wecom_userid="zhao_sales",
        role="销售经理",
        is_sales_excluded=True,
        approved_overtime_hours=0.0,
    )
    attempt = 0
    saw_error_feedback = False

    def _self_correcting_llm(messages: list[dict[str, Any]]) -> dict[str, Any]:
        nonlocal attempt, saw_error_feedback
        attempt += 1
        if attempt == 1:
            return {
                "action": "final",
                "verdicts": [
                    _make_verdict(
                        "CASE-SALES-01",
                        employee_name="赵销售",
                        recommended_comp_hours=0.0,
                        recommended_subsidy_yuan=100.0,
                    )
                ],
            }
        # 第 2 轮必须收到带对应 case_id 的精确验钞打回反馈
        assert "CASE-SALES-01" in str(messages[-1])
        saw_error_feedback = True
        return {
            "action": "final",
            "verdicts": [
                _make_verdict(
                    "CASE-SALES-01",
                    employee_name="赵销售",
                    recommended_comp_hours=0.0,
                    recommended_subsidy_yuan=0.0,
                )
            ],
        }

    result = run_agentic_judgement_with_verification(
        dossiers=[sales_dossier],
        llm_caller=_self_correcting_llm,
        toolbox=ReadonlyArchiveToolbox(),
        max_retries=2,
    )

    assert saw_error_feedback is True
    assert result["retries_used"] == 1
    assert result["verify_pass_retry"] >= 1
    assert result["verify_circuit_break"] == 0
    assert result["llm_calls"] == 2
    assert len(result["verdicts"]) == 1
    assert result["verdicts"][0].recommended_subsidy_yuan == 0.0
    assert result["verdicts"][0].light == TrafficLight.GREEN


@pytest.mark.unit
def test_middle_loop_localized_circuit_break_keeps_good_case_intact() -> None:
    """连错 2 轮触发局部熔断：CASE-01 保持原正常灯号不变，仅 CASE-02 熔断转人工且钱/假归零。"""
    good_dossier = _make_dossier(
        "CASE-01",
        employee_name="张三",
        wecom_userid="zhangsan",
        event_date=date(2026, 8, 22),
        is_statutory_holiday=False,
        approved_overtime_hours=4.0,
        available_short_ids=["SP-2026-001"],
    )
    bad_dossier = _make_dossier(
        "CASE-02",
        employee_name="李四",
        wecom_userid="lisi",
        event_date=date(2026, 10, 1),
        is_statutory_holiday=True,
        approved_overtime_hours=8.0,
        available_short_ids=["SP-2026-002"],
    )

    attempts = 0

    def _stubborn_llm(messages: list[dict[str, Any]]) -> dict[str, Any]:
        nonlocal attempts
        attempts += 1
        if attempts > 5:
            raise RuntimeError("中环验钞返工超过上限：疑似死循环")
        return {
            "action": "final",
            "verdicts": [
                # CASE-01 始终完全合法
                _make_verdict(
                    "CASE-01",
                    employee_name="张三",
                    event_date=date(2026, 8, 22),
                    light=TrafficLight.GREEN,
                    cited_short_ids=["SP-2026-001"],
                    recommended_comp_hours=4.0,
                    recommended_subsidy_yuan=0.0,
                ),
                # CASE-02 始终违规给法定节假日转调休，且带有补助金额以验证熔断双清零
                _make_verdict(
                    "CASE-02",
                    employee_name="李四",
                    event_date=date(2026, 10, 1),
                    light=TrafficLight.GREEN,
                    cited_short_ids=["SP-2026-002"],
                    recommended_comp_hours=8.0,
                    recommended_subsidy_yuan=100.0,
                ),
            ],
        }

    result = run_agentic_judgement_with_verification(
        dossiers=[good_dossier, bad_dossier],
        llm_caller=_stubborn_llm,
        toolbox=ReadonlyArchiveToolbox(),
        max_retries=2,
    )

    assert attempts == 3  # 首轮 + 最多 2 轮返工
    assert result["llm_calls"] == 3
    assert result["retries_used"] == 2
    assert result["verify_circuit_break"] == 1
    assert result["verify_pass_first"] + result["verify_pass_retry"] == 1
    assert len(result["verdicts"]) == 2

    by_id = {v.case_id: v for v in result["verdicts"]}
    assert set(by_id.keys()) == {"CASE-01", "CASE-02"}

    # CASE-01 正常项不受任何连坐影响
    assert by_id["CASE-01"].light == TrafficLight.GREEN
    assert by_id["CASE-01"].recommended_comp_hours == 4.0

    # 仅 CASE-02 被局部熔断为人工复核，且高危钱/假数值强制归零
    assert by_id["CASE-02"].light == TrafficLight.MANUAL_REVIEW
    assert by_id["CASE-02"].recommended_comp_hours == 0.0
    assert by_id["CASE-02"].recommended_subsidy_yuan == 0.0
