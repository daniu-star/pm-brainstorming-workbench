"""``workflows.audit`` 报告入口测试（从 ``test_audit_workflow`` 拆出，控制单文件行数）。

覆盖 ``run_audit_report``：只读结构化记录；模型不可用 → 确定性「有限总结」并标
``generated_by="fallback"`` / limitations；``closing`` 完成 → ``completed``；
取消请求优先、不写报告。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from core.llm_client import (  # noqa: E402
    LLMAuthError,
    LLMOutputInvalidError,
    LLMResult,
    LLMUsage,
)
from domain import contracts as C  # noqa: E402
from domain.contracts import (  # noqa: E402
    AUDIT_DIMENSIONS,
    AUDIT_QUESTION_HARD_LIMIT,
    AUDIT_QUESTION_TARGET,
    Assessment,
    AuditStatus,
    DimensionState,
    EndReason,
    EventType,
    MessageStage,
    RoleCode,
    RunStatus,
    SenderKind,
    SessionPhase,
    new_id,
    utc_now_iso,
)
from domain.errors import AppError, ErrorCode  # noqa: E402
from repositories import audit_repo, database, run_repo, session_repo  # noqa: E402
from repositories.database import (  # noqa: E402
    AuditAssessmentRevisionRow,
    AuditQuestionRow,
    MessageRow,
)
from services import command_service  # noqa: E402
from services.command_service import apply_outcome  # noqa: E402
from tests.test_audit_workflow import (  # noqa: E402
    COMPLETION_TOKENS,
    OWNER,
    PROMPT_TOKENS,
    WORKER,
    AuditWorkflowTestCase,
    FakeLLM,
    _answer_payload,
    _report_payload,
)
from workflows import audit as audit_workflow  # noqa: E402


# --------------------------------------------------------------------------- #
# 入口：报告
# --------------------------------------------------------------------------- #


class AuditReportTests(AuditWorkflowTestCase):
    def seed_closing_audit(self) -> tuple[str, str]:
        """建一个处于 closing、且有结构化评估记录的审计。"""

        audit_id = self.create_audit(status=AuditStatus.active)
        self.add_question(
            audit_id,
            ordinal=1,
            dimension=AUDIT_DIMENSIONS[0],
            answer="有真实用户访谈",
            assessment=Assessment.supported,
            rationale="访谈证据支持",
        )
        self.add_question(
            audit_id,
            ordinal=2,
            dimension=AUDIT_DIMENSIONS[1],
            answer="还没验证",
            assessment=Assessment.gap,
            rationale="缺少可用性测试",
        )
        audit = audit_repo.require_audit(self.db, audit_id, owner_email=OWNER)
        audit_repo.update_audit(
            self.db,
            audit,
            now_iso=utc_now_iso(),
            status=AuditStatus.closing,
            end_reason=EndReason.completed,
            close_requested=1,
        )
        self.db.commit()
        return audit_id, "closing"

    async def test_report_generates_from_structured_records(self) -> None:
        audit_id, _ = self.seed_closing_audit()
        run_id, lease_epoch = self.create_run(action="end_audit", audit_id=audit_id)
        llm = FakeLLM({audit_workflow.PURPOSE_REPORT: [_report_payload()]})
        ctx = self.make_ctx(run_id, llm=llm, task_kind=C.TaskKind.audit_report)

        outcome = await audit_workflow.run_audit_report(ctx)
        self.assertEqual(outcome.status, RunStatus.succeeded)
        self.assertEqual(outcome.session_phase, SessionPhase.audit_completed)
        self.assert_no_product_state_change(outcome)
        self.commit_outcome(run_id, lease_epoch, outcome)

        audit = self.reload_audit(audit_id)
        self.assertEqual(audit.status, AuditStatus.completed.value)
        self.assertEqual(int(audit.audit_version), 2)
        self.assertIsNone(audit.active_question_id)
        report = __import__("json").loads(audit.report_json)
        self.assertEqual(report["generated_by"], "model")
        self.assertEqual(report["question_count"], 2)
        self.assertEqual(int(report["product_version"]), 1)
        self.assertIn("技术路线清晰", report["supported_points"])
        self.assertEqual(
            report["summary"],
            "整体判断：方向可行，但用户证据仍需补齐。",
            "模型给的摘要必须原样落库（第 18 批：之前被丢弃）",
        )
        # round155：报告带上生成元数据（提示词版本 / 温度 / 来源摘要），可追溯可复现。
        meta = report.get("report_meta") or {}
        self.assertEqual(meta.get("prompt_version"), "audit-report-v1")
        self.assertEqual(meta.get("temperature"), 0.2)
        self.assertTrue(meta.get("input_digest"), "必须记录生成时的来源摘要")
        self.assertEqual(meta.get("annotation_source"), "generation")
        self.assertTrue(meta.get("generated_at"))

        revisions = self.report_revisions(audit_id)
        self.assertEqual(len(revisions), 1)
        self.assertEqual(revisions[0].generated_by, "model")
        self.assertEqual(self.session_row().phase, SessionPhase.audit_completed.value)

    async def test_report_marks_numbers_absent_from_sources(self) -> None:
        """报告正文里的数字也要能回到来源（第 28 批）：12/6 可追溯，2/66 标注未验证。"""

        audit_id = self.create_audit(status=AuditStatus.active)
        self.add_question(
            audit_id,
            ordinal=1,
            dimension=AUDIT_DIMENSIONS[0],
            answer="访谈了 12 家客户，他们原来的对账耗时是每周 6 小时",
            assessment=Assessment.supported,
            rationale="访谈证据支持",
        )
        audit = audit_repo.require_audit(self.db, audit_id, owner_email=OWNER)
        audit_repo.update_audit(
            self.db,
            audit,
            now_iso=utc_now_iso(),
            status=AuditStatus.closing,
            end_reason=EndReason.completed,
            close_requested=1,
        )
        self.db.commit()

        run_id, lease_epoch = self.create_run(action="end_audit", audit_id=audit_id)
        llm = FakeLLM(
            {
                audit_workflow.PURPOSE_REPORT: [
                    _report_payload(
                        supported=["对账时间从每周 6 小时降到 2 小时，节省 66%"],
                        summary="结论：12 家客户的访谈支持方向可行，2 小时目标需再验证。",
                    )
                ]
            }
        )
        ctx = self.make_ctx(run_id, llm=llm, task_kind=C.TaskKind.audit_report)
        outcome = await audit_workflow.run_audit_report(ctx)
        self.assertEqual(outcome.status, RunStatus.succeeded)
        self.commit_outcome(run_id, lease_epoch, outcome)

        audit = self.reload_audit(audit_id)
        report = __import__("json").loads(audit.report_json)
        self.assertEqual(report["generated_by"], "model")
        unverified = report["unverified_numbers"]
        self.assertEqual(unverified[:2], ["2", "66"], "只出现在模型文字里的数字必须标注")
        self.assertIn("5", unverified, "建议实验里的「5 个用户」同样是模型给的数字，也要标")
        self.assertNotIn("12", unverified, "12 出现在用户回答里（可追溯），不能误标")
        self.assertNotIn("6", unverified, "6 出现在用户回答里（可追溯），不能误标")
        self.assertTrue(report["verification_suggestion"])
        self.assertIn("未验证数字", report["verification_suggestion"])
        self.assertTrue(
            any("未验证数字" in warning for warning in outcome.warnings),
            "标注同时要进 warnings，便于前端提示与日志排查",
        )

    async def test_report_falls_back_when_model_unavailable(self) -> None:
        audit_id, _ = self.seed_closing_audit()
        run_id, lease_epoch = self.create_run(action="end_audit", audit_id=audit_id)
        llm = FakeLLM(
            {
                audit_workflow.PURPOSE_REPORT: [
                    LLMOutputInvalidError("bad"),
                    LLMOutputInvalidError("bad again"),
                ]
            }
        )
        ctx = self.make_ctx(run_id, llm=llm, task_kind=C.TaskKind.audit_report)

        outcome = await audit_workflow.run_audit_report(ctx)
        self.commit_outcome(run_id, lease_epoch, outcome)

        audit = self.reload_audit(audit_id)
        self.assertEqual(audit.status, AuditStatus.completed.value)
        report = __import__("json").loads(audit.report_json)
        self.assertEqual(report["generated_by"], "fallback")
        self.assertTrue(report["limitations"])
        self.assertTrue(report["dimension_states"])
        revisions = self.report_revisions(audit_id)
        self.assertEqual(revisions[0].generated_by, "fallback")
        self.assertTrue(any("有限总结" in warning for warning in outcome.warnings))

    async def test_report_cancel_takes_priority_over_generation(self) -> None:
        audit_id, _ = self.seed_closing_audit()
        run_id, lease_epoch = self.create_run(action="end_audit", audit_id=audit_id)
        with database.session_scope() as db:
            command_service.cancel_run(db, owner_email=OWNER, run_id=run_id)
        llm = FakeLLM({audit_workflow.PURPOSE_REPORT: [_report_payload()]})
        ctx = self.make_ctx(run_id, llm=llm, task_kind=C.TaskKind.audit_report)

        outcome = await audit_workflow.run_audit_report(ctx)
        self.assertEqual(outcome.status, RunStatus.succeeded)
        self.assertTrue(any("取消" in warning for warning in outcome.warnings))
        self.commit_outcome(run_id, lease_epoch, outcome)

        self.assertEqual(llm.calls, [], "取消时不调用模型")
        audit = self.reload_audit(audit_id)
        self.assertEqual(audit.status, AuditStatus.closing.value)
        self.assertEqual(self.report_revisions(audit_id), [])
        self.assertEqual(self.run_row(run_id).status, RunStatus.cancelled.value)

    async def test_report_is_idempotent_when_already_completed(self) -> None:
        audit_id = self.create_audit(status=AuditStatus.completed)
        self.add_question(
            audit_id,
            ordinal=1,
            dimension=AUDIT_DIMENSIONS[0],
            answer="已回答",
            assessment=Assessment.gap,
        )
        run_id, lease_epoch = self.create_run(action="end_audit", audit_id=audit_id)
        llm = FakeLLM()
        ctx = self.make_ctx(run_id, llm=llm, task_kind=C.TaskKind.audit_report)

        outcome = await audit_workflow.run_audit_report(ctx)
        self.assertEqual(outcome.status, RunStatus.succeeded)
        self.assertTrue(any("不再重写" in warning for warning in outcome.warnings))
        self.commit_outcome(run_id, lease_epoch, outcome)

        self.assertEqual(llm.calls, [])
        self.assertEqual(self.report_revisions(audit_id), [])
        self.assertEqual(self.reload_audit(audit_id).status, AuditStatus.completed.value)

    async def test_report_recovers_from_failed_audit(self) -> None:
        audit_id = self.create_audit(status=AuditStatus.failed)
        self.add_question(
            audit_id,
            ordinal=1,
            dimension=AUDIT_DIMENSIONS[0],
            answer="已回答",
            assessment=Assessment.gap,
        )
        audit = audit_repo.require_audit(self.db, audit_id, owner_email=OWNER)
        audit_repo.update_audit(
            self.db, audit, now_iso=utc_now_iso(), end_reason=EndReason.failed
        )
        self.db.commit()
        run_id, lease_epoch = self.create_run(action="end_audit", audit_id=audit_id)
        llm = FakeLLM({audit_workflow.PURPOSE_REPORT: [_report_payload()]})
        ctx = self.make_ctx(run_id, llm=llm, task_kind=C.TaskKind.audit_report)

        outcome = await audit_workflow.run_audit_report(ctx)
        self.commit_outcome(run_id, lease_epoch, outcome)

        audit = self.reload_audit(audit_id)
        self.assertEqual(audit.status, AuditStatus.completed.value)
        # 只答了 1 题（< 3 题）后失败的审计恢复完成：结束原因按实际答数记 user_ended。
        self.assertEqual(audit.end_reason, EndReason.user_ended.value)

    async def test_report_failure_marks_closing_failure_and_recovers(self) -> None:
        """closing 阶段报告失败：落 failed + 错误码、保留草稿，再 start_audit 可恢复。"""

        audit_id, _ = self.seed_closing_audit()
        run_id, lease_epoch = self.create_run(action="end_audit", audit_id=audit_id)
        llm = FakeLLM({audit_workflow.PURPOSE_REPORT: [_report_payload()]})
        ctx = self.make_ctx(run_id, llm=llm, task_kind=C.TaskKind.audit_report)

        async def _boom(*_args: Any, **_kwargs: Any) -> Any:
            raise AppError(ErrorCode.MODEL_OUTPUT_INVALID, "报告生成失败")

        with mock.patch.object(audit_workflow, "_generate_report", new=_boom):
            outcome = await audit_workflow.run_audit_report(ctx)

        self.assertEqual(outcome.status, RunStatus.failed)
        self.assertEqual(outcome.error_code, ErrorCode.MODEL_OUTPUT_INVALID)
        self.assertEqual(outcome.session_phase, SessionPhase.auditing)
        self.assert_no_product_state_change(outcome)
        self.commit_outcome(run_id, lease_epoch, outcome)

        audit = self.reload_audit(audit_id)
        self.assertEqual(audit.status, AuditStatus.failed.value, "closing 失败应落 failed")
        # 错误码不是结束方式：end_reason 统一记 failed，错误码保留在失败 Run 的
        # error_code 上（恢复判据见 report_retryable_audit_for_session）。
        self.assertEqual(audit.end_reason, EndReason.failed.value)
        self.assertEqual(int(audit.audit_version), 1, "失败不得 bump audit_version")
        self.assertEqual(
            self.report_revisions(audit_id), [], "失败不得写报告修订"
        )
        self.assertEqual(self.session_row().phase, SessionPhase.auditing.value)

        # 再次 start_audit：应返回「待完成报告」回执，而不是新建审计、重置开场。
        session_id = self.session_row().id
        with database.session_scope() as db:
            session = session_repo.get_session(db, session_id)
            self.assertIsNotNone(session)
            command = C.CommandRequest(
                request_id=new_id(),
                action=C.Action.start_audit,
                payload={},
                expected_session_version=int(session.session_version),
            )
            recovery = command_service.submit_command(
                db,
                owner_email=OWNER,
                session_id=session_id,
                command=command,
            )
        self.assertEqual(recovery.audit_id, audit_id)
        self.assertIs(recovery.reused, True)
        self.assertIs(recovery.status, AuditStatus.failed)
        self.assertEqual(recovery.latest_run_id, run_id)
        self.assertEqual(
            self.reload_audit(audit_id).status, AuditStatus.failed.value, "不得重置开场"
        )

    async def test_stale_audit_version_skips_writes(self) -> None:
        audit_id, _ = self.seed_closing_audit()
        run_id, lease_epoch = self.create_run(
            action="end_audit", audit_id=audit_id, base_audit_version=99
        )
        llm = FakeLLM({audit_workflow.PURPOSE_REPORT: [_report_payload()]})
        ctx = self.make_ctx(run_id, llm=llm, task_kind=C.TaskKind.audit_report)

        outcome = await audit_workflow.run_audit_report(ctx)
        self.assertEqual(outcome.status, RunStatus.succeeded)
        self.commit_outcome(run_id, lease_epoch, outcome)

        audit = self.reload_audit(audit_id)
        self.assertEqual(audit.status, AuditStatus.closing.value, "过期版本不得写入")
        self.assertEqual(self.report_revisions(audit_id), [])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
