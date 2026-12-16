"""审计报告修订 / 快照 仓储（由 audit_repo 拆出，FR-07）。

报告修订只追加新行、旧修订永不覆盖；``audit_to_snapshot`` 把行数据只读投影为
``AuditSnapshot``，坏 JSON 只降级不抛错。
"""

from __future__ import annotations

from domain.contracts import (
    AuditReport,
    AuditSnapshot,
    AuditStatus,
    DimensionState,
    ReportMeta,
    RunStatus,
    canonical_json,
    new_id,
)

from repositories.audit_common import (
    _load_dict,
    _load_list,
    _parse_end_reason,
    _plain,
    logger,
)

from repositories.database import (
    AuditReportRevisionRow,
    RunRow,
)

from sqlalchemy import select

import logging

logger = logging.getLogger(__name__)


def save_report_revision(
    db: Session,
    *,
    audit_id: str,
    audit_version: int,
    report: dict[str, Any],
    generated_by: str = "model",
    now_iso: str,
) -> str:
    """追加一版审计报告，返回修订 ID（旧报告永不覆盖）。"""

    row = AuditReportRevisionRow(
        id=new_id(),
        audit_id=audit_id,
        audit_version=int(audit_version),
        report_json=canonical_json(_plain(report or {})),
        generated_by=generated_by,
        created_at=now_iso,
    )
    db.add(row)
    db.flush()
    return row.id


def list_report_revisions(db: Session, audit_id: str) -> list[AuditReportRevisionRow]:
    """按生成时间升序返回报告修订列表。"""

    stmt = (
        select(AuditReportRevisionRow)
        .where(AuditReportRevisionRow.audit_id == audit_id)
        .order_by(AuditReportRevisionRow.created_at.asc(), AuditReportRevisionRow.id.asc())
    )
    return list(db.execute(stmt).scalars())


# --------------------------------------------------------------------------- #
# 审计快照
# --------------------------------------------------------------------------- #


def _remark_report_numbers(
    db: Session, session_id: str, report: Any
) -> Any:
    """按**当前**消息/证据重新标注报告里的数字（第 29 批，第 155 批补可复现快照）。

    报告是那一刻的快照，但用户可能在报告生成**之后**补了证据。若只在生成时标注，
    补完来源徽标也不会消失，闭环断在这里。因此读取时用同一套确定性规则重算：
    不调模型、不改报告文字，只更新 ``unverified_numbers`` / ``verification_suggestion``。

    可复现性：报告落库时在 ``report_meta.input_digest`` 记下来源集合的摘要。
    若读取时来源集合没变（摘要一致），直接返回落库标注，不重算 —— 同一份报告
    读多少次结果都一样；只有来源变了才重算，并在返回副本上标 ``annotation_source
    = "recomputed"`` 与 ``recomputed_against_digest``，让调用方知道这是实时视图。
    兜底报告（``generated_by=fallback``）不参与：其中的计数来自结构化记录。
    """

    from repositories import session_repo  # 局部导入避免仓储间循环依赖
    from services import number_guard

    if getattr(report, "generated_by", "model") != "model":
        return report
    try:
        message_texts, evidence_texts = session_repo.load_reference_texts(db, session_id)
    except Exception:  # noqa: BLE001 - 重算是增强，失败时保留落库时的标注
        # 不静默吞：读取失败会让「数字未验证」标注停在生成时的状态，
        # 排查用户反馈「补了来源但徽标没消失」时必须能看到这条。
        logger.warning(
            "event=audit_report.recompute_refs_failed session_id=%s audit_id=%s",
            session_id,
            getattr(report, "audit_id", None),
            exc_info=True,
        )
        return report
    reference = chr(10).join([*message_texts.values(), *evidence_texts.values()])
    digest = number_guard.reference_digest([*message_texts.values(), *evidence_texts.values()])
    meta = getattr(report, "report_meta", None)
    if meta is not None and meta.input_digest and meta.input_digest == digest:
        # 来源集合与生成时一致：落库标注就是当前有效标注，原样返回（不重算、不漂移）。
        return report
    numbers, suggestion = number_guard.audit_report_texts(
        texts=[
            *list(report.supported_points),
            *list(report.unresolved_gaps),
            *list(report.recommended_experiments),
            report.limitations,
            report.summary,
        ],
        source_text=reference,
    )
    new_meta = (meta or ReportMeta()).model_copy(
        update={"annotation_source": "recomputed", "recomputed_against_digest": digest}
    )
    if (
        numbers == list(report.unverified_numbers)
        and suggestion == report.verification_suggestion
        and meta is not None
        and meta.annotation_source == "recomputed"
        and meta.recomputed_against_digest == digest
    ):
        return report
    return report.model_copy(
        update={
            "unverified_numbers": numbers,
            "verification_suggestion": suggestion,
            "report_meta": new_meta,
        }
    )


def audit_to_snapshot(db: Session, audit: AuditRow) -> AuditSnapshot:
    """把审计行组装为 ``AuditSnapshot``（dimension_states + 可选报告）。

    审计失败时额外查询该审计最近一次 failed Run，把 ``error_code`` /
    ``error_message`` 透出到快照（PRD-03：失败原因不能只留在 Run 上）。
    非 failed 状态不查询，保持常规读取路径的查询次数不变。
    """

    dimensions: list[DimensionState] = []
    for raw in _load_list(audit.dimension_states_json):
        if not isinstance(raw, dict):
            logger.warning("审计维度状态不是对象，已跳过（audit=%s）", audit.id)
            continue
        try:
            dimensions.append(DimensionState.model_validate(raw))
        except ValueError:
            logger.warning("审计维度状态校验失败，已跳过（audit=%s）", audit.id)

    report: AuditReport | None = None
    raw_report = _load_dict(audit.report_json)
    if raw_report is not None:
        try:
            report = AuditReport.model_validate(raw_report)
        except ValueError:
            logger.warning("审计报告 JSON 校验失败，快照降级为无报告（audit=%s）", audit.id)
        if report is not None:
            # 报告落库后用户可能补了来源：读取时按当前证据重算标注（第 29 批）。
            report = _remark_report_numbers(db, audit.session_id, report)

    last_error_code: str | None = None
    last_error_message: str | None = None
    if AuditStatus(audit.status) is AuditStatus.failed:
        latest_failed = db.execute(
            select(RunRow)
            .where(
                RunRow.audit_id == audit.id,
                RunRow.status == RunStatus.failed.value,
            )
            .order_by(RunRow.created_at.desc(), RunRow.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        if latest_failed is not None:
            last_error_code = latest_failed.error_code
            last_error_message = latest_failed.error_message

    return AuditSnapshot(
        id=audit.id,
        session_id=audit.session_id,
        product_version=audit.product_version,
        audit_version=audit.audit_version,
        status=AuditStatus(audit.status),
        question_count=audit.question_count,
        end_reason=_parse_end_reason(audit.end_reason),
        active_question_id=audit.active_question_id,
        pending_continuation=bool(audit.pending_continuation),
        close_requested=bool(audit.close_requested),
        closing_control_id=audit.closing_control_id,
        dimension_states=dimensions,
        report=report,
        last_error_code=last_error_code,
        last_error_message=last_error_message,
        created_at=audit.created_at,
        updated_at=audit.updated_at,
    )
