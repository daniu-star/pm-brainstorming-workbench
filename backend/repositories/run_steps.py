"""步骤 / 候选 / 事件 仓储（由 run_repo 拆出，PRD §5.3、FR-03）。

``events`` 表没有 ``next_event_seq`` 列，序号用 ``MAX(seq)+1`` 并处理唯一键冲突；
``finish_step`` 只允许从 running 迁移一次，保证每步结果最多应用一次。
"""

from __future__ import annotations

import json

from domain import state_machine as SM

from domain.contracts import (
    StepStatus,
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
    RunRow,
    StepCandidateRow,
    StepRow,
)

from repositories.run_common import (
    MAX_EVENT_SEQ_ATTEMPTS,
    _value,
)

from sqlalchemy import (
    func,
    select,
    tuple_,
)

from sqlalchemy.exc import IntegrityError


def ensure_step(
    db,
    run: RunRow,
    *,
    logical_key: str,
    kind: str,
    role_code: Any = None,
    input_hash: str | None = None,
    input_snapshot: dict[str, Any] | None = None,
    previous_step_id: str | None = None,
    now_iso: str | None = None,
) -> StepRow:
    """幂等建步骤：同一 (run_id, logical_key) 只建一次（AC-09 不重跑已落库步骤）。"""

    existing = db.execute(
        select(StepRow).where(StepRow.run_id == run.id, StepRow.logical_key == logical_key)
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    now_iso = now_iso or utc_now_iso()
    step = StepRow(
        id=new_id(),
        run_id=run.id,
        logical_key=logical_key,
        kind=kind,
        role_code=_value(role_code) if role_code is not None else None,
        status=StepStatus.pending.value,
        attempt_count=0,
        input_hash=input_hash,
        input_snapshot_json=canonical_json(input_snapshot) if input_snapshot is not None else None,
        previous_step_id=previous_step_id,
        created_at=now_iso,
    )
    db.add(step)
    db.flush()
    return step


def get_step(db, step_id: str) -> StepRow | None:
    return db.get(StepRow, step_id)


def get_step_by_key(db, run_id: str, logical_key: str) -> StepRow | None:
    return db.execute(
        select(StepRow).where(StepRow.run_id == run_id, StepRow.logical_key == logical_key)
    ).scalar_one_or_none()


def list_steps(db, run_id: str) -> list[StepRow]:
    return list(
        db.execute(select(StepRow).where(StepRow.run_id == run_id).order_by(StepRow.created_at.asc()))
        .scalars()
        .all()
    )


def start_step(db, step: StepRow, *, now_iso: str | None = None) -> StepRow:
    """pending/interrupted/failed/cancelled → running，并累加尝试次数（上限 2 由 runner 判断）。"""

    now_iso = now_iso or utc_now_iso()
    previous = StepStatus(step.status)
    if previous is not StepStatus.running:
        SM.validate_step_transition(previous, StepStatus.running)
    step.status = StepStatus.running.value
    step.attempt_count = int(step.attempt_count or 0) + 1
    step.started_at = now_iso
    db.flush()
    return step


def requeue_uncommitted_step(
    db, step: StepRow, *, error_code: str = "RECOVERED_UNCOMMITTED", now_iso: str | None = None
) -> bool:
    """复位「步骤已成功但结果未提交」的旧版本残留（SRV-02）。

    :func:`workflows.runner` 现在把步骤成功与结果提交放在同一事务里，正常情况下
    不会再出现 ``succeeded`` 而 Run 未终结的状态。历史数据库可能残留这种行：
    此时 ``output_json`` 里没有 ``committed`` 标记（没有真正提交过结果），允许
    复位为 ``failed`` 让工作流重跑一次；若带 ``committed`` 标记则拒绝复位。
    """

    now_iso = now_iso or utc_now_iso()
    if StepStatus(step.status) is not StepStatus.succeeded:
        return False
    try:
        output = json.loads(step.output_json or "{}")
    except ValueError:  # pragma: no cover - 手工改坏的数据
        output = {}
    if isinstance(output, dict) and output.get("committed"):
        raise AppError(
            ErrorCode.INVALID_REQUEST,
            "该步骤已提交过结果，禁止重复执行",
            details={"step_id": step.id},
        )
    step.status = StepStatus.failed.value
    step.error_code = error_code
    step.error_message = "步骤已成功但结果未提交，已复位重跑"
    step.finished_at = now_iso
    step.output_json = None
    db.flush()
    return True


def finish_step(
    db,
    step: StepRow,
    *,
    status: Any,
    output: dict[str, Any] | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
    now_iso: str | None = None,
) -> StepRow:
    """running → 终结态；同一 step 只允许成功应用一次（重复调用直接返回原结果）。"""

    now_iso = now_iso or utc_now_iso()
    target = StepStatus(_value(status))
    current = StepStatus(step.status)
    if current is target:
        return step
    SM.validate_step_transition(current, target)
    step.status = target.value
    step.finished_at = now_iso
    if output is not None:
        step.output_json = canonical_json(output)
    if error_code is not None:
        step.error_code = error_code
    if error_message is not None:
        step.error_message = error_message
    db.flush()
    return step


# --------------------------------------------------------------------------- #
# 候选登记器（FR-04C）
# --------------------------------------------------------------------------- #


def reserve_candidate_id(
    db,
    *,
    run_id: str,
    step_id: str,
    local_id: str,
    kind: str,
    payload: dict[str, Any],
    now_iso: str | None = None,
) -> str:
    """给 (run_id, step_id, local_id) 分配稳定的服务器 ID；已存在返回原 ID（幂等）。"""

    existing = db.execute(
        select(StepCandidateRow).where(
            StepCandidateRow.run_id == run_id,
            StepCandidateRow.step_id == step_id,
            StepCandidateRow.local_id == local_id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing.id
    now_iso = now_iso or utc_now_iso()
    row = StepCandidateRow(
        id=new_id(),
        run_id=run_id,
        step_id=step_id,
        local_id=local_id,
        kind=kind,
        payload_json=canonical_json(payload),
        created_at=now_iso,
    )
    db.add(row)
    db.flush()
    return row.id


def list_candidates(db, run_id: str, *, step_id: str | None = None) -> list[StepCandidateRow]:
    stmt = select(StepCandidateRow).where(StepCandidateRow.run_id == run_id)
    if step_id:
        stmt = stmt.where(StepCandidateRow.step_id == step_id)
    return list(db.execute(stmt.order_by(StepCandidateRow.created_at.asc())).scalars().all())


# --------------------------------------------------------------------------- #
# 事件
# --------------------------------------------------------------------------- #


def latest_event_seq(db, run_id: str) -> int:
    value = db.execute(
        select(func.max(EventRow.seq)).where(EventRow.run_id == run_id)
    ).scalar_one_or_none()
    return int(value or 0)


def append_event(
    db,
    *,
    session_id: str,
    run_id: str,
    type: Any,
    payload: dict[str, Any] | None = None,
    now_iso: str | None = None,
) -> EventRow:
    """追加事件：seq = MAX(seq)+1，唯一键冲突时重试（events 无自增序号列）。"""

    now_iso = now_iso or utc_now_iso()
    event_type = _value(type)
    last_error: Exception | None = None
    for _ in range(MAX_EVENT_SEQ_ATTEMPTS):
        seq = latest_event_seq(db, run_id) + 1
        row = EventRow(
            run_id=run_id,
            seq=seq,
            session_id=session_id,
            schema_version=1,
            type=event_type,
            payload_json=canonical_json(payload or {}),
            created_at=now_iso,
        )
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
            return row
        except IntegrityError as exc:  # 并发追加撞到唯一键，重算 seq
            last_error = exc
            continue
    raise AppError(
        ErrorCode.INTERNAL,
        "事件序号分配失败，请重试",
        retryable=True,
        details={"run_id": run_id},
    ) from last_error


def oldest_event_seq(db, run_id: str) -> int | None:
    """该 Run 仍保留的最早事件序号（用于 SSE 游标水位判断）。"""

    value = db.execute(select(func.min(EventRow.seq)).where(EventRow.run_id == run_id)).scalar()
    return int(value) if value is not None else None


def compact_events(db, *, before_iso: str, limit: int = 5000) -> int:
    """压缩已终结 Run 的历史事件（PRD FR-06）。

    * 只处理**终结** Run（活动 Run 永远不压缩）；
    * 保留每个 Run 的最后一个事件（终结标记），保证回放仍能看到终态；
    * ``limit`` 限制单次删除行数，避免长事务锁库。
    """

    from sqlalchemy import delete as _delete
    from sqlalchemy.orm import aliased

    from domain import contracts as _C

    terminal = [s.value for s in _C.RunStatus if s in _C.TERMINAL_RUN_STATUSES]
    if not terminal:
        return 0
    tail = aliased(EventRow)
    max_seq = select(func.max(tail.seq)).where(tail.run_id == EventRow.run_id).scalar_subquery()
    target_ids = (
        select(EventRow.run_id, EventRow.seq)
        .where(
            EventRow.run_id.in_(select(RunRow.id).where(RunRow.status.in_(terminal))),
            EventRow.created_at < before_iso,
            EventRow.seq < max_seq,
        )
        .limit(limit)
        .subquery()
    )
    result = db.execute(
        _delete(EventRow).where(
            tuple_(EventRow.run_id, EventRow.seq).in_(select(target_ids.c.run_id, target_ids.c.seq))
        )
    )
    return int(result.rowcount or 0)


def events_after(db, run_id: str, *, after_seq: int = 0, limit: int = 200) -> list[EventRow]:
    return list(
        db.execute(
            select(EventRow)
            .where(EventRow.run_id == run_id, EventRow.seq > int(after_seq))
            .order_by(EventRow.seq.asc())
            .limit(max(1, min(int(limit), 500)))
        )
        .scalars()
        .all()
    )


def message_snapshot_for_run(db, run_id: str, *, limit: int = 100) -> list[Any]:
    """回放用：该 Run 产生的消息（按 seq 升序）。"""

    from repositories.database import MessageRow

    return list(
        db.execute(
            select(MessageRow)
            .where(MessageRow.run_id == run_id)
            .order_by(MessageRow.seq.asc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
