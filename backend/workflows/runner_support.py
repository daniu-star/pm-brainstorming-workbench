"""执行器的小工具函数（自 workflows/runner.py 抽出，行为不变）。

仓储/数据库访问器、结果构造、时间与文本工具、消息挑选、租约与终态事件判断。
``workflows.runner`` 仍再导出这些名字，历史导入路径不变。
"""

from __future__ import annotations

import logging
from typing import Any

from domain import contracts as C
from domain.contracts import (
    Action,
    MessageStage,
    RoleCode,
    SenderKind,
    StepStatus,
    TaskKind,
    utc_now_iso,
)

logger = logging.getLogger("workflows.runner")

#: action → 任务类型（与 command_service.ACTION_TASK_KIND 保持一致）。
ACTION_TASK_KIND: dict[Action, TaskKind] = {
    Action.clarify: TaskKind.clarify,
    Action.brainstorm: TaskKind.brainstorm,
    Action.synthesis: TaskKind.synthesis,
    Action.start_audit: TaskKind.audit_open,
    Action.answer_audit: TaskKind.audit_answer,
    Action.end_audit: TaskKind.audit_report,
    Action.cancel_audit: TaskKind.audit_report,
    Action.rebuild_legacy: TaskKind.rebuild_legacy,
    Action.start_loop: TaskKind.loop_round,
    Action.loop_decision: TaskKind.loop_round,
}

#: 任务类型 → 幂等 logical_key（steps 表唯一键）。
LOGICAL_KEYS: dict[TaskKind, str] = {
    TaskKind.clarify: "coach.clarify",
    TaskKind.brainstorm: "brainstorm.generate",
    TaskKind.synthesis: "synthesis.lead",
    TaskKind.peer_review: "peer_review.review",
    TaskKind.audit_open: "audit.question",
    TaskKind.audit_answer: "audit.assess",
    TaskKind.audit_report: "audit.report",
    TaskKind.rebuild_legacy: "legacy.rebuild",
    TaskKind.loop_round: "loop.round",
}

#: 任务类型 → 步骤角色（消息 role_code / 预算归属）。
STEP_ROLE: dict[TaskKind, RoleCode] = {
    TaskKind.clarify: RoleCode.coach,
    TaskKind.brainstorm: RoleCode.cto,
    TaskKind.synthesis: RoleCode.coach,
    TaskKind.peer_review: RoleCode.coach,
    TaskKind.audit_open: RoleCode.coach,
    TaskKind.audit_answer: RoleCode.coach,
    TaskKind.audit_report: RoleCode.coach,
    TaskKind.rebuild_legacy: RoleCode.coach,
    TaskKind.loop_round: RoleCode.coach,
}

# --------------------------------------------------------------------------- #
# 延迟导入 & 小工具
# --------------------------------------------------------------------------- #


def _repositories():
    from repositories import run_repo, session_repo

    return run_repo, session_repo


def _database():
    from repositories import database

    return database


def _make_outcome(**kwargs: Any) -> Any:
    """延迟导入 command_service.RunOutcome，避免与并行开发期互相阻塞。"""
    from services.command_service import RunOutcome

    return RunOutcome(**kwargs)


def _truncate(text: str, limit: int = 500) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _now_iso() -> str:
    return utc_now_iso()


def _task_kind_for(action: str) -> TaskKind | None:
    try:
        parsed = Action(str(action))
    except ValueError:
        return None
    return ACTION_TASK_KIND.get(parsed)


def _logical_key_for(task_kind: TaskKind) -> str:
    return LOGICAL_KEYS.get(task_kind, f"task.{task_kind.value}")


def _pick_current_message(messages: list[Any]) -> Any | None:
    """当前输入消息：优先最后一条人类消息，否则最后一条，无则 None。"""
    if not messages:
        return None
    for message in reversed(messages):
        if str(getattr(message, "sender_kind", "")) == SenderKind.human.value:
            return message
    return messages[-1]


def _latest_human_message(db: Any, session_id: str) -> Any | None:
    """最近一条人类消息（跨页最多回溯 300 条），没有则返回最后一条消息/None。

    触发异步命令的人类消息由 ``command_service`` 写入，其 ``run_id`` 为空，
    因此 ``run_repo.message_snapshot_for_run``（只返回该 Run 产生的消息）取不到；
    这里直接按会话消息倒序查找，供 ``StepContext.current_message`` 使用。
    """

    try:
        from repositories import session_repo
    except Exception:  # pragma: no cover - 仓储不可用时降级
        logger.exception("导入 session_repo 失败，无法读取当前消息")
        return None

    before_seq: int | None = None
    latest: Any | None = None
    for _ in range(3):
        rows = session_repo.list_messages(db, session_id, before_seq=before_seq, limit=100)
        if not rows:
            return latest
        for row in reversed(rows):
            if str(getattr(row, "sender_kind", "")) == SenderKind.human.value:
                return row
            if latest is None:
                latest = row
        before_seq = int(rows[0].seq)
    return latest


def _lease_owned(run: Any, worker_id: str, lease_epoch: int) -> bool:
    return run.lease_owner == worker_id and int(run.lease_epoch or 0) == int(lease_epoch or 0)


def _has_terminal_event(db, run_repo, run_id: str) -> bool:
    terminal = {event.value for event in C.TERMINAL_EVENT_TYPES}
    try:
        events = run_repo.events_after(db, run_id, after_seq=0, limit=500)
    except Exception:  # pragma: no cover - 查询失败按“未终结”处理，宁可重复也不漏
        logger.exception("查询终结事件失败 run=%s", run_id)
        return False
    return any(str(getattr(event, "type", "")) in terminal for event in events)
