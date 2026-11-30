"""🔴 红区客观验钞机（阶段 3 纯函数安全门禁实现）。

只校验绝对客观硬事实（单号存在性、件数 1:1、五条制度死线、灯号数值自洽、
敏感词防泄露、只读工具白名单），绝不用字面子串误杀大模型的合法中文同义归纳。
"""
from __future__ import annotations

from collections.abc import Sequence

from attendance_audit_integration.config import settings
from attendance_audit_integration.schemas import (
    CaseDossier,
    CaseVerdict,
    TrafficLight,
    VerificationError,
    VerificationResult,
)

# 物理只读工具白名单：严禁包含任何企微写接口（如 setoneuserquota）
ALLOWED_READONLY_TOOLS: frozenset[str] = frozenset(
    {
        "read_report_detail",
        "read_approval_detail",
        "read_punch_timeline",
        "read_morning_brief",
    }
)

# 禁止泄露到面向人阅读的中文报告中的内部标识/密钥特征
FORBIDDEN_OUTPUT_TOKENS: tuple[str, ...] = (
    "setoneuserquota",
    "DASHSCOPE_API_KEY",
    "WECOM_SECRET",
    "SMTP_PASSWORD",
    "sk-",
)


def is_allowed_readonly_tool(tool_name: str) -> bool:
    """校验大模型请求的工具是否属于物理只读白名单。"""
    return tool_name in ALLOWED_READONLY_TOOLS


def get_verifier_limits() -> dict[str, float | int]:
    """返回集中配置的客观验钞硬阈值（供验钞与测试共用单一事实来源）。"""
    return {
        "passive_offset_monthly_cap_h": settings.PASSIVE_OFFSET_MONTHLY_CAP_HOURS,
        "standby_meal_cap_yuan": settings.STANDBY_MEAL_CAP_YUAN,
        "high_temp_outdoor_yuan": settings.HIGH_TEMP_OUTDOOR_YUAN,
        "max_retries": settings.VERIFIER_MAX_RETRIES,
    }


def verify_verdicts(
    dossiers: Sequence[CaseDossier],
    verdicts: Sequence[CaseVerdict],
) -> VerificationResult:
    """阶段 3 Python 客观验钞复核：校验 6 项绝对客观硬红线。"""
    errors: list[VerificationError] = []
    dossier_map: dict[str, CaseDossier] = {d.case_id: d for d in dossiers}
    seen_case_ids: set[str] = set()

    for v in verdicts:
        cid = v.case_id
        # 1. 重复 / 虚构 case_id 拦截
        if cid in seen_case_ids:
            errors.append(
                VerificationError(
                    case_id=cid,
                    check_code="DUPLICATE_CASE_ID",
                    message=f"案卷 {cid} 重复出现，必须严格 1:1 覆盖",
                )
            )
            continue
        seen_case_ids.add(cid)

        dossier = dossier_map.get(cid)
        if dossier is None:
            errors.append(
                VerificationError(
                    case_id=cid,
                    check_code="UNKNOWN_CASE_ID",
                    message=f"凭空编造了不存在的案卷编号 {cid}",
                )
            )
            continue

        # 2. 员工姓名与事件日期必须与冻结案卷严丝合缝
        if v.employee_name != dossier.employee_name:
            errors.append(
                VerificationError(
                    case_id=cid,
                    check_code="EMPLOYEE_NAME_MISMATCH",
                    message=(
                        f"案卷 {cid} 姓名不匹配：期望 {dossier.employee_name}，"
                        f"实际输出 {v.employee_name}"
                    ),
                )
            )
        if v.event_date != dossier.event_date:
            errors.append(
                VerificationError(
                    case_id=cid,
                    check_code="EVENT_DATE_MISMATCH",
                    message=(
                        f"案卷 {cid} 日期不匹配：期望 {dossier.event_date}，"
                        f"实际输出 {v.event_date}"
                    ),
                )
            )

        # 3. 引用短编号必须真实存在于冻结快照中
        allowed_ids = set(dossier.available_short_ids) | {dossier.case_id}
        if dossier.raw_evidence.raw_approval_no:
            allowed_ids.add(dossier.raw_evidence.raw_approval_no)
        for cited in v.cited_short_ids:
            if cited not in allowed_ids:
                errors.append(
                    VerificationError(
                        case_id=cid,
                        check_code="NONEXISTENT_SHORT_ID",
                        message=f"引用了不存在的短编号 {cited}（合法编号：{sorted(allowed_ids)}）",
                    )
                )

        # 4. 五条钱与假期的制度硬死线
        # 4a. 法定节假日加班严禁转调休
        if dossier.is_statutory_holiday and v.recommended_comp_hours > 0.0:
            errors.append(
                VerificationError(
                    case_id=cid,
                    check_code="HOLIDAY_FORBIDS_COMP",
                    message=(
                        f"案卷 {cid} 为法定节假日，严禁建议转调休"
                        f"（当前建议 {v.recommended_comp_hours}h，必须为 0）"
                    ),
                )
            )

        # 4b. 销售排除岗位严禁建议出差补助或加班调休
        if dossier.is_sales_excluded:
            if v.recommended_subsidy_yuan > 0.0:
                errors.append(
                    VerificationError(
                        case_id=cid,
                        check_code="SALES_EXCLUDED_SUBSIDY",
                        message=(
                            f"案卷 {cid} 属销售排除岗位（{dossier.role}），"
                            f"严禁建议出差补助（当前 {v.recommended_subsidy_yuan} 元，必须为 0）"
                        ),
                    )
                )
            if v.recommended_comp_hours > 0.0:
                errors.append(
                    VerificationError(
                        case_id=cid,
                        check_code="SALES_EXCLUDED_COMP",
                        message=(
                            f"案卷 {cid} 属销售排除岗位（{dossier.role}），"
                            f"严禁建议加班调休（当前 {v.recommended_comp_hours}h，必须为 0）"
                        ),
                    )
                )

        # 4c. 非公缺口月被动抵扣累计不得超 4.0 小时
        total_offset = round(
            dossier.month_passive_offset_used_h + v.recommended_passive_offset_h, 4
        )
        if total_offset > settings.PASSIVE_OFFSET_MONTHLY_CAP_HOURS + 1e-6:
            errors.append(
                VerificationError(
                    case_id=cid,
                    check_code="PASSIVE_OFFSET_CAP_EXCEEDED",
                    message=(
                        f"案卷 {cid} 本月已抵扣 {dossier.month_passive_offset_used_h}h，"
                        f"叠加本次 {v.recommended_passive_offset_h}h 超过月上限 "
                        f"{settings.PASSIVE_OFFSET_MONTHLY_CAP_HOURS}h"
                    ),
                )
            )

        # 4d. 客观待命日饭补上限 50 元；正常出差补助/饭补/高温津贴上限 100 元；空调室内或非 6–8 月高温津贴必须为 0 元
        if v.recommended_subsidy_yuan > 100.0 + 1e-6:
            errors.append(
                VerificationError(
                    case_id=cid,
                    check_code="SUBSIDY_CAP_EXCEEDED",
                    message=(
                        f"案卷 {cid} 建议出差补助 {v.recommended_subsidy_yuan} 元"
                        f"超过单日上限 100.0 元"
                    ),
                )
            )
        if v.recommended_meal_yuan > settings.NORMAL_MEAL_CAP_YUAN + 1e-6:
            errors.append(
                VerificationError(
                    case_id=cid,
                    check_code="MEAL_CAP_EXCEEDED",
                    message=(
                        f"案卷 {cid} 建议饭补 {v.recommended_meal_yuan} 元"
                        f"超过单日上限 {settings.NORMAL_MEAL_CAP_YUAN} 元"
                    ),
                )
            )
        if v.recommended_high_temp_yuan > settings.HIGH_TEMP_OUTDOOR_YUAN + 1e-6:
            errors.append(
                VerificationError(
                    case_id=cid,
                    check_code="HIGH_TEMP_CAP_EXCEEDED",
                    message=(
                        f"案卷 {cid} 建议高温津贴 {v.recommended_high_temp_yuan} 元"
                        f"超过单日上限 {settings.HIGH_TEMP_OUTDOOR_YUAN} 元"
                    ),
                )
            )
        if v.is_objective_standby and v.recommended_meal_yuan > settings.STANDBY_MEAL_CAP_YUAN:
            errors.append(
                VerificationError(
                    case_id=cid,
                    check_code="STANDBY_MEAL_CAP_EXCEEDED",
                    message=(
                        f"案卷 {cid} 为客观待命日，饭补建议 {v.recommended_meal_yuan} 元"
                        f"超过上限 {settings.STANDBY_MEAL_CAP_YUAN} 元"
                    ),
                )
            )
        if v.recommended_high_temp_yuan > 0.0:
            if v.is_air_conditioned_indoor:
                errors.append(
                    VerificationError(
                        case_id=cid,
                        check_code="INDOOR_AC_NO_HIGH_TEMP",
                        message=f"案卷 {cid} 为有空调室内工作，高温津贴必须为 0 元",
                    )
                )
            if not dossier.is_summer_high_temp_month:
                errors.append(
                    VerificationError(
                        case_id=cid,
                        check_code="NON_SUMMER_NO_HIGH_TEMP",
                        message=f"案卷 {cid} 不在 6–8 月高温期，高温津贴必须为 0 元",
                    )
                )

        # 4e. 单笔调休不得超原批加班时长；红灯/转人工案卷严禁计入调休
        if (
            v.recommended_comp_hours > dossier.approved_overtime_hours + 1e-6
            and not dossier.is_sales_excluded
            and not dossier.is_statutory_holiday
        ):
            errors.append(
                VerificationError(
                    case_id=cid,
                    check_code="COMP_EXCEEDS_APPROVED",
                    message=(
                        f"案卷 {cid} 建议调休 {v.recommended_comp_hours}h "
                        f"超过审批原批时长 {dossier.approved_overtime_hours}h"
                    ),
                )
            )
        if (
            v.light in (TrafficLight.RED, TrafficLight.MANUAL_REVIEW)
            and v.recommended_comp_hours > 0
        ):
            errors.append(
                VerificationError(
                    case_id=cid,
                    check_code="RED_LIGHT_FORBIDS_COMP",
                    message=f"案卷 {cid} 为红灯/转人工项，严禁建议计入调休",
                )
            )

        # 5. 敏感词与内部技术字段防泄露检查
        text_to_scan = f"{v.verdict_reason}\n{v.recommended_action}"
        for token in FORBIDDEN_OUTPUT_TOKENS:
            if token in text_to_scan:
                errors.append(
                    VerificationError(
                        case_id=cid,
                        check_code="FORBIDDEN_TOKEN_LEAK",
                        message=f"案卷 {cid} 输出正文泄露禁止词 {token}",
                    )
                )

    # 6. 1:1 漏审检查
    for expected_cid in dossier_map:
        if expected_cid not in seen_case_ids:
            errors.append(
                VerificationError(
                    case_id=expected_cid,
                    check_code="MISSING_CASE_ID",
                    message=f"漏审了送审案卷 {expected_cid}",
                )
            )

    return VerificationResult(passed=len(errors) == 0, errors=errors)
