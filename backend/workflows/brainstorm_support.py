"""从 workflows/brainstorm.py 抽出的参数对象与纯函数工具（第 53 批拆分）。

不含模型调用：目标解析、引用集合、预算/超时/用量与校验错误格式化。
"""

from __future__ import annotations

import time

from dataclasses import dataclass, field
from typing import Any
from domain.contracts import (
    MAX_CONTEXT_INPUT_TOKENS,
    STEP_TIMEOUT_SECONDS,
    ProductState,
    RoleCode,
    RoleResult,
    TargetRole,
)
from domain.errors import AppError, ErrorCode
from repositories import session_repo


@dataclass
class _RoleRun:
    """单个角色的执行结果（成功时携带结构化产物与 staging 映射）。"""

    role_code: RoleCode
    step_id: str
    result: RoleResult | None = None
    stage_map: dict[str, dict[str, str]] = field(default_factory=dict)
    warning: str | None = None
    error: str | None = None
    #: 保留瞬时上游异常：所有角色都失败时重新抛给 runner 做步骤级重试。
    #:：所有角色都失败时重新抛给 runner，交给「单步最多 2 次」重试。
    transient_error: BaseException | None = None
    calls: int = 0
    #: 重试子 Run 直接复用父 Run 已成功角色的产物（不重复调模型）。
    reused: bool = False


def _run_id(ctx: Any) -> str | None:
    run = getattr(ctx, "run", None)
    return getattr(run, "id", None)


def _session_id(ctx: Any, state: ProductState) -> str:
    session = getattr(ctx, "session", None)
    return getattr(session, "id", None) or state.session_id


def _reference_sets(
    ctx: Any, state: ProductState
) -> tuple[set[str], set[str], dict[str, str]]:
    """可引用集合：证据 ID、本会话消息 ID、``seq -> message_id`` 映射（FR-04C 归属校验）。

    取不到 DB/会话时返回空集合 —— 此时任何引用都会被判为越权，宁可让角色产物作废，
    也不放过无法溯源的引用（公开知识域由 ``session_id IS NULL`` 判定）。
    序号映射用于把模型写的 ``#3`` 解析成本会话真实消息 ID（上下文里就是这样展示的）。
    """

    db = getattr(ctx, "db", None)
    session_id = _session_id(ctx, state)
    if db is None or not session_id:
        return set(), set(), {}
    return (
        session_repo.list_referenceable_evidence_ids(db, session_id),
        session_repo.list_session_message_ids(db, session_id),
        session_repo.list_session_message_refs(db, session_id),
    )


def _reference_texts(ctx: Any, state: ProductState) -> tuple[dict[str, str], dict[str, str]]:
    """可引用来源的原文：消息 ID → 正文、证据 ID → 标题/摘录/来源（AC-20 数字归属）。

    取不到 DB/会话时返回两个空表 —— 此时所有数字都会被标为「未验证」，
    与「模型推测」的处理一致（宁可标未验证，也不把无源数字当事实）。
    """

    db = getattr(ctx, "db", None)
    session_id = _session_id(ctx, state)
    if db is None or not session_id:
        return {}, {}
    return session_repo.load_reference_texts(db, session_id)


def _current_message(ctx: Any) -> Any:
    return getattr(ctx, "current_message", None)


def _brainstorm_content(ctx: Any) -> str:
    """智能分配规则读的输入：优先当前用户消息，退化为会话问题陈述。"""

    message = _current_message(ctx)
    content = getattr(message, "content", None)
    if isinstance(content, str) and content.strip():
        return content
    session = getattr(ctx, "session", None)
    problem = getattr(session, "problem_statement", None)
    return problem if isinstance(problem, str) else ""


def _resolve_target(ctx: Any) -> TargetRole:
    """解析本轮角色分配目标。

    ``RunRow`` 目前不落 ``BrainstormPayload.target``（命令层只保存 ``input_hash``），
    因此这里按"ctx 属性 → run 属性/预算附加字段 → auto"的顺序兜底。命令层将来把
    target 写进 run 的 budget 附加字段（``{"target": ...}``）即可零改动接通。
    """

    for holder in (ctx, getattr(ctx, "run", None), getattr(ctx, "budget", None)):
        if holder is None:
            continue
        for attr in ("target", "target_role", "clarify_target"):
            value = getattr(holder, attr, None)
            if value is not None:
                return value if isinstance(value, TargetRole) else _target_from_text(value)

    run = getattr(ctx, "run", None)
    raw_budget = getattr(run, "budget_json", None)
    if isinstance(raw_budget, str) and raw_budget:
        try:
            import json

            payload = json.loads(raw_budget)
        except (ValueError, TypeError):
            payload = {}
        if isinstance(payload, dict):
            value = payload.get("target") or payload.get("target_role")
            if value:
                return _target_from_text(value)
    return TargetRole.auto


def _target_from_text(value: Any) -> TargetRole:
    try:
        return TargetRole(str(value).strip().lower())
    except ValueError:
        return TargetRole.auto


def _max_context_tokens(ctx: Any) -> int:
    budget = getattr(ctx, "budget", None)
    value = getattr(budget, "max_context_input_tokens", None)
    return int(value) if isinstance(value, int) and value > 0 else MAX_CONTEXT_INPUT_TOKENS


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
        checker(required_calls, purpose="brainstorm")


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


def _staging_scope():
    """短事务：runner 的 ``ctx.db`` 从不提交，staging 必须自己落盘。"""

    from repositories.database import session_scope

    return session_scope()


def _require_run(db: Any, run_id: str) -> Any:
    from repositories import run_repo

    run = run_repo.get_run(db, run_id)
    if run is None:
        raise AppError(ErrorCode.NOT_FOUND, "运行记录不存在，无法执行 brainstorm", details={"run_id": run_id})
    return run


def _format_validation_error(exc: BaseException) -> str:
    errors = getattr(exc, "errors", None)
    if callable(errors):
        try:
            parts = []
            for error in errors()[:6]:
                location = ".".join(str(part) for part in error.get("loc", ())) or "<root>"
                parts.append(f"{location}: {error.get('msg')}")
            text = "; ".join(parts)
        except Exception:  # pragma: no cover - 防御性
            text = ""
        if text:
            return text[:600]
    return str(exc)[:600]
