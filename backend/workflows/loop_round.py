"""从 workflows/loop.py 抽出的单阶段执行（第 53 批拆分）。

负责模型调用、修复轮、确定性校验、评分卡与阶段小结；不做编排、不落库。
"""

from __future__ import annotations

from typing import Any
from domain.contracts import (
    FeaturePriority,
    LoopMvpSpec,
    LoopScoreCard,
    LoopStage,
    LoopVerdict,
    ProductState,
    canonical_json,
)
from domain.errors import AppError, ErrorCode
from services import loop_harness

from workflows.loop_prompts import (  # noqa: F401
    MAX_REPAIR_ROUNDS,
    REPAIR_INSTRUCTION,
    STAGE_MODELS,
    _STAGE_LABELS,
    _VERDICT_LABELS,
)
from workflows.loop_stage import (  # noqa: F401
    _begin_stage_step,
    _finish_stage,
)
from workflows.loop_support import (  # noqa: F401
    _LoopParams,
    _StageRun,
    _clip,
    _ensure_budget,
    _format_validation_error,
    _merge_usage,
    _output_invalid_error,
    _remaining_timeout,
    _usage_from,
)


async def _complete_stage(
    ctx: Any,
    *,
    stage: LoopStage,
    messages: list[dict[str, Any]],
    params: _LoopParams,
) -> tuple[Any, Any]:
    llm = getattr(ctx, "llm", None)
    if llm is None:
        raise AppError(ErrorCode.INTERNAL, "缺少 LLM 客户端，无法执行 loop 阶段")
    complete_json = getattr(llm, "complete_json", None)
    if not callable(complete_json):
        raise AppError(
            ErrorCode.INTERNAL, "LLM 客户端不支持结构化输出（缺少 complete_json）"
        )
    model = STAGE_MODELS[stage]
    token_budget = params.final_tokens if stage is LoopStage.evaluate else params.stage_tokens
    return await complete_json(
        messages=messages,
        max_output_tokens=token_budget,
        timeout_seconds=_remaining_timeout(ctx),
        purpose=_stage_purpose(stage),
        json_schema=model.model_json_schema(),
        temperature=0.2,
    )


def _stage_purpose(stage: LoopStage) -> str:
    from core.loop_prompts import STAGE_PURPOSE

    return STAGE_PURPOSE[stage]


async def _generate_stage(
    ctx: Any,
    *,
    stage: LoopStage,
    messages: list[Any],
    params: _LoopParams,
    warnings: list[str],
    usage: dict[str, Any],
) -> tuple[Any, int]:
    """取一个阶段的结构化产物：首轮 + 至多一次修复。返回 (模型对象, calls)。"""

    model = STAGE_MODELS[stage]
    label = f"阶段「{_STAGE_LABELS[stage]}」"
    conversation: list[dict[str, Any]] = [
        {"role": message.role, "content": message.content} for message in messages
    ]
    calls = 0
    last_error: Exception | None = None

    for attempt in range(MAX_REPAIR_ROUNDS + 1):
        _ensure_budget(ctx, 1)
        calls += 1
        try:
            parsed, llm_result = await _complete_stage(
                ctx, stage=stage, messages=conversation, params=params
            )
        except _output_invalid_error() as exc:
            last_error = exc
            if attempt >= MAX_REPAIR_ROUNDS:
                break
            warnings.append(
                f"{label}首次输出不是合法 JSON，已回喂错误修复一次：{str(exc)[:200]}"
            )
            conversation = conversation + [
                {
                    "role": "user",
                    "content": REPAIR_INSTRUCTION.replace(
                        "{error}", _format_validation_error(exc)
                    ),
                }
            ]
            continue

        _merge_usage(usage, _usage_from(llm_result))
        try:
            value = model.model_validate(parsed)
        except ValueError as exc:  # pydantic ValidationError（继承自 ValueError）
            last_error = exc
            if attempt >= MAX_REPAIR_ROUNDS:
                break
            warnings.append(
                f"{label}首次输出不符合协议，已回喂校验错误修复一次：{_format_validation_error(exc)}"
            )
            conversation = conversation + [
                {"role": "assistant", "content": canonical_json(parsed)[:4000]},
                {
                    "role": "user",
                    "content": REPAIR_INSTRUCTION.replace(
                        "{error}", _format_validation_error(exc)
                    ),
                },
            ]
            continue

        return value, calls

    error = last_error or ValueError("阶段输出不可用")
    raise ValueError(_format_validation_error(error)) from error


def _deterministic_blockers(
    stage: LoopStage, parsed: Any, spec: LoopMvpSpec | None
) -> list[str]:
    try:
        if stage is LoopStage.ideate:
            return loop_harness.validate_mvp_spec(parsed)
        if stage is LoopStage.evaluate:
            return []
        if spec is None:
            return ["缺少 MVP 规格，无法完成该阶段的确定性校验"]
        if stage is LoopStage.validate:
            return loop_harness.validate_validation(parsed, spec)
        if stage is LoopStage.develop:
            return loop_harness.validate_prototype(parsed, spec)
        if stage is LoopStage.test:
            return loop_harness.validate_test_report(parsed, spec)
    except Exception as exc:  # noqa: BLE001 - 校验器自身异常按阻塞处理，交由上层判失败
        return [f"确定性校验失败：{_clip(str(exc), 200)}"]
    return []


def _finalize_scorecard(
    card: LoopScoreCard, *, stage_blockers: list[str], params: _LoopParams
) -> LoopScoreCard:
    """用硬规则覆盖模型自评分与结论。"""

    merged = [*stage_blockers, *[str(item) for item in (card.blockers or [])]]
    clamped = loop_harness.clamp_score(
        card,
        blockers=merged,
        p0=len(stage_blockers),
        p1=len(list(card.blockers or [])),
    )
    verdict = loop_harness.derive_verdict(
        clamped,
        target_score=params.target_score,
        round_ordinal=params.ordinal,
        max_rounds=params.max_rounds,
    )
    next_actions = [str(item) for item in (clamped.next_actions or [])]
    if verdict != LoopVerdict.pass_ and params.ordinal >= params.max_rounds:
        note = "轮次已用尽，请决定交付或停止"
        if note not in next_actions:
            next_actions.append(note)
    return clamped.model_copy(
        update={"verdict": verdict, "next_actions": next_actions[:6]}
    )


def _stage_summary(stage: LoopStage, parsed: Any, blockers: list[str]) -> str:
    if stage is LoopStage.ideate:
        features = list(getattr(parsed, "features", []) or [])
        must = sum(1 for feature in features if feature.priority == FeaturePriority.must)
        text = f"MVP：{_clip(parsed.title, 120)}，{len(features)} 个功能（must {must}）"
    elif stage is LoopStage.validate:
        checks = list(getattr(parsed, "checks", []) or [])
        passed = sum(1 for check in checks if check.result.value == "pass")
        unknown = sum(1 for check in checks if check.result.value == "unknown")
        failed = sum(1 for check in checks if check.result.value == "fail")
        text = f"验证 {len(checks)} 项：pass {passed}、unknown {unknown}、fail {failed}"
    elif stage is LoopStage.develop:
        files = list(getattr(parsed, "files", []) or [])
        text = f"原型 {len(files)} 个文件，入口 {_clip(parsed.entry_file, 120)}"
    elif stage is LoopStage.test:
        text = (
            f"用例 {int(parsed.total)} 个：passed {int(parsed.passed)}、"
            f"failed {int(parsed.failed)}、skipped {int(parsed.skipped)}"
            f"（{'模拟执行' if parsed.simulated else '实际执行'}）"
        )
    else:
        text = f"评分 {int(parsed.total)}/100，结论 {_VERDICT_LABELS.get(parsed.verdict, parsed.verdict.value)}"
    if blockers:
        text += f"；{len(blockers)} 项阻塞"
    return text


def _prior_summary(stage: LoopStage, parsed: Any) -> dict[str, Any]:
    """只整理上阶段的可读摘要，不把原始 JSON 塞回提示词。"""

    if stage is LoopStage.ideate:
        return {
            "title": parsed.title,
            "summary": parsed.summary,
            "features": [
                f"{feature.id}：{feature.title}（{feature.priority.value}）"
                for feature in list(parsed.features or [])
            ],
            "assumptions": [
                assumption.statement for assumption in list(parsed.assumptions or [])
            ],
            "not_in_scope": list(parsed.not_in_scope or []),
        }
    if stage is LoopStage.validate:
        return {
            "summary": parsed.summary,
            "checks": [
                f"{check.id}：{check.result.value}"
                f"（{(check.feature_id or '全局')}）"
                for check in list(parsed.checks or [])
            ],
            "unknowns": list(parsed.unknowns or []),
        }
    if stage is LoopStage.develop:
        return {
            "title": parsed.title,
            "summary": parsed.summary,
            "entry_file": parsed.entry_file,
            "run_command": parsed.run_command,
            "files": [proto_file.path for proto_file in list(parsed.files or [])],
            "limitations": parsed.limitations,
        }
    if stage is LoopStage.test:
        return {
            "total": int(parsed.total),
            "passed": int(parsed.passed),
            "failed": int(parsed.failed),
            "skipped": int(parsed.skipped),
            "notes": parsed.notes,
            "cases": [
                f"{case.id}：{case.status.value}" for case in list(parsed.cases or [])
            ],
        }
    return {
        "total": int(parsed.total),
        "verdict": parsed.verdict.value,
        "highlights": list(parsed.highlights or []),
        "blockers": list(parsed.blockers or []),
        "next_actions": list(parsed.next_actions or []),
    }


async def _run_stage(
    ctx: Any,
    *,
    stage: LoopStage,
    params: _LoopParams,
    state: ProductState,
    prior: dict[Any, Any],
    spec: LoopMvpSpec | None,
    stage_blockers: list[str],
    warnings: list[str],
    usage: dict[str, Any],
) -> _StageRun:
    run = _StageRun(stage=stage)
    run.step_id = _begin_stage_step(
        ctx,
        stage=stage,
        params=params,
        prior_stages=[str(item) for item in prior.keys()],
    )

    from core.loop_prompts import build_stage_messages

    try:
        messages = build_stage_messages(ctx, stage=stage, prior=prior)
        parsed_model, calls = await _generate_stage(
            ctx,
            stage=stage,
            messages=messages,
            params=params,
            warnings=warnings,
            usage=usage,
        )
    except ValueError as exc:
        run.error = str(exc)[:1000]
        run.calls = 1
        _finish_stage(
            ctx,
            step_id=run.step_id,
            stage=stage,
            params=params,
            parsed=None,
            blockers=[run.error],
            summary=f"{_STAGE_LABELS[stage]}阶段输出不可用",
            error_code=ErrorCode.MODEL_OUTPUT_INVALID,
            error_message=run.error,
        )
        return run
    except AppError as exc:
        # 阶段级失败（超时/预算/上下文等）也要落盘，前端「阶段时间线」才能定位到失败阶段；
        # 落盘后重新抛出，由调用方统一走 _failed_outcome（round/loop 置 failed）。
        run.error = str(exc.message)[:1000]
        _finish_stage(
            ctx,
            step_id=run.step_id,
            stage=stage,
            params=params,
            parsed=None,
            blockers=[run.error] if run.error else [],
            summary=f"{_STAGE_LABELS[stage]}阶段执行失败",
            error_code=exc.code,
            error_message=run.error,
        )
        raise

    run.calls = calls
    if stage is LoopStage.evaluate:
        parsed_model = _finalize_scorecard(
            parsed_model, stage_blockers=list(stage_blockers), params=params
        )
        run.blockers = []
    else:
        run.blockers = _deterministic_blockers(stage, parsed_model, spec)

    run.parsed = parsed_model
    run.summary = _stage_summary(stage, parsed_model, run.blockers)
    run.artifact_id = _finish_stage(
        ctx,
        step_id=run.step_id,
        stage=stage,
        params=params,
        parsed=parsed_model,
        blockers=run.blockers,
        summary=run.summary,
    )
    if run.blockers:
        warnings.append(
            f"{_STAGE_LABELS[stage]}阶段存在 {len(run.blockers)} 项阻塞，后续阶段继续执行"
        )
    return run
