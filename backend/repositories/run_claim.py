"""领取 / 租约 / 超时回收 / 队列计数 仓储（由 run_repo 拆出，PRD §5.3）。

领取用条件更新占位，租约续期与释放都必须校验 ``lease_owner`` + ``lease_epoch``；
过期的 running 由 ``recover_expired_leases`` 收敛，排队超时由 ``expire_queued_runs``
收敛。
"""

from __future__ import annotations

import time

from domain import state_machine as SM

from domain.contracts import (
    EventType,
    LoopRoundStatus,
    LoopStatus,
    LoopUpdatedPayload,
    RunStatus,
    canonical_json,
    utc_now_iso,
)

from domain.errors import (
    AppError,
    ErrorCode,
)

from repositories.database import RunRow

from repositories.run_common import (
    _value,
    logger,
)

from repositories.run_steps import append_event

from sqlalchemy import (
    and_,
    func,
    or_,
    select,
    update,
)

from sqlalchemy.exc import OperationalError


def claim_next_run(
    db, *, worker_id: str, now_epoch: int, lease_seconds: int = 30, attempts: int = 3
) -> RunRow | None:
    """原子领取一个可执行 Run：queued 优先，其次租约过期的 running/interrupted。

    领取成功即 ``lease_epoch += 1``（PRD FR-03：接管必须递增 epoch，旧 Worker 提交被拒）。

    实现要点（AC-08）：**不能用「SELECT 一条 → 改 ORM 对象」**，因为两个 Worker 进程
    会各自 SELECT 到同一条 queued Run 然后都认为领取成功。这里改为「取候选 id →
    带条件的 UPDATE → 用 rowcount 判定」，只有把 status 从 queued 改成 running 的那一次
    才算领取成功，竞争失败的连接会继续尝试下一个候选。
    """

    last_exc: Exception | None = None
    for attempt in range(max(1, attempts)):
        try:
            return _claim_once(
                db, worker_id=worker_id, now_epoch=int(now_epoch), lease_seconds=int(lease_seconds)
            )
        except OperationalError as exc:  # pragma: no cover - 依赖真实并发时序
            text = str(exc).lower()
            if "locked" not in text and "busy" not in text:
                raise
            last_exc = exc
            logger.warning(
                "event=claim.retry worker=%s attempt=%s reason=%s", worker_id, attempt + 1, exc
            )
            db.rollback()
            time.sleep(0.02 * (attempt + 1))
    logger.error("event=claim.failed worker=%s error=%s", worker_id, last_exc)
    return None


def _claim_once(db, *, worker_id: str, now_epoch: int, lease_seconds: int) -> RunRow | None:
    from domain.contracts import RUN_TIMEOUT_SECONDS

    now_iso = utc_now_iso()
    candidates = db.execute(
        select(RunRow.id, RunRow.status)
        .where(
            or_(
                RunRow.status == RunStatus.queued.value,
                and_(
                    RunRow.status.in_(
                        [
                            RunStatus.running.value,
                            RunStatus.interrupted.value,
                            RunStatus.cancel_requested.value,
                        ]
                    ),
                    or_(RunRow.lease_expires_at.is_(None), RunRow.lease_expires_at < int(now_epoch)),
                ),
            )
        )
        .order_by(RunRow.created_at.asc())
        .limit(8)
    ).all()
    if not candidates:
        return None

    for run_id, status in candidates:
        conditions = [RunRow.id == run_id, RunRow.status == status]
        if status == RunStatus.queued.value:
            # queued 只要求未被别人抢先领取。
            conditions.append(RunRow.lease_owner.is_(None))
        else:
            # 接管过期 Run：必须仍然过期（原子条件），否则两个 Worker 会同时接管。
            conditions.append(
                or_(RunRow.lease_expires_at.is_(None), RunRow.lease_expires_at < int(now_epoch))
            )
        # 取消意图不因租约过期而清除（PRD FR-03 / AC-30）：接管一个
        # cancel_requested 的 Run 时保持该状态，让执行器在第一个安全点直接终结为
        # cancelled；若重置回 running，取消请求会被静默「复活」成正常执行。
        takeover_status = (
            RunStatus.cancel_requested.value
            if status == RunStatus.cancel_requested.value
            else RunStatus.running.value
        )
        result = db.execute(
            update(RunRow)
            .where(*conditions)
            .values(
                status=takeover_status,
                lease_owner=worker_id,
                lease_epoch=func.coalesce(RunRow.lease_epoch, 0) + 1,
                lease_expires_at=int(now_epoch) + int(lease_seconds),
                heartbeat_at=now_iso,
                started_at=func.coalesce(RunRow.started_at, now_iso),
                deadline_at=func.coalesce(RunRow.deadline_at, int(now_epoch) + RUN_TIMEOUT_SECONDS),
            )
        )
        if result.rowcount != 1:
            continue  # 别人先领取了这条，试下一个候选

        db.flush()
        run = db.get(RunRow, run_id)
        if run is None:  # pragma: no cover - 刚更新过的行不会消失
            continue
        db.refresh(run)
        append_event(
            db,
            session_id=run.session_id,
            run_id=run.id,
            type=EventType.run_started,
            payload={
                "run_id": run.id,
                "worker_id": worker_id,
                "lease_epoch": run.lease_epoch,
                "status": run.status,
            },
            now_iso=now_iso,
        )
        return run
    return None


def renew_lease(db, run: RunRow, *, worker_id: str, lease_epoch: int, now_epoch: int, lease_seconds: int = 30) -> bool:
    """续租；租约已被他人接管返回 False（不抛错，由调用方停止执行）。"""

    result = db.execute(
        update(RunRow)
        .where(
            RunRow.id == run.id,
            RunRow.lease_owner == worker_id,
            RunRow.lease_epoch == int(lease_epoch),
        )
        .values(lease_expires_at=int(now_epoch) + int(lease_seconds), heartbeat_at=utc_now_iso())
    )
    db.flush()
    return result.rowcount == 1


def save_usage(
    db,
    run: RunRow,
    *,
    usage: dict[str, Any],
    worker_id: str,
    lease_epoch: int,
) -> bool:
    """持久化预算账本（不改 Run 状态）；租约不符时返回 False。

    执行器在每个步骤落库后调用，使租约接管/重试后的 ``BudgetTracker``
    能从上一 epoch 的计数继续累计（单 Run 上游调用上限跨进程成立）。

    E2：条件更新（``WHERE lease_owner/lease_epoch``），rowcount 为 0 表示
    租约在读取之后已被接管，此时不能再往旧 epoch 的行里写账本。
    """

    result = db.execute(
        update(RunRow)
        .where(
            RunRow.id == run.id,
            RunRow.lease_owner == worker_id,
            RunRow.lease_epoch == int(lease_epoch),
        )
        .values(usage_json=canonical_json(usage or {}))
    )
    db.flush()
    if int(result.rowcount or 0) != 1:
        return False
    db.refresh(run)
    return True


def release_run(
    db,
    run: RunRow,
    *,
    worker_id: str,
    lease_epoch: int,
    status: Any,
    error_code: str | None = None,
    error_message: str | None = None,
    result_product_version: int | None = None,
    warnings: Sequence[str] | None = None,
    usage: dict[str, Any] | None = None,
    now_iso: str | None = None,
) -> RunRow:
    """终结 Run：必须持有当前租约，否则 LEASE_LOST（旧 Worker 的迟到提交）。

    E2：终结字段全部走条件更新，防止「读内存租约 → 被接管 → 仍写终结态」。
    """

    now_iso = now_iso or utc_now_iso()
    if run.lease_owner != worker_id or int(run.lease_epoch or 0) != int(lease_epoch):
        raise AppError(
            ErrorCode.LEASE_LOST,
            "执行租约已失效",
            details={"run_id": run.id, "worker_id": worker_id, "expected_epoch": run.lease_epoch},
        )
    current = RunStatus(run.status)
    target = RunStatus(_value(status))
    if not SM.is_terminal_run(target):
        raise AppError(
            ErrorCode.INVALID_REQUEST,
            f"release_run 只接受终结态，收到 {target.value}",
            details={"current": current.value, "target": target.value},
        )
    if current is not target:
        SM.validate_run_transition(current, target)
    values: dict[str, Any] = {
        "status": target.value,
        "finished_at": now_iso,
        "lease_owner": None,
        "lease_expires_at": None,
    }
    if error_code is not None:
        values["error_code"] = error_code
    if error_message is not None:
        values["error_message"] = error_message
    if result_product_version is not None:
        values["result_product_version"] = int(result_product_version)
    if warnings is not None:
        values["warnings_json"] = canonical_json(list(warnings))
    if usage is not None:
        values["usage_json"] = canonical_json(usage)
    result = db.execute(
        update(RunRow)
        .where(
            RunRow.id == run.id,
            RunRow.lease_owner == worker_id,
            RunRow.lease_epoch == int(lease_epoch),
        )
        .values(**values)
    )
    db.flush()
    if int(result.rowcount or 0) != 1:
        raise AppError(
            ErrorCode.LEASE_LOST,
            "执行租约已失效",
            details={"run_id": run.id, "worker_id": worker_id, "expected_epoch": int(lease_epoch)},
        )
    db.refresh(run)
    return run


def recover_expired_leases(db, *, now_epoch: int, now_iso: str | None = None) -> list[str]:
    """把租约过期的 running Run 置为 interrupted，等待重新领取（AC-08）。"""

    now_iso = now_iso or utc_now_iso()
    rows = list(
        db.execute(
            select(RunRow).where(
                RunRow.status == RunStatus.running.value,
                RunRow.lease_expires_at.is_not(None),
                RunRow.lease_expires_at < int(now_epoch),
            )
        ).scalars().all()
    )
    recovered: list[str] = []
    for run in rows:
        previous_epoch = run.lease_epoch
        run.status = RunStatus.interrupted.value
        run.lease_owner = None
        run.lease_expires_at = None
        db.flush()
        append_event(
            db,
            session_id=run.session_id,
            run_id=run.id,
            type=EventType.run_recovered,
            payload={"run_id": run.id, "reason": "lease_expired", "lease_epoch": previous_epoch},
            now_iso=now_iso,
        )
        recovered.append(run.id)
    return recovered


def requeue_interrupted(db, *, limit: int = 10) -> list[str]:
    """把 interrupted 且未超时的 Run 重新排队（保持 epoch 不变，领取时再递增）。"""

    rows = list(
        db.execute(
            select(RunRow)
            .where(RunRow.status == RunStatus.interrupted.value)
            .order_by(RunRow.created_at.asc())
            .limit(limit)
        ).scalars().all()
    )
    requeued: list[str] = []
    for run in rows:
        run.status = RunStatus.queued.value
        run.lease_owner = None
        run.lease_expires_at = None
        requeued.append(run.id)
    db.flush()
    return requeued


def _settle_expired_run(db, *, run: RunRow, now_iso: str) -> None:
    """排队超时终态的收口：释放会话占位 + 终结所在闭环轮次。

    ``expire_queued_runs`` 由 Worker 的维护 tick 直接调用，不经过
    ``command_service._commit_outcome``，所以必须在这里补齐「Run 终结」的副作用：
    否则 ``session.active_run_id`` 仍指向失败 Run、``loop.status`` 永久停在
    running，用户既不能决策也不能开新闭环（AUD-01 同类死锁）。
    """

    from repositories import loop_repo, session_repo

    changed = False
    session = session_repo.get_session(db, run.session_id, include_deleted=True)
    if session is not None and session.active_run_id == run.id:
        session_repo.touch_session(db, session, now_iso=now_iso, active_run_id=None)
        changed = True

    loop_id = getattr(run, "loop_id", None)
    if loop_id:
        loop = loop_repo.get_loop(db, loop_id)
        if (
            loop is not None
            and LoopStatus(loop.status) is LoopStatus.running
            and loop.latest_run_id == run.id
        ):
            ordinal = int(loop.current_round or 1)
            round_row = loop_repo.get_round(db, loop_id=loop.id, ordinal=ordinal)
            if round_row is not None and (
                LoopRoundStatus(round_row.status) is LoopRoundStatus.running
            ):
                loop_repo.update_round(
                    db, round_row, status=LoopRoundStatus.failed, finished_at=now_iso
                )
            loop = loop_repo.close_loop(
                db,
                loop,
                status=LoopStatus.failed,
                note="排队超时，本轮未能启动",
                now_iso=now_iso,
            )
            append_event(
                db,
                session_id=run.session_id,
                run_id=run.id,
                type=EventType.loop_updated,
                payload=LoopUpdatedPayload(
                    loop_id=loop.id,
                    status=LoopStatus(loop.status),
                    current_round=int(loop.current_round or 1),
                    loop_version=int(loop.loop_version or 1),
                ).model_dump(mode="json"),
                now_iso=now_iso,
            )
            changed = True

    if changed and session is not None:
        session_repo.bump_session_version(db, session)


def expire_queued_runs(db, *, now_epoch: int, now_iso: str | None = None) -> list[str]:
    """排队超时（默认 10 分钟）→ failed(QUEUE_WAIT_EXCEEDED)（FR-03）。

    失败是终结态：同一事务内同步收口（释放 ``session.active_run_id``、把闭环
    轮次与闭环置 failed），否则会留下「Run 已失败但闭环永远 running」的死锁。
    """

    now_iso = now_iso or utc_now_iso()
    rows = list(
        db.execute(
            select(RunRow).where(
                RunRow.status == RunStatus.queued.value,
                RunRow.queue_deadline_at.is_not(None),
                RunRow.queue_deadline_at < int(now_epoch),
            )
        ).scalars().all()
    )
    expired: list[str] = []
    for run in rows:
        run.status = RunStatus.failed.value
        run.error_code = ErrorCode.QUEUE_WAIT_EXCEEDED
        run.error_message = "排队超时，请稍后重试"
        run.finished_at = now_iso
        db.flush()
        append_event(
            db,
            session_id=run.session_id,
            run_id=run.id,
            type=EventType.run_failed,
            payload={
                "status": RunStatus.failed.value,
                "error_code": ErrorCode.QUEUE_WAIT_EXCEEDED,
                "message": "排队超时，请稍后重试",
            },
            now_iso=now_iso,
        )
        _settle_expired_run(db, run=run, now_iso=now_iso)
        expired.append(run.id)
    return expired


def count_running_runs(db) -> int:
    return int(
        db.execute(
            select(func.count()).select_from(RunRow).where(RunRow.status == RunStatus.running.value)
        ).scalar_one()
    )


def count_queued_runs(db, *, owner_email: str | None = None) -> int:
    stmt = select(func.count()).select_from(RunRow).where(RunRow.status == RunStatus.queued.value)
    if owner_email:
        stmt = stmt.where(RunRow.owner_email == owner_email)
    return int(db.execute(stmt).scalar_one())
