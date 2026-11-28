"""幂等键仓储（由 run_repo 拆出，PRD §5.3）。

``claim_idempotency`` 用唯一键抢占，重复请求只会看到既有记录；``prune_idempotency``
按时间窗清理过期键。
"""

from __future__ import annotations

import time

from domain.contracts import (
    canonical_json,
    utc_now_iso,
)

from repositories.database import IdempotencyRow

from repositories.run_common import _value

from sqlalchemy import (
    delete,
    select,
    tuple_,
)

from sqlalchemy.exc import IntegrityError


def get_idempotency(db, owner_email: str, request_id: str) -> IdempotencyRow | None:
    return db.get(IdempotencyRow, {"owner_email": owner_email, "request_id": request_id})


def save_idempotency(
    db,
    *,
    owner_email: str,
    request_id: str,
    action: str,
    resource_scope: str,
    input_hash: str,
    response_status: int,
    response: dict[str, Any],
    related_run_id: str | None = None,
    related_control_id: str | None = None,
    ttl_days: int = 30,
    now_iso: str | None = None,
) -> IdempotencyRow:
    now_iso = now_iso or utc_now_iso()
    expires = time.time() + ttl_days * 86400
    row = IdempotencyRow(
        owner_email=owner_email,
        request_id=request_id,
        action=_value(action),
        resource_scope=resource_scope,
        input_hash=input_hash,
        response_status=int(response_status),
        response_json=canonical_json(response),
        related_run_id=related_run_id,
        related_control_id=related_control_id,
        created_at=now_iso,
        expires_at=int(expires),
    )
    existing = db.get(IdempotencyRow, {"owner_email": owner_email, "request_id": request_id})
    if existing is not None:
        return existing
    db.add(row)
    db.flush()
    return row


def claim_idempotency(
    db,
    *,
    owner_email: str,
    request_id: str,
    action: str,
    resource_scope: str,
    input_hash: str,
    ttl_days: int = 30,
    now_iso: str | None = None,
) -> bool:
    """原子占位幂等键（AC-06）。

    必须在命令处理的**第一步**调用：以主键 ``(owner_email, request_id)`` 抢占一行。
    返回 ``True`` 表示本次请求拿到该键，后续必须在同一事务内调用
    :func:`complete_idempotency` 写入回执；返回 ``False`` 表示键已被别的进程占用
    （处理中或已完成），调用方应回滚后回放已有回执。

    为什么必须"先占位再干活"：若先建 Run 再写幂等记录，两个进程用同一个
    ``request_id`` 并发提交时会各自建 Run（或第二个返回 SESSION_BUSY），
    违反 PRD §5.3 / AC-06 的"一个 Run、一条用户消息、同一回执"。
    """

    now_iso = now_iso or utc_now_iso()
    row = IdempotencyRow(
        owner_email=owner_email,
        request_id=request_id,
        action=_value(action),
        resource_scope=resource_scope,
        input_hash=input_hash,
        response_status=0,
        response_json=None,
        related_run_id=None,
        related_control_id=None,
        created_at=now_iso,
        expires_at=int(time.time() + ttl_days * 86400),
    )
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        return False
    return True


def complete_idempotency(
    db,
    *,
    owner_email: str,
    request_id: str,
    response_status: int,
    response: dict[str, Any],
    related_run_id: str | None = None,
    related_control_id: str | None = None,
) -> IdempotencyRow:
    """给已占位的幂等键补上回执（与结果同事务提交，满足 PRD §5.3）。"""

    row = db.get(IdempotencyRow, {"owner_email": owner_email, "request_id": request_id})
    if row is None:  # pragma: no cover - 占位与完成必须在同一事务内
        raise RuntimeError("幂等键未占位，无法完成")
    row.response_status = int(response_status)
    row.response_json = canonical_json(response)
    row.related_run_id = related_run_id
    row.related_control_id = related_control_id
    db.flush()
    return row


def prune_idempotency(db: Session, *, before_iso: str, limit: int = 5000) -> int:
    """删除早于 ``before_iso`` 的幂等记录，返回删除行数。

    幂等记录只在「客户端可能重试同一 request_id」的时间窗内有价值；不清理时它按命令
    数量线性增长，长期运行会把库撑大而没有任何读者。单次最多删 ``limit`` 行，避免一次
    长事务长时间持有 SQLite 写锁。
    """

    rows = list(
        db.execute(
            select(IdempotencyRow.owner_email, IdempotencyRow.request_id)
            .where(IdempotencyRow.created_at < before_iso)
            .limit(max(1, int(limit)))
        )
    )
    if not rows:
        return 0
    result = db.execute(
        delete(IdempotencyRow).where(
            tuple_(IdempotencyRow.owner_email, IdempotencyRow.request_id).in_(rows)
        )
    )
    return int(result.rowcount or 0)
