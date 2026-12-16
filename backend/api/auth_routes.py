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
    issue_verification_code_async_delivery,
    normalize_email,
    password_login_available,
    password_login_emails,
    password_login_is_configured,
    read_login_channel_state,
    resolve_password_login_email,
    verify_admin_password,
    verify_email_code_detail,
    verify_session_token,
)
from core.config import settings

logger = logging.getLogger(__name__)


router = APIRouter(prefix="/api/auth", tags=["auth"])


def mask_email(value: str) -> str:
    """脱敏邮箱（``a***@domain``）。

    用于任何面向未登录调用方或日志的输出：``/api/auth/methods`` 的
    ``password_emails`` 只用于提示「哪些账号开通了密码登录」，不需要暴露完整
    地址（完整地址会被用于撞库/钓鱼目标枚举）；日志同理不落明文邮箱。
    前端 ``LoginForm.maskEmail`` 对已是 ``a***@domain`` 形态的输入是幂等的。
    """

    name, _, domain = value.strip().partition("@")
    if not name or not domain:
        return "***"
    return f"{name[:1]}***@{domain}"


def _mask_email_list(emails: list[str]) -> list[str]:
    return [mask_email(item) for item in emails]


class EmailCodeRequest(BaseModel):
    email: str


class PasswordLoginRequest(BaseModel):
    password: str
    # 可选：多人共用密码时用来区分身份，必须在 AUTH_PASSWORD_EMAIL 白名单内。
    email: str | None = None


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
        # 签发与投递拆开：写库是毫秒级，SMTP 经代理要 3–4 秒，不能让登录首屏等它。
        retry_after, delivery = await asyncio.to_thread(
            issue_verification_code_async_delivery, email
        )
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
        # 收件人字典的键是明文邮箱，日志只留脱敏形态。
        logger.warning(
            "SMTP 收件人被拒收：%s",
            "、".join(mask_email(str(item)) for item in exc.recipients.keys()),
        )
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
    if delivery == "queued":
        # 后台线程投递中：前端据此显示「已发出」即可，不需要等收件箱确认。
        response["message"] = "验证码已发出，10 分钟内有效。未收到可稍等几秒或重新发送。"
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
    delivery, source = _resolve_email_delivery(smtp_ready)
    return {
        "email_code": True,
        "password": password_login_available(),
        # 安全：未登录接口不返回完整邮箱，只给脱敏形态（a***@domain）；前端再遮一层也是幂等的。
        "password_emails": (
            _mask_email_list(password_login_emails()) if password_login_is_configured() else []
        ),
        "account_login": password_login_available(),
        "smtp_configured": smtp_ready,
        "email_delivery": delivery,
        "email_delivery_source": source,
        "log_fallback": settings.auth_code_log_fallback,
        "last_delivery": (lambda state: {"channel": state[0], "detail": state[1]} if state else None)(
            read_login_channel_state()
        ),
    }


def _resolve_email_delivery(smtp_ready: bool) -> tuple[str, str]:
    """判断登录邮件通道**真实**可用性，返回 ``(delivery, 依据)``。

    ``delivery`` 为 ``email``（能发信）/ ``logs``（只能写日志）/ ``unavailable``。
    依据优先级：显式 ``AUTH_EMAIL_CHANNEL`` > 最近一次真实投递结果 > 配置推断。

    为什么不能只看配置：Hugging Face Space 封出站 25/465/587，SMTP 变量配得再全也发不
    出去；只看配置会让登录页默认走邮件，用户等 8 秒超时后才看到「验证码已写进日志」。
    """

    explicit = (settings.auth_email_channel or "").strip().lower()
    if explicit in ("email", "logs", "unavailable"):
        return explicit, "config:AUTH_EMAIL_CHANNEL"

    state = read_login_channel_state()
    if state is not None:
        channel = state[0]
        if channel in ("smtp", "proxy", "email"):
            return "email", f"last_delivery:{channel}"
        if channel == "logs":
            return "logs", "last_delivery:logs"
        if channel == "unavailable":
            return "unavailable", "last_delivery:unavailable"

    if smtp_ready:
        return "email", "smtp_configured"
    return ("logs" if settings.auth_code_log_fallback else "unavailable"), "config"


@router.post("/password")
async def password_login(payload: PasswordLoginRequest, request: Request, response: Response):
    """管理员密码登录：任何邮件通道都不可用时的兜底登录方式（第 67 批）。

    只允许 ``AUTH_PASSWORD_EMAIL`` 里列出的邮箱，会话身份固定绑定该邮箱——
    不能用别的邮箱「冒充」已有工作区。
    """

    if not password_login_available():
        raise HTTPException(
            status_code=503,
            detail="未启用密码登录（需要设置 AUTH_PASSWORD_EMAIL 与 AUTH_PASSWORD_HASH/AUTH_PASSWORD，或开通成员账号）",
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

    email = resolve_password_login_email(payload.password, payload.email)
    if email is None:
        logger.warning("event=auth.password_login_failed ip=%s", client_ip)
        raise HTTPException(status_code=401, detail="邮箱或密码不正确")

    logger.info("event=auth.password_login_succeeded email=%s", mask_email(email))
    _set_session_cookie(response, email)
    return {"authenticated": True, "email": email, "method": "password"}


@router.post("/email/verify")
async def verify_code(payload: EmailCodeVerifyRequest, response: Response):
    try:
        email = normalize_email(payload.email)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    # 第 155 批：区分「输错 / 过期或已用 / 次数用尽」，让用户知道下一步该做什么；
    # 旧逻辑把三种情况压成同一句「验证码错误或已过期」，连错 5 次也不知道还剩几次。
    status, remaining = verify_email_code_detail(email, payload.code)
    if status != "ok":
        if status == "malformed":
            detail = "验证码为 6 位数字"
        elif status == "expired":
            detail = "验证码已过期或已使用，请重新获取"
        elif status == "too_many":
            detail = "验证码错误次数过多，已失效，请重新获取"
        else:
            detail = f"验证码错误，还可尝试 {remaining} 次"
        raise HTTPException(status_code=401, detail=detail)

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
