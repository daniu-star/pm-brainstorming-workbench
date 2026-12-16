"""F1 匿名前端行为埋点：``POST /api/v2/events``。

轻量、fire-and-forget：前端 ``track()`` 失败静默，所以这里对合法事件一律返回
``202 + {"ok": true}``，只有限流才返回 429；未知事件名也返回 202（``recorded: false``）
而不是 4xx，避免前端版本先于后端上线时在控制台制造噪音。

存储只追加写入 ``backend/data/analytics/events.jsonl``：
- 不建表、不触碰 ``database_schema.py``；
- 允许匿名（访客也能上报），不需要登录态；已登录时顺带记录「是否登录」与不可逆的
  用户/ IP 哈希，用于漏斗分析，不落明文邮箱与明文 IP；
- 进程内滑动窗口限流（按 IP 60 次/分钟、全局 600 次/分钟），超限 429；
- 单文件超过 32MB 时轮转一个备份（``events.jsonl.1``），避免无限增长。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from core.auth import verify_session_token
from core.config import settings
from domain.errors import AppError, ErrorCode

router = APIRouter(prefix="/api/v2/events", tags=["v2-events"])

#: 允许的事件名，与 ``frontend/lib/analytics.ts`` 的 ``AnalyticsEvent`` 保持一致。
ALLOWED_EVENTS = frozenset(
    {
        "landing_view",
        "problem_submit",
        "auth_success",
        "session_created",
        "audit_answer",
        "report_view",
        "report_shared",
    }
)

MAX_PROPS = 8
MAX_PROP_KEY = 32
MAX_PROP_STR = 120
MAX_PATH = 200
MAX_BODY_BYTES = 4096

#: 限流：每 IP 60 次/分钟，全局 600 次/分钟（按整分钟对齐的固定窗口）。
IP_RATE_LIMIT = 60
GLOBAL_RATE_LIMIT = 600
WINDOW_SECONDS = 60

#: 单文件上限；超过后把旧文件改名成 ``events.jsonl.1`` 再重开。
MAX_EVENTS_BYTES = 32 * 1024 * 1024

_EVENT_NAME = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_PROP_KEY = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,31}$")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

_rate_lock = threading.Lock()
_file_lock = threading.Lock()
_ip_windows: dict[str, tuple[int, int]] = {}
_global_window: tuple[int, int] = (0, 0)


class EventPayload(BaseModel):
    event: str = Field(min_length=1, max_length=64)
    props: dict | None = None
    path: str | None = Field(default=None, max_length=MAX_PATH)


def _events_file() -> Path:
    override = (os.getenv("ANALYTICS_EVENTS_PATH") or "").strip()
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[2] / "data" / "analytics" / "events.jsonl"


def _hash_secret() -> str:
    # 默认用会话签名密钥做盐，保证同一 IP/邮箱在部署内可关联、跨部署不可反查。
    return os.getenv("ANALYTICS_HASH_SALT", "") or settings.auth_secret_key or "pm-analytics"


def _hash_value(kind: str, value: str) -> str:
    digest = hashlib.sha256(f"{_hash_secret()}:{kind}:{value}".encode("utf-8")).hexdigest()
    return digest[:16]


def _clean_text(value: str, limit: int) -> str:
    return _CONTROL_CHARS.sub(" ", value).strip()[:limit]


def _clean_props(raw: dict | None) -> dict[str, object]:
    """只保留标量、限键数/键长/值长，丢掉嵌套、对象与超长内容。"""

    if not isinstance(raw, dict):
        return {}
    cleaned: dict[str, object] = {}
    for key, value in raw.items():
        if len(cleaned) >= MAX_PROPS:
            break
        if not isinstance(key, str) or not _PROP_KEY.match(key):
            continue
        if isinstance(value, bool):
            cleaned[key] = value
        elif isinstance(value, int):
            cleaned[key] = value if abs(value) <= 10**12 else 0
        elif isinstance(value, float):
            cleaned[key] = value if value == value and abs(value) <= 10**12 else 0
        elif isinstance(value, str):
            cleaned[key] = _clean_text(value, MAX_PROP_STR)
    return cleaned


def _clean_path(raw: str | None) -> str:
    if not raw:
        return ""
    # 只留路径：查询串可能带 token/邮箱，不入库。
    path = raw.split("?", 1)[0].split("#", 1)[0]
    if not path.startswith("/"):
        return ""
    return _clean_text(path, MAX_PATH)


def _check_rate_limit(ip: str) -> None:
    global _global_window
    window = int(time.time() // WINDOW_SECONDS)
    with _rate_lock:
        if _global_window[0] != window:
            _global_window = (window, 0)
        if len(_ip_windows) > 2048:
            # 防止伪造 IP 撑爆内存：旧窗口直接清掉（只影响限流精度，不影响数据）。
            _ip_windows.clear()
        current_window, count = _ip_windows.get(ip, (window, 0))
        if current_window != window:
            count = 0
        if count >= IP_RATE_LIMIT or _global_window[1] >= GLOBAL_RATE_LIMIT:
            raise AppError(ErrorCode.RATE_LIMITED, "上报过于频繁，请稍后再试")
        _ip_windows[ip] = (window, count + 1)
        _global_window = (window, _global_window[1] + 1)


def _append_line(line: str) -> None:
    target = _events_file()
    with _file_lock:
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            if target.exists() and target.stat().st_size > MAX_EVENTS_BYTES:
                rotated = target.with_name(target.name + ".1")
                if rotated.exists():
                    rotated.unlink()
                target.replace(rotated)
        except OSError:
            # 轮转失败不应该丢事件，继续追加即可。
            pass
        with target.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")


def _client_ip(request: Request) -> str:
    client = request.client
    return client.host if client else "unknown"


def _authed_identity(request: Request) -> tuple[bool, str | None]:
    """可选读取登录态：只记录布尔与哈希，不落明文邮箱；未登录/配置缺失都不报错。"""

    try:
        email = verify_session_token(request.cookies.get(settings.auth_cookie_name))
    except Exception:  # noqa: BLE001 - 埋点绝不能因为鉴权读取失败而失败
        email = None
    if not email:
        return False, None
    return True, _hash_value("user", email)


@router.post("", status_code=202)
async def record_event(payload: EventPayload, request: Request):
    """记录一条前端行为事件（匿名允许）。"""

    length = (request.headers.get("content-length") or "").strip()
    if length.isdigit() and int(length) > MAX_BODY_BYTES:
        raise AppError(ErrorCode.INPUT_TOO_LONG, "上报内容过大")

    ip = _client_ip(request)
    _check_rate_limit(ip)

    event = payload.event.strip()
    if event not in ALLOWED_EVENTS:
        return {"ok": True, "recorded": False}

    authed, user_hash = _authed_identity(request)
    record = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "event": event,
        "props": _clean_props(payload.props),
        "path": _clean_path(payload.path),
        "authed": authed,
        "user": user_hash,
        "ip": _hash_value("ip", ip),
    }
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
    await asyncio.to_thread(_append_line, line)
    return {"ok": True, "recorded": True}
