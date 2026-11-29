"""命令服务的 Loop 收口与取消/重试入口。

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


def _settle_loop_for_run(db, *, run: RunRow, now_iso: str, note: str) -> bool:
    """把「本 Run 正在执行的那一轮」收口为 failed 并关闭闭环。

    只终结本轮：``loop.latest_run_id`` 必须指向该 Run，避免污染已经推进到下一轮的闭环。
    闭环置 failed 后 ``active_loop_for_session`` 不再命中，前端 ``finished`` 分支才会出现
    「开启新闭环」。

    三条 Run 终结路径（用户中止、提交失败兜底、排队超时）都必须经过这里，否则闭环会永久
    停在 running：``start_loop`` 撞 LOOP_ACTIVE、``loop_decision`` 撞 LOOP_NOT_AWAITING_DECISION。
    """

    loop_id = getattr(run, "loop_id", None)
    if not loop_id:
        return False
    loop = loop_repo.get_loop(db, loop_id)
    if loop is None:  # pragma: no cover - 外键保证
        return False
    if C.LoopStatus(loop.status) is not C.LoopStatus.running:
        return False
    if loop.latest_run_id != run.id:
        return False

    round_row = loop_repo.get_round(db, loop_id=loop.id, ordinal=int(loop.current_round or 1))
    if round_row is not None and C.LoopRoundStatus(round_row.status) is C.LoopRoundStatus.running:
        loop_repo.update_round(
            db,
            round_row,
            status=C.LoopRoundStatus.failed,
            finished_at=now_iso,
        )
    loop_repo.close_loop(
        db,
        loop,
        status=C.LoopStatus.failed,
        note=note,
        now_iso=now_iso,
    )
    event = _loop_event(loop)
    run_repo.append_event(
        db,
        session_id=run.session_id,
        run_id=run.id,
        type=event["type"],
        payload=event["payload"],
        now_iso=now_iso,
    )
    return True


def _abort_loop_for_run(db, *, run: RunRow, now_iso: str) -> bool:
    """用户中止本轮时同步收口闭环（AUD-01）。"""

    return _settle_loop_for_run(db, run=run, now_iso=now_iso, note="本轮已被用户中止")


def settle_loop_for_run_failure(db, *, run_id: str, now_iso: str, note: str | None = None) -> bool:
    """兜底终结路径的闭环收口（提交失败 / 排队超时）。

    ``workflows.runner._force_terminal`` 与 ``run_repo._settle_expired_run`` 无法走
    ``_commit_outcome``，必须显式调用本函数，否则闭环会停在 running。
    """

    run = run_repo.get_run(db, run_id)
    if run is None:
        return False
    return _settle_loop_for_run(
        db,
        run=run,
        now_iso=now_iso,
        note=note or "任务提交失败，闭环已终止",
    )


def cancel_run(db, *, owner_email: str, run_id: str, now_iso: str | None = None) -> RunView:
    """取消 Run：queued 立即终结；running 置 cancel_requested 由 Worker 收尾。

    对 Loop Studio 的轮次 Run，取消同时收口闭环（``status=failed`` +
    ``closed_at``），否则闭环会永久停在 running，用户既不能决策也不能开新闭环。
    """

    now_iso = now_iso or utc_now_iso()
    run = run_repo.require_run(db, run_id, owner_email=owner_email)
    status = RunStatus(run.status)
    if SM.is_terminal_run(status):
        # 幂等修复：历史上取消已终结但 loop 仍 running 的死锁，再点一次即可复位。
        if status is RunStatus.cancelled and _abort_loop_for_run(db, run=run, now_iso=now_iso):
            session = session_repo.get_session(db, run.session_id, include_deleted=True)
            if session is not None:
                session_repo.bump_session_version(db, session)
        return run_to_view(run)

    session = session_repo.get_session(db, run.session_id)
    if session is None:  # pragma: no cover - 外键保证
        raise AppError(ErrorCode.NOT_FOUND, "会话不存在")

    if status in (RunStatus.queued, RunStatus.interrupted):
        _set_run_fields(db, run, status=RunStatus.cancelled.value, finished_at=now_iso, lease_owner=None)
        _abort_loop_for_run(db, run=run, now_iso=now_iso)
        run_repo.append_event(
            db,
            session_id=session.id,
            run_id=run.id,
            type=EventType.run_cancelled.value,
            payload={"status": RunStatus.cancelled.value, "reason": "user_cancelled"},
            now_iso=now_iso,
        )
        if session.active_run_id == run.id:
            session_repo.touch_session(db, session, now_iso=now_iso, active_run_id=None)
        session_repo.bump_session_version(db, session)
        return run_to_view(run)

    # running / cancel_requested：交给 Worker 在下一个安全点终结
    if status is not RunStatus.cancel_requested:
        _set_run_fields(db, run, status=RunStatus.cancel_requested.value)
    aborted = _abort_loop_for_run(db, run=run, now_iso=now_iso)
    if status is not RunStatus.cancel_requested:
        run_repo.append_event(
            db,
            session_id=session.id,
            run_id=run.id,
            type=EventType.run_cancelled.value,
            payload={"status": RunStatus.cancel_requested.value, "reason": "cancel_requested"},
            now_iso=now_iso,
        )
    if aborted:
        session_repo.bump_session_version(db, session)
    return run_to_view(run)


def retry_run(
    db,
    *,
    owner_email: str,
    run_id: str,
    request_id: str,
    now_iso: str | None = None,
    now_epoch: int | None = None,
) -> RunReceipt:
    """失败步骤重试：建子 Run（PRD FR-03「retry_failed」）。"""

    now_iso = now_iso or utc_now_iso()
    now_epoch = int(now_epoch if now_epoch is not None else time.time())
    original = run_repo.require_run(db, run_id, owner_email=owner_email)

    existing = run_repo.get_idempotency(db, owner_email, request_id)
    if existing is not None:
        body = json.loads(existing.response_json or "{}").get("body") or {}
        try:
            return RunReceipt.model_validate(body).model_copy(update={"reused": True})
        except (AttributeError, TypeError, ValueError):  # pragma: no cover
            # 旧版本写入的回执可能缺字段（契约升级），退回「重新执行一次」是
            # 可接受的降级，但要能查到这条记录，否则会误判成幂等表被破坏。
            logger.warning(
                "event=cancel_run.receipt_parse_failed run=%s request_id=%s",
                run_id,
                request_id,
                exc_info=True,
            )

    status = RunStatus(original.status)
    if status not in (RunStatus.failed, RunStatus.partial_succeeded):
        raise AppError(
            ErrorCode.INVALID_REQUEST,
            "只有失败或部分成功的任务可以重试",
            details={"run_id": run_id, "status": status.value},
        )

    session = session_repo.require_session(db, original.session_id, owner_email=owner_email)
    active = run_repo.active_run_for_session(db, session.id)
    if active is not None:
        raise AppError(
            ErrorCode.SESSION_BUSY,
            "当前会话有正在执行的任务",
            details={"active_run_id": active.id},
        )

    if original.audit_id:
        audit = audit_repo.get_audit(db, original.audit_id)
        if audit is None or AuditStatus(audit.status) in (AuditStatus.cancelled, AuditStatus.completed):
            raise AppError(ErrorCode.RETRY_AUDIT_CONTEXT_CHANGED, "审计已结束，不能重试该步骤")
        if original.base_audit_version is not None and audit.audit_version != original.base_audit_version:
            raise AppError(ErrorCode.RETRY_AUDIT_CONTEXT_CHANGED, "审计上下文已变化，不能重试该步骤")
        # AC-41：开场失败后用户可能在同一产品版本上开了新的审计实例。旧 Run 属于旧审计，
        # 重试它等于复活旧实例（并可能覆盖新审计），所以必须按上下文变化拒绝。
        current_audit_id = getattr(session, "current_audit_id", None)
        if current_audit_id and current_audit_id != original.audit_id:
            raise AppError(
                ErrorCode.RETRY_AUDIT_CONTEXT_CHANGED,
                "会话已开启新的审计实例，不能重试旧审计的步骤",
                details={
                    "audit_id": original.audit_id,
                    "current_audit_id": current_audit_id,
                },
            )
    if original.base_product_version != session.current_product_version:
        # 部分成功的 Run 已经把「成功角色」的产物提交进当前版本：它的
        # result_product_version 就是当前版本时，允许在最新版本上重试 —— 只重调
        # 失败角色、成功角色从父 Run 步骤复用，随后的归并会按 claim 文本去重（AC-14）。
        retry_partial = (
            RunStatus(original.status) is RunStatus.partial_succeeded
            and original.result_product_version is not None
            and int(original.result_product_version) == int(session.current_product_version)
        )
        if not retry_partial:
            raise AppError(
                ErrorCode.RETRY_CONTEXT_CHANGED,
                "产品状态已变化，不能重试该步骤",
                details={
                    "base_product_version": original.base_product_version,
                    "current_product_version": session.current_product_version,
                },
            )

    # 闭环轮次 Run 的重试必须回到闭环里：子 Run 继承 loop_id，并把被重试的这一轮
    # 重新置为 running（排队超时/执行失败都会把 loop 收口为 failed）。否则子 Run
    # 在闭环之外执行，取消它也不会收口闭环（run.loop_id=None → _abort_loop_for_run 失效）。
    loop = None
    loop_id = getattr(original, "loop_id", None)
    if loop_id:
        loop = loop_repo.get_loop(db, loop_id)
        if loop is None:  # pragma: no cover - 外键保证
            raise AppError(
                ErrorCode.NOT_FOUND,
                "闭环不存在，不能重试该轮次",
                details={"loop_id": loop_id},
            )
        if loop.latest_run_id != original.id:
            raise AppError(
                ErrorCode.INVALID_REQUEST,
                "该轮次已被后续轮次取代，不能重试",
                details={"loop_id": loop.id, "latest_run_id": loop.latest_run_id},
            )
        if C.LoopStatus(loop.status) not in (C.LoopStatus.running, C.LoopStatus.failed):
            raise AppError(
                ErrorCode.INVALID_REQUEST,
                "闭环已结束，不能重试该轮次",
                details={"loop_id": loop.id, "status": loop.status},
            )
        other = loop_repo.active_loop_for_session(db, session.id)
        if other is not None and other.id != loop.id:
            raise AppError(
                ErrorCode.SESSION_BUSY,
                "当前会话有正在进行中的闭环",
                details={"loop_id": other.id},
            )

    parsed_input_hash = input_hash(
        original.action, f"session:{session.id}", {"retry_of": original.id}, session.session_version
    )
    # 子 Run 只调度父 Run 里失败/未完成的步骤；已成功的步骤由 runner 从父 Run
    # 的 step.output_json 复用（brainstorm 的角色产物随 step 落库）。
    failed_steps = [
        str(step.logical_key)
        for step in run_repo.list_steps(db, original.id)
        if StepStatus(step.status) is not StepStatus.succeeded
    ]
    child_id = new_id()
    child = run_repo.create_run(
        db,
        session_id=session.id,
        owner_email=owner_email,
        request_id=request_id,
        action=original.action,
        input_hash=parsed_input_hash,
        base_session_version=session.session_version,
        base_product_version=session.current_product_version,
        budget=json.loads(original.budget_json or "{}") if original.budget_json else default_budget(),
        now_iso=now_iso,
        deadline_at=now_epoch + C.RUN_TIMEOUT_SECONDS,
        queue_deadline_at=now_epoch + C.QUEUE_WAIT_LIMIT_SECONDS,
        parent_run_id=original.id,
        failed_steps=failed_steps,
        audit_id=original.audit_id,
        base_audit_version=original.base_audit_version,
        # 审计回答步骤的重试必须绑定同一个问题：Run 行是工作流的兜底数据源
        # （workflows/audit.py::_answer 在 ctx 缺 question_id 时读 Run 行），
        # 不继承会让重试以 INVALID_REQUEST「缺少 question_id」直接失败。
        question_id=getattr(original, "question_id", None),
        loop_id=loop.id if loop is not None else None,
        run_id=child_id,
    )
    if loop is not None:
        loop = loop_repo.touch_loop(
            db,
            loop,
            status=C.LoopStatus.running,
            current_round=int(loop.current_round or 1),
            latest_run_id=child.id,
            closed_at=None,
            loop_version=int(loop.loop_version or 1) + 1,
            now_iso=now_iso,
        )
        round_row = loop_repo.get_round(db, loop_id=loop.id, ordinal=int(loop.current_round or 1))
        if round_row is not None:
            loop_repo.update_round(
                db,
                round_row,
                status=C.LoopRoundStatus.running,
                run_id=child.id,
                finished_at=None,
            )
        run_repo.append_event(
            db,
            session_id=session.id,
            run_id=child.id,
            type=EventType.loop_updated,
            payload=_loop_event(loop)["payload"],
            now_iso=now_iso,
        )
    session_repo.touch_session(db, session, now_iso=now_iso, active_run_id=child.id)
    session_repo.bump_session_version(db, session)
    receipt = _receipt(child, session)
    run_repo.save_idempotency(
        db,
        owner_email=owner_email,
        request_id=request_id,
        action=child.action,
        resource_scope=f"session:{session.id}",
        input_hash=parsed_input_hash,
        response_status=202,
        response={"kind": "run", "body": receipt.model_dump(mode="json")},
        related_run_id=child.id,
        related_control_id=None,
        now_iso=now_iso,
    )
    return receipt
