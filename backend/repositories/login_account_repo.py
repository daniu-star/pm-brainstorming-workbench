"""应用内自助账号：站长开通、成员各用各的密码登录。

为什么要这层而不是继续用 ``AUTH_PASSWORD_EMAIL``：

* 环境变量是「部署时写死」的，改一次要重启服务、还可能手抖写错整站登不上；
* 交付场景里同事是陆续加入的，每次加人都去改部署变量不现实；
* 每个账号一份 pbkdf2 哈希，彼此不知道对方密码，也比共享一个密码更安全。

边界：本表只管「能不能登录」，不授予任何会话/组权限——登录后的身份仍是邮箱，
会话归属、共享、成员组全部按邮箱走既有链路，不需要改动。
"""

from __future__ import annotations

from sqlalchemy import delete, select

from domain.errors import AppError, ErrorCode
from repositories.database import LoginAccountRow

MAX_DISPLAY_NAME = 40
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
MAX_ACCOUNTS = 50


def _now_iso() -> str:
    from domain.contracts import utc_now_iso

    return utc_now_iso()


def _normalize_email(raw: object) -> str:
    from core.auth import normalize_email

    return normalize_email(raw)


def get_account(db, email: object) -> LoginAccountRow | None:
    normalized = _normalize_email(email)
    return db.execute(
        select(LoginAccountRow).where(LoginAccountRow.email == normalized)
    ).scalar_one_or_none()


def list_accounts(db) -> list[LoginAccountRow]:
    rows = db.execute(select(LoginAccountRow).order_by(LoginAccountRow.created_at)).scalars().all()
    return list(rows)


def count_accounts(db) -> int:
    return len(list_accounts(db))


def create_account(
    db,
    *,
    email: object,
    password: object,
    created_by: object,
    display_name: object | None = None,
) -> LoginAccountRow:
    from core.auth import hash_password

    normalized = _normalize_email(email)
    secret = str(password or "")
    if len(secret) < MIN_PASSWORD_LENGTH:
        raise AppError(ErrorCode.INVALID_REQUEST, f"密码至少 {MIN_PASSWORD_LENGTH} 位")
    if len(secret) > MAX_PASSWORD_LENGTH:
        raise AppError(ErrorCode.INVALID_REQUEST, f"密码最多 {MAX_PASSWORD_LENGTH} 位")
    if get_account(db, normalized) is not None:
        raise AppError(ErrorCode.INVALID_REQUEST, "该邮箱已经开通过账号")
    if count_accounts(db) >= MAX_ACCOUNTS:
        raise AppError(ErrorCode.INVALID_REQUEST, f"账号数量已达上限 {MAX_ACCOUNTS} 个")
    label = " ".join(str(display_name or "").split())
    if len(label) > MAX_DISPLAY_NAME:
        label = label[:MAX_DISPLAY_NAME]
    now = _now_iso()
    row = LoginAccountRow(
        email=normalized,
        password_hash=hash_password(secret),
        display_name=label or None,
        created_by=_normalize_email(created_by),
        created_at=now,
        updated_at=now,
        disabled=0,
        last_login_at=None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def set_password(db, email: object, password: object) -> LoginAccountRow:
    from core.auth import hash_password

    row = get_account(db, email)
    if row is None:
        raise AppError(ErrorCode.NOT_FOUND, "账号不存在")
    secret = str(password or "")
    if len(secret) < MIN_PASSWORD_LENGTH:
        raise AppError(ErrorCode.INVALID_REQUEST, f"密码至少 {MIN_PASSWORD_LENGTH} 位")
    if len(secret) > MAX_PASSWORD_LENGTH:
        raise AppError(ErrorCode.INVALID_REQUEST, f"密码最多 {MAX_PASSWORD_LENGTH} 位")
    row.password_hash = hash_password(secret)
    row.updated_at = _now_iso()
    db.commit()
    db.refresh(row)
    return row


def set_disabled(db, email: object, disabled: bool) -> LoginAccountRow:
    row = get_account(db, email)
    if row is None:
        raise AppError(ErrorCode.NOT_FOUND, "账号不存在")
    row.disabled = 1 if disabled else 0
    row.updated_at = _now_iso()
    db.commit()
    db.refresh(row)
    return row


def delete_account(db, email: object) -> None:
    row = get_account(db, email)
    if row is None:
        raise AppError(ErrorCode.NOT_FOUND, "账号不存在")
    db.execute(delete(LoginAccountRow).where(LoginAccountRow.email == row.email))
    db.commit()


def touch_login(db, email: object) -> None:
    row = get_account(db, email)
    if row is None:
        return
    row.last_login_at = _now_iso()
    db.commit()


def verify_account_password(password: str, email: object) -> str | None:
    """校验「账号密码」并返回登录邮箱；账号不存在/停用/密码错一律返回 None。

    数据库不可用时返回 None 而不是抛错：登录入口宁可让用户看到「邮箱或密码不正确」，
    也不能因为账号表读不到就把密码登录整个打挂。
    """

    from core.auth import verify_password_hash
    from repositories import database as database_module

    try:
        with database_module.session_scope() as db:
            row = get_account(db, email)
            if row is None or int(row.disabled or 0) != 0:
                return None
            if not verify_password_hash(password, row.password_hash):
                return None
            touch_login(db, row.email)
            return row.email
    except Exception:  # noqa: BLE001 - 账号表故障时退化为「登录失败」，不抛 500
        import logging

        logging.getLogger(__name__).warning("账号密码校验失败（数据库异常）", exc_info=True)
        return None


def account_login_available() -> bool:
    """存在可用账号（用于决定登录页是否显示密码方式）。"""

    from repositories import database as database_module

    try:
        with database_module.session_scope() as db:
            return count_accounts(db) > 0
    except Exception:  # noqa: BLE001 - 表尚未建立或数据库不可用时视为不可用
        import logging

        logging.getLogger(__name__).warning("账号表不可用，登录页按「未开通账号」处理", exc_info=True)
        return False
