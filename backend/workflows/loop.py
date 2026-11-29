"""Loop Studio 五阶段闭环工作流（契约 §5.3）。

一次 ``TaskKind.loop_round`` 运行按固定顺序跑五个阶段：

``ideate`` → ``validate`` → ``develop`` → ``test`` → ``evaluate``

每个阶段都是独立 step（``logical_key=loop.stage.<stage>``、``kind=loop_stage``），
用一次 ``complete_json`` 取结构化产物，结构失败最多修复一次；阶段之间只通过
**摘要**传递上下文（原始 JSON 不回流）。``evaluate`` 之后用
:mod:`services.loop_harness` 的确定性规则覆盖模型自评分与结论。

事务纪律：本模块**不提交**产品状态 / 消息 / 事件（交给 ``RunOutcome`` 与 runner 的
同事务提交），只把 staging（step 行、阶段结果、产物）写进独立短事务，因此中途崩溃后
可以用同一 Run 重放：已完成的阶段会从 ``loop_stage_results`` 还原，不再重复调模型。

失败语义：

* 缺少 ``loop_id`` / ``loop_round`` 预算参数 → ``failed(INVALID_REQUEST)``；
* 预算不足（本轮至少需要 5 次上游调用）→ ``failed(BUDGET_EXCEEDED)``，不写 product_state；
* 某阶段结构输出始终无法通过校验 → ``failed(MODEL_OUTPUT_INVALID)``；
* 某阶段确定性校验给出阻塞项 → 该阶段 step ``failed``，但**继续执行后续阶段**，
  Run 最终为 ``partial_succeeded``；
* 其余 ``LLMError``（限流/不可用）向上抛，交给 runner 的重试逻辑。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

from domain.contracts import (
    SCHEMA_VERSION,
    STEP_TIMEOUT_SECONDS,
    Claim,
    ClaimKind,
    ClaimStatus,
    DecisionItem,
    DecisionStatus,
    EventType,
    FeaturePriority,
    IssueStatus,
    LoopArtifactKind,
    LoopMvpSpec,
    LoopRoundStatus,
    LoopScoreCard,
    LoopStage,
    LoopStageStatus,
    LoopStatus,
    LoopTestReport,
    LoopUpdatedPayload,
    LoopValidation,
    LoopVerdict,
    MessageStage,
    MessageStatus,
    OptionItem,
    OriginKind,
    ProductState,
    PrototypeSpec,
    RunStatus,
    SenderKind,
    StepStatus,
    TaskKind,
    UnresolvedIssue,
    canonical_json,
    new_id,
    utc_now_iso,
)
from domain.errors import AppError, ErrorCode
from services import loop_harness
from services.command_service import OutgoingMessage, RunOutcome

from workflows.loop_prompts import (  # noqa: F401
    LOOP_STEP_KIND,
    MAX_REPAIR_ROUNDS,
    REPAIR_INSTRUCTION,
    REQUIRED_UPSTREAM_CALLS,
    STAGE_ARTIFACT_KINDS,
    STAGE_ARTIFACT_TITLES,
    STAGE_KEYS,
    STAGE_MODELS,
    _STAGE_LABELS,
    _VERDICT_LABELS,
)
from workflows.loop_round import (  # noqa: F401
    _complete_stage,
    _deterministic_blockers,
    _finalize_scorecard,
    _generate_stage,
    _prior_summary,
    _run_stage,
    _stage_purpose,
    _stage_summary,
)
from workflows.loop_stage import (  # noqa: F401
    _begin_stage_step,
    _finish_stage,
    _load_completed_stages,
    _read_loop_state,
)
from workflows.loop_state import (  # noqa: F401
    _build_product_state,
    _display_text,
    _feature_claim_text,
    _loop_event,
)
from workflows.loop_support import (  # noqa: F401
    _LoopParams,
    _StageRun,
    _append_new,
    _as_int,
    _clip,
    _current_message,
    _current_message_id,
    _dedupe_text,
    _ensure_budget,
    _format_validation_error,
    _loop_budget_value,
    _merge_usage,
    _output_invalid_error,
    _remaining_timeout,
    _resolve_params,
    _run_id,
    _session_id,
    _session_version,
    _staging_scope,
    _usage_from,
)


def _apply_success(
    db: Any,
    *,
    loop_id: str,
    ordinal: int,
    run_id: str,
    score: int,
    verdict: LoopVerdict,
    loop_status: LoopStatus,
) -> None:
    from repositories import loop_repo

    now_iso = utc_now_iso()
    loop = loop_repo.get_loop(db, loop_id)
    if loop is None:  # pragma: no cover - 同一事务内正常存在
        return
    round_row = loop_repo.get_round(db, loop_id=loop_id, ordinal=ordinal)
    if round_row is not None:
        loop_repo.update_round(
            db,
            round_row,
            status=LoopRoundStatus.done,
            score=score,
            verdict=verdict,
            finished_at=now_iso,
        )
    loop_repo.touch_loop(
        db,
        loop,
        status=loop_status,
        current_round=ordinal,
        latest_run_id=run_id,
        loop_version=int(loop.loop_version or 1) + 1,
        now_iso=now_iso,
    )


def _apply_failure(
    db: Any, *, loop_id: str, ordinal: int, run_id: str
) -> None:
    from repositories import loop_repo

    now_iso = utc_now_iso()
    loop = loop_repo.get_loop(db, loop_id)
    if loop is None:  # pragma: no cover
        return
    round_row = loop_repo.get_round(db, loop_id=loop_id, ordinal=ordinal)
    if round_row is not None:
        loop_repo.update_round(
            db,
            round_row,
            status=LoopRoundStatus.failed,
            finished_at=now_iso,
        )
    loop_repo.touch_loop(
        db,
        loop,
        status=LoopStatus.failed,
        latest_run_id=run_id,
        loop_version=int(loop.loop_version or 1) + 1,
        now_iso=now_iso,
    )


def _failure_apply(params: _LoopParams | None, run_id: str | None):
    if params is None or not run_id:
        return None
    loop_id = params.loop_id
    ordinal = params.ordinal

    def _apply(db: Any) -> None:
        _apply_failure(db, loop_id=loop_id, ordinal=ordinal, run_id=run_id)

    return _apply


def _failed_outcome(
    *,
    code: str,
    message: str,
    params: _LoopParams | None,
    run_id: str | None,
    warnings: list[str] | None = None,
    usage: dict[str, Any] | None = None,
) -> RunOutcome:
    return RunOutcome(
        status=RunStatus.failed,
        error_code=code,
        error_message=_clip(message, 1000),
        warnings=list(warnings or []),
        usage=dict(usage or {}),
        events=[],
        session_phase=None,
        brief_status=None,
        apply=_failure_apply(params, run_id),
    )


async def run_loop_round(ctx: Any) -> RunOutcome:
    """执行一轮 Loop Studio 闭环（契约 §5.3）。"""

    state = getattr(ctx, "product_state", None)
    run_id = _run_id(ctx)
    if state is None:
        return _failed_outcome(
            code=ErrorCode.INVALID_REQUEST,
            message="缺少产品状态，无法执行 loop 阶段",
            params=None,
            run_id=run_id,
        )
    params = _resolve_params(ctx)
    if params is None:
        return _failed_outcome(
            code=ErrorCode.INVALID_REQUEST,
            message="缺少 loop_id 或 loop_round 预算参数，无法执行 loop 阶段",
            params=None,
            run_id=run_id,
        )
    loop_state = _read_loop_state(params.loop_id)
    if loop_state is None:
        return _failed_outcome(
            code=ErrorCode.NOT_FOUND,
            message=f"闭环不存在：{params.loop_id}",
            params=params,
            run_id=run_id,
        )
    if not run_id:
        return _failed_outcome(
            code=ErrorCode.INVALID_REQUEST,
            message="缺少 Run 上下文，无法执行 loop 阶段",
            params=params,
            run_id=None,
        )

    # accepted loop version：排期时已经 +1，这里按契约再 +1 作为本轮提交后的版本。
    loop_version = int(loop_state["loop_version"]) + 1
    warnings: list[str] = []
    usage: dict[str, Any] = {}

    try:
        _ensure_budget(ctx, REQUIRED_UPSTREAM_CALLS)
    except AppError as exc:
        return _failed_outcome(
            code=ErrorCode.BUDGET_EXCEEDED,
            message=f"预算不足，本轮至少需要 {REQUIRED_UPSTREAM_CALLS} 次上游调用：{exc.message}",
            params=params,
            run_id=run_id,
            warnings=warnings,
            usage=usage,
        )
    except Exception as exc:  # noqa: BLE001 - 防御性：闭环收口异常不能让主流程崩
        return _failed_outcome(
            code=ErrorCode.INTERNAL,
            message=f"预算检查失败：{exc}",
            params=params,
            run_id=run_id,
            warnings=warnings,
            usage=usage,
        )

    completed = _load_completed_stages(params.loop_id, params.ordinal)
    stage_runs: dict[LoopStage, _StageRun] = {}
    prior: dict[Any, Any] = {}
    stage_blockers: list[str] = []
    spec: LoopMvpSpec | None = None
    validation: LoopValidation | None = None
    test_report: LoopTestReport | None = None

    for stage in list(LoopStage):
        preloaded = completed.get(stage)
        if preloaded is not None:
            parsed, artifact_id = preloaded
            blockers = _deterministic_blockers(stage, parsed, spec)
            stage_run = _StageRun(
                stage=stage,
                artifact_id=artifact_id,
                parsed=parsed,
                blockers=blockers,
                summary=_stage_summary(stage, parsed, blockers),
                reused=True,
            )
        else:
            try:
                stage_run = await _run_stage(
                    ctx,
                    stage=stage,
                    params=params,
                    state=state,
                    prior=prior,
                    spec=spec,
                    stage_blockers=stage_blockers,
                    warnings=warnings,
                    usage=usage,
                )
            except AppError as exc:
                return _failed_outcome(
                    code=exc.code,
                    message=str(exc.message)[:1000],
                    params=params,
                    run_id=run_id,
                    warnings=warnings,
                    usage=usage,
                )

        stage_runs[stage] = stage_run
        if not stage_run.ok:
            return _failed_outcome(
                code=ErrorCode.MODEL_OUTPUT_INVALID,
                message=(
                    f"{_STAGE_LABELS[stage]}阶段的输出不可用："
                    f"{stage_run.error or '结构校验失败'}"
                ),
                params=params,
                run_id=run_id,
                warnings=warnings,
                usage=usage,
            )

        if stage is LoopStage.ideate:
            spec = stage_run.parsed
        elif stage is LoopStage.validate:
            validation = stage_run.parsed
        elif stage is LoopStage.test:
            test_report = stage_run.parsed
        if stage is not LoopStage.evaluate:
            stage_blockers.extend(stage_run.blockers)
        prior[stage] = _prior_summary(stage, stage_run.parsed)

    scorecard: LoopScoreCard = stage_runs[LoopStage.evaluate].parsed
    score = int(scorecard.total)
    verdict = scorecard.verdict
    # 一轮结束（pass / iterate / blocked，也含轮次耗尽）一律进入 awaiting_decision：
    # 是否续轮必须由用户 loop_decision 决定，工作流绝不自动排下一轮。
    # 旧实现只在 pass 或轮次耗尽时置 awaiting_decision，iterate/blocked 留在
    # running；而 running 下 loop_decision 会被拒绝、start_loop 又报 LOOP_ACTIVE，
    # 闭环会永久死锁（AUD-01）。running 仅表示「本轮正在执行」。
    loop_status = LoopStatus.awaiting_decision

    events: list[dict[str, Any]] = []
    for stage in list(LoopStage):
        stage_run = stage_runs[stage]
        is_evaluate = stage is LoopStage.evaluate
        events.append(
            _loop_event(
                loop_id=params.loop_id,
                loop_version=loop_version,
                params=params,
                stage=stage,
                stage_status=LoopStageStatus.done if is_evaluate else stage_run.status,
                round_status=LoopRoundStatus.done if is_evaluate else LoopRoundStatus.running,
                loop_status=loop_status,
                score=score if is_evaluate else None,
                verdict=verdict if is_evaluate else None,
                artifact_id=stage_run.artifact_id,
            )
        )

    assert spec is not None  # ideate 已成功时必然存在；上面已保证
    new_state = _build_product_state(
        state,
        run_id=run_id,
        message_ids=_current_message_id(ctx),
        spec=spec,
        scorecard=scorecard,
        params=params,
    )
    events.append(
        {
            "type": EventType.product_state_updated.value,
            "payload": {
                "product_version": new_state.version,
                "session_version": _session_version(ctx) + 1,
            },
        }
    )

    partial = any(
        run.blockers for stage, run in stage_runs.items() if stage is not LoopStage.evaluate
    )
    if partial:
        warnings.append("部分阶段存在确定性阻塞，本轮产品状态按 partial_succeeded 提交")

    display_text = _display_text(
        scorecard, params=params, loop_status=loop_status, partial=partial
    )
    message = OutgoingMessage(
        content=display_text,
        sender_kind=SenderKind.agent,
        role_code=None,
        stage=MessageStage.brainstorm,
        status=MessageStatus.completed,
    )

    return RunOutcome(
        status=RunStatus.partial_succeeded if partial else RunStatus.succeeded,
        product_state=new_state,
        messages=[message],
        events=events,
        result_product_version=new_state.version,
        warnings=warnings,
        usage=usage,
        session_phase=None,
        brief_status=None,
        apply=lambda db: _apply_success(
            db,
            loop_id=params.loop_id,
            ordinal=params.ordinal,
            run_id=run_id,
            score=score,
            verdict=verdict,
            loop_status=loop_status,
        ),
    )


__all__ = [
    "LOOP_STEP_KIND",
    "MAX_REPAIR_ROUNDS",
    "REQUIRED_UPSTREAM_CALLS",
    "STAGE_KEYS",
    "STAGE_ARTIFACT_KINDS",
    "STAGE_ARTIFACT_TITLES",
    "STAGE_MODELS",
    "run_loop_round",
]
