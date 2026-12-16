"""``workflows.audit`` 回答入口用例（从 ``test_audit_workflow`` 拆出）。

共享基线 ``AuditWorkflowTestCase`` / ``FakeLLM`` / payload 工厂仍在
``tests/test_audit_workflow.py``。"""
from __future__ import annotations

import unittest

from repositories import session_repo
from tests.test_audit_workflow import (
    AUDIT_DIMENSIONS,
    AUDIT_QUESTION_HARD_LIMIT,
    AUDIT_QUESTION_TARGET,
    Assessment,
    AuditStatus,
    AuditWorkflowTestCase,
    C,
    ErrorCode,
    FakeLLM,
    LLMAuthError,
    LLMOutputInvalidError,
    OWNER,
    RunStatus,
    SessionPhase,
    SimpleNamespace,
    WORKER,
    _answer_payload,
    _report_payload,
    audit_workflow,
    command_service,
    new_id,
    run_repo,
    time,
)


class AuditAnswerTests(AuditWorkflowTestCase):
    async def test_answer_records_assessment_and_next_question(self) -> None:
        audit_id = self.create_audit(status=AuditStatus.active)
        question_id, answer_id = self.add_question(
            audit_id, ordinal=1, dimension=AUDIT_DIMENSIONS[0], answer="给独立设计师用"
        )
        run_id, lease_epoch = self.create_run(
            action="answer_audit", audit_id=audit_id, question_id=question_id
        )
        llm = FakeLLM({audit_workflow.PURPOSE_ANSWER: [_answer_payload()]})
        ctx = self.make_ctx(
            run_id, llm=llm, current_message_id=answer_id, task_kind=C.TaskKind.audit_answer
        )

        outcome = await audit_workflow.run_audit_answer(ctx)
        self.assertEqual(outcome.status, RunStatus.succeeded)
        self.commit_outcome(run_id, lease_epoch, outcome)

        audit = self.reload_audit(audit_id)
        self.assertEqual(audit.status, AuditStatus.active.value)
        self.assertEqual(int(audit.question_count), 2)
        self.assertEqual(int(audit.audit_version), 2)

        answered = self.question(audit_id, question_id)
        self.assertEqual(answered.assessment, Assessment.gap.value)
        self.assertEqual(answered.rationale, "目前缺少真实用户数据")

        rows = self.questions(audit_id)
        self.assertEqual([int(row.ordinal) for row in rows], [1, 2])
        self.assertEqual(rows[1].question_text, "如果只做一个功能，先做哪个？")
        self.assertEqual(audit.active_question_id, rows[1].id)
        self.assertEqual(rows[1].question_message_id, outcome.messages[0].message_id)

        revisions = self.report_revisions(audit_id)
        self.assertEqual(revisions, [], "中途不应产生报告修订")

        assessment_revisions = self.assessment_revisions(audit_id)
        self.assertEqual(len(assessment_revisions), 1, "评估必须留下不可覆盖的修订记录")
        revision = assessment_revisions[0]
        self.assertEqual(revision.question_id, question_id)
        self.assertEqual(revision.origin, "model")
        self.assertEqual(int(revision.audit_version), 2)
        import json

        self.assertEqual(json.loads(revision.before_json)["assessment"], "awaiting_answer")
        self.assertEqual(json.loads(revision.after_json)["assessment"], "gap")

        events = self.audit_events(run_id)
        self.assertEqual(events[-1]["status"], AuditStatus.active.value)
        self.assertEqual(events[-1]["question_count"], 2)
        self.assertEqual(events[-1]["ordinal"], 2)
        self.assertEqual(events[-1]["assessment"], "gap", "事件需带上本次评估结果")
        self.assertEqual(self.session_row().phase, SessionPhase.auditing.value)
        self.assert_no_product_state_change(outcome)

    async def test_answer_supported_stays_supported_with_valid_evidence(self) -> None:
        evidence_id = self.add_evidence()
        audit_id = self.create_audit(status=AuditStatus.active)
        question_id, answer_id = self.add_question(
            audit_id, ordinal=1, dimension=AUDIT_DIMENSIONS[0], answer="用户访谈里已经确认过"
        )
        run_id, lease_epoch = self.create_run(
            action="answer_audit", audit_id=audit_id, question_id=question_id
        )
        llm = FakeLLM(
            {
                audit_workflow.PURPOSE_ANSWER: [
                    _answer_payload(
                        assessment="supported",
                        rationale="访谈证据支持这个判断",
                        evidence_refs=[evidence_id],
                    )
                ]
            }
        )
        ctx = self.make_ctx(
            run_id, llm=llm, current_message_id=answer_id, task_kind=C.TaskKind.audit_answer
        )

        outcome = await audit_workflow.run_audit_answer(ctx)
        self.commit_outcome(run_id, lease_epoch, outcome)

        answered = self.question(audit_id, question_id)
        self.assertEqual(answered.assessment, Assessment.supported.value)
        self.assertEqual(answered.rationale, "访谈证据支持这个判断")
        import json

        self.assertEqual(json.loads(answered.evidence_refs_json), [evidence_id])

    async def test_answer_supported_without_evidence_is_downgraded(self) -> None:
        audit_id = self.create_audit(status=AuditStatus.active)
        question_id, answer_id = self.add_question(
            audit_id, ordinal=1, dimension=AUDIT_DIMENSIONS[0], answer="我觉得挺有需求的"
        )
        run_id, lease_epoch = self.create_run(
            action="answer_audit", audit_id=audit_id, question_id=question_id
        )
        llm = FakeLLM(
            {
                audit_workflow.PURPOSE_ANSWER: [
                    _answer_payload(assessment="supported", rationale="我觉得挺有需求")
                ]
            }
        )
        ctx = self.make_ctx(
            run_id, llm=llm, current_message_id=answer_id, task_kind=C.TaskKind.audit_answer
        )

        outcome = await audit_workflow.run_audit_answer(ctx)
        self.assertTrue(
            any("降级" in warning for warning in outcome.warnings),
            f"应记录降级 warning，实际 {outcome.warnings}",
        )
        self.commit_outcome(run_id, lease_epoch, outcome)

        answered = self.question(audit_id, question_id)
        self.assertEqual(answered.assessment, Assessment.needs_clarification.value)

    async def test_answer_at_hard_limit_closes_and_never_asks_nineteenth(self) -> None:
        audit_id = self.create_audit(status=AuditStatus.active)
        for ordinal in range(1, AUDIT_QUESTION_HARD_LIMIT):
            self.add_question(
                audit_id,
                ordinal=ordinal,
                dimension=AUDIT_DIMENSIONS[(ordinal - 1) % len(AUDIT_DIMENSIONS)],
                answer="已回答",
                assessment=Assessment.gap,
            )
        question_id, answer_id = self.add_question(
            audit_id,
            ordinal=AUDIT_QUESTION_HARD_LIMIT,
            dimension=AUDIT_DIMENSIONS[0],
            answer="最后一问的回答",
        )
        run_id, lease_epoch = self.create_run(
            action="answer_audit", audit_id=audit_id, question_id=question_id
        )
        llm = FakeLLM(
            {
                audit_workflow.PURPOSE_ANSWER: [_answer_payload(next_question=None)],
                audit_workflow.PURPOSE_REPORT: [_report_payload()],
            }
        )
        ctx = self.make_ctx(
            run_id, llm=llm, current_message_id=answer_id, task_kind=C.TaskKind.audit_answer
        )

        outcome = await audit_workflow.run_audit_answer(ctx)
        self.assertEqual(outcome.status, RunStatus.succeeded)
        self.commit_outcome(run_id, lease_epoch, outcome)

        audit = self.reload_audit(audit_id)
        self.assertEqual(audit.status, AuditStatus.completed.value)
        self.assertEqual(int(audit.question_count), AUDIT_QUESTION_HARD_LIMIT)
        self.assertEqual(int(audit.audit_version), 2)
        self.assertIsNone(audit.active_question_id)
        self.assertIn("审计已完成", outcome.messages[0].content)

        rows = self.questions(audit_id)
        self.assertEqual(len(rows), AUDIT_QUESTION_HARD_LIMIT)
        self.assertNotIn(AUDIT_QUESTION_HARD_LIMIT + 1, [int(row.ordinal) for row in rows])

        revisions = self.report_revisions(audit_id)
        self.assertEqual(len(revisions), 1)
        self.assertEqual(revisions[0].generated_by, "model")
        self.assertIsNotNone(audit.report_json)

        events = self.audit_events(run_id)
        self.assertEqual(events[-1]["status"], AuditStatus.completed.value)
        self.assertEqual(self.session_row().phase, SessionPhase.audit_completed.value)
        self.assert_no_product_state_change(outcome)

    async def test_answer_at_question_target_closes_audit(self) -> None:
        """六个维度各问一次且都已定论时，第 6 题回答后收尾（有缺口则继续追问）。"""

        audit_id = self.create_audit(status=AuditStatus.active)
        for ordinal in range(1, AUDIT_QUESTION_TARGET):
            self.add_question(
                audit_id,
                ordinal=ordinal,
                dimension=AUDIT_DIMENSIONS[(ordinal - 1) % len(AUDIT_DIMENSIONS)],
                answer="已回答",
                assessment=Assessment.not_applicable,
            )
        question_id, answer_id = self.add_question(
            audit_id,
            ordinal=AUDIT_QUESTION_TARGET,
            dimension=AUDIT_DIMENSIONS[5],
            answer="第 6 问的回答",
        )
        run_id, lease_epoch = self.create_run(
            action="answer_audit", audit_id=audit_id, question_id=question_id
        )
        llm = FakeLLM(
            {
                audit_workflow.PURPOSE_ANSWER: [
                    _answer_payload(
                        assessment="not_applicable",
                        rationale="该维度本次不适用",
                        next_question=None,
                    )
                ],
                audit_workflow.PURPOSE_REPORT: [
                    LLMOutputInvalidError("bad"),
                    LLMOutputInvalidError("bad again"),
                ],
            }
        )
        ctx = self.make_ctx(
            run_id, llm=llm, current_message_id=answer_id, task_kind=C.TaskKind.audit_answer
        )

        outcome = await audit_workflow.run_audit_answer(ctx)
        self.commit_outcome(run_id, lease_epoch, outcome)

        audit = self.reload_audit(audit_id)
        self.assertEqual(audit.status, AuditStatus.completed.value)
        self.assertEqual(int(audit.question_count), AUDIT_QUESTION_TARGET)
        revisions = self.report_revisions(audit_id)
        self.assertEqual(len(revisions), 1)
        self.assertEqual(
            revisions[0].generated_by,
            "fallback",
            "模型两次非法输出时应使用确定性有限总结",
        )
        report = __import__("json").loads(audit.report_json)
        self.assertTrue(report["limitations"])
        self.assertTrue(report["summary"], "兜底报告也必须有摘要（结构化计数）")
        self.assertIn("结构化审计记录", report["summary"])
        self.assertEqual(report["generated_by"], "fallback")

    async def test_answer_failure_marks_pending_continuation(self) -> None:
        audit_id = self.create_audit(status=AuditStatus.active)
        question_id, answer_id = self.add_question(
            audit_id, ordinal=1, dimension=AUDIT_DIMENSIONS[0], answer="一个回答"
        )
        run_id, lease_epoch = self.create_run(
            action="answer_audit", audit_id=audit_id, question_id=question_id
        )
        llm = FakeLLM(
            {
                audit_workflow.PURPOSE_ANSWER: [
                    LLMOutputInvalidError("bad"),
                    LLMOutputInvalidError("bad again"),
                ]
            }
        )
        ctx = self.make_ctx(
            run_id, llm=llm, current_message_id=answer_id, task_kind=C.TaskKind.audit_answer
        )

        outcome = await audit_workflow.run_audit_answer(ctx)
        self.assertEqual(outcome.status, RunStatus.failed)
        self.assertEqual(outcome.error_code, ErrorCode.MODEL_OUTPUT_INVALID)
        self.commit_outcome(run_id, lease_epoch, outcome)

        audit = self.reload_audit(audit_id)
        self.assertEqual(audit.status, AuditStatus.active.value)
        self.assertEqual(int(audit.pending_continuation), 1)
        self.assertIsNone(audit.active_question_id)
        self.assertEqual(int(audit.question_count), 1)
        self.assertEqual(
            self.question(audit_id, question_id).assessment,
            Assessment.awaiting_answer.value,
            "评估失败不得改写已提交回答",
        )
        self.assertEqual(self.session_row().phase, SessionPhase.auditing.value)

    async def test_answer_replays_after_transport_failure_via_retry(self) -> None:
        """回答步骤传输失败后「重试该步骤」：重新评估同一问题（P1-1 恢复路径）。

        失败 apply 只标记 pending_continuation、不推进 audit_version；retry_run
        建子 Run 时继承 question_id，重放才能读到已提交的回答。
        """

        audit_id = self.create_audit(status=AuditStatus.active)
        question_id, answer_id = self.add_question(
            audit_id, ordinal=1, dimension=AUDIT_DIMENSIONS[0], answer="一个回答"
        )
        run_id, lease_epoch = self.create_run(
            action="answer_audit", audit_id=audit_id, question_id=question_id
        )
        llm = FakeLLM(
            {audit_workflow.PURPOSE_ANSWER: [LLMAuthError("上游 401：API Key 无效")]}
        )
        ctx = self.make_ctx(
            run_id, llm=llm, current_message_id=answer_id, task_kind=C.TaskKind.audit_answer
        )

        failed = await audit_workflow.run_audit_answer(ctx)
        self.assertEqual(failed.status, RunStatus.failed)
        self.assertEqual(failed.error_code, LLMAuthError.code)
        self.commit_outcome(run_id, lease_epoch, failed)

        audit = self.reload_audit(audit_id)
        self.assertEqual(audit.status, AuditStatus.active.value)
        self.assertEqual(int(audit.pending_continuation), 1)
        self.assertEqual(int(audit.audit_version), 1, "失败不得推进 audit_version")

        receipt = command_service.retry_run(
            self.db,
            owner_email=OWNER,
            run_id=run_id,
            request_id=new_id(),
        )
        self.db.commit()
        claimed = run_repo.claim_next_run(
            self.db, worker_id=WORKER, now_epoch=int(time.time()), lease_seconds=30
        )
        self.assertIsNotNone(claimed)
        self.db.commit()
        self.assertEqual(str(claimed.id), receipt.run_id)
        self.assertEqual(
            str(run_repo.get_run(self.db, str(claimed.id)).question_id),
            question_id,
            "重试子 Run 必须继承父 Run 绑定的审计问题",
        )

        replay_llm = FakeLLM({audit_workflow.PURPOSE_ANSWER: [_answer_payload()]})
        replay_ctx = self.make_ctx(
            str(claimed.id),
            llm=replay_llm,
            current_message_id=answer_id,
            task_kind=C.TaskKind.audit_answer,
        )
        outcome = await audit_workflow.run_audit_answer(replay_ctx)
        self.assertEqual(outcome.status, RunStatus.succeeded)
        self.commit_outcome(str(claimed.id), int(claimed.lease_epoch), outcome)

        audit = self.reload_audit(audit_id)
        self.assertEqual(audit.status, AuditStatus.active.value)
        self.assertEqual(int(audit.pending_continuation), 0)
        self.assertEqual(int(audit.audit_version), 2)
        self.assertEqual(self.question(audit_id, question_id).assessment, Assessment.gap.value)
        self.assertEqual(self.session_row().phase, SessionPhase.auditing.value)

    async def test_answer_in_closing_only_records_assessment(self) -> None:
        """审计已进入 closing 时，在途答题 Run 只落评估：不追问、不生成报告、不发消息。"""

        audit_id = self.create_audit(status=AuditStatus.closing)
        question_id, answer_id = self.add_question(
            audit_id, ordinal=1, dimension=AUDIT_DIMENSIONS[0], answer="一个回答"
        )
        run_id, lease_epoch = self.create_run(
            action="answer_audit", audit_id=audit_id, question_id=question_id
        )
        llm = FakeLLM(
            {audit_workflow.PURPOSE_ANSWER: [_answer_payload(next_question=None)]}
        )
        ctx = self.make_ctx(
            run_id, llm=llm, current_message_id=answer_id, task_kind=C.TaskKind.audit_answer
        )

        phase_before = self.session_row().phase
        outcome = await audit_workflow.run_audit_answer(ctx)
        self.assertEqual(outcome.status, RunStatus.succeeded)
        self.assertEqual(outcome.session_phase, None, "closing 中不得宣告审计完成")
        self.commit_outcome(run_id, lease_epoch, outcome)

        audit = self.reload_audit(audit_id)
        self.assertEqual(audit.status, AuditStatus.closing.value, "closing 状态保持，等 closing Run 收尾")
        self.assertEqual(int(audit.audit_version), 2, "评估落库 bump 版本")
        self.assertEqual(self.question(audit_id, question_id).assessment, Assessment.gap.value)
        self.assertEqual(len(self.questions(audit_id)), 1, "closing 中不得追加下一问")
        self.assertEqual(self.report_revisions(audit_id), [], "closing 中不得生成报告")
        messages = session_repo.list_messages(self.db, self.session.id)
        self.assertEqual(len(messages), 2, "只保留既有提问与回答消息，closing 不追加审计消息")
        self.assertEqual(self.session_row().phase, phase_before, "closing 中只落评估，不改会话阶段")

    async def test_answer_reads_question_id_from_run_row_when_ctx_lacks_it(self) -> None:
        """Run 恢复路径下 ctx.run 可能是过期快照，需回落到 Run 行里的 question_id。"""

        audit_id = self.create_audit(status=AuditStatus.active)
        question_id, answer_id = self.add_question(
            audit_id, ordinal=1, dimension=AUDIT_DIMENSIONS[0], answer="用户是独立设计师"
        )
        run_id, lease_epoch = self.create_run(
            action="answer_audit", audit_id=audit_id, question_id=question_id
        )
        llm = FakeLLM({audit_workflow.PURPOSE_ANSWER: [_answer_payload()]})
        ctx = self.make_ctx(
            run_id, llm=llm, current_message_id=answer_id, task_kind=C.TaskKind.audit_answer
        )
        stale = SimpleNamespace(**{**vars(ctx.run), "question_id": None})
        ctx.run = stale
        self.assertIsNone(getattr(ctx.run, "question_id", None))

        outcome = await audit_workflow.run_audit_answer(ctx)
        self.assertEqual(outcome.status, RunStatus.succeeded)
        self.commit_outcome(run_id, lease_epoch, outcome)

        answered = self.question(audit_id, question_id)
        self.assertEqual(answered.assessment, Assessment.gap.value)
        self.assertEqual(int(self.reload_audit(audit_id).question_count), 2)

    async def test_answer_without_question_id_fails(self) -> None:
        audit_id = self.create_audit(status=AuditStatus.active)
        run_id, lease_epoch = self.create_run(action="answer_audit", audit_id=audit_id)
        llm = FakeLLM()
        ctx = self.make_ctx(run_id, llm=llm, task_kind=C.TaskKind.audit_answer)

        outcome = await audit_workflow.run_audit_answer(ctx)
        self.assertEqual(outcome.status, RunStatus.failed)
        self.assertEqual(outcome.error_code, ErrorCode.INVALID_REQUEST)
        self.commit_outcome(run_id, lease_epoch, outcome)
        self.assertEqual(self.reload_audit(audit_id).status, AuditStatus.active.value)

    async def test_answer_rejects_unknown_question(self) -> None:
        audit_id = self.create_audit(status=AuditStatus.active)
        run_id, lease_epoch = self.create_run(
            action="answer_audit", audit_id=audit_id, question_id="missing-question"
        )
        llm = FakeLLM()
        ctx = self.make_ctx(run_id, llm=llm, task_kind=C.TaskKind.audit_answer)

        outcome = await audit_workflow.run_audit_answer(ctx)
        self.assertEqual(outcome.status, RunStatus.failed)
        self.assertEqual(outcome.error_code, ErrorCode.NOT_FOUND)
        self.commit_outcome(run_id, lease_epoch, outcome)
        self.assertEqual(self.run_row(run_id).status, RunStatus.failed.value)


if __name__ == "__main__":
    unittest.main()
