"""从 workflows/loop.py 抽出的阶段落库/回放（第 53 批拆分）。

负责 step 开启与收尾、阶段产物写库与已完成阶段回放，事务边界仍由 repositories 层控制。
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

import json

from typing import Any
from domain.contracts import EventType, LoopStage, LoopStageStatus, StepStatus, utc_now_iso
from domain.errors import AppError, ErrorCode

from workflows.loop_prompts import (  # noqa: F401
    LOOP_STEP_KIND,
    STAGE_ARTIFACT_KINDS,
    STAGE_ARTIFACT_TITLES,
    STAGE_KEYS,
    STAGE_MODELS,
)
from workflows.loop_support import (  # noqa: F401
    _LoopParams,
    _run_id,
    _session_id,
    _staging_scope,
)


def _read_loop_state(loop_id: str) -> dict[str, Any] | None:
    from repositories import loop_repo

    with _staging_scope() as db:
        row = loop_repo.get_loop(db, loop_id)
    if row is None:
        return None
    return {
        "status": row.status,
        "current_round": int(row.current_round or 1),
        "loop_version": int(row.loop_version or 1),
        "max_rounds": int(row.max_rounds or 3),
        "target_score": int(row.target_score or 85),
    }


def _begin_stage_step(
    ctx: Any,
    *,
    stage: LoopStage,
    params: _LoopParams,
    prior_stages: list[str],
) -> str:
    """幂等建阶段 step 并推到 running（独立短事务），返回 step_id。"""

    from repositories import run_repo

    run_id = _run_id(ctx)
    session_id = _session_id(ctx, getattr(ctx, "product_state"))
    now_iso = utc_now_iso()
    with _staging_scope() as db:
        run = run_repo.get_run(db, run_id)
        if run is None:
            raise AppError(
                ErrorCode.NOT_FOUND, "运行记录不存在，无法执行 loop 阶段"
            )
        step = run_repo.ensure_step(
            db,
            run,
            logical_key=STAGE_KEYS[stage],
            kind=LOOP_STEP_KIND,
            input_hash=run.input_hash,
            input_snapshot={
                "loop_id": params.loop_id,
                "round_ordinal": params.ordinal,
                "stage": stage.value,
                "prior_stages": list(prior_stages),
            },
            now_iso=now_iso,
        )
        run_repo.start_step(db, step, now_iso=now_iso)
        run_repo.append_event(
            db,
            session_id=session_id,
            run_id=run_id,
            type=EventType.step_started.value,
            payload={
                "logical_key": STAGE_KEYS[stage],
                "stage": stage.value,
                "attempt": int(step.attempt_count or 1),
            },
            now_iso=now_iso,
        )
        return step.id


def _finish_stage(
    ctx: Any,
    *,
    step_id: str,
    stage: LoopStage,
    params: _LoopParams,
    parsed: Any,
    blockers: list[str],
    summary: str,
    error_code: str | None = None,
    error_message: str | None = None,
) -> str | None:
    """收尾阶段：finish step + 记录阶段结果 + 落产物（同一短事务）。"""

    from repositories import loop_repo, run_repo

    loop_id = params.loop_id
    ordinal = params.ordinal
    now_iso = utc_now_iso()
    artifact_kind = STAGE_ARTIFACT_KINDS[stage]
    step_status = StepStatus.failed if (blockers or parsed is None) else StepStatus.succeeded
    payload = parsed.model_dump(mode="json") if parsed is not None else None
    artifact_id: str | None = None

    with _staging_scope() as db:
        step = run_repo.get_step(db, step_id)
        if step is not None:
            run_repo.finish_step(
                db,
                step,
                status=step_status,
                output={
                    "stage": stage.value,
                    "artifact_kind": artifact_kind.value,
                    "blocker_count": len(blockers),
                },
                error_code=error_code,
                error_message=(error_message or ("；".join(blockers)[:1000] if blockers else None)),
                now_iso=now_iso,
            )
        loop_repo.record_stage(
            db,
            loop_id=loop_id,
            ordinal=ordinal,
            stage=stage,
            status=(
                LoopStageStatus.done if (parsed is not None and not blockers) else LoopStageStatus.failed
            ),
            summary=summary[:600],
            payload=payload,
            error_code=error_code,
            now_iso=now_iso,
        )
        if payload is not None:
            row = loop_repo.add_artifact(
                db,
                loop_id=loop_id,
                ordinal=ordinal,
                kind=artifact_kind,
                title=STAGE_ARTIFACT_TITLES[stage],
                payload=payload,
                now_iso=now_iso,
            )
            artifact_id = row.id
    return artifact_id


def _load_completed_stages(
    loop_id: str, ordinal: int
) -> dict[LoopStage, tuple[Any, str | None]]:
    """回放：从已落盘的阶段结果还原已成功的阶段（不重复调模型）。"""

    from repositories import loop_repo

    completed: dict[LoopStage, tuple[Any, str | None]] = {}
    with _staging_scope() as db:
        stage_rows = loop_repo.list_stages(db, loop_id=loop_id, ordinal=ordinal)
        artifact_rows = loop_repo.list_artifacts(db, loop_id=loop_id, ordinal=ordinal)
    artifact_ids = {row.kind: row.id for row in artifact_rows}
    for row in stage_rows:
        if row.status != LoopStageStatus.done.value:
            continue
        try:
            stage = LoopStage(row.stage)
            payload = json.loads(row.payload_json or "{}")
            parsed = STAGE_MODELS[stage].model_validate(payload)
        except (KeyError, ValueError):  # pragma: no cover - 数据损坏时跳过，按未完成重跑
            # 跳过是设计（按「未完成」重跑），但要留痕：阶段反复重跑时
            # 日志里必须先看到「旧 payload 读不出来」这条，否则会误判成模型问题。
            logger.warning(
                "event=loop_stage.restore_failed loop_id=%s ordinal=%s stage=%s",
                loop_id,
                ordinal,
                row.stage,
                exc_info=True,
            )
            continue
        completed[stage] = (parsed, artifact_ids.get(STAGE_ARTIFACT_KINDS[stage].value))
    return completed
