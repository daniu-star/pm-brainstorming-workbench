"""公开报告链接：所有者生成签名链接，访客凭链接只读查看报告。

设计取舍（第 41 批 + 第 157 批 A7）：

* **令牌无状态 + 登记可撤销**：令牌 = HMAC 签名（session_id + audit_id + 过期时间），
  签名密钥用独立的 ``PUBLIC_REPORT_SECRET``，未配置时从 ``AUTH_SECRET_KEY`` 派生报告专用
  子密钥（域分离，不复用登录 Cookie 的原始密钥）；另在 ``report_links`` 表登记 token_hash 与撤销时间。
  生成新链接时旧的未撤销链接自动失效；所有者可显式撤销。本表上线前签发的历史令牌
  没有登记行，保持兼容（仍靠 30 天过期兜底）。
* **只读、最小暴露**：返回的审计快照剔除 ``questions``（含提问/回答/推理）、
  ``active_question_id``、``pending_continuation``、``close_requested``、
  ``closing_control_id``、``last_error_*`` 等内部字段，只保留报告页真正渲染的区块。
* 过期 / 已撤销用 ``INVALID_REQUEST`` + 明确文案，前端据此提示让所有者重新生成。
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import re
import secrets
import time

from fastapi import APIRouter, Request
from sqlalchemy import select, update

from api.v2 import common
from core.config import settings
from domain.contracts import AuditStatus, new_id, utc_now_iso
from domain.errors import AppError, ErrorCode
from repositories.database import SessionRow
from repositories.database_schema import ReportLinkRow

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

#: 只有「已完成」的审计才有可公开的结论。失败 / 取消的审计没有报告可读，
#: 给它们签链接只会把内部失败现场暴露给访客。
_FINISHED_STATUSES = {AuditStatus.completed.value}

#: 未配置独立密钥时的域分离标签：即使登录密钥（AUTH_SECRET_KEY）被复用，
#: 也不能直接拿它伪造公开报告链接。
_PUBLIC_REPORT_KEY_DOMAIN = b"pm-brainstorm:public-report-token:v1"


_MIN_SIGNING_KEY_LEN = 32

#: 32 位十六进制内部 ID（会话 / 审计 / 问题 / 消息）。公开页是给同事看的，
#: 不能把数据库主键带出去——四份实测报告里都出现过 ``report.audit_id`` 与正文里的裸 ID。
_HEX_ID_RE = re.compile(r"(?<![0-9a-zA-Z/])[0-9a-f]{32}(?![0-9a-zA-Z/])")

#: 只对内部有意义的键，公开页直接剔除（正文里的同类字符串由 :func:`_scrub_ids` 清掉）。
_PRIVATE_KEYS = frozenset({"audit_id", "session_id", "asked_question_ids", "answered_question_ids"})


def _scrub_ids(value):
    """递归清除内部 ID：字符串里出现就删，命中过的字符串顺带收掉多余空格。"""

    if isinstance(value, str):
        cleaned = _HEX_ID_RE.sub("", value)
        if cleaned == value:
            return value
        return re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    if isinstance(value, list):
        return [_scrub_ids(item) for item in value]
    if isinstance(value, dict):
        return {key: _scrub_ids(item) for key, item in value.items() if key not in _PRIVATE_KEYS}
    return value


def _signing_keys() -> list[bytes]:
    """按优先级返回可用于校验的签名密钥列表（首个为签发密钥）。

    1. 显式配置 ``PUBLIC_REPORT_SECRET`` 时**只用它**，与登录 Cookie 的
       ``AUTH_SECRET_KEY`` 完全隔离；
    2. 未配置时从 ``AUTH_SECRET_KEY`` 派生报告专用子密钥（HMAC 域分离），
       不直接拿登录密钥签报告链接；
    3. 兼容历史：未配独立密钥时，旧链接是用原始 ``AUTH_SECRET_KEY`` 签的，
       验证时额外接受它（不会用于签发新链接）。
    **绝不使用内置兜底串**：``/api/v2/public/`` 是免登录前缀，只要漏配密钥，
    任何人都能用公开硬编码串签出合法令牌、读取任意报告。
    """
    explicit = (settings.public_report_secret or "").strip()
    if len(explicit) >= _MIN_SIGNING_KEY_LEN:
        return [explicit.encode("utf-8")]
    fallback = (settings.auth_secret_key or "").strip()
    if len(fallback) < _MIN_SIGNING_KEY_LEN:
        raise AppError(ErrorCode.INTERNAL, "公开报告链接未配置签名密钥，请联系管理员")
    raw = fallback.encode("utf-8")
    derived = hmac.new(raw, _PUBLIC_REPORT_KEY_DOMAIN, hashlib.sha256).digest()
    return [derived, raw]


def _signing_key() -> bytes:
    """签发新令牌使用的密钥（列表中的首个）。"""

    return _signing_keys()[0]


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def issue_token(session_id: str, audit_id: str, *, expires_at: int | None = None) -> tuple[str, int]:
    """生成 ``payload.signature`` 形式的令牌，返回 (token, 过期秒级时间戳)。

    载荷带随机 nonce：同一秒内反复生成也不会得到相同令牌，撤销/重签互不覆盖。
    """

    expires = int(expires_at if expires_at is not None else time.time() + LINK_TTL_SECONDS)
    nonce = secrets.token_hex(8)
    payload = f"{session_id}:{audit_id}:{expires}:{nonce}".encode("utf-8")
    signature = hmac.new(_signing_key(), payload, hashlib.sha256).digest()
    return f"{_b64encode(payload)}.{_b64encode(signature)}", expires


def verify_token(token: str) -> tuple[str, str, int]:
    """校验令牌；成功返回 (session_id, audit_id, expires_at)。

    签名不符一律 ``NOT_FOUND``：不给伪造者「签名对不对」的额外信息。
    兼容本批之前签发的三段式载荷（无 nonce）。
    """

    try:
        payload_part, signature_part = token.split(".", 1)
        payload = _b64decode(payload_part)
        supplied = _b64decode(signature_part)
    except (ValueError, binascii.Error):
        raise AppError(ErrorCode.NOT_FOUND, "分享链接无效") from None

    if not any(
        hmac.compare_digest(hmac.new(key, payload, hashlib.sha256).digest(), supplied)
        for key in _signing_keys()
    ):
        raise AppError(ErrorCode.NOT_FOUND, "分享链接无效")

    try:
        parts = payload.decode("utf-8").split(":")
        if len(parts) not in (3, 4):
            raise ValueError("unexpected token payload")
        session_id, audit_id, expires_text = parts[0], parts[1], parts[2]
        expires_at = int(expires_text)
    except (UnicodeDecodeError, ValueError):
        raise AppError(ErrorCode.NOT_FOUND, "分享链接无效") from None

    if expires_at < int(time.time()):
        raise AppError(ErrorCode.INVALID_REQUEST, "分享链接已过期，请让会话所有者重新生成")

    return session_id, audit_id, expires_at


def _token_hash(token: str) -> str:
    """令牌哈希（库里只存哈希，不存明文令牌）。"""

    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _public_snapshot(db, audit) -> dict:
    audit_report = common.repo("audit_report")
    dumped = audit_report.audit_to_snapshot(db, audit).model_dump(mode="json")
    snapshot = {name: dumped.get(name) for name in _PUBLIC_FIELDS}
    return _scrub_ids(snapshot)


def _revoke_open_links(db, session_id: str, now_iso: str) -> int:
    """把会话下所有未撤销的公开链接标记为已撤销，返回命中行数。"""

    result = db.execute(
        update(ReportLinkRow)
        .where(ReportLinkRow.session_id == session_id, ReportLinkRow.revoked_at.is_(None))
        .values(revoked_at=now_iso)
    )
    db.flush()
    return int(result.rowcount or 0)


@router.post("/sessions/{session_id}/report-link", status_code=201)
def create_report_link(session_id: str, request: Request):
    """所有者给自己已完成的审计生成一个只读公开链接。

    同一会话重新生成会作废旧的未撤销链接（旧链接从此 4xx，避免链接越攒越多、越撤越乱）。
    """

    user_email = common.require_user(request)
    now_iso = utc_now_iso()
    with common.open_db() as db:
        session = common.require_session_owner(db, session_id, user_email)
        audit = common.repo("audit_repo").latest_audit_for_session(db, session.id)
        if audit is None:
            raise AppError(ErrorCode.NOT_FOUND, "这个会话还没有审计记录")
        if audit.status not in _FINISHED_STATUSES:
            raise AppError(ErrorCode.INVALID_REQUEST, "审计还没结束，结束后才能生成报告链接")

        _revoke_open_links(db, session.id, now_iso)
        token, expires_at = issue_token(session.id, audit.id)
        link_id = new_id()
        db.add(
            ReportLinkRow(
                id=link_id,
                session_id=session.id,
                audit_id=audit.id,
                token_hash=_token_hash(token),
                owner_email=user_email,
                created_at=now_iso,
                expires_at=int(expires_at),
                revoked_at=None,
            )
        )
        db.flush()
        product_version = int(getattr(audit, "product_version", 1) or 1)
        audit_version = int(getattr(audit, "audit_version", 1) or 1)

    return {
        "link_id": link_id,
        "token": token,
        "path": f"/r/{token}",
        "expires_at": expires_at,
        "product_version": product_version,
        "audit_version": audit_version,
    }


@router.delete("/sessions/{session_id}/report-link")
def revoke_report_link(session_id: str, request: Request):
    """所有者撤销该会话的全部公开链接（旧链接立即失效）。"""

    user_email = common.require_user(request)
    now_iso = utc_now_iso()
    with common.open_db() as db:
        session = common.require_session_owner(db, session_id, user_email)
        revoked = _revoke_open_links(db, session.id, now_iso)

    return {"revoked": revoked, "revoked_at": now_iso}


@router.get("/public/reports/{token}")
def read_public_report(token: str):
    """访客读取：不要求登录，不返回问答原文与任何账号信息。"""

    session_id, audit_id, expires_at = verify_token(token)
    with common.open_db() as db:
        link = db.execute(
            select(ReportLinkRow).where(ReportLinkRow.token_hash == _token_hash(token))
        ).scalar_one_or_none()
        if link is not None:
            if link.revoked_at:
                raise AppError(ErrorCode.INVALID_REQUEST, "分享链接已撤销，请让会话所有者重新生成")
            if link.session_id != session_id or link.audit_id != audit_id:
                raise AppError(ErrorCode.NOT_FOUND, "报告不存在")

        audit_repo = common.repo("audit_repo")
        audit = audit_repo.get_audit(db, audit_id)
        if audit is None or audit.session_id != session_id:
            raise AppError(ErrorCode.NOT_FOUND, "报告不存在")
        session = db.get(SessionRow, session_id)
        if session is None or getattr(session, "deleted_at", None):
            raise AppError(ErrorCode.NOT_FOUND, "报告不存在")

        payload = _public_snapshot(db, audit)
        # 议题本身是分享的意义所在：只给结论不给议题，收件人不知道这份报告在审什么。
        problem_statement = getattr(session, "problem_statement", "") or ""

    return {
        "audit": payload,
        "problem_statement": _scrub_ids(problem_statement).strip(),
        "expires_at": expires_at,
    }


__all__ = ["router", "issue_token", "verify_token", "LINK_TTL_SECONDS"]
