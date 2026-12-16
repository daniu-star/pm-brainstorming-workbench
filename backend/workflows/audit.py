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

import logging

logger = logging.getLogger(__name__)

import json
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
    ReportMeta,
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
    absent_roles_note,
    build_dimension_states,
    build_fallback_report,
    end_reason_for_states,
    normalize_assessment,
    plan_next_dimension,
    render_report_message,
    should_close,
)
from workflows.audit_prompts import (  # noqa: F401
    AUDIT_PROMPT_VERSION,
    _answer_instruction,
    _open_instruction,
    _report_instruction,
)


# ---- 拆分后再导出：保持 ``workflows.audit`` 的既有导入面（第 52 批）---- #
from workflows.audit_support import (  # noqa: F401
    _audit_repo,
    _command_service,
    _context_messages,
    _current_message_id,
    _defer_transport_failure,
    _failed,
    _load_audit,
    _load_state,
    _question_id_from_run,
    _questions,
    _reference_texts,
    _run_status,
    _session_id,
    _structured,
    _transport_failure_message,
)
from workflows.audit_apply import (  # noqa: F401
    _apply_answer, _apply_answer_failure, _apply_closing_failure,
    _apply_open, _apply_open_failure, _apply_report,
    _guarded_audit, _source_ids, _transition,
)


# --------------------------------------------------------------------------- #
# 报告生成
# --------------------------------------------------------------------------- #


def _apply_report_draft(
    draft: ReportDraft,
    *,
    audit: Any,
    states: Sequence[DimensionState],
    product_state: Any,
    warnings: list[str],
    message_texts: dict[str, str] | None = None,
    evidence_texts: dict[str, str] | None = None,
    report_meta: ReportMeta | None = None,
) -> AuditReport:
    """把模型报告与结构化记录对齐：不凭空虚增 supported 结论。"""

    has_supported = any(state.assessment is Assessment.supported for state in states)
    supported = [item.strip() for item in draft.supported_points if str(item).strip()][:16]
    if not has_supported and supported:
        warnings.append("没有任何维度被评估为 supported，已丢弃模型给出的已支撑结论")
        supported = []

    fallback = build_fallback_report(audit=audit, states=states, product_state=product_state)
    gaps = [item.strip() for item in draft.unresolved_gaps if str(item).strip()][:16] or fallback.unresolved_gaps
    experiments = (
        [item.strip() for item in draft.recommended_experiments if str(item).strip()][:8]
        or fallback.recommended_experiments
    )
    limitations = str(draft.limitations or "").strip()[:2000]
    if not has_supported:
        extra = "本次审计没有任何维度被评估为 supported，因此不列出已支撑结论。"
        limitations = (limitations + " " + extra).strip() if limitations else extra
    absent_note = absent_roles_note(product_state)
    if absent_note:
        limitations = (limitations + " " + absent_note).strip() if limitations else absent_note

    # 摘要必须有内容：模型漏写时用结构化兜底摘要，避免报告页出现一块空白。
    summary = str(draft.summary or "").strip()[:4000] or fallback.summary

    # AC-20 延伸：报告正文里的数字也要能回到来源。只标注、不改写，不改动模型原文。
    reference = chr(10).join(
        [*(message_texts or {}).values(), *(evidence_texts or {}).values()]
    )
    unverified, suggestion = number_guard.audit_report_texts(
        texts=[*supported, *gaps, *experiments, limitations, summary],
        source_text=reference,
    )
    if unverified:
        warnings.append(
            "审计报告含未验证数字："
            + "、".join(unverified)
            + "（来源原文中找不到，已在报告顶部标注为未验证）"
        )

    return AuditReport(
        audit_id=str(getattr(audit, "id", "") or ""),
        product_version=int(getattr(audit, "product_version", 1) or 1),
        audit_version=int(getattr(audit, "audit_version", 1) or 1),
        end_reason=_end_reason_of(audit),
        question_count=max(0, min(int(getattr(audit, "question_count", 0) or 0), AUDIT_QUESTION_HARD_LIMIT)),
        dimension_states=list(states),
        supported_points=supported,
        unresolved_gaps=gaps,
        recommended_experiments=experiments,
        limitations=limitations,
        summary=summary,
        unverified_numbers=unverified,
        verification_suggestion=suggestion,
        generated_by="model",
        report_meta=report_meta,
    )


async def _generate_report(
    ctx: Any,
    *,
    audit: Any,
    states: Sequence[DimensionState],
    product_state: Any,
    warnings: list[str],
    usage: dict[str, Any],
    allow_model: bool = True,
) -> tuple[AuditReport, str]:
    """生成报告；模型不可用时回落到确定性「有限总结」。"""

    answered = any(state.answered_question_ids for state in states) or any(
        state.assessment is not Assessment.not_discussed and state.assessment is not Assessment.awaiting_answer
        for state in states
    )
    if not allow_model or not answered:
        note = ""
        if not answered:
            note = (
                "本次审计没有可用的结构化评估记录，"
                "因此只给出有限总结，不包含任何推断性结论。"
            )
        warnings.append("审计记录不足以支撑模型报告，已使用确定性有限总结")
        return build_fallback_report(audit=audit, states=states, product_state=product_state, note=note), "fallback"

    instruction = _report_instruction(audit, states=states, question_count=int(audit.question_count or 0))
    try:
        messages, _bundle = _context_messages(
            ctx,
            task_kind=TaskKind.audit_report,
            audit=audit,
            instruction=instruction,
            current_message_id=_current_message_id(ctx),
        )
        draft, _working = await _structured(
            ctx,
            messages=messages,
            model_cls=ReportDraft,
            schema=ReportDraft.model_json_schema(),
            max_output_tokens=REPORT_MAX_OUTPUT_TOKENS,
            purpose=PURPOSE_REPORT,
            label="审计报告",
            warnings=warnings,
            usage=usage,
        )
    except ValueError as error:
        warnings.append(f"审计报告生成失败，已使用确定性有限总结：{str(error)[:200]}")
        note = (
            "模型报告不可用（输出不合协议），本报告由结构化审计记录生成的有限总结："
            "只包含已被评估的维度，未讨论的维度不做推断。"
        )
        return build_fallback_report(audit=audit, states=states, product_state=product_state, note=note), "fallback"

    message_texts, evidence_texts = _reference_texts(ctx)
    report_meta = ReportMeta(
        model=str(getattr(getattr(ctx, "llm", None), "model", "") or "") or None,
        prompt_version=AUDIT_PROMPT_VERSION,
        temperature=0.2,
        input_digest=number_guard.reference_digest([*message_texts.values(), *evidence_texts.values()]),
        generated_at=utc_now_iso(),
    )
    return (
        _apply_report_draft(
            draft,
            audit=audit,
            states=states,
            product_state=product_state,
            warnings=warnings,
            message_texts=message_texts,
            evidence_texts=evidence_texts,
            report_meta=report_meta,
        ),
        "model",
    )


# --------------------------------------------------------------------------- #
# 入口：开场
# --------------------------------------------------------------------------- #


async def run_audit_open(ctx: Any) -> Any:
    """审计开场：写入第 1 个问题并把审计推进到 active。"""

    audit_id = str(getattr(getattr(ctx, "run", None), "audit_id", "") or "")
    try:
        return await _open(ctx)
    except AppError as error:
        return _failed(ctx, error.code, error.message)
    except LLMError as error:
        if _defer_transport_failure(ctx, error):
            raise
        return _failed(
            ctx,
            error.code,
            _transport_failure_message(error),
            session_phase=SessionPhase.brainstorming,
            apply=_apply_open_failure(ctx=ctx, audit_id=audit_id) if audit_id else None,
        )


async def _open(ctx: Any) -> Any:
    cs = _command_service()
    audit_id = str(getattr(getattr(ctx, "run", None), "audit_id", "") or "")
    if not audit_id:
        return _failed(ctx, ErrorCode.INVALID_REQUEST, "审计开场缺少 audit_id")

    audit = _load_audit(ctx.db, audit_id)
    status = AuditStatus(str(audit.status))
    warnings: list[str] = []
    usage: dict[str, Any] = {}

    if _run_status(ctx) is RunStatus.cancel_requested:
        warnings.append("执行已收到取消请求，本次不再提问")
        return cs.RunOutcome(status=RunStatus.succeeded, warnings=warnings, session_phase=None)

    question_count = int(audit.question_count or 0)
    # 开场传输失败后审计落到 failed（question_count 仍为 0）。此时允许重放开场：
    # failed → opening 是状态机里的既有恢复路径（见 AUDIT_TRANSITIONS）。
    replay_failed_open = status is AuditStatus.failed and question_count == 0
    if status not in (AuditStatus.created, AuditStatus.opening) and not replay_failed_open:
        warnings.append(f"审计状态为 {status.value}，开场步骤不再重复执行")
        return cs.RunOutcome(status=RunStatus.succeeded, warnings=warnings, session_phase=None)
    if question_count > 0:
        warnings.append(f"审计状态为 {status.value}，开场步骤不再重复执行")
        return cs.RunOutcome(status=RunStatus.succeeded, warnings=warnings, session_phase=None)

    states = build_dimension_states(_questions(ctx.db, audit_id))
    dimension = plan_next_dimension(states) or AUDIT_DIMENSIONS[0]
    issue_ids = _known_issue_ids(ctx, audit)

    messages, bundle = _context_messages(
        ctx,
        task_kind=TaskKind.audit_open,
        audit=audit,
        instruction=_open_instruction(audit, dimension=dimension, issue_ids=issue_ids),
        current_message_id=_current_message_id(ctx),
    )

    try:
        draft, _working = await _structured(
            ctx,
            messages=messages,
            model_cls=QuestionDraft,
            schema=QuestionDraft.model_json_schema(),
            max_output_tokens=QUESTION_MAX_OUTPUT_TOKENS,
            purpose=PURPOSE_OPEN,
            label="审计开场问题",
            warnings=warnings,
            usage=usage,
        )
    except ValueError as error:
        warnings.append(f"审计开场问题两次未通过协议校验：{str(error)[:200]}")
        return _failed(
            ctx,
            ErrorCode.MODEL_OUTPUT_INVALID,
            "开场问题未能通过协议校验，审计未启动",
            warnings=warnings,
            usage=usage,
            session_phase=SessionPhase.brainstorming,
            apply=_apply_open_failure(ctx=ctx, audit_id=audit_id),
        )

    planned = dimension
    if draft.dimension and draft.dimension not in AUDIT_DIMENSIONS:
        warnings.append(f"模型给出的维度 {draft.dimension!r} 非法，已按计划维度 {planned} 提问")
    elif draft.dimension and draft.dimension != planned:
        warnings.append(f"模型建议维度 {draft.dimension} 与计划维度 {planned} 不一致，按计划维度提问")

    issue_refs = _valid_issue_refs(draft.issue_refs, issue_ids, warnings)
    question_text = draft.question_text.strip()[:1000]
    message_id = new_id()

    message = cs.OutgoingMessage(
        content=(
            f"我们开始一次结构化的产品评审，目标约 {AUDIT_QUESTION_TARGET} 个问题。\n\n{question_text}"
        )[:MAX_DISPLAY_TEXT_CHARS],
        sender_kind=SenderKind.agent,
        role_code=RoleCode.interviewer,
        stage=MessageStage.audit,
        status=MessageStatus.completed,
        audit_id=audit_id,
        message_id=message_id,
    )
    events = [
        {
            "type": EventType.audit_updated.value,
            "payload": {
                "audit_id": audit_id,
                "status": AuditStatus.active.value,
                "question_count": 1,
                "ordinal": 1,
                "dimension": planned,
            },
        }
    ]
    return cs.RunOutcome(
        status=RunStatus.succeeded,
        messages=[message],
        events=events,
        warnings=warnings,
        usage=usage or None,
        session_phase=SessionPhase.auditing,
        brief_status=None,
        apply=_apply_open(
            ctx=ctx,
            audit_id=audit_id,
            dimension=planned,
            question_text=question_text,
            issue_refs=issue_refs,
            question_message_id=message_id,
        ),
    )


# --------------------------------------------------------------------------- #
# 入口：回答
# --------------------------------------------------------------------------- #


async def run_audit_answer(ctx: Any) -> Any:
    """评估一个已回答的问题，并生成下一个问题或收尾报告。"""

    audit_id = str(getattr(getattr(ctx, "run", None), "audit_id", "") or "")
    try:
        return await _answer(ctx)
    except AppError as error:
        return _failed(ctx, error.code, error.message)
    except LLMError as error:
        if _defer_transport_failure(ctx, error):
            raise
        return _failed(
            ctx,
            error.code,
            _transport_failure_message(error),
            session_phase=SessionPhase.auditing,
            apply=_apply_answer_failure(ctx=ctx, audit_id=audit_id) if audit_id else None,
        )


async def _answer(ctx: Any) -> Any:
    cs = _command_service()
    run = getattr(ctx, "run", None)
    audit_id = str(getattr(run, "audit_id", "") or "")
    question_id = str(getattr(run, "question_id", "") or "") or str(getattr(ctx, "question_id", "") or "")
    if audit_id and not question_id:
        # 兜底：运行上下文可能只带 run.id（重放/恢复路径），从 Run 行重新读取绑定问题。
        question_id = _question_id_from_run(ctx)
    if not audit_id or not question_id:
        return _failed(ctx, ErrorCode.INVALID_REQUEST, "回答评估缺少 audit_id 或 question_id")

    audit = _load_audit(ctx.db, audit_id)
    status = AuditStatus(str(audit.status))
    warnings: list[str] = []
    usage: dict[str, Any] = {}

    if _run_status(ctx) is RunStatus.cancel_requested:
        warnings.append("执行已收到取消请求，本次不再写入评估或新问题")
        return cs.RunOutcome(status=RunStatus.succeeded, warnings=warnings, session_phase=None)

    if status not in (AuditStatus.active, AuditStatus.closing):
        warnings.append(f"审计状态为 {status.value}，本次回答不再写入评估或新问题")
        return cs.RunOutcome(status=RunStatus.succeeded, warnings=warnings, session_phase=None)

    question = _audit_repo().get_question(ctx.db, audit_id, question_id)
    if question is None:
        return _failed(ctx, ErrorCode.NOT_FOUND, "审计问题不存在", usage=usage)
    if not getattr(question, "answer_message_id", None):
        warnings.append("该问题还没有已提交的回答，本次不生成评估")
        return cs.RunOutcome(status=RunStatus.succeeded, warnings=warnings, session_phase=None)

    ordinal = int(getattr(question, "ordinal", 0) or 0)
    state = _load_state(ctx.db, _session_id(ctx), int(audit.product_version))
    issue_ids = _known_issue_ids(ctx, audit)

    # 结束请求已落库（`end_audit` 控制意图）时，本次评估必须完成并落库，但不得再
    # 追加下一问、发新消息或自行收尾——收尾由扫描器（reconcile）在 Run 结束后补做。
    # 这样「用户答题 → 立即点结束」不会丢掉正在评估的这一题（AC-36）。
    ending = status is AuditStatus.closing or _end_requested(ctx.db, audit_id)

    states_before = build_dimension_states(_questions(ctx.db, audit_id))
    preview = _preview_states(states_before, question, assessment=Assessment.supported)
    closing = (not ending) and should_close(
        ordinal=ordinal, question_count=int(audit.question_count or 0), states=preview
    )
    next_dimension = None if (ending or closing) else plan_next_dimension(preview)

    messages, bundle = _context_messages(
        ctx,
        task_kind=TaskKind.audit_answer,
        audit=audit,
        instruction=_answer_instruction(
            audit,
            question=question,
            ordinal=ordinal,
            closing=ending or closing,
            next_dimension=next_dimension,
            issue_ids=issue_ids,
        ),
        current_message_id=_current_message_id(ctx),
    )

    try:
        draft, _working = await _structured(
            ctx,
            messages=messages,
            model_cls=AnswerDraft,
            schema=AnswerDraft.model_json_schema(),
            max_output_tokens=QUESTION_MAX_OUTPUT_TOKENS,
            purpose=PURPOSE_ANSWER,
            label="审计评估",
            warnings=warnings,
            usage=usage,
        )
    except ValueError as error:
        warnings.append(f"审计评估两次未通过协议校验：{str(error)[:200]}")
        return _failed(
            ctx,
            ErrorCode.MODEL_OUTPUT_INVALID,
            "回答已保存，但评估或下一问生成失败，可重试继续",
            warnings=warnings,
            usage=usage,
            session_phase=SessionPhase.auditing,
            apply=_apply_answer_failure(ctx=ctx, audit_id=audit_id),
        )

    assessment, rationale, evidence_refs = normalize_assessment(
        draft.assessment,
        rationale=draft.rationale,
        evidence_refs=draft.evidence_refs,
        allowed_evidence=getattr(bundle, "evidence_refs", []) or [],
        warnings=warnings,
    )

    # 模型调用期间用户可能刚提交了「结束审计」：落库前再确认一次，避免生成
    # 下一问/报告消息而旧评估又没写（消息与问题行错位）。
    if not ending:
        latest_audit = _load_audit(ctx.db, audit_id)
        if AuditStatus(str(latest_audit.status)) is AuditStatus.closing or _end_requested(
            ctx.db, audit_id
        ):
            ending = True
            closing = False
            next_dimension = None

    message_id = new_id()
    report: AuditReport | None = None
    report_message = ""
    next_question: dict[str, Any] | None = None
    content = ""
    generated_by = "n/a"

    if ending:
        # 只落评估：不发消息、不加下一问、不生成报告；收尾交给 reconcile。
        pass
    elif closing:
        states_after = _preview_states(states_before, question, assessment=assessment)
        report, generated_by = await _generate_report(
            ctx,
            audit=audit,
            states=states_after,
            product_state=state,
            warnings=warnings,
            usage=usage,
        )
        content = render_report_message(report)
    else:
        content = _next_question_text(
            draft,
            audit=audit,
            dimension=str(next_dimension),
            issue_ids=issue_ids,
            warnings=warnings,
        )
        next_question = {
            "dimension": str(next_dimension),
            "question_text": content,
            "issue_refs": _valid_issue_refs(
                draft.next_question.issue_refs if draft.next_question else [], issue_ids, warnings
            ),
            "message_id": message_id,
        }

    message: cs.OutgoingMessage | None = None
    if content:
        message = cs.OutgoingMessage(
            content=content,
            sender_kind=SenderKind.agent,
            role_code=RoleCode.interviewer,
            stage=MessageStage.audit,
            status=MessageStatus.completed,
            audit_id=audit_id,
            message_id=message_id,
        )
    if ending:
        event_payload: dict[str, Any] = {
            "audit_id": audit_id,
            "status": (
                AuditStatus.closing.value
                if status is AuditStatus.closing
                else AuditStatus.active.value
            ),
            "question_count": int(audit.question_count or 0),
            "assessed_ordinal": ordinal,
            "assessment": assessment.value,
            "ending": True,
        }
    elif closing:
        event_payload = {
            "audit_id": audit_id,
            "status": AuditStatus.completed.value,
            "question_count": int(audit.question_count or 0),
            "end_reason": _end_reason_of(audit).value,
            "generated_by": generated_by,
        }
    else:
        event_payload = {
            "audit_id": audit_id,
            "status": AuditStatus.active.value,
            "question_count": ordinal + 1,
            "ordinal": ordinal + 1,
            "dimension": str(next_dimension),
            "assessed_ordinal": ordinal,
            "assessment": assessment.value,
        }

    return cs.RunOutcome(
        status=RunStatus.succeeded,
        messages=[message] if message is not None else [],
        events=[{"type": EventType.audit_updated.value, "payload": event_payload}],
        warnings=warnings,
        usage=usage or None,
        session_phase=(
            SessionPhase.audit_completed
            if closing
            else (None if ending else SessionPhase.auditing)
        ),
        brief_status=None,
        apply=_apply_answer(
            ctx=ctx,
            audit_id=audit_id,
            question_id=question_id,
            assessment=assessment,
            rationale=rationale,
            evidence_refs=evidence_refs,
            next_question=next_question,
            report=report,
            generated_by=generated_by,
            finalize=not ending,
        ),
    )


def _end_requested(db: Any, audit_id: str) -> bool:
    """审计是否已有未完成的 end_audit 控制意图（用户已请求结束）。"""

    return _audit_repo().pending_end_intent(db, audit_id) is not None


def _preview_states(
    states: Sequence[DimensionState],
    question: Any,
    *,
    assessment: Assessment,
) -> list[DimensionState]:
    """在内存里把当前问题的评估合进维度状态（用于确定收尾/计划）。"""

    dimension = str(getattr(question, "dimension", "") or "")
    preview: list[DimensionState] = []
    current_score = _DIMENSION_PRIORITY.get(assessment, 0)
    for state in states:
        if state.key != dimension:
            preview.append(state)
            continue
        asked = list(state.asked_question_ids)
        if question.id not in asked:
            asked.append(str(question.id))
        answered = list(state.answered_question_ids)
        if assessment is not Assessment.awaiting_answer and question.id not in answered:
            answered.append(str(question.id))
        # 与 ``build_dimension_states`` 同一合并规则：评估取信息量更高的一条，
        # 同分取后问的。旧实现直接覆盖，导致预演出的维度状态与落库后的不一致。
        chosen = assessment
        if current_score < _DIMENSION_PRIORITY.get(state.assessment, 0):
            chosen = state.assessment
        preview.append(
            state.model_copy(
                update={
                    "asked_question_ids": asked,
                    "answered_question_ids": answered,
                    "assessment": chosen,
                }
            )
        )
    return preview


def _next_question_text(
    draft: AnswerDraft,
    *,
    audit: Any,
    dimension: str,
    issue_ids: Sequence[str],
    warnings: list[str],
) -> str:
    """下一问的正文：优先模型输出，缺省用确定性模板（维度来自计划）。"""

    candidate = draft.next_question.question_text if draft.next_question else ""
    text = str(candidate or "").strip()
    if text:
        return text[:1000]
    label = _dimension_label(dimension)
    warnings.append(f"模型没有给出可用的下一个问题，已按计划维度「{label}」使用模板问题")
    return (
        f"关于「{label}」，目前还有哪个关键假设没有被验证？"
        "请给出你的判断依据，以及可以低成本验证它的办法。"
    )[:1000]


def _known_issue_ids(ctx: Any, audit: Any) -> list[str]:
    """上下文中可被引用的 issue_id / claim_id（评审问题关联用）。"""

    try:
        state = _load_state(ctx.db, _session_id(ctx), int(audit.product_version))
    except Exception:  # noqa: BLE001 - 引用读取失败退化为空映射，报告照常生成
        # 退化本身是设计（宁可少给模型可引用 ID，也不阻断审计），但模型侧看到
        # 的引用集变小会影响评审质量，所以必须留痕，便于对照「评审为什么漏了问题」。
        logger.warning(
            "event=audit.known_issue_ids_failed session_id=%s product_version=%s",
            _session_id(ctx),
            getattr(audit, "product_version", None),
            exc_info=True,
        )
        return []
    ids: list[str] = []
    try:
        ids.extend(str(item) for item in state.claim_ids())
    except Exception:  # noqa: BLE001 - 模型实例可能没有该方法（第三方或测试替身）
        logger.warning(
            "event=audit.claim_ids_unavailable session_id=%s product_version=%s",
            _session_id(ctx),
            getattr(audit, "product_version", None),
            exc_info=True,
        )
    for issue in getattr(state, "unresolved_issues", None) or []:
        issue_id = getattr(issue, "id", None)
        if issue_id:
            ids.append(str(issue_id))
    return list(dict.fromkeys(ids))


def _valid_issue_refs(refs: Sequence[str], known: Sequence[str], warnings: list[str]) -> list[str]:
    allowed = {str(item) for item in known}
    kept = [str(ref) for ref in refs or [] if str(ref) in allowed]
    dropped = [str(ref) for ref in refs or [] if str(ref) not in allowed]
    if dropped:
        warnings.append("问题引用了上下文中不存在的 issue_id/claim_id " + "、".join(dropped[:3]) + "，已忽略")
    return kept[:MAX_REFS_PER_ITEM]


# --------------------------------------------------------------------------- #
# 入口：报告
# --------------------------------------------------------------------------- #


async def run_audit_report(ctx: Any) -> Any:
    """基于结构化审计记录生成结项报告（closing -> completed）。"""

    try:
        return await _report(ctx)
    except AppError as error:
        return _failed(
            ctx,
            error.code,
            error.message,
            session_phase=SessionPhase.auditing,
            apply=_apply_closing_failure(
                ctx=ctx,
                audit_id=str(getattr(getattr(ctx, "run", None), "audit_id", "") or ""),
                code=error.code,
            ),
        )


async def _report(ctx: Any) -> Any:
    cs = _command_service()
    run = getattr(ctx, "run", None)
    audit_id = str(getattr(run, "audit_id", "") or "")
    if not audit_id:
        return _failed(ctx, ErrorCode.INVALID_REQUEST, "报告生成缺少 audit_id")

    audit = _load_audit(ctx.db, audit_id)
    status = AuditStatus(str(audit.status))
    warnings: list[str] = []
    usage: dict[str, Any] = {}

    if _run_status(ctx) is RunStatus.cancel_requested:
        warnings.append("取消请求优先于报告生成，本次不写报告")
        return cs.RunOutcome(status=RunStatus.succeeded, warnings=warnings, session_phase=None)

    if status is AuditStatus.completed:
        warnings.append("报告已经生成，重复请求不再重写")
        return cs.RunOutcome(status=RunStatus.succeeded, warnings=warnings, session_phase=None)
    if status is AuditStatus.cancelled:
        warnings.append("审计已取消，不生成报告")
        return cs.RunOutcome(status=RunStatus.succeeded, warnings=warnings, session_phase=None)
    if status not in (AuditStatus.closing, AuditStatus.failed):
        warnings.append(f"审计状态为 {status.value}，不生成报告")
        return cs.RunOutcome(status=RunStatus.succeeded, warnings=warnings, session_phase=None)

    states = build_dimension_states(_questions(ctx.db, audit_id))
    product_state = _load_state(ctx.db, _session_id(ctx), int(audit.product_version))
    report, generated_by = await _generate_report(
        ctx,
        audit=audit,
        states=states,
        product_state=product_state,
        warnings=warnings,
        usage=usage,
    )

    content = render_report_message(report)
    message = cs.OutgoingMessage(
        content=content,
        sender_kind=SenderKind.agent,
        role_code=RoleCode.interviewer,
        stage=MessageStage.audit,
        status=MessageStatus.completed,
        audit_id=audit_id,
        message_id=new_id(),
    )
    events = [
        {
            "type": EventType.audit_updated.value,
            "payload": {
                "audit_id": audit_id,
                "status": AuditStatus.completed.value,
                "question_count": int(audit.question_count or 0),
                "end_reason": _end_reason_of(audit).value,
                "generated_by": generated_by,
            },
        }
    ]
    return cs.RunOutcome(
        status=RunStatus.succeeded,
        messages=[message],
        events=events,
        warnings=warnings,
        usage=usage or None,
        session_phase=SessionPhase.audit_completed,
        brief_status=None,
        apply=_apply_report(ctx=ctx, audit_id=audit_id, report=report, generated_by=generated_by),
    )