"""M2 四角色 brainstorm 工作流（FR-04B / FR-04C）。

一次 ``TaskKind.brainstorm`` 运行会：

1. 用 :func:`services.reducer.select_roles` 按 PRD 的确定性规则决定本轮跑哪些角色
   （全员 / 指定 / 自动分配）；
2. **逐角色独立执行**：每个角色一个 step（``logical_key=brainstorm.role.<role>``，
   ``kind=role_draft``），各自用提交前历史快照 + 同一 ``base_product_version``
   构建上下文——因此**四角色首轮互不可见**（同轮产物只在本进程内存里，不落库、
   不进任何角色的上下文）；
3. 用 ``ctx.llm.complete_json(json_schema=RoleResult)`` 取结构化输出并做严格校验；
   校验失败**最多修复一次**（回喂错误），仍失败则该角色 step ``failed``、其余继续；
4. 成功角色的候选用 ``run_repo.reserve_candidate_id`` 登记到 staging
   (``(run_id, step_id, local_id) → 服务器 ID``)，映射写进 ``step.output_json``；
   **原始 JSON 绝不进产品消息**，消息正文只有 ``display_text``；
5. 交给 :func:`services.reducer.merge_role_results` 确定性归并，产出
   ``product_state(version+1)`` 与 ``product_state.updated`` 事件。

失败语义：

* 全部角色都失败 → ``RunOutcome(status=failed, error_code=MODEL_OUTPUT_INVALID)``；
* 部分角色失败 → ``partial_succeeded``，成功角色的结果照常合并；
* 预算超限 → ``failed(BUDGET_EXCEEDED)``（不再继续调用模型）；
* 其余 ``LLMError``（限流/不可用/超时）**向上抛**，交给 runner 的重试与 run 终结逻辑。

本模块**不提交**产品状态/消息/事件——这些由 ``RunOutcome`` 交给 runner 的事务提交；
只把 staging（step 与候选登记）写进短事务，避免依赖 runner 的长事务。
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

import time
from dataclasses import dataclass, field
from typing import Any

from repositories import session_repo
from services import number_guard
from services.evidence_guard import assert_role_result_refs, normalize_message_refs
from domain.contracts import (
    MAX_CONTEXT_INPUT_TOKENS,
    MAX_OUTPUT_TOKENS,
    SCHEMA_VERSION,
    STEP_TIMEOUT_SECONDS,
    EventType,
    MessageStage,
    MessageStatus,
    ProductState,
    RoleCode,
    RoleResult,
    RunStatus,
    SenderKind,
    StepStatus,
    TaskKind,
    TargetRole,
    canonical_json,
    new_id,
    utc_now_iso,
)
from domain.errors import AppError, ErrorCode
from services.context_builder import build_context
from services.reducer import (
    RoleOutput,
    merge_role_results,
    role_logical_key,
    select_roles,
)

from workflows.brainstorm_prompts import (  # noqa: F401
    MAX_REPAIR_ROUNDS,
    REPAIR_INSTRUCTION,
    ROLE_MAX_OUTPUT_TOKENS,
    ROLE_STEP_KIND,
    _PURPOSE_PREFIX,
    _role_messages,
)
from workflows.brainstorm_role import (  # noqa: F401
    _begin_role_step,
    _coerce_metadata,
    _complete_role,
    _finish_role_step,
    _generate_role_result,
    _llm_error_class,
    _output_invalid_error,
    _register_candidates,
    _run_role,
    _validate_role_result,
)
from workflows.brainstorm_support import (  # noqa: F401
    _RoleRun,
    _brainstorm_content,
    _current_message,
    _ensure_budget,
    _format_validation_error,
    _max_context_tokens,
    _merge_usage,
    _reference_sets,
    _reference_texts,
    _remaining_timeout,
    _require_run,
    _resolve_target,
    _run_id,
    _session_id,
    _staging_scope,
    _target_from_text,
    _usage_from,
)


def _role_message(outcome: _RoleRun) -> Any:
    """把角色 display_text 变成一条对外消息（**只含 display_text**）。"""

    from services.command_service import OutgoingMessage

    assert outcome.result is not None
    text = outcome.result.display_text.strip()
    return OutgoingMessage(
        content=text,
        sender_kind=SenderKind.agent,
        role_code=outcome.role_code,
        stage=MessageStage.brainstorm,
        status=MessageStatus.completed,
    )


def _has_display_content(outcome: _RoleRun) -> bool:
    """C7：角色是否产出了可展示正文。

    ``RoleResult`` 的模型校验已拒绝空 ``display_text``（修复轮重试一次后仍为空即整席
    失败）；这里再做一次防御性归类：任何没有 display_text 的 run 都按失败处理——不合并
    其 claims/options、不发对外消息、不计入 succeeded，让重试/失败路径接手，而不是
    「付费成功但用户什么也看不到」。
    """

    return outcome.result is not None and bool(outcome.result.display_text.strip())


def _id_factory_from(stage_maps: dict[RoleCode, dict[str, dict[str, str]]]):
    """归并时的 ID 工厂：优先复用 staging 已登记的服务器 ID。"""

    def factory(kind: str, local_id: str, role_code: str) -> str:
        mapped = stage_maps.get(RoleCode(role_code), {}).get(local_id)
        if mapped:
            return mapped["id"]
        return new_id()

    return factory


def _reused_role_run(ctx: Any, role_code: RoleCode) -> _RoleRun | None:
    """重试子 Run：从父 Run 已成功的角色 step 复用产物；无可用产物时返回 None。"""

    scope = getattr(ctx, "retry_scope", None)
    if not isinstance(scope, dict):
        return None
    entry = (scope.get("reused") or {}).get(role_logical_key(role_code))
    if not isinstance(entry, dict):
        return None
    raw = entry.get("result")
    if not isinstance(raw, dict):
        return None
    try:
        result = RoleResult.model_validate(raw)
    except Exception:  # noqa: BLE001 - 父 step 产物不可解析时退化为重新调用该角色
        # 退化是设计（宁可重跑角色，也不为一条坏缓存卡住整轮），但要留痕：
        # 否则「重试为什么又调了一遍模型」在日志里看不到原因。
        logger.warning(
            "event=brainstorm.retry_scope_result_unreadable role=%s",
            role_code,
            exc_info=True,
        )
        return None
    if result.role_code is not role_code:
        return None
    return _RoleRun(
        role_code=role_code,
        step_id=str(entry.get("step_id") or ""),
        result=result,
        stage_map=dict(entry.get("candidates") or {}),
        reused=True,
    )


async def run_brainstorm(ctx: Any):
    """执行一轮四角色 brainstorm，返回 ``RunOutcome``（不提交事务）。"""

    from services.command_service import RunOutcome

    state = getattr(ctx, "product_state", None)
    if not isinstance(state, ProductState):
        return RunOutcome(
            status=RunStatus.failed,
            error_code=ErrorCode.INVALID_REQUEST,
            error_message="缺少产品状态快照，无法执行角色评审",
        )

    run_id = _run_id(ctx)
    if not run_id:
        return RunOutcome(
            status=RunStatus.failed,
            error_code=ErrorCode.INVALID_REQUEST,
            error_message="缺少运行上下文，无法执行角色评审",
        )

    warnings: list[str] = []
    usage: dict[str, Any] = {}
    content = _brainstorm_content(ctx)
    target = _resolve_target(ctx)
    roles = select_roles(target, content, state)
    warnings.append(f"本轮角色分配：{'、'.join(role.value for role in roles)}（target={_target_value(target)}）")

    # 重试子 Run：父 Run 未成功的角色重新调用，已成功角色直接复用其持久化产物。
    retry_scope = getattr(ctx, "retry_scope", None)
    retry_failed = (
        {str(key) for key in retry_scope.get("failed_keys") or []}
        if isinstance(retry_scope, dict)
        else set()
    )
    reused: dict[RoleCode, _RoleRun] = {}
    run_roles: list[RoleCode] = []
    for role_code in roles:
        if isinstance(retry_scope, dict) and role_logical_key(role_code) not in retry_failed:
            reused_run = _reused_role_run(ctx, role_code)
            if reused_run is not None:
                reused[role_code] = reused_run
                continue
        run_roles.append(role_code)
    if isinstance(retry_scope, dict):
        reused_names = "、".join(role.value for role in roles if role in reused) or "无"
        run_names = "、".join(role.value for role in run_roles) or "无"
        warnings.append(
            f"重试调度：只执行失败步骤（{run_names}），复用父 Run 已成功角色（{reused_names}）"
        )

    try:
        _ensure_budget(ctx, len(run_roles))
    except AppError as exc:
        return RunOutcome(
            status=RunStatus.failed,
            error_code=str(exc.code),
            error_message=str(exc.message or exc),
            warnings=warnings,
            usage=usage,
            session_phase=None,
            brief_status=None,
        )

    # FR-04C：引用归属校验（本会话 + 公开知识域），一次查询供本轮所有角色复用。
    allowed_evidence_ids, allowed_message_ids, message_seq_to_id = _reference_sets(
        ctx, state
    )
    # AC-20：来源原文（消息正文 + 证据摘录）也只需一次查询，用于数字可追溯性校验。
    message_texts, evidence_texts = _reference_texts(ctx, state)

    role_runs: list[_RoleRun] = []
    for role_code in roles:
        if role_code in reused:
            role_runs.append(reused[role_code])
            continue
        try:
            role_runs.append(
                await _run_role(
                    ctx,
                    role_code=role_code,
                    state=state,
                    run_id=run_id,
                    warnings=warnings,
                    usage=usage,
                    allowed_evidence_ids=allowed_evidence_ids,
                    allowed_message_ids=allowed_message_ids,
                    message_seq_to_id=message_seq_to_id,
                    message_texts=message_texts,
                    evidence_texts=evidence_texts,
                )
            )
        except AppError as exc:
            # 预算/上下文类终止性错误：停止本轮，不再调用模型
            warnings.append(f"角色 {role_code.value} 中止：{str(exc.message or exc)[:200]}")
            return RunOutcome(
                status=RunStatus.failed,
                error_code=str(exc.code),
                error_message=str(exc.message or exc),
                warnings=warnings,
                usage=usage,
                session_phase=None,
                brief_status=None,
            )

    succeeded = [run for run in role_runs if _has_display_content(run)]
    failed = [run for run in role_runs if not _has_display_content(run)]

    events: list[dict[str, Any]] = []
    for run in role_runs:
        ok = _has_display_content(run)
        payload = {
            "role_code": run.role_code.value,
            "step_id": run.step_id,
            "status": "succeeded" if ok else "failed",
            "claim_count": len(run.result.claims) if ok and run.result is not None else 0,
            "option_count": len(run.result.option_proposals) if ok and run.result is not None else 0,
        }
        if run.reused:
            payload["reused"] = True
            payload["source_run_id"] = (
                retry_scope.get("parent_run_id") if isinstance(retry_scope, dict) else None
            )
        events.append({"type": EventType.role_completed.value, "payload": payload})

    if not succeeded:
        # 所有角色都没成：若原因包含瞬时上游错误，原样上抛给 runner 做步骤级重试；
        # 否则是输出/协议问题，按 MODEL_OUTPUT_INVALID 收口。
        transient = next(
            (run.transient_error for run in role_runs if run.transient_error is not None), None
        )
        if transient is not None:
            raise transient
        return RunOutcome(
            status=RunStatus.failed,
            error_code=ErrorCode.MODEL_OUTPUT_INVALID,
            error_message="所有角色的输出都未通过校验，本轮没有可合并的产物",
            warnings=warnings,
            usage=usage,
            events=events,
            session_phase=None,
            brief_status=None,
        )

    messages: list[Any] = []
    skip_reused_messages = bool(
        isinstance(retry_scope, dict) and retry_scope.get("parent_committed")
    )
    for run in succeeded:
        if run.reused and skip_reused_messages:
            # 父 Run（partial_succeeded）已提交过这些角色的对外消息，重试子 Run
            # 只补新执行角色，避免聊天里出现重复发言。
            continue
        message = _role_message(run)
        if message.content:
            messages.append(message)
        else:
            warnings.append(f"角色 {run.role_code.value} 的 display_text 为空，已跳过对外消息")

    stage_maps = {run.role_code: run.stage_map for run in succeeded}
    outputs = [
        RoleOutput(
            role_code=run.role_code,
            logical_key=role_logical_key(run.role_code),
            result=run.result,
        )
        for run in succeeded
        if run.result is not None
    ]
    merged = merge_role_results(
        state,
        outputs,
        run_id=run_id,
        id_factory=_id_factory_from(stage_maps),
    )

    payload = merged.model_dump(mode="json")
    payload.update(
        {
            "version": state.version + 1,
            "created_at": utc_now_iso(),
            "source_run_id": run_id,
            "schema_version": SCHEMA_VERSION,
            # 本轮缺席的专家角色随快照落库：后续审计与报告都会据此标注
            # 「产物是在部分专家缺席下合并的」，避免残缺状态被当成完整讨论。
            "absent_roles": [run.role_code.value for run in failed],
        }
    )
    new_state = ProductState.model_validate(payload)

    events.append(
        {
            "type": EventType.product_state_updated.value,
            "payload": {"product_version": new_state.version},
        }
    )

    status = RunStatus.succeeded if not failed else RunStatus.partial_succeeded
    if failed:
        warnings.append(
            f"{len(failed)} 个角色本轮失败（{'、'.join(run.role_code.value for run in failed)}），"
            "其余角色的产物已合并"
        )
        # AC-14：部分成功时不自动排主持人归并 —— 先把「只重调失败专家」的机会留给用户，
        # 否则 synthesis 子 Run 会占住 active_run_id，重试直接被 SESSION_BUSY 拒绝。
        warnings.append("主持人归并未自动开始；请先重试失败专家，成功后会自动生成归并报告")

    return RunOutcome(
        status=status,
        product_state=new_state,
        messages=messages,
        events=events,
        result_product_version=new_state.version,
        warnings=warnings,
        usage=usage,
        session_phase=None,
        brief_status=None,
        # FR-04D：四角色观点合并后交给主持人归并（决策建议/分歧/未解决缺口），
        # 子 Run 由 apply_outcome 在同一事务内排入，避免本 Run 变成并行观点清单。
        # 有角色失败时（partial_succeeded）不排：留给用户重试失败专家，重试成功后
        # 由那次 Run 排入「必要汇总」（AC-14）。
        follow_up=None if failed else TaskKind.synthesis,
    )


def _target_value(target: TargetRole) -> str:
    return target.value if isinstance(target, TargetRole) else str(target)


__all__ = [
    "ROLE_STEP_KIND",
    "ROLE_MAX_OUTPUT_TOKENS",
    "MAX_REPAIR_ROUNDS",
    "REPAIR_INSTRUCTION",
    "run_brainstorm",
]
