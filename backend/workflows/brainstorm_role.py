"""从 workflows/brainstorm.py 抽出的单角色执行（第 53 批拆分）。

负责 step 开关、候选注册、结果校验、修复轮与模型调用；不做编排、不合并产物。
"""

from __future__ import annotations

from typing import Any
from domain.contracts import SCHEMA_VERSION, ProductState, RoleCode, RoleResult, StepStatus, canonical_json
from domain.errors import AppError, ErrorCode
from services import number_guard
from services.evidence_guard import assert_role_result_refs, normalize_message_refs
from services.reducer import role_logical_key

from workflows.brainstorm_prompts import (  # noqa: F401
    MAX_REPAIR_ROUNDS,
    REPAIR_INSTRUCTION,
    ROLE_MAX_OUTPUT_TOKENS,
    ROLE_STEP_KIND,
    _PURPOSE_PREFIX,
    _role_messages,
)
from workflows.brainstorm_support import (  # noqa: F401
    _RoleRun,
    _format_validation_error,
    _merge_usage,
    _remaining_timeout,
    _require_run,
    _staging_scope,
    _usage_from,
)


def _begin_role_step(run_id: str, role_code: RoleCode, *, product_version: int) -> str:
    """幂等建 step 并推到 running（独立短事务），返回 step_id。"""

    from repositories import run_repo

    with _staging_scope() as db:
        run = _require_run(db, run_id)
        step = run_repo.ensure_step(
            db,
            run,
            logical_key=role_logical_key(role_code),
            kind=ROLE_STEP_KIND,
            role_code=role_code,
            input_hash=run.input_hash,
            input_snapshot={"role_code": role_code.value, "base_product_version": product_version},
        )
        run_repo.start_step(db, step)
        return step.id


def _finish_role_step(
    run_id: str,
    step_id: str,
    *,
    status: Any,
    output: dict[str, Any] | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
) -> None:
    from repositories import run_repo

    with _staging_scope() as db:
        step = run_repo.get_step(db, step_id)
        if step is None:  # pragma: no cover - 同进程内不应消失
            return
        run_repo.finish_step(
            db,
            step,
            status=status,
            output=output,
            error_code=error_code,
            error_message=error_message,
        )


def _register_candidates(
    run_id: str,
    step_id: str,
    role_code: RoleCode,
    result: RoleResult,
) -> dict[str, dict[str, str]]:
    """把三类候选登记进 staging，返回 ``local_id → {"id","kind"}``。"""

    from repositories import run_repo

    mapping: dict[str, dict[str, str]] = {}
    with _staging_scope() as db:
        for candidate, kind in (
            *((item, "claim") for item in result.claims),
            *((item, "option") for item in result.option_proposals),
            *((item, "experiment") for item in result.suggested_experiments),
        ):
            server_id = run_repo.reserve_candidate_id(
                db,
                run_id=run_id,
                step_id=step_id,
                local_id=candidate.local_id,
                kind=kind,
                payload=candidate.model_dump(mode="json"),
            )
            mapping[candidate.local_id] = {"id": server_id, "kind": kind}
    return mapping


def _validate_role_result(
    parsed: Any,
    role_code: RoleCode,
    *,
    allowed_evidence_ids: set[str] | None = None,
    allowed_message_ids: set[str] | None = None,
    message_seq_to_id: dict[str, str] | None = None,
    warnings: list[str] | None = None,
) -> RoleResult:
    """严格校验：字段协议 + 角色一致性 + 引用归属（未知角色/越权引用一律拒绝）。"""

    result = RoleResult.model_validate(parsed)
    if result.role_code != role_code:
        raise ValueError(
            f"role_code 与当前角色不一致：期望 {role_code.value}，实际 {result.role_code}"
        )
    if allowed_evidence_ids is not None and allowed_message_ids is not None:
        # 先把模型写的「#3」按会话序号解析成真实消息 ID（映射只覆盖本会话）。
        result, ref_notes = normalize_message_refs(
            result, message_seq_to_id=message_seq_to_id or {}
        )
        if ref_notes and warnings is not None:
            warnings.extend(ref_notes)
        assert_role_result_refs(
            result,
            allowed_evidence_ids=allowed_evidence_ids,
            allowed_message_ids=allowed_message_ids,
        )
    return result


def _coerce_metadata(result: RoleResult, role_code: RoleCode, warnings: list[str]) -> RoleResult:
    """模型漏标的元数据做最小补齐（不因此丢掉整个角色产物）。"""

    if role_code is RoleCode.target_user and not result.simulated_perspective:
        warnings.append(
            "目标用户角色未标记 simulated_perspective，已按协议补齐（模拟视角必须显式声明）"
        )
        return result.model_copy(update={"simulated_perspective": True})
    if result.schema_version != SCHEMA_VERSION:
        warnings.append(f"角色产物 schema_version={result.schema_version} 与当前版本不一致，已按 v{SCHEMA_VERSION} 接受")
        return result.model_copy(update={"schema_version": SCHEMA_VERSION})
    return result


async def _complete_role(
    ctx: Any,
    messages: list[dict[str, Any]],
    role_code: RoleCode,
) -> tuple[Any, Any]:
    """调用一次 ``complete_json``，返回 ``(parsed, llm_result)``。"""

    llm = getattr(ctx, "llm", None)
    if llm is None:
        raise AppError(ErrorCode.INTERNAL, "缺少 LLM 客户端，无法执行角色评审")
    complete_json = getattr(llm, "complete_json", None)
    if not callable(complete_json):
        raise AppError(ErrorCode.INTERNAL, "LLM 客户端不支持结构化输出（缺少 complete_json）")
    return await complete_json(
        messages=messages,
        max_output_tokens=ROLE_MAX_OUTPUT_TOKENS,
        timeout_seconds=_remaining_timeout(ctx),
        purpose=f"{_PURPOSE_PREFIX}.{role_code.value}",
        json_schema=RoleResult.model_json_schema(),
        temperature=0.2,
    )


async def _generate_role_result(
    ctx: Any,
    *,
    role_code: RoleCode,
    messages: list[dict[str, Any]],
    warnings: list[str],
    label: str,
    allowed_evidence_ids: set[str] | None = None,
    allowed_message_ids: set[str] | None = None,
    message_seq_to_id: dict[str, str] | None = None,
) -> tuple[RoleResult, Any, int]:
    """取一个角色的结构化产物：首轮 + 至多一次修复。返回 (result, llm_result, calls)。"""

    calls = 0
    conversation = list(messages)
    last_error: Exception | None = None
    parsed: Any = None

    for attempt in range(MAX_REPAIR_ROUNDS + 1):
        calls += 1
        try:
            parsed, llm_result = await _complete_role(ctx, conversation, role_code)
        except _output_invalid_error() as exc:
            last_error = exc
            if attempt >= MAX_REPAIR_ROUNDS:
                break
            warnings.append(f"{label} 首次输出不是合法 JSON，已回喂错误修复一次：{str(exc)[:200]}")
            conversation = conversation + [
                {"role": "user", "content": REPAIR_INSTRUCTION.replace("{error}", _format_validation_error(exc))}
            ]
            continue

        try:
            result = _validate_role_result(
                parsed,
                role_code,
                allowed_evidence_ids=allowed_evidence_ids,
                allowed_message_ids=allowed_message_ids,
                message_seq_to_id=message_seq_to_id,
            )
        except Exception as exc:  # pydantic ValidationError / role 不一致
            last_error = exc
            if attempt >= MAX_REPAIR_ROUNDS:
                break
            warnings.append(
                f"{label} 首次输出不符合协议，已回喂校验错误修复一次：{_format_validation_error(exc)}"
            )
            conversation = conversation + [
                {"role": "assistant", "content": canonical_json(parsed)[:4000]},
                {
                    "role": "user",
                    "content": REPAIR_INSTRUCTION.replace("{error}", _format_validation_error(exc)),
                },
            ]
            continue

        return _coerce_metadata(result, role_code, warnings), llm_result, calls

    error = last_error or ValueError("角色输出不可用")
    raise ValueError(_format_validation_error(error)) from error


def _llm_error_class() -> type[BaseException]:
    """延迟取 ``LLMError`` 基类，避免测试替身没装 llm_client 时 import 失败。"""

    from core.llm_client import LLMError

    return LLMError


def _output_invalid_error() -> type[BaseException]:
    """延迟取 ``LLMOutputInvalidError``，避免测试替身没装 llm_client 时 import 失败。"""

    from core.llm_client import LLMOutputInvalidError

    return LLMOutputInvalidError


async def _run_role(
    ctx: Any,
    *,
    role_code: RoleCode,
    state: ProductState,
    run_id: str,
    warnings: list[str],
    usage: dict[str, Any],
    allowed_evidence_ids: set[str] | None = None,
    allowed_message_ids: set[str] | None = None,
    message_seq_to_id: dict[str, str] | None = None,
    message_texts: dict[str, str] | None = None,
    evidence_texts: dict[str, str] | None = None,
) -> _RoleRun:
    """跑一个角色：建 step → 组装上下文 → 调模型（含修复）→ 登记候选 → 收尾 step。"""

    label = f"角色 {role_code.value}"
    step_id = _begin_role_step(run_id, role_code, product_version=state.version)
    outcome = _RoleRun(role_code=role_code, step_id=step_id)

    try:
        messages = _role_messages(ctx, role_code, state)
        result, llm_result, calls = await _generate_role_result(
            ctx,
            role_code=role_code,
            messages=messages,
            warnings=warnings,
            label=label,
            allowed_evidence_ids=allowed_evidence_ids,
            allowed_message_ids=allowed_message_ids,
            message_seq_to_id=message_seq_to_id,
        )
        # AC-20：论断里的数字必须能在它自己引用的来源原文里找到，否则标「未验证数字」。
        result, number_warnings = number_guard.audit_role_result(
            result,
            message_texts=message_texts or {},
            evidence_texts=evidence_texts or {},
        )
        warnings.extend(number_warnings)
    except ValueError as exc:
        outcome.error = str(exc)[:1000]
        _finish_role_step(
            run_id,
            step_id,
            status=StepStatus.failed,
            error_code=ErrorCode.MODEL_OUTPUT_INVALID,
            error_message=outcome.error,
        )
        warnings.append(f"{label} 修复后仍未通过校验，该角色本轮失败：{outcome.error}")
        return outcome
    except _llm_error_class() as exc:
        # 上游错误（401/402/404/限流/超时）：先把真实错误码落到角色 step，再决定是否上抛。
        # 旧实现只在 ValueError 分支写 step；上游错误直接抛出，导致角色 step 永远停在
        # ``running``（实测余额耗尽时 4 个角色里最后一个是 running），界面无法解释失败。
        code = str(getattr(exc, "code", ErrorCode.INTERNAL))
        outcome.error = str(exc)[:1000]
        _finish_role_step(
            run_id,
            step_id,
            status=StepStatus.failed,
            error_code=code,
            error_message=outcome.error,
        )
        if getattr(exc, "retryable", False):
            # AC-14：单个专家的瞬时错误（超时/限流/5xx）不得中止整轮 —— 记为角色级失败，
            # 其余角色照常执行；只要有专家成功，本轮以 partial_succeeded 收口，
            # 失败专家由用户触发的重试子 Run 只重调这几个（runner.retry_scope）。
            outcome.transient_error = exc
            warnings.append(
                f"{label} 调用模型失败（{code}），该角色本轮失败，其余角色继续：{outcome.error}"
            )
            return outcome
        warnings.append(f"{label} 调用模型失败，该角色本轮中止：{outcome.error}")
        raise

    outcome.calls = calls
    try:
        outcome.stage_map = _register_candidates(run_id, step_id, role_code, result)
    except AppError as exc:  # pragma: no cover - staging 写入失败属于基础设施问题
        _finish_role_step(
            run_id,
            step_id,
            status=StepStatus.failed,
            error_code=str(exc.code),
            error_message=exc.message,
        )
        raise

    outcome.result = result
    _merge_usage(usage, _usage_from(llm_result))
    _finish_role_step(
        run_id,
        step_id,
        status=StepStatus.succeeded,
        output={
            "role_code": role_code.value,
            "logical_key": role_logical_key(role_code),
            "product_version": state.version,
            # 供重试子 Run 复用（step 是内部审计载体，不是对外消息）。
            "result": result.model_dump(mode="json"),
            "candidates": outcome.stage_map,
            "counts": {
                "claims": len(result.claims),
                "options": len(result.option_proposals),
                "experiments": len(result.suggested_experiments),
            },
        },
    )
    return outcome
