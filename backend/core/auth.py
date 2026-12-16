"""邮箱验证码登录：验证码与限流状态存放在数据库（``repositories.auth_repo``）。

M1 改造要点（B033/B034/B035、PRD §7.1）：

* 一次性验证码与限流计数不再放在**进程内存**，而是经 ``auth_repo`` 写入 SQLite，
  多 Worker / 重启后仍然有效（旧 ``_verification_codes`` 等内存结构仅作为兼容垫片保留，
  不再是权威存储）；
* 签名 Cookie（HMAC-SHA256，``AUTH_SECRET_KEY``）的逻辑**完全不变**，避免登录态失效；
* 对外函数名与签名保持不变：``issue_verification_code`` / ``verify_email_code`` /
  ``check_send_rate_limit`` / ``create_session_token`` / ``verify_session_token``。

数据库访问一律走 ``repositories.database.session_scope()``（短事务），块内不做 SMTP 调用。
"""
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import smtplib
import ssl
import time
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass
from email.message import EmailMessage
from threading import RLock, Thread

from core.config import settings

logger = logging.getLogger(__name__)


EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
MAX_VERIFY_ATTEMPTS = 5

#: 邮件里「回到站点」链接的默认地址；部署时可用环境变量 PUBLIC_SITE_URL 覆盖。
DEFAULT_PUBLIC_SITE_URL = "https://www.brainstorming.top"


def mask_email(value: str) -> str:
    """脱敏邮箱（``a***@domain``）；日志与对外提示不得出现完整地址。"""

    name, _, domain = value.strip().partition("@")
    if not name or not domain:
        return "***"
    return f"{name[:1]}***@{domain}"


def public_site_url() -> str:
    """站点对外地址（用于验证码邮件里的回站链接），不带结尾斜杠。"""

    raw = (os.environ.get("PUBLIC_SITE_URL") or "").strip()
    return (raw or DEFAULT_PUBLIC_SITE_URL).rstrip("/")

# 限流阈值（B035）：每 IP 每小时最多发送 10 次，全局每分钟最多 30 次。
# 第 42 批：容器平台前置代理下所有请求共享同一个 client IP，单靠 IP 桶会退化成
# 「全站每小时 10 次」，因此额外加一个「按邮箱」的桶兜住单个邮箱的滥用。
IP_SEND_LIMIT_PER_HOUR = 10
EMAIL_SEND_LIMIT_PER_HOUR = 5
GLOBAL_SEND_LIMIT_PER_MINUTE = 30
IP_SEND_WINDOW_SECONDS = 3600
GLOBAL_SEND_WINDOW_SECONDS = 60
# 验证码记录在过期后再保留 30 分钟，供 GC 清理（B033）。
CODE_GC_GRACE_SECONDS = 30 * 60


class AuthConfigurationError(RuntimeError):
    pass


class AuthRateLimitError(RuntimeError):
    pass


@dataclass
class VerificationCode:
    """兼容旧测试/旧调用方的内存结构；权威存储已迁移到 ``auth_codes`` 表。"""

    code_hash: str
    expires_at: float
    next_send_at: float
    attempts: int = 0


#: 兼容垫片：旧代码（含 ``tests/test_auth.py`` 的 setUp/tearDown）会 ``clear()`` 它。
_verification_codes: dict[str, VerificationCode] = {}
_code_lock = RLock()

_ip_send_times: dict[str, deque[float]] = {}
_ip_send_lock = RLock()

_schema_ready = False
_schema_lock = RLock()


# --------------------------------------------------------------------------- #
# 数据库准备与兼容 GC
# --------------------------------------------------------------------------- #


def _ensure_schema() -> None:
    """确保表已建立（本地/测试快速路径；生产由迁移负责）。"""

    global _schema_ready
    if _schema_ready:
        return
    with _schema_lock:
        if _schema_ready:
            return
        from repositories import database as database_module

        database_module.initialize_database()
        _schema_ready = True


def _now_epoch() -> int:
    # 保持 ``core.auth.time.time`` 可被测试 patch（现有 test_auth 依赖这一点）。
    return int(time.time())


def _gc_verification_codes(now: float | None = None) -> int:
    """兼容旧接口：清理内存垫片中过期太久的记录（DB 行由活动码失效机制处理）。"""

    now = time.time() if now is None else now
    with _code_lock:
        expired = [
            email
            for email, record in _verification_codes.items()
            if record.expires_at + CODE_GC_GRACE_SECONDS < now
        ]
        for email in expired:
            _verification_codes.pop(email, None)
    return len(expired)


def _gc_send_times(now: float) -> None:
    """兼容旧接口：内存限流窗口已退役，这里只清理垫片。"""

    with _ip_send_lock:
        for ip in list(_ip_send_times.keys()):
            times = _ip_send_times[ip]
            while times and now - times[0] >= IP_SEND_WINDOW_SECONDS:
                times.popleft()
            if not times:
                _ip_send_times.pop(ip, None)


# --------------------------------------------------------------------------- #
# 限流
# --------------------------------------------------------------------------- #


def _seconds_until_window_end(epoch: int, window_seconds: int) -> int:
    """限流窗口按整点对齐（见 ``auth_repo.hit_rate_limit``），返回距离窗口结束的秒数。

    拒绝文案必须带真实数字：前端靠 ``re.search(r"\\d+", ...)`` 取倒计时秒数，
    文案里没有数字就会回退成 60 秒，而真实封锁是按整小时算的——用户会连点十几次。
    """

    return max(1, int(window_seconds) - int(epoch) % int(window_seconds))


def check_send_rate_limit(ip: str, email: str | None = None) -> None:
    """发送验证码前的限流：每 IP 10 次/小时 + 每邮箱 5 次/小时 + 全局 30 次/分钟（B035）。

    计数落在 ``rate_limits`` 表（整窗口对齐、原子自增），跨进程共享。
    数据库不可用时降级放行并记录告警——登录可用性优先于严格限流。
    """

    from repositories import auth_repo, database as database_module

    _ensure_schema()
    now = _now_epoch()
    key = (ip or "unknown").strip() or "unknown"
    try:
        with database_module.session_scope() as db:
            allowed_ip = auth_repo.hit_rate_limit(
                db,
                scope="auth_send_ip",
                key=key,
                limit=IP_SEND_LIMIT_PER_HOUR,
                window_seconds=IP_SEND_WINDOW_SECONDS,
                now_epoch=now,
            )
            if not allowed_ip:
                raise AuthRateLimitError(
                    f"发送过于频繁，请 {_seconds_until_window_end(now, IP_SEND_WINDOW_SECONDS)} 秒后再试"
                )
            email_key = (email or "").strip().lower()
            if email_key:
                allowed_email = auth_repo.hit_rate_limit(
                    db,
                    scope="auth_send_email",
                    key=email_key,
                    limit=EMAIL_SEND_LIMIT_PER_HOUR,
                    window_seconds=IP_SEND_WINDOW_SECONDS,
                    now_epoch=now,
                )
                if not allowed_email:
                    raise AuthRateLimitError(
                        f"该邮箱发送过于频繁，请 {_seconds_until_window_end(now, IP_SEND_WINDOW_SECONDS)} 秒后再试"
                    )
            allowed_global = auth_repo.hit_rate_limit(
                db,
                scope="auth_send_global",
                key="global",
                limit=GLOBAL_SEND_LIMIT_PER_MINUTE,
                window_seconds=GLOBAL_SEND_WINDOW_SECONDS,
                now_epoch=now,
            )
            if not allowed_global:
                raise AuthRateLimitError(
                    f"当前发送请求过多，请 {_seconds_until_window_end(now, GLOBAL_SEND_WINDOW_SECONDS)} 秒后再试"
                )
    except AuthRateLimitError:
        raise
    except Exception:  # noqa: BLE001 - 数据库故障时降级放行，但必须留痕
        logger.warning("验证码发送限流降级（数据库不可用）", exc_info=True)


# --------------------------------------------------------------------------- #
# 邮箱与配置
# --------------------------------------------------------------------------- #


def normalize_email(email: str) -> str:
    normalized = email.strip().lower()
    if len(normalized) > 254 or not EMAIL_PATTERN.fullmatch(normalized):
        raise ValueError("请输入有效的邮箱地址")
    return normalized


def smtp_is_configured() -> bool:
    return bool(
        settings.smtp_host
        and settings.smtp_port
        and settings.smtp_username
        and settings.smtp_password
        and (settings.smtp_from or settings.smtp_username)
    )


def auth_is_configured() -> bool:
    return len(settings.auth_secret_key) >= 32


def _require_auth_configuration() -> None:
    missing: list[str] = []
    if not smtp_is_configured():
        missing.append("SMTP_USERNAME / SMTP_PASSWORD / SMTP_FROM")
    if not auth_is_configured():
        missing.append("AUTH_SECRET_KEY（至少 32 个字符）")
    if missing:
        raise AuthConfigurationError("登录服务尚未配置：" + "、".join(missing))


# --------------------------------------------------------------------------- #
# 管理员密码登录（第 67 批）：不依赖任何邮件通道
# --------------------------------------------------------------------------- #

#: PBKDF2 迭代次数（600k ≈ 0.2 秒/次，足够挡住离线爆破，又不拖慢登录）。
PASSWORD_ITERATIONS = 600_000
#: 密码尝试限流：每 IP 每小时 20 次 + 全局每分钟 60 次。
PASSWORD_IP_LIMIT_PER_HOUR = 20
PASSWORD_GLOBAL_LIMIT_PER_MINUTE = 60


def hash_password(password: str, *, iterations: int = PASSWORD_ITERATIONS) -> str:
    """把明文密码编码成 ``pbkdf2_sha256$迭代次数$盐$哈希``（可直接填 AUTH_PASSWORD_HASH）。

    本机生成：``python -c "from core.auth import hash_password; print(hash_password('你的密码'))"``
    """

    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "pbkdf2_sha256${}${}${}".format(
        iterations,
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(digest).decode("ascii"),
    )


def verify_password_hash(password: str, encoded: str) -> bool:
    """校验 ``hash_password`` 生成的哈希；格式非法一律返回 False（不抛异常）。"""

    try:
        algorithm, iterations_text, salt_text, digest_text = encoded.split("$", 3)
        iterations = int(iterations_text)
        salt = base64.b64decode(salt_text.encode("ascii"))
        expected = base64.b64decode(digest_text.encode("ascii"))
    except (ValueError, TypeError):  # binascii.Error 是 ValueError 的子类
        return False
    if algorithm != "pbkdf2_sha256" or iterations <= 0 or not salt or not expected:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(digest, expected)


def password_login_emails() -> list[str]:
    """``AUTH_PASSWORD_EMAIL`` 允许密码登录的邮箱列表（逗号/分号/空白分隔）。"""

    raw = (settings.auth_password_email or "").strip()
    emails: list[str] = []
    for item in re.split(r"[,;\s]+", raw):
        item = item.strip()
        if not item:
            continue
        emails.append(normalize_email(item))
    return emails


def password_login_is_configured() -> bool:
    try:
        emails = password_login_emails()
    except ValueError:
        return False
    has_secret = bool((settings.auth_password_hash or "").strip() or (settings.auth_password or "").strip())
    return bool(emails) and has_secret


def password_login_available() -> bool:
    """密码登录是否可用：站长账号（部署变量）**或**任意已开通的成员账号。

    与 ``password_login_is_configured`` 的区别：后者只问部署变量，用于判断站长
    功能是否配置；本函数问「页面上要不要显示密码登录入口」，因此把应用内账号
    也算进来——否则站长一旦不配 ``AUTH_PASSWORD``，成员账号就没法用了。
    """

    if password_login_is_configured():
        return True
    try:
        from repositories import login_account_repo

        return login_account_repo.account_login_available()
    except Exception:  # noqa: BLE001 - 账号表不可用时视作不可用，不影响邮箱验证码登录
        import logging

        logging.getLogger(__name__).warning("账号表探测失败，登录页按「无成员账号」处理", exc_info=True)
        return False


def check_password_rate_limit(ip: str) -> None:
    """密码尝试限流（防爆破）：每 IP 20 次/小时 + 全局 60 次/分钟。

    计数与验证码限流共用 ``rate_limits`` 表（跨进程、重启后仍有效）；
    数据库不可用时降级放行并留痕，优先保证登录入口可用。
    """

    from repositories import auth_repo, database as database_module

    _ensure_schema()
    now = _now_epoch()
    key = (ip or "unknown").strip() or "unknown"
    try:
        with database_module.session_scope() as db:
            allowed_ip = auth_repo.hit_rate_limit(
                db,
                scope="auth_password_ip",
                key=key,
                limit=PASSWORD_IP_LIMIT_PER_HOUR,
                window_seconds=IP_SEND_WINDOW_SECONDS,
                now_epoch=now,
            )
            if not allowed_ip:
                raise AuthRateLimitError(
                    f"密码尝试过于频繁，请 {_seconds_until_window_end(now, IP_SEND_WINDOW_SECONDS)} 秒后再试"
                )
            allowed_global = auth_repo.hit_rate_limit(
                db,
                scope="auth_password_global",
                key="global",
                limit=PASSWORD_GLOBAL_LIMIT_PER_MINUTE,
                window_seconds=GLOBAL_SEND_WINDOW_SECONDS,
                now_epoch=now,
            )
            if not allowed_global:
                raise AuthRateLimitError(
                    f"当前登录请求过多，请 {_seconds_until_window_end(now, GLOBAL_SEND_WINDOW_SECONDS)} 秒后再试"
                )
    except AuthRateLimitError:
        raise
    except Exception:  # noqa: BLE001 - 限流存储故障时降级放行，但必须留痕
        logger.warning("密码登录限流降级（数据库不可用）", exc_info=True)


def resolve_password_login_email(password: str, requested_email: str | None = None) -> str | None:
    """校验密码并按 ``AUTH_PASSWORD_EMAIL`` 白名单确定会话身份。

    为什么需要 ``requested_email``：多人共用一个密码时，如果身份永远取列表第一个，
    所有测试账号都会落进同一个工作区、看到同一份会话。允许客户端声明邮箱、
    但必须在白名单内，既保留了「不能用别的邮箱冒充」的红线，也让每个测试者
    拥有独立的会话空间。未声明时仍回落到列表第一个（单账号部署零影响）。
    """

    candidate = password or ""
    requested = (requested_email or "").strip()
    normalized: str | None = None
    if requested:
        try:
            normalized = normalize_email(requested)
        except ValueError:
            return None

    # 路径一：站长账号（环境变量白名单 + 共享密码）。
    if password_login_is_configured():
        emails = password_login_emails()
        stored_hash = (settings.auth_password_hash or "").strip()
        master_ok = (
            verify_password_hash(candidate, stored_hash)
            if stored_hash
            else hmac.compare_digest(candidate, (settings.auth_password or "").strip())
        )
        if master_ok and emails:
            if normalized is None:
                return emails[0]
            if normalized in emails:
                return normalized
            # 不在白名单里：继续走路径二（成员账号），共享密码不越权。
        elif normalized is None:
            return None
        elif normalized in emails:
            # 站长邮箱 + 错密码：直接失败，不要落到成员账号上。
            return None

    # 路径二：应用内自助账号（邮箱 + 各自的密码）。
    if normalized is None:
        return None
    from repositories import login_account_repo

    return login_account_repo.verify_account_password(candidate, normalized)


def verify_admin_password(password: str) -> str | None:
    """兼容旧调用方：只校验密码，身份取白名单第一个邮箱。"""

    return resolve_password_login_email(password, None)


def _hash_code(email: str, code: str) -> str:
    return hmac.new(
        settings.auth_secret_key.encode("utf-8"),
        f"{email}:{code}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _send_via_proxy(message: EmailMessage) -> bool:
    """用 HTTP 代理投递验证码邮件（第 40 批部署适配）。

    为什么需要：Hugging Face Space 等容器平台通常封禁出站 25/465/587，
    直连 ``smtplib`` 会一直超时到 ``smtp_timeout_seconds``，登录体验极差。
    配置 ``EMAIL_PROXY_URL`` + ``EMAIL_PROXY_KEY`` 后改为一次 HTTP POST，
    由外部服务（Vercel Serverless / 自建中转）完成真正的 SMTP 投递。

    只用标准库 ``urllib``，不给镜像增加 ``requests`` 依赖。
    返回 ``True`` 表示代理投递成功；未配置或失败返回 ``False``，调用方回落直连 SMTP。
    """
    proxy_url = (settings.email_proxy_url or "").strip()
    if not proxy_url:
        return False

    plain = message.get_body(preferencelist=("plain",))
    html = message.get_body(preferencelist=("html",))
    payload = {
        "to_email": message["To"],
        "subject": message["Subject"],
        "text": plain.get_content() if plain is not None else "",
        "html": html.get_content() if html is not None else "",
        "smtp_host": settings.smtp_host,
        "smtp_port": str(settings.smtp_port),
        "smtp_user": settings.smtp_username,
        "smtp_password": settings.smtp_password,
        "smtp_from_name": "PM Brainstorm",
    }
    request = urllib.request.Request(
        proxy_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "X-API-Key": settings.email_proxy_key,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            body = response.read().decode("utf-8", "replace")
        parsed = json.loads(body or "{}")
        if not parsed.get("success"):
            logger.warning("event=auth.email_proxy_rejected body=%s", body[:200])
            return False
        logger.info("event=auth.email_proxy_sent")
        return True
    except urllib.error.HTTPError as error:
        try:
            detail = error.read().decode("utf-8", "replace")[:200]
        except Exception:  # noqa: BLE001 - 读不到 body 也要保留状态码
            detail = ""
        logger.warning(
            "event=auth.email_proxy_http_error status=%s body=%s", error.code, detail
        )
        return False
    except Exception as error:  # noqa: BLE001 - 代理不可用时必须能回落直连
        logger.warning(
            "event=auth.email_proxy_failed error=%s detail=%s",
            type(error).__name__,
            str(error)[:160],
        )
        return False


def _record_channel_state(channel: str, detail: str = "") -> None:
    """把最近一次真实投递结果写进库，供 ``GET /api/auth/methods`` 报真实状态。

    为什么要落库：只看「SMTP 有没有配置」在封出站端口的平台上会永远报可用，
    登录页就不会切到密码登录。写库失败只记日志——诊断信息不该影响登录本身。
    """

    try:
        from repositories import auth_repo as _auth_repo
        from repositories import database as _database

        with _database.session_scope() as db:
            _auth_repo.record_channel_state(
                db,
                channel=channel,
                detail=detail,
                now_epoch=_now_epoch(),
            )
    except Exception as error:  # noqa: BLE001 - 纯诊断信息，失败不能影响登录
        logger.warning(
            "event=auth.channel_state_record_failed channel=%s error=%s",
            channel,
            type(error).__name__,
        )


def read_login_channel_state() -> tuple[str, str] | None:
    """读取最近一次真实投递结果 ``(channel, detail)``；从未发过信返回 None。"""

    try:
        from repositories import auth_repo as _auth_repo
        from repositories import database as _database

        with _database.session_scope() as db:
            row = _auth_repo.get_channel_state(db)
            if row is None:
                return None
            return str(row.channel), str(row.detail or "")
    except Exception as error:  # noqa: BLE001 - 读不到就当没有诊断信息
        logger.warning(
            "event=auth.channel_state_read_failed error=%s", type(error).__name__
        )
        return None


def _deliver_code_via_log(email: str, code: str) -> str:
    """把验证码写进服务日志，作为「邮件通道不可用」时的最后兜底。

    只应在 ``AUTH_CODE_LOG_FALLBACK=true`` 的私有部署里走到这里：
    日志只有平台所有者能读，公开站点必须改配 ``EMAIL_PROXY_URL`` 或可用 SMTP。
    """
    logger.warning(
        "event=auth.code_log_fallback email=%s code=%s "
        "hint=邮件通道不可用，验证码已写入服务日志（仅平台所有者可见）",
        email,
        code,
    )
    return "logs"


def _send_verification_email(email: str, code: str) -> str:  # pragma: no cover - 网络
    sender = settings.smtp_from or settings.smtp_username
    login_url = f"{public_site_url()}/login"
    message = EmailMessage()
    message["Subject"] = "PM Brainstorm 登录验证码"
    message["From"] = sender
    message["To"] = email
    message.set_content(
        f"你的登录验证码是：{code}\n\n"
        f"回到站点登录：{login_url}\n\n"
        f"验证码在 {settings.auth_code_expire_minutes} 分钟内有效。"
        "如非本人操作，请忽略此邮件。"
    )
    message.add_alternative(
        f"""
        <div style="font-family:Arial,sans-serif;max-width:520px;margin:auto;padding:32px;color:#172033">
          <p style="font-size:12px;letter-spacing:.12em;color:#64748b">PM BRAINSTORM</p>
          <h1 style="font-size:22px;margin:12px 0">邮箱登录验证码</h1>
          <p style="color:#475569">请在登录页面输入以下验证码：</p>
          <p style="font-size:32px;font-weight:700;letter-spacing:.28em;color:#0891b2;margin:24px 0">{code}</p>
          <p style="font-size:13px;margin:0 0 8px"><a href="{login_url}" style="color:#0891b2">回到 PM Brainstorm 登录</a></p>
          <p style="font-size:13px;color:#64748b">验证码在 {settings.auth_code_expire_minutes} 分钟内有效。如非本人操作，请忽略此邮件。</p>
        </div>
        """,
        subtype="html",
    )

    # 先试 HTTP 代理（容器平台常封出站 SMTP 端口），失败再回落直连。
    if _send_via_proxy(message):
        return "proxy"

    try:
        context = ssl.create_default_context()
        if settings.smtp_use_ssl:
            with smtplib.SMTP_SSL(
                settings.smtp_host,
                settings.smtp_port,
                timeout=settings.smtp_timeout_seconds,
                context=context,
                # 本机/容器主机名可能是非 ASCII（如中文 Windows 机器名），
                # smtplib 默认用 socket.getfqdn() 拼 EHLO 参数会抛 UnicodeEncodeError。
                local_hostname="localhost",
            ) as client:
                client.login(settings.smtp_username, settings.smtp_password)
                client.send_message(message)
            return "smtp"

        with smtplib.SMTP(
            settings.smtp_host,
            settings.smtp_port,
            timeout=settings.smtp_timeout_seconds,
            local_hostname="localhost",
        ) as client:
            client.ehlo()
            client.starttls(context=context)
            client.ehlo()
            client.login(settings.smtp_username, settings.smtp_password)
            client.send_message(message)
        return "smtp"
    except Exception as error:  # noqa: BLE001 - 兜底开关要把任何投递失败都转成日志交付
        if not settings.auth_code_log_fallback:
            raise
        logger.warning(
            "event=auth.email_delivery_failed error=%s fallback=logs",
            type(error).__name__,
        )
        return _deliver_code_via_log(email, code)


# --------------------------------------------------------------------------- #
# 验证码签发 / 校验（DB 为权威存储）
# --------------------------------------------------------------------------- #


def _issue_code_record(email: str) -> tuple[int, int, str]:
    """只写库：签发验证码并返回 ``(重发等待秒数, 签发时间, 验证码明文)``。

    不碰网络。调用方负责投递；投递失败时用返回的 ``issued_at`` 撤销该码。
    """
    _require_auth_configuration()
    normalized = normalize_email(email)
    now = _now_epoch()

    from repositories import auth_repo, database as database_module

    _ensure_schema()
    code = f"{secrets.randbelow(1_000_000):06d}"
    code_hash = _hash_code(normalized, code)

    with database_module.session_scope() as db:
        existing = auth_repo.get_active_code(db, normalized, now)
        if existing is not None:
            last_sent = int(existing.last_sent_at or existing.created_at or now)
            next_send_at = last_sent + int(settings.auth_code_resend_seconds)
            if next_send_at > now:
                wait_seconds = max(1, next_send_at - now)
                raise AuthRateLimitError(f"请等待 {wait_seconds} 秒后重新发送")
        auth_repo.issue_code(
            db,
            email=normalized,
            code_hash=code_hash,
            ttl_seconds=int(settings.auth_code_expire_minutes * 60),
            now_epoch=now,
        )
    return int(settings.auth_code_resend_seconds), now, code


def _deliver_code(normalized: str, code: str, issued_at: int) -> str:
    """同步投递验证码；失败时撤销该码并把通道状态记成不可用。"""
    from repositories import auth_repo, database as database_module

    try:
        delivery = _send_verification_email(normalized, code)
    except Exception as error:  # noqa: BLE001 - 投递失败必须撤销，避免留下收不到的码
        try:
            with database_module.session_scope() as db:
                auth_repo.invalidate_codes(db, email=normalized, now_epoch=issued_at)
        except Exception:  # noqa: BLE001 - 撤销失败不应盖住原始错误
            logger.exception("撤销验证码失败 email=%s", mask_email(normalized))
        _record_channel_state("unavailable", type(error).__name__)
        raise
    _record_channel_state(delivery, "投递成功")
    return delivery


def issue_verification_code_with_delivery(email: str) -> tuple[int, str]:
    """签发验证码并**同步**投递，返回 ``(重发等待秒数, 投递方式)``。

    投递方式：``proxy`` / ``smtp`` / ``logs``（仅当 AUTH_CODE_LOG_FALLBACK 打开且
    邮件投递失败时出现，验证码写进服务日志由平台所有者转达）。
    """
    retry_after, issued_at, code = _issue_code_record(email)
    delivery = _deliver_code(normalize_email(email), code, issued_at)
    return retry_after, delivery


def issue_verification_code_async_delivery(email: str) -> tuple[int, str]:
    """签发验证码后**立即返回**，邮件交给后台线程投递。

    返回的投递方式固定为 ``queued``：只保证码已落库、信已交给后台线程，
    不保证收件箱已到。投递成败由 ``_record_channel_state`` 异步反映到
    ``/api/auth/methods`` 的 ``last_delivery``。
    用途：登录首屏不该等 SMTP 往返（实测经 Vercel 邮件代理 3–4 秒）。
    """
    retry_after, issued_at, code = _issue_code_record(email)
    normalized = normalize_email(email)

    def _worker() -> None:
        try:
            _deliver_code(normalized, code, issued_at)
        except Exception:  # noqa: BLE001 - 后台线程里失败只能记日志
            logger.warning("异步投递验证码失败 email=%s", mask_email(normalized))

    Thread(target=_worker, name="verify-code-delivery", daemon=True).start()
    return retry_after, "queued"


def issue_verification_code(email: str) -> int:
    """兼容旧调用方：只关心重发等待秒数。"""
    retry_after, _delivery = issue_verification_code_with_delivery(email)
    return retry_after


def verify_email_code_detail(email: str, code: str) -> tuple[str, int]:
    """校验验证码并返回 ``(状态, 剩余可试次数)``。

    状态：``ok`` / ``malformed``（不是 6 位数字）/ ``expired``（过期、已使用或未签发）/
    ``mismatch``（输错，仍可再试）/ ``too_many``（错误次数用尽，码已失效）。
    登录接口据此给出可行动的提示，而不是把所有失败压成同一句「错误或已过期」。
    """

    normalized = normalize_email(email)
    normalized_code = code.strip()
    if not re.fullmatch(r"\d{6}", normalized_code):
        return "malformed", 0

    from repositories import auth_repo, database as database_module

    _ensure_schema()
    now = _now_epoch()
    code_hash = _hash_code(normalized, normalized_code)
    with database_module.session_scope() as db:
        return auth_repo.verify_code_detail(
            db,
            email=normalized,
            code_hash=code_hash,
            now_epoch=now,
            max_attempts=MAX_VERIFY_ATTEMPTS,
        )


def verify_email_code(email: str, code: str) -> bool:
    status, _remaining = verify_email_code_detail(email, code)
    return status == "ok"


# --------------------------------------------------------------------------- #
# 签名 Cookie（逻辑不变，避免登录态失效）
# --------------------------------------------------------------------------- #


def create_session_token(email: str) -> str:
    if not auth_is_configured():
        raise AuthConfigurationError("AUTH_SECRET_KEY 未配置或长度不足")
    payload = {
        "email": normalize_email(email),
        "exp": int(time.time()) + settings.auth_session_days * 24 * 60 * 60,
    }
    encoded = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).rstrip(b"=")
    signature = hmac.new(
        settings.auth_secret_key.encode("utf-8"), encoded, hashlib.sha256
    ).digest()
    encoded_signature = base64.urlsafe_b64encode(signature).rstrip(b"=")
    return f"{encoded.decode('ascii')}.{encoded_signature.decode('ascii')}"


def verify_session_token(token: str | None) -> str | None:
    if not token or not auth_is_configured():
        return None
    try:
        encoded_text, signature_text = token.split(".", 1)
        encoded = encoded_text.encode("ascii")
        expected = hmac.new(
            settings.auth_secret_key.encode("utf-8"), encoded, hashlib.sha256
        ).digest()
        padding = "=" * (-len(signature_text) % 4)
        supplied = base64.urlsafe_b64decode(signature_text + padding)
        if not hmac.compare_digest(expected, supplied):
            return None

        payload_padding = "=" * (-len(encoded_text) % 4)
        payload = json.loads(base64.urlsafe_b64decode(encoded_text + payload_padding))
        if int(payload.get("exp", 0)) <= int(time.time()):
            return None
        return normalize_email(str(payload["email"]))
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None
