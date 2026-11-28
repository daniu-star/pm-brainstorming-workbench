"""会话、消息、产品状态与证据仓储（PRD §5.2 / ADR-03）。

约定（团队共享，见 ``docs/v4-m1-interfaces.md``）：
* 每个函数只做一件事，不做权限或阶段判断；权限由 ``require_*`` 变体做；
* 不自带事务边界：调用方用 ``repositories.database.session_scope()`` 控制提交；
* 枚举参数接受 ``domain.contracts`` 的枚举或字符串，写库时取 ``.value``；
* ``UNSET`` 哨兵用于区分「不改」与「置 None」。
"""

from __future__ import annotations

import json

from domain.contracts import (
    BriefStatus,
    Claim,
    DecisionItem,
    Evidence,
    EvidenceKind,
    ExperimentItem,
    MessageStage,
    MessageStatus,
    OptionItem,
    ProductBrief,
    ProductState,
    SenderKind,
    SessionPhase,
    UnresolvedIssue,
    VerificationStatus,
    canonical_json,
    initial_product_state,
    is_session_id,
    new_id,
    sha256_text,
    utc_now_iso,
)

from domain.errors import (
    AppError,
    ErrorCode,
)

from repositories.database import (
    EvidenceRow,
    MessageRow,
    ProductStateRow,
    SessionIdAliasRow,
    SessionRow,
    SessionShareRow,
)

from sqlalchemy import (
    func,
    or_,
    select,
    update,
)

from typing import (
    Any,
    Iterable,
    Sequence,
)


from repositories.session_common import (  # noqa: F401
    ACTIVE_MESSAGE_STATUSES,
    MAX_MESSAGES_PAGE,
    MIN_MESSAGES_PAGE,
    PURGED_TITLE,
    SESSION_ROLE_EDITOR,
    SESSION_ROLE_OWNER,
    SESSION_ROLE_RANK,
    SESSION_ROLE_VIEWER,
    SESSION_SHARE_ROLES,
    UNSET,
    _page_limit,
    _value,
)

from repositories.session_share import (  # noqa: F401
    add_session_share,
    list_incoming_shares,
    list_owned_sessions,
    list_session_shares,
    list_sessions,
    remove_session_share,
    session_role,
    shares_by_session,
)

from repositories.session_message import (  # noqa: F401
    add_evidence,
    add_message,
    allocate_message_seq,
    count_messages,
    count_messages_for_sessions,
    evidence_to_model,
    get_evidence,
    get_message,
    get_product_state,
    list_evidence,
    list_messages,
    list_referenceable_evidence_ids,
    list_session_message_ids,
    list_session_message_refs,
    load_reference_texts,
    save_product_state,
)


def create_session(
    db,
    *,
    session_id: str | None = None,
    owner_email: str,
    problem_statement: str,
    now_iso: str | None = None,
) -> SessionRow:
    """建会话：同一事务内写 sessions 行 + 首条人类消息 + ProductState v1 草稿。"""

    now_iso = now_iso or utc_now_iso()
    sid = session_id or new_id()
    session = SessionRow(
        id=sid,
        owner_email=owner_email,
        phase=SessionPhase.clarifying.value,
        session_version=1,
        current_product_version=1,
        problem_statement=problem_statement or "",
        brief_status=BriefStatus.draft.value,
        next_message_seq=1,
        created_at=now_iso,
        updated_at=now_iso,
    )
    db.add(session)
    db.flush()

    # 首条人类消息（seq=1），并把 next_message_seq 推到 2
    db.add(
        MessageRow(
            id=new_id(),
            session_id=sid,
            seq=1,
            sender_kind=SenderKind.human.value,
            role_code=None,
            stage=MessageStage.clarify.value,
            content=problem_statement or "",
            status=MessageStatus.completed.value,
            created_at=now_iso,
        )
    )
    session.next_message_seq = 2

    state = initial_product_state(sid)
    db.add(
        ProductStateRow(
            session_id=sid,
            version=state.version,
            schema_version=state.schema_version,
            payload_json=canonical_json(state.model_dump(mode="json")),
            source_run_id=None,
            created_at=now_iso,
        )
    )
    db.flush()
    return session


def get_session(db, session_id: str, *, include_deleted: bool = False) -> SessionRow | None:
    session = db.get(SessionRow, session_id)
    if session is None:
        return None
    if session.deleted_at and not include_deleted:
        return None
    return session


def record_session_alias(
    db,
    legacy_id: str,
    session_id: str,
    *,
    source_path: str | None = None,
    now_iso: str | None = None,
) -> SessionIdAliasRow:
    """登记「旧 ID → 当前 32 hex ID」别名（幂等：同旧 ID 只保留首条）。"""

    value = (legacy_id or "").strip()
    if not value:
        raise AppError(ErrorCode.INVALID_REQUEST, "legacy_id 不能为空")
    if value == session_id:
        raise AppError(ErrorCode.INVALID_REQUEST, "legacy_id 与 session_id 相同，无需别名")
    existing = db.get(SessionIdAliasRow, value)
    if existing is not None:
        return existing
    row = SessionIdAliasRow(
        legacy_id=value,
        session_id=session_id,
        source_path=source_path,
        created_at=now_iso or utc_now_iso(),
    )
    db.add(row)
    db.flush()
    return row


def resolve_session_id(db, session_id: str) -> str | None:
    """把旧 ID 解析为当前会话 ID；已是 32 hex 或查无别名时原样返回。

    只做只读重定向：别名不参与写路径，也不改变归属校验（调用方仍按解析后的
    ``session.owner_email`` 判断权限）。
    """

    value = (session_id or "").strip()
    if not value:
        return None
    if is_session_id(value):
        return value
    alias = db.get(SessionIdAliasRow, value)
    if alias is None:
        return None
    return alias.session_id


def list_session_aliases(db, session_id: str) -> list[SessionIdAliasRow]:
    """列出某个会话登记过的旧 ID（调试/前端跳转提示用）。"""

    return list(
        db.execute(
            select(SessionIdAliasRow)
            .where(SessionIdAliasRow.session_id == session_id)
            .order_by(SessionIdAliasRow.created_at)
        ).scalars()
    )



def require_session(
    db, session_id: str, *, owner_email: str, include_deleted: bool = False
) -> SessionRow:
    session = get_session(db, session_id, include_deleted=include_deleted)
    if session is None:
        raise AppError(ErrorCode.NOT_FOUND, "会话不存在")
    if owner_email and session.owner_email != owner_email:
        # 归属不符与不存在对调用方等价，避免探测他人会话
        raise AppError(ErrorCode.FORBIDDEN, "无权访问该会话")
    return session



def purge_session_content(db, session: SessionRow, *, now_iso: str | None = None) -> dict[str, int]:
    """清除会话的在线正文（AC-39：「删除后在线正文已清除」）。

    只清正文与模型生成物，**保留**会话行、消息行、证据行与版本链等骨架，
    以便审计追溯「谁在什么时候删了什么」，同时避免删除后重新迁移旧源复活内容。

    返回各类被清理行数，便于日志与测试断言。
    """

    from repositories.database import (
        AuditQuestionRow,
        AuditRow,
        LoopArtifactRow,
        LoopStageResultRow,
    )

    now_iso = now_iso or utc_now_iso()
    counts: dict[str, int] = {}

    # 会话问题陈述（原始输入，最敏感）
    if session.problem_statement:
        session.problem_statement = ""
    session.updated_at = now_iso

    # 消息正文
    messages = db.execute(
        update(MessageRow)
        .where(MessageRow.session_id == session.id)
        .values(content="", status=MessageStatus.interrupted.value)
    )
    counts["messages"] = int(messages.rowcount or 0)

    # 证据正文（保留 kind/source_uri/verification_status 以便审计）
    evidence = db.execute(
        update(EvidenceRow)
        .where(EvidenceRow.session_id == session.id)
        .values(excerpt="", limitations=None, title=PURGED_TITLE)
    )
    counts["evidence"] = int(evidence.rowcount or 0)

    # 产品状态载荷：换成同版本骨架（保留 session_id/version 链，正文清空）
    states = db.execute(select(ProductStateRow).where(ProductStateRow.session_id == session.id))
    state_rows = list(states.scalars())
    for row in state_rows:
        skeleton = initial_product_state(session.id)
        payload = skeleton.model_dump(mode="json")
        payload["version"] = int(row.version)
        payload["source_run_id"] = None
        payload["created_at"] = row.created_at
        row.payload_json = canonical_json(payload)
    counts["product_states"] = len(state_rows)

    # 审计问题与报告（保留问题行与评估，清除文本）
    questions = db.execute(
        update(AuditQuestionRow)
        .where(AuditQuestionRow.audit_id.in_(select(AuditRow.id).where(AuditRow.session_id == session.id)))
        .values(question_text="", rationale="", evidence_refs_json="[]")
    )
    counts["audit_questions"] = int(questions.rowcount or 0)
    audits = db.execute(
        update(AuditRow)
        .where(AuditRow.session_id == session.id)
        .values(report_json=None, dimension_states_json="{}")
    )
    counts["audits"] = int(audits.rowcount or 0)

    # 闭环产物（MVP 规格/原型/测试报告文本）
    from repositories.database import LoopRow

    loops = list(db.execute(select(LoopRow.id).where(LoopRow.session_id == session.id)).scalars())
    if loops:
        payload_rows = db.execute(
            update(LoopArtifactRow).where(LoopArtifactRow.loop_id.in_(loops)).values(payload_json="{}")
        )
        counts["loop_artifacts"] = int(payload_rows.rowcount or 0)
        stage_rows = db.execute(
            update(LoopStageResultRow)
            .where(LoopStageResultRow.loop_id.in_(loops))
            .values(summary="", payload_json="{}")
        )
        counts["loop_stage_results"] = int(stage_rows.rowcount or 0)
        db.execute(update(LoopRow).where(LoopRow.id.in_(loops)).values(focus=""))

    db.flush()
    return counts


def soft_delete_session(
    db,
    session: SessionRow,
    *,
    now_iso: str | None = None,
    purge_content: bool = True,
) -> dict[str, int]:
    """软删会话；默认同时清除在线正文（``purge_content=False`` 仅置墓碑）。"""

    now_iso = now_iso or utc_now_iso()
    session.deleted_at = now_iso
    session.updated_at = now_iso
    session.active_run_id = None
    db.execute(
        update(MessageRow)
        .where(MessageRow.session_id == session.id, MessageRow.status.in_(ACTIVE_MESSAGE_STATUSES))
        .values(status=MessageStatus.interrupted.value)
    )
    counts = purge_session_content(db, session, now_iso=now_iso) if purge_content else {}
    db.flush()
    return counts


def touch_session(
    db,
    session: SessionRow,
    *,
    now_iso: str | None = None,
    phase: Any = UNSET,
    session_version: Any = UNSET,
    product_version: Any = UNSET,
    active_run_id: Any = UNSET,
    current_audit_id: Any = UNSET,
    current_control_id: Any = UNSET,
    brief_status: Any = UNSET,
) -> SessionRow:
    now_iso = now_iso or utc_now_iso()
    if phase is not UNSET:
        session.phase = _value(phase)
    if session_version is not UNSET:
        session.session_version = int(session_version)
    if product_version is not UNSET:
        session.current_product_version = int(product_version)
    if active_run_id is not UNSET:
        session.active_run_id = active_run_id
    if current_audit_id is not UNSET:
        session.current_audit_id = current_audit_id
    if current_control_id is not UNSET:
        session.current_control_id = current_control_id
    if brief_status is not UNSET:
        session.brief_status = _value(brief_status)
    session.updated_at = now_iso
    db.flush()
    return session


def bump_session_version(db, session: SessionRow) -> int:
    session.session_version = int(session.session_version or 0) + 1
    db.flush()
    return session.session_version
