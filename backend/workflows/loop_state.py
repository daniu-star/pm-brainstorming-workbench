"""从 workflows/loop.py 抽出的产品态装配与事件/文案（第 53 批拆分）。

把各阶段产物合并成 ProductState、生成 loop 事件与对外展示文案。
"""

from __future__ import annotations

from typing import Any
from domain.contracts import (
    SCHEMA_VERSION,
    Claim,
    ClaimKind,
    ClaimStatus,
    DecisionItem,
    DecisionStatus,
    EventType,
    FeaturePriority,
    IssueStatus,
    LoopMvpSpec,
    LoopRoundStatus,
    LoopScoreCard,
    LoopStage,
    LoopStageStatus,
    LoopStatus,
    LoopUpdatedPayload,
    LoopVerdict,
    OptionItem,
    OriginKind,
    ProductState,
    UnresolvedIssue,
    new_id,
    utc_now_iso,
)

from workflows.loop_prompts import (  # noqa: F401
    _VERDICT_LABELS,
)
from workflows.loop_support import (  # noqa: F401
    _LoopParams,
    _append_new,
    _clip,
    _dedupe_text,
)


def _loop_event(
    *,
    loop_id: str,
    loop_version: int,
    params: _LoopParams,
    stage: LoopStage,
    stage_status: LoopStageStatus,
    round_status: LoopRoundStatus,
    loop_status: LoopStatus,
    score: int | None = None,
    verdict: LoopVerdict | None = None,
    artifact_id: str | None = None,
) -> dict[str, Any]:
    payload = LoopUpdatedPayload(
        loop_id=loop_id,
        status=loop_status,
        current_round=params.ordinal,
        loop_version=loop_version,
        stage=stage,
        stage_status=stage_status,
        round_status=round_status,
        score=score,
        verdict=verdict,
        artifact_ids=[artifact_id] if artifact_id else [],
    ).model_dump(mode="json")
    return {"type": EventType.loop_updated.value, "payload": payload}


def _feature_claim_text(feature: Any) -> str:
    text = f"{feature.title}：{feature.description}（验收：{feature.acceptance}）"
    return _clip(text, 500)


def _build_product_state(
    state: ProductState,
    *,
    run_id: str,
    message_ids: list[str],
    spec: LoopMvpSpec,
    scorecard: LoopScoreCard,
    params: _LoopParams,
) -> ProductState:
    new_version = int(state.version) + 1
    claims: list[Claim] = []
    options: list[OptionItem] = []
    decisions: list[DecisionItem] = []
    issues: list[UnresolvedIssue] = []

    for feature in list(spec.features or []):
        if feature.priority != FeaturePriority.must:
            continue
        claim_id = new_id()
        claims.append(
            Claim(
                id=claim_id,
                kind=ClaimKind.feature,
                text=_feature_claim_text(feature),
                source_message_ids=list(message_ids),
                evidence_refs=[],
                origin=OriginKind.model,
                status=ClaimStatus.proposed,
                created_product_version=new_version,
                role_code=None,
            )
        )
        options.append(
            OptionItem(
                id=new_id(),
                title=_clip(feature.title, 300),
                summary=_clip(feature.description, 2000),
                claim_ids=[claim_id],
                tradeoffs=[],
                risk_ids=[],
                assumption_ids=[],
                experiment_ids=[],
                origin=OriginKind.model,
                status=ClaimStatus.proposed,
            )
        )

    for blocker in list(scorecard.blockers or []):
        issues.append(
            UnresolvedIssue(
                id=new_id(),
                kind="gap",
                text=_clip(blocker, 1000),
                related_ids=[],
                status=IssueStatus.open,
                dimension="loop",
            )
        )

    option_id = options[0].id if options else None
    rationale = (
        f"第 {params.ordinal} 轮闭环评分 {int(scorecard.total)}/100，"
        f"结论 {_VERDICT_LABELS.get(scorecard.verdict, scorecard.verdict.value)}；"
        f"亮点：{'；'.join(str(item) for item in list(scorecard.highlights or [])[:3]) or '无'}；"
        f"阻塞 {len(issues)} 项。建议由用户决定是否交付或进入下一轮。"
    )
    decisions.append(
        DecisionItem(
            id=new_id(),
            option_id=option_id,
            rationale=_clip(rationale, 2000),
            evidence_refs=[],
            open_issue_ids=[issue.id for issue in issues],
            status=DecisionStatus.proposed,
            needs_review=False,
            origin=OriginKind.model,
            source_run_id=run_id,
        )
    )

    # 契约 docs/loop-studio-interfaces.md:97：本轮产物是**追加**到既有产品状态，
    # 而不是整体覆盖——上一轮/脑暴期的 claims、options、已确认决策与未决事项
    # 必须保留（整体覆盖会丢失用户已签字确认的决策并造成悬空引用）。
    merged_claims = _append_new(
        list(state.claims),
        claims,
        lambda item: (str(getattr(item.kind, "value", item.kind)), _dedupe_text(item.text)),
    )
    merged_options = _append_new(
        list(state.options), options, lambda item: _dedupe_text(item.title)
    )
    merged_decisions = _append_new(
        list(state.decisions),
        decisions,
        lambda item: (item.option_id or "", _dedupe_text(item.rationale)),
    )
    merged_issues = _append_new(
        list(state.unresolved_issues),
        issues,
        lambda item: (str(item.kind), _dedupe_text(item.text)),
    )

    payload = state.model_dump(mode="json")
    payload.update(
        {
            "version": new_version,
            "created_at": utc_now_iso(),
            "source_run_id": run_id,
            "schema_version": SCHEMA_VERSION,
            "claims": [claim.model_dump(mode="json") for claim in merged_claims],
            "options": [option.model_dump(mode="json") for option in merged_options],
            "decisions": [decision.model_dump(mode="json") for decision in merged_decisions],
            "unresolved_issues": [issue.model_dump(mode="json") for issue in merged_issues],
        }
    )
    return ProductState.model_validate(payload)


def _display_text(
    scorecard: LoopScoreCard,
    *,
    params: _LoopParams,
    loop_status: LoopStatus,
    partial: bool,
) -> str:
    labels = _VERDICT_LABELS.get(scorecard.verdict, scorecard.verdict.value)
    if loop_status is LoopStatus.awaiting_decision:
        suffix = "待决策"
    elif loop_status is LoopStatus.running:
        suffix = "未达目标，等待决定是否进入下一轮"
    else:  # pragma: no cover - 防御性
        suffix = labels
    blocker_count = len(list(scorecard.blockers or []))
    head = "部分完成" if partial else "已完成"
    text = f"第 {params.ordinal} 轮闭环{head}：评分 {int(scorecard.total)}/100（{suffix}）"
    if blocker_count:
        text += f"，{blocker_count} 项阻塞已记录"
    return _clip(text, 6000)
