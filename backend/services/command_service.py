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
# 异步命令：建 Run 占位
# --------------------------------------------------------------------------- #


# --------------------------------------------------------------------------- #
# Loop Studio 命令（start_loop / loop_decision）与一轮闭环的 Run 排期
# --------------------------------------------------------------------------- #
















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
# 同步命令：同一事务内完成并提交 succeeded
# --------------------------------------------------------------------------- #


def _submit_sync(
    db,
    *,
    session: SessionRow,
    parsed: C.ParsedCommand,
    owner_email: str,
    now_iso: str,
    now_epoch: int,
) -> RunReceipt:
    state = session_repo.get_product_state(db, session.id)
    action = parsed.action
    events: list[dict[str, Any]] = []
    messages: list[list[Any]] = []  # (content, stage, sender_kind, role_code)
    new_state: ProductState | None = None
    session_phase: SessionPhase | None = None
    brief_status: BriefStatus | None = None
    apply_hook: Callable[[Any], None] | None = None

    if action is Action.confirm_brief:
        new_state, session_phase, brief_status = _apply_confirm_brief(
            db, session, state, parsed, now_iso=now_iso
        )
        messages.append(["产品定义已确认，进入共创阶段。", MessageStage.system, SenderKind.system, None])

    elif action is Action.skip_clarification:
        new_state, session_phase, brief_status = _apply_skip_clarification(db, state, now_iso=now_iso)
        messages.append(
            ["已跳过澄清，进入共创阶段（产品定义待后续补充）。", MessageStage.system, SenderKind.system, None]
        )

    elif action is Action.revise_brief:
        previous_phase = SessionPhase(session.phase)
        new_state, session_phase, brief_status = _apply_revise_brief(
            db, session, state, parsed, now_iso=now_iso
        )
        # 已确认简报在非 clarifying 阶段没有 confirm_brief 入口：修订必填字段后
        # 保持 confirmed，系统消息不能再要求「请确认后继续」（PRD-02 死路）。
        if brief_status is BriefStatus.confirmed:
            revise_text = "产品定义已更新（保持已确认状态，无需再次确认）。"
        elif brief_status is BriefStatus.skipped:
            revise_text = "产品定义已更新（简报仍为已跳过确认状态）。"
        else:
            revise_text = "产品定义已更新，请确认后继续。"
        messages.append([revise_text, MessageStage.system, SenderKind.system, None])
        if session_phase is not None and session_phase is not previous_phase:
            # UX-D2：审计完成后修订简报会把阶段回退到共创，必须让用户看见，
            # 否则前端只看到阶段突变却没有任何解释。
            messages.append(
                [
                    "产品定义已更新。审计结果已过期：会话阶段已从「审计完成」回退到「共创」，"
                    "需要重新发起六维审计。",
                    MessageStage.system,
                    SenderKind.system,
                    None,
                ]
            )

    elif action is Action.add_evidence:
        evidence = session_repo.add_evidence(
            db,
            session,
            kind=parsed.payload["kind"],
            title=parsed.payload.get("title") or "",
            excerpt=parsed.payload["excerpt"],
            source_uri=parsed.payload.get("source_uri"),
            source_date=parsed.payload.get("source_date"),
            limitations=parsed.payload.get("limitations"),
            created_by=owner_email,
            now_iso=now_iso,
        )
        messages.append(
            [f"已登记证据：{evidence.title or evidence.kind}", MessageStage.system, SenderKind.system, None]
        )

    elif action is Action.confirm_decision:
        new_state = _apply_confirm_decision(
            db, session, state, parsed, owner_email=owner_email, now_iso=now_iso
        )
        messages.append(["决策已确认。", MessageStage.system, SenderKind.system, None])

    elif action is Action.correct_audit_assessment:
        apply_hook = _apply_assessment_correction(
            db, session, parsed, owner_email=owner_email, now_iso=now_iso
        )
        messages.append(["审计评估已人工修正。", MessageStage.audit, SenderKind.system, None])

    else:  # pragma: no cover - SYNC_ACTIONS 与分支必须同步
        raise AppError(ErrorCode.UNKNOWN_ACTION, f"未实现的同步命令：{action.value}")

    run = run_repo.create_run(
        db,
        session_id=session.id,
        owner_email=owner_email,
        request_id=parsed.request_id,
        action=action.value,
        input_hash=parsed.input_hash,
        base_session_version=session.session_version,
        base_product_version=state.version,
        budget=default_budget(),
        now_iso=now_iso,
        deadline_at=now_epoch + C.RUN_TIMEOUT_SECONDS,
        queue_deadline_at=now_epoch + C.QUEUE_WAIT_LIMIT_SECONDS,
        run_id=new_id(),
    )
    session_repo.touch_session(db, session, now_iso=now_iso, active_run_id=run.id)

    outgoing: list[OutgoingMessage] = []
    for content, stage, sender_kind, role_code in messages:
        outgoing.append(
            OutgoingMessage(
                content=str(content),
                sender_kind=sender_kind,
                role_code=role_code,
                stage=stage,
            )
        )

    if new_state is not None:
        events.append(
            {
                "type": EventType.product_state_updated,
                "payload": {
                    "product_version": new_state.version,
                    "session_version": session.session_version + 1,
                },
            }
        )

    outcome = RunOutcome(
        status=RunStatus.succeeded,
        product_state=new_state,
        messages=outgoing,
        events=events,
        session_phase=session_phase,
        brief_status=brief_status,
        apply=apply_hook,
    )
    _commit_outcome(
        db,
        run=run,
        session=session,
        outcome=outcome,
        now_iso=now_iso,
        lease_required=False,
    )
    return _receipt(run, session)


def _apply_confirm_brief(
    db, session: SessionRow, state: ProductState, parsed: C.ParsedCommand, *, now_iso: str
) -> tuple[ProductState, SessionPhase, BriefStatus]:
    expected = parsed.payload["expected_product_version"]
    if expected != state.version:
        raise AppError(
            ErrorCode.VERSION_CONFLICT,
            "产品状态版本已变化，请刷新后重试",
            details={"expected_product_version": expected, "current_product_version": state.version},
        )
    brief: ProductBrief = state.brief.model_copy(deep=True)
    missing = brief.required_missing()
    if missing:
        raise AppError(
            ErrorCode.INVALID_REQUEST,
            "仍有关键字段未确认，无法确认产品定义",
            details={"missing_fields": missing},
        )
    overrides: dict[str, str] = parsed.payload.get("fields") or {}
    for name, value in overrides.items():
        if name not in C.BRIEF_FIELDS:  # pragma: no cover - pydantic 已限制 dict 键
            continue
        field_obj = getattr(brief, name)
        setattr(
            brief,
            name,
            field_obj.model_copy(update={"value": value, "status": BriefFieldStatus.confirmed}),
        )
    for name in C.BRIEF_FIELDS:
        field_obj = getattr(brief, name)
        if field_obj.status != BriefFieldStatus.unknown:
            setattr(brief, name, field_obj.model_copy(update={"status": BriefFieldStatus.confirmed}))
    # 复检必须基于应用 overrides 之后的值：编辑态允许把必填字段清空，
    # 若不在此兜底，空值会被标成 confirmed 并落到产品状态里（AUD-02）。
    missing = brief.required_missing()
    if missing:
        raise AppError(
            ErrorCode.INVALID_REQUEST,
            "仍有关键字段未确认，无法确认产品定义",
            details={"missing_fields": missing},
        )
    brief = brief.model_copy(update={"status": BriefStatus.confirmed, "skipped": False})
    new_state = _bump_state(state, brief=brief)
    session_repo.touch_session(db, session, now_iso=now_iso, brief_status=BriefStatus.confirmed)
    return new_state, SM.phase_after_confirm(), BriefStatus.confirmed


def _apply_skip_clarification(
    db, state: ProductState, *, now_iso: str
) -> tuple[ProductState, SessionPhase, BriefStatus]:
    brief = state.brief.model_copy(update={"status": BriefStatus.skipped, "skipped": True})
    new_state = _bump_state(state, brief=brief)
    return new_state, SM.phase_after_skip(), BriefStatus.skipped


def _apply_revise_brief(
    db, session: SessionRow, state: ProductState, parsed: C.ParsedCommand, *, now_iso: str
) -> tuple[ProductState, SessionPhase | None, BriefStatus]:
    expected = parsed.payload["expected_product_version"]
    if expected != state.version:
        raise AppError(
            ErrorCode.VERSION_CONFLICT,
            "产品状态版本已变化，请刷新后重试",
            details={"expected_product_version": expected, "current_product_version": state.version},
        )
    brief: ProductBrief = state.brief.model_copy(deep=True)
    updates: dict[str, Any] = parsed.payload.get("fields") or {}
    protected_touched = False
    for name, raw in updates.items():
        if name not in C.BRIEF_FIELDS:
            continue
        update = raw if isinstance(raw, dict) else {"value": raw, "status": BriefFieldStatus.proposed}
        new_status = update.get("status") or BriefFieldStatus.proposed
        if new_status == BriefFieldStatus.confirmed:
            # 用户显式提交的修正视为已确认；模型无法走到这里。
            new_status = BriefFieldStatus.confirmed
        setattr(
            brief,
            name,
            BriefField(value=update.get("value"), status=new_status, source_message_ids=[]),
        )
        if name in (C.BRIEF_REQUIRED_FIELDS):
            protected_touched = True

    was_confirmed = brief.status == BriefStatus.confirmed
    if was_confirmed:
        # 已确认简报在 brainstorming/audit_completed 阶段没有 confirm_brief 入口，
        # 修订必填字段若退回 ready 会让系统消息要求一个无法执行的动作（PRD-02）。
        brief = brief.model_copy(update={"status": BriefStatus.confirmed})
    status = brief.status
    new_state = _bump_state(state, brief=brief)

    decisions = []
    for decision in state.decisions:
        if protected_touched and decision.status == DecisionStatus.confirmed:
            decisions.append(decision.model_copy(update={"needs_review": True}))
        else:
            decisions.append(decision)
    if decisions:
        new_state = new_state.model_copy(update={"decisions": decisions})

    phase: SessionPhase | None = None
    if SessionPhase(session.phase) is SessionPhase.audit_completed:
        phase = SessionPhase.brainstorming
        session_repo.touch_session(db, session, now_iso=now_iso, phase=phase)
    session_repo.touch_session(db, session, now_iso=now_iso, brief_status=status)
    return new_state, phase, status


def _apply_confirm_decision(
    db,
    session: SessionRow,
    state: ProductState,
    parsed: C.ParsedCommand,
    *,
    owner_email: str,
    now_iso: str,
) -> ProductState:
    expected = parsed.payload["expected_product_version"]
    if expected != state.version:
        raise AppError(
            ErrorCode.VERSION_CONFLICT,
            "产品状态版本已变化，请刷新后重试",
            details={"expected_product_version": expected, "current_product_version": state.version},
        )
    decision_id = parsed.payload["decision_id"]
    decisions = list(state.decisions)
    found = False
    for index, decision in enumerate(decisions):
        if decision.id != decision_id:
            continue
        found = True
        decisions[index] = decision.model_copy(
            update={
                "status": DecisionStatus.confirmed,
                "option_id": parsed.payload.get("option_id") or decision.option_id,
                "rationale": parsed.payload.get("rationale") or decision.rationale,
                "confirmed_by": owner_email,
                "confirmed_at": now_iso,
                "needs_review": False,
            }
        )
    if not found:
        raise AppError(ErrorCode.NOT_FOUND, "决策不存在", details={"decision_id": decision_id})

    options = list(state.options)
    chosen = parsed.payload.get("option_id")
    if chosen:
        matched = False
        for index, option in enumerate(options):
            if option.id == chosen:
                matched = True
                options[index] = option.model_copy(update={"status": C.ClaimStatus.accepted})
        if not matched:
            # 决策必须指向真实存在的方案，否则画布会引用悬空的 option
            # （canvas_projector._decision_node 直接透出 decision.option_id）。
            raise AppError(
                ErrorCode.NOT_FOUND,
                "选项不存在",
                details={"decision_id": decision_id, "option_id": chosen},
            )
    return _bump_state(state, decisions=decisions, options=options)


def _apply_assessment_correction(
    db,
    session: SessionRow,
    parsed: C.ParsedCommand,
    *,
    owner_email: str,
    now_iso: str,
) -> Callable[[Any], None]:
    audit_id = parsed.payload["audit_id"]
    audit = audit_repo.require_audit(db, audit_id, owner_email=owner_email)
    if audit.session_id != session.id:
        raise AppError(ErrorCode.FORBIDDEN, "审计不属于该会话")
    if parsed.payload["expected_audit_version"] != audit.audit_version:
        raise AppError(
            ErrorCode.VERSION_CONFLICT,
            "审计版本已变化，请刷新后重试",
            details={
                "expected_audit_version": parsed.payload["expected_audit_version"],
                "current_audit_version": audit.audit_version,
            },
        )
    question_id = parsed.payload.get("question_id")
    question = audit_repo.get_question(db, audit.id, question_id) if question_id else None
    if question_id and question is None:
        raise AppError(ErrorCode.NOT_FOUND, "审计问题不存在")
    assessment = Assessment(parsed.payload["assessment"])
    before = {
        "assessment": question.assessment if question else None,
        "question_id": question_id,
    }
    after = {
        "assessment": assessment.value,
        "rationale": parsed.payload["rationale"],
        "evidence_refs": parsed.payload.get("evidence_refs") or [],
    }

    def _hook(inner_db) -> None:
        target_audit = audit_repo.get_audit(inner_db, audit.id)
        if target_audit is None:  # pragma: no cover - 同事务内不应消失
            return
        new_version = int(target_audit.audit_version) + 1
        if question is not None:
            fresh = audit_repo.get_question(inner_db, audit.id, question.id)
            if fresh is not None:
                audit_repo.record_assessment(
                    inner_db,
                    fresh,
                    assessment=assessment,
                    rationale=parsed.payload["rationale"],
                    evidence_refs=parsed.payload.get("evidence_refs") or [],
                    now_iso=now_iso,
                )

        # AC-40：人工更正后必须从结构化记录重建维度状态与报告，而不是只留修订记录。
        from workflows import audit as audit_workflow

        rows = audit_repo.questions_for_audit(inner_db, audit.id)
        states = audit_workflow.build_dimension_states(rows)
        dimension = parsed.payload.get("dimension")
        if dimension:
            states = [
                state.model_copy(
                    update={
                        "assessment": assessment,
                        "rationale": str(parsed.payload["rationale"])[:2000],
                        "evidence_refs": list(parsed.payload.get("evidence_refs") or []),
                    }
                )
                if state.key == str(dimension)
                else state
                for state in states
            ]

        audit_repo.add_assessment_revision(
            inner_db,
            audit_id=audit.id,
            audit_version=new_version,
            dimension=parsed.payload.get("dimension"),
            question_id=question_id,
            before=before,
            after=after,
            origin="human",
            source_message_ids=[],
            evidence_refs=parsed.payload.get("evidence_refs") or [],
            rationale=parsed.payload["rationale"],
            now_iso=now_iso,
        )

        report_json = None
        if target_audit.report_json:
            try:
                current_report = C.AuditReport.model_validate(
                    json.loads(target_audit.report_json)
                )
            except (ValueError, TypeError):  # pragma: no cover - 历史脏数据
                current_report = None
            if current_report is not None:
                supported: list[str] = []
                gaps: list[str] = []
                for state in states:
                    label = C.AUDIT_DIMENSION_LABELS.get(state.key, state.key)
                    if state.assessment is Assessment.supported:
                        supported.append(f"{label}：{state.rationale.strip() or '（未记录具体理由）'}")
                    elif state.assessment in (
                        Assessment.gap,
                        Assessment.needs_clarification,
                    ):
                        gaps.append(f"{label}：{state.rationale.strip() or '尚未获得充分回答'}")
                    elif state.assessment is Assessment.not_discussed:
                        gaps.append(f"{label}：本次审计未覆盖")
                limitation = current_report.limitations
                marker = f"本报告已按人工更正重新生成（audit_version {new_version}）。"
                if marker not in limitation:
                    limitation = (limitation + "\n" + marker).strip()[:2000]
                report = current_report.model_copy(
                    update={
                        "audit_version": new_version,
                        "dimension_states": states,
                        "supported_points": supported[:10],
                        "unresolved_gaps": gaps[:10],
                        "limitations": limitation,
                        "human_revised": True,
                    }
                )
                audit_repo.save_report_revision(
                    inner_db,
                    audit_id=audit.id,
                    audit_version=new_version,
                    report=report.model_dump(mode="json"),
                    generated_by="human",
                    now_iso=now_iso,
                )
                report_json = report.model_dump(mode="json")

        if report_json is not None:
            audit_repo.update_audit(
                inner_db,
                target_audit,
                now_iso=now_iso,
                dimension_states=states,
                report=report_json,
                audit_version=new_version,
            )
        else:
            audit_repo.update_audit(
                inner_db,
                target_audit,
                now_iso=now_iso,
                dimension_states=states,
                audit_version=new_version,
            )
        session_repo.touch_session(
            inner_db, session, now_iso=now_iso, current_audit_id=audit.id
        )

    return _hook


def _bump_state(state: ProductState, **updates: Any) -> ProductState:
    payload = state.model_dump(mode="json")
    payload.update(updates)
    payload["version"] = state.version + 1
    payload["created_at"] = utc_now_iso()
    return ProductState.model_validate(payload)


# --------------------------------------------------------------------------- #
# 控制意图
# --------------------------------------------------------------------------- #












# --------------------------------------------------------------------------- #
# 结果提交（Worker 唯一写路径）
# --------------------------------------------------------------------------- #


def _set_run_fields(db, run: RunRow, **values: Any) -> None:
    """直接更新 runs 行（命令服务内部使用；仓储层 release_run 需要租约）。"""

    from sqlalchemy import update as sa_update

    if values:
        db.execute(sa_update(RunRow).where(RunRow.id == run.id).values(**values))
    db.refresh(run)


def _walk_run_status(db, run: RunRow, target: RunStatus, *, now_iso: str) -> None:
    """把 Run 从任意非终结态推到 target，途经合法中间态（queued→running→…）。"""

    current = RunStatus(run.status)
    if current is target:
        return
    if current is RunStatus.queued:
        SM.validate_run_transition(current, RunStatus.running)
        _set_run_fields(db, run, status=RunStatus.running.value, started_at=run.started_at or now_iso)
        current = RunStatus.running
    if current is not target:
        SM.validate_run_transition(current, target)
        _set_run_fields(db, run, status=target.value, finished_at=now_iso)


def _enqueue_follow_up(
    db,
    *,
    session: SessionRow,
    parent: RunRow,
    task_kind: Any,
    now_iso: str,
    now_epoch: int | None = None,
) -> RunRow:
    """在同一事务内排入后续任务（如 brainstorm → synthesis）。

    复用 ``retry_run`` 的子 Run 语义：``parent_run_id`` 指向触发它的 Run，基础版本
    取当前已提交的产品版本，因此重放/迟到结果不会串版本；子 Run 重新占住
    ``active_run_id``，前端订阅它即可看到主持人归并结果。
    """

    now_epoch = int(now_epoch if now_epoch is not None else time.time())
    action = C.TaskKind(task_kind).value
    scope = f"session:{session.id}"
    child = run_repo.create_run(
        db,
        session_id=session.id,
        owner_email=session.owner_email,
        request_id=C.new_request_id(),
        action=action,
        input_hash=input_hash(action, scope, {"follow_up_of": parent.id}, None),
        base_session_version=session.session_version,
        base_product_version=session.current_product_version,
        budget=default_budget(),
        now_iso=now_iso,
        deadline_at=now_epoch + C.RUN_TIMEOUT_SECONDS,
        queue_deadline_at=now_epoch + C.QUEUE_WAIT_LIMIT_SECONDS,
        parent_run_id=parent.id,
        run_id=new_id(),
    )
    session_repo.touch_session(db, session, now_iso=now_iso, active_run_id=child.id)
    logger.info("已排入后续任务：parent=%s action=%s run=%s", parent.id, action, child.id)
    return child


def _commit_outcome(
    db,
    *,
    run: RunRow,
    session: SessionRow,
    outcome: RunOutcome,
    now_iso: str,
    worker_id: str | None = None,
    lease_epoch: int | None = None,
    lease_required: bool = True,
) -> None:
    """一次事务提交：产品状态 + 消息 + 事件 + Run 终结 + 会话版本（PRD §5.3）。

    调用方负责事务边界（``session_scope``）。失败时整笔回滚，不得留下半成品。

    ``lease_required``：同步命令在同一事务内直接完成，没有 Worker 租约，
    因此显式跳过租约校验；异步 Run 必须由持有租约的 Worker 提交。
    """

    if lease_required and worker_id is not None:
        if run.lease_owner != worker_id or int(run.lease_epoch or 0) != int(lease_epoch or 0):
            raise AppError(
                ErrorCode.LEASE_LOST,
                "执行租约已失效，结果不再提交",
                details={"run_id": run.id, "worker_id": worker_id},
            )

    target = RunStatus(outcome.status)
    if SM.terminal_event_for(target) is None:
        raise AppError(
            ErrorCode.INVALID_REQUEST,
            f"提交结果的状态必须是终结态，收到 {target.value}",
            details={"run_id": run.id},
        )

    # 取消请求优先：一旦 cancel_requested，任何成功结果都按 cancelled 终结。
    if RunStatus(run.status) is RunStatus.cancel_requested and target is not RunStatus.cancelled:
        target = RunStatus.cancelled
        outcome = RunOutcome(status=target, error_code=outcome.error_code, warnings=outcome.warnings)

    result_product_version = run.base_product_version or 1
    state_applied = False

    # 1) 产品状态（只增不改）
    if outcome.product_state is not None:
        state = outcome.product_state
        if state.session_id != session.id:
            raise AppError(ErrorCode.INVALID_REQUEST, "产品状态与会话不匹配")
        current = session.current_product_version
        if state.version != current + 1:
            raise AppError(
                ErrorCode.INVALID_REQUEST,
                "产品状态版本必须严格递增 1",
                details={"current_product_version": current, "got": state.version},
            )
        session_repo.save_product_state(db, session, state, now_iso=now_iso)
        result_product_version = state.version
        state_applied = True
        if not any(str(e.get("type")) == EventType.product_state_updated.value for e in outcome.events):
            outcome.events.append(
                {
                    "type": EventType.product_state_updated.value,
                    "payload": {"product_version": state.version},
                }
            )

    # 2) 消息（与结果同事务）
    for message in outcome.messages:
        session_repo.add_message(
            db,
            session,
            sender_kind=message.sender_kind,
            stage=message.stage,
            content=message.content,
            status=message.status,
            role_code=message.role_code,
            run_id=run.id,
            audit_id=message.audit_id,
            message_id=message.message_id,
            now_iso=now_iso,
        )

    # 3) 中间事件（顺序即 event_seq）
    for event in outcome.events:
        event_type = event.get("type")
        if not event_type:
            continue
        run_repo.append_event(
            db,
            session_id=session.id,
            run_id=run.id,
            type=str(event_type),
            payload=event.get("payload") or {},
            now_iso=now_iso,
        )

    # 4) Run 终结 + 恰好一个终结事件
    _walk_run_status(db, run, target, now_iso=now_iso)
    terminal_payload: dict[str, Any] = {"status": target.value}
    if outcome.error_code:
        terminal_payload["error_code"] = outcome.error_code
    if outcome.error_message:
        terminal_payload["message"] = outcome.error_message
    if outcome.result_product_version or result_product_version:
        terminal_payload["product_version"] = result_product_version
    # 取消请求可能在 cancel_run 时已写入 run_cancelled（让 SSE 立即收尾），
    # 这里不再重复追加，保持「每个 Run 恰好一个终结事件」。
    terminal_type = SM.terminal_event_for(target).value
    if not any(event.type == terminal_type for event in run_repo.events_after(db, run.id)):
        run_repo.append_event(
            db,
            session_id=session.id,
            run_id=run.id,
            type=terminal_type,
            payload=terminal_payload,
            now_iso=now_iso,
        )

    _set_run_fields(
        db,
        run,
        result_product_version=result_product_version,
        error_code=outcome.error_code,
        error_message=outcome.error_message,
        warnings_json=canonical_json(outcome.warnings or []),
        usage_json=canonical_json(outcome.usage or {}),
        lease_owner=None,
        lease_expires_at=None,
    )

    # 5) 会话：释放占位 + 版本推进 + 阶段/简报状态
    #
    # ``session.brief_status`` 只是 ProductState 简报状态的镜像：workflow 不必
    # 关心它（传 None），这里一律从已提交的 product_state 推导，保证两者永不
    # 漂移；只有同步命令（revise/skip/confirm）才显式给出 brief_status。
    effective_brief_status = outcome.brief_status
    if effective_brief_status is None and outcome.product_state is not None:
        effective_brief_status = outcome.product_state.brief.status

    updates: dict[str, Any] = {}
    released_active = session.active_run_id == run.id
    if released_active:
        updates["active_run_id"] = None
    if outcome.session_phase is not None:
        updates["phase"] = outcome.session_phase.value
    if effective_brief_status is not None:
        updates["brief_status"] = effective_brief_status.value
    session_repo.touch_session(db, session, now_iso=now_iso, **updates)
    # 会话版本是并发写校验的锚点：任何可见变更（状态/消息/阶段/占位释放）都要推进。
    if (
        outcome.session_version_bump
        or state_applied
        or bool(outcome.messages)
        or outcome.session_phase is not None
        or effective_brief_status is not None
        or released_active
    ):
        session_repo.bump_session_version(db, session)

    # 6) 额外写入钩子（审计问题/评估等，同事务）
    if outcome.apply is not None:
        outcome.apply(db)
    elif SM.is_terminal_run(target):
        # 兜底：本轮 Run 终结为 failed/cancelled 却没有 apply（deadline、内部异常、
        # 提交失败等），仍需收口闭环，否则用户会看到永久 running（AUD-01）。
        _abort_loop_for_run(db, run=run, now_iso=now_iso)

    # 7) 成功结果的后续任务（FR-04D：brainstorm → synthesis），同一事务建子 Run。
    #    取消/失败不排后续；子 Run 继承本次已提交的产品版本并占住 active_run_id。
    if outcome.follow_up is not None and target in (
        RunStatus.succeeded,
        RunStatus.partial_succeeded,
    ):
        _enqueue_follow_up(
            db,
            session=session,
            parent=run,
            task_kind=outcome.follow_up,
            now_iso=now_iso,
        )


def apply_outcome(
    db,
    *,
    run_id: str,
    worker_id: str,
    lease_epoch: int,
    outcome: RunOutcome,
    now_iso: str | None = None,
) -> None:
    """Worker 提交入口（PRD FR-03）。校验租约后一次事务写入全部结果。"""

    now_iso = now_iso or utc_now_iso()
    run = run_repo.get_run(db, run_id)
    if run is None:
        raise AppError(ErrorCode.NOT_FOUND, "任务不存在", details={"run_id": run_id})
    if SM.is_terminal_run(RunStatus(run.status)):
        logger.warning("忽略迟到结果：run=%s 已终结（%s）", run_id, run.status)
        return
    session = session_repo.get_session(db, run.session_id)
    if session is None or session.deleted_at:
        raise AppError(ErrorCode.NOT_FOUND, "会话不存在或已删除", details={"run_id": run_id})
    _commit_outcome(
        db,
        run=run,
        session=session,
        outcome=outcome,
        now_iso=now_iso,
        worker_id=worker_id,
        lease_epoch=lease_epoch,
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
