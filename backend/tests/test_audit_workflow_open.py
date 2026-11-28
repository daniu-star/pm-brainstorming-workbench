"""``workflows.audit`` 开场入口用例（从 ``test_audit_workflow`` 拆出）。

共享基线 ``AuditWorkflowTestCase`` / ``FakeLLM`` 仍在 ``tests/test_audit_workflow.py``。"""
from __future__ import annotations

import unittest

from tests.test_audit_workflow import (
    AUDIT_DIMENSIONS,
    Assessment,
    AuditStatus,
    AuditWorkflowTestCase,
    C,
    EndReason,
    ErrorCode,
    FakeLLM,
    LLMAuthError,
    LLMOutputInvalidError,
    MessageStage,
    OWNER,
    RoleCode,
    RunStatus,
    SessionPhase,
    WORKER,
    audit_workflow,
    command_service,
    database,
    new_id,
    run_repo,
    time,
)


class AuditOpenTests(AuditWorkflowTestCase):
    async def test_open_writes_first_question_and_activates_audit(self) -> None:
        audit_id = self.create_audit(status=AuditStatus.opening)
        run_id, lease_epoch = self.create_run(action="start_audit", audit_id=audit_id)
        llm = FakeLLM(
            {
                audit_workflow.PURPOSE_OPEN: [
                    {
                        "dimension": AUDIT_DIMENSIONS[0],
                        "question_text": "谁最需要这个工具？为什么？",
                        "issue_refs": [],
                        "evidence_refs": [],
                        "rationale": "先锁定问题真实性",
                    }
                ]
            }
        )
        ctx = self.make_ctx(run_id, llm=llm, task_kind=C.TaskKind.audit_open)

        outcome = await audit_workflow.run_audit_open(ctx)
        self.assertEqual(outcome.status, RunStatus.succeeded)
        self.assertEqual(outcome.session_phase, SessionPhase.auditing)
        self.assertIsNone(outcome.brief_status)
        self.assertEqual(len(outcome.messages), 1)
        self.assertTrue(
            outcome.messages[0].content.startswith("我们开始一次结构化的产品评审"),
            "开场消息需要确定性说明前缀",
        )
        self.assertIn("谁最需要这个工具？为什么？", outcome.messages[0].content)
        self.assert_no_product_state_change(outcome)

        self.commit_outcome(run_id, lease_epoch, outcome)

        audit = self.reload_audit(audit_id)
        self.assertEqual(audit.status, AuditStatus.active.value)
        self.assertEqual(int(audit.question_count), 1)
        self.assertEqual(int(audit.audit_version), 2)
        self.assertIsNotNone(audit.active_question_id)

        rows = self.questions(audit_id)
        self.assertEqual(len(rows), 1)
        self.assertEqual(int(rows[0].ordinal), 1)
        self.assertEqual(rows[0].dimension, AUDIT_DIMENSIONS[0])
        self.assertEqual(rows[0].question_text, "谁最需要这个工具？为什么？")
        self.assertEqual(rows[0].question_message_id, outcome.messages[0].message_id)
        self.assertEqual(rows[0].assessment, Assessment.awaiting_answer.value)

        message = [row for row in self.messages() if row.id == rows[0].question_message_id]
        self.assertEqual(len(message), 1)
        self.assertEqual(message[0].stage, MessageStage.audit.value)
        self.assertEqual(message[0].role_code, RoleCode.interviewer.value)

        events = self.audit_events(run_id)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["status"], AuditStatus.active.value)
        self.assertEqual(events[0]["question_count"], 1)
        self.assertEqual(events[0]["dimension"], AUDIT_DIMENSIONS[0])

        session = self.session_row()
        self.assertEqual(session.phase, SessionPhase.auditing.value)
        self.assertEqual(session.current_audit_id, audit_id)
        self.assertEqual(self.run_row(run_id).status, RunStatus.succeeded.value)

    async def test_open_is_idempotent_when_question_already_exists(self) -> None:
        audit_id = self.create_audit(status=AuditStatus.active)
        self.add_question(audit_id, ordinal=1, dimension=AUDIT_DIMENSIONS[0])
        run_id, lease_epoch = self.create_run(action="start_audit", audit_id=audit_id)
        llm = FakeLLM()
        ctx = self.make_ctx(run_id, llm=llm, task_kind=C.TaskKind.audit_open)

        outcome = await audit_workflow.run_audit_open(ctx)
        self.assertEqual(outcome.status, RunStatus.succeeded)
        self.assertEqual(llm.calls, [], "已有问题时不调用模型")
        self.assertTrue(any("不再重复执行" in warning for warning in outcome.warnings))

        before = len(self.messages())
        self.commit_outcome(run_id, lease_epoch, outcome)
        self.assertEqual(len(self.messages()), before)
        audit = self.reload_audit(audit_id)
        self.assertEqual(int(audit.question_count), 1)
        self.assertEqual(len(self.questions(audit_id)), 1)

    async def test_open_failure_marks_audit_failed_and_phase_back_to_brainstorming(
        self,
    ) -> None:
        audit_id = self.create_audit(status=AuditStatus.opening)
        run_id, lease_epoch = self.create_run(action="start_audit", audit_id=audit_id)
        llm = FakeLLM(
            {
                audit_workflow.PURPOSE_OPEN: [
                    LLMOutputInvalidError("bad json"),
                    LLMOutputInvalidError("bad json again"),
                ]
            }
        )
        ctx = self.make_ctx(run_id, llm=llm, task_kind=C.TaskKind.audit_open)

        outcome = await audit_workflow.run_audit_open(ctx)
        self.assertEqual(outcome.status, RunStatus.failed)
        self.assertEqual(outcome.error_code, ErrorCode.MODEL_OUTPUT_INVALID)
        self.assertEqual(len(llm.calls), 2, "非法输出只修复一次")
        self.assertIsNone(outcome.product_state)

        self.commit_outcome(run_id, lease_epoch, outcome)

        audit = self.reload_audit(audit_id)
        self.assertEqual(audit.status, AuditStatus.failed.value)
        self.assertEqual(audit.end_reason, EndReason.failed.value)
        self.assertEqual(int(audit.question_count), 0)
        self.assertEqual(self.questions(audit_id), [])
        self.assertEqual(self.session_row().phase, SessionPhase.brainstorming.value)
        self.assertEqual(self.run_row(run_id).status, RunStatus.failed.value)

    async def test_open_replays_after_transport_failure(self) -> None:
        """开场传输失败后重放同一审计：failed → opening → active。

        这是「重试开场」恢复路径的后端契约（P2-2）：失败审计不再返回
        「开场步骤不再重复执行」的 succeeded 空转结果，而是真的重建第 1 问。
        """

        audit_id = self.create_audit(status=AuditStatus.opening)
        run_id, lease_epoch = self.create_run(action="start_audit", audit_id=audit_id)
        llm = FakeLLM(
            {audit_workflow.PURPOSE_OPEN: [LLMAuthError("上游 401：API Key 无效")]}
        )
        ctx = self.make_ctx(run_id, llm=llm, task_kind=C.TaskKind.audit_open)

        failed = await audit_workflow.run_audit_open(ctx)
        self.assertEqual(failed.status, RunStatus.failed)
        self.commit_outcome(run_id, lease_epoch, failed)
        self.assertEqual(self.reload_audit(audit_id).status, AuditStatus.failed.value)

        # 真实恢复入口：「重试该步骤」= POST /runs/{id}/retry → retry_run 建子 Run，
        # 子 Run 复制父 Run 的 base_audit_version。失败 apply 不推进 audit_version，
        # 重试才不会被 RETRY_AUDIT_CONTEXT_CHANGED 拒绝。
        self.assertEqual(int(self.reload_audit(audit_id).audit_version), 1)
        receipt = command_service.retry_run(
            self.db,
            owner_email=OWNER,
            run_id=run_id,
            request_id=new_id(),
        )
        self.db.commit()
        self.assertNotEqual(receipt.run_id, run_id)
        claimed = run_repo.claim_next_run(
            self.db, worker_id=WORKER, now_epoch=int(time.time()), lease_seconds=30
        )
        self.assertIsNotNone(claimed)
        self.db.commit()
        replay_run, replay_lease = str(claimed.id), int(claimed.lease_epoch)
        self.assertEqual(replay_run, receipt.run_id)
        replay_llm = FakeLLM(
            {
                audit_workflow.PURPOSE_OPEN: [
                    {
                        "dimension": AUDIT_DIMENSIONS[0],
                        "question_text": "谁最需要这个工具？为什么？",
                        "issue_refs": [],
                        "evidence_refs": [],
                        "rationale": "先锁定问题真实性",
                    }
                ]
            }
        )
        replay_ctx = self.make_ctx(
            replay_run, llm=replay_llm, task_kind=C.TaskKind.audit_open
        )
        outcome = await audit_workflow.run_audit_open(replay_ctx)

        self.assertEqual(outcome.status, RunStatus.succeeded)
        self.assertEqual(len(replay_llm.calls), 1, "重放必须真的调用模型重建开场")
        self.assertFalse(
            any("不再重复执行" in warning for warning in outcome.warnings),
            "重放不应退化成 succeeded 警告",
        )
        self.commit_outcome(replay_run, replay_lease, outcome)

        audit = self.reload_audit(audit_id)
        self.assertEqual(audit.status, AuditStatus.active.value)
        self.assertEqual(int(audit.question_count), 1)
        self.assertIsNotNone(audit.active_question_id)
        rows = self.questions(audit_id)
        self.assertEqual(len(rows), 1)
        self.assertEqual(int(rows[0].ordinal), 1)
        self.assertEqual(self.session_row().phase, SessionPhase.auditing.value)
        self.assertEqual(self.run_row(replay_run).status, RunStatus.succeeded.value)

    async def test_open_uses_planned_dimension_when_model_disagrees(self) -> None:
        audit_id = self.create_audit(status=AuditStatus.opening)
        run_id, lease_epoch = self.create_run(action="start_audit", audit_id=audit_id)
        llm = FakeLLM(
            {
                audit_workflow.PURPOSE_OPEN: [
                    {
                        "dimension": AUDIT_DIMENSIONS[3],
                        "question_text": "商业闭环怎么走？",
                        "issue_refs": [],
                        "evidence_refs": [],
                        "rationale": "",
                    }
                ]
            }
        )
        ctx = self.make_ctx(run_id, llm=llm, task_kind=C.TaskKind.audit_open)

        outcome = await audit_workflow.run_audit_open(ctx)
        self.assertTrue(any("按计划维度" in warning for warning in outcome.warnings))
        self.commit_outcome(run_id, lease_epoch, outcome)

        rows = self.questions(audit_id)
        self.assertEqual(rows[0].dimension, AUDIT_DIMENSIONS[0])

    async def test_open_skips_writes_when_cancel_requested(self) -> None:
        audit_id = self.create_audit(status=AuditStatus.opening)
        run_id, lease_epoch = self.create_run(action="start_audit", audit_id=audit_id)
        with database.session_scope() as db:
            command_service.cancel_run(db, owner_email=OWNER, run_id=run_id)
        llm = FakeLLM()
        ctx = self.make_ctx(run_id, llm=llm, task_kind=C.TaskKind.audit_open)

        outcome = await audit_workflow.run_audit_open(ctx)
        self.assertEqual(llm.calls, [])
        self.assertEqual(outcome.status, RunStatus.succeeded)
        self.commit_outcome(run_id, lease_epoch, outcome)

        self.assertEqual(self.questions(audit_id), [])
        self.assertEqual(self.reload_audit(audit_id).status, AuditStatus.opening.value)
        self.assertEqual(self.run_row(run_id).status, RunStatus.cancelled.value)


if __name__ == "__main__":
    unittest.main()
