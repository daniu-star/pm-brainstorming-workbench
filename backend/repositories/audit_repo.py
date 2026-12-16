"""审计仓储（PRD FR-07 / 接口契约 §3.3）。

职责：
- 审计实例、审计问题、评估修订、报告修订与控制意图的持久化访问；
- 快照只增不改：评估修订与报告修订只追加新行，旧修订永不覆盖；
- 事务边界由调用方通过 ``repositories.database.session_scope()`` 控制，
  本模块只 ``flush``，**不 commit**。

所有写库函数都兼容 ``domain.contracts`` 的枚举入参（写入前取 ``.value``），
也接受同值字符串，便于服务层/测试按需传参。
"""

from __future__ import annotations

import json
import logging

from domain.contracts import (
    AUDIT_DIMENSIONS,
    AUDIT_QUESTION_HARD_LIMIT,
    Action,
    Assessment,
    AuditReport,
    AuditSnapshot,
    AuditStatus,
    ControlStatus,
    DimensionState,
    EndReason,
    OriginKind,
    RunStatus,
    canonical_json,
    new_id,
)

from domain.errors import (
    AppError,
    ErrorCode,
)

from repositories.database import (
    AuditAssessmentRevisionRow,
    AuditQuestionRow,
    AuditReportRevisionRow,
    AuditRow,
    ControlIntentRow,
    RunRow,
    SessionRow,
)

from sqlalchemy import (
    func,
    select,
    update as sa_update,
)

from repositories.sql_dialect import upsert_insert

from sqlalchemy.orm import Session

from typing import (
    Any,
    Iterable,
)


from repositories.audit_common import (  # noqa: F401
    UNSET,
    _ERROR_CODE_VALUES,
    _OPEN_AUDIT_STATUSES,
    _PENDING_END_STATUSES,
    _email_matches,
    _enum_values,
    _json_text,
    _load_dict,
    _load_list,
    _parse_end_reason,
    _plain,
    _valid_end_reason,
    _value,
    logger,
)

from repositories.audit_report import (  # noqa: F401
    _remark_report_numbers,
    audit_to_snapshot,
    list_report_revisions,
    save_report_revision,
)

from repositories.audit_control import (  # noqa: F401
    create_control_intent,
    get_control,
    get_control_by_request,
    pending_end_intent,
    update_control,
)

from repositories.audit_scoring import (  # noqa: F401
    report_quality_stats,
)


def create_audit(
    db: Session,
    *,
    session_id: str,
    product_version: int,
    now_iso: str,
    audit_id: str | None = None,
) -> AuditRow:
    """在指定产品版本上创建审计实例（status=created）。"""

    if not isinstance(product_version, int) or product_version < 1:
        raise AppError(ErrorCode.INVALID_REQUEST, "product_version 必须是大于等于 1 的整数")
    audit_id_value = audit_id or new_id()
    # ON CONFLICT DO NOTHING + RETURNING：重复 ID 不抛异常，避免污染调用方事务。
    stmt = (
        upsert_insert(db, AuditRow)
        .values(
            id=audit_id_value,
            session_id=session_id,
            product_version=product_version,
            audit_version=1,
            status=AuditStatus.created.value,
            question_count=0,
            end_reason=None,
            dimension_states_json=canonical_json([]),
            report_json=None,
            active_question_id=None,
            pending_continuation=0,
            close_requested=0,
            closing_control_id=None,
            created_at=now_iso,
            updated_at=now_iso,
        )
        .on_conflict_do_nothing(index_elements=["id"])
        .returning(AuditRow.id)
    )
    inserted = db.execute(stmt).scalar_one_or_none()
    if inserted is None:
        raise AppError(
            ErrorCode.INVALID_REQUEST,
            "审计创建失败：审计 ID 已存在",
            details={"audit_id": audit_id_value},
        )
    row = db.get(AuditRow, inserted)
    if row is None:  # pragma: no cover - 插入成功后必然可读回
        raise AppError(ErrorCode.NOT_FOUND, "审计创建后无法读回", details={"audit_id": inserted})
    return row


def get_audit(db: Session, audit_id: str) -> AuditRow | None:
    """按 ID 读取审计实例；不存在返回 None。"""

    if not audit_id:
        return None
    return db.get(AuditRow, audit_id)


def require_audit(db: Session, audit_id: str, *, owner_email: str) -> AuditRow:
    """读取审计并校验归属：缺失/已删除返回 NOT_FOUND，非本人返回 FORBIDDEN。"""

    audit = get_audit(db, audit_id)
    if audit is None:
        raise AppError(ErrorCode.NOT_FOUND, "审计不存在", details={"audit_id": audit_id})
    session = db.get(SessionRow, audit.session_id)
    if session is None or session.deleted_at:
        raise AppError(ErrorCode.NOT_FOUND, "审计不存在", details={"audit_id": audit_id})
    if not _email_matches(session.owner_email, owner_email):
        raise AppError(ErrorCode.FORBIDDEN, "无权访问该审计", details={"audit_id": audit_id})
    return audit


def open_audit_for_session(db: Session, session_id: str) -> AuditRow | None:
    """返回会话中未结束的审计（created/opening/active/closing），无则 None。"""

    stmt = (
        select(AuditRow)
        .where(
            AuditRow.session_id == session_id,
            AuditRow.status.in_(_OPEN_AUDIT_STATUSES),
        )
        .order_by(AuditRow.created_at.desc(), AuditRow.id.desc())
        .limit(1)
    )
    return db.execute(stmt).scalar_one_or_none()


def report_retryable_audit_for_session(db: Session, session_id: str) -> AuditRow | None:
    """返回「closing 阶段报告生成失败、仍可恢复」的审计，无则 None。

    ``_apply_closing_failure`` 在 closing → failed 时把稳定错误码（``ErrorCode``，
    全大写）写进 ``end_reason``；普通失败记录的是 ``EndReason.failed``。因此
    「``end_reason`` 不是 ``EndReason``」即可判定该审计还留有未完成的报告草稿。
    """

    stmt = (
        select(AuditRow)
        .where(
            AuditRow.session_id == session_id,
            AuditRow.status == AuditStatus.failed.value,
        )
        .order_by(AuditRow.created_at.desc(), AuditRow.id.desc())
        .limit(1)
    )
    audit = db.execute(stmt).scalar_one_or_none()
    if audit is None:
        return None
    if audit.end_reason:
        # 旧数据：closing → failed 时曾把稳定错误码写进 end_reason。
        try:
            EndReason(str(audit.end_reason))
        except ValueError:
            return audit
    # 新数据：end_reason 统一为 failed（错误码不是结束方式），错误码保留在失败的
    # closing（end_audit）Run 上；存在这样的 Run 即说明报告草稿还能恢复。
    failed_closing = db.execute(
        select(RunRow)
        .where(
            RunRow.audit_id == audit.id,
            RunRow.action == Action.end_audit.value,
            RunRow.status == RunStatus.failed.value,
        )
        .order_by(RunRow.created_at.desc(), RunRow.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if failed_closing is not None and failed_closing.error_code:
        return audit
    return None


def latest_audit_for_session(db: Session, session_id: str) -> AuditRow | None:
    """返回会话最近一次审计实例（任意状态）。"""

    stmt = (
        select(AuditRow)
        .where(AuditRow.session_id == session_id)
        .order_by(AuditRow.created_at.desc(), AuditRow.id.desc())
        .limit(1)
    )
    return db.execute(stmt).scalar_one_or_none()


def update_audit(
    db: Session,
    audit: AuditRow,
    *,
    now_iso: str,
    status: Any = UNSET,
    question_count: Any = UNSET,
    end_reason: Any = UNSET,
    active_question_id: Any = UNSET,
    pending_continuation: Any = UNSET,
    close_requested: Any = UNSET,
    closing_control_id: Any = UNSET,
    audit_version: Any = UNSET,
    dimension_states: Any = UNSET,
    report: Any = UNSET,
) -> AuditRow:
    """局部更新审计；未传入的字段保持原值。"""

    if status is not UNSET:
        value = _value(status)
        if value not in _enum_values(AuditStatus):
            raise AppError(ErrorCode.INVALID_REQUEST, f"未知审计状态：{value!r}")
        audit.status = str(value)

    if question_count is not UNSET:
        try:
            count = int(question_count)
        except (TypeError, ValueError) as exc:
            raise AppError(ErrorCode.INVALID_REQUEST, "question_count 必须是整数") from exc
        if count < 0 or count > AUDIT_QUESTION_HARD_LIMIT:
            raise AppError(
                ErrorCode.INVALID_REQUEST,
                f"question_count 必须在 0..{AUDIT_QUESTION_HARD_LIMIT} 之间",
                details={"question_count": count},
            )
        audit.question_count = count

    if end_reason is not UNSET:
        value = _value(end_reason)
        if value is not None and not _valid_end_reason(str(value)):
            raise AppError(ErrorCode.INVALID_REQUEST, f"未知结束原因：{value!r}")
        audit.end_reason = None if value is None else str(value)

    if active_question_id is not UNSET:
        audit.active_question_id = None if active_question_id is None else str(active_question_id)

    if pending_continuation is not UNSET:
        audit.pending_continuation = 1 if pending_continuation else 0

    if close_requested is not UNSET:
        audit.close_requested = 1 if close_requested else 0

    if closing_control_id is not UNSET:
        audit.closing_control_id = None if closing_control_id is None else str(closing_control_id)

    if audit_version is not UNSET:
        try:
            version = int(audit_version)
        except (TypeError, ValueError) as exc:
            raise AppError(ErrorCode.INVALID_REQUEST, "audit_version 必须是整数") from exc
        if version < 1:
            raise AppError(ErrorCode.INVALID_REQUEST, "audit_version 必须大于等于 1")
        audit.audit_version = version

    if dimension_states is not UNSET:
        audit.dimension_states_json = _json_text(dimension_states or [])

    if report is not UNSET:
        audit.report_json = None if report is None else _json_text(report)

    audit.updated_at = now_iso
    db.add(audit)
    db.flush()
    return audit


def transition_audit(
    db: Session,
    audit: AuditRow,
    *,
    expected: Iterable[Any],
    now_iso: str,
    status: Any = UNSET,
    end_reason: Any = UNSET,
    close_requested: Any = UNSET,
    closing_control_id: Any = UNSET,
) -> AuditRow | None:
    """仅当审计仍处于 ``expected`` 状态时应用状态迁移；已被并发终结时返回 None。

    ``update_audit`` 是读-改-写：取消请求与 closing Run 的完成落库并发时，后写者
    会把 ``completed`` 覆盖成 ``cancelled``（或反之）。终态只能由条件更新写入
    一次，这里用 ``UPDATE ... WHERE status IN (...)`` 保证互斥；未命中时刷新
    会话对象并返回 None，由调用方按最新状态处理。
    """

    values: dict[str, Any] = {"updated_at": now_iso}
    if status is not UNSET:
        value = _value(status)
        if value not in _enum_values(AuditStatus):
            raise AppError(ErrorCode.INVALID_REQUEST, f"未知审计状态：{value!r}")
        values["status"] = str(value)
    if end_reason is not UNSET:
        value = _value(end_reason)
        if value is not None and not _valid_end_reason(str(value)):
            raise AppError(ErrorCode.INVALID_REQUEST, f"未知结束原因：{value!r}")
        values["end_reason"] = None if value is None else str(value)
    if close_requested is not UNSET:
        values["close_requested"] = 1 if close_requested else 0
    if closing_control_id is not UNSET:
        values["closing_control_id"] = (
            None if closing_control_id is None else str(closing_control_id)
        )

    expected_values = [str(_value(item)) for item in expected]
    result = db.execute(
        sa_update(AuditRow)
        .where(AuditRow.id == audit.id, AuditRow.status.in_(expected_values))
        .values(**values)
    )
    db.refresh(audit)
    if result.rowcount != 1:
        return None
    return audit


# --------------------------------------------------------------------------- #
# 审计问题
# --------------------------------------------------------------------------- #


def add_question(
    db: Session,
    audit: AuditRow,
    *,
    ordinal: int,
    dimension: Any,
    issue_refs: Iterable[str] | None,
    question_text: str,
    question_message_id: str | None = None,
    now_iso: str,
) -> AuditQuestionRow:
    """新增审计问题；序号 1..18 内唯一，并同步审计 question_count。"""

    try:
        number = int(ordinal)
    except (TypeError, ValueError) as exc:
        raise AppError(ErrorCode.INVALID_REQUEST, "ordinal 必须是整数") from exc
    if number < 1 or number > AUDIT_QUESTION_HARD_LIMIT:
        raise AppError(
            ErrorCode.INVALID_REQUEST,
            f"审计问题序号必须在 1..{AUDIT_QUESTION_HARD_LIMIT} 之间",
            details={"ordinal": number},
        )
    dimension_value = _value(dimension)
    if dimension_value not in AUDIT_DIMENSIONS:
        raise AppError(
            ErrorCode.INVALID_REQUEST,
            f"未知审计维度：{dimension_value!r}",
            details={"dimension": dimension_value},
        )

    question_id_value = new_id()
    # ON CONFLICT DO NOTHING + RETURNING：序号重复时返回 None，不污染调用方事务。
    stmt = (
        upsert_insert(db, AuditQuestionRow)
        .values(
            id=question_id_value,
            audit_id=audit.id,
            ordinal=number,
            dimension=str(dimension_value),
            issue_refs_json=canonical_json([str(ref) for ref in (issue_refs or [])]),
            question_text=question_text or "",
            question_message_id=question_message_id,
            answer_message_id=None,
            assessment=Assessment.awaiting_answer.value,
            rationale="",
            evidence_refs_json=canonical_json([]),
            created_at=now_iso,
            updated_at=now_iso,
        )
        .on_conflict_do_nothing(index_elements=["audit_id", "ordinal"])
        .returning(AuditQuestionRow.id)
    )
    inserted = db.execute(stmt).scalar_one_or_none()
    if inserted is None:
        raise AppError(
            ErrorCode.INVALID_REQUEST,
            f"审计问题序号 {number} 已存在",
            details={"audit_id": audit.id, "ordinal": number},
        )
    row = db.get(AuditQuestionRow, inserted)
    if row is None:  # pragma: no cover - 插入成功后必然可读回
        raise AppError(
            ErrorCode.NOT_FOUND,
            "审计问题创建后无法读回",
            details={"question_id": inserted},
        )

    if number > int(audit.question_count or 0):
        audit.question_count = number
    audit.updated_at = now_iso
    db.add(audit)
    db.flush()
    return row


def get_question(db: Session, audit_id: str, question_id: str | None) -> AuditQuestionRow | None:
    """读取审计问题；ID 为空或不存在返回 None。"""

    if not question_id:
        return None
    stmt = select(AuditQuestionRow).where(
        AuditQuestionRow.audit_id == audit_id,
        AuditQuestionRow.id == question_id,
    )
    return db.execute(stmt).scalar_one_or_none()


def questions_for_audit(db: Session, audit_id: str) -> list[AuditQuestionRow]:
    """按 ordinal 升序返回审计问题列表。"""

    stmt = (
        select(AuditQuestionRow)
        .where(AuditQuestionRow.audit_id == audit_id)
        .order_by(AuditQuestionRow.ordinal.asc(), AuditQuestionRow.id.asc())
    )
    return list(db.execute(stmt).scalars())


def answer_question(
    db: Session,
    question: AuditQuestionRow,
    *,
    answer_message_id: str,
    now_iso: str,
) -> None:
    """记录问题对应的回答消息；评估结论由 ``record_assessment`` 单独写入。"""

    question.answer_message_id = answer_message_id
    question.updated_at = now_iso
    db.add(question)
    db.flush()


def record_assessment(
    db: Session,
    question: AuditQuestionRow,
    *,
    assessment: Any,
    rationale: str,
    evidence_refs: Iterable[str] | None,
    now_iso: str,
) -> None:
    """写入问题的评估结论与依据（当前值可被后续修订覆盖，修订历史另存）。"""

    value = _value(assessment)
    if value not in _enum_values(Assessment):
        raise AppError(ErrorCode.INVALID_REQUEST, f"未知评估结论：{value!r}")
    question.assessment = str(value)
    question.rationale = rationale or ""
    question.evidence_refs_json = canonical_json([str(ref) for ref in (evidence_refs or [])])
    question.updated_at = now_iso
    db.add(question)
    db.flush()


# --------------------------------------------------------------------------- #
# 修订记录（只追加）
# --------------------------------------------------------------------------- #


def add_assessment_revision(
    db: Session,
    *,
    audit_id: str,
    audit_version: int,
    dimension: str | None = None,
    question_id: str | None = None,
    before: dict[str, Any],
    after: dict[str, Any],
    origin: Any = "human",
    source_message_ids: Iterable[str] = (),
    evidence_refs: Iterable[str] = (),
    rationale: str = "",
    now_iso: str,
) -> str:
    """追加一条评估修订记录，返回修订 ID（旧修订永不覆盖）。"""

    origin_value = _value(origin)
    if origin_value not in _enum_values(OriginKind):
        raise AppError(ErrorCode.INVALID_REQUEST, f"未知修订来源：{origin_value!r}")
    row = AuditAssessmentRevisionRow(
        id=new_id(),
        audit_id=audit_id,
        audit_version=int(audit_version),
        dimension=dimension,
        question_id=question_id,
        before_json=canonical_json(_plain(before or {})),
        after_json=canonical_json(_plain(after or {})),
        origin=str(origin_value),
        source_message_ids_json=canonical_json([str(item) for item in source_message_ids]),
        evidence_refs_json=canonical_json([str(item) for item in evidence_refs]),
        rationale=rationale or "",
        created_at=now_iso,
    )
    db.add(row)
    db.flush()
    return row.id



__all__ = [
    "UNSET",
    "add_assessment_revision",
    "add_question",
    "answer_question",
    "audit_to_snapshot",
    "create_audit",
    "create_control_intent",
    "get_audit",
    "get_control",
    "get_control_by_request",
    "get_question",
    "latest_audit_for_session",
    "list_report_revisions",
    "open_audit_for_session",
    "pending_end_intent",
    "questions_for_audit",
    "record_assessment",
    "report_quality_stats",
    "require_audit",
    "save_report_revision",
    "update_audit",
    "update_control",
]
