"""鉴权仓储（接口契约 §3.4）。

把一次性验证码与限流计数从进程内内存（旧 ``core/auth.py``）迁移到数据库，
使多进程/多 Worker 共享同一份状态：

- ``issue_code``：签发新码并立即失效该邮箱的旧码；
- ``get_active_code``：读取未消费且未过期的最近一条码；
- ``record_attempt`` / ``consume_code``：错误尝试计数与消费；
- ``hit_rate_limit``：整窗口对齐的原子计数限流（SQLite 单写者语义）。

事务边界由调用方通过 ``repositories.database.session_scope()`` 控制；
本模块只 ``flush`` 不 commit。
"""
from __future__ import annotations

import hmac

from sqlalchemy import delete, func, select, update
from repositories.sql_dialect import upsert_insert
from sqlalchemy.orm import Session

from domain.contracts import new_id
from domain.errors import AppError, ErrorCode
from repositories.database import AuthChannelStateRow, AuthCodeRow, RateLimitRow

MAX_CODE_ATTEMPTS = 5
"""同一验证码允许的最大错误尝试次数（与旧 ``core.auth.MAX_VERIFY_ATTEMPTS`` 对齐）。"""

__all__ = [
    "MAX_CODE_ATTEMPTS",
    "consume_code",
    "get_active_code",
    "hit_rate_limit",
    "invalidate_codes",
    "issue_code",
    "prune_expired_codes",
    "record_attempt",
    "verify_code",
]


def _normalize_email(email: str) -> str:
    normalized = (email or "").strip().lower()
    if not normalized:
        raise AppError(ErrorCode.INVALID_REQUEST, "邮箱不能为空")
    return normalized


def issue_code(
    db: Session,
    *,
    email: str,
    code_hash: str,
    ttl_seconds: int,
    now_epoch: int,
) -> None:
    """签发验证码并失效该邮箱此前未消费的旧码。"""

    normalized = _normalize_email(email)
    if not code_hash:
        raise AppError(ErrorCode.INVALID_REQUEST, "code_hash 不能为空")
    if not isinstance(ttl_seconds, int) or ttl_seconds <= 0:
        raise AppError(ErrorCode.INVALID_REQUEST, "ttl_seconds 必须是正整数")

    # 同一时刻只允许一条有效码：旧码直接标记为已消费（幂等失效）。
    db.execute(
        update(AuthCodeRow)
        .where(
            func.lower(AuthCodeRow.email) == normalized,
            AuthCodeRow.consumed_at.is_(None),
        )
        .values(consumed_at=now_epoch)
    )
    row = AuthCodeRow(
        id=new_id(),
        email=normalized,
        code_hash=code_hash,
        expires_at=int(now_epoch) + int(ttl_seconds),
        attempts=0,
        consumed_at=None,
        created_at=int(now_epoch),
        last_sent_at=int(now_epoch),
    )
    db.add(row)
    db.flush()


def get_active_code(db: Session, email: str, now_epoch: int) -> AuthCodeRow | None:
    """返回该邮箱最近一条未消费且未过期的验证码；没有则 None。"""

    normalized = _normalize_email(email)
    stmt = (
        select(AuthCodeRow)
        .where(
            func.lower(AuthCodeRow.email) == normalized,
            AuthCodeRow.consumed_at.is_(None),
            AuthCodeRow.expires_at > int(now_epoch),
        )
        .order_by(AuthCodeRow.created_at.desc(), AuthCodeRow.id.desc())
        .limit(1)
    )
    return db.execute(stmt).scalar_one_or_none()


def record_attempt(db: Session, row: AuthCodeRow, now_epoch: int) -> int:
    """原子累加一次错误尝试并返回新计数（并发安全的条件自增）。"""

    if row is None:  # pragma: no cover - 防御性检查
        raise AppError(ErrorCode.INVALID_REQUEST, "验证码记录不存在")
    result = db.execute(
        update(AuthCodeRow)
        .where(AuthCodeRow.id == row.id, AuthCodeRow.consumed_at.is_(None))
        .values(attempts=AuthCodeRow.attempts + 1, last_sent_at=row.last_sent_at)
    )
    if result.rowcount == 0:
        # 已被消费/失效：仍返回当前计数，由调用方按“验证失败”处理。
        db.expire(row, ["attempts"])
        return int(row.attempts or 0)
    db.expire(row, ["attempts"])
    return int(row.attempts)


def consume_code(db: Session, row: AuthCodeRow, now_epoch: int) -> None:
    """把验证码标记为已消费（重复调用幂等）。"""

    if row is None:  # pragma: no cover - 防御性检查
        raise AppError(ErrorCode.INVALID_REQUEST, "验证码记录不存在")
    result = db.execute(
        update(AuthCodeRow)
        .where(AuthCodeRow.id == row.id, AuthCodeRow.consumed_at.is_(None))
        .values(consumed_at=int(now_epoch))
    )
    if result.rowcount:
        row.consumed_at = int(now_epoch)
    db.flush()


def invalidate_codes(db: Session, *, email: str, now_epoch: int) -> int:
    """失效某邮箱全部未消费验证码，返回受影响行数。"""

    normalized = _normalize_email(email)
    result = db.execute(
        update(AuthCodeRow)
        .where(
            func.lower(AuthCodeRow.email) == normalized,
            AuthCodeRow.consumed_at.is_(None),
        )
        .values(consumed_at=int(now_epoch))
    )
    return int(result.rowcount or 0)


def verify_code_detail(
    db: Session,
    *,
    email: str,
    code_hash: str,
    now_epoch: int,
    max_attempts: int = MAX_CODE_ATTEMPTS,
) -> tuple[str, int]:
    """校验验证码并返回 ``(状态, 剩余可试次数)``。

    状态取值：
    - ``ok``：校验通过并已消费；
    - ``expired``：没有有效验证码（过期、已使用或从未签发）；
    - ``mismatch``：验证码错误，但仍有剩余尝试次数；
    - ``too_many``：错误次数已达上限，本次一并失效。

    第 155 批：登录接口需要区分「输错 / 过期 / 次数用尽」，而不是把所有失败都
    压成同一句 401；这里在同一事务里返回精确状态，``verify_code`` 仍保留布尔语义。
    """

    row = get_active_code(db, email, now_epoch)
    if row is None:
        return "expired", 0
    attempts = int(row.attempts or 0)
    if attempts >= int(max_attempts):
        consume_code(db, row, now_epoch)
        return "too_many", 0
    matched = bool(code_hash) and hmac.compare_digest(str(row.code_hash), str(code_hash))
    if matched:
        consume_code(db, row, now_epoch)
        return "ok", 0
    new_attempts = record_attempt(db, row, now_epoch)
    remaining = max(0, int(max_attempts) - int(new_attempts))
    if remaining <= 0:
        consume_code(db, row, now_epoch)
        return "too_many", 0
    return "mismatch", remaining


def verify_code(
    db: Session,
    *,
    email: str,
    code_hash: str,
    now_epoch: int,
    max_attempts: int = MAX_CODE_ATTEMPTS,
) -> bool:
    """校验验证码：成功即消费；达到 ``max_attempts`` 次错误后失效。

    这是 ``verify_code_detail`` 的布尔封装，保留给旧调用方与测试；需要错误原因时
    直接调用 ``verify_code_detail``。
    """

    status, _remaining = verify_code_detail(
        db,
        email=email,
        code_hash=code_hash,
        now_epoch=now_epoch,
        max_attempts=max_attempts,
    )
    return status == "ok"


def hit_rate_limit(
    db: Session,
    *,
    scope: str,
    key: str,
    limit: int,
    window_seconds: int,
    now_epoch: int,
) -> bool:
    """整窗口计数限流：返回 True 表示允许并已计数，False 表示超限。

    窗口起点 ``window_start = now_epoch // window_seconds * window_seconds``，
    计数通过 ``UPDATE ... WHERE count < limit`` 条件自增保证同一窗口内不越界；
    行不存在时插入，并发插入冲突则回退为条件更新（SQLite 单写者）。
    """

    if not scope or not key:
        raise AppError(ErrorCode.INVALID_REQUEST, "scope 与 key 不能为空")
    if not isinstance(limit, int) or limit <= 0:
        raise AppError(ErrorCode.INVALID_REQUEST, "limit 必须是正整数")
    if not isinstance(window_seconds, int) or window_seconds <= 0:
        raise AppError(ErrorCode.INVALID_REQUEST, "window_seconds 必须是正整数")

    now = int(now_epoch)
    window_start = now // window_seconds * window_seconds

    # 单条 UPSERT 完成“行不存在则插入 1，否则条件自增”，避免任何异常污染调用方事务。
    stmt = (
        upsert_insert(db, RateLimitRow)
        .values(
            id=new_id(),
            scope=scope,
            key=key,
            window_start=window_start,
            count=1,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=["scope", "key", "window_start"],
            set_={"count": RateLimitRow.count + 1, "updated_at": now},
            where=(RateLimitRow.count < limit),
        )
        .returning(RateLimitRow.count)
    )
    granted = db.execute(stmt).scalar_one_or_none()
    return granted is not None


CHANNEL_STATE_ID = "login-email"


def record_channel_state(
    db: Session,
    *,
    channel: str,
    detail: str = "",
    now_epoch: int,
) -> None:
    """记录登录邮件通道**最近一次真实投递结果**（第 67 批补充）。

    ``channel`` 取投递方式：``email`` / ``proxy`` / ``smtp`` / ``logs``。写失败不应
    影响登录，所以调用方（``core.auth``）用 try/except 包住，这里只负责落库。
    """

    if not channel:
        raise AppError(ErrorCode.INVALID_REQUEST, "channel 不能为空")
    row = db.get(AuthChannelStateRow, CHANNEL_STATE_ID)
    if row is None:
        row = AuthChannelStateRow(
            id=CHANNEL_STATE_ID,
            channel=channel,
            detail=(detail or "")[:200],
            updated_at=int(now_epoch),
        )
        db.add(row)
    else:
        row.channel = channel
        row.detail = (detail or "")[:200]
        row.updated_at = int(now_epoch)
    db.flush()


def get_channel_state(db: Session) -> AuthChannelStateRow | None:
    """读取最近一次真实投递结果；从未发过信返回 None。"""

    return db.get(AuthChannelStateRow, CHANNEL_STATE_ID)


def prune_expired_codes(db: Session, *, now_epoch: int, limit: int = 2000) -> int:
    """删除已过期的一次性验证码，返回删除行数。

    验证码 10 分钟过期，过期后 ``verify_code`` 不会再读它；不清理时每次登录都会留一行。
    只删 ``expires_at < now_epoch`` 的行，未过期（含刚签发）的一行不动。
    """

    cutoff = int(now_epoch)
    result = db.execute(
        delete(AuthCodeRow)
        .where(
            AuthCodeRow.id.in_(
                select(AuthCodeRow.id)
                .where(AuthCodeRow.expires_at < cutoff)
                .limit(max(1, int(limit)))
            )
        )
    )
    return int(result.rowcount or 0)
