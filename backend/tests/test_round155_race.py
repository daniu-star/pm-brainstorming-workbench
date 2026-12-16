"""round155：审计终态竞态与延迟收尾的并发边界。

覆盖 5 个边界：
1. ``audit_repo.transition_audit`` 条件迁移：审计被并发写成 completed 后，
   取消迁移必须落空（返回 None），不得把 completed 覆盖成 cancelled；
2. 对账器处理 cancel 意图时若审计已是 completed：保持 completed 与
   ``audit_completed`` 阶段，控制意图收口为 applied（不误推回 brainstorming）；
3. ``_claim_control_for_closing`` 原子认领：同一控制意图只有第一个 Worker 能拿到
   建 closing Run 的资格；
4. 延迟收尾（end_audit 在 answer Run 在途时登记）后，对账器只建 **一个** closing
   Run，且 request_id 是确定性的 ``control:{control_id}``；
5. 结束意图待处理期间再提交回答必须被拒绝（避免收尾报告与新增答题抢同一审计）。
"""

from __future__ import annotations

import unittest

from domain.contracts import (
    Action,
    Assessment,
    AuditStatus,
    ControlStatus,
    EndReason,
    SessionPhase,
    new_request_id,
)
from domain.errors import AppError, ErrorCode
from repositories import audit_repo, run_repo, session_repo
from repositories.database import session_scope
from services.control_intents import (
    _NON_TERMINAL_AUDIT_STATUSES,
    _claim_control_for_closing,
    reconcile_control_intents,
)
from tests._command_service_helpers import (
    CommandTestCase,
    NOW_EPOCH,
    NOW_ISO,
    OWNER,
)


class Round155RaceTests(CommandTestCase):
    def _auditing_session(self) -> tuple[str, str]:
        """已确认简报、审计处于 active 的会话（与 test_command_service 同构）。"""

        session_id, _version = self.confirmed_session()
        with session_scope() as db:
            audit = audit_repo.create_audit(
                db, session_id=session_id, product_version=1, now_iso=NOW_ISO
            )
            audit_repo.update_audit(db, audit, now_iso=NOW_ISO, status=AuditStatus.active)
            session = session_repo.require_session(db, session_id, owner_email=OWNER)
            session_repo.touch_session(
                db,
                session,
                now_iso=NOW_ISO,
                phase=SessionPhase.auditing,
                current_audit_id=audit.id,
            )
            return session_id, audit.id

    # -- 1. 条件迁移 ------------------------------------------------------- #
    def test_transition_audit_does_not_overwrite_completed(self) -> None:
        _session_id, audit_id = self._auditing_session()
        with session_scope() as db:
            audit = audit_repo.get_audit(db, audit_id)
            audit_repo.update_audit(
                db,
                audit,
                now_iso=NOW_ISO,
                status=AuditStatus.completed,
                end_reason=EndReason.completed,
            )
        with session_scope() as db:
            audit = audit_repo.get_audit(db, audit_id)
            result = audit_repo.transition_audit(
                db,
                audit,
                expected=_NON_TERMINAL_AUDIT_STATUSES,
                now_iso=NOW_ISO,
                status=AuditStatus.cancelled,
                end_reason=EndReason.cancelled,
            )
            self.assertIsNone(result, "已完成的审计不允许再迁到 cancelled")
            self.assertEqual(audit.status, AuditStatus.completed.value)
        with session_scope() as db:
            audit = audit_repo.get_audit(db, audit_id)
            self.assertEqual(audit.status, AuditStatus.completed.value)
            self.assertEqual(audit.end_reason, EndReason.completed.value)

    def test_transition_audit_moves_non_terminal_audit(self) -> None:
        _session_id, audit_id = self._auditing_session()
        with session_scope() as db:
            audit = audit_repo.get_audit(db, audit_id)
            result = audit_repo.transition_audit(
                db,
                audit,
                expected=_NON_TERMINAL_AUDIT_STATUSES,
                now_iso=NOW_ISO,
                status=AuditStatus.cancelled,
                end_reason=EndReason.cancelled,
            )
            self.assertIsNotNone(result)
            self.assertEqual(result.status, AuditStatus.cancelled.value)
            self.assertEqual(result.end_reason, EndReason.cancelled.value)

    # -- 2. 取消与完成并发：对账器按真实终态收口 ---------------------------- #
    def test_reconcile_cancel_keeps_concurrently_completed_audit(self) -> None:
        session_id, audit_id = self._auditing_session()
        with session_scope() as db:
            control = audit_repo.create_control_intent(
                db,
                session_id=session_id,
                audit_id=audit_id,
                owner_email=OWNER,
                request_id=new_request_id(),
                action=Action.cancel_audit.value,
                now_iso=NOW_ISO,
            )
            control_id = control.id
        # 模拟 closing Run 在取消意图落库后、对账前把审计写成 completed。
        with session_scope() as db:
            audit = audit_repo.get_audit(db, audit_id)
            audit_repo.update_audit(
                db,
                audit,
                now_iso=NOW_ISO,
                status=AuditStatus.completed,
                end_reason=EndReason.completed,
            )
            session = session_repo.require_session(db, session_id, owner_email=OWNER)
            session_repo.touch_session(
                db,
                session,
                now_iso=NOW_ISO,
                phase=SessionPhase.audit_completed,
                active_run_id=None,
            )
        with session_scope() as db:
            reconcile_control_intents(db, now_iso=NOW_ISO, now_epoch=NOW_EPOCH)
        with session_scope() as db:
            audit = audit_repo.get_audit(db, audit_id)
            self.assertEqual(audit.status, AuditStatus.completed.value, "取消不得覆盖 completed")
            control = audit_repo.get_control(db, control_id)
            self.assertEqual(control.status, ControlStatus.applied.value)
            session = session_repo.require_session(db, session_id, owner_email=OWNER)
            self.assertEqual(
                session.phase,
                SessionPhase.audit_completed.value,
                "并发完成时不得把会话阶段误推回 brainstorming",
            )

    # -- 3. closing Run 原子认领 ------------------------------------------- #
    def test_claim_control_for_closing_is_exclusive(self) -> None:
        session_id, audit_id = self._auditing_session()
        with session_scope() as db:
            control = audit_repo.create_control_intent(
                db,
                session_id=session_id,
                audit_id=audit_id,
                owner_email=OWNER,
                request_id=new_request_id(),
                action=Action.end_audit.value,
                now_iso=NOW_ISO,
            )
            control_id = control.id
            first = _claim_control_for_closing(
                db, control, run_id="run-claim-first", now_iso=NOW_ISO
            )
            second = _claim_control_for_closing(
                db, control, run_id="run-claim-second", now_iso=NOW_ISO
            )
            self.assertTrue(first)
            self.assertFalse(second, "同一控制意图只能被认领一次")
        with session_scope() as db:
            control = audit_repo.get_control(db, control_id)
            self.assertEqual(control.related_run_id, "run-claim-first")

    # -- 4. 对账只建一个 closing Run，且 request_id 确定 ------------------- #
    def test_reconcile_creates_single_closing_run_with_deterministic_request_id(self) -> None:
        session_id, audit_id = self._auditing_session()
        with session_scope() as db:
            control = audit_repo.create_control_intent(
                db,
                session_id=session_id,
                audit_id=audit_id,
                owner_email=OWNER,
                request_id=new_request_id(),
                action=Action.end_audit.value,
                now_iso=NOW_ISO,
            )
            control_id = control.id
        with session_scope() as db:
            reconcile_control_intents(db, now_iso=NOW_ISO, now_epoch=NOW_EPOCH)
        with session_scope() as db:
            reconcile_control_intents(db, now_iso=NOW_ISO, now_epoch=NOW_EPOCH)
        with session_scope() as db:
            control = audit_repo.get_control(db, control_id)
            self.assertEqual(control.status, ControlStatus.scheduled.value)
            self.assertIsNotNone(control.related_run_id)
            closing = run_repo.get_run(db, control.related_run_id)
            self.assertEqual(closing.action, Action.end_audit.value)
            self.assertEqual(
                closing.request_id,
                f"control:{control_id}",
                "closing Run 的 request_id 必须是确定性的，重复对账不得再建一个",
            )
            runs = [
                run
                for run in run_repo.list_session_runs(db, session_id, limit=50)
                if run.action == Action.end_audit.value
            ]
            self.assertEqual(len(runs), 1, "一次结束只允许一个 closing Run")
            audit = audit_repo.get_audit(db, audit_id)
            self.assertEqual(audit.status, AuditStatus.closing.value)
            self.assertEqual(audit.end_reason, EndReason.user_ended.value)
            self.assertEqual(audit.closing_control_id, control_id)

    # -- 5. 结束意图待处理时拒绝新回答 ------------------------------------- #
    def test_answer_rejected_while_end_intent_pending(self) -> None:
        session_id, audit_id = self._auditing_session()
        with session_scope() as db:
            audit = audit_repo.get_audit(db, audit_id)
            question = audit_repo.add_question(
                db,
                audit,
                ordinal=1,
                dimension="problem_validity",
                issue_refs=[],
                question_text="目标用户是否真的遇到这个痛点？",
                now_iso=NOW_ISO,
            )
            audit_repo.create_control_intent(
                db,
                session_id=session_id,
                audit_id=audit_id,
                owner_email=OWNER,
                request_id=new_request_id(),
                action=Action.end_audit.value,
                now_iso=NOW_ISO,
            )
            question_id = question.id
            self.assertEqual(question.assessment, Assessment.awaiting_answer.value)
        with self.assertRaises(AppError) as ctx:
            self.submit(
                session_id,
                Action.answer_audit,
                {
                    "audit_id": audit_id,
                    "question_id": question_id,
                    "answer": "访谈过 12 位项目经理，8 位提到每周五手工汇总。",
                },
            )
        self.assertEqual(ctx.exception.code, ErrorCode.INVALID_REQUEST)
        self.assertIn("正在结束", ctx.exception.message)


if __name__ == "__main__":
    unittest.main()
