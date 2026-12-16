"""命令服务的结果提交与状态推进（从 services/command_service.py 抽出）。

``apply_outcome`` 是 Worker 唯一的提交入口：结果 + 产品状态 + 消息 + 事件 +
Run 终结 + 会话版本必须一次提交（PRD §5.3「同事务」不变量）。
``_commit_outcome`` 承担具体写入，``_walk_run_status`` / ``_set_run_fields``
负责 Run 状态推进，``_enqueue_follow_up`` 在同一事务内排入后续任务。

原模块 ``services.command_service`` 仍再导出这些名字，历史导入路径不变。
"""
from __future__ import annotations

import logging
import time

from typing import Any
from domain import contracts as C, state_machine as SM
from domain.contracts import (
    EventType,
    RunStatus,
    canonical_json,
    input_hash,
    new_id,
    utc_now_iso,
)
from domain.errors import AppError, ErrorCode
from repositories import run_repo, session_repo
from repositories.database import RunRow, SessionRow
from services.command_support import RunOutcome, default_budget
from services.command_cancel import _abort_loop_for_run

logger = logging.getLogger(__name__)


def _set_run_fields(
    db,
    run: RunRow,
    *,
    lease: tuple[str, int] | None = None,
    **values: Any,
) -> None:
    """更新 runs 行（命令服务内部使用）。

    ``lease=(worker_id, lease_epoch)`` 时改成**条件更新**：只有仍持有该租约的
    Worker 才能写终结态（``UPDATE ... WHERE id=? AND lease_owner=? AND
    lease_epoch=?``）。E2：此前是「读内存 ORM 再写」，租约在读到写之间被接管时
    旧 Worker 仍会提交结果；条件更新用 rowcount 把这类迟到提交挡在事务内回滚。
    """

    from sqlalchemy import update as sa_update

    if values:
        stmt = sa_update(RunRow).where(RunRow.id == run.id)
        if lease is not None:
            owner, epoch = lease
            stmt = stmt.where(RunRow.lease_owner == owner, RunRow.lease_epoch == epoch)
        result = db.execute(stmt.values(**values))
        if lease is not None and int(result.rowcount or 0) != 1:
            raise AppError(
                ErrorCode.LEASE_LOST,
                "执行租约已失效，结果不再提交",
                details={
                    "run_id": run.id,
                    "worker_id": lease[0],
                    "expected_epoch": lease[1],
                },
            )
    db.refresh(run)


def _walk_run_status(
    db,
    run: RunRow,
    target: RunStatus,
    *,
    now_iso: str,
    lease: tuple[str, int] | None = None,
) -> None:
    """把 Run 从任意非终结态推到 target，途经合法中间态（queued→running→…）。"""

    current = RunStatus(run.status)
    if current is target:
        return
    if current is RunStatus.queued:
        SM.validate_run_transition(current, RunStatus.running)
        _set_run_fields(
            db,
            run,
            lease=lease,
            status=RunStatus.running.value,
            started_at=run.started_at or now_iso,
        )
        current = RunStatus.running
    if current is not target:
        SM.validate_run_transition(current, target)
        _set_run_fields(db, run, lease=lease, status=target.value, finished_at=now_iso)


def _enqueue_follow_up(
    db,
    *,
    session: SessionRow,
    parent: RunRow,
    task_kind: Any,
    now_iso: str,
    now_epoch: int | None = None,
) -> RunRow:
    """在同一事务内排入后续任务（如 brainstorm → synthesis）。

    复用 ``retry_run`` 的子 Run 语义：``parent_run_id`` 指向触发它的 Run，基础版本
    取当前已提交的产品版本，因此重放/迟到结果不会串版本；子 Run 重新占住
    ``active_run_id``，前端订阅它即可看到主持人归并结果。
    """

    now_epoch = int(now_epoch if now_epoch is not None else time.time())
    action = C.TaskKind(task_kind).value
    scope = f"session:{session.id}"
    child = run_repo.create_run(
        db,
        session_id=session.id,
        owner_email=session.owner_email,
        request_id=C.new_request_id(),
        action=action,
        input_hash=input_hash(action, scope, {"follow_up_of": parent.id}, None),
        base_session_version=session.session_version,
        base_product_version=session.current_product_version,
        budget=default_budget(),
        now_iso=now_iso,
        deadline_at=now_epoch + C.RUN_TIMEOUT_SECONDS,
        queue_deadline_at=now_epoch + C.QUEUE_WAIT_LIMIT_SECONDS,
        parent_run_id=parent.id,
        run_id=new_id(),
    )
    session_repo.touch_session(db, session, now_iso=now_iso, active_run_id=child.id)
    logger.info("已排入后续任务：parent=%s action=%s run=%s", parent.id, action, child.id)
    return child


def _commit_outcome(
    db,
    *,
    run: RunRow,
    session: SessionRow,
    outcome: RunOutcome,
    now_iso: str,
    worker_id: str | None = None,
    lease_epoch: int | None = None,
    lease_required: bool = True,
) -> None:
    """一次事务提交：产品状态 + 消息 + 事件 + Run 终结 + 会话版本（PRD §5.3）。

    调用方负责事务边界（``session_scope``）。失败时整笔回滚，不得留下半成品。

    ``lease_required``：同步命令在同一事务内直接完成，没有 Worker 租约，
    因此显式跳过租约校验；异步 Run 必须由持有租约的 Worker 提交。
    """

    if lease_required and worker_id is not None:
        lease = (worker_id, int(lease_epoch or 0))
        if run.lease_owner != worker_id or int(run.lease_epoch or 0) != lease[1]:
            raise AppError(
                ErrorCode.LEASE_LOST,
                "执行租约已失效，结果不再提交",
                details={"run_id": run.id, "worker_id": worker_id},
            )
    else:
        lease = None

    target = RunStatus(outcome.status)
    if SM.terminal_event_for(target) is None:
        raise AppError(
            ErrorCode.INVALID_REQUEST,
            f"提交结果的状态必须是终结态，收到 {target.value}",
            details={"run_id": run.id},
        )

    # 取消请求优先：一旦 cancel_requested，任何成功结果都按 cancelled 终结。
    if RunStatus(run.status) is RunStatus.cancel_requested and target is not RunStatus.cancelled:
        target = RunStatus.cancelled
        outcome = RunOutcome(status=target, error_code=outcome.error_code, warnings=outcome.warnings)

    result_product_version = run.base_product_version or 1
    state_applied = False

    # 1) 产品状态（只增不改）
    if outcome.product_state is not None:
        state = outcome.product_state
        if state.session_id != session.id:
            raise AppError(ErrorCode.INVALID_REQUEST, "产品状态与会话不匹配")
        current = session.current_product_version
        if state.version != current + 1:
            raise AppError(
                ErrorCode.INVALID_REQUEST,
                "产品状态版本必须严格递增 1",
                details={"current_product_version": current, "got": state.version},
            )
        session_repo.save_product_state(db, session, state, now_iso=now_iso)
        result_product_version = state.version
        state_applied = True
        if not any(str(e.get("type")) == EventType.product_state_updated.value for e in outcome.events):
            outcome.events.append(
                {
                    "type": EventType.product_state_updated.value,
                    "payload": {"product_version": state.version},
                }
            )

    # 2) 消息（与结果同事务）
    for message in outcome.messages:
        session_repo.add_message(
            db,
            session,
            sender_kind=message.sender_kind,
            stage=message.stage,
            content=message.content,
            status=message.status,
            role_code=message.role_code,
            run_id=run.id,
            audit_id=message.audit_id,
            message_id=message.message_id,
            now_iso=now_iso,
        )

    # 3) 中间事件（顺序即 event_seq）
    for event in outcome.events:
        event_type = event.get("type")
        if not event_type:
            continue
        run_repo.append_event(
            db,
            session_id=session.id,
            run_id=run.id,
            type=str(event_type),
            payload=event.get("payload") or {},
            now_iso=now_iso,
        )

    # 4) Run 终结 + 恰好一个终结事件
    _walk_run_status(db, run, target, now_iso=now_iso, lease=lease)
    terminal_payload: dict[str, Any] = {"status": target.value}
    if outcome.error_code:
        terminal_payload["error_code"] = outcome.error_code
    if outcome.error_message:
        terminal_payload["message"] = outcome.error_message
    if outcome.result_product_version or result_product_version:
        terminal_payload["product_version"] = result_product_version
    # 取消请求可能在 cancel_run 时已写入 run_cancelled（让 SSE 立即收尾），
    # 这里不再重复追加，保持「每个 Run 恰好一个终结事件」。
    terminal_type = SM.terminal_event_for(target).value
    if not any(event.type == terminal_type for event in run_repo.events_after(db, run.id)):
        run_repo.append_event(
            db,
            session_id=session.id,
            run_id=run.id,
            type=terminal_type,
            payload=terminal_payload,
            now_iso=now_iso,
        )

    _set_run_fields(
        db,
        run,
        lease=lease,
        result_product_version=result_product_version,
        error_code=outcome.error_code,
        error_message=outcome.error_message,
        warnings_json=canonical_json(outcome.warnings or []),
        usage_json=canonical_json(outcome.usage or {}),
        lease_owner=None,
        lease_expires_at=None,
    )

    # 5) 会话：释放占位 + 版本推进 + 阶段/简报状态
    #
    # ``session.brief_status`` 只是 ProductState 简报状态的镜像：workflow 不必
    # 关心它（传 None），这里一律从已提交的 product_state 推导，保证两者永不
    # 漂移；只有同步命令（revise/skip/confirm）才显式给出 brief_status。
    effective_brief_status = outcome.brief_status
    if effective_brief_status is None and outcome.product_state is not None:
        effective_brief_status = outcome.product_state.brief.status

    updates: dict[str, Any] = {}
    released_active = session.active_run_id == run.id
    if released_active:
        updates["active_run_id"] = None
    if outcome.session_phase is not None:
        updates["phase"] = outcome.session_phase.value
    if effective_brief_status is not None:
        updates["brief_status"] = effective_brief_status.value
    session_repo.touch_session(db, session, now_iso=now_iso, **updates)
    # 会话版本是并发写校验的锚点：任何可见变更（状态/消息/阶段/占位释放）都要推进。
    if (
        outcome.session_version_bump
        or state_applied
        or bool(outcome.messages)
        or outcome.session_phase is not None
        or effective_brief_status is not None
        or released_active
    ):
        session_repo.bump_session_version(db, session)

    # 6) 额外写入钩子（审计问题/评估等，同事务）
    if outcome.apply is not None:
        outcome.apply(db)
    elif SM.is_terminal_run(target):
        # 兜底：本轮 Run 终结为 failed/cancelled 却没有 apply（deadline、内部异常、
        # 提交失败等），仍需收口闭环，否则用户会看到永久 running（AUD-01）。
        _abort_loop_for_run(db, run=run, now_iso=now_iso)

    # 7) 成功结果的后续任务（FR-04D：brainstorm → synthesis），同一事务建子 Run。
    #    取消/失败不排后续；子 Run 继承本次已提交的产品版本并占住 active_run_id。
    if outcome.follow_up is not None and target in (
        RunStatus.succeeded,
        RunStatus.partial_succeeded,
    ):
        _enqueue_follow_up(
            db,
            session=session,
            parent=run,
            task_kind=outcome.follow_up,
            now_iso=now_iso,
        )


def apply_outcome(
    db,
    *,
    run_id: str,
    worker_id: str,
    lease_epoch: int,
    outcome: RunOutcome,
    now_iso: str | None = None,
) -> None:
    """Worker 提交入口（PRD FR-03）。校验租约后一次事务写入全部结果。"""

    now_iso = now_iso or utc_now_iso()
    run = run_repo.get_run(db, run_id)
    if run is None:
        raise AppError(ErrorCode.NOT_FOUND, "任务不存在", details={"run_id": run_id})
    if SM.is_terminal_run(RunStatus(run.status)):
        logger.warning("忽略迟到结果：run=%s 已终结（%s）", run_id, run.status)
        return
    session = session_repo.get_session(db, run.session_id)
    if session is None or session.deleted_at:
        raise AppError(ErrorCode.NOT_FOUND, "会话不存在或已删除", details={"run_id": run_id})
    _commit_outcome(
        db,
        run=run,
        session=session,
        outcome=outcome,
        now_iso=now_iso,
        worker_id=worker_id,
        lease_epoch=lease_epoch,
    )
