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


# ---- 拆分后再导出：保持 ``workflows.runner`` 的既有导入面（第 52 批）---- #
# 预算账本/包装（历史导入路径 ``from workflows.runner import BudgetTracker`` 保持可用）
from services.budget_tracker import (  # noqa: F401
    _BUDGET_ALIASES,
    _BUDGET_DISPATCH_KEYS,
    BudgetedLLM,
    BudgetExceededError,
    BudgetTracker,
    _count,
    _estimate_prompt_tokens,
    _Reservation,
)
from workflows.runner_top import (  # noqa: F401
    WORKFLOWS,
    WORKFLOW_DISPATCH,
    StepContext,
    WorkflowRef,
    _invoke_dispatch,
    _resolve_dispatch,
    _run_coroutine,
)
from workflows.runner_outcome import (  # noqa: F401
    _RunSnapshot,
    _attach_step_success_hook,
    _finalize_failure,
    _finish_step,
    _force_terminal,
    _persist_budget,
    _read_run_snapshot,
    _start_step_attempt,
    _submit_outcome,
    _terminate_session_deleted,
)
from workflows.runner_drive import (  # noqa: F401
    _drive_run,
    _retry_scope_for,
    _start_lease_renewer,
    execute_run,
)

def handle_run_exception(
    run_id: str,
    *,
    worker_id: str,
    lease_epoch: int,
    exc: BaseException,
    now: Callable[[], float] = time.time,
) -> None:
    """execute_run 之外的兜底入口（worker 捕获未预期异常时使用）。"""
    _finalize_failure(
        run_id=run_id,
        worker_id=worker_id,
        lease_epoch=lease_epoch,
        code=ErrorCode.INTERNAL,
        message=f"{type(exc).__name__}: {exc}",
        now=now,
    )


__all__ = [
    "ACTION_TASK_KIND",
    "BudgetExceededError",
    "BudgetTracker",
    "BudgetedLLM",
    "LOGICAL_KEYS",
    "MAX_STEP_ATTEMPTS",
    "STEP_ROLE",
    "StepContext",
    "WORKFLOW_DISPATCH",
    "WORKFLOWS",
    "execute_run",
    "handle_run_exception",
]