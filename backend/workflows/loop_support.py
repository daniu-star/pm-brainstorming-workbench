"""从 workflows/loop.py 抽出的参数对象与纯函数工具（第 53 批拆分）。

不含 IO：会话/预算/超时/用量/文本裁剪等无副作用辅助，供 loop_stage / loop_round / loop_state 共用。
"""

from __future__ import annotations

import json
import time

from dataclasses import dataclass, field
from typing import Any
from domain.contracts import STEP_TIMEOUT_SECONDS, LoopStage, LoopStageStatus, ProductState


@dataclass(frozen=True)
class _LoopParams:
    """从 ``Run.loop_id`` 与 ``Run.budget_json`` 解析出的本轮参数。"""

    loop_id: str
    ordinal: int
    max_rounds: int
    target_score: int
    focus: str
    stage_tokens: int
    final_tokens: int


@dataclass
class _StageRun:
    """单个阶段的执行结果。"""

    stage: LoopStage
    step_id: str | None = None
    artifact_id: str | None = None
    parsed: Any = None
    blockers: list[str] = field(default_factory=list)
    summary: str = ""
    error: str | None = None
    calls: int = 0
    reused: bool = False

    @property
    def ok(self) -> bool:
        return self.parsed is not None

    @property
    def status(self) -> LoopStageStatus:
        if not self.ok:
            return LoopStageStatus.failed
        return LoopStageStatus.failed if self.blockers else LoopStageStatus.done


def _staging_scope():
    """短事务：runner 的 ``ctx.db`` 从不提交，staging 必须自己落盘。"""

    from repositories.database import session_scope

    return session_scope()


def _run_id(ctx: Any) -> str | None:
    return getattr(getattr(ctx, "run", None), "id", None)


def _session_id(ctx: Any, state: ProductState) -> str:
    session = getattr(ctx, "session", None)
    return getattr(session, "id", None) or state.session_id


def _session_version(ctx: Any) -> int:
    session = getattr(ctx, "session", None)
    value = getattr(session, "session_version", None)
    return int(value) if isinstance(value, int) else 1


def _current_message(ctx: Any) -> Any:
    return getattr(ctx, "current_message", None)


def _current_message_id(ctx: Any) -> list[str]:
    message = _current_message(ctx)
    message_id = getattr(message, "id", None)
    return [message_id] if isinstance(message_id, str) and message_id else []


def _loop_budget_value(ctx: Any, key: str) -> Any:
    """先读 ``ctx.budget``（契约要求），再回退到 ``Run.budget_json``。

    :class:`workflows.runner.BudgetTracker` 只保留白名单预算键，``loop_id`` 之类的
    附加参数会被丢弃，因此必须同时读原始 budget JSON。
    """

    budget = getattr(ctx, "budget", None)
    if isinstance(budget, dict) and key in budget:
        return budget[key]
    if budget is not None and hasattr(budget, key):
        return getattr(budget, key)
    raw = getattr(getattr(ctx, "run", None), "budget_json", None)
    if raw:
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            data = {}
        if isinstance(data, dict) and key in data:
            return data[key]
    return None


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return None


def _resolve_params(ctx: Any) -> _LoopParams | None:
    run = getattr(ctx, "run", None)
    loop_id = getattr(run, "loop_id", None) or _loop_budget_value(ctx, "loop_id")
    ordinal = _as_int(_loop_budget_value(ctx, "loop_round"))
    if not isinstance(loop_id, str) or not loop_id or ordinal is None:
        return None
    max_rounds = _as_int(_loop_budget_value(ctx, "loop_max_rounds")) or 3
    target_score = _as_int(_loop_budget_value(ctx, "loop_target_score")) or 85
    focus = str(_loop_budget_value(ctx, "loop_focus") or "")
    stage_tokens = _as_int(_loop_budget_value(ctx, "loop_stage_output_tokens")) or 1500
    final_tokens = _as_int(_loop_budget_value(ctx, "loop_final_output_tokens")) or 2200
    return _LoopParams(
        loop_id=loop_id,
        ordinal=max(1, ordinal),
        max_rounds=max(1, max_rounds),
        target_score=max(0, min(100, target_score)),
        focus=focus,
        stage_tokens=max(64, stage_tokens),
        final_tokens=max(64, final_tokens),
    )


def _remaining_timeout(ctx: Any) -> float:
    deadline = getattr(ctx, "deadline_epoch", None)
    if isinstance(deadline, (int, float)):
        remaining = float(deadline) - time.time()
    else:
        remaining = float(STEP_TIMEOUT_SECONDS)
    return max(5.0, min(float(STEP_TIMEOUT_SECONDS), remaining))


def _ensure_budget(ctx: Any, required_calls: int) -> None:
    """调用前检查剩余上游调用数；不足抛 ``BudgetExceededError``。"""

    budget = getattr(ctx, "budget", None)
    checker = getattr(budget, "ensure_required_calls", None)
    if callable(checker):
        checker(required_calls, purpose="loop.round")


def _usage_from(result: Any) -> dict[str, Any]:
    usage = getattr(result, "usage", None)
    as_dict = getattr(usage, "as_dict", None)
    if callable(as_dict):
        return dict(as_dict())
    if isinstance(usage, dict):
        return dict(usage)
    return {}


def _merge_usage(total: dict[str, Any], part: dict[str, Any]) -> dict[str, Any]:
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        value = part.get(key)
        if isinstance(value, int):
            total[key] = int(total.get(key, 0)) + value
    if part.get("usage_source") and not total.get("usage_source"):
        total["usage_source"] = part["usage_source"]
    return total


def _clip(text: Any, limit: int) -> str:
    value = " ".join(str(text or "").split())
    if len(value) <= limit:
        return value
    return value[: limit - 1] + "…"


def _dedupe_text(text: Any) -> str:
    """判重键：折叠空白、忽略大小写（与 reducer 的 ``_norm_text`` 一致）。"""

    return " ".join(str(text or "").split()).casefold()


def _append_new(existing: list[Any], incoming: list[Any], key: Any) -> list[Any]:
    """以既有条目为基底追加本轮新条目，按 ``key`` 去重且保留旧条目顺序。"""

    merged = list(existing)
    seen = {key(item) for item in merged}
    for item in incoming:
        item_key = key(item)
        if item_key in seen:
            continue
        seen.add(item_key)
        merged.append(item)
    return merged


def _output_invalid_error() -> type[BaseException]:
    from core.llm_client import LLMOutputInvalidError

    return LLMOutputInvalidError


def _format_validation_error(exc: BaseException) -> str:
    errors = getattr(exc, "errors", None)
    if callable(errors):
        try:
            parts = []
            for error in errors()[:6]:
                location = ".".join(str(part) for part in error.get("loc", ())) or "<root>"
                parts.append(f"{location}: {error.get('msg')}")
            text = "; ".join(parts)
        except Exception:  # noqa: BLE001 - 防御性：产物摘要生成失败降级为空
            text = ""
        if text:
            return text[:600]
    return str(exc)[:600]
