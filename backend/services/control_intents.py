"""命令服务的控制意图（结束/取消审计的意图落库与对账）。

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

from sqlalchemy import func, select, update as sa_update
from sqlalchemy.exc import OperationalError

from domain import contracts as C
from domain import state_machine as SM
from domain.contracts import (
    AUDIT_MIN_ANSWERED_FOR_REPORT,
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

# 取消审计允许从这些非终态迁出（与 state_machine.AUDIT_TRANSITIONS 一致）。
_NON_TERMINAL_AUDIT_STATUSES = (
    AuditStatus.created,
    AuditStatus.opening,
    AuditStatus.active,
    AuditStatus.closing,
    AuditStatus.failed,
)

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


def _submit_control(
    db,
    *,
    session: SessionRow,
    parsed: C.ParsedCommand,
    owner_email: str,
    now_iso: str,
    now_epoch: int,
) -> tuple[ControlIntentRow, AuditRow]:
    action = parsed.action
    audit_id = parsed.payload["audit_id"]
    audit = audit_repo.require_audit(db, audit_id, owner_email=owner_email)
    if audit.session_id != session.id:
        raise AppError(ErrorCode.FORBIDDEN, "审计不属于该会话")
    audit_status = AuditStatus(audit.status)
    if audit_status in (AuditStatus.completed, AuditStatus.cancelled):
        raise AppError(ErrorCode.AUDIT_CLOSED, "审计已结束")

    active_run = run_repo.active_run_for_session(db, session.id)

    if action is Action.cancel_audit:
        pending = audit_repo.pending_end_intent(db, audit.id)
        if pending is not None:
            audit_repo.update_control(
                db,
                pending,
                status=ControlStatus.failed,
                error_code=ErrorCode.CONTROL_SUPERSEDED,
                now_iso=now_iso,
            )
        SM.validate_audit_transition(audit_status, AuditStatus.cancelled)
        control = audit_repo.create_control_intent(
            db,
            session_id=session.id,
            audit_id=audit.id,
            owner_email=owner_email,
            request_id=parsed.request_id,
            action=action.value,
            target_run_id=active_run.id if active_run else None,
            now_iso=now_iso,
        )
        # 条件迁移：若 closing Run 刚把审计写成 completed（并发），不得把
        # completed 覆盖成 cancelled。未命中则抛错回滚本次控制意图。
        cancelled_audit = audit_repo.transition_audit(
            db,
            audit,
            expected=_NON_TERMINAL_AUDIT_STATUSES,
            now_iso=now_iso,
            status=AuditStatus.cancelled,
            end_reason=EndReason.cancelled,
            close_requested=1,
            closing_control_id=control.id,
        )
        if cancelled_audit is None:
            raise AppError(ErrorCode.AUDIT_CLOSED, "审计已结束，无法取消")
        audit = cancelled_audit
        if active_run is not None:
            _request_cancel(db, active_run, now_iso=now_iso, audit=cancel_audit_event(audit))
            audit_repo.update_control(
                db, control, status=ControlStatus.scheduled, now_iso=now_iso
            )
        else:
            audit_repo.update_control(
                db, control, status=ControlStatus.applied, now_iso=now_iso
            )
            session_repo.touch_session(
                db,
                session,
                now_iso=now_iso,
                phase=SM.phase_after_audit_end(EndReason.cancelled),
                active_run_id=None,
            )
        session_repo.touch_session(db, session, now_iso=now_iso, current_control_id=control.id)
        session_repo.bump_session_version(db, session)
        return control, audit

    # end_audit：重复提交复用未完成意图
    existing = audit_repo.pending_end_intent(db, audit.id)
    if existing is not None:
        return existing, audit

    control = audit_repo.create_control_intent(
        db,
        session_id=session.id,
        audit_id=audit.id,
        owner_email=owner_email,
        request_id=parsed.request_id,
        action=action.value,
        target_run_id=active_run.id if active_run else None,
        now_iso=now_iso,
    )
    SM.validate_audit_transition(audit_status, AuditStatus.closing)
    # 结束请求遇到正在跑的「答题评估」Run：不取消它。取消会直接丢掉这一题——
    # 回答消息已经提交、评估尚未落库，提前结束会被记成「少答一题」，
    # 报告也会少一个维度。这里只登记意图并返回；评估 Run 写回后由
    # reconcile_control_intents 补齐 closing 状态并建唯一 closing Run。
    deferred = bool(
        active_run is not None
        and active_run.action == Action.answer_audit.value
        and RunStatus(active_run.status)
        in (RunStatus.queued, RunStatus.running, RunStatus.interrupted)
    )
    if deferred:
        audit_repo.update_control(
            db,
            control,
            status=ControlStatus.scheduled,
            related_run_id=None,
            now_iso=now_iso,
        )
        session_repo.touch_session(
            db, session, now_iso=now_iso, current_control_id=control.id
        )
        session_repo.bump_session_version(db, session)
        return control, audit

    # question_count 记的是「已提出」的题数（含当前未答的一题），不能直接拿来和
    # 「至少答 3 题」比：问过 3 题只答了 2 题时它也是 3。这里按答题记录数「已答」。
    answered_count = _count_answered(audit_repo.questions_for_audit(db, audit.id))
    audit_repo.update_audit(
        db,
        audit,
        now_iso=now_iso,
        status=AuditStatus.closing,
        # 提前结束（已答不足 3 题）要如实记录，否则报告会谎称「正常结束」。
        end_reason=end_reason_for_question_count(answered_count),
        close_requested=1,
        closing_control_id=control.id,
    )
    if active_run is not None:
        _request_cancel(db, active_run, now_iso=now_iso, audit=cancel_audit_event(audit))
        audit_repo.update_control(db, control, status=ControlStatus.scheduled, now_iso=now_iso)
    else:
        closing_run = _create_closing_run(
            db,
            session=session,
            audit=audit,
            control=control,
            owner_email=owner_email,
            now_iso=now_iso,
            now_epoch=now_epoch,
        )
        audit_repo.update_control(
            db,
            control,
            status=ControlStatus.scheduled,
            related_run_id=closing_run.id,
            now_iso=now_iso,
        )
    session_repo.touch_session(
        db, session, now_iso=now_iso, current_control_id=control.id
    )
    session_repo.bump_session_version(db, session)
    return control, audit


def _count_answered(questions: Iterable[Any]) -> int:
    """只数「答案已被评估」的题。

    ``answer_message_id`` 在提交回答时立即写入，而评估由随后的 Run 落库；如果 Run
    被取消/失败，这一题会同时具备「有回答消息」与「评估仍是 awaiting_answer」两个特征。
    把它算成已答，提前结束就会被记成 ``completed``——这正是 3 份历史审计的错因。
    """

    return sum(
        1
        for question in questions
        if getattr(question, "answer_message_id", None)
        and str(getattr(question, "assessment", "")) != Assessment.awaiting_answer.value
    )


def cancel_audit_event(audit: AuditRow) -> dict[str, Any]:
    """取消请求触发的审计事件负载（供 runner / 控制器复用）。"""

    return {"id": audit.id, "audit_id": audit.id, "status": "cancelled"}



def end_reason_for_question_count(question_count: int | None) -> EndReason:
    """结束原因按「已答题目数」判定：不足 3 题算用户主动结束，避免报告谎称正常结束。"""
    count = int(question_count or 0)
    return EndReason.completed if count >= AUDIT_MIN_ANSWERED_FOR_REPORT else EndReason.user_ended

def _request_cancel(db, run: RunRow, *, now_iso: str, audit: dict[str, Any] | None = None) -> None:
    """请求取消 Run：queued/interrupted 立即终结，running 标 cancel_requested 由 Worker 收尾。

    PRD FR-03：状态机允许 queued → cancelled；没有 Worker 会再领取的排队任务
    必须当场终结，否则会留下永远不结束的占位（AC-30）。
    """

    from sqlalchemy import update as sa_update

    status = RunStatus(run.status)
    if status in (RunStatus.queued, RunStatus.interrupted):
        _set_run_fields(
            db, run, status=RunStatus.cancelled.value, finished_at=now_iso, lease_owner=None
        )
        run_repo.append_event(
            db,
            session_id=run.session_id,
            run_id=run.id,
            type=EventType.run_cancelled.value,
            payload={"status": RunStatus.cancelled.value, "reason": "control_cancelled", "audit": audit or {}},
            now_iso=now_iso,
        )
        session = session_repo.get_session(db, run.session_id)
        if session is not None:
            if session.active_run_id == run.id:
                session_repo.touch_session(db, session, now_iso=now_iso, active_run_id=None)
            session_repo.bump_session_version(db, session)
        return

    db.execute(
        sa_update(RunRow)
        .where(RunRow.id == run.id, RunRow.status.in_(["running", "cancel_requested"]))
        .values(status=RunStatus.cancel_requested.value)
    )
    db.refresh(run)
    run_repo.append_event(
        db,
        session_id=run.session_id,
        run_id=run.id,
        type=EventType.audit_updated.value,
        payload={"audit": audit or {}, "control": "cancel_requested"},
        now_iso=now_iso,
    )


def _claim_control_for_closing(
    db, control: ControlIntentRow, *, run_id: str, now_iso: str
) -> bool:
    """原子认领「为该控制意图建 closing Run」的资格。

    多 Worker 并发对账时，两个事务可能同时读到「无在途 Run」并各建一个 closing
    Run。先把 ``related_run_id`` 写成预分配的 Run id（条件：仍为 accepted/scheduled
    且未关联 Run），只有命中的 Worker 才继续建 Run；其余 Worker 的 UPDATE 命中 0 行，
    直接跳过。SQLite 单写者与 Postgres 行锁下该条件更新都能保证互斥。
    """

    result = db.execute(
        sa_update(ControlIntentRow)
        .where(
            ControlIntentRow.id == control.id,
            ControlIntentRow.status.in_(
                [ControlStatus.accepted.value, ControlStatus.scheduled.value]
            ),
            ControlIntentRow.related_run_id.is_(None),
        )
        .values(related_run_id=run_id, updated_at=now_iso)
    )
    return result.rowcount == 1


def _create_closing_run(
    db,
    *,
    session: SessionRow,
    audit: AuditRow,
    control: ControlIntentRow,
    owner_email: str,
    now_iso: str,
    now_epoch: int,
    run_id: str | None = None,
) -> RunRow:
    """为结束控制意图建唯一 closing Run。

    ``request_id`` 用确定性的 ``control:{control.id}``（不再拼随机后缀）：
    同一控制意图只应有一个 closing Run，重试/并发都不该产生第二个。
    """

    run = run_repo.create_run(
        db,
        session_id=session.id,
        owner_email=owner_email,
        request_id=f"control:{control.id}",
        action=Action.end_audit.value,
        input_hash=input_hash(Action.end_audit.value, f"audit:{audit.id}", {}, audit.product_version),
        base_session_version=session.session_version,
        base_product_version=audit.product_version,
        budget=default_budget(output_tokens=C.MAX_SYNTHESIS_OUTPUT_TOKENS),
        now_iso=now_iso,
        deadline_at=now_epoch + C.RUN_TIMEOUT_SECONDS,
        queue_deadline_at=now_epoch + C.QUEUE_WAIT_LIMIT_SECONDS,
        audit_id=audit.id,
        base_audit_version=audit.audit_version,
        run_id=run_id or new_id(),
    )
    session_repo.touch_session(db, session, now_iso=now_iso, active_run_id=run.id)
    return run


def reconcile_control_intents(db, *, now_iso: str | None = None, now_epoch: int | None = None) -> list[str]:
    """扫描器：旧 Run 终结后建唯一 closing Run / 完成取消（PRD FR-07）。

    由 Worker 每轮调用；返回本轮处理的 control_id 列表。
    """

    now_iso = now_iso or utc_now_iso()
    now_epoch = int(now_epoch if now_epoch is not None else time.time())
    touched: list[str] = []
    controls = db.execute(
        select(ControlIntentRow).where(
            ControlIntentRow.status.in_(
                [ControlStatus.accepted.value, ControlStatus.scheduled.value]
            )
        )
    ).scalars().all()
    for control in controls:
        audit = audit_repo.get_audit(db, control.audit_id)
        if audit is None:
            audit_repo.update_control(
                db, control, status=ControlStatus.failed, error_code=ErrorCode.NOT_FOUND, now_iso=now_iso
            )
            touched.append(control.id)
            continue
        session = session_repo.get_session(db, control.session_id)
        if session is None:
            continue
        active = run_repo.active_run_for_session(db, session.id)
        if active is not None:
            continue

        if control.action == Action.cancel_audit.value:
            current = AuditStatus(audit.status)
            if current not in (AuditStatus.cancelled, AuditStatus.completed):
                changed = audit_repo.transition_audit(
                    db,
                    audit,
                    expected=_NON_TERMINAL_AUDIT_STATUSES,
                    now_iso=now_iso,
                    status=AuditStatus.cancelled,
                    end_reason=EndReason.cancelled,
                )
                if changed is None:
                    # 并发终结：closing Run 刚把审计写成 completed。取消不能覆盖
                    # completed，按实际终态收口（会话阶段保持 completed 对应值）。
                    refreshed = audit_repo.get_audit(db, audit.id)
                    if refreshed is not None:
                        audit = refreshed
                else:
                    audit = changed
            audit_repo.update_control(db, control, status=ControlStatus.applied, now_iso=now_iso)
            final_status = AuditStatus(audit.status)
            touch_kwargs: dict[str, Any] = {"now_iso": now_iso, "active_run_id": None}
            if final_status is AuditStatus.completed:
                touch_kwargs["phase"] = SM.phase_after_audit_end(EndReason.completed)
            elif final_status is AuditStatus.cancelled:
                touch_kwargs["phase"] = SM.phase_after_audit_end(EndReason.cancelled)
            session_repo.touch_session(db, session, **touch_kwargs)
            touched.append(control.id)
            continue

        # end_audit：若已有 closing run 在跑或已终态则跳过
        if control.related_run_id:
            related = run_repo.get_run(db, control.related_run_id)
            if related is not None and not SM.is_terminal_run(RunStatus(related.status)):
                continue
            if related is not None and RunStatus(related.status) in (
                RunStatus.failed,
                RunStatus.cancelled,
            ):
                audit_repo.update_control(
                    db,
                    control,
                    status=ControlStatus.failed,
                    error_code=related.error_code or ErrorCode.INTERNAL,
                    now_iso=now_iso,
                )
                touched.append(control.id)
                continue
            if related is not None:
                # closing Run 已成功终结：审计也 completed 时把控制意图收口为
                # applied，否则它会永远停在 scheduled，被 pending_end_intent
                # 当成「结束请求还在处理」。
                if AuditStatus(audit.status) is AuditStatus.completed:
                    audit_repo.update_control(
                        db, control, status=ControlStatus.applied, now_iso=now_iso
                    )
                    touched.append(control.id)
                continue
        # 延迟收尾路径：结束请求登记后，等待中的答题 Run 已经结束（前面的
        # active 检查保证了「当前没有在途 Run」）。审计此时可能仍是 active，
        # 由下面的补推进分支置 closing 并建 closing Run。
        current_status = AuditStatus(audit.status)
        if current_status is AuditStatus.completed:
            audit_repo.update_control(
                db, control, status=ControlStatus.applied, now_iso=now_iso
            )
            touched.append(control.id)
            continue
        if current_status in (AuditStatus.failed, AuditStatus.cancelled):
            audit_repo.update_control(
                db,
                control,
                status=ControlStatus.failed,
                error_code=ErrorCode.AUDIT_CLOSED,
                now_iso=now_iso,
            )
            touched.append(control.id)
            continue
        # 控制意图可能先于「审计置 closing」落库（命令层崩溃/扫描器补跑）：这里补一次
        # 状态推进，否则 closing Run 会在 audit 仍 active 时被 Worker 领走，
        # 审计状态机与报告生成都缺少前置条件（AC-36）。
        if C.AuditStatus(audit.status) in (
            C.AuditStatus.created,
            C.AuditStatus.opening,
            C.AuditStatus.active,
        ):
            # 补推进这条路径原来硬写 completed：提前结束也会被记成正常结束（谎报）。
            answered_count = _count_answered(audit_repo.questions_for_audit(db, audit.id))
            audit = audit_repo.update_audit(
                db,
                audit,
                now_iso=now_iso,
                status=C.AuditStatus.closing,
                end_reason=end_reason_for_question_count(answered_count),
                close_requested=1,
                closing_control_id=control.id,
            )
        closing_run_id = new_id()
        if not _claim_control_for_closing(
            db, control, run_id=closing_run_id, now_iso=now_iso
        ):
            # 另一个 Worker 已认领（或控制意图刚被收口）：本轮跳过，避免重复建
            # closing Run；重复 Run 会各自生成一份报告并互相撞版本。
            continue
        closing = _create_closing_run(
            db,
            session=session,
            audit=audit,
            control=control,
            owner_email=control.owner_email,
            now_iso=now_iso,
            now_epoch=now_epoch,
            run_id=closing_run_id,
        )
        audit_repo.update_control(
            db,
            control,
            status=ControlStatus.scheduled,
            related_run_id=closing.id,
            now_iso=now_iso,
        )
        touched.append(control.id)
    return touched
