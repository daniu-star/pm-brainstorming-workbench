"""审计仓储共享常量与内部工具（由 audit_repo 拆出）。

只放各审计簇共用的小工具（枚举取值、JSON 往返、容错解析），不 import 任何
审计仓储函数，避免与 facade 形成环。
"""

from __future__ import annotations

import json
import logging

from domain.contracts import (
    EndReason,
    canonical_json,
)

from domain.errors import ErrorCode


logger = logging.getLogger("repositories.audit_repo")

UNSET: object = object()
"""哨兵：区分“保持原值”与“显式置空”。"""

_OPEN_AUDIT_STATUSES: tuple[str, ...] = ("created", "opening", "active", "closing")
_PENDING_END_STATUSES: tuple[str, ...] = ("accepted", "scheduled")


# --------------------------------------------------------------------------- #
# 内部工具
# --------------------------------------------------------------------------- #


def _value(raw: Any) -> Any:
    """枚举/字符串统一取标量值；None 原样返回。"""

    if raw is None:
        return None
    return getattr(raw, "value", raw)


def _plain(payload: Any) -> Any:
    """把 pydantic 模型/模型列表转换为可 JSON 序列化的原生结构。"""

    if isinstance(payload, (list, tuple)):
        return [_plain(item) for item in payload]
    dump = getattr(payload, "model_dump", None)
    if callable(dump):
        return dump(mode="json")
    return payload


def _json_text(payload: Any) -> str:
    return canonical_json(_plain(payload))


def _email_matches(stored: str | None, given: str) -> bool:
    return (stored or "").strip().lower() == (given or "").strip().lower()


def _enum_values(enum_cls: Any) -> frozenset[str]:
    return frozenset(item.value for item in enum_cls)


_ERROR_CODE_VALUES: frozenset[str] = frozenset(
    value for value in vars(ErrorCode).values() if isinstance(value, str)
)


def _valid_end_reason(value: str) -> bool:
    """``end_reason`` 接受 :class:`EndReason`，或 closing 阶段失败时记录的稳定错误码。

    正常结束原因是小写枚举值，``ErrorCode`` 全大写，两者不会混淆；错误码只在
    ``closing -> failed``（报告生成失败）时写入，作为恢复重试与追查的锚点。
    """

    return value in _enum_values(EndReason) or value in _ERROR_CODE_VALUES


def _parse_end_reason(raw: str | None) -> EndReason | None:
    """把库里可能存着错误码的 ``end_reason`` 转成对外的 :class:`EndReason`。

    对外快照没有错误码字段，遇到错误码时降级为 ``failed``（语义即“审计失败”）；
    错误码本身仍保留在 ``audits.end_reason`` 里供恢复逻辑判断。
    """

    if not raw:
        return None
    try:
        return EndReason(str(raw))
    except ValueError:
        logger.warning("审计 end_reason 是失败错误码（%s），快照降级为 failed", raw)
        return EndReason.failed


def _load_list(text: str | None) -> list[Any]:
    if not text:
        return []
    try:
        value = json.loads(text)
    except ValueError:  # pragma: no cover - 旧数据损坏时降级为空列表
        logger.warning("审计 JSON 列不是合法数组，已降级为空：%r", text[:80])
        return []
    if isinstance(value, list):
        return value
    # 历史数据里 dimension_states_json 曾写成对象（按维度 key 的 map，或包了
    # states/dimension_states 字段）：直接当空数组会把已有结论整段吞掉，这里
    # 兼容还原成列表（A6）。
    if isinstance(value, dict):
        for key in ("dimension_states", "states", "items"):
            inner = value.get(key)
            if isinstance(inner, list):
                return inner
        if value and all(isinstance(item, dict) for item in value.values()):
            restored: list[Any] = []
            for key, item in value.items():
                row = dict(item)
                row.setdefault("dimension", key)
                restored.append(row)
            return restored
    return []


def _load_dict(text: str | None) -> dict[str, Any] | None:
    if not text:
        return None
    try:
        value = json.loads(text)
    except ValueError:  # pragma: no cover - 旧数据损坏时降级为空
        logger.warning("审计 JSON 列不是合法对象，已忽略：%r", text[:80])
        return None
    return value if isinstance(value, dict) else None
