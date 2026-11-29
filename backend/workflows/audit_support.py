"""M3 审计闭环工作流（PRD FR-07）。

三个入口对应三种 Run：

* :func:`run_audit_open` —— 审计开场：生成第 1 个问题，``opening -> active``。
* :func:`run_audit_answer` —— 评估用户回答并生成下一个问题；达到目标/上限时
  在同一 Run 内转入 ``closing`` 并生成报告。
* :func:`run_audit_report` —— 基于结构化记录生成报告，``closing -> completed``。

设计要点（与 ``workflows/brainstorm.py`` 的差异）：

* 审计的写入是**主产物**，因此全部通过 ``RunOutcome.apply(db)`` 在
  ``command_service._commit_outcome`` 的同一事务里落库（问题、评估修订、
  维度状态、报告）。工作流自身不打开事务、也不写库。
* 所有模型调用都发生在提交之前；``apply`` 闭包里只做数据库写入，且带
  原子守卫：Run 已取消、审计已结束、或 ``run.base_audit_version`` 与当前
  ``audit.audit_version`` 不一致时**静默放弃**（PRD「进入 closing/cancelled
  后旧生成的下一问与评估结果失去提交资格」）。
* 上游传输失败（``LLMError``）分两段处理：仍有重试额度时继续向上抛给
  runner（保持「单步骤最多两次上游尝试」的既有语义）；额度耗尽或错误本身
  不可重试时，转成带 ``apply`` 的 failed 结果，让审计状态、结束原因与会话
  阶段一起落库——否则页面会永久停在「开场中/等待回答」，用户既看不到原因
  也没有恢复入口。
* 其他非 :class:`~domain.errors.AppError` 异常仍向上抛给 runner；
  ``product_state`` 恒为 ``None``（审计不推进产品版本），``brief_status``
  恒为 ``None``。
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Iterable, Sequence

from pydantic import Field, ValidationError, model_validator

from core.llm_client import LLMError
from core.role_prompts import PROMPT_VERSION, build_role_messages
from domain import state_machine as SM
from repositories import session_repo
from services import number_guard
from domain.contracts import (
    AUDIT_DIMENSIONS,
    AUDIT_DIMENSION_LABELS,
    AUDIT_QUESTION_HARD_LIMIT,
    AUDIT_QUESTION_TARGET,
    MAX_CONTEXT_INPUT_TOKENS,
    MAX_DISPLAY_TEXT_CHARS,
    MAX_OUTPUT_TOKENS,
    MAX_REFS_PER_ITEM,
    MAX_SYNTHESIS_OUTPUT_TOKENS,
    STEP_TIMEOUT_SECONDS,
    Assessment,
    AuditReport,
    AuditStatus,
    DimensionState,
    EndReason,
    EventType,
    MessageStage,
    MessageStatus,
    RoleCode,
    RunStatus,
    SenderKind,
    SessionPhase,
    StrictModel,
    TaskKind,
    canonical_json,
    new_id,
    utc_now_iso,
)
from domain.errors import AppError, ErrorCode
from services.context_builder import build_context
from pydantic import Field

logger = logging.getLogger(__name__)


__all__ = [
    "QUESTION_MAX_OUTPUT_TOKENS",
    "REPORT_MAX_OUTPUT_TOKENS",
    "MAX_REPAIR_ROUNDS",
    "QuestionDraft",
    "AnswerDraft",
    "ReportDraft",
    "build_dimension_states",
    "plan_next_dimension",
    "should_close",
    "normalize_assessment",
    "build_fallback_report",
    "render_report_message",
    "run_audit_open",
    "run_audit_answer",
    "run_audit_report",
]



# ---- 拆分后再导出：保持 ``workflows.audit`` 的既有导入面 ---- #
from workflows.audit_pure import (  # noqa: F401
    AnswerDraft,
    MAX_REPAIR_ROUNDS,
    PURPOSE_ANSWER,
    PURPOSE_OPEN,
    PURPOSE_REPORT,
    QUESTION_MAX_OUTPUT_TOKENS,
    QuestionDraft,
    REPAIR_INSTRUCTION,
    REPORT_MAX_OUTPUT_TOKENS,
    ReportDraft,
    _DIMENSION_PRIORITY,
    _MODEL_ASSESSMENTS,
    _assessment_value,
    _dimension_label,
    _end_reason_of,
    _experiment_methods,
    _refs_of,
    build_dimension_states,
    build_fallback_report,
    normalize_assessment,
    plan_next_dimension,
    render_report_message,
    should_close,
)
from workflows.audit_prompts import (  # noqa: F401
    _answer_instruction,
    _open_instruction,
    _report_instruction,
)




# ---- 拆分自 workflows/audit.py（第 52 批，B 维单文件治理）---- #
# 仓储懒加载、上下文/用量小工具、结构化输出与失败收口。

# --------------------------------------------------------------------------- #
# 仓储 / 命令服务（延迟 import，避免与 runner 形成环）
# --------------------------------------------------------------------------- #


def _audit_repo() -> Any:
    from repositories import audit_repo

    return audit_repo


def _run_repo() -> Any:
    from repositories import run_repo

    return run_repo


def _session_repo() -> Any:
    from repositories import session_repo

    return session_repo


def _command_service() -> Any:
    from services import command_service

    return command_service


def _llm_client_module() -> Any:
    from core import llm_client

    return llm_client


# --------------------------------------------------------------------------- #
# 通用小工具
# --------------------------------------------------------------------------- #


def _load_audit(db: Any, audit_id: str) -> Any:
    audit = _audit_repo().get_audit(db, audit_id)
    if audit is None:
        raise AppError(ErrorCode.NOT_FOUND, "审计不存在", details={"audit_id": audit_id})
    return audit


def _load_state(db: Any, session_id: str, product_version: int) -> Any:
    return _session_repo().get_product_state(db, session_id, version=int(product_version))


def _questions(db: Any, audit_id: str) -> list[Any]:
    return list(_audit_repo().questions_for_audit(db, audit_id))


def _current_message_id(ctx: Any) -> str | None:
    row = getattr(ctx, "current_message", None)
    return getattr(row, "id", None) if row is not None else None


def _run_id(ctx: Any) -> str:
    return str(getattr(getattr(ctx, "run", None), "id", "") or "")


def _reference_texts(ctx: Any) -> tuple[dict[str, str], dict[str, str]]:
    """报告侧来源原文（消息 + 证据）；取不到时返回空表 → 所有数字都会被标未验证。"""

    db = getattr(ctx, "db", None)
    session_id = _session_id(ctx)
    if db is None or not session_id:
        return {}, {}
    try:
        return session_repo.load_reference_texts(db, session_id)
    except Exception:  # noqa: BLE001 - 标注是尽力而为，不能阻塞报告生成
        logger.warning(
            "event=audit.reference_texts_failed session_id=%s", session_id, exc_info=True
        )
        return {}, {}


def _session_id(ctx: Any) -> str:
    run = getattr(ctx, "run", None)
    return str(getattr(run, "session_id", "") or "")


def _run_status(ctx: Any) -> RunStatus | None:
    raw = getattr(getattr(ctx, "run", None), "status", None)
    try:
        return RunStatus(str(raw))
    except (TypeError, ValueError):
        return None


def _question_id_from_run(ctx: Any) -> str:
    """从 Run 行读取绑定问题 id（ctx.run 可能是过期快照）。"""

    run_id = _run_id(ctx)
    if not run_id:
        return ""
    try:
        row = _run_repo().get_run(ctx.db, run_id)
    except Exception:  # noqa: BLE001 - 读取失败按缺失处理，上层会重试
        # 缺失 question_id 会让答案落不到问题行上，必须能在日志里看到原因。
        logger.warning("event=audit.question_id_lookup_failed run_id=%s", run_id, exc_info=True)
        return ""
    return str(getattr(row, "question_id", "") or "") if row is not None else ""


def _remaining_timeout(ctx: Any) -> float:
    deadline = getattr(ctx, "deadline_epoch", None)
    if deadline is None:
        return float(STEP_TIMEOUT_SECONDS)
    try:
        remaining = float(deadline) - time.time()
    except (TypeError, ValueError):
        return float(STEP_TIMEOUT_SECONDS)
    return max(5.0, min(float(STEP_TIMEOUT_SECONDS), remaining))


def _max_context_tokens(ctx: Any) -> int:
    budget = getattr(ctx, "budget", None)
    value = getattr(budget, "max_context_input_tokens", None)
    try:
        return int(value) if value else MAX_CONTEXT_INPUT_TOKENS
    except (TypeError, ValueError):
        return MAX_CONTEXT_INPUT_TOKENS


def _merge_usage(target: dict[str, Any], result: Any) -> None:
    usage = getattr(result, "usage", None)
    payload: dict[str, Any] = {}
    if usage is not None:
        if hasattr(usage, "as_dict"):
            payload = dict(usage.as_dict() or {})
        elif isinstance(usage, dict):
            payload = dict(usage)
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        try:
            target[key] = int(target.get(key, 0)) + int(payload.get(key, 0) or 0)
        except (TypeError, ValueError):
            continue
    target["calls"] = int(target.get("calls", 0)) + 1


def _format_validation_error(error: Exception) -> str:
    errors = getattr(error, "errors", None)
    if callable(errors):
        try:
            items = errors()
        except (AttributeError, TypeError, ValueError):  # pragma: no cover - pydantic 内部异常
            logger.warning("event=audit.validation_errors_failed", exc_info=True)
            items = []
        parts = []
        for item in list(items)[:6]:
            loc = ".".join(str(piece) for piece in item.get("loc", ()))
            parts.append(f"{loc}: {item.get('msg', '')}".strip(": "))
        if parts:
            return "；".join(parts)
    return str(error)[:600]


def _failed(
    ctx: Any,
    code: Any,
    message: str,
    *,
    warnings: Sequence[str] | None = None,
    events: Sequence[dict[str, Any]] | None = None,
    session_phase: SessionPhase | None = None,
    apply: Any = None,
    usage: dict[str, Any] | None = None,
) -> Any:
    cs = _command_service()
    return cs.RunOutcome(
        status=RunStatus.failed,
        error_code=str(code),
        error_message=str(message),
        warnings=list(warnings or []),
        events=list(events or []),
        session_phase=session_phase,
        brief_status=None,
        usage=usage or None,
        apply=apply,
    )


# --------------------------------------------------------------------------- #
# 上下文与模型调用
# --------------------------------------------------------------------------- #


def _context_messages(
    ctx: Any,
    *,
    task_kind: TaskKind,
    audit: Any,
    instruction: str,
    current_message_id: str | None = None,
) -> tuple[list[dict[str, Any]], Any]:
    """装配审计上下文；返回 ``(messages, bundle)``。

    审计的会话阶段与问题都通过 ``build_context`` 的审计分节注入；这里不再
    自行拼接历史消息，避免与 FR-02 的注入顺序产生第二套真相。
    """

    bundle = build_context(
        ctx.db,
        session_id=_session_id(ctx),
        task_kind=task_kind,
        role_code=RoleCode.interviewer,
        product_version=int(getattr(audit, "product_version", 1) or 1),
        current_message_id=current_message_id,
        audit_id=str(getattr(audit, "id", "")),
        prompt_version=PROMPT_VERSION,
        max_input_tokens=_max_context_tokens(ctx),
    )
    messages = build_role_messages(RoleCode.interviewer, bundle, PROMPT_VERSION)
    messages.append({"role": "user", "content": instruction})
    return messages, bundle


async def _complete_json(
    ctx: Any,
    *,
    messages: list[dict[str, Any]],
    schema: dict[str, Any],
    max_output_tokens: int,
    purpose: str,
) -> tuple[Any, Any]:
    llm = getattr(ctx, "llm", None)
    if llm is None or not hasattr(llm, "complete_json"):
        raise AppError(ErrorCode.INTERNAL, "缺少 LLM 客户端，无法执行审计")
    return await llm.complete_json(
        messages=messages,
        max_output_tokens=max_output_tokens,
        timeout_seconds=_remaining_timeout(ctx),
        purpose=purpose,
        json_schema=schema,
        temperature=0.2,
    )


async def _structured(
    ctx: Any,
    *,
    messages: list[dict[str, Any]],
    model_cls: Any,
    schema: dict[str, Any],
    max_output_tokens: int,
    purpose: str,
    label: str,
    warnings: list[str],
    usage: dict[str, Any],
) -> tuple[Any, list[dict[str, Any]]]:
    """调用模型并按 ``model_cls`` 严格校验；失败最多回喂修复一次。

    ``LLMOutputInvalidError``（非法 JSON）与 pydantic 校验失败都会回喂错误
    后重试一次，仍失败则抛 :class:`ValueError`（调用方转成 failed 结果）。
    """

    working = list(messages)
    last_error: Exception | None = None
    for attempt in range(MAX_REPAIR_ROUNDS + 1):
        parsed: Any = None
        try:
            parsed, result = await _complete_json(
                ctx,
                messages=working,
                schema=schema,
                max_output_tokens=max_output_tokens,
                purpose=purpose,
            )
            _merge_usage(usage, result)
            return model_cls.model_validate(parsed), working
        except ValidationError as error:
            last_error = error
            if attempt >= MAX_REPAIR_ROUNDS:
                raise ValueError(_format_validation_error(error)) from error
            detail = _format_validation_error(error)
            warnings.append(f"{label}输出不符合协议，已回喂校验错误修复一次：{detail[:200]}")
            working = working + [
                {"role": "assistant", "content": canonical_json(parsed)[:4000]},
                {"role": "user", "content": REPAIR_INSTRUCTION.replace("{error}", detail[:600])},
            ]
        except Exception as error:  # noqa: BLE001 - 只识别"输出不可解析"这一类
            if not _is_output_invalid(error):
                raise
            last_error = error
            if attempt >= MAX_REPAIR_ROUNDS:
                raise ValueError(str(error)[:600]) from error
            warnings.append(f"{label}输出不是合法 JSON，已回喂错误修复一次：{str(error)[:200]}")
            working = working + [
                {
                    "role": "user",
                    "content": REPAIR_INSTRUCTION.replace("{error}", str(error)[:600]),
                }
            ]
    raise ValueError(str(last_error)[:600])  # pragma: no cover - 循环必然返回或抛出


def _is_output_invalid(error: Exception) -> bool:
    try:
        cls = _llm_client_module().LLMOutputInvalidError
    except Exception:  # noqa: BLE001 - llm_client 可能被替换或不可用，按无用量处理
        logger.warning("event=audit_support.output_invalid_probe_failed", exc_info=True)
        return False
    return isinstance(error, cls)


def _max_step_attempts() -> int:
    """runner 的单步骤上游尝试上限；延迟导入避免 workflows 包内循环依赖。"""

    try:
        from workflows import runner

        value = int(getattr(runner, "MAX_STEP_ATTEMPTS", 1))
    except Exception:  # noqa: BLE001 - runner 依赖可能缺失，按默认尝试次数处理
        # 回落到单次尝试会让「可重试的模型错误」直接失败，排查时必须能看到这条。
        logger.warning("event=audit_support.max_step_attempts_fallback", exc_info=True)
        return 1
    return max(1, value)


def _defer_transport_failure(ctx: Any, error: LLMError) -> bool:
    """可重试且仍有尝试额度：交回 runner 重试，此处不落库。

    与 runner 的 ``except LLMError`` 分支保持一致（``attempt_no`` 由 runner 通过
    :class:`workflows.runner.StepContext` 注入）；额度耗尽后由本模块把失败写进
    审计状态，避免「Run 失败但审计停在 opening/active」的两套状态脱节。
    """

    if not bool(getattr(error, "retryable", False)):
        return False
    attempt_no = int(getattr(ctx, "attempt_no", 1) or 1)
    return attempt_no < _max_step_attempts()


def _transport_failure_message(error: LLMError) -> str:
    """把上游错误转成用户可读的失败原因（保留原文里的处置提示，如「更新 API Key」）。"""

    text = str(error).strip() or "上游模型服务调用失败"
    return text[:300]


# --------------------------------------------------------------------------- #
