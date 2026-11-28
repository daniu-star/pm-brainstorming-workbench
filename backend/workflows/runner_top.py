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


# ---- 拆分自 workflows/runner.py（第 52 批，B 维单文件治理）---- #
# 工作流派发表 + 步骤上下文 + 调度调用（dispatch 惰性 import 保持不变）。

#: 工作流的惰性描述：``(模块名, 函数名)``。调用时才 import，
#: 因此模块文件尚未落地（团队并行开发期）也不会拖垮 ``import workflows.runner``。
WorkflowRef = tuple[str, str]

#: 任务类型 → 工作流入口（M2 起注册 brainstorm 与审计三项）。
WORKFLOWS: dict[TaskKind, WorkflowRef] = {
    TaskKind.clarify: ("workflows.coach", "run_clarify"),
    TaskKind.brainstorm: ("workflows.brainstorm", "run_brainstorm"),
    TaskKind.synthesis: ("workflows.synthesis", "run_synthesis"),
    TaskKind.audit_open: ("workflows.audit", "run_audit_open"),
    TaskKind.audit_answer: ("workflows.audit", "run_audit_answer"),
    TaskKind.audit_report: ("workflows.audit", "run_audit_report"),
    TaskKind.loop_round: ("workflows.loop", "run_loop_round"),
}

#: 可注入的工作流分发表（优先级高于 :data:`WORKFLOWS`）；测试可整体替换。
#: 未注册的类型返回 ``None``，由执行器落 ``FEATURE_NOT_READY``。
WORKFLOW_DISPATCH: dict[TaskKind, Callable[[Any], Any]] = {}


# 预算账本与预算化 LLM 包装已抽到 services/budget_tracker.py（行为不变），此处再导出。
from services.budget_tracker import (  # noqa: E402  (保持原模块导入位置)
    _BUDGET_ALIASES,
    _BUDGET_DISPATCH_KEYS,
    BudgetedLLM,
    BudgetExceededError,
    BudgetTracker,
    _count,
    _estimate_prompt_tokens,
    _Reservation,
)



# --------------------------------------------------------------------------- #
# 步骤上下文（契约 §4.1）
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class StepContext:
    """传给工作流的最小上下文；工作流不得在 ``db`` 上写库、不得提交事务。"""

    db: Any
    run: Any
    session: Any
    product_state: C.ProductState
    current_message: Any | None
    task_kind: TaskKind
    llm: Any
    budget: BudgetTracker
    worker_id: str
    lease_epoch: int
    deadline_epoch: int
    #: 重试子 Run 的调度范围（父 Run 失败步骤 + 可复用的已成功步骤），普通 Run 为 None。
    retry_scope: dict[str, Any] | None = None
    #: 本次步骤执行是第几次上游尝试（1 起）。工作流据此判断：可重试的传输失败
    #: 是否还有额度交给 runner 重试，还是应当落成审计自身的失败状态。
    attempt_no: int = 1


# 小工具已抽到 workflows/runner_support.py（行为不变），此处再导出。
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


def _resolve_dispatch(task_kind: TaskKind) -> Callable[[StepContext], Any] | None:
    """解析工作流函数：显式注册优先，其次按惰性描述导入，最后返回 ``None``。"""
    registered = WORKFLOW_DISPATCH.get(task_kind)
    if registered is not None:
        return registered
    ref = WORKFLOWS.get(task_kind)
    if ref is None:
        return None
    module_name, attr_name = ref
    try:
        module = importlib.import_module(module_name)
        dispatch = getattr(module, attr_name)
    except (ImportError, AttributeError) as exc:
        logger.error(
            "工作流尚不可用 task_kind=%s target=%s.%s：%s",
            task_kind.value,
            module_name,
            attr_name,
            exc,
        )
        return None
    if not callable(dispatch):
        logger.error("工作流入口不可调用 target=%s.%s", module_name, attr_name)
        return None
    WORKFLOW_DISPATCH[task_kind] = dispatch
    return dispatch


# --------------------------------------------------------------------------- #
# 异步调用兼容（工作流可能 sync 或 async）
# --------------------------------------------------------------------------- #


def _run_coroutine(coro: Awaitable[Any], timeout_seconds: float) -> Any:
    async def _wrapped() -> Any:
        return await asyncio.wait_for(coro, timeout=timeout_seconds)

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_wrapped())

    # 已在事件循环中（如 FastAPI 测试环境）：换一个线程跑独立循环。
    box: dict[str, Any] = {}

    def _target() -> None:
        try:
            box["result"] = asyncio.run(_wrapped())
        except BaseException as exc:  # noqa: BLE001 - 原样回传
            box["error"] = exc

    thread = threading.Thread(target=_target, name="run-dispatch", daemon=True)
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]
    return box.get("result")


def _invoke_dispatch(
    dispatch: Callable[[StepContext], Any], ctx: StepContext, timeout_seconds: float
) -> Any:
    result = dispatch(ctx)
    if inspect.isawaitable(result):
        if timeout_seconds <= 0:
            raise asyncio.TimeoutError("步骤已超过期限")
        return _run_coroutine(result, timeout_seconds)
    return result


