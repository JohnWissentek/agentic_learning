"""Slice 2 实现：阶段 2 单脑大模型 ReAct 查档研判 + 阶段 3 客观验钞返工与局部熔断。

严格遵循循环工程双有界防线：
- 内环按需调只读档案上限 <= 4 步（到达上限发强制交卷提示并停止再调工具）；
- 中环客观验钞返工上限 <= 2 轮（带精确报错定点修复）；
- 超 2 轮局部熔断：保留已校验通过的案卷不动，仅将仍失败的案卷降级为 MANUAL_REVIEW
  并清零其调休与补贴建议，确保绝不死循环、绝不混入未验真结论。
"""
from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import Any

import httpx

from attendance_audit_integration.config import settings
from attendance_audit_integration.logger import get_logger
from attendance_audit_integration.prompts.audit_system import (
    AUDIT_SYSTEM_PROMPT,
    wrap_untrusted_text,
)
from attendance_audit_integration.schemas import (
    CaseDossier,
    CaseVerdict,
    TrafficLight,
    VerificationError,
)
from attendance_audit_integration.verifier import (
    is_allowed_readonly_tool,
    verify_verdicts,
)

logger = get_logger(__name__)


class ReadonlyArchiveToolbox:
    """阶段 2 物理只读查档工具箱：仅允许白名单内的 4 个只读工具。"""

    def __init__(self, handlers: dict[str, Callable[..., str]] | None = None) -> None:
        self._handlers = handlers or {}

    def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> str:
        if not is_allowed_readonly_tool(tool_name):
            raise PermissionError(
                f"越权工具拦截：{tool_name} 不在只读工具白名单内，严禁执行任何写操作"
            )
        handler = self._handlers.get(tool_name)
        if handler is None:
            return f"（只读档案库暂未找到工具 {tool_name} 的记录）"
        return str(handler(**(arguments or {})))


def _build_initial_messages(dossiers: Sequence[CaseDossier]) -> list[dict[str, Any]]:
    payload_blocks = []
    for d in dossiers:
        ev = d.raw_evidence
        block = {
            "case_id": d.case_id,
            "employee_name": d.employee_name,
            "company_name": d.company_name,
            "department": d.department,
            "role": d.role,
            "is_sales_excluded": d.is_sales_excluded,
            "event_date": d.event_date.isoformat(),
            "rule_candidates": d.rule_candidates,
            "available_short_ids": d.available_short_ids,
            "is_statutory_holiday": d.is_statutory_holiday,
            "is_summer_high_temp_month": d.is_summer_high_temp_month,
            "approved_overtime_hours": d.approved_overtime_hours,
            "month_passive_offset_used_h": d.month_passive_offset_used_h,
            "raw_punches": ev.raw_punches,
            "raw_approval_no": ev.raw_approval_no,
            "raw_approval_type": ev.raw_approval_type,
            "raw_approval_reason_fenced": wrap_untrusted_text(
                f"{d.case_id}/approval_reason", ev.raw_approval_reason
            ),
            "raw_daily_report_fenced": wrap_untrusted_text(
                f"{d.case_id}/daily_report", ev.raw_daily_report
            ),
            "raw_morning_brief_fenced": wrap_untrusted_text(
                f"{d.case_id}/morning_brief", ev.raw_morning_brief
            ),
        }
        payload_blocks.append(block)

    user_content = (
        "请审核以下阶段 1 冻结的疑难考勤案卷，严格返回 JSON 对象（不要包含 Markdown 代码块），"
        '格式为 {"action": "final", "verdicts": [{"case_id": "...", "employee_name": "...", '
        '"event_date": "YYYY-MM-DD", "rule_id": "4.5", "light": "green|yellow|red", '
        '"category_title": "...", "cited_short_ids": ["..."], "recommended_comp_hours": 0.0, '
        '"recommended_passive_offset_h": 0.0, "recommended_subsidy_yuan": 0.0, '
        '"recommended_meal_yuan": 0.0, "recommended_high_temp_yuan": 0.0, '
        '"is_objective_standby": false, "is_air_conditioned_indoor": false, '
        '"verdict_reason": "...", "action_owner": "...", "recommended_action": "...", '
        '"clearance_deadline": "YYYY-MM-DD"}]}：\n'
        + json.dumps(payload_blocks, ensure_ascii=False, indent=2)
    )
    return [
        {"role": "system", "content": AUDIT_SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]


def _coerce_verdicts(raw_list: Any) -> list[CaseVerdict]:
    if not isinstance(raw_list, list):
        return []
    out: list[CaseVerdict] = []
    for item in raw_list:
        if isinstance(item, CaseVerdict):
            out.append(item)
        elif isinstance(item, dict):
            normalized = dict(item)
            if isinstance(normalized.get("light"), str):
                normalized["light"] = normalized["light"].strip().lower()
            raw_ids = normalized.get("cited_short_ids")
            if isinstance(raw_ids, str):
                normalized["cited_short_ids"] = [raw_ids.strip()] if raw_ids.strip() else []
            elif raw_ids is None:
                normalized["cited_short_ids"] = []
            for str_key in ("category_title", "verdict_reason", "action_owner", "recommended_action", "clearance_deadline"):
                if normalized.get(str_key) is None:
                    normalized[str_key] = ""
            for num_key in (
                "recommended_comp_hours",
                "recommended_passive_offset_h",
                "recommended_subsidy_yuan",
                "recommended_meal_yuan",
                "recommended_high_temp_yuan",
            ):
                if normalized.get(num_key) is None:
                    normalized[num_key] = 0.0
            out.append(CaseVerdict.model_validate(normalized))
    return out


def _make_circuit_break_verdict(
    dossier: CaseDossier,
    case_errors: Sequence[VerificationError],
) -> CaseVerdict:
    err_summary = "；".join(e.message for e in case_errors) or "未按规定交出合法结构化裁决"
    return CaseVerdict(
        case_id=dossier.case_id,
        employee_name=dossier.employee_name,
        event_date=dossier.event_date,
        rule_id=dossier.rule_candidates[0] if dossier.rule_candidates else "4.5",
        light=TrafficLight.MANUAL_REVIEW,
        category_title="校验未通过·转人工直审",
        cited_short_ids=list(dossier.available_short_ids[:1]),
        recommended_comp_hours=0.0,
        recommended_passive_offset_h=0.0,
        recommended_subsidy_yuan=0.0,
        recommended_meal_yuan=0.0,
        recommended_high_temp_yuan=0.0,
        is_objective_standby=False,
        is_air_conditioned_indoor=False,
        verdict_reason=f"连续核验未通过已自动熔断转人工直审（原因：{err_summary}）。",
        action_owner="主管 + 人事",
        recommended_action="请结合下方原始打卡、审批单与日报记录直接人工核定。",
        clearance_deadline="",
    )


def _run_inner_react_round(
    messages: list[dict[str, Any]],
    llm_caller: Callable[[list[dict[str, Any]]], dict[str, Any]],
    toolbox: ReadonlyArchiveToolbox,
    max_tool_steps: int,
    remaining_budget: int,
) -> tuple[list[CaseVerdict] | None, int, int]:
    """执行单轮内环 ReAct 查档直到交卷或触及上限，返回 (verdicts_or_None, steps, calls)。"""
    tool_steps = 0
    llm_calls = 0
    forced_prompt_sent = False

    while True:
        llm_calls += 1
        resp = llm_caller(list(messages))
        action = str(resp.get("action") or "")

        if action == "final" or (not action and isinstance(resp.get("verdicts"), list)):
            try:
                return _coerce_verdicts(resp.get("verdicts")), tool_steps, llm_calls
            except Exception as exc:
                logger.warning("解析大模型结构化裁决失败: %s", exc)
                return [], tool_steps, llm_calls

        if action == "tool_call":
            if tool_steps < remaining_budget:
                tname = str(resp.get("tool_name") or "")
                targs = resp.get("arguments") or {}
                tool_output = toolbox.call_tool(tname, targs)
                tool_steps += 1
                messages.append(
                    {
                        "role": "assistant",
                        "content": f"[工具调用 {tname}] {json.dumps(targs, ensure_ascii=False)}",
                    }
                )
                if tool_steps >= remaining_budget:
                    forced_prompt_sent = True
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                f"[只读查档结果 {tname}]\n{tool_output}\n\n"
                                f"【强制交卷指令】已达到本轮只读查档上限（{max_tool_steps} 步），"
                                "禁止继续调用任何工具，请立刻基于已有事实提交最终结构化裁决。"
                            ),
                        }
                    )
                else:
                    messages.append(
                        {
                            "role": "user",
                            "content": f"[只读查档结果 {tname}]\n{tool_output}",
                        }
                    )
                continue

            # 已达上限仍试图调工具
            if not forced_prompt_sent:
                forced_prompt_sent = True
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"【强制交卷指令】已达到只读查档上限（{max_tool_steps} 步），"
                            "禁止再调用工具，请立刻提交最终结构化裁决。"
                        ),
                    }
                )
                continue
            # 无视强制交卷指令，直接中断防死循环
            return None, tool_steps, llm_calls

        # 未知 action，直接返回空交由外环处理
        return None, tool_steps, llm_calls


def run_agentic_judgement_with_verification(
    dossiers: Sequence[CaseDossier],
    llm_caller: Callable[[list[dict[str, Any]]], dict[str, Any]],
    toolbox: ReadonlyArchiveToolbox | None = None,
    max_tool_steps: int = 4,
    max_retries: int = 2,
) -> dict[str, Any]:
    """执行阶段 2 单脑 ReAct 研判 + 阶段 3 Python 客观验钞 + 有界返工与局部熔断。"""
    if not dossiers:
        return {
            "verdicts": [],
            "verify_pass_first": 0,
            "verify_pass_retry": 0,
            "verify_circuit_break": 0,
            "total_tool_steps": 0,
            "retries_used": 0,
            "llm_calls": 0,
        }

    active_toolbox = toolbox or ReadonlyArchiveToolbox()
    messages = _build_initial_messages(dossiers)
    total_tool_steps = 0
    total_llm_calls = 0
    retries_used = 0
    last_verdicts: list[CaseVerdict] = []
    last_errors: list[VerificationError] = []

    for attempt in range(max_retries + 1):
        rem_budget = max(max_tool_steps - total_tool_steps, 0)
        parsed, steps, calls = _run_inner_react_round(
            messages=messages,
            llm_caller=llm_caller,
            toolbox=active_toolbox,
            max_tool_steps=max_tool_steps,
            remaining_budget=rem_budget,
        )
        total_tool_steps += steps
        total_llm_calls += calls

        if parsed is None:
            # 对抗性模型拒不交卷，直接熔断避免无意义重试
            last_errors = [
                VerificationError(
                    case_id=d.case_id,
                    check_code="FORCE_SUBMIT_IGNORED",
                    message="达到查档上限后仍未提交结构化裁决，触发安全熔断",
                )
                for d in dossiers
            ]
            break

        last_verdicts = parsed
        v_res = verify_verdicts(dossiers, last_verdicts)
        if v_res.passed:
            if attempt == 0:
                return {
                    "verdicts": last_verdicts,
                    "verify_pass_first": len(dossiers),
                    "verify_pass_retry": 0,
                    "verify_circuit_break": 0,
                    "total_tool_steps": total_tool_steps,
                    "retries_used": 0,
                    "llm_calls": total_llm_calls,
                }
            return {
                "verdicts": last_verdicts,
                "verify_pass_first": 0,
                "verify_pass_retry": len(dossiers),
                "verify_circuit_break": 0,
                "total_tool_steps": total_tool_steps,
                "retries_used": retries_used,
                "llm_calls": total_llm_calls,
            }

        last_errors = v_res.errors
        if attempt < max_retries:
            retries_used += 1
            err_lines = "\n".join(
                f"- [{e.case_id}] ({e.check_code}) {e.message}" for e in v_res.errors
            )
            messages.append(
                {
                    "role": "user",
                    "content": (
                        f"【客观验钞退回修复（第 {retries_used}/{max_retries} 轮）】\n"
                        f"以下客观硬事实校验未通过，请仅针对报错项定点修正并重新提交完整裁决：\n"
                        f"{err_lines}"
                    ),
                }
            )

    # ── 局部熔断：保留已校验通过的案卷，仅熔断出错的案卷 ────────────────────
    errors_by_case: dict[str, list[VerificationError]] = {}
    for err in last_errors:
        errors_by_case.setdefault(err.case_id, []).append(err)

    verdict_by_case: dict[str, CaseVerdict] = {}
    for v in last_verdicts:
        if v.case_id not in verdict_by_case:
            verdict_by_case[v.case_id] = v

    final_verdicts: list[CaseVerdict] = []
    circuit_break_count = 0
    pass_count = 0
    for d in dossiers:
        if d.case_id in errors_by_case or d.case_id not in verdict_by_case:
            final_verdicts.append(
                _make_circuit_break_verdict(d, errors_by_case.get(d.case_id, []))
            )
            circuit_break_count += 1
        else:
            final_verdicts.append(verdict_by_case[d.case_id])
            pass_count += 1

    return {
        "verdicts": final_verdicts,
        "verify_pass_first": 0,
        "verify_pass_retry": pass_count,
        "verify_circuit_break": circuit_break_count,
        "total_tool_steps": total_tool_steps,
        "retries_used": retries_used,
        "llm_calls": total_llm_calls,
    }


class BailianOpenAICaller:
    """阿里云百炼（DashScope）OpenAI 兼容接口调用器（显式超时 + 主备降级）。"""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        fallback_model: str | None = None,
        timeout_seconds: int | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else settings.DASHSCOPE_API_KEY
        self.base_url = (base_url or settings.DASHSCOPE_BASE_URL).rstrip("/")
        self.model = model or settings.LLM_MODEL
        self.fallback_model = fallback_model or settings.LLM_FALLBACK_MODEL
        self.timeout_seconds = timeout_seconds or settings.LLM_TIMEOUT_SECONDS

    def _post_chat(self, model_name: str, messages: list[dict[str, Any]]) -> dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("未配置 DASHSCOPE_API_KEY，无法调用阿里云百炼大模型")
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        body: dict[str, Any] = {
            "model": model_name,
            "messages": messages,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
        }
        if model_name.lower().startswith("qwen3"):
            body["enable_thinking"] = False
        with httpx.Client(timeout=float(self.timeout_seconds)) as client:
            resp = client.post(url, headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()
        content = str(data["choices"][0]["message"]["content"] or "").strip()
        if content.startswith("```"):
            lines = content.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            content = "\n".join(lines).strip()
        return json.loads(content)

    def __call__(self, messages: list[dict[str, Any]]) -> dict[str, Any]:
        try:
            return self._post_chat(self.model, messages)
        except Exception as primary_err:
            logger.warning(
                "主模型 %s 调用失败（%s），自动降级至备选模型 %s",
                self.model,
                primary_err,
                self.fallback_model,
            )
            return self._post_chat(self.fallback_model, messages)
