"""会话共享 / 成员权限 仓储（由 session_repo 拆出，PRD §5.2）。

共享只按 ``(session_id, member_email)`` 唯一登记，角色取 viewer/editor；
列表查询覆盖「我拥有的」与「共享给我的」两侧。
"""

from __future__ import annotations

from domain.contracts import utc_now_iso

from domain.errors import (
    AppError,
    ErrorCode,
)

from repositories.database import (
    SessionRow,
    SessionShareRow,
)

from repositories.session_common import (
    SESSION_ROLE_OWNER,
    SESSION_SHARE_ROLES,
)

from sqlalchemy import (
    or_,
    select,
)


def session_role(db, session: SessionRow, email: str) -> str | None:
    """该账号在会话里的角色：owner / editor / viewer；无权限返回 None。"""

    if not email:
        return None
    if session.owner_email == email:
        return SESSION_ROLE_OWNER
    row = db.get(SessionShareRow, (session.id, email))
    return None if row is None else str(row.role)


def list_session_shares(db, session_id: str) -> list[SessionShareRow]:
    stmt = (
        select(SessionShareRow)
        .where(SessionShareRow.session_id == session_id)
        .order_by(SessionShareRow.created_at.asc())
    )
    return list(db.execute(stmt).scalars())


def add_session_share(
    db,
    session: SessionRow,
    *,
    email: str,
    role: str,
    created_by: str,
    now_iso: str | None = None,
) -> SessionShareRow:
    from core.auth import normalize_email  # 局部导入：避免仓储层与认证模块的启动顺序耦合

    normalized = normalize_email(email)
    if normalized == session.owner_email:
        raise AppError(ErrorCode.INVALID_REQUEST, "不能把会话共享给会话所有者本人")
    if role not in SESSION_SHARE_ROLES:
        raise AppError(ErrorCode.INVALID_REQUEST, "共享角色必须是 viewer 或 editor")
    existing = db.get(SessionShareRow, (session.id, normalized))
    if existing is not None:
        existing.role = role
        return existing
    row = SessionShareRow(
        session_id=session.id,
        shared_with_email=normalized,
        role=role,
        created_by=created_by,
        created_at=now_iso or utc_now_iso(),
    )
    db.add(row)
    db.flush()
    return row


def remove_session_share(db, session_id: str, email: str) -> bool:
    row = db.get(SessionShareRow, (session_id, email))
    if row is None:
        return False
    db.delete(row)
    db.flush()
    return True



def list_sessions(
    db,
    owner_email: str,
    *,
    cursor: str | None = None,
    limit: int = 20,
    include_deleted: bool = False,
) -> tuple[list[SessionRow], str | None]:
    """按 (updated_at DESC, id DESC) 稳定排序；cursor 为上一页最后一条 id。"""

    limit = max(1, min(int(limit), 100))
    shared_ids = select(SessionShareRow.session_id).where(
        SessionShareRow.shared_with_email == owner_email
    )
    stmt = select(SessionRow).where(
        or_(SessionRow.owner_email == owner_email, SessionRow.id.in_(shared_ids))
    )
    if not include_deleted:
        stmt = stmt.where(SessionRow.deleted_at.is_(None))
    if cursor:
        anchor = db.get(SessionRow, cursor)
        if anchor is not None:
            # 严格稳定：先按 updated_at 降序，再按 id 降序
            stmt = stmt.where(
                (SessionRow.updated_at < anchor.updated_at)
                | (
                    (SessionRow.updated_at == anchor.updated_at)
                    & (SessionRow.id < anchor.id)
                )
            )
    stmt = stmt.order_by(SessionRow.updated_at.desc(), SessionRow.id.desc()).limit(limit + 1)
    rows = list(db.execute(stmt).scalars().all())
    next_cursor = rows[limit].id if len(rows) > limit else None
    return rows[:limit], next_cursor



def list_owned_sessions(db, owner_email: str, *, limit: int = 50) -> list[SessionRow]:
    """我创建的会话（未删除），按最近更新排序（第 39 批统一权限页用）。"""

    limit = max(1, min(int(limit), 100))
    stmt = (
        select(SessionRow)
        .where(
            SessionRow.owner_email == owner_email,
            SessionRow.deleted_at.is_(None),
        )
        .order_by(SessionRow.updated_at.desc(), SessionRow.id.desc())
        .limit(limit)
    )
    return list(db.execute(stmt).scalars().all())


def list_incoming_shares(
    db, email: str, *, limit: int = 50
) -> list[tuple[SessionRow, str]]:
    """别人共享给我的会话 + 我在其中的角色（第 39 批统一权限页用）。"""

    limit = max(1, min(int(limit), 100))
    stmt = (
        select(SessionRow, SessionShareRow.role)
        .join(SessionShareRow, SessionShareRow.session_id == SessionRow.id)
        .where(
            SessionShareRow.shared_with_email == email,
            SessionRow.deleted_at.is_(None),
        )
        .order_by(SessionRow.updated_at.desc(), SessionRow.id.desc())
        .limit(limit)
    )
    return [(row, str(role)) for row, role in db.execute(stmt).all()]


def shares_by_session(db, session_ids: list[str]) -> dict[str, list[SessionShareRow]]:
    """批量取共享行，避免「每个会话一次查询」的 N+1。"""

    if not session_ids:
        return {}
    stmt = (
        select(SessionShareRow)
        .where(SessionShareRow.session_id.in_(session_ids))
        .order_by(SessionShareRow.created_at.asc())
    )
    grouped: dict[str, list[SessionShareRow]] = {}
    for row in db.execute(stmt).scalars().all():
        grouped.setdefault(row.session_id, []).append(row)
    return grouped
