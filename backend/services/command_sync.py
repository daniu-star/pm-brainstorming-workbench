"""命令服务的同步命令提交与 apply 实现（从 services/command_service.py 抽出）。

同步命令（不调用模型）在同一事务内完成状态变更并直接提交 ``succeeded`` 回执：
``_submit_sync`` 负责分支与提交，``_apply_*`` 负责各命令对产品状态/简报/决策/
审计评估的写入。原模块 ``services.command_service`` 仍再导出这些名字，历史导入
路径不变。

本模块是**纯同步**的（不 await、不读网络）；结果提交在
``services.command_outcome``。
"""
from __future__ import annotations

import json

from typing import Any, Callable
from domain import contracts as C, state_machine as SM
from domain.contracts import (
    Action,
    Assessment,
    BriefField,
    BriefFieldStatus,
    BriefStatus,
    DecisionStatus,
    EventType,
    MessageStage,
    ProductBrief,
    ProductState,
    RunReceipt,
    RunStatus,
    SenderKind,
    SessionPhase,
    new_id,
    utc_now_iso,
)
from domain.errors import AppError, ErrorCode
from repositories import audit_repo, run_repo, session_repo
from repositories.database import SessionRow
from services.command_support import OutgoingMessage, RunOutcome, _receipt, default_budget
from services.command_outcome import _commit_outcome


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
