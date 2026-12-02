import asyncio
import logging
import re
import smtplib
import socket
import ssl

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from core.auth import (
    AuthConfigurationError,
    AuthRateLimitError,
    check_password_rate_limit,
    check_send_rate_limit,
    create_session_token,
    issue_verification_code_with_delivery,
    normalize_email,
    password_login_emails,
    password_login_is_configured,
    verify_admin_password,
    verify_email_code,
    verify_session_token,
)
from core.config import settings

logger = logging.getLogger(__name__)


router = APIRouter(prefix="/api/auth", tags=["auth"])


class EmailCodeRequest(BaseModel):
    email: str


class PasswordLoginRequest(BaseModel):
    password: str


def _set_session_cookie(response: Response, email: str) -> None:
    """登录成功后统一写入签名 Cookie（验证码登录与密码登录共用）。"""

    token = create_session_token(email)
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token,
        max_age=settings.auth_session_days * 24 * 60 * 60,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite=settings.auth_cookie_samesite,
        domain=settings.auth_cookie_domain or None,
        path="/",
    )


class EmailCodeVerifyRequest(BaseModel):
    email: str
    code: str


@router.post("/email/code")
async def send_email_code(payload: EmailCodeRequest, request: Request):
    client_ip = request.client.host if request.client else "unknown"
    try:
        email = normalize_email(payload.email)
        # IP 维度限流：每 IP 10 次/小时，全局 30 次/分钟（B035）。
        check_send_rate_limit(client_ip, email)
        retry_after, delivery = await asyncio.to_thread(issue_verification_code_with_delivery, email)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except AuthRateLimitError as exc:
        # 从限流文案中解析等待秒数，供前端启动冷却倒计时（B120）。
        match = re.search(r"\d+", str(exc))
        wait_seconds = int(match.group()) if match else 60
        raise HTTPException(
            status_code=429,
            detail={"message": str(exc), "retry_after": wait_seconds},
        ) from exc
    except AuthConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except smtplib.SMTPAuthenticationError as exc:
        logger.error("SMTP 认证失败，请检查授权码配置：%s", exc.smtp_error)
        raise HTTPException(status_code=503, detail="邮件服务认证失败，请联系管理员") from exc
    except smtplib.SMTPRecipientsRefused as exc:
        logger.warning("SMTP 收件人被拒收：%s", exc.recipients)
        raise HTTPException(status_code=422, detail="目标邮箱拒收邮件，请确认邮箱地址有效") from exc
    except (socket.timeout, ConnectionError) as exc:
        logger.warning("SMTP 连接超时/失败：%s", type(exc).__name__)
        raise HTTPException(status_code=504, detail="邮件服务连接超时，请稍后重试") from exc
    except ssl.SSLError as exc:
        logger.warning("SMTP SSL 握手失败：%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="邮件服务安全连接失败，请稍后重试") from exc
    except (smtplib.SMTPException, OSError) as exc:
        logger.warning("SMTP 发送失败：%s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="验证码邮件发送失败，请检查 SMTP 配置") from exc

    response: dict = {"ok": True, "retry_after": retry_after, "delivery": delivery}
    if delivery == "logs":
        # 邮件通道不可用时的兜底：验证码已写进服务日志，由平台所有者转达。
        response["message"] = (
            "本站没有可用的邮件通道，验证码已写入服务日志（仅平台所有者可见）。"
            "更省事的办法是改用「管理员密码登录」。"
        )
        response["hint"] = "password_login_available" if password_login_is_configured() else "read_space_logs"
    return response


@router.get("/methods")
async def auth_methods():
    """告诉前端有哪些登录方式，以及邮件通道当前是否可用（第 67 批）。

    前端据此决定默认展示哪种登录方式：容器平台封掉 SMTP 时（``email_delivery``
    为 ``logs``），默认引导用户用管理员密码登录，而不是先发一封发不出去的邮件。
    """

    from core.auth import smtp_is_configured

    smtp_ready = smtp_is_configured() or bool((settings.email_proxy_url or "").strip())
    return {
        "email_code": True,
        "password": password_login_is_configured(),
        "password_emails": password_login_emails() if password_login_is_configured() else [],
        "smtp_configured": smtp_ready,
        "email_delivery": "email" if smtp_ready else ("logs" if settings.auth_code_log_fallback else "unavailable"),
        "log_fallback": settings.auth_code_log_fallback,
    }


@router.post("/password")
async def password_login(payload: PasswordLoginRequest, request: Request, response: Response):
    """管理员密码登录：任何邮件通道都不可用时的兜底登录方式（第 67 批）。

    只允许 ``AUTH_PASSWORD_EMAIL`` 里列出的邮箱，会话身份固定绑定该邮箱——
    不能用别的邮箱「冒充」已有工作区。
    """

    if not password_login_is_configured():
        raise HTTPException(
            status_code=503,
            detail="未启用管理员密码登录（需要设置 AUTH_PASSWORD_EMAIL 与 AUTH_PASSWORD_HASH/AUTH_PASSWORD）",
        )

    client_ip = request.client.host if request.client else "unknown"
    try:
        check_password_rate_limit(client_ip)
    except AuthRateLimitError as exc:
        match = re.search(r"\d+", str(exc))
        wait_seconds = int(match.group()) if match else 60
        raise HTTPException(
            status_code=429,
            detail={"message": str(exc), "retry_after": wait_seconds},
        ) from exc

    email = verify_admin_password(payload.password)
    if email is None:
        logger.warning("event=auth.password_login_failed ip=%s", client_ip)
        raise HTTPException(status_code=401, detail="密码不正确")

    logger.info("event=auth.password_login_succeeded email=%s", email)
    _set_session_cookie(response, email)
    return {"authenticated": True, "email": email, "method": "password"}


@router.post("/email/verify")
async def verify_code(payload: EmailCodeVerifyRequest, response: Response):
    try:
        email = normalize_email(payload.email)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if not verify_email_code(email, payload.code):
        raise HTTPException(status_code=401, detail="验证码错误或已过期")

    _set_session_cookie(response, email)
    return {"authenticated": True, "email": email, "method": "email_code"}


@router.get("/me")
async def current_user(request: Request):
    email = verify_session_token(request.cookies.get(settings.auth_cookie_name))
    if not email:
        raise HTTPException(status_code=401, detail="登录状态已失效")
    return {"authenticated": True, "email": email}


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie(
        key=settings.auth_cookie_name,
        domain=settings.auth_cookie_domain or None,
        path="/",
        secure=settings.auth_cookie_secure,
        httponly=True,
        samesite=settings.auth_cookie_samesite,
    )
    return {"ok": True}
