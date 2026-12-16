"""账户级配额：限制同一 owner 在滚动窗口内的累计模型消耗。

与 :class:`workflows.runner.BudgetTracker`（单 Run 预算）互补：

- 单 Run 预算防「一次任务烧太多」（输入/输出 token、上游调用次数、超时）；
- 账户配额防「一个账号反复烧」——例如脚本循环提交 brainstorm、或多人共用同一账号。

计量口径（保守，宁可早拒也不放行）：

- 已终结 Run：用 ``usage_json`` 的实际值（含崩溃遗留的 ``reserved_*`` 预留，AC-10）；
- 已开始但未终结的 Run（running/interrupted/cancel_requested 或被领取过的 queued）：
  按 ``budget_json`` 的上限计入「预占」，防止在途任务越过配额；
- 排队且从未被领取的 Run：只按「一次最小上游调用」预占
  （``QUEUED_RESERVATION_TOKENS`` / ``QUEUED_RESERVATION_CALLS``）。Round155（06-data
  P1-5）：原先对排队 Run 也按 ``60000+14000`` 全额预占，排队 2 个就能把 5 万日限
  顶爆，实际却没消耗任何 token；排队阶段既不消耗也不该按整段预算计入。

归集口径（Round155 / 06-data P1-5）：按 ``runs.owner_email``（Run 的实际发起人）
统计，而不是 ``sessions.owner_email``——共享会话里同一会话可能被多个成员使用，
按会话归属会把 A 的消耗记到 B 头上（跨账号串账）。

配额窗口是**滚动** 24h（``ACCOUNT_QUOTA_WINDOW_SECONDS``）：``reset_at`` 是「最早开始
释放额度」的时刻（最老一条已计入消耗离开窗口的时间），而不是「此刻 + 24h」。

配额为 0（默认）时不启用，``snapshot()["enabled"] is False``；只收紧不放宽。
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import settings
from domain import contracts as C
from domain.errors import AppError, ErrorCode
from repositories.database import RunRow

logger = logging.getLogger(__name__)

#: 不消耗模型额度的命令：配额耗尽时仍允许改稿、登记证据、确认决策、取消、收尾报告。
EXEMPT_ACTION_VALUES = frozenset(
    {
        C.Action.revise_brief.value,
        C.Action.confirm_brief.value,
        C.Action.skip_clarification.value,
        C.Action.add_evidence.value,
        C.Action.confirm_decision.value,
        C.Action.correct_audit_assessment.value,
        C.Action.cancel_audit.value,
        # 结束审计会生成一份报告（约 3-8K token），但堵住它会让审计永久停在 closing。
        C.Action.end_audit.value,
    }
)

_TERMINAL_VALUES = frozenset(status.value for status in C.TERMINAL_RUN_STATUSES)

#: 排队且从未被领取的 Run 的预占上限（Round155 / 06-data P1-5）。
#: 语义是「一次最小上游调用」的保守成本：既不会像整段预算那样几条排队就顶爆账户
#: 额度，也不会因为完全不预占而让「先排 N 个任务、再逐个执行」绕过账户配额。
QUEUED_RESERVATION_TOKENS = 4_000
QUEUED_RESERVATION_CALLS = 1


def limits() -> dict[str, int]:
    """当前配额上限（0 表示不限）。"""
    tokens = int(getattr(settings, "account_daily_token_limit", 0) or 0)
    calls = int(getattr(settings, "account_daily_call_limit", 0) or 0)
    return {"tokens": max(0, tokens), "calls": max(0, calls)}


def _iso(epoch: int) -> str:
    return datetime.fromtimestamp(int(epoch), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(value: str | None) -> dict[str, Any]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _usage_numbers(parsed: dict[str, Any]) -> tuple[int, int]:
    tokens = (
        int(parsed.get("prompt_tokens") or 0)
        + int(parsed.get("completion_tokens") or 0)
        + int(parsed.get("reserved_prompt_tokens") or 0)
        + int(parsed.get("reserved_completion_tokens") or 0)
    )
    return tokens, int(parsed.get("upstream_calls") or 0)


def _budget_numbers(parsed: dict[str, Any]) -> tuple[int, int]:
    tokens = int(parsed.get("max_run_input_tokens") or 0) + int(
        parsed.get("max_run_output_tokens") or 0
    )
    return tokens, int(parsed.get("max_upstream_calls") or 0)


def _created_epoch(value: str | None) -> int | None:
    """把 ``created_at`` 的 UTC ISO 文本解析回 epoch 秒；解析失败返回 None。"""

    if not value:
        return None
    try:
        moment = datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return None
    return int(moment.replace(tzinfo=timezone.utc).timestamp())


def _reserved_numbers(
    parsed: dict[str, Any], *, status: str, started_at: str | None
) -> tuple[int, int]:
    """未终结 Run 的预占量：已开始按整段预算，排队未开始只按最小调用预占。"""

    tokens, calls = _budget_numbers(parsed)
    if started_at:
        return tokens, calls
    return min(tokens, QUEUED_RESERVATION_TOKENS), min(calls, QUEUED_RESERVATION_CALLS)


def usage_since(
    db: Session, *, owner_email: str, since_iso: str, limit: int = 2000
) -> dict[str, Any]:
    """统计 **Run 发起人** 自 ``since_iso`` 起的模型消耗（实际 + 在途预占）。

    Round155（06-data P1-5）：
    * 归集口径从 ``sessions.owner_email`` 改为 ``runs.owner_email``——共享会话里
      A 发起的 Run 不能再算到会话所有者 B 头上（旧口径实测有 13 行串账）；
    * 排队未开始的 Run 只按 ``QUEUED_RESERVATION_*`` 预占，不再按整段预算预占；
    * 额外返回 ``entries``（``(created_epoch, tokens, calls)``，按时间升序），
      供 :func:`snapshot` 计算滚动窗口的 ``reset_at``。
    """

    rows = db.execute(
        select(RunRow.usage_json, RunRow.budget_json, RunRow.status, RunRow.started_at, RunRow.created_at)
        .where(RunRow.owner_email == owner_email, RunRow.created_at >= since_iso)
        .order_by(RunRow.created_at.desc(), RunRow.id.desc())
        .limit(max(1, int(limit)))
    ).all()
    used_tokens = used_calls = reserved_tokens = reserved_calls = 0
    entries: list[tuple[int, int, int]] = []
    for usage_json, budget_json, status, started_at, created_at in rows:
        status_value = str(status)
        tokens, calls = _usage_numbers(_parse(usage_json))
        used_tokens += tokens
        used_calls += calls
        if status_value not in _TERMINAL_VALUES:
            reserved_tokens_run, reserved_calls_run = _reserved_numbers(
                _parse(budget_json), status=status_value, started_at=started_at
            )
            reserved_tokens += reserved_tokens_run
            reserved_calls += reserved_calls_run
        else:
            reserved_tokens_run = reserved_calls_run = 0
        epoch = _created_epoch(created_at)
        if epoch is not None:
            entries.append((epoch, tokens + reserved_tokens_run, calls + reserved_calls_run))
    entries.sort(key=lambda item: item[0])
    return {
        "used_tokens": used_tokens,
        "used_calls": used_calls,
        "reserved_tokens": reserved_tokens,
        "reserved_calls": reserved_calls,
        "scanned_runs": len(rows),
        "entries": entries,
    }


def _recovery_epoch(
    entries: list[tuple[int, int, int]],
    *,
    over_tokens: bool,
    over_calls: bool,
    total_tokens: int,
    total_calls: int,
    token_limit: int,
    call_limit: int,
    window_seconds: int,
    now_epoch: int,
) -> int:
    """滚动窗口下「最早开始释放额度」的时刻（epoch 秒）。

    * 未超额：最老一条已计入消耗离开窗口的时刻（不晚于 now，窗口内必然 >= now）；
    * 已超额：从最老一条开始，一条条移出窗口，直到 token 与调用都回到上限以下，
      这最后一条的过期时刻就是 ``reset_at``。
    """

    if not entries:
        return now_epoch
    need_tokens = total_tokens - token_limit + 1 if over_tokens else 0
    need_calls = total_calls - call_limit + 1 if over_calls else 0
    acc_tokens = acc_calls = 0
    for epoch, tokens, calls in entries:
        acc_tokens += tokens
        acc_calls += calls
        if (need_tokens <= 0 or acc_tokens >= need_tokens) and (
            need_calls <= 0 or acc_calls >= need_calls
        ):
            return int(epoch) + int(window_seconds)
    # 理论上走不到：条目全部移出窗口后累计消耗归零，必然低于任何正上限。
    return int(now_epoch) + int(window_seconds)  # pragma: no cover - 防御性兜底



def snapshot(db: Session, *, owner_email: str, now_epoch: int) -> dict[str, Any]:
    """当前配额视图（可直接返回给前端 / `/api/v2/quota`）。"""
    cap = limits()
    window = int(C.ACCOUNT_QUOTA_WINDOW_SECONDS)
    now_epoch = int(now_epoch)
    stats = usage_since(
        db, owner_email=owner_email, since_iso=_iso(now_epoch - window)
    )
    total_tokens = stats["used_tokens"] + stats["reserved_tokens"]
    total_calls = stats["used_calls"] + stats["reserved_calls"]
    over_tokens = cap["tokens"] > 0 and total_tokens >= cap["tokens"]
    over_calls = cap["calls"] > 0 and total_calls >= cap["calls"]
    reset_epoch = _recovery_epoch(
        stats.get("entries") or [],
        over_tokens=over_tokens,
        over_calls=over_calls,
        total_tokens=total_tokens,
        total_calls=total_calls,
        token_limit=cap["tokens"],
        call_limit=cap["calls"],
        window_seconds=window,
        now_epoch=now_epoch,
    )
    return {
        "enabled": cap["tokens"] > 0 or cap["calls"] > 0,
        "window_seconds": window,
        "window_hours": window // 3600,
        # 滚动窗口：最早释放额度的时刻（最老一条消耗离开窗口），不是「此刻 + 24h」。
        "reset_at": _iso(reset_epoch),
        "token_limit": cap["tokens"],
        "call_limit": cap["calls"],
        "used_tokens": stats["used_tokens"],
        "reserved_tokens": stats["reserved_tokens"],
        "total_tokens": total_tokens,
        "used_calls": stats["used_calls"],
        "reserved_calls": stats["reserved_calls"],
        "total_calls": total_calls,
        "scanned_runs": stats["scanned_runs"],
        "exceeded": bool(over_tokens or over_calls),
    }


def ensure_within_quota(
    db: Session, *, owner_email: str, action: str, now_epoch: int
) -> dict[str, Any]:
    """超出配额时抛 ``ACCOUNT_QUOTA_EXCEEDED``（429），否则返回当前视图。

    ``EXEMPT_ACTION_VALUES`` 里的同步命令不受限：不然配额耗尽后用户连改稿、
    登记证据、取消运行都做不了，反而更容易堆积。
    """
    snap = snapshot(db, owner_email=owner_email, now_epoch=now_epoch)
    if not snap["enabled"] or not snap["exceeded"]:
        return snap
    if str(action) in EXEMPT_ACTION_VALUES:
        return snap
    token_text = f"{snap['total_tokens']}/{snap['token_limit']}"
    call_text = f"{snap['total_calls']}/{snap['call_limit'] or '不限'}"
    logger.warning(
        "event=quota.exceeded owner=%s action=%s tokens=%s calls=%s",
        owner_email,
        action,
        token_text,
        call_text,
    )
    raise AppError(
        ErrorCode.ACCOUNT_QUOTA_EXCEEDED,
        (
            f"账户在最近 {snap['window_hours']} 小时内已用尽模型额度"
            f"（token {token_text}，调用 {call_text}）。"
            f"额度会随时间滚动恢复（最早 {snap['reset_at']} UTC 之后逐步可用）。"
            "此前可以先做改稿、登记证据、确认决策等不消耗模型的操作；"
            "如需更高额度，请调整该账户的配额上限。"
        ),
        details=snap,
    )
