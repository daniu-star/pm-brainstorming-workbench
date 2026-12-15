"""公开报告链接：所有者生成签名链接，访客凭链接只读查看报告。

设计取舍（第 41 批）：

* **不做数据库迁移**：链接 = HMAC 签名令牌（session_id + audit_id + 过期时间），
  签名密钥复用 ``AUTH_SECRET_KEY``。好处是前端一上线即可用、可随时回滚；
  代价是无法逐个撤销，只能靠 30 天过期 —— 报告正文本身不含账号与问答原文。
* **只读、最小暴露**：返回的审计快照剔除 ``questions``（含提问/回答/推理）、
  ``active_question_id``、``pending_continuation``、``close_requested``、
  ``closing_control_id``、``last_error_*`` 等内部字段，只保留报告页真正渲染的区块。
* 过期用 ``INVALID_REQUEST`` + 明确文案，前端据此提示让所有者重新生成。
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import time

from fastapi import APIRouter, Request

from api.v2 import common
from core.config import settings
from domain.contracts import AuditStatus
from domain.errors import AppError, ErrorCode
from repositories.database import SessionRow

router = APIRouter(tags=["v2-public-reports"])

#: 链接有效期：30 天。周会把链接发给同事时够用，过期后所有者重新生成即可。
LINK_TTL_SECONDS = 30 * 24 * 60 * 60

#: 报告阅读页需要保留的快照字段（白名单，避免以后新增的内部字段被顺手带出去）。
_PUBLIC_FIELDS = (
    "id",
    "product_version",
    "audit_version",
    "status",
    "question_count",
    "end_reason",
    "dimension_states",
    "report",
    "created_at",
    "updated_at",
)

_FINISHED_STATUSES = {
    AuditStatus.completed.value,
    AuditStatus.failed.value,
    AuditStatus.cancelled.value,
}


_MIN_SIGNING_KEY_LEN = 32


def _signing_key() -> bytes:
    """公开报告令牌的签名密钥。

    优先用独立的 ``PUBLIC_REPORT_SECRET``（与登录 Cookie 的 AUTH_SECRET_KEY 域分离），
    未配置时回退 AUTH_SECRET_KEY。**绝不使用内置兜底串**：``/api/v2/public/`` 是免登录
    前缀，只要漏配密钥，任何人都能用公开硬编码串签出合法令牌、读取任意报告。
    """
    secret = (settings.public_report_secret or settings.auth_secret_key or "").strip()
    if len(secret) < _MIN_SIGNING_KEY_LEN:
        raise AppError(ErrorCode.INTERNAL, "公开报告链接未配置签名密钥，请联系管理员")
    return secret.encode("utf-8")


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def issue_token(session_id: str, audit_id: str, *, expires_at: int | None = None) -> tuple[str, int]:
    """生成 ``payload.signature`` 形式的令牌，返回 (token, 过期秒级时间戳)。"""

    expires = int(expires_at if expires_at is not None else time.time() + LINK_TTL_SECONDS)
    payload = f"{session_id}:{audit_id}:{expires}".encode("utf-8")
    signature = hmac.new(_signing_key(), payload, hashlib.sha256).digest()
    return f"{_b64encode(payload)}.{_b64encode(signature)}", expires


def verify_token(token: str) -> tuple[str, str, int]:
    """校验令牌；成功返回 (session_id, audit_id, expires_at)。

    签名不符一律 ``NOT_FOUND``：不给伪造者「签名对不对」的额外信息。
    """

    try:
        payload_part, signature_part = token.split(".", 1)
        payload = _b64decode(payload_part)
        supplied = _b64decode(signature_part)
    except (ValueError, binascii.Error):
        raise AppError(ErrorCode.NOT_FOUND, "分享链接无效") from None

    expected = hmac.new(_signing_key(), payload, hashlib.sha256).digest()
    if not hmac.compare_digest(expected, supplied):
        raise AppError(ErrorCode.NOT_FOUND, "分享链接无效")

    try:
        session_id, audit_id, expires_text = payload.decode("utf-8").split(":")
        expires_at = int(expires_text)
    except (UnicodeDecodeError, ValueError):
        raise AppError(ErrorCode.NOT_FOUND, "分享链接无效") from None

    if expires_at < int(time.time()):
        raise AppError(ErrorCode.INVALID_REQUEST, "分享链接已过期，请让会话所有者重新生成")

    return session_id, audit_id, expires_at


def _public_snapshot(db, audit) -> dict:
    audit_report = common.repo("audit_report")
    dumped = audit_report.audit_to_snapshot(db, audit).model_dump(mode="json")
    return {name: dumped.get(name) for name in _PUBLIC_FIELDS}


@router.post("/sessions/{session_id}/report-link", status_code=201)
def create_report_link(session_id: str, request: Request):
    """所有者给自己已完成的审计生成一个只读公开链接。"""

    user_email = common.require_user(request)
    with common.open_db() as db:
        session = common.require_session_owner(db, session_id, user_email)
        audit = common.repo("audit_repo").latest_audit_for_session(db, session.id)
        if audit is None:
            raise AppError(ErrorCode.NOT_FOUND, "这个会话还没有审计记录")
        if audit.status not in _FINISHED_STATUSES:
            raise AppError(ErrorCode.INVALID_REQUEST, "审计还没结束，结束后才能生成报告链接")

        token, expires_at = issue_token(session.id, audit.id)
        product_version = int(getattr(audit, "product_version", 1) or 1)
        audit_version = int(getattr(audit, "audit_version", 1) or 1)

    return {
        "token": token,
        "path": f"/r/{token}",
        "expires_at": expires_at,
        "product_version": product_version,
        "audit_version": audit_version,
    }


@router.get("/public/reports/{token}")
def read_public_report(token: str):
    """访客读取：不要求登录，不返回问答原文与任何账号信息。"""

    session_id, audit_id, expires_at = verify_token(token)
    with common.open_db() as db:
        audit_repo = common.repo("audit_repo")
        audit = audit_repo.get_audit(db, audit_id)
        if audit is None or audit.session_id != session_id:
            raise AppError(ErrorCode.NOT_FOUND, "报告不存在")
        session = db.get(SessionRow, session_id)
        if session is None or getattr(session, "deleted_at", None):
            raise AppError(ErrorCode.NOT_FOUND, "报告不存在")

        payload = _public_snapshot(db, audit)

    return {"audit": payload, "expires_at": expires_at}


__all__ = ["router", "issue_token", "verify_token", "LINK_TTL_SECONDS"]
