"""Run / Step / Event / 幂等 仓储（PRD §5.3、FR-03、ADR-04）。

关键约束：
* 所有状态迁移必须走 ``domain.state_machine``，仓储不自行发明迁移；
* 提交结果必须校验 ``lease_owner`` + ``lease_epoch``（PRD §5.3 第 8 条）；
* ``events`` 表无 ``next_event_seq`` 列，序号用 ``MAX(seq)+1`` 并处理唯一键冲突；
* 每一步成功结果最多应用一次：``finish_step`` 只允许从 running 迁移一次。
"""

from __future__ import annotations

import json
import logging
import time

from domain import state_machine as SM

from domain.contracts import (
    EventType,
    LoopRoundStatus,
    LoopStatus,
    LoopUpdatedPayload,
    RunStatus,
    StepStatus,
    TERMINAL_RUN_STATUSES,
    canonical_json,
    new_id,
    utc_now_iso,
)

from domain.errors import (
    AppError,
    ErrorCode,
)

from repositories.database import (
    EventRow,
    IdempotencyRow,
    LoopRow,
    RunRow,
    StepCandidateRow,
    StepRow,
)

from sqlalchemy import (
    and_,
    delete,
    func,
    or_,
    select,
    tuple_,
    update,
)

from sqlalchemy.exc import (
    IntegrityError,
    OperationalError,
)

from typing import (
    Any,
    Sequence,
)


from repositories.run_common import (  # noqa: F401
    ACTIVE_RUN_STATUSES,
    MAX_EVENT_SEQ_ATTEMPTS,
    _value,
    logger,
)

from repositories.run_steps import (  # noqa: F401
    append_event,
    compact_events,
    ensure_step,
    events_after,
    finish_step,
    get_step,
    get_step_by_key,
    latest_event_seq,
    list_candidates,
    list_steps,
    message_snapshot_for_run,
    oldest_event_seq,
    requeue_uncommitted_step,
    reserve_candidate_id,
    start_step,
)

from repositories.run_claim import (  # noqa: F401
    _claim_once,
    _settle_expired_run,
    claim_next_run,
    count_queued_runs,
    count_running_runs,
    expire_queued_runs,
    recover_expired_leases,
    release_run,
    renew_lease,
    requeue_interrupted,
    save_usage,
)

from repositories.run_idempotency import (  # noqa: F401
    claim_idempotency,
    complete_idempotency,
    get_idempotency,
    prune_idempotency,
    save_idempotency,
)

from repositories.run_cleanup import (  # noqa: F401
    prune_intermediate_payloads,
)


def create_run(
    db,
    *,
    session_id: str,
    owner_email: str,
    request_id: str,
    action: str,
    input_hash: str,
    base_session_version: int,
    base_product_version: int,
    budget: dict[str, Any] | None = None,
    now_iso: str | None = None,
    deadline_at: int | None = None,
    queue_deadline_at: int | None = None,
    parent_run_id: str | None = None,
    failed_steps: list[str] | None = None,
    audit_id: str | None = None,
    base_audit_version: int | None = None,
    question_id: str | None = None,
    loop_id: str | None = None,
    run_id: str | None = None,
) -> RunRow:
    """建 queued Run，并在同一事务写 ``run.queued`` 事件（seq=1）。"""

    now_iso = now_iso or utc_now_iso()
    run = RunRow(
        id=run_id or new_id(),
        session_id=session_id,
        owner_email=owner_email,
        request_id=request_id,
        action=_value(action),
        input_hash=input_hash,
        base_session_version=int(base_session_version),
        base_product_version=int(base_product_version),
        status=RunStatus.queued.value,
        budget_json=canonical_json(budget or {}),
        usage_json="{}",
        warnings_json="[]",
        deadline_at=int(deadline_at) if deadline_at is not None else None,
        queue_deadline_at=int(queue_deadline_at) if queue_deadline_at is not None else None,
        parent_run_id=parent_run_id,
        failed_steps_json=canonical_json(list(failed_steps or [])),
        audit_id=audit_id,
        base_audit_version=base_audit_version,
        question_id=question_id,
        loop_id=loop_id,
        created_at=now_iso,
    )
    db.add(run)
    db.flush()
    append_event(
        db,
        session_id=session_id,
        run_id=run.id,
        type=EventType.run_queued,
        payload={"action": _value(action), "run_id": run.id},
        now_iso=now_iso,
    )
    return run


def get_run(db, run_id: str) -> RunRow | None:
    return db.get(RunRow, run_id)


def require_run(db, run_id: str, *, owner_email: str | None = None) -> RunRow:
    run = get_run(db, run_id)
    if run is None:
        raise AppError(ErrorCode.NOT_FOUND, "任务不存在")
    if owner_email and run.owner_email != owner_email:
        raise AppError(ErrorCode.FORBIDDEN, "无权访问该任务")
    return run


def active_run_for_session(db, session_id: str) -> RunRow | None:
    return db.execute(
        select(RunRow)
        .where(RunRow.session_id == session_id, RunRow.status.in_(ACTIVE_RUN_STATUSES))
        .order_by(RunRow.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def list_session_runs(
    db,
    session_id: str,
    *,
    statuses: Sequence[str] | None = None,
    limit: int = 10,
) -> list[RunRow]:
    """按 (created_at DESC, id DESC) 列出会话任务，供「上次任务失败」类界面读取。"""

    limit = max(1, min(int(limit), 50))
    stmt = select(RunRow).where(RunRow.session_id == session_id)
    if statuses:
        stmt = stmt.where(RunRow.status.in_(tuple(statuses)))
    stmt = stmt.order_by(RunRow.created_at.desc(), RunRow.id.desc()).limit(limit)
    return list(db.execute(stmt).scalars().all())
