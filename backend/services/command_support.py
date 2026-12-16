"""命令服务的视图/小工具/幂等辅助（从 services/command_service.py 抽出，便于控制单文件行数）。

原模块仍再导出这些名字，历史导入路径不变。

原始说明：命令服务：V4 唯一写入入口（PRD FR-01/FR-03/FR-07、§5.3、§7.2）。

职责边界：
* 校验权限、phase、``expected_session_version``、``request_id`` 与输入哈希后，
  在**同一事务**内完成「用户消息 + 序号 + Run 占位 + 会话版本」；
* 维护 IdempotencyRecord（owner + request_id 唯一，同键不同输入 → 409）；
* 同步命令（不调用模型的纯状态变更）在同一事务内直接完成并返回 ``succeeded`` 回执；
* ``apply_outcome`` 是 Worker 唯一的提交入口：结果 + 产品状态 + 消息 + 事件 +
  Run 终结 + 会话版本必须一次提交（PRD §5.3「同事务」不变量）；
* 控制意图（end_audit / cancel_audit）先落库再执行，取消优先于未完成的结束。

本模块是**纯同步**的（不 await、不读网络）；模型调用只发生在 workflows/runner。
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import OperationalError

from domain import contracts as C
from domain import state_machine as SM
from domain.contracts import (
    Action,
    Assessment,
    AuditStatus,
    BriefField,
    BriefFieldStatus,
    BriefStatus,
    CommandRequest,
    ControlReceipt,
    ControlStatus,
    DecisionStatus,
    EndReason,
    EventType,
    MessageStage,
    MessageStatus,
    ProductBrief,
    ProductState,
    RoleCode,
    RunEvent,
    RunReceipt,
    RunStatus,
    RunView,
    SenderKind,
    SessionPhase,
    SessionView,
    StartAuditRecovery,
    StepStatus,
    canonical_json,
    input_hash,
    new_id,
    parse_command,
    utc_now_iso,
)
from core.config import settings
from domain.errors import AppError, ErrorCode
from repositories import audit_repo, loop_repo, run_repo, session_repo
from services import quota_service
from repositories.database import (
    AuditRow,
    ControlIntentRow,
    IdempotencyRow,
    RunRow,
    SessionRow,
)

logger = logging.getLogger(__name__)


@dataclass
class OutgoingMessage:
    """workflow 产出的、待提交的会话消息。"""

    content: str
    sender_kind: SenderKind = SenderKind.agent
    role_code: RoleCode | None = None
    stage: MessageStage = MessageStage.clarify
    status: MessageStatus = MessageStatus.completed
    audit_id: str | None = None
    message_id: str | None = None


@dataclass
class RunOutcome:
    """一次 Run 的最终结果；由 ``apply_outcome`` 原子提交。"""

    status: RunStatus
    product_state: ProductState | None = None
    messages: list[OutgoingMessage] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    result_product_version: int | None = None
    error_code: str | None = None
    error_message: str | None = None
    warnings: list[str] = field(default_factory=list)
    usage: dict[str, Any] | None = None
    session_phase: SessionPhase | None = None
    brief_status: BriefStatus | None = None
    session_version_bump: bool = True
    #: 额外写入钩子（审计问题/评估等），在同一个事务内执行。
    apply: Callable[[Any], None] | None = None
    #: 成功结果后自动排入的后续任务（如 brainstorm → synthesis），同事务建子 Run。
    follow_up: C.TaskKind | None = None


# --------------------------------------------------------------------------- #
# 小工具
# --------------------------------------------------------------------------- #


def default_budget(*, output_tokens: int | None = None) -> dict[str, Any]:
    """FR-08 默认预算；可由 Run.budget_json 覆盖（只收紧不放宽）。

    环境变量 ``LLM_BUDGET_PROFILE`` 选择档位（standard/lean/frugal），档位只降低上限；
    实际生效值写进 ``Run.budget_json``，所以重放/迁移后预算口径不变。
    """

    base: dict[str, Any] = {
        "max_run_input_tokens": C.MAX_RUN_INPUT_TOKENS,
        "max_run_output_tokens": C.MAX_RUN_OUTPUT_TOKENS,
        "max_upstream_calls": C.MAX_UPSTREAM_CALLS_PER_RUN,
        "max_context_input_tokens": C.MAX_CONTEXT_INPUT_TOKENS,
        "max_output_tokens": output_tokens or C.MAX_OUTPUT_TOKENS,
        "max_step_output_tokens": output_tokens or C.MAX_OUTPUT_TOKENS,
    }
    profile = (getattr(settings, "llm_budget_profile", None) or C.BUDGET_PROFILE_STANDARD).strip().lower()
    limits = C.budget_profile_limits(profile)
    if limits:
        for key, cap in limits.items():
            if key == "max_synthesis_output_tokens":
                # 综合/报告专用上限，不改写默认的 max_output_tokens
                base.setdefault("max_synthesis_output_tokens", C.MAX_SYNTHESIS_OUTPUT_TOKENS)
                base["max_synthesis_output_tokens"] = min(int(base["max_synthesis_output_tokens"]), int(cap))
                continue
            if key in base:
                base[key] = min(int(base[key]), int(cap))
            else:
                base[key] = int(cap)
    return base


def _events_url(run_id: str) -> str:
    return f"/api/v2/runs/{run_id}/events"


def _session_view(session: SessionRow, message_count: int = 0) -> SessionView:
    return SessionView(
        id=session.id,
        owner_email=session.owner_email,
        phase=SessionPhase(session.phase),
        session_version=session.session_version,
        current_product_version=session.current_product_version,
        current_audit_id=session.current_audit_id,
        active_run_id=session.active_run_id,
        problem_statement=session.problem_statement or "",
        brief_status=BriefStatus(session.brief_status),
        created_at=session.created_at,
        updated_at=session.updated_at,
        deleted_at=session.deleted_at,
        message_count=message_count,
    )


def _count_messages(db, session_id: str) -> int:
    from repositories.database import MessageRow

    return int(
        db.execute(
            select(func.count())
            .select_from(MessageRow)
            .where(MessageRow.session_id == session_id)
        ).scalar_one()
    )


def session_to_view(db, session: SessionRow) -> SessionView:
    """查询层复用的会话视图（message_count 为消息总数、当前闭环 id）。"""

    view = _session_view(session, _count_messages(db, session.id))
    loop = loop_repo.latest_loop_for_session(db, session.id)
    if loop is not None:
        view.current_loop_id = loop.id
    return view


def run_to_view(run: RunRow) -> RunView:
    return RunView(
        id=run.id,
        session_id=run.session_id,
        action=Action(run.action),
        status=RunStatus(run.status),
        request_id=run.request_id,
        base_session_version=run.base_session_version or 0,
        base_product_version=run.base_product_version or 1,
        result_product_version=run.result_product_version,
        lease_owner=run.lease_owner,
        lease_epoch=run.lease_epoch or 0,
        lease_expires_at=run.lease_expires_at,
        parent_run_id=run.parent_run_id,
        audit_id=run.audit_id,
        error_code=run.error_code,
        error_message=run.error_message,
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        deadline_at=run.deadline_at,
    )


def _receipt(
    run: RunRow,
    session: SessionRow,
    *,
    reused: bool = False,
    loop_id: str | None = None,
) -> RunReceipt:
    return RunReceipt(
        run_id=run.id,
        session_id=run.session_id,
        action=Action(run.action),
        status=RunStatus(run.status),
        session_version=session.session_version,
        base_product_version=run.base_product_version or 1,
        events_url=_events_url(run.id),
        reused=reused,
        audit_id=run.audit_id,
        loop_id=loop_id if loop_id is not None else getattr(run, "loop_id", None),
    )


def _control_receipt(
    control: ControlIntentRow, session: SessionRow, *, reused: bool = False
) -> ControlReceipt:
    return ControlReceipt(
        control_id=control.id,
        audit_id=control.audit_id,
        status=ControlStatus(control.status),
        session_version=session.session_version,
        related_run_id=control.related_run_id,
        reused=reused,
        action=Action(control.action),
    )


def _require_session(db, session_id: str, owner_email: str) -> SessionRow:
    return session_repo.require_session(db, session_id, owner_email=owner_email)


def _rate_limit_ok(db, owner_email: str, *, now_epoch: int) -> bool:
    """每用户每分钟命令数（FR-08）。auth_repo 未就绪时放行并记 warning。"""

    try:
        from repositories import auth_repo as _auth_repo
    except Exception:  # noqa: BLE001 - 并行开发期兜底：旧回执不完整时仍能返回
        logger.warning("auth_repo 不可用，跳过命令限流")
        return True
    return _auth_repo.hit_rate_limit(
        db,
        scope="commands",
        key=owner_email,
        limit=C.COMMANDS_PER_MINUTE,
        window_seconds=60,
        now_epoch=now_epoch,
    )


def _ensure_expected_version(session: SessionRow, expected: int | None) -> None:
    if expected is None:
        return
    if expected != session.session_version:
        raise AppError(
            ErrorCode.VERSION_CONFLICT,
            "会话版本已变化，请刷新后重试",
            details={
                "expected_session_version": expected,
                "current_session_version": session.session_version,
            },
        )


def _ensure_no_active_run(db, session: SessionRow) -> None:
    active = run_repo.active_run_for_session(db, session.id)
    if active is not None:
        raise AppError(
            ErrorCode.SESSION_BUSY,
            "当前会话有正在执行的任务，请稍后再试",
            details={"active_run_id": active.id},
        )


def _active_run_token(request_id: str) -> str:
    """会话行占位值：提交期间先占住 ``sessions.active_run_id``，提交成功后换成真实 Run ID。"""

    return f"pending:{request_id}"


def _reserve_active_run_slot(
    db, session: SessionRow, *, request_id: str, now_iso: str
) -> str:
    """原子占位：保证「单会话至多一个活动 Run」（09-server P1）。

    ``_ensure_no_active_run`` 是「检查后建行」，两个并发提交可以在都通过检查后各
    建一个 Run。这里改成在同一事务内对 ``sessions`` 行做**条件 UPDATE**：

    * ``WHERE id=:sid AND (active_run_id IS NULL OR active_run_id=:token)``
    * 只有命中一行（rowcount==1）才算拿到 slot；占位值先写成
      ``pending:<request_id>``，随后由 ``_submit_*`` 里的 ``touch_session`` 覆盖成
      真实 Run ID（同一事务提交）；
    * 冲突（rowcount==0）时读取当前 ``active_run_id`` 并抛 ``SESSION_BUSY``，
      API 契约与错误码保持不变（409 + 现有回执里的 ``active_run_id``）。

    提交失败/异常回滚时占位值随事务一起消失，不会留下假的「活动 Run」。
    """

    token = _active_run_token(request_id)
    result = db.execute(
        update(SessionRow)
        .where(
            SessionRow.id == session.id,
            or_(
                SessionRow.active_run_id.is_(None),
                SessionRow.active_run_id == token,
            ),
        )
        .values(active_run_id=token, updated_at=now_iso)
    )
    if int(result.rowcount or 0) == 1:
        # 同步身份映射里的值，避免后续代码读到旧的 None 再走“检查”逻辑。
        session.active_run_id = token
        return token
    current_id = db.execute(
        select(SessionRow.active_run_id).where(SessionRow.id == session.id)
    ).scalar_one_or_none()
    raise AppError(
        ErrorCode.SESSION_BUSY,
        "当前会话有正在执行的任务，请稍后再试",
        details={"active_run_id": current_id},
    )


def _ensure_queue_budget(db, owner_email: str) -> None:
    queued = run_repo.count_queued_runs(db, owner_email=owner_email)
    if queued >= C.MAX_QUEUED_RUNS_PER_USER:
        raise AppError(
            ErrorCode.QUEUE_LIMIT_EXCEEDED,
            "排队任务过多，请等待现有任务完成",
            details={"queued": queued, "limit": C.MAX_QUEUED_RUNS_PER_USER},
        )


# --------------------------------------------------------------------------- #
# 幂等
# --------------------------------------------------------------------------- #


def _receipt_from_run(db, record: IdempotencyRow, parsed: C.ParsedCommand) -> RunReceipt | None:
    """兜底：幂等体解析失败时，直接从 Run 行重建回执（AC-06 只要求同一 Run）。"""

    if not record.related_run_id:
        return None
    run = run_repo.get_run(db, record.related_run_id)
    if run is None:
        return None
    session = session_repo.get_session(db, run.session_id, include_deleted=True)
    if session is None:  # pragma: no cover - 会话被硬删
        return None
    return _receipt(run, session, reused=True)


def _replay_record(
    db, record: IdempotencyRow, parsed: C.ParsedCommand
) -> RunReceipt | ControlReceipt | StartAuditRecovery | None:
    """把已提交的幂等记录还原成回执（``reused=True``）。"""

    if record.action != parsed.action.value or record.input_hash != parsed.input_hash:
        raise AppError(
            ErrorCode.IDEMPOTENCY_KEY_REUSED,
            "同一 request_id 已用于不同请求",
            details={
                "request_id": parsed.request_id,
                "original_action": record.action,
                "requested_action": parsed.action.value,
            },
        )
    try:
        stored = json.loads(record.response_json or "{}")
    except ValueError:  # pragma: no cover - 数据损坏
        stored = {}
    kind = stored.get("kind")
    body = stored.get("body") or {}
    try:
        if kind == "control":
            receipt = ControlReceipt.model_validate(body)
            return receipt.model_copy(update={"reused": True})
        if kind == "recovery":
            recovery = StartAuditRecovery.model_validate(body)
            return recovery.model_copy(update={"reused": True})
        receipt = RunReceipt.model_validate(body)
        return receipt.model_copy(update={"reused": True})
    except Exception:  # noqa: BLE001 - 历史版本回执字段兼容
        logger.warning(
            "幂等记录无法还原（request_id=%s），尝试用 Run 行重建", parsed.request_id, exc_info=True
        )
        return _receipt_from_run(db, record, parsed)


def _lookup_idempotent(db, owner_email: str, parsed: C.ParsedCommand) -> RunReceipt | ControlReceipt | StartAuditRecovery | None:
    record = run_repo.get_idempotency(db, owner_email, parsed.request_id)
    if record is None:
        return None
    return _replay_record(db, record, parsed)


def _claim_idempotency_with_retry(
    db, owner_email: str, parsed: C.ParsedCommand, now_iso: str, *, attempts: int = 3
) -> bool:
    """占位幂等键；遇到 SQLite 写锁竞争时短暂重试（不吞其它错误）。"""

    last_exc: Exception | None = None
    for attempt in range(attempts):
        try:
            return run_repo.claim_idempotency(
                db,
                owner_email=owner_email,
                request_id=parsed.request_id,
                action=parsed.action.value,
                resource_scope=parsed.resource_scope,
                input_hash=parsed.input_hash,
                now_iso=now_iso,
            )
        except OperationalError as exc:  # pragma: no cover - 依赖真实并发时序
            last_exc = exc
            text = str(exc).lower()
            if "locked" not in text and "busy" not in text:
                raise
            db.rollback()
            time.sleep(0.03 * (attempt + 1))
    raise AppError(
        ErrorCode.INTERNAL,
        "数据库繁忙，请稍后重试",
        http_status=503,
        retryable=True,
    ) from last_exc


def _await_idempotent(
    db, owner_email: str, parsed: C.ParsedCommand, *, timeout_seconds: float = 5.0
) -> RunReceipt | ControlReceipt | StartAuditRecovery | None:
    """等待另一进程把同一 request_id 的回执提交出来（AC-06 并发同键）。"""

    deadline = time.monotonic() + timeout_seconds
    while True:
        db.rollback()  # 每轮都换新快照，才能看到对手新提交的行
        record = run_repo.get_idempotency(db, owner_email, parsed.request_id)
        if record is not None and record.response_json:
            replayed = _replay_record(db, record, parsed)
            if replayed is not None:
                return replayed
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.02)


def _store_idempotent(
    db,
    owner_email: str,
    parsed: C.ParsedCommand,
    *,
    kind: str,
    body: dict[str, Any],
    http_status: int,
    related_run_id: str | None,
    related_control_id: str | None,
    now_iso: str,
) -> None:
    run_repo.complete_idempotency(
        db,
        owner_email=owner_email,
        request_id=parsed.request_id,
        response_status=http_status,
        response={"kind": kind, "body": body},
        related_run_id=related_run_id,
        related_control_id=related_control_id,
    )

def _set_run_fields(db, run: RunRow, **values: Any) -> None:
    """直接更新 runs 行（命令服务内部使用；仓储层 release_run 需要租约）。"""

    from sqlalchemy import update as sa_update

    if values:
        db.execute(sa_update(RunRow).where(RunRow.id == run.id).values(**values))
    db.refresh(run)


def _loop_budget(loop, *, decision_note: str = "") -> dict[str, Any]:
    """把闭环参数写进 Run 预算，Worker 重放时无需进程内状态即可恢复。"""

    budget = default_budget()
    budget.update(
        {
            "loop_id": loop.id,
            "loop_round": int(loop.current_round or 1),
            "loop_scope": loop.scope,
            "loop_max_rounds": int(loop.max_rounds or C.LOOP_ROUNDS_DEFAULT),
            "loop_target_score": int(loop.target_score or C.LOOP_TARGET_SCORE_DEFAULT),
            "loop_focus": loop.focus or "",
            "loop_decision_note": (decision_note or "").strip(),
            "loop_stage_output_tokens": C.LOOP_STAGE_OUTPUT_TOKENS,
            "loop_final_output_tokens": C.LOOP_FINAL_OUTPUT_TOKENS,
        }
    )
    return budget


def _loop_event(loop, *, status=None, loop_version=None) -> dict[str, Any]:
    """闭环状态事件。

    ``status`` / ``loop_version`` 允许覆盖：决策类命令在 ``apply`` 钩子里才真正
    ``close_loop``（会再 +1 版本），而事件在 apply 之前写库；若不做覆盖，客户端
    会收到「awaiting_decision + 旧版本」的事件并被自身版本守卫丢弃（P2）。
    """
    return {
        "type": EventType.loop_updated,
        "payload": C.LoopUpdatedPayload(
            loop_id=loop.id,
            status=C.LoopStatus(status if status is not None else loop.status),
            current_round=int(loop.current_round or 1),
            loop_version=int(
                loop_version if loop_version is not None else (loop.loop_version or 1)
            ),
        ).model_dump(mode="json"),
    }
