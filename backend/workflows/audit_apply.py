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
    _experiment_methods,
    _refs_of,
    build_dimension_states,
    build_fallback_report,
    end_reason_for_states,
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
# 审计状态机应用：开题 / 作答 / 结项的状态迁移与失败收口。
# 依赖 support 里的小工具（避免重复实现）
from workflows.audit_support import (  # noqa: F401
    _audit_repo,
    _current_message_id,
    _questions,
    _run_id,
    _run_repo,
)


# 守卫与 apply 工厂
# --------------------------------------------------------------------------- #


def _guarded_audit(
    db: Any,
    *,
    ctx: Any,
    audit_id: str,
    expected: Iterable[AuditStatus],
) -> Any | None:
    """提交时的原子守卫：状态不符 / Run 已取消 / 版本已过期 → 放弃写入。"""

    audit = _audit_repo().get_audit(db, audit_id)
    if audit is None:
        return None
    try:
        status = AuditStatus(str(audit.status))
    except ValueError:  # pragma: no cover - 数据损坏
        return None
    if status not in tuple(expected):
        return None

    run = _run_repo().get_run(db, _run_id(ctx))
    if run is None:
        return None
    if RunStatus(str(run.status)) is RunStatus.cancelled:
        return None
    base_version = getattr(run, "base_audit_version", None)
    if base_version is not None and int(base_version) != int(getattr(audit, "audit_version", 0) or 0):
        return None
    return audit


def _transition(current: Any, target: AuditStatus) -> None:
    """校验状态机路径（仅校验，不改行）。"""

    SM.validate_audit_transition(AuditStatus(str(current)), target)


def _apply_open(
    *,
    ctx: Any,
    audit_id: str,
    dimension: str,
    question_text: str,
    issue_refs: Sequence[str],
    question_message_id: str,
) -> Any:
    def _apply(db: Any) -> None:
        audit = _guarded_audit(
            db,
            ctx=ctx,
            audit_id=audit_id,
            expected=(AuditStatus.created, AuditStatus.opening, AuditStatus.failed),
        )
        if audit is None:
            return
        now = utc_now_iso()
        current = AuditStatus(str(audit.status))
        if current is not AuditStatus.opening:
            # created → opening 是首轮；failed → opening 是开场失败后的重放。
            _transition(current, AuditStatus.opening)

        repo = _audit_repo()
        row = repo.add_question(
            db,
            audit,
            ordinal=1,
            dimension=dimension,
            issue_refs=list(issue_refs),
            question_text=question_text,
            question_message_id=question_message_id,
            now_iso=now,
        )
        states = build_dimension_states(_questions(db, audit.id))
        repo.update_audit(
            db,
            audit,
            now_iso=now,
            status=AuditStatus.active,
            question_count=max(1, int(row.ordinal)),
            active_question_id=row.id,
            dimension_states=states,
            audit_version=int(audit.audit_version) + 1,
            pending_continuation=0,
        )

    return _apply


def _apply_open_failure(*, ctx: Any, audit_id: str) -> Any:
    def _apply(db: Any) -> None:
        audit = _guarded_audit(db, ctx=ctx, audit_id=audit_id, expected=(AuditStatus.opening,))
        if audit is None:
            return
        now = utc_now_iso()
        _transition(audit.status, AuditStatus.failed)
        # 失败不推进 audit_version（与 _apply_closing_failure 一致）：开场失败没有
        # 写入任何审计内容，且 retry_run 建子 Run 时会复制父 Run 的
        # base_audit_version，这里 bump 会让「重试该步骤」被
        # RETRY_AUDIT_CONTEXT_CHANGED 拒绝。重复写入由状态守卫
        # （opening → failed，成功后为 active）与 Run 的 base 版本校验兜住。
        _audit_repo().update_audit(
            db,
            audit,
            now_iso=now,
            status=AuditStatus.failed,
            end_reason=EndReason.failed,
            question_count=0,
            active_question_id=None,
        )

    return _apply


def _apply_closing_failure(*, ctx: Any, audit_id: str, code: Any) -> Any:
    """closing 阶段报告生成失败：closing → failed，并保留待完成的报告草稿。

    - ``end_reason`` 统一记为 ``EndReason.failed``——错误码只说明失败原因，不是
      结束方式；具体错误码保存在失败 Run 的 ``error_code`` 上，读侧据此恢复；
    - **不 bump** ``audit_version``：失败没有产出新报告，版本保持不变，
      ``retry_run`` 的 ``base_audit_version`` 校验才能继续复跑；
    - 不清 ``closing_control_id`` / ``report_json``：恢复后仍可生成报告。
    """

    def _apply(db: Any) -> None:
        audit = _guarded_audit(db, ctx=ctx, audit_id=audit_id, expected=(AuditStatus.closing,))
        if audit is None:
            return
        now = utc_now_iso()
        _transition(audit.status, AuditStatus.failed)
        _audit_repo().update_audit(
            db,
            audit,
            now_iso=now,
            status=AuditStatus.failed,
            end_reason=EndReason.failed,
            active_question_id=None,
        )

    return _apply


def _apply_answer(
    *,
    ctx: Any,
    audit_id: str,
    question_id: str,
    assessment: Assessment,
    rationale: str,
    evidence_refs: Sequence[str],
    next_question: dict[str, Any] | None,
    report: AuditReport | None,
    generated_by: str,
    finalize: bool = True,
) -> Any:
    """把评估 +（可选）下一问 +（可选）报告写进同一事务。

    结束请求优先：若审计已处于 ``closing``，或已有待完成的 ``end_audit`` 控制
    意图（用户刚点了结束），本次只写评估与维度状态，不追加下一问、不收尾——
    收尾由扫描器在 Run 结束后建 closing Run 完成（AC-36：不丢正在评估的回答）。
    """

    def _apply(db: Any) -> None:
        audit = _guarded_audit(
            db,
            ctx=ctx,
            audit_id=audit_id,
            expected=(AuditStatus.active, AuditStatus.closing),
        )
        if audit is None:
            return
        repo = _audit_repo()
        question = repo.get_question(db, audit.id, question_id)
        if question is None or not getattr(question, "answer_message_id", None):
            return

        now = utc_now_iso()
        before = {
            "assessment": str(question.assessment),
            "rationale": str(question.rationale or ""),
            "evidence_refs": _refs_of(question),
        }
        new_version = int(audit.audit_version) + 1
        repo.record_assessment(
            db,
            question,
            assessment=assessment,
            rationale=rationale,
            evidence_refs=list(evidence_refs),
            now_iso=now,
        )
        repo.add_assessment_revision(
            db,
            audit_id=audit.id,
            audit_version=new_version,
            dimension=str(question.dimension),
            question_id=question.id,
            before=before,
            after={
                "assessment": assessment.value,
                "rationale": rationale,
                "evidence_refs": list(evidence_refs),
            },
            origin="model",
            source_message_ids=_source_ids(ctx),
            evidence_refs=list(evidence_refs),
            rationale=rationale,
            now_iso=now,
        )

        current = AuditStatus(str(audit.status))
        ending = (
            current is AuditStatus.closing
            or not finalize
            or repo.pending_end_intent(db, audit.id) is not None
        )
        if ending:
            # 只落评估：清掉当前问题指针、刷新维度状态、版本 +1；状态保持不变
            # （active 等待扫描器补推进 closing，closing 等待扫描器建 closing Run）。
            states = build_dimension_states(_questions(db, audit.id))
            repo.update_audit(
                db,
                audit,
                now_iso=now,
                active_question_id=None,
                dimension_states=states,
                audit_version=new_version,
                pending_continuation=0,
            )
            return

        if next_question is not None:
            row = repo.add_question(
                db,
                audit,
                ordinal=int(question.ordinal) + 1,
                dimension=next_question["dimension"],
                issue_refs=list(next_question.get("issue_refs") or ()),
                question_text=next_question["question_text"],
                question_message_id=next_question.get("message_id"),
                now_iso=now,
            )
            states = build_dimension_states(_questions(db, audit.id))
            repo.update_audit(
                db,
                audit,
                now_iso=now,
                status=AuditStatus.active,
                question_count=max(int(audit.question_count or 0), int(row.ordinal)),
                active_question_id=row.id,
                dimension_states=states,
                audit_version=new_version,
                pending_continuation=0,
            )
            return

        # 收尾：active -> closing -> completed 一次写入（报告同事务落库）。
        _transition(audit.status, AuditStatus.closing)
        _transition(AuditStatus.closing, AuditStatus.completed)
        states = build_dimension_states(_questions(db, audit.id))
        final_report = report or build_fallback_report(audit=audit, states=states)
        final_report = final_report.model_copy(
            update={
                "audit_version": new_version,
                "question_count": int(audit.question_count or 0),
                "dimension_states": states,
            }
        )
        repo.save_report_revision(
            db,
            audit_id=audit.id,
            audit_version=new_version,
            report=final_report.model_dump(mode="json"),
            generated_by=generated_by,
            now_iso=now,
        )
        repo.update_audit(
            db,
            audit,
            now_iso=now,
            status=AuditStatus.completed,
            end_reason=end_reason_for_states(states),
            active_question_id=None,
            dimension_states=states,
            report=final_report.model_dump(mode="json"),
            audit_version=new_version,
            pending_continuation=0,
        )

    return _apply


def _apply_answer_failure(*, ctx: Any, audit_id: str) -> Any:
    """评估/下一问生成失败：保留已提交回答，标记待继续（PRD 异常映射表）。"""

    def _apply(db: Any) -> None:
        audit = _guarded_audit(
            db,
            ctx=ctx,
            audit_id=audit_id,
            expected=(AuditStatus.active, AuditStatus.closing),
        )
        if audit is None:
            return
        _audit_repo().update_audit(
            db,
            audit,
            now_iso=utc_now_iso(),
            active_question_id=None,
            pending_continuation=1,
            # 不推进 audit_version：失败没有写入评估/下一问，且 retry_run 的子 Run
            # 复制父 Run 的 base_audit_version，bump 会让「重试该步骤」被
            # RETRY_AUDIT_CONTEXT_CHANGED 拒绝（与 _apply_closing_failure 一致）。
        )

    return _apply


def _apply_report(
    *,
    ctx: Any,
    audit_id: str,
    report: AuditReport,
    generated_by: str,
) -> Any:
    def _apply(db: Any) -> None:
        audit = _guarded_audit(
            db,
            ctx=ctx,
            audit_id=audit_id,
            expected=(AuditStatus.closing, AuditStatus.failed),
        )
        if audit is None:
            return
        now = utc_now_iso()
        current = AuditStatus(str(audit.status))
        if current is AuditStatus.failed:
            _transition(current, AuditStatus.closing)
        _transition(AuditStatus.closing, AuditStatus.completed)

        repo = _audit_repo()
        new_version = int(audit.audit_version) + 1
        states = build_dimension_states(_questions(db, audit.id))
        final_report = report.model_copy(
            update={
                "audit_version": new_version,
                "question_count": int(audit.question_count or 0),
                "dimension_states": states,
            }
        )
        repo.save_report_revision(
            db,
            audit_id=audit.id,
            audit_version=new_version,
            report=final_report.model_dump(mode="json"),
            generated_by=generated_by,
            now_iso=now,
        )
        repo.update_audit(
            db,
            audit,
            now_iso=now,
            status=AuditStatus.completed,
            # 按最终已评估的答题数判定结束原因：正常答满 3 题 = completed，
            # 提前结束 / 答满但评估未落库 = user_ended，不谎报。
            end_reason=end_reason_for_states(states),
            active_question_id=None,
            dimension_states=states,
            report=final_report.model_dump(mode="json"),
            audit_version=new_version,
            pending_continuation=0,
        )

    return _apply


def _source_ids(ctx: Any) -> list[str]:
    """评估修订的来源消息：当前输入（用户回答）优先。"""

    message_id = _current_message_id(ctx)
    return [message_id] if message_id else []




