"""公开报告链接：签名令牌 + 只读端点用例（第 41 批）。

覆盖三件事：
1. 令牌自洽（签发/校验/篡改/过期）；
2. 只有「已完成审计」的所有者能生成链接；
3. 访客不带 Cookie 能读到报告，但拿不到问答原文与账号字段。
"""
from __future__ import annotations

import time
import unittest

from api.v2 import public_reports
from domain.errors import AppError, ErrorCode
from tests.test_api_v2 import (  # noqa: F401  (C/database/session_repo 由基类基建提供)
    C,
    V2ApiTestBase,
    audit_repo,
    database,
    session_repo,
    uuid,
)


class PublicReportTokenTests(unittest.TestCase):
    def test_roundtrip(self) -> None:
        token, expires_at = public_reports.issue_token("s-1", "a-1")
        session_id, audit_id, parsed = public_reports.verify_token(token)
        self.assertEqual((session_id, audit_id), ("s-1", "a-1"))
        self.assertEqual(parsed, expires_at)

    def test_tampered_signature_rejected(self) -> None:
        token, _ = public_reports.issue_token("s-1", "a-1")
        payload_part, signature_part = token.split(".", 1)
        forged = f"{payload_part}.{signature_part[:-2]}AA"
        with self.assertRaises(AppError) as ctx:
            public_reports.verify_token(forged)
        self.assertEqual(ctx.exception.code, ErrorCode.NOT_FOUND)

    def test_expired_token_rejected(self) -> None:
        token, _ = public_reports.issue_token("s-1", "a-1", expires_at=int(time.time()) - 5)
        with self.assertRaises(AppError) as ctx:
            public_reports.verify_token(token)
        self.assertEqual(ctx.exception.code, ErrorCode.INVALID_REQUEST)


class PublicReportEndpointTests(V2ApiTestBase):
    def _create_session(self) -> str:
        resp = self.post("/api/v2/sessions", json={"problem_statement": "公开报告链接用例"})
        self.assertEqual(resp.status_code, 201, resp.text)
        return resp.json()["id"]

    def _seed_audit(self, session_id: str, *, status: str) -> str:
        with database.session_scope() as db:
            audit = audit_repo.create_audit(
                db,
                session_id=session_id,
                product_version=1,
                now_iso=C.utc_now_iso(),
            )
            audit_repo.update_audit(db, audit, status=status, now_iso=C.utc_now_iso())
            return audit.id

    def test_link_requires_owner(self) -> None:
        session_id = self._create_session()
        self._seed_audit(session_id, status=C.AuditStatus.completed.value)
        resp = self.post(
            f"/api/v2/sessions/{session_id}/report-link",
            email=f"other-{uuid.uuid4().hex[:6]}@example.com",
        )
        self.assertEqual(resp.status_code, 403, resp.text)

    def test_link_requires_finished_audit(self) -> None:
        session_id = self._create_session()
        self._seed_audit(session_id, status=C.AuditStatus.active.value)
        resp = self.post(f"/api/v2/sessions/{session_id}/report-link")
        # INVALID_REQUEST 在错误契约里映射 422（不是 400），与其它 v2 端点一致。
        self.assertEqual(resp.status_code, 422, resp.text)
        self.assertEqual(resp.json()["error"]["code"], "INVALID_REQUEST")

    def test_public_read_without_cookie(self) -> None:
        session_id = self._create_session()
        self._seed_audit(session_id, status=C.AuditStatus.completed.value)

        created = self.post(f"/api/v2/sessions/{session_id}/report-link")
        self.assertEqual(created.status_code, 201, created.text)
        body = created.json()
        self.assertTrue(body["path"].startswith("/r/"))

        # 关键：不带 Cookie 也能读（访客视角）。
        resp = self.client.get(f"/api/v2/public/reports/{body['token']}")
        self.assertEqual(resp.status_code, 200, resp.text)
        payload = resp.json()["audit"]
        self.assertEqual(payload["status"], C.AuditStatus.completed.value)
        self.assertIn("dimension_states", payload)
        self.assertIn("report", payload)
        # 问答原文与内部字段一律不出现。
        for hidden in ("questions", "active_question_id", "pending_continuation", "last_error_message"):
            self.assertNotIn(hidden, payload)
        # 议题要带出去（收件人得知道这份报告在审什么），内部 32 位 ID 一个都不能有。
        self.assertEqual(resp.json()["problem_statement"], "公开报告链接用例")
        self.assertIsNone(public_reports._HEX_ID_RE.search(resp.text))

    def test_unknown_token_is_404(self) -> None:
        resp = self.client.get("/api/v2/public/reports/not-a-token")
        self.assertEqual(resp.status_code, 404, resp.text)

    def test_owner_can_revoke_link_and_guest_gets_clear_message(self) -> None:
        session_id = self._create_session()
        self._seed_audit(session_id, status=C.AuditStatus.completed.value)
        created = self.post(f"/api/v2/sessions/{session_id}/report-link")
        self.assertEqual(created.status_code, 201, created.text)
        body = created.json()

        # 撤销前访客可读。
        before = self.client.get(f"/api/v2/public/reports/{body['token']}")
        self.assertEqual(before.status_code, 200, before.text)

        # 非所有者不能撤销（403），链接仍然有效。
        forbidden = self.delete(
            f"/api/v2/sessions/{session_id}/report-link",
            email=f"other-{uuid.uuid4().hex[:6]}@example.com",
        )
        self.assertEqual(forbidden.status_code, 403, forbidden.text)
        still_there = self.client.get(f"/api/v2/public/reports/{body['token']}")
        self.assertEqual(still_there.status_code, 200, still_there.text)

        # 所有者撤销：旧链接立即失效，并给出可读提示。
        revoked = self.delete(f"/api/v2/sessions/{session_id}/report-link")
        self.assertEqual(revoked.status_code, 200, revoked.text)
        self.assertEqual(revoked.json()["revoked"], 1)
        after = self.client.get(f"/api/v2/public/reports/{body['token']}")
        self.assertEqual(after.status_code, 422, after.text)
        self.assertEqual(after.json()["error"]["code"], "INVALID_REQUEST")
        self.assertIn("撤销", after.json()["error"]["message"])

        # 幂等：再撤一次不报错、不重复计数。
        again = self.delete(f"/api/v2/sessions/{session_id}/report-link")
        self.assertEqual(again.status_code, 200, again.text)
        self.assertEqual(again.json()["revoked"], 0)

    def test_regenerating_link_revokes_previous_one(self) -> None:
        session_id = self._create_session()
        self._seed_audit(session_id, status=C.AuditStatus.completed.value)
        first = self.post(f"/api/v2/sessions/{session_id}/report-link")
        self.assertEqual(first.status_code, 201, first.text)
        second = self.post(f"/api/v2/sessions/{session_id}/report-link")
        self.assertEqual(second.status_code, 201, second.text)

        old = self.client.get(f"/api/v2/public/reports/{first.json()['token']}")
        self.assertEqual(old.status_code, 422, old.text)
        new = self.client.get(f"/api/v2/public/reports/{second.json()['token']}")
        self.assertEqual(new.status_code, 200, new.text)
        self.assertNotEqual(first.json()["link_id"], second.json()["link_id"])


class PublicReportScrubTests(unittest.TestCase):
    """公开结果必须清掉内部 ID：正文里的裸 ID、键名里的 audit_id 都要处理。"""

    def test_scrubs_bare_hex_ids_in_text(self) -> None:
        raw = "技术风险有缺口（见 5b10a7aece474014a5b0bddff4d68469）。"
        cleaned = public_reports._scrub_ids(raw)
        self.assertNotIn("5b10a7aece474014a5b0bddff4d68469", cleaned)
        self.assertIn("技术风险有缺口", cleaned)

    def test_scrubs_nested_structures_and_private_keys(self) -> None:
        raw = {
            "summary": "覆盖 6 个维度：0 已支撑、5 缺口",
            "report": {"audit_id": "9631078aef1c447198eac9b89bbe75ee", "gaps": ["证据 9631078aef1c447198eac9b89bbe75ee 不足"]},
            "asked_question_ids": ["8453cd9696564d308fe0a2f81d5a6f9a"],
            "ids": ["5b10a7aece474014a5b0bddff4d68469"],
        }
        cleaned = public_reports._scrub_ids(raw)
        self.assertNotIn("audit_id", cleaned["report"])
        self.assertNotIn("asked_question_ids", cleaned)
        self.assertNotIn("9631078a", str(cleaned))
        self.assertNotIn("5b10a7ae", str(cleaned))
        self.assertEqual(cleaned["summary"], "覆盖 6 个维度：0 已支撑、5 缺口")

    def test_keeps_urls_and_short_numbers(self) -> None:
        raw = "见 https://example.com/a/5b10a7aece474014a5b0bddff4d68469 与 3 条访谈。"
        cleaned = public_reports._scrub_ids(raw)
        self.assertIn("https://example.com/a/5b10a7aece474014a5b0bddff4d68469", cleaned)


class PublicReportSigningKeyTests(unittest.TestCase):
    """签名密钥必须 fail-closed：缺配置时报 500，绝不回落到硬编码串。"""

    def test_missing_secret_rejected(self) -> None:
        from core.config import settings
        from unittest import mock

        with mock.patch.multiple(settings, auth_secret_key="", public_report_secret=""):
            with self.assertRaises(AppError) as ctx:
                public_reports.issue_token("s-1", "a-1")
            self.assertEqual(ctx.exception.code, ErrorCode.INTERNAL)

    def test_short_secret_rejected(self) -> None:
        from core.config import settings
        from unittest import mock

        with mock.patch.multiple(settings, auth_secret_key="too-short", public_report_secret=""):
            with self.assertRaises(AppError):
                public_reports.verify_token("not-a-token")

    def test_public_report_secret_takes_precedence(self) -> None:
        from core.config import settings
        from unittest import mock

        token_a, _ = public_reports.issue_token("s-1", "a-1")
        with mock.patch.object(settings, "public_report_secret", "r" * 40):
            with self.assertRaises(AppError):
                public_reports.verify_token(token_a)
            token_b, _ = public_reports.issue_token("s-1", "a-1")
            self.assertEqual(public_reports.verify_token(token_b)[:2], ("s-1", "a-1"))


if __name__ == "__main__":
    unittest.main()
