"""contracts 子模块：命令解析与回执、Run 快照/事件、会话与消息视图、步骤结果（自原 contracts.py 按行切片，勿手改结构）。"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# 依赖的前序子模块（按依赖顺序再导出）
from .constants import *  # noqa: F401,F403
from .enums import *  # noqa: F401,F403
from .models_product import *  # noqa: F401,F403
from .loop import *  # noqa: F401,F403

# ---- 原 contracts.py 第 1618-1809 行 ----
class CommandRequest(StrictModel):
    """POST /api/v2/sessions/{sid}/commands 的请求体。"""

    request_id: str = Field(min_length=8, max_length=64)
    action: Action
    expected_session_version: int | None = Field(default=None, ge=1)
    payload: dict[str, Any] = Field(default_factory=dict)


class ParsedCommand(StrictModel):
    request_id: str
    action: Action
    expected_session_version: int | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    body: StrictModel | None = None
    input_hash: str = ""
    resource_scope: str = ""


def parse_command(action: Action, request_id: str, payload: dict[str, Any], expected_session_version: int | None, resource_scope: str) -> ParsedCommand:
    model = PAYLOAD_MODELS.get(action)
    if model is None:
        raise ValueError(f"no payload model for action {action}")
    body = model.model_validate(payload)
    dumped = body.model_dump(mode="json")
    return ParsedCommand(
        request_id=request_id,
        action=action,
        expected_session_version=expected_session_version,
        payload=dumped,
        body=body,
        input_hash=input_hash(str(action), resource_scope, dumped, expected_session_version),
        resource_scope=resource_scope,
    )


class RunReceipt(StrictModel):
    run_id: str
    session_id: str
    action: Action
    status: RunStatus
    session_version: int
    base_product_version: int
    events_url: str
    reused: bool = False
    audit_id: str | None = None
    loop_id: str | None = None


class ControlReceipt(StrictModel):
    control_id: str
    audit_id: str
    status: ControlStatus
    session_version: int
    related_run_id: str | None = None
    reused: bool = False
    action: Action | None = None


class StartAuditRecovery(StrictModel):
    """已有 opening/active/closing 审计时的 200 恢复回执。"""

    audit_id: str
    reused: bool = True
    status: AuditStatus
    current_run_id: str | None = None
    latest_run_id: str | None = None
    session_version: int


class RunSnapshot(StrictModel):
    run_id: str
    session_id: str
    action: Action
    status: RunStatus
    base_session_version: int = 0
    base_product_version: int = 1
    result_product_version: int | None = None
    steps: list[dict[str, Any]] = Field(default_factory=list)
    messages: list[dict[str, Any]] = Field(default_factory=list)
    session_version: int = 1
    product_version: int = 1
    canvas: CanvasProjection | None = None
    audit: AuditSnapshot | None = None
    loop: LoopSnapshot | None = None
    loop_id: str | None = None
    snapshot_event_seq: int = 0
    latest_event_seq: int = 0


# --------------------------------------------------------------------------- #
# 事件（FR-06）
# --------------------------------------------------------------------------- #


class RunEvent(StrictModel):
    schema_version: int = SCHEMA_VERSION
    session_id: str
    run_id: str
    event_seq: int = Field(ge=1)
    type: EventType
    occurred_at: str = Field(default_factory=utc_now_iso)
    payload: dict[str, Any] = Field(default_factory=dict)

    def to_sse_data(self) -> str:
        return canonical_json(self.model_dump(mode="json"))

    @property
    def is_terminal(self) -> bool:
        return self.type in TERMINAL_EVENT_TYPES


# --------------------------------------------------------------------------- #
# 会话与消息视图
# --------------------------------------------------------------------------- #


class SessionView(StrictModel):
    id: str
    owner_email: str
    phase: SessionPhase
    session_version: int = 1
    current_product_version: int = 1
    current_audit_id: str | None = None
    active_run_id: str | None = None
    problem_statement: str = ""
    brief_status: BriefStatus = BriefStatus.draft
    current_loop_id: str | None = None
    created_at: str = ""
    updated_at: str = ""
    deleted_at: str | None = None
    message_count: int = 0
    #: 当前请求账号在该会话上的角色（owner/editor/viewer，第 39 批）。
    #: 列表与详情都返回它，前端据此隐藏「删除 / 共享管理」等所有者操作；
    #: 早于本批的旧调用（如创建会话的幂等重放快照）缺省为 owner。
    my_role: Literal["owner", "editor", "viewer"] = "owner"


class MessageView(StrictModel):
    id: str
    session_id: str
    seq: int
    sender_kind: SenderKind
    role_code: RoleCode | None = None
    stage: MessageStage = MessageStage.clarify
    content: str = ""
    status: MessageStatus = MessageStatus.completed
    run_id: str | None = None
    audit_id: str | None = None
    created_at: str = ""


class RunView(StrictModel):
    id: str
    session_id: str
    action: Action
    status: RunStatus
    request_id: str
    base_session_version: int = 0
    base_product_version: int = 1
    result_product_version: int | None = None
    lease_owner: str | None = None
    lease_epoch: int = 0
    lease_expires_at: int | None = None
    parent_run_id: str | None = None
    audit_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    created_at: str = ""
    started_at: str | None = None
    finished_at: str | None = None
    deadline_at: int | None = None


# --------------------------------------------------------------------------- #
# 内部步骤结果
# --------------------------------------------------------------------------- #


class StepOutcome(StrictModel):
    """runner 与 workflow 之间的统一返回值。"""

    status: StepStatus = StepStatus.succeeded
    output: dict[str, Any] = Field(default_factory=dict)
    messages: list[dict[str, Any]] = Field(default_factory=list)
    product_state: ProductState | None = None
    events: list[dict[str, Any]] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    upstream_calls: int = 0
    output_tokens: int = 0
    limitation: str | None = None
