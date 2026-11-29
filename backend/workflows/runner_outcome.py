"""Run 执行器（PRD FR-03 / FR-08）。

职责边界
--------
* **执行**：领取由 :mod:`workers.run_worker` 完成；本模块只负责“已持有租约”的
  Run 的步骤调度、预算记账、上游重试、期限检查与结果提交。
* **事务**：所有数据库写入都经 ``repositories.database.session_scope()`` 短事务；
  **模型/网络调用永远不在事务内进行**。步骤工作流拿到的是独立只读会话
  （``StepContext.db``），结果提交在另一笔事务中完成。
* **提交**：唯一写路径是 :func:`services.command_service.apply_outcome`；它负责在
  同一事务写产品状态 / 消息 / 事件 / 步骤 / Run 终结。租约丢失时它抛
  ``LEASE_LOST``，本模块只记录日志、不再重试提交。
* **幂等**：步骤已有终态时不再重复调用模型；已终结的 Run 直接返回。
* **不变量**：任何异常路径都保证 Run 不残留 ``running``，且恰好一个终结事件。
"""
from __future__ import annotations

import asyncio
import importlib
import inspect
import json
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from core.llm_client import LLMClient, LLMError, LLMUsage
from domain import contracts as C
from domain import state_machine as SM
from domain.contracts import (
    Action,
    EventType,
    RoleCode,
    RunStatus,
    SenderKind,
    StepStatus,
    TaskKind,
    canonical_json,
    utc_now_iso,
)
from domain.errors import AppError, ErrorCode

logger = logging.getLogger("workflows.runner")

# 单步骤最多允许的上游尝试次数（PRD FR-03）。
MAX_STEP_ATTEMPTS = 2

from workflows.runner_support import (  # noqa: E402  (原模块级常量表已抽出)
    ACTION_TASK_KIND,
    LOGICAL_KEYS,
    STEP_ROLE,
)

from services.budget_tracker import (  # noqa: E402
    _BUDGET_ALIASES,
    _BUDGET_DISPATCH_KEYS,
    BudgetedLLM,
    BudgetExceededError,
    BudgetTracker,
    _count,
    _estimate_prompt_tokens,
    _Reservation,
)


# 小工具（定义在 workflows/runner_support.py；拆分后各模块需各自导入）
from workflows.runner_support import (  # noqa: E402
    _database,
    _has_terminal_event,
    _latest_human_message,
    _lease_owned,
    _logical_key_for,
    _make_outcome,
    _now_iso,
    _pick_current_message,
    _repositories,
    _task_kind_for,
    _truncate,
)


# ---- 拆分自 workflows/runner.py（第 52 批，B 维单文件治理）---- #
# Run 快照、结果提交、终态收口、步骤启动/收尾与预算落账。

# --------------------------------------------------------------------------- #
# Run 快照
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class _RunSnapshot:
    id: str
    session_id: str
    action: str
    status: str
    lease_epoch: int
    deadline_at: int | None
    base_product_version: int
    budget_json: str | None
    usage_json: str | None
    session_deleted: bool
    #: BYOK：Run 所属会话的 owner，用于解析该账户自己的模型配置。
    owner_email: str = ""


def _read_run_snapshot(run_id: str, *, worker_id: str) -> _RunSnapshot | None:
    """初始读取（短事务）；已终结 / 不存在 / 会话已删 都会在返回前判定。"""
    run_repo, session_repo = _repositories()
    with _database().session_scope() as db:
        run = run_repo.get_run(db, run_id)
        if run is None:
            return None
        if SM.is_terminal_run(RunStatus(run.status)):
            return None
        session = session_repo.get_session(db, run.session_id, include_deleted=True)
        session_deleted = session is None or bool(session.deleted_at)

        # 记录首个 run.started 事件（重放不重复写）。已删除会话 / 未领取的 Run
        # 一律不写，避免“未知或已终结 Run 不产生新写入”。
        claimed_by_us = run.lease_owner == worker_id
        if not session_deleted and claimed_by_us:
            try:
                events = run_repo.events_after(db, run_id, after_seq=0, limit=500)
                if not any(
                    str(getattr(e, "type", "")) == EventType.run_started.value for e in events
                ):
                    run_repo.append_event(
                        db,
                        session_id=run.session_id,
                        run_id=run_id,
                        type=EventType.run_started.value,
                        payload={"worker_id": worker_id},
                        now_iso=_now_iso(),
                    )
            except Exception:  # noqa: BLE001 - 事件写入失败不阻塞执行，由后续提交兜底
                logger.exception("写 run.started 事件失败 run=%s", run_id)

        return _RunSnapshot(
            id=run.id,
            session_id=run.session_id,
            action=str(run.action),
            status=str(run.status),
            lease_epoch=int(run.lease_epoch or 0),
            deadline_at=int(run.deadline_at) if run.deadline_at else None,
            base_product_version=int(run.base_product_version or 1),
            budget_json=run.budget_json,
            usage_json=run.usage_json,
            session_deleted=session_deleted,
            owner_email=(session.owner_email if session is not None else ""),
        )


# --------------------------------------------------------------------------- #
# 提交 / 终结
# --------------------------------------------------------------------------- #


def _submit_outcome(
    *,
    run_id: str,
    worker_id: str,
    lease_epoch: int,
    outcome: Any,
    now: Callable[[], float],
) -> str:
    """调用 command_service.apply_outcome（同一事务写全部结果）。

    返回：``applied`` / ``already_terminal`` / ``lease_lost`` / ``session_deleted`` /
    ``missing`` / ``error``。任何非 applied 都不代表结果已落库。
    """
    run_repo, session_repo = _repositories()
    from services.command_service import apply_outcome

    try:
        with _database().session_scope() as db:
            run = run_repo.get_run(db, run_id)
            if run is None:
                return "missing"
            if SM.is_terminal_run(RunStatus(run.status)):
                return "already_terminal"
            session = session_repo.get_session(db, run.session_id, include_deleted=True)
            if session is None or session.deleted_at:
                return "session_deleted"
            if not _lease_owned(run, worker_id, lease_epoch):
                logger.warning(
                    "拒绝提交：租约已丢失 run=%s owner=%s/%s epoch=%s/%s",
                    run_id,
                    run.lease_owner,
                    worker_id,
                    run.lease_epoch,
                    lease_epoch,
                )
                return "lease_lost"

            # 期限兜底：成功结果在截止后返回，按 PRD 提交 RUN_DEADLINE_EXCEEDED。
            if (
                run.deadline_at
                and int(now()) >= int(run.deadline_at)
                and RunStatus(outcome.status) in (RunStatus.succeeded, RunStatus.partial_succeeded)
            ):
                warnings = list(getattr(outcome, "warnings", []) or [])
                warnings.append("RESULT_DISCARDED:DEADLINE_EXCEEDED")
                outcome = _make_outcome(
                    status=RunStatus.failed,
                    error_code=ErrorCode.RUN_DEADLINE_EXCEEDED,
                    error_message="Run 已超过截止时间，迟到的结果被丢弃",
                    warnings=warnings,
                    usage=getattr(outcome, "usage", None),
                )

            apply_outcome(
                db,
                run_id=run_id,
                worker_id=worker_id,
                lease_epoch=int(lease_epoch),
                outcome=outcome,
                now_iso=_now_iso(),
            )
        return "applied"
    except AppError as exc:
        if exc.code == ErrorCode.LEASE_LOST:
            logger.warning("提交时租约已丢失 run=%s：%s", run_id, exc.message)
            return "lease_lost"
        logger.exception("结果提交被拒绝 run=%s code=%s", run_id, exc.code)
        return "error"
    except Exception:  # noqa: BLE001 - 提交失败必须在调用方兜底终结
        logger.exception("结果提交异常 run=%s", run_id)
        return "error"


def _force_terminal(
    *,
    run_id: str,
    worker_id: str,
    lease_epoch: int | None,
    status: RunStatus,
    error_code: str | None,
    error_message: str | None,
    bump_session_version: bool,
    usage: dict[str, Any] | None = None,
) -> bool:
    """兜底终结：绕过正常提交路径直接写 Run 终态（仅在 apply_outcome 不可用时）。

    仅在确认租约仍属于本 worker（或租约已清空）时执行，保证“恰好一个终结事件”。
    """
    from sqlalchemy import update as sa_update

    from repositories.database import RunRow, SessionRow

    run_repo, _session_repo = _repositories()
    try:
        with _database().session_scope() as db:
            run = db.get(RunRow, run_id)
            if run is None:
                return False
            if SM.is_terminal_run(RunStatus(run.status)):
                return False
            if run.lease_owner not in (None, worker_id):
                logger.warning(
                    "兜底终结放弃：租约属于 %s（本地 %s） run=%s",
                    run.lease_owner,
                    worker_id,
                    run_id,
                )
                return False
            if (
                lease_epoch is not None
                and run.lease_owner == worker_id
                and int(run.lease_epoch or 0) != int(lease_epoch)
            ):
                logger.warning("兜底终结放弃：lease_epoch 不匹配 run=%s", run_id)
                return False

            now_iso = _now_iso()
            db.execute(
                sa_update(RunRow)
                .where(RunRow.id == run_id)
                .values(
                    status=status.value,
                    finished_at=now_iso,
                    error_code=error_code,
                    error_message=error_message,
                    lease_owner=None,
                    lease_expires_at=None,
                    **({"usage_json": canonical_json(usage)} if usage is not None else {}),
                )
            )
            if not _has_terminal_event(db, run_repo, run_id):
                event_type = SM.terminal_event_for(status) or EventType.run_failed
                run_repo.append_event(
                    db,
                    session_id=run.session_id,
                    run_id=run_id,
                    type=event_type.value,
                    payload={
                        "status": status.value,
                        "error_code": error_code,
                        "message": error_message,
                        "recovery": "force_terminal",
                    },
                    now_iso=now_iso,
                )
            # 闭环收口（SRV-03）：兜底路径绕过了 apply_outcome，必须显式结算闭环，
            # 否则 loops/loop_rounds 永久停在 running，start_loop 撞 LOOP_ACTIVE。
            from services.command_service import settle_loop_for_run_failure

            settle_loop_for_run_failure(
                db, run_id=run_id, now_iso=now_iso, note=error_message or None
            )
            if run.session_id:
                values: dict[str, Any] = {}
                session = db.get(SessionRow, run.session_id)
                if session is not None and session.active_run_id == run_id:
                    values["active_run_id"] = None
                if bump_session_version:
                    values["session_version"] = SessionRow.session_version + 1
                if values:
                    db.execute(
                        sa_update(SessionRow)
                        .where(SessionRow.id == run.session_id)
                        .values(**values)
                    )
        logger.warning("已兜底终结 run=%s status=%s code=%s", run_id, status.value, error_code)
        return True
    except Exception:  # noqa: BLE001 - 最后一道防线，只能记录
        logger.exception("兜底终结失败 run=%s", run_id)
        return False


def _terminate_session_deleted(
    *, run_id: str, worker_id: str, lease_epoch: int
) -> None:
    """会话已删除：Run 直接 cancelled(NOT_FOUND)，不写任何结果。"""
    logger.warning("会话已删除，终止 run=%s", run_id)
    _force_terminal(
        run_id=run_id,
        worker_id=worker_id,
        lease_epoch=lease_epoch,
        status=RunStatus.cancelled,
        error_code=ErrorCode.NOT_FOUND,
        error_message="会话已删除，任务终止",
        bump_session_version=False,
    )


def _finalize_failure(
    *,
    run_id: str,
    worker_id: str,
    lease_epoch: int,
    code: str,
    message: str,
    warnings: list[str] | None = None,
    usage: dict[str, Any] | None = None,
    now: Callable[[], float],
) -> None:
    """把 Run 终结为 failed；apply_outcome 不可用时走兜底。

    终结前先收口仍停在 ``running`` 的步骤（见 :func:`_fail_orphan_steps`）。

    ``usage`` 为截至当前的累计账本（:meth:`BudgetTracker.as_dict`），随终结
    事务写入 ``runs.usage_json``；预算超限路径同样携带，便于审计已花费的调用。
    """
    _fail_orphan_steps(
        run_id=run_id,
        code=code,
        message=message,
        worker_id=worker_id,
        lease_epoch=lease_epoch,
    )
    outcome = _make_outcome(
        status=RunStatus.failed,
        error_code=code,
        error_message=_truncate(message),
        warnings=list(warnings or []),
        usage=usage,
    )
    result = _submit_outcome(
        run_id=run_id,
        worker_id=worker_id,
        lease_epoch=lease_epoch,
        outcome=outcome,
        now=now,
    )
    logger.info("Run 失败终结 run=%s code=%s commit=%s", run_id, code, result)
    if result in ("applied", "already_terminal", "lease_lost", "missing"):
        return
    if result == "session_deleted":
        _terminate_session_deleted(run_id=run_id, worker_id=worker_id, lease_epoch=lease_epoch)
        return
    _force_terminal(
        run_id=run_id,
        worker_id=worker_id,
        lease_epoch=lease_epoch,
        status=RunStatus.failed,
        error_code=ErrorCode.INTERNAL,
        error_message="结果提交失败，任务已终止",
        bump_session_version=True,
        usage=usage,
    )


# --------------------------------------------------------------------------- #
# 步骤小事务
# --------------------------------------------------------------------------- #


def _finish_step(
    *,
    run_id: str,
    logical_key: str,
    status: StepStatus,
    output: dict | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
    worker_id: str,
    lease_epoch: int,
) -> bool:
    """写步骤结果；租约已丢时静默跳过（不写回任何内容）。"""
    run_repo, _ = _repositories()
    try:
        with _database().session_scope() as db:
            run = run_repo.get_run(db, run_id)
            if run is None or SM.is_terminal_run(RunStatus(run.status)):
                return False
            if not _lease_owned(run, worker_id, lease_epoch):
                logger.warning("步骤结果放弃：租约已丢失 run=%s key=%s", run_id, logical_key)
                return False
            step = run_repo.get_step_by_key(db, run_id, logical_key)
            if step is None:
                return False
            run_repo.finish_step(
                db,
                step,
                status=status,
                output=output,
                error_code=error_code,
                error_message=_truncate(error_message) if error_message else None,
                now_iso=_now_iso(),
            )
            return True
    except Exception:  # noqa: BLE001 - 步骤状态写失败不应掩盖原始错误
        logger.exception("写步骤状态失败 run=%s key=%s status=%s", run_id, logical_key, status)
        return False


def _fail_orphan_steps(
    *,
    run_id: str,
    code: str,
    message: str,
    worker_id: str,
    lease_epoch: int,
) -> int:
    """把仍停在 ``running`` 的步骤收口为 failed（避免「Run 已失败但步骤永远运行中」）。

    真实事故：四角色并行时账户余额耗尽，三个角色落 failed、最后一个角色被 Run 截止
    时间打断，步骤停在 ``running``，界面上这一轮永远像「还在跑」，也无法解释失败原因。
    """

    run_repo, _ = _repositories()
    finished = 0
    try:
        with _database().session_scope() as db:
            run = run_repo.get_run(db, run_id)
            if run is None:
                return 0
            if not _lease_owned(run, worker_id, lease_epoch):
                logger.warning("跳过收口遗留步骤：租约已丢失 run=%s", run_id)
                return 0
            for step in run_repo.list_steps(db, run_id):
                if step.status != C.StepStatus.running.value:
                    continue
                run_repo.finish_step(
                    db,
                    step,
                    status=C.StepStatus.failed,
                    error_code=code,
                    error_message=_truncate(f"任务失败时该步骤仍在执行：{message}"),
                    now_iso=_now_iso(),
                )
                finished += 1
    except Exception:  # noqa: BLE001 - 步骤收口失败不应掩盖原始失败原因
        logger.exception("收口遗留 running 步骤失败 run=%s", run_id)
        return finished
    if finished:
        logger.info("收口遗留 running 步骤 run=%s count=%s", run_id, finished)
    return finished


def _attach_step_success_hook(
    outcome: Any,
    *,
    run_id: str,
    logical_key: str,
) -> None:
    """把「步骤成功」并入结果提交事务（SRV-02）。

    旧实现先写 ``step=succeeded``、再提交结果：若进程在两者之间崩溃，重放分支会
    用空 outcome 提交，得到「Run succeeded 但没有消息 / 产品状态 / 事件」的空成功。
    这里改为把步骤成功写进 :func:`services.command_service.apply_outcome` 的提交
    事务（``RunOutcome.apply`` 钩子），两步原子生效；提交失败则整体回滚，步骤保持
    ``running`` 交给恢复流程重跑（最多 ``MAX_STEP_ATTEMPTS`` 次）。
    """

    run_repo, _ = _repositories()
    previous = getattr(outcome, "apply", None)
    output = {
        "event_types": [
            str(event.get("type")) for event in getattr(outcome, "events", []) or []
            if isinstance(event, dict)
        ],
        "message_count": len(getattr(outcome, "messages", []) or []),
        "committed": True,
    }

    def _apply(db: Any) -> None:
        if previous is not None:
            previous(db)
        run = run_repo.get_run(db, run_id)
        if run is None:  # pragma: no cover - 会话/任务被外部删除
            return
        step = run_repo.get_step_by_key(db, run_id, logical_key)
        if step is None:  # pragma: no cover - 步骤缺失说明数据被外部改写
            logger.warning("提交钩子找不到步骤 run=%s key=%s", run_id, logical_key)
            return
        status = (
            StepStatus.cancelled
            if RunStatus(run.status) is RunStatus.cancelled
            else StepStatus.succeeded
        )
        # 写失败必须让整个提交事务回滚：宁可重跑，也不能留下「成功但无结果」。
        run_repo.finish_step(db, step, status=status, output=output, now_iso=_now_iso())

    try:
        outcome.apply = _apply
    except Exception:  # noqa: BLE001 - RunOutcome 是 dataclass，正常可写
        logger.exception("挂载步骤提交钩子失败 run=%s key=%s", run_id, logical_key)


def _persist_budget(
    *,
    run_id: str,
    worker_id: str,
    lease_epoch: int,
    budget: BudgetTracker,
) -> bool:
    """把当前预算账本写入 ``runs.usage_json``（不改 Run 状态）。

    只在步骤已经落库（每步至多一次）之后调用，使接管者能从上一 epoch 的
    计数继续；写失败不阻塞执行——账本最坏退化为「从本 epoch 重新计数」，
    终结时 ``release_run`` 仍会用最终账本覆盖 ``usage_json``。
    """

    run_repo, _ = _repositories()
    try:
        with _database().session_scope() as db:
            run = run_repo.get_run(db, run_id)
            if run is None or SM.is_terminal_run(RunStatus(run.status)):
                return False
            return run_repo.save_usage(
                db,
                run,
                usage=budget.as_dict(),
                worker_id=worker_id,
                lease_epoch=lease_epoch,
            )
    except Exception:  # noqa: BLE001 - 账本落盘失败不应中断执行
        logger.exception("写预算账本失败 run=%s", run_id)
        return False


def _start_step_attempt(
    *,
    run_id: str,
    logical_key: str,
    worker_id: str,
    lease_epoch: int,
) -> int | None:
    """start_step + step.started 事件；返回本次尝试序号，失败返回 None。"""
    run_repo, _ = _repositories()
    try:
        with _database().session_scope() as db:
            run = run_repo.get_run(db, run_id)
            if run is None or SM.is_terminal_run(RunStatus(run.status)):
                return None
            if not _lease_owned(run, worker_id, lease_epoch):
                return None
            step = run_repo.get_step_by_key(db, run_id, logical_key)
            if step is None:
                return None
            try:
                # 仓储层内部会用 validate_step_transition 校验合法性
                # （failed/cancelled → running 允许重试）。
                run_repo.start_step(db, step, now_iso=_now_iso())
            except AppError as exc:
                logger.warning(
                    "步骤状态不允许重试 run=%s key=%s status=%s code=%s",
                    run_id,
                    logical_key,
                    step.status,
                    exc.code,
                )
                return None
            attempt_no = int(step.attempt_count or 0)
            run_repo.append_event(
                db,
                session_id=run.session_id,
                run_id=run_id,
                type=EventType.step_started.value,
                payload={"logical_key": logical_key, "attempt": attempt_no},
                now_iso=_now_iso(),
            )
            return attempt_no
    except Exception:  # noqa: BLE001 - 启动步骤失败只影响本次尝试，返回 None 让调用方重试
        logger.exception("启动步骤失败 run=%s key=%s", run_id, logical_key)
        return None


