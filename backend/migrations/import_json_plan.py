"""旧 JSON 会话导入的计划模型与行构造 helper（由 import_json_sessions 拆出）。

只做纯计算：旧阶段/角色映射、时间戳归一化、行对象构造与备份清单写出，
不读源目录、不开事务，便于单测直接构造计划。
"""

from __future__ import annotations

import json

from dataclasses import (
    dataclass,
    field,
)

from datetime import (
    UTC,
    datetime,
)

from domain.contracts import (
    MessageStage,
    RoleCode,
    SenderKind,
    SessionPhase,
    canonical_json,
    initial_product_state,
    is_session_id,
    new_id,
    sha256_text,
)

from repositories.database import (
    AuditRow,
    LegacyArtifactRow,
    MessageRow,
    MigrationRecordRow,
    ProductStateRow,
    SessionIdAliasRow,
    SessionRow,
)


LEGACY_UNKNOWN_OWNER = "legacy-unknown@local"
"""空 owner 旧会话的隔离账号，避免被分配给首个登录者或公开展示。"""

LEGACY_MAX_MESSAGES = 200
"""旧 ``db/session_store.py`` 的 MAX_MESSAGES 截断阈值（达到即标记不完整）。"""

LEGACY_PHASE_MAP: dict[str, str] = {
    "define": SessionPhase.clarifying.value,
    "coach": SessionPhase.clarifying.value,
    "brainstorm": SessionPhase.brainstorming.value,
    "interview": SessionPhase.auditing.value,
}
"""PRD §8.1 规定的旧阶段到 v1 阶段映射。"""

ARTIFACT_KIND_CANVAS = "legacy_canvas"
ARTIFACT_KIND_INTERVIEW = "legacy_interview"

_HUMAN_ROLES = frozenset({"user", "human"})
_AGENT_ROLES = frozenset({"assistant", "agent", "model", "bot"})
_EXPERT_ROLE_VALUES = frozenset(role.value for role in RoleCode)
_STAGE_BY_PHASE: dict[str, str] = {
    SessionPhase.clarifying.value: MessageStage.clarify.value,
    SessionPhase.brainstorming.value: MessageStage.brainstorm.value,
    SessionPhase.auditing.value: MessageStage.audit.value,
    SessionPhase.audit_completed.value: MessageStage.audit.value,
}

_IMPORTED = "imported"
_CONFLICT = "conflict"
_INVALID = "invalid"
_SKIPPED = "skipped"


# --------------------------------------------------------------------------- #
# 数据结构
# --------------------------------------------------------------------------- #
@dataclass(slots=True)
class SourceFile:
    """一个源文件的读取结果（解析失败时 ``payload`` 为 None）。"""

    path: Path
    source_path: str
    size_bytes: int
    source_hash: str
    payload: dict[str, Any] | None = None
    error: str | None = None


@dataclass(slots=True)
class ImportPlan:
    """单个源文件的导入计划（全部为可序列化的纯数据）。"""

    source: SourceFile
    legacy_id: str
    session_id: str
    phase: str
    owner_email: str
    owner_isolated: bool
    problem_statement: str
    created_at: str
    messages: list[dict[str, Any]] = field(default_factory=list)
    canvas_tree: Any = None
    canvas_last_msg_index: Any = None
    interview_question_count: int = 0
    interview_dimensions: list[str] = field(default_factory=list)
    is_legacy_interview: bool = False
    history_incomplete: bool = False
    warnings: list[str] = field(default_factory=list)

    @property
    def message_count(self) -> int:
        return len(self.messages)


# --------------------------------------------------------------------------- #
# 纯函数工具
# --------------------------------------------------------------------------- #
def map_legacy_session_id(legacy_id: str, warnings: list[str] | None = None) -> str:
    """把旧 ID 映射为 32 位小写 hex；非 32 hex 时确定性哈希，避免随机 ID。"""

    value = (legacy_id or "").strip()
    if not value:
        raise ValueError("缺少会话 ID")
    if is_session_id(value):
        return value
    mapped = sha256_text(value)[:32]
    if warnings is not None:
        warnings.append(f"legacy_id_remapped:{value}->{mapped}")
    return mapped


def normalize_timestamp(raw: Any, *, fallback: str, warnings: list[str] | None = None) -> str:
    """归一化旧时间戳：缺时区按 UTC 处理并记录迁移假设，无法解析则回退。"""

    if not isinstance(raw, str) or not raw.strip():
        return fallback
    text = raw.strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        if warnings is not None:
            warnings.append("invalid_timestamp_fallback")
        return fallback
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
        if warnings is not None:
            warnings.append("timestamp_assumed_utc")
    return parsed.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _message_stage(phase: str) -> str:
    return _STAGE_BY_PHASE.get(phase, MessageStage.clarify.value)


def _map_role(role: Any, warnings: list[str]) -> tuple[str, str | None]:
    """旧消息角色 → (sender_kind, role_code|None)。"""

    name = str(role or "").strip().lower()
    if name in _HUMAN_ROLES:
        return SenderKind.human.value, None
    if name in _AGENT_ROLES:
        return SenderKind.agent.value, None
    if name in _EXPERT_ROLE_VALUES:
        return SenderKind.agent.value, name
    if name:
        warnings.append(f"unknown_message_role:{name}")
    else:
        warnings.append("missing_message_role")
    return SenderKind.agent.value, None


def _parse_messages(raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError("messages 不是数组")
    messages: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, dict):
            messages.append(item)
    return messages


def _first_human_content(messages: Iterable[dict[str, Any]]) -> str:
    for item in messages:
        role = str(item.get("role") or "").strip().lower()
        if role in _HUMAN_ROLES:
            content = item.get("content")
            if isinstance(content, str) and content.strip():
                return content
    return ""



def _dedupe_duplicates(plans: Sequence[ImportPlan]) -> dict[str, list[str]]:
    """返回 ``legacy_id -> [source_path, ...]``（仅出现多次的 ID）。"""

    grouped: dict[str, list[str]] = {}
    for plan in plans:
        grouped.setdefault(plan.legacy_id, []).append(plan.source.source_path)
    return {legacy_id: paths for legacy_id, paths in grouped.items() if len(paths) > 1}


# --------------------------------------------------------------------------- #
# 行构造
# --------------------------------------------------------------------------- #
def _build_session_row(plan: ImportPlan, now_iso: str) -> SessionRow:
    return SessionRow(
        id=plan.session_id,
        owner_email=plan.owner_email,
        phase=plan.phase,
        session_version=1,
        current_product_version=1,
        current_audit_id=None,
        active_run_id=None,
        current_control_id=None,
        problem_statement=plan.problem_statement,
        brief_status="draft",
        next_message_seq=plan.message_count + 1,
        created_at=plan.created_at,
        updated_at=now_iso,
        deleted_at=None,
    )


def _build_alias_row(plan: ImportPlan, now_iso: str) -> SessionIdAliasRow | None:
    """旧 ID 被确定性重映射时登记别名，让旧书签链接仍可打开（PRD §8.1）。"""

    if plan.legacy_id == plan.session_id:
        return None
    return SessionIdAliasRow(
        legacy_id=plan.legacy_id,
        session_id=plan.session_id,
        source_path=plan.source.source_path,
        created_at=now_iso,
    )


def _build_message_rows(plan: ImportPlan, now_iso: str) -> list[MessageRow]:
    rows: list[MessageRow] = []
    stage = _message_stage(plan.phase)
    for index, item in enumerate(plan.messages, start=1):
        sender_kind, role_code = _map_role(item.get("role"), plan.warnings)
        content = item.get("content")
        rows.append(
            MessageRow(
                id=new_id(),
                session_id=plan.session_id,
                seq=index,
                sender_kind=sender_kind,
                role_code=role_code,
                stage=stage,
                content=content if isinstance(content, str) else "",
                status="completed",
                run_id=None,
                audit_id=None,
                created_at=normalize_timestamp(
                    item.get("timestamp"), fallback=plan.created_at
                ),
            )
        )
    return rows


def _build_product_state_row(plan: ImportPlan, now_iso: str) -> ProductStateRow:
    state = initial_product_state(plan.session_id)
    return ProductStateRow(
        session_id=plan.session_id,
        version=state.version,
        schema_version=state.schema_version,
        payload_json=canonical_json(state.model_dump(mode="json")),
        source_run_id=None,
        created_at=plan.created_at,
    )


def _build_canvas_artifact(plan: ImportPlan, now_iso: str) -> LegacyArtifactRow | None:
    if plan.canvas_tree is None:
        return None
    payload = {
        "canvas_tree": plan.canvas_tree,
        "canvas_last_msg_index": plan.canvas_last_msg_index,
        "source_text_verified": False,
        "note": "旧画布原样归档；source_text 未经验证，仅供浏览历史。",
    }
    return LegacyArtifactRow(
        id=new_id(),
        session_id=plan.session_id,
        kind=ARTIFACT_KIND_CANVAS,
        payload_json=canonical_json(payload),
        source_path=plan.source.source_path,
        created_at=now_iso,
    )


def _build_interview_rows(
    plan: ImportPlan, now_iso: str
) -> tuple[AuditRow, LegacyArtifactRow]:
    audit = AuditRow(
        id=new_id(),
        session_id=plan.session_id,
        product_version=1,
        audit_version=1,
        status="cancelled",
        question_count=plan.interview_question_count,
        end_reason="legacy_unstructured",
        dimension_states_json=canonical_json([]),
        report_json=None,
        active_question_id=None,
        pending_continuation=0,
        close_requested=0,
        closing_control_id=None,
        created_at=plan.created_at,
        updated_at=now_iso,
    )
    artifact_payload = {
        "legacy_phase": "interview",
        "interview_dimensions_covered": plan.interview_dimensions,
        "interview_question_count": plan.interview_question_count,
        "note": "旧关键词维度仅表示“曾讨论”，未映射为 supported；活动面试已结束为 cancelled。",
    }
    artifact = LegacyArtifactRow(
        id=new_id(),
        session_id=plan.session_id,
        kind=ARTIFACT_KIND_INTERVIEW,
        payload_json=canonical_json(artifact_payload),
        source_path=plan.source.source_path,
        created_at=now_iso,
    )
    return audit, artifact


def _build_record(
    *,
    source: SourceFile,
    session_id: str | None,
    status: str,
    warnings: Sequence[str],
    now_iso: str,
) -> MigrationRecordRow:
    return MigrationRecordRow(
        source_path=source.source_path,
        source_hash=source.source_hash,
        session_id=session_id,
        import_status=status,
        warnings_json=canonical_json(list(warnings)),
        imported_at=now_iso,
    )



def _write_manifest(
    manifest_dir: Path,
    source_dir: Path,
    sources: Sequence[SourceFile],
    plans: Sequence[ImportPlan],
    now_iso: str,
) -> Path:
    """在写库前落盘备份清单（源路径 + SHA-256 + 大小），不复制/移动源文件。"""

    manifest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = manifest_dir / f"import_manifest_{stamp}.json"
    plan_by_path = {plan.source.source_path: plan for plan in plans}
    entries: list[dict[str, Any]] = []
    for source in sources:
        plan = plan_by_path.get(source.source_path)
        entries.append(
            {
                "source_path": source.source_path,
                "source_hash": source.source_hash,
                "size_bytes": source.size_bytes,
                "valid": source.payload is not None,
                "legacy_id": plan.legacy_id if plan is not None else None,
                "session_id": plan.session_id if plan is not None else None,
                "error": source.error,
            }
        )
    payload = {
        "generated_at": now_iso,
        "source": str(source_dir),
        "files": entries,
    }
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(target)
    return target


# --------------------------------------------------------------------------- #
# 应用导入
# --------------------------------------------------------------------------- #
def _import_plan(db: Session, plan: ImportPlan, now_iso: str) -> None:
    """在同一事务中写入会话、消息、产品状态、归档与控制记录。"""

    db.add(_build_session_row(plan, now_iso))
    db.flush()
    db.add(_build_product_state_row(plan, now_iso))
    alias = _build_alias_row(plan, now_iso)
    if alias is not None:
        db.add(alias)
    for row in _build_message_rows(plan, now_iso):
        db.add(row)
    if plan.canvas_tree is not None:
        db.add(_build_canvas_artifact(plan, now_iso))
    if plan.is_legacy_interview:
        audit, artifact = _build_interview_rows(plan, now_iso)
        db.add(audit)
        db.add(artifact)
    db.flush()
