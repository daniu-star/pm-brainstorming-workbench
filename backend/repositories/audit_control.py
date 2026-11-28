"""审计控制意图仓储（由 audit_repo 拆出，FR-07）。

控制意图按 ``request_id`` 幂等：重复请求复用同一行，只更新状态。
"""

from __future__ import annotations

from domain.contracts import (
    Action,
    ControlStatus,
    new_id,
)

from domain.errors import (
    AppError,
    ErrorCode,
)

from repositories.audit_common import (
    UNSET,
    _PENDING_END_STATUSES,
    _enum_values,
    _value,
)

from repositories.database import ControlIntentRow

from sqlalchemy import (
    func,
    select,
)

from sqlalchemy.dialects.sqlite import insert as sqlite_insert


def create_control_intent(
    db: Session,
    *,
    session_id: str,
    audit_id: str,
    owner_email: str,
    request_id: str,
    action: Any,
    target_run_id: str | None = None,
    now_iso: str,
) -> ControlIntentRow:
    """登记结束/取消审计的控制意图；同 owner+request_id 幂等返回原行。"""

    action_value = _value(action)
    if action_value not in (Action.end_audit.value, Action.cancel_audit.value):
        raise AppError(ErrorCode.INVALID_REQUEST, f"未知控制动作：{action_value!r}")

    control_id_value = new_id()
    # (owner_email, request_id) 唯一：冲突时不插入，随后回读原行做幂等判断。
    stmt = (
        sqlite_insert(ControlIntentRow)
        .values(
            id=control_id_value,
            session_id=session_id,
            audit_id=audit_id,
            owner_email=owner_email,
            request_id=request_id,
            action=str(action_value),
            target_run_id=target_run_id,
            status=ControlStatus.accepted.value,
            related_run_id=None,
            error_code=None,
            created_at=now_iso,
            updated_at=now_iso,
        )
        .on_conflict_do_nothing(index_elements=["owner_email", "request_id"])
        .returning(ControlIntentRow.id)
    )
    inserted = db.execute(stmt).scalar_one_or_none()
    if inserted is not None:
        row = db.get(ControlIntentRow, inserted)
        if row is None:  # pragma: no cover - 插入成功后必然可读回
            raise AppError(
                ErrorCode.NOT_FOUND,
                "控制意图创建后无法读回",
                details={"control_id": inserted},
            )
        return row

    existing = get_control_by_request(db, owner_email, request_id)
    if existing is None:  # pragma: no cover - 唯一冲突后必然可读回
        raise AppError(
            ErrorCode.INVALID_REQUEST,
            "控制意图创建失败：request_id 冲突",
            details={"request_id": request_id},
        )
    if existing.action != str(action_value):
        raise AppError(
            ErrorCode.IDEMPOTENCY_KEY_REUSED,
            "同一 request_id 已用于不同控制动作",
            details={"request_id": request_id, "original_action": existing.action},
        )
    return existing


def get_control(db: Session, control_id: str) -> ControlIntentRow | None:
    """按 ID 读取控制意图。"""

    if not control_id:
        return None
    return db.get(ControlIntentRow, control_id)


def get_control_by_request(db: Session, owner_email: str, request_id: str) -> ControlIntentRow | None:
    """按 owner+request_id 读取控制意图（幂等键）。"""

    normalized = (owner_email or "").strip().lower()
    stmt = select(ControlIntentRow).where(
        func.lower(ControlIntentRow.owner_email) == normalized,
        ControlIntentRow.request_id == request_id,
    )
    return db.execute(stmt).scalar_one_or_none()


def pending_end_intent(db: Session, audit_id: str) -> ControlIntentRow | None:
    """返回审计中尚未完成的 end_audit 意图（accepted/scheduled）。"""

    stmt = (
        select(ControlIntentRow)
        .where(
            ControlIntentRow.audit_id == audit_id,
            ControlIntentRow.action == Action.end_audit.value,
            ControlIntentRow.status.in_(_PENDING_END_STATUSES),
        )
        .order_by(ControlIntentRow.created_at.desc(), ControlIntentRow.id.desc())
        .limit(1)
    )
    return db.execute(stmt).scalar_one_or_none()


def update_control(
    db: Session,
    control: ControlIntentRow,
    *,
    status: Any,
    related_run_id: Any = UNSET,
    error_code: Any = UNSET,
    now_iso: str,
) -> None:
    """更新控制意图状态（可选关联 Run / 错误码）。"""

    value = _value(status)
    if value not in _enum_values(ControlStatus):
        raise AppError(ErrorCode.INVALID_REQUEST, f"未知控制状态：{value!r}")
    control.status = str(value)
    if related_run_id is not UNSET:
        control.related_run_id = None if related_run_id is None else str(related_run_id)
    if error_code is not UNSET:
        control.error_code = None if error_code is None else str(error_code)
    control.updated_at = now_iso
    db.add(control)
    db.flush()
