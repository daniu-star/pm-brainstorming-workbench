"""应用内账号：站长在设置页开通成员账号，成员用「邮箱 + 自己的密码」登录。

权限口径（与全站一致）：只有站长能管理账号。站长的定义是 ``AUTH_PASSWORD_EMAIL``
里的第一个邮箱——它同时是部署变量里唯一可用的「超级管理员」；本表里的成员账号
只能登录，不能互相管理，也不改任何会话/共享权限。

为什么不发邀请链接：邮件通道在容器平台被封（``email_delivery: logs``），邀请链接
只能靠站长手动转发，反而更绕。由站长设初始密码、成员首次登录后自行改密码，
是目前最省步骤的一条路。
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from api.v2 import common
from core.auth import password_login_emails
from domain.contracts import LoginAccountCreatePayload, LoginAccountUpdatePayload
from domain.errors import AppError, ErrorCode

router = APIRouter(tags=["v2-accounts"])


def _owner_email() -> str:
    """站长邮箱：``AUTH_PASSWORD_EMAIL`` 的第一个。"""

    emails = password_login_emails()
    if not emails:
        raise AppError(
            ErrorCode.FORBIDDEN,
            "尚未配置站长账号（需要 AUTH_PASSWORD_EMAIL），无法管理账号",
        )
    return emails[0]


def _require_owner(request: Request) -> str:
    user_email = common.require_user(request)
    owner = _owner_email()
    if user_email != owner:
        raise AppError(ErrorCode.FORBIDDEN, "只有站长可以管理账号")
    return user_email


def _repo():
    return common.repo("login_account_repo")


def _view(row) -> dict:
    return {
        "email": row.email,
        "display_name": row.display_name or "",
        "disabled": bool(row.disabled),
        "created_by": row.created_by,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "last_login_at": row.last_login_at or "",
        "is_owner": False,
    }


@router.get("/accounts")
def list_accounts(request: Request):
    """站长视角：站长本人（来自部署变量）+ 已开通的成员账号。"""

    owner = _require_owner(request)
    with common.open_db() as db:
        rows = _repo().list_accounts(db)
        items = [_view(row) for row in rows]
    items.insert(
        0,
        {
            "email": owner,
            "display_name": "站长",
            "disabled": False,
            "created_by": "",
            "created_at": "",
            "updated_at": "",
            "last_login_at": "",
            "is_owner": True,
        },
    )
    return {"items": items}


@router.post("/accounts", status_code=201)
def create_account(body: LoginAccountCreatePayload, request: Request):
    """开通一个成员账号（邮箱 + 初始密码）。"""

    owner = _require_owner(request)
    with common.open_db() as db:
        row = _repo().create_account(
            db,
            email=body.email,
            password=body.password,
            created_by=owner,
            display_name=body.display_name,
        )
        payload = _view(row)
    return JSONResponse(status_code=201, content=payload)


@router.patch("/accounts/{email}")
def update_account(email: str, body: LoginAccountUpdatePayload, request: Request):
    """改密码或停用/启用账号。"""

    _require_owner(request)
    with common.open_db() as db:
        repo = _repo()
        if body.password is not None:
            row = repo.set_password(db, email, body.password)
        elif body.disabled is not None:
            row = repo.set_disabled(db, email, bool(body.disabled))
        else:
            raise AppError(ErrorCode.INVALID_REQUEST, "需要提供 password 或 disabled")
        payload = _view(row)
    return payload


@router.delete("/accounts/{email}")
def delete_account(email: str, request: Request):
    _require_owner(request)
    with common.open_db() as db:
        _repo().delete_account(db, email)
    return {"deleted": True}
