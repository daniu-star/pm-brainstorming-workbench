"""命令服务的 Loop Studio 命令（回合启动、决策与异步提交）。

原始说明：命令服务：V4 唯一写入入口（PRD FR-01/FR-03/FR-07、§5.3、§7.2）。

职责边界：
* 校验权限、phase、``expected_session_version``、``request_id`` 与输入哈希后，
  在**同一事务**内完成「用户消息 + 序号 + Run 占位 + 会话版本」；
* 维护 IdempotencyRecord（owner + request_id 唯一，同键不同输入 → 409）；
* 同步命令（不调用模型的纯状态变更）在同一事务内直接完成并返回 ``succeeded`` 回执；
* ``apply_outcome`` 是 Worker 唯一的提交入口：结果 + 产品状态 + 消息 + 事件 +
  Run 终结 + 会话版本必须一次提交（PRD §5.3「同事务」不变量）；
* 控制意图（end_audit / cancel_audit）先落库再执行，取消优先于未完成的结束。

本模块是**纯同步**的（不 await、不读网络）；模型调用只发生在 workflows/runner。
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError

from domain import contracts as C
from domain import state_machine as SM
from domain.contracts import (
    Action,
    Assessment,
    AuditStatus,
    BriefField,
    BriefFieldStatus,
    BriefStatus,
    CommandRequest,
    ControlReceipt,
    ControlStatus,
    DecisionStatus,
    EndReason,
    EventType,
    EvidenceKind,
    MessageStage,
    MessageStatus,
    ProductBrief,
    ProductState,
    RoleCode,
    RunEvent,
    RunReceipt,
    RunStatus,
    RunView,
    SenderKind,
    SessionPhase,
    SessionView,
    StartAuditRecovery,
    StepStatus,
    VerificationStatus,
    canonical_json,
    input_hash,
    new_id,
    parse_command,
    utc_now_iso,
)
from core.config import settings
from domain.errors import AppError, ErrorCode
from repositories import audit_repo, loop_repo, run_repo, session_repo
from services import quota_service
from repositories.database import (
    AuditRow,
    ControlIntentRow,
    IdempotencyRow,
    RunRow,
    SessionRow,
)

logger = logging.getLogger(__name__)

#: 不调用模型、可在命令事务内直接完成的动作（PRD FR-01 / 团队约定）。
SYNC_ACTIONS: frozenset[Action] = frozenset(
    {
        Action.confirm_brief,
        Action.skip_clarification,
        Action.revise_brief,
        Action.add_evidence,
        Action.confirm_decision,
        Action.correct_audit_assessment,
    }
)

#: 需要 Worker 执行的异步动作。
ASYNC_ACTIONS: frozenset[Action] = frozenset(
    {
        Action.clarify,
        Action.brainstorm,
        Action.start_audit,
        Action.answer_audit,
        Action.rebuild_legacy,
        Action.start_loop,
        Action.loop_decision,
    }
)

#: run action → TaskKind 映射（Worker 的 dispatch 依据）。
ACTION_TASK_KIND: dict[Action, C.TaskKind] = {
    Action.clarify: C.TaskKind.clarify,
    Action.brainstorm: C.TaskKind.brainstorm,
    Action.start_audit: C.TaskKind.audit_open,
    Action.answer_audit: C.TaskKind.audit_answer,
    Action.rebuild_legacy: C.TaskKind.rebuild_legacy,
    Action.end_audit: C.TaskKind.audit_report,
    Action.cancel_audit: C.TaskKind.audit_report,
    Action.start_loop: C.TaskKind.loop_round,
    Action.loop_decision: C.TaskKind.loop_round,
}


# --------------------------------------------------------------------------- #
# runner 与本模块之间的结果契约（团队接口见 docs/v4-m1-interfaces.md §4.1）
# --------------------------------------------------------------------------- #
from services.command_support import (
    OutgoingMessage,
    RunOutcome,
    session_to_view,
    run_to_view,
    _await_idempotent,
    _claim_idempotency_with_retry,
    _control_receipt,
    _count_messages,
    _ensure_expected_version,
    _ensure_no_active_run,
    _ensure_queue_budget,
    _events_url,
    _lookup_idempotent,
    _rate_limit_ok,
    _receipt,
    _receipt_from_run,
    _replay_record,
    _require_session,
    _session_view,
    _store_idempotent,
    default_budget,
    _set_run_fields,
    _loop_budget,
    _loop_event,
)
import services.command_service as _cs


def _loop_budget(loop, *, decision_note: str = "") -> dict[str, Any]:
    """把闭环参数写进 Run 预算，Worker 重放时无需进程内状态即可恢复。"""

    budget = default_budget()
    budget.update(
        {
            "loop_id": loop.id,
            "loop_round": int(loop.current_round or 1),
            "loop_scope": loop.scope,
            "loop_max_rounds": int(loop.max_rounds or C.LOOP_ROUNDS_DEFAULT),
            "loop_target_score": int(loop.target_score or C.LOOP_TARGET_SCORE_DEFAULT),
            "loop_focus": loop.focus or "",
            "loop_decision_note": (decision_note or "").strip(),
            "loop_stage_output_tokens": C.LOOP_STAGE_OUTPUT_TOKENS,
            "loop_final_output_tokens": C.LOOP_FINAL_OUTPUT_TOKENS,
        }
    )
    return budget


def _loop_event(loop, *, status=None, loop_version=None) -> dict[str, Any]:
    """闭环状态事件。

    ``status`` / ``loop_version`` 允许覆盖：决策类命令在 ``apply`` 钩子里才真正
    ``close_loop``（会再 +1 版本），而事件在 apply 之前写库；若不做覆盖，客户端
    会收到「awaiting_decision + 旧版本」的事件并被自身版本守卫丢弃（P2）。
    """
    return {
        "type": EventType.loop_updated,
        "payload": C.LoopUpdatedPayload(
            loop_id=loop.id,
            status=C.LoopStatus(status if status is not None else loop.status),
            current_round=int(loop.current_round or 1),
            loop_version=int(
                loop_version if loop_version is not None else (loop.loop_version or 1)
            ),
        ).model_dump(mode="json"),
    }


def _start_loop_round_run(
    db,
    *,
    session: SessionRow,
    parsed: C.ParsedCommand,
    owner_email: str,
    loop,
    ordinal: int,
    now_iso: str,
    now_epoch: int,
    note: str = "",
) -> RunReceipt:
    run_budget = _loop_budget(loop, decision_note=note)
    run_budget["loop_round"] = int(ordinal)
    run = run_repo.create_run(
        db,
        session_id=session.id,
        owner_email=owner_email,
        request_id=parsed.request_id,
        action=parsed.action.value,
        input_hash=parsed.input_hash,
        base_session_version=session.session_version,
        base_product_version=session.current_product_version,
        budget=run_budget,
        now_iso=now_iso,
        deadline_at=now_epoch + C.RUN_TIMEOUT_SECONDS,
        queue_deadline_at=now_epoch + C.QUEUE_WAIT_LIMIT_SECONDS,
        loop_id=loop.id,
        run_id=new_id(),
    )
    loop_repo.ensure_round(db, loop_id=loop.id, ordinal=ordinal, run_id=run.id, now_iso=now_iso)
    loop_repo.touch_loop(
        db,
        loop,
        status=C.LoopStatus.running,
        current_round=int(ordinal),
        latest_run_id=run.id,
        loop_version=int(loop.loop_version or 1) + 1,
        now_iso=now_iso,
    )
    session_repo.touch_session(db, session, now_iso=now_iso, active_run_id=run.id)
    session_repo.bump_session_version(db, session)
    logger.info("Loop 轮次已入队 loop=%s round=%s run=%s", loop.id, ordinal, run.id)
    return _receipt(run, session, loop_id=loop.id)


def _submit_loop_start(
    db,
    *,
    session: SessionRow,
    parsed: C.ParsedCommand,
    owner_email: str,
    now_iso: str,
    now_epoch: int,
) -> RunReceipt:
    payload: dict[str, Any] = parsed.payload
    expected = payload.get("expected_product_version")
    if expected is not None and expected != session.current_product_version:
        raise AppError(
            ErrorCode.VERSION_CONFLICT,
            "产品状态版本已变化，请刷新后再启动闭环",
            details={"expected_product_version": expected, "current": session.current_product_version},
        )
    active = loop_repo.active_loop_for_session(db, session.id)
    if active is not None:
        raise AppError(
            ErrorCode.LOOP_ACTIVE,
            "已有进行中的闭环，请先完成或停止它",
            details={"loop_id": active.id, "status": active.status},
        )
    loop = loop_repo.create_loop(
        db,
        session_id=session.id,
        owner_email=owner_email,
        scope=payload.get("scope") or C.LoopScope.mvp,
        max_rounds=int(payload.get("max_rounds") or C.LOOP_ROUNDS_DEFAULT),
        target_score=int(payload.get("target_score") or C.LOOP_TARGET_SCORE_DEFAULT),
        focus=payload.get("focus") or "",
        now_iso=now_iso,
    )
    return _start_loop_round_run(
        db,
        session=session,
        parsed=parsed,
        owner_email=owner_email,
        loop=loop,
        ordinal=1,
        now_iso=now_iso,
        now_epoch=now_epoch,
    )


def _confirm_loop_decisions(
    db,
    *,
    session: SessionRow,
    loop: Any,
    owner_email: str,
    now_iso: str,
) -> ProductState | None:
    """交付收口：把本闭环各轮生成、仍为 proposed 的决策置为 confirmed。

    Loop 决策建议带 ``source_run_id``（轮次 Run）。用户 ship 即代表对闭环产物
    签字交付，若产品状态里的决策仍停在 proposed，画布会继续要求「确认决策」，
    与「已交付」自相矛盾。这里只改本闭环轮次生成的决策，不碰其他来源的决策；
    没有任何可收口决策时返回 ``None``（不 bump 版本）。
    """

    run_ids = {row.run_id for row in loop_repo.list_rounds(db, loop.id) if row.run_id}
    if loop.latest_run_id:
        run_ids.add(loop.latest_run_id)
    if not run_ids:
        return None
    state = session_repo.get_product_state(db, session.id)
    decisions: list[C.DecisionItem] = []
    changed = False
    for item in state.decisions:
        if item.status is C.DecisionStatus.proposed and item.source_run_id in run_ids:
            changed = True
            decisions.append(
                item.model_copy(
                    update={
                        "status": C.DecisionStatus.confirmed,
                        "needs_review": False,
                        "confirmed_by": owner_email,
                        "confirmed_at": now_iso,
                    }
                )
            )
        else:
            decisions.append(item)
    if not changed:
        return None
    return _cs._bump_state(state, decisions=decisions)


def _submit_loop_decision(
    db,
    *,
    session: SessionRow,
    parsed: C.ParsedCommand,
    owner_email: str,
    now_iso: str,
    now_epoch: int,
) -> RunReceipt:
    payload: dict[str, Any] = parsed.payload
    loop = loop_repo.require_loop(db, loop_id=payload["loop_id"], owner_email=owner_email)
    if loop.session_id != session.id:
        raise AppError(ErrorCode.FORBIDDEN, "闭环不属于该会话")
    if C.LoopStatus(loop.status) is not C.LoopStatus.awaiting_decision:
        raise AppError(
            ErrorCode.LOOP_NOT_AWAITING_DECISION,
            "该闭环当前不在决策阶段",
            details={"loop_id": loop.id, "status": loop.status},
        )
    if int(payload["expected_loop_version"]) != int(loop.loop_version):
        raise AppError(
            ErrorCode.LOOP_VERSION_CONFLICT,
            "闭环状态已变化，请刷新后再决策",
            details={"expected_loop_version": payload["expected_loop_version"], "current": int(loop.loop_version)},
        )

    decision = C.LoopDecisionKind(payload["decision"])

    if decision is C.LoopDecisionKind.iterate:
        next_round = int(loop.current_round or 1) + 1
        if next_round > int(loop.max_rounds or C.LOOP_ROUNDS_DEFAULT):
            raise AppError(
                ErrorCode.LOOP_ROUNDS_EXHAUSTED,
                "闭环轮次已用尽，只能交付或停止",
                details={"current_round": int(loop.current_round or 1), "max_rounds": int(loop.max_rounds)},
            )
        note = str(payload.get("note") or "").strip()
        return _start_loop_round_run(
            db,
            session=session,
            parsed=parsed,
            owner_email=owner_email,
            loop=loop,
            ordinal=next_round,
            now_iso=now_iso,
            now_epoch=now_epoch,
            note=note,
        )

    # ship / stop：不调用模型，同一事务收口。
    target_status = C.LoopStatus.shipped if decision is C.LoopDecisionKind.ship else C.LoopStatus.stopped
    note = payload.get("note") or ""
    run = run_repo.create_run(
        db,
        session_id=session.id,
        owner_email=owner_email,
        request_id=parsed.request_id,
        action=parsed.action.value,
        input_hash=parsed.input_hash,
        base_session_version=session.session_version,
        base_product_version=session.current_product_version,
        budget=_loop_budget(loop),
        now_iso=now_iso,
        deadline_at=now_epoch + C.RUN_TIMEOUT_SECONDS,
        queue_deadline_at=now_epoch + C.QUEUE_WAIT_LIMIT_SECONDS,
        loop_id=loop.id,
        run_id=new_id(),
    )
    session_repo.touch_session(db, session, now_iso=now_iso, active_run_id=run.id)

    # ship 时同步收口本闭环生成的决策，避免「已交付」后画布仍显示「确认决策」。
    shipping_state: ProductState | None = None
    if target_status is C.LoopStatus.shipped:
        shipping_state = _confirm_loop_decisions(
            db,
            session=session,
            loop=loop,
            owner_email=owner_email,
            now_iso=now_iso,
        )

    text = "闭环已标记为可交付，产物已归档。" if decision is C.LoopDecisionKind.ship else "闭环已停止，已保留现有产物。"
    messages = [
        OutgoingMessage(
            content=text,
            sender_kind=SenderKind.system,
            role_code=None,
            stage=MessageStage.brainstorm,
        )
    ]

    def _apply(db_) -> None:
        row = loop_repo.get_loop(db_, loop.id)
        if row is None:  # pragma: no cover - 同事务内必然存在
            return
        loop_repo.close_loop(
            db_,
            row,
            status=target_status,
            decision=decision,
            note=note,
            now_iso=now_iso,
        )

    outcome = RunOutcome(
        status=RunStatus.succeeded,
        product_state=shipping_state,
        messages=messages,
        events=[
            _loop_event(
                loop,
                status=target_status,
                loop_version=int(loop.loop_version or 1) + 1,
            )
        ],
        session_phase=None,
        brief_status=None,
        apply=_apply,
    )
    _cs._commit_outcome(db, run=run, session=session, outcome=outcome, now_iso=now_iso, lease_required=False)
    return _receipt(run, session, loop_id=loop.id)


def _submit_async(
    db,
    *,
    session: SessionRow,
    parsed: C.ParsedCommand,
    owner_email: str,
    now_iso: str,
    now_epoch: int,
) -> RunReceipt:
    action = parsed.action
    payload: dict[str, Any] = parsed.payload
    stage = MessageStage.brainstorm if action in (Action.brainstorm, Action.rebuild_legacy) else MessageStage.clarify
    audit_id: str | None = None
    question_id: str | None = None
    base_audit_version: int | None = None
    base_product_version = session.current_product_version

    if action is Action.answer_audit:
        stage = MessageStage.audit
        audit_id = payload["audit_id"]
        question_id = payload["question_id"]
        audit = audit_repo.require_audit(db, audit_id, owner_email=owner_email)
        if audit.session_id != session.id:
            raise AppError(ErrorCode.FORBIDDEN, "审计不属于该会话")
        if AuditStatus(audit.status) in (AuditStatus.completed, AuditStatus.cancelled):
            raise AppError(ErrorCode.AUDIT_CLOSED, "审计已结束，不能再回答")
        if not SM.audit_accepts_answers(AuditStatus(audit.status)):
            raise AppError(ErrorCode.INVALID_REQUEST, "审计当前不接受回答")
        # 延迟收尾窗口（结束意图已登记、评估 Run 仍在途）里审计状态还是 active：
        # 此时再提交新回答会与收尾报告抢同一审计，直接拒绝。
        if audit_repo.pending_end_intent(db, audit.id) is not None:
            raise AppError(ErrorCode.INVALID_REQUEST, "审计正在结束，不能再提交回答")
        question = audit_repo.get_question(db, audit.id, question_id)
        if question is None:
            raise AppError(ErrorCode.NOT_FOUND, "审计问题不存在")
        # 「有回答消息」不等于「答完了」：评估 Run 被取消/失败时，这一题会停在
        # awaiting_answer 且带 answer_message_id。严格拦住会让用户永远无路可走。
        if question.answer_message_id and str(question.assessment) != "awaiting_answer":
            raise AppError(ErrorCode.QUESTION_ALREADY_ANSWERED, "该问题已回答")
        if question.assessment not in (Assessment.awaiting_answer, Assessment.needs_clarification):
            raise AppError(ErrorCode.QUESTION_NOT_ACTIVE, "该问题当前不可回答")
        base_audit_version = audit.audit_version

    elif action is Action.start_audit:
        expected = payload.get("expected_product_version")
        if expected is not None and expected != base_product_version:
            raise AppError(
                ErrorCode.VERSION_CONFLICT,
                "产品状态版本已变化，请刷新后再开始审计",
                details={"expected_product_version": expected, "current": base_product_version},
            )
        audit = audit_repo.create_audit(
            db, session_id=session.id, product_version=base_product_version, now_iso=now_iso
        )
        audit_id = audit.id
        if SM.can_transition_audit(AuditStatus.created, AuditStatus.opening):
            audit_repo.update_audit(db, audit, now_iso=now_iso, status=AuditStatus.opening)
        session_repo.touch_session(
            db,
            session,
            now_iso=now_iso,
            phase=SM.phase_after_audit_start(),
            current_audit_id=audit.id,
        )
        base_product_version = audit.product_version

    elif action is Action.rebuild_legacy:
        expected = payload.get("expected_product_version")
        if expected is not None and expected != base_product_version:
            raise AppError(
                ErrorCode.VERSION_CONFLICT,
                "产品状态版本已变化，请刷新后重试",
                details={"expected_product_version": expected, "current": base_product_version},
            )

    # 1) 用户消息（同一事务内分配序号）
    content = payload.get("content") or payload.get("answer") or ""
    user_message = None
    if content:
        user_message = session_repo.add_message(
            db,
            session,
            sender_kind=SenderKind.human,
            stage=stage,
            content=content,
            status=MessageStatus.completed,
            audit_id=audit_id,
            now_iso=now_iso,
        )
        if question_id and action is Action.answer_audit:
            question = audit_repo.get_question(db, audit_id, question_id)
            if question is not None:
                audit_repo.answer_question(
                    db, question, answer_message_id=user_message.id, now_iso=now_iso
                )
                # A1：用户的回答本身就是一条「用户证言」证据。评估阶段模型只有
                # 在 allowed_evidence 里引用了真实存在的证据 id 才能判 supported；
                # 不落这条证据，六维就永远只有 gap。与回答同事务写入，确保评估
                # Run 读上下文时已经可见；同内容按哈希去重（H1）。
                session_repo.add_evidence(
                    db,
                    session,
                    kind=EvidenceKind.user_statement,
                    title=f"审计第 {int(question.ordinal)} 题回答",
                    excerpt=content,
                    verification_status=VerificationStatus.user_confirmed,
                    created_by=owner_email,
                    now_iso=now_iso,
                )

    # 2) Run 占位 + 会话占位（同一事务）
    run_budget = default_budget()
    if action is Action.brainstorm:
        # FR-04B：用户选择的「全员 / 指定角色 / 智能分配」随 Run 落库，
        # workflow 从 run.budget_json["target"] 读取（不依赖进程内状态，重放安全）。
        target = parsed.payload.get("target") or C.TargetRole.auto.value
        run_budget["target"] = getattr(target, "value", target)
    run = run_repo.create_run(
        db,
        session_id=session.id,
        owner_email=owner_email,
        request_id=parsed.request_id,
        action=action.value,
        input_hash=parsed.input_hash,
        base_session_version=session.session_version,
        base_product_version=base_product_version,
        budget=run_budget,
        now_iso=now_iso,
        deadline_at=now_epoch + C.RUN_TIMEOUT_SECONDS,
        queue_deadline_at=now_epoch + C.QUEUE_WAIT_LIMIT_SECONDS,
        audit_id=audit_id,
        base_audit_version=base_audit_version,
        question_id=question_id,
        run_id=new_id(),
    )
    session_repo.touch_session(db, session, now_iso=now_iso, active_run_id=run.id)
    session_repo.bump_session_version(db, session)

    if audit_id and action is Action.start_audit:
        audit = audit_repo.get_audit(db, audit_id)
        if audit is not None:
            audit_repo.update_audit(db, audit, now_iso=now_iso, audit_version=audit.audit_version)

    logger.info(
        "命令已入队 action=%s session=%s run=%s", action.value, session.id, run.id
    )
    return _receipt(run, session)
