"""``workflows.audit`` 审计工作流的共享测试基线（从原单文件拆出后保留）。

本模块保留 ``AuditWorkflowTestCase`` / ``FakeLLM`` / ``_answer_payload`` /
``_report_payload`` 等被 ``test_audit_runner`` / ``test_round_regressions`` /
``test_audit_workflow_report`` 依赖的名字，以及维度计划、收尾判定等纯函数用例。
开场/回答/报告入口用例分别在 ``test_audit_workflow_open.py``、
``test_audit_workflow_answer.py``、``test_audit_workflow_report.py``。
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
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
from workflows import audit as audit_workflow  # noqa: E402

OWNER = "owner@example.com"
WORKER = "test-worker"
PROMPT_TOKENS = 120
COMPLETION_TOKENS = 60


# --------------------------------------------------------------------------- #
# 假 LLM
# --------------------------------------------------------------------------- #


def _llm_result(
    *,
    prompt: int = PROMPT_TOKENS,
    completion: int = COMPLETION_TOKENS,
) -> LLMResult:
    return LLMResult(
        text="ok",
        usage=LLMUsage(
            prompt_tokens=prompt,
            completion_tokens=completion,
            total_tokens=prompt + completion,
            usage_source="provider",
        ),
        model="fake-model",
        latency_ms=1,
        attempts=1,
        finish_reason="stop",
    )


class FakeLLM:
    """按 ``purpose`` 出队的假 LLM。

    ``script`` 是 ``{purpose: [item, ...]}``；``item`` 可以是返回的 dict，
    也可以是异常实例（直接抛出）。脚本耗尽时抛 ``AssertionError``，
    避免"意外多调用"被静默吞掉。
    """

    def __init__(self, script: dict[str, list[Any]] | None = None) -> None:
        self.script = {key: list(value) for key, value in (script or {}).items()}
        self.calls: list[dict[str, Any]] = []

    async def complete_json(
        self,
        *,
        messages: list[dict[str, Any]],
        max_output_tokens: int | None = None,
        timeout_seconds: float | None = None,
        purpose: str = "",
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
    ) -> tuple[Any, LLMResult]:
        self.calls.append(
            {
                "purpose": purpose,
                "messages": list(messages),
                "max_output_tokens": max_output_tokens,
                "json_schema": json_schema,
            }
        )
        queue = self.script.get(purpose)
        if not queue:
            raise AssertionError(f"未预期的模型调用：purpose={purpose}")
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item, _llm_result()

    def purposes(self) -> list[str]:
        return [call["purpose"] for call in self.calls]


# --------------------------------------------------------------------------- #
# 测试基类：真实 sqlite + 真实仓储
# --------------------------------------------------------------------------- #


class AuditWorkflowTestCase(unittest.IsolatedAsyncioTestCase):
    """审计工作流与真实仓储/提交路径的集成测试。"""

    def setUp(self) -> None:
        self._tmpdir = tempfile.mkdtemp(prefix="audit-test-")
        db_path = Path(self._tmpdir, "t.db").as_posix()
        database.configure(f"sqlite:///{db_path}", force=True)
        database.initialize_database()
        self.db = database.new_session()
        self.session = session_repo.create_session(
            self.db,
            owner_email=OWNER,
            problem_statement="我想验证这个产品想法是否站得住",
        )
        self.db.commit()

    def tearDown(self) -> None:
        self.db.close()
        database.dispose_engine()
        shutil.rmtree(self._tmpdir, ignore_errors=True)

    # -- 数据准备 ---------------------------------------------------------- #

    def create_audit(self, *, status: AuditStatus = AuditStatus.opening) -> str:
        """建审计并把状态推进到指定阶段（默认 opening，交给开场步骤）。"""

        audit = audit_repo.create_audit(
            self.db,
            session_id=self.session.id,
            product_version=1,
            now_iso=utc_now_iso(),
        )
        if status is not AuditStatus.created:
            audit_repo.update_audit(self.db, audit, now_iso=utc_now_iso(), status=status)
        # 模拟 command_service.start_audit 的会话侧登记（审计 id 只由命令层维护）。
        session_repo.touch_session(
            self.db, self.session, now_iso=utc_now_iso(), current_audit_id=str(audit.id)
        )
        self.db.commit()
        return str(audit.id)

    def add_question(
        self,
        audit_id: str,
        *,
        ordinal: int,
        dimension: str,
        text: str = "这个判断的依据是什么？",
        answer: str | None = None,
        assessment: Assessment | None = None,
        rationale: str = "用户给出的理由",
        evidence_refs: tuple[str, ...] = (),
    ) -> tuple[str, str | None]:
        """加一个问题；``answer`` 非空时同时写入已提交的回答与评估。"""

        audit = audit_repo.require_audit(self.db, audit_id, owner_email=OWNER)
        question = audit_repo.add_question(
            self.db,
            audit,
            ordinal=ordinal,
            dimension=dimension,
            issue_refs=[],
            question_text=text,
            now_iso=utc_now_iso(),
        )
        answer_message_id: str | None = None
        if answer is not None:
            message = session_repo.add_message(
                self.db,
                self.session,
                sender_kind=SenderKind.human,
                stage=MessageStage.audit,
                content=answer,
            )
            audit_repo.answer_question(
                self.db, question, answer_message_id=message.id, now_iso=utc_now_iso()
            )
            answer_message_id = str(message.id)
            if assessment is not None:
                audit_repo.record_assessment(
                    self.db,
                    question,
                    assessment=assessment,
                    rationale=rationale,
                    evidence_refs=list(evidence_refs),
                    now_iso=utc_now_iso(),
                )
        self.db.commit()
        return str(question.id), answer_message_id

    def add_evidence(self, excerpt: str = "访谈记录：用户确实每周手动整理素材") -> str:
        row = session_repo.add_evidence(
            self.db,
            self.session,
            kind=C.EvidenceKind.user_research,
            title="用户访谈",
            excerpt=excerpt,
            verification_status=C.VerificationStatus.source_checked,
        )
        self.db.commit()
        return str(row.id)

    def create_run(
        self,
        *,
        action: str,
        audit_id: str,
        question_id: str | None = None,
        base_audit_version: int | None = None,
    ) -> tuple[str, int]:
        """建 Run 并由测试 Worker 领取（拿到 lease_epoch）。"""

        audit = audit_repo.require_audit(self.db, audit_id, owner_email=OWNER)
        now = int(time.time())
        run = run_repo.create_run(
            self.db,
            session_id=self.session.id,
            owner_email=OWNER,
            request_id=new_id(),
            action=action,
            input_hash="input-hash",
            base_session_version=1,
            base_product_version=1,
            budget={},
            now_iso=utc_now_iso(),
            deadline_at=now + 300,
            queue_deadline_at=now + 600,
            audit_id=audit_id,
            base_audit_version=(
                int(audit.audit_version) if base_audit_version is None else base_audit_version
            ),
            question_id=question_id,
            run_id=new_id(),
        )
        self.db.commit()
        claimed = run_repo.claim_next_run(
            self.db, worker_id=WORKER, now_epoch=int(time.time()), lease_seconds=30
        )
        self.assertIsNotNone(claimed)
        self.assertEqual(claimed.id, run.id)
        self.db.commit()
        return str(run.id), int(claimed.lease_epoch)

    def make_ctx(
        self,
        run_id: str,
        *,
        llm: Any,
        current_message_id: str | None = None,
        task_kind: Any = C.TaskKind.audit_answer,
    ) -> SimpleNamespace:
        run = run_repo.get_run(self.db, run_id)
        self.assertIsNotNone(run)
        session = session_repo.get_session(self.db, self.session.id)
        self.assertIsNotNone(session)
        state = session_repo.get_product_state(
            self.db, self.session.id, version=int(run.base_product_version)
        )
        current = None
        if current_message_id is not None:
            current = session_repo.get_message(self.db, self.session.id, current_message_id)
        return SimpleNamespace(
            db=self.db,
            run=run,
            session=session,
            product_state=state,
            current_message=current,
            task_kind=task_kind,
            llm=llm,
            budget=SimpleNamespace(max_context_input_tokens=C.MAX_CONTEXT_INPUT_TOKENS),
            worker_id=WORKER,
            lease_epoch=int(run.lease_epoch),
            deadline_epoch=time.time() + 60,
        )

    # -- 提交与查询 -------------------------------------------------------- #

    def commit_outcome(self, run_id: str, lease_epoch: int, outcome: Any) -> None:
        apply_outcome(
            self.db,
            run_id=run_id,
            worker_id=WORKER,
            lease_epoch=lease_epoch,
            outcome=outcome,
        )
        self.db.commit()

    def reload_audit(self, audit_id: str) -> Any:
        self.db.expire_all()
        audit = audit_repo.get_audit(self.db, audit_id)
        self.assertIsNotNone(audit)
        return audit

    def questions(self, audit_id: str) -> list[AuditQuestionRow]:
        self.db.expire_all()
        return audit_repo.questions_for_audit(self.db, audit_id)

    def question(self, audit_id: str, question_id: str) -> AuditQuestionRow:
        self.db.expire_all()
        row = audit_repo.get_question(self.db, audit_id, question_id)
        self.assertIsNotNone(row)
        return row

    def report_revisions(self, audit_id: str) -> list[Any]:
        self.db.expire_all()
        return audit_repo.list_report_revisions(self.db, audit_id)

    def assessment_revisions(self, audit_id: str) -> list[AuditAssessmentRevisionRow]:
        self.db.expire_all()
        rows = self.db.execute(
            select(AuditAssessmentRevisionRow).where(
                AuditAssessmentRevisionRow.audit_id == audit_id
            )
        ).scalars()
        return list(rows)

    def messages(self) -> list[MessageRow]:
        self.db.expire_all()
        rows = self.db.execute(
            select(MessageRow).where(MessageRow.session_id == self.session.id)
        ).scalars()
        return list(rows)

    def session_row(self) -> Any:
        self.db.expire_all()
        row = session_repo.get_session(self.db, self.session.id)
        self.assertIsNotNone(row)
        return row

    def run_row(self, run_id: str) -> Any:
        self.db.expire_all()
        row = run_repo.get_run(self.db, run_id)
        self.assertIsNotNone(row)
        return row

    def events(self, run_id: str) -> list[Any]:
        self.db.expire_all()
        return list(run_repo.events_after(self.db, run_id, after_seq=0, limit=200))

    def audit_events(self, run_id: str) -> list[dict[str, Any]]:
        payloads: list[dict[str, Any]] = []
        for row in self.events(run_id):
            if str(row.type) == EventType.audit_updated.value:
                import json

                payloads.append(json.loads(row.payload_json))
        return payloads

    def assert_no_product_state_change(self, outcome: Any) -> None:
        self.assertIsNone(outcome.product_state, "审计入口不得返回产品状态")
        self.assertEqual(self.session_row().current_product_version, 1)


# --------------------------------------------------------------------------- #
# 纯函数：维度计划 / 收尾判定 / 评估收敛 / 有限总结
# --------------------------------------------------------------------------- #


def _states(**overrides: Assessment) -> list[DimensionState]:
    return [
        DimensionState(key=key, assessment=overrides.get(key, Assessment.not_discussed))
        for key in AUDIT_DIMENSIONS
    ]


class AuditPureFunctionsTests(unittest.TestCase):
    """确定性规则函数，不依赖数据库。"""

    def test_plan_next_dimension_prefers_uncovered_then_gaps(self) -> None:
        self.assertEqual(audit_workflow.plan_next_dimension([]), AUDIT_DIMENSIONS[0])
        states = _states(**{AUDIT_DIMENSIONS[0]: Assessment.supported})
        self.assertEqual(audit_workflow.plan_next_dimension(states), AUDIT_DIMENSIONS[1])

        covered = [
            DimensionState(key=AUDIT_DIMENSIONS[0], assessment=Assessment.supported),
            DimensionState(key=AUDIT_DIMENSIONS[1], assessment=Assessment.gap),
            DimensionState(key=AUDIT_DIMENSIONS[2], assessment=Assessment.supported),
            DimensionState(key=AUDIT_DIMENSIONS[3], assessment=Assessment.not_applicable),
            DimensionState(key=AUDIT_DIMENSIONS[4], assessment=Assessment.supported),
            DimensionState(key=AUDIT_DIMENSIONS[5], assessment=Assessment.supported),
        ]
        self.assertEqual(audit_workflow.plan_next_dimension(covered), AUDIT_DIMENSIONS[1])

        all_settled = [
            DimensionState(
                key=key,
                assessment=Assessment.supported
                if index % 2 == 0
                else Assessment.not_applicable,
            )
            for index, key in enumerate(AUDIT_DIMENSIONS)
        ]
        self.assertIsNone(audit_workflow.plan_next_dimension(all_settled))

    def test_should_close_hard_limit_target_and_coverage(self) -> None:
        uncovered = _states()
        self.assertTrue(
            audit_workflow.should_close(
                ordinal=AUDIT_QUESTION_HARD_LIMIT,
                question_count=AUDIT_QUESTION_HARD_LIMIT,
                states=uncovered,
            ),
            "第 18 问的回答被接收后必须收尾",
        )
        self.assertFalse(
            audit_workflow.should_close(ordinal=3, question_count=3, states=uncovered)
        )
        self.assertFalse(
            audit_workflow.should_close(
                ordinal=AUDIT_QUESTION_TARGET,
                question_count=AUDIT_QUESTION_TARGET,
                states=uncovered,
            ),
            "达到目标题数但仍有缺口时应继续追问（每维最多追问一次），不因 6 题就收尾",
        )
        all_settled = [
            DimensionState(key=key, assessment=Assessment.supported)
            for key in AUDIT_DIMENSIONS
        ]
        self.assertTrue(
            audit_workflow.should_close(ordinal=6, question_count=6, states=all_settled),
            "六个维度都有结论时在目标题数处收尾",
        )

    def test_build_dimension_states_is_ordered_and_prefers_strongest(self) -> None:
        class Row:
            def __init__(self, *, id: str, ordinal: int, dimension: str, assessment: Any,
                         answer_message_id: str | None = None, rationale: str = "",
                         evidence_refs_json: str = "[]"):
                self.id = id
                self.ordinal = ordinal
                self.dimension = dimension
                self.assessment = assessment
                self.answer_message_id = answer_message_id
                self.rationale = rationale
                self.evidence_refs_json = evidence_refs_json

        rows = [
            Row(id="q2", ordinal=2, dimension=AUDIT_DIMENSIONS[0],
                assessment="needs_clarification", answer_message_id="m2"),
            Row(id="q1", ordinal=1, dimension=AUDIT_DIMENSIONS[0],
                assessment="supported", answer_message_id="m1", rationale="有证据"),
            Row(id="q3", ordinal=3, dimension=AUDIT_DIMENSIONS[2], assessment="gap"),
        ]
        states = audit_workflow.build_dimension_states(rows)
        self.assertEqual([state.key for state in states], list(AUDIT_DIMENSIONS))
        first = states[0]
        self.assertEqual(first.assessment, Assessment.supported)
        self.assertEqual(first.asked_question_ids, ["q1", "q2"])
        self.assertEqual(first.answered_question_ids, ["q1", "q2"])
        self.assertEqual(first.rationale, "有证据")
        self.assertEqual(states[2].assessment, Assessment.gap)
        self.assertEqual(states[1].assessment, Assessment.not_discussed)

    def test_normalize_assessment_downgrades_supported_without_evidence(self) -> None:
        warnings: list[str] = []
        assessment, rationale, refs = audit_workflow.normalize_assessment(
            Assessment.supported,
            rationale="我认为可行",
            evidence_refs=["ghost-evidence"],
            allowed_evidence=[],
            warnings=warnings,
        )
        self.assertIs(assessment, Assessment.needs_clarification)
        self.assertEqual(refs, [])
        self.assertTrue(warnings, "越权引用与降级都应留下 warning")

    def test_normalize_assessment_keeps_supported_with_valid_evidence(self) -> None:
        warnings: list[str] = []
        assessment, rationale, refs = audit_workflow.normalize_assessment(
            Assessment.supported,
            rationale="访谈记录支持这个判断",
            evidence_refs=["ev-1", "ghost"],
            allowed_evidence=["ev-1"],
            warnings=warnings,
        )
        self.assertIs(assessment, Assessment.supported)
        self.assertEqual(refs, ["ev-1"])
        self.assertEqual(rationale, "访谈记录支持这个判断")

    def test_normalize_assessment_rejects_unanswered_values(self) -> None:
        warnings: list[str] = []
        assessment, _rationale, _refs = audit_workflow.normalize_assessment(
            Assessment.awaiting_answer,
            rationale="",
            evidence_refs=[],
            allowed_evidence=[],
            warnings=warnings,
        )
        self.assertIs(assessment, Assessment.needs_clarification)

    def test_build_fallback_report_marks_limitations(self) -> None:
        states = [
            DimensionState(
                key=AUDIT_DIMENSIONS[0],
                assessment=Assessment.gap,
                rationale="缺少真实用户样本",
                asked_question_ids=["q1"],
                answered_question_ids=["q1"],
            ),
            DimensionState(
                key=AUDIT_DIMENSIONS[1],
                assessment=Assessment.supported,
                rationale="技术路线清晰",
                asked_question_ids=["q2"],
                answered_question_ids=["q2"],
            ),
        ]
        audit = SimpleNamespace(
            id="audit-1",
            product_version=3,
            audit_version=4,
            question_count=2,
            end_reason=EndReason.completed,
        )
        report = audit_workflow.build_fallback_report(audit=audit, states=states)
        self.assertEqual(report.audit_id, "audit-1")
        self.assertEqual(report.product_version, 3)
        self.assertEqual(report.end_reason, EndReason.completed)
        self.assertEqual(report.generated_by, "fallback")
        self.assertTrue(report.limitations)
        self.assertTrue(any("缺少真实用户样本" in point for point in report.unresolved_gaps))
        self.assertTrue(any("技术路线清晰" in point for point in report.supported_points))
        self.assertEqual(len(report.dimension_states), 2)

        uncovered = audit_workflow.build_fallback_report(
            audit=audit, states=_states(**{AUDIT_DIMENSIONS[0]: Assessment.supported})
        )
        self.assertTrue(
            any("未覆盖" in point for point in uncovered.unresolved_gaps),
            "未讨论的维度必须明确标出",
        )

    def test_render_report_message_contains_counts(self) -> None:
        audit = SimpleNamespace(
            id="audit-1",
            product_version=1,
            audit_version=2,
            question_count=5,
            end_reason=EndReason.completed,
        )
        report = audit_workflow.build_fallback_report(audit=audit, states=[])
        text = audit_workflow.render_report_message(report)
        self.assertIn("审计已完成", text)
        self.assertIn("5", text)
        self.assertLessEqual(len(text), C.MAX_DISPLAY_TEXT_CHARS)





# --------------------------------------------------------------------------- #
# 入口：回答
# --------------------------------------------------------------------------- #


def _answer_payload(
    *,
    assessment: str = "gap",
    rationale: str = "目前缺少真实用户数据",
    evidence_refs: list[str] | None = None,
    next_dimension: str = AUDIT_DIMENSIONS[1],
    next_question: str | None = "如果只做一个功能，先做哪个？",
) -> dict[str, Any]:
    return {
        "assessment": assessment,
        "rationale": rationale,
        "evidence_refs": evidence_refs or [],
        "next_question": (
            None
            if next_question is None
            else {
                "dimension": next_dimension,
                "question_text": next_question,
                "issue_refs": [],
                "evidence_refs": [],
                "rationale": "",
            }
        ),
        "message": "已记录你的判断。",
    }


def _report_payload(
    *,
    supported: list[str] | None = None,
    gaps: list[str] | None = None,
    summary: str | None = None,
) -> dict[str, Any]:
    return {
        "supported_points": supported or ["技术路线清晰"],
        "unresolved_gaps": gaps or ["缺少真实用户样本"],
        "recommended_experiments": ["用 5 个用户做一次可用性测试"],
        "limitations": "只覆盖了技术与用户两个维度。",
        "summary": summary or "整体判断：方向可行，但用户证据仍需补齐。",
    }
