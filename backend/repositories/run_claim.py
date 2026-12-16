"""领取 / 租约 / 超时回收 / 队列计数 仓储（由 run_repo 拆出，PRD §5.3）。

领取用条件更新占位，租约续期与释放都必须校验 ``lease_owner`` + ``lease_epoch``；
过期的 running 由 ``recover_expired_leases`` 收敛，排队超时由 ``expire_queued_runs``
收敛。
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from pathlib import Path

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

# --------------------------------------------------------------------------- #
# 可观测计数器（Round155 / 09-server P1）
#
# 进程内累计、重启清零；只用于 ``/health`` 暴露「领取重试 / 租约丢失 / 丢弃事务」
# 这类原本只写日志、跑完就消失的异常信号。写入点就在实际异常发生处，读取方
# （``main.py`` 的 ``/health``）只读快照，任何失败都不得让健康检查失败。
#
# 生产部署里 API 与 Worker 是**两个进程**（container_start 分别 _spawn），API 进程
# 自己的模块计数恒为 0。因此每次累加后把快照原子写到与 SQLite 同目录的
# ``worker_observability.json``，``/health`` 取「本进程计数」与「落盘计数」逐键
# 较大值（同进程时两者相等，不会重复计数）。多 Worker 时按最后写入者为准，
# 仅作趋势/告警信号，不做精确对账。
# --------------------------------------------------------------------------- #
CLAIM_RETRY_COUNT = 0
CLAIM_FAILED_COUNT = 0
LEASE_LOST_COUNT = 0
DISCARDED_TX_COUNT = 0

_OBSERVABILITY_KEYS = ("claim_retry", "claim_failed", "lease_lost", "discarded_tx")
_OBSERVABILITY_FILENAME = "worker_observability.json"

logger = logging.getLogger("repositories.run_claim")


def observability_counters() -> dict[str, int]:
    """返回当前进程的计数器快照（供 ``/health`` 读取；只读、不重置）。"""

    return {
        "claim_retry": CLAIM_RETRY_COUNT,
        "claim_failed": CLAIM_FAILED_COUNT,
        "lease_lost": LEASE_LOST_COUNT,
        "discarded_tx": DISCARDED_TX_COUNT,
    }


def observability_path() -> Path | None:
    """计数器落盘位置：与 SQLite 数据库文件同目录（API 与 Worker 共享数据卷）。

    非 SQLite（外部 Postgres）或内存库时返回 None，计数器退化为进程内计数。
    """

    try:
        from repositories import database as _database

        url = _database.get_engine().url
        database_path = url.database
        if url.get_backend_name() != "sqlite" or not database_path or database_path == ":memory:":
            return None
        return Path(database_path).expanduser().resolve().parent / _OBSERVABILITY_FILENAME
    except Exception:  # noqa: BLE001 - 落盘路径不可用不应影响业务
        logger.debug("event=observability.path_unavailable", exc_info=True)
        return None


def persisted_observability() -> dict[str, int]:
    """读取 Worker 进程落盘的计数器（供 API 进程的 ``/health`` 合并；缺失/损坏返回 {}）。"""

    path = observability_path()
    if path is None or not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - 损坏文件按无数据处理
        logger.warning("event=observability.read_failed path=%s", path, exc_info=True)
        return {}
    if not isinstance(raw, dict):
        return {}
    counters: dict[str, int] = {}
    for key in _OBSERVABILITY_KEYS:
        value = raw.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            counters[key] = value
    return counters


def _persist_observability() -> None:
    """把当前进程的计数器快照原子写入共享数据目录；失败只记日志、不影响 Worker。"""

    path = observability_path()
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle, tmp_name = tempfile.mkstemp(
            prefix=".observability-", suffix=".tmp", dir=str(path.parent)
        )
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump(observability_counters(), stream, sort_keys=True)
            os.replace(tmp_name, path)
        except Exception:  # noqa: BLE001 - 清理临时文件后重抛，由外层记录告警
            try:
                os.unlink(tmp_name)
            except OSError:
                logger.debug("event=observability.unlink_failed tmp=%s", tmp_name, exc_info=True)
            raise
    except Exception:  # noqa: BLE001 - 落盘失败不能让 Worker 崩
        logger.warning("event=observability.persist_failed", exc_info=True)


def record_observability(name: str) -> None:
    """累加一个计数器并落盘（Worker/API 分进程时共享给 ``/health``）。"""

    global CLAIM_RETRY_COUNT, CLAIM_FAILED_COUNT, LEASE_LOST_COUNT, DISCARDED_TX_COUNT

    if name == "claim_retry":
        CLAIM_RETRY_COUNT += 1
    elif name == "claim_failed":
        CLAIM_FAILED_COUNT += 1
    elif name == "lease_lost":
        LEASE_LOST_COUNT += 1
    elif name == "discarded_tx":
        DISCARDED_TX_COUNT += 1
    else:
        raise ValueError(f"unknown observability counter: {name}")
    _persist_observability()


def reset_observability_counters() -> None:
    """测试用：清零计数器并删除落盘快照。"""

    global CLAIM_RETRY_COUNT, CLAIM_FAILED_COUNT, LEASE_LOST_COUNT, DISCARDED_TX_COUNT
    CLAIM_RETRY_COUNT = 0
    CLAIM_FAILED_COUNT = 0
    LEASE_LOST_COUNT = 0
    DISCARDED_TX_COUNT = 0
    path = observability_path()
    if path is not None:
        try:
            path.unlink()
        except OSError:
            pass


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
            record_observability("claim_retry")
            logger.warning(
                "event=claim.retry worker=%s attempt=%s reason=%s", worker_id, attempt + 1, exc
            )
            # 锁冲突后回滚 = 丢弃当前领取事务，重新开一轮（并发写者越多，该计数越高）。
            record_observability("discarded_tx")
            db.rollback()
            time.sleep(0.02 * (attempt + 1))
    record_observability("claim_failed")
    logger.error("event=claim.failed worker=%s error=%s", worker_id, last_exc)
    return None


#: 单页候选数（09-server P2：原实现只看最早 8 条，被租约/版本挡住的候选之后的任务
#: 要等下一轮才能领到）。
_CLAIM_CANDIDATE_PAGE = 8
#: 单次领取最多翻多少条候选，防止在极端大积压时无限扫描。
_CLAIM_CANDIDATE_SCAN_LIMIT = 512


def _claim_candidates(db, *, now_epoch: int, after: tuple[str, str] | None = None, page_size: int = 8):
    """按 ``(created_at, id)`` 稳定排序的键集翻页候选查询。

    用「上一页最后一条的 (created_at, id)」做游标而不是 OFFSET：并发 Worker 把
    前面的候选领走后，OFFSET 会向前漂移导致跳过后面的任务；键集游标只往前走，
    同一轮内既不重复也不漏掉后面排队的 Run（确定性、FIFO、不会饿死）。
    """

    conditions = [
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
    ]
    if after is not None:
        last_created, last_id = after
        conditions.append(
            or_(
                RunRow.created_at > last_created,
                and_(RunRow.created_at == last_created, RunRow.id > last_id),
            )
        )
    return db.execute(
        select(RunRow.id, RunRow.status, RunRow.created_at)
        .where(*conditions)
        .order_by(RunRow.created_at.asc(), RunRow.id.asc())
        .limit(int(page_size))
    ).all()


def _claim_once(db, *, worker_id: str, now_epoch: int, lease_seconds: int) -> RunRow | None:
    from domain.contracts import RUN_TIMEOUT_SECONDS

    now_iso = utc_now_iso()
    scanned = 0
    cursor: tuple[str, str] | None = None
    while scanned < _CLAIM_CANDIDATE_SCAN_LIMIT:
        page_size = min(_CLAIM_CANDIDATE_PAGE, _CLAIM_CANDIDATE_SCAN_LIMIT - scanned)
        candidates = _claim_candidates(
            db, now_epoch=int(now_epoch), after=cursor, page_size=page_size
        )
        if not candidates:
            return None
        scanned += len(candidates)
        cursor = (candidates[-1][2], candidates[-1][0])
        for run_id, status, _created_at in candidates:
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
        # 本页候选都被挡住（别人抢先领取/租约仍在）：继续翻下一页，而不是让
        # 后面排队的任务干等下一轮 tick（09-server P2）。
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
    if int(result.rowcount or 0) != 1:
        # 续租失败 = 租约已被他人接管（09-server P1：原先只写日志，/health 不可见）。
        record_observability("lease_lost")
        return False
    return True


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
        record_observability("lease_lost")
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
        record_observability("lease_lost")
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
        record_observability("lease_lost")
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
