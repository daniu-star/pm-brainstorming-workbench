"""round155 lead 项：脑暴缺席角色落快照 + 报告元数据/可复现读取。

覆盖：
- ``ProductState.absent_roles`` 非空时，兜底报告与模型报告（``_apply_report_draft``）
  的 ``limitations`` 都要如实写出缺席角色与数量；
- 报告落库带 ``report_meta``（提示词版本 / 温度 / 来源摘要）；
- 读取时来源集合未变（摘要一致）→ 原样返回落库标注，不重算；
  来源变化后才重算，并在返回副本上标 ``annotation_source="recomputed"``；
- 旧报告（无 ``report_meta``）保持原有重算行为。
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from domain import contracts as C  # noqa: E402
from domain.contracts import ReportMeta  # noqa: E402
from repositories import audit_repo, database, session_repo  # noqa: E402
from repositories.database import AuditRow  # noqa: E402
from services import number_guard  # noqa: E402
from workflows.audit import _apply_report_draft  # noqa: E402
from workflows.audit_pure import (  # noqa: E402
    ReportDraft,
    absent_roles_note,
    build_fallback_report,
)

OWNER = "round155-lead@example.com"
ABSENT_NOTE = "本轮脑暴有 2 席未产出（cto、designer）"


def _product_state(*, absent: list[str] | None = None) -> C.ProductState:
    return C.ProductState(
        session_id="a" * 32,
        version=2,
        absent_roles=list(absent or []),
    )


def _audit() -> SimpleNamespace:
    return SimpleNamespace(id="b" * 32, product_version=2, audit_version=1, question_count=2)


class AbsentRolesReportTests(unittest.TestCase):
    """不落库：直接验证报告文案与 report_meta 透传。"""

    def test_note_empty_when_all_roles_present(self) -> None:
        self.assertEqual(absent_roles_note(_product_state(absent=[])), "")
        self.assertEqual(absent_roles_note(None), "")

    def test_fallback_report_mentions_absent_roles(self) -> None:
        report = build_fallback_report(
            audit=_audit(),
            states=[],
            product_state=_product_state(absent=["cto", "designer"]),
            note="",
        )
        self.assertIn(ABSENT_NOTE, report.limitations)
        self.assertIn("相关维度的结论可能缺少证据支撑", report.limitations)
        # 兜底报告也带生成元数据（确定性总结，不参与读取重算）。
        self.assertIsNotNone(report.report_meta)
        self.assertEqual(report.report_meta.prompt_version, "deterministic-fallback-v1")

    def test_model_report_appends_absent_note_and_keeps_meta(self) -> None:
        meta = ReportMeta(
            model="deepseek-v4-flash",
            prompt_version="audit-report-v1",
            temperature=0.2,
            input_digest="d" * 32,
            generated_at="2026-12-16T12:00:00Z",
        )
        draft = ReportDraft(
            limitations="模型自述局限。",
            summary="方向可行，但缺少实测。",
        )
        report = _apply_report_draft(
            draft,
            audit=_audit(),
            states=[],
            product_state=_product_state(absent=["cto", "designer"]),
            warnings=[],
            message_texts={},
            evidence_texts={},
            report_meta=meta,
        )
        self.assertIn("模型自述局限。", report.limitations)
        self.assertIn(ABSENT_NOTE, report.limitations)
        self.assertEqual(report.report_meta, meta)

    def test_model_report_omits_note_when_all_roles_present(self) -> None:
        draft = ReportDraft(limitations="模型自述局限。", summary="摘要。")
        report = _apply_report_draft(
            draft,
            audit=_audit(),
            states=[],
            product_state=_product_state(absent=[]),
            warnings=[],
        )
        self.assertNotIn("未产出", report.limitations)
        self.assertIsNone(report.report_meta)


class ReportMetaReadTests(unittest.TestCase):
    """真实 sqlite + 真实仓储；不涉及 LLM。"""

    def setUp(self) -> None:
        tmp_root = Path(__file__).resolve().parents[1] / ".tmp_tests"
        tmp_root.mkdir(exist_ok=True)
        self._tmpdir = tempfile.mkdtemp(prefix="round155-lead-", dir=str(tmp_root))
        db_path = Path(self._tmpdir, "t.db").as_posix()
        database.configure(f"sqlite:///{db_path}", force=True)
        database.initialize_database()
        self.db = database.new_session()
        self.session = session_repo.create_session(
            self.db,
            owner_email=OWNER,
            problem_statement="round155 报告可复现：为财务团队做对账助手",
        )
        self.db.commit()

    def tearDown(self) -> None:
        self.db.close()
        database.dispose_engine()
        shutil.rmtree(self._tmpdir, ignore_errors=True)

    def _make_audit(
        self,
        *,
        report_meta: ReportMeta | None = None,
        unverified: list[str] | None = None,
    ) -> AuditRow:
        audit = audit_repo.create_audit(
            self.db,
            session_id=self.session.id,
            product_version=1,
            now_iso=C.utc_now_iso(),
        )
        payload = {
            "audit_id": audit.id,
            "product_version": 1,
            "audit_version": audit.audit_version,
            "end_reason": C.EndReason.completed.value,
            "question_count": 1,
            "dimension_states": [
                {"key": "problem_validity", "assessment": "supported", "rationale": "已确认"}
            ],
            "supported_points": ["财务团队每周对账 6 小时。"],
            "unresolved_gaps": ["每周节省 2 小时的依据不足。"],
            "recommended_experiments": [],
            "limitations": "",
            "summary": "方向可行，但节省 2 小时需要实测证据。",
            "generated_by": "model",
            "unverified_numbers": unverified if unverified is not None else ["2"],
            "verification_suggestion": "未验证数字：2。请补充这条数字的来源与统计日期。",
        }
        if report_meta is not None:
            payload["report_meta"] = report_meta.model_dump(mode="json")
        report = C.AuditReport.model_validate(payload)
        audit_repo.update_audit(
            self.db,
            audit,
            now_iso=C.utc_now_iso(),
            status=C.AuditStatus.completed,
            question_count=1,
            report=report.model_dump(mode="json"),
        )
        self.db.commit()
        return audit

    def _current_digest(self) -> str:
        message_texts, evidence_texts = session_repo.load_reference_texts(self.db, self.session.id)
        return number_guard.reference_digest([*message_texts.values(), *evidence_texts.values()])

    def test_matching_digest_returns_stored_annotation_without_recompute(self) -> None:
        """来源没变：返回落库标注（["2"]），不按当前来源重算成 ["6","2"]。"""

        meta = ReportMeta(
            model="deepseek-v4-flash",
            prompt_version="audit-report-v1",
            temperature=0.2,
            input_digest=self._current_digest(),
            generated_at="2026-12-16T12:00:00Z",
        )
        audit = self._make_audit(report_meta=meta)

        snapshot = audit_repo.audit_to_snapshot(self.db, audit)
        self.assertEqual(snapshot.report.unverified_numbers, ["2"])
        self.assertIsNotNone(snapshot.report.verification_suggestion)
        self.assertEqual(snapshot.report.report_meta.annotation_source, "generation")
        self.assertEqual(snapshot.report.report_meta.recomputed_against_digest, "")
        self.assertEqual(snapshot.report.report_meta.input_digest, meta.input_digest)

    def test_changed_sources_recompute_and_mark_annotation_source(self) -> None:
        """补了证据（来源集合变了）→ 重算标注并标 recomputed；落库摘要保持不变。"""

        meta = ReportMeta(
            model="deepseek-v4-flash",
            prompt_version="audit-report-v1",
            temperature=0.2,
            input_digest=self._current_digest(),
            generated_at="2026-12-16T12:00:00Z",
        )
        audit = self._make_audit(report_meta=meta)
        session_repo.add_evidence(
            self.db,
            self.session,
            kind=C.EvidenceKind.user_statement,
            title="试点实测",
            excerpt="对账从每周 6 小时降到每周 2 小时。",
            created_by=OWNER,
        )
        self.db.commit()

        snapshot = audit_repo.audit_to_snapshot(self.db, audit)
        self.assertEqual(snapshot.report.unverified_numbers, [])
        self.assertIsNone(snapshot.report.verification_suggestion)
        read_meta = snapshot.report.report_meta
        self.assertEqual(read_meta.annotation_source, "recomputed")
        self.assertTrue(read_meta.recomputed_against_digest)
        self.assertNotEqual(read_meta.recomputed_against_digest, meta.input_digest)
        self.assertEqual(read_meta.input_digest, meta.input_digest, "落库摘要不应被改写")

    def test_legacy_report_without_meta_still_recomputes(self) -> None:
        audit = self._make_audit(report_meta=None)
        session_repo.add_evidence(
            self.db,
            self.session,
            kind=C.EvidenceKind.user_statement,
            title="试点实测",
            excerpt="对账从每周 6 小时降到每周 2 小时。",
            created_by=OWNER,
        )
        self.db.commit()

        snapshot = audit_repo.audit_to_snapshot(self.db, audit)
        self.assertEqual(snapshot.report.unverified_numbers, [])
        self.assertIsNotNone(snapshot.report.report_meta)
        self.assertEqual(snapshot.report.report_meta.annotation_source, "recomputed")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
