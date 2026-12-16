"""命令服务集成测试（B：异步命令、幂等、版本、限流、控制意图、取消与重试）。

同步命令用例见 ``tests/test_command_service_sync.py``；共享基类见
``tests/_command_service_helpers.py``。

对应验收：
- AC-06 同 request_id 幂等（一个 Run / 一条消息 / 同一 receipt；异体同键 409）
- AC-07 并发修改同会话（SESSION_BUSY / VERSION_CONFLICT）
- AC-30 取消 Run 后旧结果不能提交
- AC-37 产品状态变化后重试被拒（RETRY_CONTEXT_CHANGED）
- AC-42 cancel_audit 优先于未完成的 end_audit
"""

from __future__ import annotations

import json
import unittest

from domain.contracts import (
    Action,
    Assessment,
    AuditStatus,
    EventType,
    RunStatus,
    SessionPhase,
    new_request_id,
)
from domain.errors import AppError, ErrorCode
from repositories import audit_repo, run_repo, session_repo
from repositories.database import session_scope
from services import command_service
from services.command_service import OutgoingMessage, RunOutcome
from tests._command_service_helpers import (
    CommandTestCase,
    NOW_EPOCH,
    NOW_ISO,
    OWNER,
)


class AsyncCommandTests(CommandTestCase):
    def test_clarify_creates_queued_run_and_user_message(self):
        session_id = self.make_session()
        receipt = self.submit(session_id, Action.clarify, {"content": "目标用户是谁？"})
        self.assertEqual(receipt.status, RunStatus.queued.value)
        self.assertEqual(receipt.action, Action.clarify)
        self.assertTrue(receipt.events_url.endswith(f"/runs/{receipt.run_id}/events"))

        with session_scope() as db:
            session = session_repo.require_session(db, session_id, owner_email=OWNER)
            self.assertEqual(session.active_run_id, receipt.run_id)
            self.assertEqual(session.session_version, 2)
            messages = session_repo.list_messages(db, session_id)
            # seq=1 是创建会话时的原始消息；提交命令只追加一条人类消息。
            self.assertEqual([m.seq for m in messages], [1, 2])
            self.assertEqual(messages[-1].content, "目标用户是谁？")
            self.assertEqual(messages[-1].sender_kind, "human")

            run = run_repo.get_run(db, receipt.run_id)
            events = run_repo.events_after(db, receipt.run_id)
            self.assertEqual(events[0].type, EventType.run_queued.value)

    def test_brainstorm_persists_target_for_worker_replay(self):
        """FR-04B：target 必须随 Run 落库，Worker 才能跨进程重放「指定角色」。"""

        session_id, _ = self.confirmed_session()
        for target in ("auto", "all", "cto", "target_user"):
            with self.subTest(target=target):
                expected_version = self.read_session(session_id).session_version
                receipt = self.submit(
                    session_id,
                    Action.brainstorm,
                    {"content": "请从各自视角评审方案", "target": target},
                    expected_version=expected_version,
                )
                self.assertEqual(receipt.status, RunStatus.queued.value)
                with session_scope() as db:
                    run = run_repo.get_run(db, receipt.run_id)
                    budget = json.loads(run.budget_json or "{}")
                    self.assertEqual(budget.get("target"), target)
                # 释放占位，让下一个 target 还能再提交（这里只验证命令层落库，不跑 worker）。
                with session_scope() as db:
                    command_service.cancel_run(
                        db, owner_email=OWNER, run_id=receipt.run_id, now_iso=NOW_ISO
                    )

    def test_brainstorm_defaults_target_to_auto(self):
        session_id, _ = self.confirmed_session()
        expected_version = self.read_session(session_id).session_version
        receipt = self.submit(
            session_id,
            Action.brainstorm,
            {"content": "请各自评审"},
            expected_version=expected_version,
        )
        with session_scope() as db:
            run = run_repo.get_run(db, receipt.run_id)
            self.assertEqual(json.loads(run.budget_json or "{}").get("target"), "auto")

    def test_clarify_rejects_too_long_input(self):
        session_id = self.make_session()
        with self.assertRaises(AppError) as ctx:
            self.submit(session_id, Action.clarify, {"content": "字" * 8001})
        self.assertEqual(ctx.exception.code, ErrorCode.INVALID_REQUEST)

    def test_second_command_while_run_active_is_session_busy(self):
        session_id = self.make_session()
        first = self.submit(session_id, Action.clarify, {"content": "第一问"})
        with self.assertRaises(AppError) as ctx:
            self.submit(session_id, Action.clarify, {"content": "第二问"})
        self.assertEqual(ctx.exception.code, ErrorCode.SESSION_BUSY)
        self.assertEqual(ctx.exception.details["active_run_id"], first.run_id)

    def test_pending_run_does_not_block_control_actions(self):
        session_id = self.make_session()
        self.submit(session_id, Action.clarify, {"content": "第一问"})
        # 会话仍处于 clarifying，end_audit 是控制动作但阶段不允许 -> 依旧是阶段错误而非 SESSION_BUSY
        with self.assertRaises(AppError) as ctx:
            self.submit(
                session_id,
                Action.end_audit,
                {"audit_id": "x" * 32},
            )
        self.assertNotEqual(ctx.exception.code, ErrorCode.SESSION_BUSY)


class IdempotencyTests(CommandTestCase):
    def test_same_request_id_replays_receipt(self):
        session_id = self.make_session()
        request_id = new_request_id()
        first = self.submit(session_id, Action.clarify, {"content": "同一个问题"}, request_id=request_id)
        second = self.submit(session_id, Action.clarify, {"content": "同一个问题"}, request_id=request_id)
        self.assertEqual(first.run_id, second.run_id)
        self.assertTrue(second.reused)
        with session_scope() as db:
            runs = db.execute(
                run_repo.select(run_repo.RunRow).where(run_repo.RunRow.session_id == session_id)
            ).scalars().all()
            self.assertEqual(len(runs), 1)
            messages = session_repo.list_messages(db, session_id)
            self.assertEqual(len(messages), 2)

    def test_same_request_id_with_different_body_conflicts(self):
        session_id = self.make_session()
        request_id = new_request_id()
        self.submit(session_id, Action.clarify, {"content": "原请求"}, request_id=request_id)
        with self.assertRaises(AppError) as ctx:
            self.submit(session_id, Action.clarify, {"content": "不同请求"}, request_id=request_id)
        self.assertEqual(ctx.exception.code, ErrorCode.IDEMPOTENCY_KEY_REUSED)

    def test_idempotent_replay_survives_later_version_change(self):
        session_id = self.make_session()
        request_id = new_request_id()
        first = self.submit(
            session_id,
            Action.add_evidence,
            {"kind": "benchmark", "title": "行业报告", "excerpt": "写周报平均耗时 40 分钟"},
            request_id=request_id,
        )
        second = self.submit(
            session_id,
            Action.add_evidence,
            {"kind": "benchmark", "title": "行业报告", "excerpt": "写周报平均耗时 40 分钟"},
            request_id=request_id,
        )
        self.assertEqual(first.run_id, second.run_id)
        self.assertTrue(second.reused)
        with session_scope() as db:
            rows = session_repo.list_evidence(db, session_id)
            self.assertEqual(len(rows), 1)


class VersionTests(CommandTestCase):
    def test_stale_expected_session_version_conflicts(self):
        session_id = self.make_session()
        with self.assertRaises(AppError) as ctx:
            self.submit(
                session_id,
                Action.skip_clarification,
                {"reason": "先跳过"},
                expected_version=99,
            )
        self.assertEqual(ctx.exception.code, ErrorCode.VERSION_CONFLICT)

    def test_stale_expected_product_version_conflicts_on_revise(self):
        session_id = self.make_session()
        with self.assertRaises(AppError) as ctx:
            self.submit(
                session_id,
                Action.revise_brief,
                {"expected_product_version": 99, "fields": {"core_problem": {"value": "x"}}},
            )
        self.assertEqual(ctx.exception.code, ErrorCode.VERSION_CONFLICT)

    def test_rate_limit_blocks_21st_command(self):
        session_id = self.make_session()
        for index in range(20):
            self.submit(
                session_id,
                Action.add_evidence,
                {"kind": "benchmark", "title": f"证据{index}", "excerpt": "内容"},
            )
        with self.assertRaises(AppError) as ctx:
            self.submit(
                session_id,
                Action.add_evidence,
                {"kind": "benchmark", "title": "第21条", "excerpt": "内容"},
            )
        self.assertEqual(ctx.exception.code, ErrorCode.RATE_LIMITED)

    def test_queue_limit_rejects_fourth_queued_run(self):
        session_ids = [self.make_session() for _ in range(3)]
        for session_id in session_ids:
            self.submit(session_id, Action.clarify, {"content": "问题"})
        fourth = self.make_session()
        with self.assertRaises(AppError) as ctx:
            self.submit(fourth, Action.clarify, {"content": "问题"})
        self.assertEqual(ctx.exception.code, ErrorCode.QUEUE_LIMIT_EXCEEDED)


class CancelTests(CommandTestCase):
    def test_cancel_queued_run_terminates_immediately(self):
        session_id = self.make_session()
        receipt = self.submit(session_id, Action.clarify, {"content": "问题"})
        with session_scope() as db:
            view = command_service.cancel_run(db, owner_email=OWNER, run_id=receipt.run_id, now_iso=NOW_ISO)
        self.assertEqual(view.status, RunStatus.cancelled.value)
        with session_scope() as db:
            run = run_repo.get_run(db, receipt.run_id)
            self.assertEqual(run.status, RunStatus.cancelled.value)
            session = session_repo.require_session(db, session_id, owner_email=OWNER)
            self.assertIsNone(session.active_run_id)
            events = run_repo.events_after(db, receipt.run_id)
            self.assertEqual(events[-1].type, EventType.run_cancelled.value)
            self.assertEqual(len([e for e in events if e.type == EventType.run_cancelled.value]), 1)

    def test_cancelled_run_result_cannot_be_committed(self):
        session_id = self.make_session()
        receipt = self.submit(session_id, Action.clarify, {"content": "问题"})
        with session_scope() as db:
            run = run_repo.claim_next_run(db, worker_id="w1", now_epoch=NOW_EPOCH)
            self.assertEqual(run.id, receipt.run_id)
        with session_scope() as db:
            command_service.cancel_run(db, owner_email=OWNER, run_id=receipt.run_id, now_iso=NOW_ISO)

        
        outcome = RunOutcome(
            status=RunStatus.succeeded,
            messages=[
                OutgoingMessage(
                    content="不该被写入的回答",
                    sender_kind="agent",
                    stage="clarify",
                )
            ],
        )
        with session_scope() as db:
            command_service.apply_outcome(
                db,
                run_id=receipt.run_id,
                worker_id="w1",
                lease_epoch=1,
                outcome=outcome,
                now_iso=NOW_ISO,
            )
        with session_scope() as db:
            run = run_repo.get_run(db, receipt.run_id)
            self.assertEqual(run.status, RunStatus.cancelled.value)
            messages = session_repo.list_messages(db, session_id)
            self.assertFalse(any("不该被写入" in m.content for m in messages))
            session = session_repo.require_session(db, session_id, owner_email=OWNER)
            self.assertIsNone(session.active_run_id)

    def test_cancel_deleted_session_is_not_found(self):
        session_id = self.make_session()
        with session_scope() as db:
            session = session_repo.require_session(db, session_id, owner_email=OWNER)
            session_repo.soft_delete_session(db, session, now_iso=NOW_ISO)
        with self.assertRaises(AppError) as ctx:
            self.submit(session_id, Action.clarify, {"content": "问题"})
        self.assertEqual(ctx.exception.code, ErrorCode.NOT_FOUND)


class OwnershipTests(CommandTestCase):
    def test_other_owner_cannot_submit(self):
        session_id = self.make_session()
        with self.assertRaises(AppError) as ctx:
            self.submit(session_id, Action.clarify, {"content": "问题"}, owner="other@example.com")
        self.assertEqual(ctx.exception.code, ErrorCode.FORBIDDEN)


class RetryTests(CommandTestCase):
    def _failed_run(self, session_id: str) -> str:
        receipt = self.submit(session_id, Action.clarify, {"content": "问题"})
        with session_scope() as db:
            run_repo.claim_next_run(db, worker_id="w1", now_epoch=NOW_EPOCH)
        from services.command_service import RunOutcome

        with session_scope() as db:
            command_service.apply_outcome(
                db,
                run_id=receipt.run_id,
                worker_id="w1",
                lease_epoch=1,
                outcome=RunOutcome(status=RunStatus.failed, error_code=ErrorCode.MODEL_OUTPUT_INVALID),
                now_iso=NOW_ISO,
            )
        return receipt.run_id

    def test_retry_failed_run_creates_child_run(self):
        session_id = self.make_session()
        failed_id = self._failed_run(session_id)
        with session_scope() as db:
            receipt = command_service.retry_run(
                db,
                owner_email=OWNER,
                run_id=failed_id,
                request_id=new_request_id(),
                now_iso=NOW_ISO,
                now_epoch=NOW_EPOCH,
            )
        self.assertNotEqual(receipt.run_id, failed_id)
        with session_scope() as db:
            child = run_repo.get_run(db, receipt.run_id)
            self.assertEqual(child.parent_run_id, failed_id)
            self.assertEqual(child.status, RunStatus.queued.value)

    def test_retry_rejects_when_product_state_changed(self):
        session_id = self.make_session()
        failed_id = self._failed_run(session_id)
        # 推进产品状态版本
        self.fill_required_brief(session_id)
        with self.assertRaises(AppError) as ctx:
            with session_scope() as db:
                command_service.retry_run(
                    db,
                    owner_email=OWNER,
                    run_id=failed_id,
                    request_id=new_request_id(),
                    now_iso=NOW_ISO,
                    now_epoch=NOW_EPOCH,
                )
        self.assertEqual(ctx.exception.code, ErrorCode.RETRY_CONTEXT_CHANGED)

    def test_retry_rejects_succeeded_run(self):
        session_id = self.make_session()
        receipt = self.submit(
            session_id,
            Action.add_evidence,
            {"kind": "benchmark", "title": "证据", "excerpt": "内容"},
        )
        with self.assertRaises(AppError) as ctx:
            with session_scope() as db:
                command_service.retry_run(
                    db,
                    owner_email=OWNER,
                    run_id=receipt.run_id,
                    request_id=new_request_id(),
                    now_iso=NOW_ISO,
                    now_epoch=NOW_EPOCH,
                )
        self.assertEqual(ctx.exception.code, ErrorCode.INVALID_REQUEST)


class ApplyOutcomeTests(CommandTestCase):
    def test_apply_outcome_writes_state_message_and_single_terminal_event(self):
        session_id = self.make_session()
        receipt = self.submit(session_id, Action.clarify, {"content": "问题"})
        with session_scope() as db:
            run_repo.claim_next_run(db, worker_id="w1", now_epoch=NOW_EPOCH)

        
        with session_scope() as db:
            state = session_repo.get_product_state(db, session_id)
            state.version = state.version + 1
            state.brief.target_users.value = "项目经理"
            state.brief.target_users.status = "proposed"
            outcome = RunOutcome(
                status=RunStatus.succeeded,
                product_state=state,
                messages=[
                    OutgoingMessage(
                        content="根据你的描述，目标用户应该是项目经理。",
                        sender_kind="agent",
                        role_code="coach",
                        stage="clarify",
                    )
                ],
                result_product_version=state.version,
            )
            command_service.apply_outcome(
                db,
                run_id=receipt.run_id,
                worker_id="w1",
                lease_epoch=1,
                outcome=outcome,
                now_iso=NOW_ISO,
            )

        with session_scope() as db:
            run = run_repo.get_run(db, receipt.run_id)
            self.assertEqual(run.status, RunStatus.succeeded.value)
            events = run_repo.events_after(db, receipt.run_id)
            terminal = [
                e
                for e in events
                if e.type in {EventType.run_completed.value, EventType.run_failed.value, EventType.run_cancelled.value}
            ]
            self.assertEqual(len(terminal), 1)
            self.assertEqual(terminal[0].type, EventType.run_completed.value)
            self.assertTrue(any(e.type == EventType.product_state_updated.value for e in events))
            # 事件序号连续
            self.assertEqual([e.seq for e in events], list(range(1, len(events) + 1)))
            session = session_repo.require_session(db, session_id, owner_email=OWNER)
            self.assertIsNone(session.active_run_id)
            self.assertEqual(session.current_product_version, 2)
            state = session_repo.get_product_state(db, session_id)
            self.assertEqual(state.brief.target_users.value, "项目经理")

    def test_apply_outcome_twice_applies_only_once(self):
        session_id = self.make_session()
        receipt = self.submit(session_id, Action.clarify, {"content": "问题"})
        with session_scope() as db:
            run_repo.claim_next_run(db, worker_id="w1", now_epoch=NOW_EPOCH)
        
        outcome = RunOutcome(
            status=RunStatus.succeeded,
            messages=[OutgoingMessage(content="唯一回答", sender_kind="agent", stage="clarify")],
        )
        for _ in range(2):
            with session_scope() as db:
                command_service.apply_outcome(
                    db,
                    run_id=receipt.run_id,
                    worker_id="w1",
                    lease_epoch=1,
                    outcome=outcome,
                    now_iso=NOW_ISO,
                )
        with session_scope() as db:
            messages = session_repo.list_messages(db, session_id)
            self.assertEqual(sum(1 for m in messages if "唯一回答" in m.content), 1)

    def test_apply_outcome_with_stale_lease_is_rejected(self):
        session_id = self.make_session()
        receipt = self.submit(session_id, Action.clarify, {"content": "问题"})
        with session_scope() as db:
            run_repo.claim_next_run(db, worker_id="w1", now_epoch=NOW_EPOCH)
        from services.command_service import RunOutcome

        with self.assertRaises(AppError) as ctx:
            with session_scope() as db:
                command_service.apply_outcome(
                    db,
                    run_id=receipt.run_id,
                    worker_id="w2",
                    lease_epoch=9,
                    outcome=RunOutcome(status=RunStatus.succeeded),
                    now_iso=NOW_ISO,
                )
        self.assertEqual(ctx.exception.code, ErrorCode.LEASE_LOST)

    def test_apply_outcome_stale_lease_rolls_back_conditional_terminal_write(self):
        """E2：内存租约仍匹配、DB 已被接管时，终结写入必须整体回滚。"""

        session_id = self.make_session()
        receipt = self.submit(session_id, Action.clarify, {"content": "问题"})
        with session_scope() as db:
            run_repo.claim_next_run(db, worker_id="w1", now_epoch=NOW_EPOCH)

        with self.assertRaises(AppError) as ctx:
            with session_scope() as db:
                # 先读入 identity map，再用原生 SQL 绕过 ORM 改租约 → 内存仍为 w1/1。
                run = run_repo.get_run(db, receipt.run_id)
                self.assertEqual((run.lease_owner, int(run.lease_epoch)), ("w1", 1))
                db.connection().exec_driver_sql(
                    "UPDATE runs SET lease_owner = ?, lease_epoch = ? WHERE id = ?",
                    ("w2", 9, receipt.run_id),
                )
                command_service.apply_outcome(
                    db,
                    run_id=receipt.run_id,
                    worker_id="w1",
                    lease_epoch=1,
                    outcome=RunOutcome(status=RunStatus.succeeded),
                    now_iso=NOW_ISO,
                )
        self.assertEqual(ctx.exception.code, ErrorCode.LEASE_LOST)
        with session_scope() as db:
            run = run_repo.get_run(db, receipt.run_id)
            self.assertEqual(run.status, RunStatus.running.value)
            self.assertEqual(run.lease_owner, "w1")
            self.assertEqual(int(run.lease_epoch), 1)
            events = run_repo.events_after(db, receipt.run_id)
            self.assertFalse(
                any(e.type == EventType.run_completed.value for e in events),
                "条件更新失败后终结事件也必须随事务回滚",
            )


class ControlIntentTests(CommandTestCase):
    def _auditing_session(self) -> tuple[str, str]:
        session_id, _version = self.confirmed_session()
        with session_scope() as db:
            audit = audit_repo.create_audit(
                db, session_id=session_id, product_version=1, now_iso=NOW_ISO
            )
            audit_repo.update_audit(db, audit, now_iso=NOW_ISO, status=AuditStatus.active)
            session = session_repo.require_session(db, session_id, owner_email=OWNER)
            session_repo.touch_session(
                db, session, now_iso=NOW_ISO, phase=SessionPhase.auditing, current_audit_id=audit.id
            )
            return session_id, audit.id

    def test_end_audit_schedules_closing_run_when_idle(self):
        session_id, audit_id = self._auditing_session()
        receipt = self.submit(session_id, Action.end_audit, {"audit_id": audit_id})
        self.assertIsNotNone(receipt.control_id)
        self.assertEqual(receipt.status, "scheduled")
        with session_scope() as db:
            audit = audit_repo.get_audit(db, audit_id)
            self.assertEqual(audit.status, AuditStatus.closing.value)
            closing = run_repo.get_run(db, receipt.related_run_id)
            self.assertEqual(closing.action, Action.end_audit.value)
            session = session_repo.require_session(db, session_id, owner_email=OWNER)
            self.assertEqual(session.active_run_id, closing.id)

    def test_cancel_audit_supersedes_pending_end(self):
        session_id, audit_id = self._auditing_session()
        end_receipt = self.submit(session_id, Action.end_audit, {"audit_id": audit_id})
        closing_run_id = end_receipt.related_run_id
        self.assertIsNotNone(closing_run_id)

        # AC-42：end 已接收但未完成时，cancel 必须优先 —— 旧意图失效、审计取消。
        cancel_receipt = self.submit(session_id, Action.cancel_audit, {"audit_id": audit_id})
        self.assertIn(cancel_receipt.status, ("scheduled", "applied"))
        with session_scope() as db:
            old = audit_repo.get_control(db, end_receipt.control_id)
            self.assertEqual(old.status, "failed")
            self.assertEqual(old.error_code, ErrorCode.CONTROL_SUPERSEDED)
            audit = audit_repo.get_audit(db, audit_id)
            self.assertEqual(audit.status, AuditStatus.cancelled.value)
            # 排队中的 closing Run 没有人会再领取，必须当场终结（FR-03 queued → cancelled）
            closing_run = run_repo.get_run(db, closing_run_id)
            self.assertEqual(closing_run.status, RunStatus.cancelled.value)
            terminal = [
                e
                for e in run_repo.events_after(db, closing_run_id)
                if e.type == EventType.run_cancelled.value
            ]
            self.assertEqual(len(terminal), 1)

        # 扫描器把取消意图落实并把阶段推回 brainstorming。
        with session_scope() as db:
            command_service.reconcile_control_intents(db, now_iso=NOW_ISO, now_epoch=NOW_EPOCH)
        with session_scope() as db:
            applied = audit_repo.get_control(db, cancel_receipt.control_id)
            self.assertEqual(applied.status, "applied")
            session = session_repo.require_session(db, session_id, owner_email=OWNER)
            self.assertIsNone(session.active_run_id)
            self.assertEqual(session.phase, SessionPhase.brainstorming.value)

    def test_answer_audit_requires_open_question(self):
        session_id, audit_id = self._auditing_session()
        with self.assertRaises(AppError) as ctx:
            self.submit(
                session_id,
                Action.answer_audit,
                {"audit_id": audit_id, "question_id": "q" * 32, "answer": "有证据"},
            )
        self.assertEqual(ctx.exception.code, ErrorCode.NOT_FOUND)

    def test_correct_assessment_rebuilds_report_with_human_flag(self):
        """AC-40：人工更正后从结构化记录重建报告、置 human_revised 并追加 human 修订。"""
        session_id, audit_id = self._auditing_session()
        report = {
            "audit_id": audit_id,
            "product_version": 1,
            "audit_version": 1,
            "end_reason": "completed",
            "question_count": 1,
            "dimension_states": [
                {"key": "problem_validity", "assessment": "gap", "rationale": "证据不足"}
            ],
            "supported_points": [],
            "unresolved_gaps": ["问题有效性：证据不足"],
            "recommended_experiments": ["访谈 5 位目标用户"],
            "limitations": "模型只看到一轮回答",
            "human_revised": False,
            "generated_by": "model",
        }
        with session_scope() as db:
            audit = audit_repo.get_audit(db, audit_id)
            audit_repo.add_question(
                db,
                audit,
                ordinal=1,
                dimension="problem_validity",
                issue_refs=[],
                question_text="目标用户是否真的有这个痛点？",
                now_iso=NOW_ISO,
            )
            audit_repo.update_audit(
                db,
                audit,
                now_iso=NOW_ISO,
                status=AuditStatus.completed,
                question_count=1,
                dimension_states=report["dimension_states"],
                report=report,
            )
            audit_repo.save_report_revision(
                db, audit_id=audit_id, audit_version=1, report=report, now_iso=NOW_ISO
            )

        receipt = self.submit(
            session_id,
            Action.correct_audit_assessment,
            {
                "audit_id": audit_id,
                "expected_audit_version": 1,
                "dimension": "problem_validity",
                "assessment": "supported",
                "rationale": "用户提供了 5 份访谈记录",
                "evidence_refs": ["ev-interview"],
            },
        )
        self.assertEqual(receipt.status, RunStatus.succeeded)

        with session_scope() as db:
            snapshot = audit_repo.audit_to_snapshot(db, audit_repo.get_audit(db, audit_id))
            revisions = audit_repo.list_report_revisions(db, audit_id)
        self.assertEqual(snapshot.audit_version, 2)
        assert snapshot.report is not None
        self.assertTrue(snapshot.report.human_revised)
        self.assertEqual(snapshot.report.audit_version, 2)
        current = next(
            state for state in snapshot.report.dimension_states if state.key == "problem_validity"
        )
        self.assertEqual(current.assessment, Assessment.supported)
        self.assertEqual(current.rationale, "用户提供了 5 份访谈记录")
        self.assertEqual(current.evidence_refs, ["ev-interview"])
        self.assertTrue(
            any("用户提供了 5 份访谈记录" in item for item in snapshot.report.supported_points)
        )
        self.assertEqual(snapshot.report.recommended_experiments, ["访谈 5 位目标用户"])
        latest = max(revisions, key=lambda row: int(row.audit_version))
        self.assertEqual(latest.audit_version, 2)
        self.assertEqual(latest.generated_by, "human")


if __name__ == "__main__":
    unittest.main()
