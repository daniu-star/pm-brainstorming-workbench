"""v2 API：审计快照端点用例（从 ``test_api_v2`` 拆出）。

共享临时库与签名 Cookie 基建 ``V2ApiTestBase`` 仍在 ``tests/test_api_v2.py``。"""
from __future__ import annotations

import unittest

from tests.test_api_v2 import (
    C,
    ErrorCode,
    V2ApiTestBase,
    audit_repo,
    database,
    session_repo,
    uuid,
)


class AuditEndpointTests(V2ApiTestBase):
    """GET /api/v2/audits/{aid}：审计快照 + 问题列表（AC-22 的最小 HTTP 证据）。"""

    def _seed_active_audit(self, session_id: str) -> tuple[str, str]:
        """直接写库造一个 active 审计 + 2 个问题（第 2 个为当前问题）。"""

        with database.session_scope() as db:
            session = session_repo.require_session(db, session_id, owner_email=self.email)
            audit = audit_repo.create_audit(
                db,
                session_id=session_id,
                product_version=int(session.current_product_version),
                now_iso=C.utc_now_iso(),
            )
            audit_repo.update_audit(
                db,
                audit,
                status=C.AuditStatus.active.value,
                now_iso=C.utc_now_iso(),
            )
            audit_repo.add_question(
                db,
                audit,
                ordinal=1,
                dimension="problem_validity",
                issue_refs=None,
                question_text="这个问题现在有多痛？",
                now_iso=C.utc_now_iso(),
            )
            active = audit_repo.add_question(
                db,
                audit,
                ordinal=2,
                dimension="user_adoption",
                issue_refs=None,
                question_text="目标用户现在用什么替代方案？",
                now_iso=C.utc_now_iso(),
            )
            audit_repo.update_audit(
                db,
                audit,
                active_question_id=active.id,
                now_iso=C.utc_now_iso(),
            )
            return audit.id, active.id

    def test_get_audit_returns_snapshot_with_questions(self) -> None:
        session = self.create_session()
        audit_id, active_question_id = self._seed_active_audit(session["id"])

        resp = self.get(f"/api/v2/audits/{audit_id}")
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()

        self.assertEqual(body["id"], audit_id)
        self.assertEqual(body["session_id"], session["id"])
        self.assertEqual(body["status"], C.AuditStatus.active.value)
        self.assertEqual(body["active_question_id"], active_question_id)
        self.assertEqual(body["question_count"], 2)

        questions = body["questions"]
        self.assertEqual([q["ordinal"] for q in questions], [1, 2])
        self.assertEqual(questions[0]["dimension"], "problem_validity")
        self.assertEqual(questions[1]["question_text"], "目标用户现在用什么替代方案？")
        # 当前问题必须能被前端直接定位（AC-22：刷新后同一 audit_id、同一问题）
        active = [q for q in questions if q["id"] == active_question_id]
        self.assertEqual(len(active), 1)
        # 当前问题处于「等待回答」；已答问题才会带具体评估。
        self.assertEqual(active[0]["assessment"], C.Assessment.awaiting_answer.value)

    def test_get_audit_rejects_other_owner(self) -> None:
        session = self.create_session()
        audit_id, _ = self._seed_active_audit(session["id"])

        resp = self.get(
            f"/api/v2/audits/{audit_id}",
            email=f"other-{uuid.uuid4().hex[:8]}@example.com",
        )
        # 审计归属校验走 FORBIDDEN（与 v2 其余资源一致），重点是「不泄漏正文」。
        self.assertEqual(resp.status_code, 403, resp.text)
        self.assertEqual(resp.json()["error"]["code"], ErrorCode.FORBIDDEN)
        self.assertNotIn("questions", resp.json())


if __name__ == "__main__":
    unittest.main()
