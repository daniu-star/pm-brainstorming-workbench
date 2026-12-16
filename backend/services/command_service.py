"""命令服务：V4 唯一写入入口（PRD FR-01/FR-03/FR-07、§5.3、§7.2）。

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

from sqlalchemy import func, select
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

#: 不调用模型、可在命令事务内直接完成的动作（PRD FR-01 / 团队约定）。
SYNC_ACTIONS: frozenset[Action] = frozenset(
    {
        Action.confirm_brief,
        Action.skip_clarification,
        Action.revise_brief,
        Action.add_evidence,
        Action.confirm_decision,
        Action.correct_audit_assessment,
    }
)

#: 需要 Worker 执行的异步动作。
ASYNC_ACTIONS: frozenset[Action] = frozenset(
    {
        Action.clarify,
        Action.brainstorm,
        Action.start_audit,
        Action.answer_audit,
        Action.rebuild_legacy,
        Action.start_loop,
        Action.loop_decision,
    }
)

#: run action → TaskKind 映射（Worker 的 dispatch 依据）。
ACTION_TASK_KIND: dict[Action, C.TaskKind] = {
    Action.clarify: C.TaskKind.clarify,
    Action.brainstorm: C.TaskKind.brainstorm,
    Action.start_audit: C.TaskKind.audit_open,
    Action.answer_audit: C.TaskKind.audit_answer,
    Action.rebuild_legacy: C.TaskKind.rebuild_legacy,
    Action.end_audit: C.TaskKind.audit_report,
    Action.cancel_audit: C.TaskKind.audit_report,
    Action.start_loop: C.TaskKind.loop_round,
    Action.loop_decision: C.TaskKind.loop_round,
}


# --------------------------------------------------------------------------- #
# runner 与本模块之间的结果契约（团队接口见 docs/v4-m1-interfaces.md §4.1）
# --------------------------------------------------------------------------- #


# ---- 拆分后再导出：保持 ``services.command_service`` 的既有名字 ---- #
from services.command_support import (  # noqa: F401
    OutgoingMessage,
    RunOutcome,
    _await_idempotent,
    _claim_idempotency_with_retry,
    _control_receipt,
    _count_messages,
    _ensure_expected_version,
    _ensure_no_active_run,
    _ensure_queue_budget,
    _events_url,
    _lookup_idempotent,
    _rate_limit_ok,
    _receipt,
    _receipt_from_run,
    _replay_record,
    _require_session,
    _reserve_active_run_slot,
    _session_view,
    _store_idempotent,
    default_budget,
    _set_run_fields,
    _loop_budget,
    _loop_event,
    run_to_view,
    session_to_view,
)



# --------------------------------------------------------------------------- #
# 命令入口
# --------------------------------------------------------------------------- #


def submit_command(
    db,
    *,
    owner_email: str,
    session_id: str,
    command: CommandRequest,
    now_iso: str | None = None,
    now_epoch: int | None = None,
    _attempt: int = 0,
) -> RunReceipt | ControlReceipt | StartAuditRecovery:
    """接收一条命令（PRD §7.2 POST /commands）。

    成功时返回回执；所有校验失败均抛 ``AppError``（API 层统一转错误体）。
    """

    now_iso = now_iso or utc_now_iso()
    now_epoch = int(now_epoch if now_epoch is not None else time.time())

    resource_scope = f"session:{session_id}"
    try:
        parsed = parse_command(
            command.action,
            command.request_id,
            command.payload,
            command.expected_session_version,
            resource_scope,
        )
    except AppError:
        raise
    except ValueError as exc:  # pydantic 校验失败
        raise AppError(
            ErrorCode.INVALID_REQUEST,
            f"命令参数不合法：{exc}",
            details={"action": command.action.value},
        ) from exc

    # ① 原子占位幂等键：必须先于任何 Run 建行，否则同键并发会各建一个 Run（AC-06）。
    if not _claim_idempotency_with_retry(db, owner_email, parsed, now_iso):
        db.rollback()  # 丢弃本连接快照，才能读到对手已提交的回执
        replayed = _await_idempotent(db, owner_email, parsed)
        if replayed is not None:
            return replayed
        if _attempt < 2:  # 对手回滚/崩溃 → 键已释放，重新竞争一次
            return submit_command(
                db,
                owner_email=owner_email,
                session_id=session_id,
                command=command,
                now_iso=now_iso,
                now_epoch=now_epoch,
                _attempt=_attempt + 1,
            )
        raise AppError(
            ErrorCode.IDEMPOTENCY_KEY_REUSED,
            "同一 request_id 正在处理中，请稍后重试",
            http_status=409,
            retryable=True,
        )

    session = _require_session(db, session_id, owner_email)
    if session.deleted_at:
        raise AppError(ErrorCode.NOT_FOUND, "会话不存在")
    if session.owner_email != owner_email:
        raise AppError(ErrorCode.FORBIDDEN, "无权访问该会话")

    if str(command.action) not in {a.value for a in Action}:
        raise AppError(ErrorCode.UNKNOWN_ACTION, f"未知命令：{command.action}")

    _ensure_expected_version(session, command.expected_session_version)

    if not _rate_limit_ok(db, owner_email, now_epoch=now_epoch):
        raise AppError(ErrorCode.RATE_LIMITED, "操作过于频繁，请稍后再试", http_status=429)

    # 账户级配额：防止单个账号反复提交模型任务把额度烧穿；
    # 改稿/登记证据/取消等同步命令不受限（照常可做），避免额度耗尽后连收尾都做不到。
    quota_service.ensure_within_quota(
        db, owner_email=owner_email, action=command.action.value, now_epoch=now_epoch
    )

    if command.action in C.CONTROL_ACTIONS:
        control, audit = _submit_control(
            db,
            session=session,
            parsed=parsed,
            owner_email=owner_email,
            now_iso=now_iso,
            now_epoch=now_epoch,
        )
        receipt = _control_receipt(control, session)
        _store_idempotent(
            db,
            owner_email,
            parsed,
            kind="control",
            body=receipt.model_dump(mode="json"),
            http_status=202,
            related_run_id=control.related_run_id,
            related_control_id=control.id,
            now_iso=now_iso,
        )
        return receipt

    if command.action is Action.start_audit:
        recovery = _maybe_audit_recovery(db, session)
        if recovery is not None and recovery.status is AuditStatus.failed:
            # closing 阶段报告生成失败的恢复：直接返回待完成报告回执（200）。
            # 必须放在 phase 校验之前——此时会话 phase 仍是 auditing，
            # 否则会被 AUDIT_ACTIVE 拦掉，或落到新建审计、重置开场。
            return _recovery_receipt(
                db,
                owner_email=owner_email,
                parsed=parsed,
                recovery=recovery,
                now_iso=now_iso,
            )

    SM.validate_action_for_phase(command.action, SessionPhase(session.phase))

    if command.action is Action.start_audit:
        recovery = _maybe_audit_recovery(db, session)
        if recovery is not None:
            return _recovery_receipt(
                db,
                owner_email=owner_email,
                parsed=parsed,
                recovery=recovery,
                now_iso=now_iso,
            )

    _ensure_no_active_run(db, session)
    _ensure_queue_budget(db, owner_email)
    # Round155（09-server P1）：检查与建行之间用会话行条件 UPDATE 原子占位，
    # 两个并发提交只有一个能命中，另一个返回 SESSION_BUSY（同一事务内生效）。
    _reserve_active_run_slot(db, session, request_id=parsed.request_id, now_iso=now_iso)

    if command.action is Action.start_loop:
        receipt = _submit_loop_start(
            db,
            session=session,
            parsed=parsed,
            owner_email=owner_email,
            now_iso=now_iso,
            now_epoch=now_epoch,
        )
    elif command.action is Action.loop_decision:
        receipt = _submit_loop_decision(
            db,
            session=session,
            parsed=parsed,
            owner_email=owner_email,
            now_iso=now_iso,
            now_epoch=now_epoch,
        )
    elif command.action in SYNC_ACTIONS:
        receipt = _submit_sync(
            db,
            session=session,
            parsed=parsed,
            owner_email=owner_email,
            now_iso=now_iso,
            now_epoch=now_epoch,
        )
    else:
        receipt = _submit_async(
            db,
            session=session,
            parsed=parsed,
            owner_email=owner_email,
            now_iso=now_iso,
            now_epoch=now_epoch,
        )

    _store_idempotent(
        db,
        owner_email,
        parsed,
        kind="run",
        body=receipt.model_dump(mode="json"),
        http_status=202,
        related_run_id=receipt.run_id,
        related_control_id=None,
        now_iso=now_iso,
    )
    return receipt


# --------------------------------------------------------------------------- #
# 会话创建：首个 clarify Run（FR-02，与首条用户消息同一事务）
# --------------------------------------------------------------------------- #


def start_initial_run(
    db,
    *,
    session: SessionRow,
    owner_email: str,
    now_iso: str,
    now_epoch: int | None = None,
) -> RunRow:
    """为新建会话排入首个 clarify Run，占住 ``active_run_id``。

    放在服务层而不是 API 层，保证「会话 + 首条 user 消息 + 首个 Run」一次事务
    提交；会话版本保持创建值（该 Run 属于创建动作本身），由 Worker 提交结果时
    正常推进版本。
    """

    now_epoch = int(now_epoch if now_epoch is not None else time.time())
    # 新建会话会立即排入一个 clarify Run（要调模型），所以同样受账户配额约束；
    # 超额时抛 429，外层事务回滚，会话不会被创建。
    quota_service.ensure_within_quota(
        db, owner_email=owner_email, action=Action.clarify.value, now_epoch=now_epoch
    )
    content = (session.problem_statement or "").strip()
    scope = f"session:{session.id}"
    run = run_repo.create_run(
        db,
        session_id=session.id,
        owner_email=owner_email,
        request_id=C.new_request_id(),
        action=Action.clarify.value,
        input_hash=input_hash(Action.clarify.value, scope, {"content": content}, None),
        base_session_version=session.session_version,
        base_product_version=session.current_product_version,
        budget=default_budget(),
        now_iso=now_iso,
        deadline_at=now_epoch + C.RUN_TIMEOUT_SECONDS,
        queue_deadline_at=now_epoch + C.QUEUE_WAIT_LIMIT_SECONDS,
        run_id=new_id(),
    )
    session_repo.touch_session(db, session, now_iso=now_iso, active_run_id=run.id)
    logger.info("会话创建已排入首个 clarify Run：session=%s run=%s", session.id, run.id)
    return run


def _recovery_receipt(
    db,
    *,
    owner_email: str,
    parsed: C.ParsedCommand,
    recovery: StartAuditRecovery,
    now_iso: str,
) -> StartAuditRecovery:
    """幂等记录 start_audit 的恢复回执（200，不新建审计/Run）。"""

    _store_idempotent(
        db,
        owner_email,
        parsed,
        kind="recovery",
        body=recovery.model_dump(mode="json"),
        http_status=200,
        related_run_id=recovery.current_run_id,
        related_control_id=None,
        now_iso=now_iso,
    )
    return recovery


def _maybe_audit_recovery(db, session: SessionRow) -> StartAuditRecovery | None:
    """已存在未完成审计时，返回当前审计与活动 Run，不新建（PRD FR-07）。

    除 created/opening/active/closing 外，closing 阶段报告生成失败
    （``status=failed`` + ``end_reason`` 为错误码）的审计同样属于「待恢复」：
    再次 start_audit 应返回待完成报告回执，而不是重置开场。
    """

    audit = audit_repo.open_audit_for_session(db, session.id)
    if audit is None:
        audit = audit_repo.report_retryable_audit_for_session(db, session.id)
    if audit is None:
        return None
    active = run_repo.active_run_for_session(db, session.id)
    latest = db.execute(
        select(RunRow)
        .where(RunRow.session_id == session.id, RunRow.audit_id == audit.id)
        .order_by(RunRow.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    return StartAuditRecovery(
        audit_id=audit.id,
        status=AuditStatus(audit.status),
        current_run_id=active.id if active else None,
        latest_run_id=latest.id if latest is not None else None,
        session_version=session.session_version,
    )


# --------------------------------------------------------------------------- #
# 同步命令与结果提交（已拆分：实现见 command_sync / command_outcome）
# --------------------------------------------------------------------------- #


# ---- 拆分后再导出（历史导入路径不变） ---- #
from services.command_sync import (  # noqa: F401
    _apply_assessment_correction,
    _apply_confirm_brief,
    _apply_confirm_decision,
    _apply_revise_brief,
    _apply_skip_clarification,
    _bump_state,
    _submit_sync,
)
from services.command_outcome import (  # noqa: F401
    _commit_outcome,
    _enqueue_follow_up,
    _set_run_fields,
    _walk_run_status,
    apply_outcome,
)


# --------------------------------------------------------------------------- #
# 取消与重试（PRD FR-03 / §7.2）
# --------------------------------------------------------------------------- #


# ---- 拆分后再导出（历史导入路径不变） ---- #
from services.control_intents import (  # noqa: F401
    _submit_control,
    cancel_audit_event,
    _request_cancel,
    _create_closing_run,
    reconcile_control_intents,
)
from services.command_cancel import (  # noqa: F401
    _settle_loop_for_run,
    _abort_loop_for_run,
    settle_loop_for_run_failure,
    cancel_run,
    retry_run,
)
from services.loop_commands import (  # noqa: F401
    _loop_budget,
    _loop_event,
    _start_loop_round_run,
    _submit_loop_start,
    _confirm_loop_decisions,
    _submit_loop_decision,
    _submit_async,
)
