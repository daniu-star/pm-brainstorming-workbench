"""消息 / 产品状态 / 证据 仓储（由 session_repo 拆出，PRD §5.2 / ADR-03）。

消息序号由会话行上的 ``next_message_seq`` 原子分配；产品状态整体 JSON 覆盖写；
证据按内容哈希去重并保留验证状态。
"""

from __future__ import annotations

import json

from domain.contracts import (
    Evidence,
    EvidenceKind,
    MessageStatus,
    ProductState,
    VerificationStatus,
    canonical_json,
    initial_product_state,
    new_id,
    sha256_text,
    utc_now_iso,
)

from domain.errors import (
    AppError,
    ErrorCode,
)

from services.text_hygiene import strip_internal_ids

from repositories.database import (
    EvidenceRow,
    MessageRow,
    ProductStateRow,
)

from repositories.session_common import (
    _page_limit,
    _value,
)

from sqlalchemy import (
    func,
    or_,
    select,
)


def count_messages(db, session_id: str) -> int:
    return int(
        db.execute(
            select(func.count())
            .select_from(MessageRow)
            .where(MessageRow.session_id == session_id)
        ).scalar_one()
    )


def count_messages_for_sessions(db, session_ids: Sequence[str]) -> dict[str, int]:
    if not session_ids:
        return {}
    rows = db.execute(
        select(MessageRow.session_id, func.count())
        .where(MessageRow.session_id.in_(list(session_ids)))
        .group_by(MessageRow.session_id)
    ).all()
    return {sid: int(count) for sid, count in rows}


# --------------------------------------------------------------------------- #
# 消息
# --------------------------------------------------------------------------- #


def allocate_message_seq(db, session: SessionRow) -> int:
    current = int(session.next_message_seq or 1)
    session.next_message_seq = current + 1
    db.flush()
    return current


def add_message(
    db,
    session: SessionRow,
    *,
    sender_kind: Any,
    stage: Any,
    content: str,
    status: Any = MessageStatus.completed,
    role_code: Any = None,
    run_id: str | None = None,
    audit_id: str | None = None,
    message_id: str | None = None,
    now_iso: str | None = None,
) -> MessageRow:
    now_iso = now_iso or utc_now_iso()
    seq = allocate_message_seq(db, session)
    row = MessageRow(
        id=message_id or new_id(),
        session_id=session.id,
        seq=seq,
        sender_kind=_value(sender_kind),
        role_code=_value(role_code) if role_code is not None else None,
        stage=_value(stage),
        content=strip_internal_ids(content or ""),
        status=_value(status),
        run_id=run_id,
        audit_id=audit_id,
        created_at=now_iso,
    )
    db.add(row)
    session.updated_at = now_iso
    db.flush()
    return row


def get_message(db, session_id: str, message_id: str) -> MessageRow | None:
    row = db.get(MessageRow, message_id)
    if row is None or row.session_id != session_id:
        return None
    return row


def list_messages(
    db,
    session_id: str,
    *,
    before_seq: int | None = None,
    limit: int = 50,
    stage: Any = None,
    audit_id: str | None = None,
) -> list[MessageRow]:
    """返回 seq 升序的一页消息；``before_seq`` 取更早的消息。"""

    limit = _page_limit(limit)
    stmt = select(MessageRow).where(MessageRow.session_id == session_id)
    if before_seq is not None:
        stmt = stmt.where(MessageRow.seq < int(before_seq))
    if stage is not None:
        stmt = stmt.where(MessageRow.stage == _value(stage))
    if audit_id is not None:
        stmt = stmt.where(MessageRow.audit_id == audit_id)
    stmt = stmt.order_by(MessageRow.seq.desc()).limit(limit)
    rows = list(db.execute(stmt).scalars().all())
    rows.reverse()
    return rows


# --------------------------------------------------------------------------- #
# 产品状态（只增不改）
# --------------------------------------------------------------------------- #


def get_product_state(db, session_id: str, version: int | None = None) -> ProductState:
    stmt = select(ProductStateRow).where(ProductStateRow.session_id == session_id)
    if version is not None:
        stmt = stmt.where(ProductStateRow.version == int(version))
    stmt = stmt.order_by(ProductStateRow.version.desc()).limit(1)
    row = db.execute(stmt).scalar_one_or_none()
    if row is None:
        return initial_product_state(session_id)
    return ProductState.model_validate(json.loads(row.payload_json))


def save_product_state(
    db, session: SessionRow, state: ProductState, *, now_iso: str | None = None
) -> ProductState:
    """插入新版本行（调用方保证 version 严格递增）；同步会话当前版本。"""

    now_iso = now_iso or utc_now_iso()
    if int(state.version) <= int(session.current_product_version or 1):
        raise AppError(
            ErrorCode.INVALID_REQUEST,
            "产品状态版本必须递增",
            details={
                "current_product_version": session.current_product_version,
                "got": state.version,
            },
        )
    db.add(
        ProductStateRow(
            session_id=session.id,
            version=int(state.version),
            schema_version=int(state.schema_version),
            payload_json=canonical_json(state.model_dump(mode="json")),
            source_run_id=state.source_run_id,
            created_at=now_iso,
        )
    )
    session.current_product_version = int(state.version)
    session.updated_at = now_iso
    db.flush()
    return state


# --------------------------------------------------------------------------- #
# 证据
# --------------------------------------------------------------------------- #


def add_evidence(
    db,
    session: SessionRow | None,
    *,
    kind: Any,
    title: str = "",
    excerpt: str,
    source_uri: str | None = None,
    source_date: str | None = None,
    limitations: str | None = None,
    created_by: str | None = None,
    verification_status: Any = VerificationStatus.unverified,
    now_iso: str | None = None,
) -> EvidenceRow:
    now_iso = now_iso or utc_now_iso()
    content_hash = sha256_text(f"{_value(kind)}:{source_uri or ''}:{excerpt}")
    # 按内容哈希去重（H1）：同一会话内（公开知识为 session_id IS NULL）同样内容
    # 只保留一条证据。没有唯一约束，靠这里先查后插；重复登记时「核验等级只升不降」。
    existing_stmt = select(EvidenceRow).where(EvidenceRow.content_hash == content_hash)
    if session is not None:
        existing_stmt = existing_stmt.where(EvidenceRow.session_id == session.id)
    else:
        existing_stmt = existing_stmt.where(EvidenceRow.session_id.is_(None))
    existing = db.execute(
        existing_stmt.order_by(EvidenceRow.created_at.asc()).limit(1)
    ).scalar_one_or_none()
    if existing is not None:
        if session is not None:
            order = {"unverified": 0, "source_checked": 1, "user_confirmed": 2}
            incoming = _value(verification_status)
            if order.get(incoming, 0) > order.get(str(existing.verification_status), 0):
                existing.verification_status = incoming
                db.flush()
        return existing
    row = EvidenceRow(
        id=new_id(),
        session_id=session.id if session is not None else None,
        kind=_value(kind),
        source_uri=source_uri,
        title=title or "",
        excerpt=excerpt,
        content_hash=content_hash,
        source_date=source_date,
        retrieved_at=now_iso,
        verification_status=_value(verification_status),
        limitations=limitations,
        created_by=created_by,
        created_at=now_iso,
    )
    db.add(row)
    db.flush()
    return row


def get_evidence(db, evidence_id: str) -> EvidenceRow | None:
    return db.get(EvidenceRow, evidence_id)


def list_evidence(db, session_id: str, *, limit: int = 50) -> list[EvidenceRow]:
    limit = _page_limit(limit)
    return list(
        db.execute(
            select(EvidenceRow)
            .where(EvidenceRow.session_id == session_id)
            .order_by(EvidenceRow.retrieved_at.desc())
            .limit(limit)
        ).scalars().all()
    )


def list_referenceable_evidence_ids(db, session_id: str, *, limit: int = 500) -> set[str]:
    """可被模型引用的证据 ID 集合：本会话证据 + 公开知识域（``session_id IS NULL``）。

    用于 FR-04C 的引用归属校验；超过 ``limit`` 的部分不返回，多出来的 ID 会被判为
    不可引用（宁可让模型少引用，也不放过越权引用）。
    """

    limit = max(1, min(int(limit), 2000))
    rows = db.execute(
        select(EvidenceRow.id)
        .where(or_(EvidenceRow.session_id == session_id, EvidenceRow.session_id.is_(None)))
        .order_by(EvidenceRow.retrieved_at.desc())
        .limit(limit)
    ).scalars().all()
    return {str(item) for item in rows}


def list_session_message_ids(db, session_id: str, *, limit: int = 500) -> set[str]:
    """本会话最近 ``limit`` 条消息的 ID 集合（供 ``source_message_ids`` 归属校验）。"""

    limit = max(1, min(int(limit), 2000))
    rows = db.execute(
        select(MessageRow.id)
        .where(MessageRow.session_id == session_id)
        .order_by(MessageRow.seq.desc())
        .limit(limit)
    ).scalars().all()
    return {str(item) for item in rows}


def list_session_message_refs(
    db: Session, session_id: str, *, limit: int = 500
) -> dict[str, str]:
    """``str(seq) -> message_id`` 映射。

    上下文里消息以 ``[#seq]`` 形式展示，模型会自然地把 ``#3`` 写进
    ``source_message_ids``。这里提供序号到真实 ID 的确定性映射，
    由 workfce 侧把序号规范化成 ID 后再做归属校验（不放大权限：
    映射只覆盖本会话消息）。
    """

    clamped = max(1, min(int(limit), 2000))
    rows = db.execute(
        select(MessageRow.seq, MessageRow.id)
        .where(MessageRow.session_id == session_id)
        .order_by(MessageRow.seq.desc())
        .limit(clamped)
    ).all()
    return {str(seq): message_id for seq, message_id in rows}


def load_reference_texts(
    db, session_id: str, *, limit: int = 500
) -> tuple[dict[str, str], dict[str, str]]:
    """取「消息 ID → 正文」「证据 ID → 标题/摘录/来源」两份文本表。

    供 AC-20 数字可追溯性校验使用：论断里的数字必须能在它自己引用的
    消息或证据原文里找到，否则标为「未验证数字」。
    """

    limit = max(1, min(int(limit), 2000))
    message_rows = db.execute(
        select(MessageRow.id, MessageRow.content)
        .where(MessageRow.session_id == session_id)
        .order_by(MessageRow.seq.desc())
        .limit(limit)
    ).all()
    message_texts = {str(row[0]): str(row[1] or "") for row in message_rows}

    evidence_rows = db.execute(
        select(EvidenceRow.id, EvidenceRow.title, EvidenceRow.excerpt, EvidenceRow.source_uri)
        .where(or_(EvidenceRow.session_id == session_id, EvidenceRow.session_id.is_(None)))
        .order_by(EvidenceRow.retrieved_at.desc())
        .limit(limit)
    ).all()
    evidence_texts = {
        str(row[0]): "\n".join(part for part in (str(row[1] or ""), str(row[2] or ""), str(row[3] or "")) if part)
        for row in evidence_rows
    }
    return message_texts, evidence_texts


def evidence_to_model(row: EvidenceRow) -> Evidence:
    return Evidence(
        id=row.id,
        session_id=row.session_id,
        kind=EvidenceKind(row.kind),
        source_uri=row.source_uri,
        title=row.title or "",
        excerpt=row.excerpt or "",
        source_date=row.source_date,
        retrieved_at=row.retrieved_at,
        verification_status=VerificationStatus(row.verification_status),
        limitations=row.limitations,
        content_hash=row.content_hash or "",
    )
