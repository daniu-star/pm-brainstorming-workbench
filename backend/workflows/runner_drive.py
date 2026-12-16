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
    MAX_STEP_ATTEMPTS,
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

#: 单步骤最多允许的上游尝试次数（PRD FR-03）唯一定义在 domain.contracts.constants；
#: 这里保留同名导入，`workflows.runner` 仍经本模块间接拿到它，历史导入路径不变。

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
# 主流程：execute_run / 租约续约 / 重试范围 / _drive_run。
# 依赖 top（发放上下文/调度）与 outcome（提交/收口），避免循环 import
from workflows.runner_top import (  # noqa: F401
    StepContext,
    _invoke_dispatch,
    _resolve_dispatch,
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


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #


def _fallback_model() -> str | None:
    """返回兜底模型名；未配置或全是空白时返回 None。"""
    from core.config import settings as _settings

    return str(getattr(_settings, "llm_fallback_model", "") or "").strip() or None


def _step_attempt_limit() -> int:
    """单步骤最多尝试几次（第 154 批 P1：接入 ``llm_max_retries`` 死配置）。

    语义：``llm_max_retries`` 是**重试**次数，因此允许的尝试次数 = ``1 + llm_max_retries``。
    默认 1 → 2 次尝试，与 ``MAX_STEP_ATTEMPTS=2`` 一致；配置为 0 → 只尝试一次（关闭重试）。
    每次尝试在预算账本里按实际上游调用计数，超过 ``MAX_UPSTREAM_CALLS_PER_RUN`` 会显式
    BUDGET_EXCEEDED，不会静默烧预算。
    """
    from core.config import settings as _settings

    retries = int(getattr(_settings, "llm_max_retries", MAX_STEP_ATTEMPTS - 1) or 0)
    return max(1, retries + 1)


#: 只在这些错误码上切兜底（第 154 批修 C1，按错误码而非「任意可重试」）：
#: - ``MODEL_OUTPUT_INVALID``：主模型反复产出不合规输出，换更强模型最可能一次过；
#: - ``LLM_RATE_LIMITED``：限流可能按模型计，换一个模型可绕过。
#: 超时 / 5xx（``LLM_UNAVAILABLE``）不切：兜底模型更慢，把一次超时换成一次更慢的超时
#: 只会再烧一份预算；重试仍由 runner 在第二次尝试里做（step 超时 240s 已覆盖）。
_FALLBACK_ERROR_CODES = frozenset({"MODEL_OUTPUT_INVALID", "LLM_RATE_LIMITED"})


def _normalize_base_url(value: Any) -> str:
    return str(value or "").strip().rstrip("/").lower()


def _fallback_allowed_for_client(client: Any) -> bool:
    """C1：BYOK 下也允许兜底，但只换「同供应商」的模型。

    兜底模型是平台默认供应商（``settings.llm_base_url``）上的更强模型。用户自己的
    base_url 与平台一致（或客户端没记录 base_url）时，切过去仍在同一供应商上，不会把
    请求发到陌生地址；用户自带其他供应商时不切（模型名在那边不存在，必然 404）。
    注入 client（测试/工厂）不走这里：调用方自己决定模型。
    """
    fallback = _fallback_model()
    if not fallback:
        return False
    client_base = _normalize_base_url(getattr(client, "base_url", None))
    if client_base:
        from core.config import settings as _settings

        platform_base = _normalize_base_url(getattr(_settings, "llm_base_url", ""))
        if platform_base and client_base != platform_base:
            return False
    current = str(getattr(client, "model", "") or "")
    return current != fallback


def _escalate_model(client: Any, *, allow: bool, code: str | None = None) -> bool:
    """把这一 Run 的客户端模型切到兜底模型，返回是否真的切了。

    ``allow`` 由调用方按客户端来源决定（共享 Key / 同供应商 BYOK 为真，注入 client 为假）；
    ``code`` 是本次失败的错误码，只对 ``_FALLBACK_ERROR_CODES`` 生效；传 ``None`` 时不做
    错误码过滤（仅供直接调用与历史测试）。切换是幂等的：已经是兜底模型就不再动。
    """
    if not allow:
        return False
    if code is not None and code not in _FALLBACK_ERROR_CODES:
        return False
    fallback = _fallback_model()
    if not fallback:
        return False
    current = str(getattr(client, "model", "") or "")
    if current == fallback:
        return False
    try:
        client.model = fallback
    except Exception:  # noqa: BLE001 - 客户端不可写时静默放弃兜底
        logger.warning("event=runner.model_fallback_skipped model=%s", fallback, exc_info=True)
        return False
    return True


def _restore_model(client: Any, model: str) -> None:
    """把客户端模型切回兜底前的值：兜底只借一次重试，不改变后续步骤的计费档位。"""
    if not model:
        return
    try:
        client.model = model
    except Exception:  # noqa: BLE001 - 客户端不可写时静默放弃
        logger.warning("event=runner.model_restore_skipped model=%s", model, exc_info=True)
def _make_llm_client(**kwargs: Any):
    """构造 LLM 客户端；经 ``workflows.runner`` 解析以保持替换即全局生效的语义。"""
    import workflows.runner as _runner

    return getattr(_runner, "LLMClient", LLMClient)(**kwargs)


def execute_run(
    run_id: str,
    *,
    worker_id: str,
    llm_factory: Callable[[], Any] | None = None,
    now: Callable[[], float] = time.time,
    renew_thread: bool = True,
) -> None:
    """执行一个已被本 worker 领取（持有租约）的 Run。"""
    try:
        snapshot = _read_run_snapshot(run_id, worker_id=worker_id)
    except Exception:  # noqa: BLE001 - 读不到 Run 快照就放弃本次执行（已记 exception）
        logger.exception("读取 Run 失败，放弃执行 run=%s", run_id)
        return

    if snapshot is None:
        logger.info("Run 不存在或已终结，跳过 run=%s", run_id)
        return
    if snapshot.session_deleted:
        _terminate_session_deleted(
            run_id=run_id, worker_id=worker_id, lease_epoch=snapshot.lease_epoch
        )
        return

    # 预算账本跨 epoch 连续：上一 worker 已结算的计数从 runs.usage_json 恢复，
    # 避免租约接管/重试后 upstream_calls 清零、突破单 Run 上限。
    budget = BudgetTracker.from_budget_json(snapshot.budget_json, snapshot.usage_json)
    # 默认不启用兜底：注入 client（测试/工厂）时模型由调用方决定。
    allow_fallback = False
    if llm_factory is not None:
        client = llm_factory()
    else:
        # BYOK：优先用该账户自己在「模型 API 设置」里保存的 Key；没有就失败并给出可操作原因，
        # 不退回共享 Key（线上 LLM_KEY_MODE=system 时 client_kwargs 返回 {} → 走 .env）。
        from services import llm_config_service  # 延迟导入：避免 core/services 循环

        with _database().session_scope() as db:
            client_kwargs = llm_config_service.client_kwargs(db, snapshot.owner_email)
        if not client_kwargs and llm_config_service.key_mode() == llm_config_service.KEY_MODE_BYOK:
            _finalize_failure(
                run_id=run_id,
                worker_id=worker_id,
                lease_epoch=snapshot.lease_epoch,
                code=ErrorCode.LLM_CONFIG_REQUIRED,
                message=(
                    "该账户还没有配置模型 API：请登录后在「模型 API 设置」里填写"
                    "自己的 base_url / model / api_key（平台不带模型额度）。"
                ),
                warnings=list(budget.warnings),
                usage=budget.as_dict(),
                now=now,
            )
            return
        # C1：BYOK 下也允许兜底，但只换「同供应商」的模型（见 _fallback_allowed_for_client）；
        # 注入 client（测试/工厂）仍不切换——模型由调用方决定。
        client = _make_llm_client(**client_kwargs)
        allow_fallback = _fallback_allowed_for_client(client)

    stop_event = threading.Event()
    lease_lost = threading.Event()
    renewer: threading.Thread | None = None
    if renew_thread:
        renewer = _start_lease_renewer(
            run_id=run_id,
            worker_id=worker_id,
            lease_epoch=snapshot.lease_epoch,
            stop_event=stop_event,
            lease_lost=lease_lost,
        )

    try:
        _drive_run(
            run_id=run_id,
            worker_id=worker_id,
            snapshot=snapshot,
            budget=budget,
            client=client,
            allow_fallback=allow_fallback,
            now=now,
            lease_lost=lease_lost,
        )
    except Exception as exc:  # noqa: BLE001 - 最后一道防线：绝不留下 running
        logger.exception("Run 执行异常 run=%s", run_id)
        if lease_lost.is_set():
            logger.warning("租约已丢失，跳过异常终结写回 run=%s", run_id)
            return
        _finalize_failure(
            run_id=run_id,
            worker_id=worker_id,
            lease_epoch=snapshot.lease_epoch,
            code=ErrorCode.INTERNAL,
            message=f"{type(exc).__name__}: {exc}",
            warnings=list(budget.warnings),
            usage=budget.as_dict(),
            now=now,
        )
    finally:
        stop_event.set()
        if renewer is not None:
            renewer.join(timeout=float(C.LEASE_RENEW_SECONDS) + 1.0)


def _start_lease_renewer(
    *,
    run_id: str,
    worker_id: str,
    lease_epoch: int,
    stop_event: threading.Event,
    lease_lost: threading.Event,
) -> threading.Thread:
    """后台续约线程；``renew_lease`` 返回 False 即视为租约丢失。"""

    def _loop() -> None:
        run_repo, _ = _repositories()
        while not stop_event.wait(float(C.LEASE_RENEW_SECONDS)):
            try:
                with _database().session_scope() as db:
                    run = run_repo.get_run(db, run_id)
                    if run is None:
                        logger.warning("续约时 Run 已消失，停止续约 run=%s", run_id)
                        lease_lost.set()
                        return
                    ok = run_repo.renew_lease(
                        db,
                        run,
                        worker_id=worker_id,
                        lease_epoch=int(lease_epoch),
                        lease_seconds=C.LEASE_SECONDS,
                        now_epoch=int(time.time()),
                    )
            except Exception:  # noqa: BLE001 - 续约异常不致命
                logger.exception("租约续约异常 run=%s", run_id)
                continue
            if not ok:
                logger.warning("租约续约失败，标记丢失 run=%s worker=%s", run_id, worker_id)
                lease_lost.set()
                return

    thread = threading.Thread(target=_loop, name=f"lease-{run_id[:8]}", daemon=True)
    thread.start()
    return thread


def _retry_scope_for(db: Any, run: Any, run_repo: Any) -> dict[str, Any] | None:
    """构建重试子 Run 的调度范围。

    父 Run 里未成功的 ``logical_key`` 由 ``retry_run`` 复制到 ``failed_steps_json``；
    已成功步骤的结构化产物（brainstorm 的 RoleResult）随 step 落库，这里读出后交给
    工作流复用，避免重复调用已成功的专家。非重试 Run / 父 Run 已不可用时返回 None。
    """

    try:
        failed_keys = [
            str(key) for key in json.loads(getattr(run, "failed_steps_json", None) or "[]")
        ]
    except (TypeError, ValueError):
        failed_keys = []
    parent_id = getattr(run, "parent_run_id", None)
    if not failed_keys or not parent_id:
        return None
    parent = run_repo.get_run(db, parent_id)
    # 只有“同一 action 的重试子 Run”才继承步骤；brainstorm→synthesis 的后续任务不继承。
    if parent is None or str(parent.action) != str(run.action):
        return None
    if RunStatus(parent.status) not in (RunStatus.failed, RunStatus.partial_succeeded):
        return None

    reused: dict[str, dict[str, Any]] = {}
    for step in run_repo.list_steps(db, parent_id):
        if StepStatus(step.status) is not StepStatus.succeeded:
            continue
        try:
            output = json.loads(step.output_json or "{}")
        except (TypeError, ValueError):
            continue
        result = output.get("result")
        if not isinstance(result, dict):
            continue
        reused[str(step.logical_key)] = {
            "step_id": step.id,
            "role_code": output.get("role_code"),
            "candidates": output.get("candidates") or {},
            "result": result,
        }
    return {
        "parent_run_id": parent_id,
        "failed_keys": failed_keys,
        "reused": reused,
        # 父 Run 是 partial_succeeded 时已提交过成功角色的对外消息：重试子 Run
        # 复用这些角色时不能再重复发消息（AC-14）；父 Run failed 则消息从未提交，
        # 子 Run 必须补齐。
        "parent_committed": RunStatus(parent.status) is RunStatus.partial_succeeded,
    }


def _drive_run(
    *,
    run_id: str,
    worker_id: str,
    snapshot: _RunSnapshot,
    budget: BudgetTracker,
    client: Any,
    allow_fallback: bool = False,
    now: Callable[[], float],
    lease_lost: threading.Event,
) -> None:
    """步骤循环：每次迭代只做“读状态 → 一步执行 → 提交”，不跨事务持有写锁。"""
    run_repo, session_repo = _repositories()
    #: C1：切兜底前记住原模型与所属步骤；兜底只用于「同一步的第二次尝试」，
    #: 一旦该步骤终结（成功或彻底失败）立即切回，后续步骤照常按原模型计费。
    escalated_from: str | None = None
    escalation_consumed = False
    escalation_key: str | None = None
    #: P1：单步骤尝试上限由 ``llm_max_retries`` 决定（默认 2 次尝试 = MAX_STEP_ATTEMPTS）。
    max_attempts = _step_attempt_limit()

    while True:
        # C1：兜底只借一次重试——上轮失败切到兜底模型后，本次迭代就是借用兜底模型的那一次；
        # 该次尝试结束（无论成败）立即在 finally 里切回原模型，后续步骤照常按原模型计费。
        using_fallback = escalated_from is not None and not escalation_consumed
        if using_fallback:
            escalation_consumed = True

        if lease_lost.is_set():
            logger.warning("租约已丢失，停止执行 run=%s", run_id)
            return

        # ---------- 1) 读取 Run/步骤状态（短事务，无模型调用） ---------- #
        with _database().session_scope() as db:
            run = run_repo.get_run(db, run_id)
            if run is None:
                return
            if SM.is_terminal_run(RunStatus(run.status)):
                return
            session = session_repo.get_session(db, run.session_id, include_deleted=True)
            if session is None or session.deleted_at:
                deleted = True
                run_deadline = None
                action = str(run.action)
            else:
                deleted = False
                run_deadline = int(run.deadline_at) if run.deadline_at else None
                action = str(run.action)
                current_status = RunStatus(run.status)

                # 取消请求优先：不执行/不提交任何新结果。
                if current_status is RunStatus.cancel_requested:
                    outcome = _make_outcome(
                        status=RunStatus.cancelled,
                        error_code=None,
                        error_message="收到取消请求，任务已终止",
                        warnings=list(budget.warnings),
                        usage=budget.as_dict(),
                    )
                    lease_epoch = int(run.lease_epoch or 0)
                    break_commit = True
                else:
                    break_commit = False
                    lease_epoch = int(run.lease_epoch or 0)

        if deleted:
            _terminate_session_deleted(
                run_id=run_id, worker_id=worker_id, lease_epoch=snapshot.lease_epoch
            )
            return
        if break_commit:
            result = _submit_outcome(
                run_id=run_id,
                worker_id=worker_id,
                lease_epoch=lease_epoch,
                outcome=outcome,
                now=now,
            )
            logger.info("取消提交 run=%s commit=%s", run_id, result)
            if result == "session_deleted":
                _terminate_session_deleted(
                    run_id=run_id, worker_id=worker_id, lease_epoch=lease_epoch
                )
            return

        # ---------- 2) 期限检查 ---------- #
        now_epoch = int(now())
        if run_deadline is not None and now_epoch >= run_deadline:
            _finalize_failure(
                run_id=run_id,
                worker_id=worker_id,
                lease_epoch=lease_epoch,
                code=ErrorCode.RUN_DEADLINE_EXCEEDED,
                message=f"Run 已超过截止时间（deadline_at={run_deadline}）",
                warnings=list(budget.warnings),
                usage=budget.as_dict(),
                now=now,
            )
            return

        # ---------- 3) 解析任务类型与步骤 ---------- #
        task_kind = _task_kind_for(action)
        if task_kind is None:
            _finalize_failure(
                run_id=run_id,
                worker_id=worker_id,
                lease_epoch=lease_epoch,
                code=ErrorCode.FEATURE_NOT_READY,
                message=f"暂不支持的 action: {action}",
                warnings=list(budget.warnings),
                usage=budget.as_dict(),
                now=now,
            )
            return
        logical_key = _logical_key_for(task_kind)

        try:
            budget.ensure_required_calls(1, purpose=logical_key)
        except BudgetExceededError as exc:
            _finalize_failure(
                run_id=run_id,
                worker_id=worker_id,
                lease_epoch=lease_epoch,
                code=exc.code,
                message=exc.message,
                warnings=list(budget.warnings),
                usage=budget.as_dict(),
                now=now,
            )
            return

        # 创建/读取步骤 + 组装上下文所需的快照（同一短事务）
        retry_scope: dict[str, Any] | None = None
        with _database().session_scope() as db:
            run = run_repo.get_run(db, run_id)
            if run is None or SM.is_terminal_run(RunStatus(run.status)):
                return
            if not _lease_owned(run, worker_id, lease_epoch):
                logger.warning("租约已丢失，停止 run=%s", run_id)
                return
            session = session_repo.get_session(db, run.session_id, include_deleted=True)
            if session is None or session.deleted_at:
                deleted = True
                run_row = None
            else:
                deleted = False
                run_row = run
                session_row = session
                product_state = session_repo.get_product_state(
                    db, run.session_id, run.base_product_version
                )
                try:
                    current_message = _latest_human_message(db, run.session_id)
                except Exception:  # noqa: BLE001 - 读不到当前消息时降级为无消息
                    logger.exception("读取当前消息失败 run=%s", run_id)
                    current_message = None

                retry_scope = _retry_scope_for(db, run, run_repo)
                role_code = STEP_ROLE.get(task_kind)
                step = run_repo.ensure_step(
                    db,
                    run,
                    logical_key=logical_key,
                    kind=task_kind.value,
                    role_code=role_code,
                    input_hash=str(run.input_hash or "") or None,
                    input_snapshot={
                        "run_id": run_id,
                        "action": action,
                        "base_product_version": int(run.base_product_version or 1),
                        "base_session_version": int(run.base_session_version or 0),
                    },
                    now_iso=_now_iso(),
                )
                step_status = StepStatus(step.status)
                attempt_count = int(step.attempt_count or 0)
                step_error_code = step.error_code

        if deleted:
            _terminate_session_deleted(
                run_id=run_id, worker_id=worker_id, lease_epoch=lease_epoch
            )
            return

        # 已成功的步骤：新执行顺序下“步骤成功”与结果提交同事务，Run 必已终结
        # （execute_run 的早退已覆盖）。若仍遇到 succeeded 且 Run 未终结，只可能是
        # 旧版本崩溃残留（步骤成功但结果未落库）→ 必须重新执行，禁止用空 outcome
        # 伪造成功（SRV-02）。
        if step_status is StepStatus.succeeded:
            logger.warning(
                "发现步骤成功但结果未提交（旧版本残留），重新执行 run=%s key=%s",
                run_id,
                logical_key,
            )
            run_repo, _ = _repositories()
            try:
                with _database().session_scope() as db:
                    step = run_repo.get_step_by_key(db, run_id, logical_key)
                    if step is not None:
                        run_repo.requeue_uncommitted_step(db, step, now_iso=_now_iso())
            except AppError:
                raise
            except Exception:  # noqa: BLE001 - 复位失败则交给下方正常失败路径
                logger.exception("复位未提交步骤失败 run=%s key=%s", run_id, logical_key)
            step_status = StepStatus.failed

        # 尝试次数已耗尽（含崩溃边界已启动过的尝试）→ 直接失败。
        if attempt_count >= max_attempts:
            _finalize_failure(
                run_id=run_id,
                worker_id=worker_id,
                lease_epoch=lease_epoch,
                code=str(step_error_code or ErrorCode.INTERNAL),
                message=f"步骤 {logical_key} 已用尽 {max_attempts} 次尝试",
                warnings=list(budget.warnings),
                usage=budget.as_dict(),
                now=now,
            )
            return

        dispatch = _resolve_dispatch(task_kind)
        if dispatch is None:
            _start_step_attempt(
                run_id=run_id,
                logical_key=logical_key,
                worker_id=worker_id,
                lease_epoch=lease_epoch,
            )
            _finish_step(
                run_id=run_id,
                logical_key=logical_key,
                status=StepStatus.failed,
                error_code=ErrorCode.FEATURE_NOT_READY,
                error_message=f"任务类型 {task_kind.value} 尚未实现",
                worker_id=worker_id,
                lease_epoch=lease_epoch,
            )
            _finalize_failure(
                run_id=run_id,
                worker_id=worker_id,
                lease_epoch=lease_epoch,
                code=ErrorCode.FEATURE_NOT_READY,
                message=f"任务类型 {task_kind.value} 尚未实现（M1 仅支持 clarify）",
                warnings=list(budget.warnings),
                usage=budget.as_dict(),
                now=now,
            )
            return

        # ---------- 4) 启动一次步骤尝试（短事务） ---------- #
        attempt_no = _start_step_attempt(
            run_id=run_id,
            logical_key=logical_key,
            worker_id=worker_id,
            lease_epoch=lease_epoch,
        )
        if attempt_no is None:
            logger.warning("无法启动步骤尝试，结束 run=%s key=%s", run_id, logical_key)
            return

        # ---------- 5) 调工作流（事务外；只读会话） ---------- #
        workflow_db = _database().new_session()
        step_started_at = now()
        deadline_epoch = run_deadline or int(step_started_at + budget.run_timeout_seconds)
        remaining = float(int(deadline_epoch) - int(step_started_at))
        workflow_timeout = min(float(budget.step_timeout_seconds), max(0.0, remaining))

        ctx = StepContext(
            db=workflow_db,
            run=run_row,
            session=session_row,
            product_state=product_state,
            current_message=current_message,
            task_kind=task_kind,
            llm=BudgetedLLM(
                client,
                budget,
                on_reserve=lambda: _persist_budget(
                    run_id=run_id,
                    worker_id=worker_id,
                    lease_epoch=lease_epoch,
                    budget=budget,
                ),
            ),
            budget=budget,
            worker_id=worker_id,
            lease_epoch=lease_epoch,
            deadline_epoch=int(deadline_epoch),
            retry_scope=retry_scope,
            attempt_no=int(attempt_no),
        )
        try:
            outcome = _invoke_dispatch(dispatch, ctx, workflow_timeout)
        except BudgetExceededError as exc:
            workflow_db.close()
            _finish_step(
                run_id=run_id,
                logical_key=logical_key,
                status=StepStatus.failed,
                error_code=exc.code,
                error_message=exc.message,
                worker_id=worker_id,
                lease_epoch=lease_epoch,
            )
            _finalize_failure(
                run_id=run_id,
                worker_id=worker_id,
                lease_epoch=lease_epoch,
                code=exc.code,
                message=exc.message,
                warnings=list(budget.warnings),
                usage=budget.as_dict(),
                now=now,
            )
            return
        except LLMError as exc:
            workflow_db.close()
            logger.warning(
                "上游调用失败 run=%s key=%s attempt=%s code=%s retryable=%s",
                run_id,
                logical_key,
                attempt_no,
                exc.code,
                exc.retryable,
            )
            _finish_step(
                run_id=run_id,
                logical_key=logical_key,
                status=StepStatus.failed,
                error_code=exc.code,
                error_message=str(exc),
                worker_id=worker_id,
                lease_epoch=lease_epoch,
            )
            # 失败也要落盘：可重试失败后接管者必须看到已消耗的调用次数。
            _persist_budget(
                run_id=run_id,
                worker_id=worker_id,
                lease_epoch=lease_epoch,
                budget=budget,
            )
            if exc.retryable and attempt_no < max_attempts and not lease_lost.is_set():
                # 第一次失败后升级到兜底模型再试一次：慢一点但更强，换成功率。
                # C1：只对「换模型有意义」的错误码切换（输出不合规 / 限流），并按客户端来源
                # 决定是否允许；切换后记录原模型，该步骤一终结就切回。
                previous_model = str(getattr(client, "model", "") or "")
                if _escalate_model(client, allow=allow_fallback, code=exc.code):
                    escalated_from = previous_model or None
                    escalation_consumed = False
                    escalation_key = logical_key
                    logger.warning(
                        "event=runner.model_fallback run=%s key=%s code=%s from=%s to=%s",
                        run_id,
                        logical_key,
                        exc.code,
                        previous_model,
                        getattr(client, "model", ""),
                    )
                continue  # 下一步循环重新 start_step（attempt 2）
            _finalize_failure(
                run_id=run_id,
                worker_id=worker_id,
                lease_epoch=lease_epoch,
                code=exc.code,
                message=str(exc),
                warnings=list(budget.warnings),
                usage=budget.as_dict(),
                now=now,
            )
            return
        except (asyncio.TimeoutError, TimeoutError) as exc:
            workflow_db.close()
            _finish_step(
                run_id=run_id,
                logical_key=logical_key,
                status=StepStatus.failed,
                error_code=ErrorCode.RUN_DEADLINE_EXCEEDED,
                error_message=str(exc) or "步骤执行超时",
                worker_id=worker_id,
                lease_epoch=lease_epoch,
            )
            # 步骤级超时统一映射到已注册的 RUN_DEADLINE_EXCEEDED（前端按 code 分支）。
            code = ErrorCode.RUN_DEADLINE_EXCEEDED
            _finalize_failure(
                run_id=run_id,
                worker_id=worker_id,
                lease_epoch=lease_epoch,
                code=code,
                message=f"步骤 {logical_key} 超时",
                warnings=list(budget.warnings),
                usage=budget.as_dict(),
                now=now,
            )
            return
        except Exception as exc:  # noqa: BLE001 - 步骤执行期任何异常都必须把步骤收口为 failed（最后一道防线）
            workflow_db.close()
            _finish_step(
                run_id=run_id,
                logical_key=logical_key,
                status=StepStatus.failed,
                error_code=ErrorCode.INTERNAL,
                error_message=f"{type(exc).__name__}: {exc}",
                worker_id=worker_id,
                lease_epoch=lease_epoch,
            )
            raise
        finally:
            try:
                workflow_db.close()
            except Exception:  # noqa: BLE001 - 关连接失败不能掩盖主流程的异常
                logger.warning("event=runner.workflow_db_close_failed run=%s", run_id, exc_info=True)
            # C1：兜底只借这一次重试；尝试结束（成功/失败/超时/异常）都切回原模型。
            if using_fallback and escalated_from is not None:
                _restore_model(client, escalated_from)
                logger.info(
                    "event=runner.model_restored run=%s from=%s to=%s",
                    run_id,
                    getattr(client, "model", ""),
                    escalated_from,
                )
                escalated_from = None
                escalation_consumed = False
                escalation_key = None

        # 工作流返回了非 RunOutcome（多半是契约误用）
        if not hasattr(outcome, "status"):
            _finish_step(
                run_id=run_id,
                logical_key=logical_key,
                status=StepStatus.failed,
                error_code=ErrorCode.INTERNAL,
                error_message="工作流返回值不是 RunOutcome",
                worker_id=worker_id,
                lease_epoch=lease_epoch,
            )
            raise TypeError(f"工作流返回值不是 RunOutcome: {type(outcome)!r}")

        # ---------- 6) 预算兜底：模型调用把预算打穿则丢弃结果 ---------- #
        if budget.exceeded:
            _finish_step(
                run_id=run_id,
                logical_key=logical_key,
                status=StepStatus.failed,
                error_code=budget.exceeded_code or ErrorCode.BUDGET_EXCEEDED,
                error_message=budget.exceeded_reason,
                worker_id=worker_id,
                lease_epoch=lease_epoch,
            )
            _finalize_failure(
                run_id=run_id,
                worker_id=worker_id,
                lease_epoch=lease_epoch,
                code=budget.exceeded_code or ErrorCode.BUDGET_EXCEEDED,
                message=budget.exceeded_reason or "预算超限",
                warnings=list(budget.warnings),
                usage=budget.as_dict(),
                now=now,
            )
            return

        # ---------- 7) 提交结果（步骤成功与结果同事务写入，SRV-02） ---------- #
        # 注意：这里不再先写 step=succeeded。步骤成功由 _attach_step_success_hook
        # 塞进 apply_outcome 的提交事务，避免“步骤已成功但结果未落库”的空成功。

        # 步骤账本先落盘：接管者据此继续累计（跨 epoch 预算）。
        _persist_budget(
            run_id=run_id,
            worker_id=worker_id,
            lease_epoch=lease_epoch,
            budget=budget,
        )

        if lease_lost.is_set():
            logger.warning("提交前租约已丢失，丢弃结果 run=%s", run_id)
            return

        # 结果 usage 统一由 runner 的账本覆盖（工作流可留空）。
        try:
            outcome.usage = budget.as_dict()
        except Exception:  # noqa: BLE001 - RunOutcome 是 dataclass，正常可写；失败只丢 usage
            # 账本覆盖失败说明工作流返回了非预期对象：继续跑会写进错误的用量，
            # 至少要把这里暴露出来（run 详情里的 usage 会因此缺失）。
            logger.warning("event=runner.usage_assign_failed run=%s", run_id, exc_info=True)
        warnings = list(getattr(outcome, "warnings", []) or [])
        warnings.extend(w for w in budget.warnings if w not in warnings)
        try:
            outcome.warnings = warnings
        except Exception:  # noqa: BLE001 - warnings 写入失败只影响诊断信息
            logger.warning("event=runner.warnings_assign_failed run=%s", run_id, exc_info=True)

        _attach_step_success_hook(outcome, run_id=run_id, logical_key=logical_key)

        result = _submit_outcome(
            run_id=run_id,
            worker_id=worker_id,
            lease_epoch=lease_epoch,
            outcome=outcome,
            now=now,
        )
        logger.info("运行结果提交 run=%s status=%s commit=%s", run_id, outcome.status, result)
        if result in ("applied", "already_terminal"):
            return
        if result in ("lease_lost", "missing"):
            # 结果未落库：步骤保持 running，由恢复流程重跑（≤ MAX_STEP_ATTEMPTS 次）。
            logger.warning(
                "结果未提交，步骤留待重跑 run=%s key=%s commit=%s", run_id, logical_key, result
            )
            return
        # session_deleted / error：步骤与 Run 都必须显式失败，绝不留下“成功但无结果”。
        _finish_step(
            run_id=run_id,
            logical_key=logical_key,
            status=StepStatus.failed,
            error_code=(
                ErrorCode.NOT_FOUND if result == "session_deleted" else ErrorCode.INTERNAL
            ),
            error_message=f"结果提交失败（{result}）",
            worker_id=worker_id,
            lease_epoch=lease_epoch,
        )
        if result == "session_deleted":
            _terminate_session_deleted(
                run_id=run_id, worker_id=worker_id, lease_epoch=lease_epoch
            )
            return
        # apply_outcome 异常：步骤已显式失败 → 兜底失败终结（不留下 running）
        _force_terminal(
            run_id=run_id,
            worker_id=worker_id,
            lease_epoch=lease_epoch,
            status=RunStatus.failed,
            error_code=ErrorCode.INTERNAL,
            error_message="结果提交失败，任务已终止",
            bump_session_version=True,
        )
        return


