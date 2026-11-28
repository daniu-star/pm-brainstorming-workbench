"""v2 API：Run 详情/快照/取消与 SSE 游标用例（从 ``test_api_v2`` 拆出）。

共享临时库与签名 Cookie 基建 ``V2ApiTestBase`` 仍在 ``tests/test_api_v2.py``。"""
from __future__ import annotations

import unittest

from tests.test_api_v2 import (
    C,
    ErrorCode,
    V2ApiTestBase,
    auth,
    database,
    mock,
    session_repo,
    uuid,
)


class RunAndSseTests(V2ApiTestBase):
    def test_run_detail_and_snapshot_single_transaction(self) -> None:
        session = self.create_session()
        run_id = self.create_run_with_events(session["id"])

        detail = self.get(f"/api/v2/runs/{run_id}")
        self.assertEqual(detail.status_code, 200, detail.text)
        payload = detail.json()
        self.assertEqual(payload["status"], C.RunStatus.succeeded.value)
        self.assertEqual(payload["latest_event_seq"], 4)
        self.assertEqual(len(payload["steps"]), 0)

        snapshot = self.get(f"/api/v2/runs/{run_id}/snapshot")
        self.assertEqual(snapshot.status_code, 200, snapshot.text)
        snap = snapshot.json()
        for key in ("run_id", "session_id", "action", "status", "steps", "messages"):
            self.assertIn(key, snap)
        self.assertEqual(snap["run_id"], run_id)
        self.assertLessEqual(snap["snapshot_event_seq"], snap["latest_event_seq"])
        self.assertEqual(snap["session_version"], 1)
        self.assertEqual(snap["product_version"], 1)

        other = f"other-{uuid.uuid4().hex[:8]}@example.com"
        self.assertEqual(self.get(f"/api/v2/runs/{run_id}", email=other).status_code, 403)

    def test_sse_replays_from_after_seq_and_closes_on_terminal(self) -> None:
        session = self.create_session()
        run_id = self.create_run_with_events(session["id"])

        resp = self.get(f"/api/v2/runs/{run_id}/events", params={"after_seq": 1})
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertTrue(resp.headers["content-type"].startswith("text/event-stream"))
        self.assertEqual(resp.headers.get("x-accel-buffering"), "no")
        body = resp.text
        self.assertIn("id: 2", body)
        self.assertIn("id: 3", body)
        self.assertIn("id: 4", body)
        self.assertNotIn("id: 1\n", body)
        self.assertIn("event: run.completed", body)
        # 终结事件恰好一次
        self.assertEqual(body.count("event: run.completed"), 1)
        # 连接已关闭：响应体完整读完（TestClient 不流式挂起）
        self.assertEqual(resp.text.rstrip().endswith("}") or resp.text.endswith("\n\n"), True)

    def test_sse_cursor_uses_larger_of_header_and_query(self) -> None:
        session = self.create_session()
        run_id = self.create_run_with_events(session["id"])

        resp = self.get(
            f"/api/v2/runs/{run_id}/events",
            params={"after_seq": 2},
            headers={"Last-Event-ID": "1"},
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.text
        self.assertNotIn("id: 1\n", body)
        self.assertNotIn("id: 2\n", body)
        self.assertIn("id: 3", body)
        self.assertIn("id: 4", body)

        # 头更大时以头为准
        resp2 = self.get(
            f"/api/v2/runs/{run_id}/events",
            params={"after_seq": 1},
            headers={"Last-Event-ID": "2"},
        )
        self.assertEqual(resp2.status_code, 200, resp2.text)
        self.assertNotIn("id: 2\n", resp2.text)
        self.assertIn("id: 3", resp2.text)

    def test_sse_after_seq_zero_replays_from_start(self) -> None:
        """after_seq=0（或省略游标）合法：从头回放，包含 seq=1。"""

        session = self.create_session()
        run_id = self.create_run_with_events(session["id"])

        explicit = self.get(f"/api/v2/runs/{run_id}/events", params={"after_seq": 0})
        self.assertEqual(explicit.status_code, 200, explicit.text)
        body = explicit.text
        for seq in (1, 2, 3, 4):
            self.assertIn(f"id: {seq}\n", body)
        self.assertIn("event: run.queued", body)
        self.assertEqual(body.count("event: run.completed"), 1)

        omitted = self.get(f"/api/v2/runs/{run_id}/events")
        self.assertEqual(omitted.status_code, 200, omitted.text)
        self.assertIn("id: 1\n", omitted.text)

    def test_sse_cursor_expired_only_below_retention_watermark(self) -> None:
        """M1 水位=0 不过期；模拟水位>0 时 after_seq=0 → 410（AC-35 走快照恢复）。"""

        from api import sse

        session = self.create_session()
        run_id = self.create_run_with_events(session["id"])

        # M1：水位为 0，任何合法游标都可回放。
        ok = self.get(f"/api/v2/runs/{run_id}/events", params={"after_seq": 0})
        self.assertEqual(ok.status_code, 200, ok.text)

        # 模拟事件已被压缩：水位 3 表示 seq<=3 不可回放，after_seq 至少为 2。
        with mock.patch.object(sse, "RETENTION_WATERMARK", 3):
            expired = self.get(
                f"/api/v2/runs/{run_id}/events", params={"after_seq": 0}
            )
            self.assertEqual(expired.status_code, 410, expired.text)
            self.assertEqual(
                expired.json()["error"]["code"], ErrorCode.EVENT_CURSOR_EXPIRED
            )

            boundary = self.get(
                f"/api/v2/runs/{run_id}/events", params={"after_seq": 2}
            )
            self.assertEqual(boundary.status_code, 200, boundary.text)
            self.assertNotIn("id: 2\n", boundary.text)

    def test_sse_invalid_cursor_errors(self) -> None:
        session = self.create_session()
        run_id = self.create_run_with_events(session["id"])

        negative = self.get(
            f"/api/v2/runs/{run_id}/events", params={"after_seq": -1}
        )
        self.assertEqual(negative.status_code, 422, negative.text)
        self.assertEqual(
            negative.json()["error"]["code"], ErrorCode.INVALID_EVENT_CURSOR
        )

        not_int = self.get(
            f"/api/v2/runs/{run_id}/events", headers={"Last-Event-ID": "abc"}
        )
        self.assertEqual(not_int.status_code, 422, not_int.text)
        self.assertEqual(
            not_int.json()["error"]["code"], ErrorCode.INVALID_EVENT_CURSOR
        )

        too_large = self.get(
            f"/api/v2/runs/{run_id}/events", params={"after_seq": 999}
        )
        self.assertEqual(too_large.status_code, 422, too_large.text)
        self.assertEqual(
            too_large.json()["error"]["code"], ErrorCode.INVALID_EVENT_CURSOR
        )

    def test_cancel_terminal_run_is_idempotent_200(self) -> None:
        session = self.create_session()
        run_id = self.create_run_with_events(session["id"])
        resp = self.post(f"/api/v2/runs/{run_id}/cancel")
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(resp.json()["status"], C.RunStatus.succeeded.value)


class DeleteAndAuthMigrationTests(V2ApiTestBase):
    def test_delete_session_requires_idempotency_key_and_is_soft(self) -> None:
        session = self.create_session()
        session_id = session["id"]

        missing_key = self.delete(f"/api/v2/sessions/{session_id}")
        self.assertEqual(missing_key.status_code, 422, missing_key.text)
        self.assertEqual(
            missing_key.json()["error"]["code"], ErrorCode.INVALID_REQUEST
        )

        headers = {"Idempotency-Key": str(uuid.uuid4())}
        first = self.delete(f"/api/v2/sessions/{session_id}", headers=headers)
        self.assertEqual(first.status_code, 202, first.text)
        payload = first.json()
        self.assertEqual(payload["session_id"], session_id)
        self.assertTrue(payload["deleted_at"])

        # 同 key 重放：返回同一 body
        replay = self.delete(f"/api/v2/sessions/{session_id}", headers=headers)
        self.assertEqual(replay.status_code, 202, replay.text)
        self.assertEqual(replay.json()["deleted_at"], payload["deleted_at"])

        # 软删：数据库仍有行
        with database.session_scope() as db:
            row = session_repo.get_session(db, session_id, include_deleted=True)
            self.assertIsNotNone(row)
            self.assertIsNotNone(row.deleted_at)

        # 所有读端点 404
        self.assertEqual(self.get(f"/api/v2/sessions/{session_id}").status_code, 404)
        self.assertEqual(
            self.get(f"/api/v2/sessions/{session_id}/messages").status_code, 404
        )
        self.assertEqual(
            self.get(f"/api/v2/sessions/{session_id}/product-state").status_code, 404
        )

    def test_verification_code_survives_process_cache_clear(self) -> None:
        email = f"code-{uuid.uuid4().hex[:8]}@example.com"
        captured: dict[str, str] = {}

        def fake_send(target: str, code: str) -> None:
            captured["email"] = target
            captured["code"] = code

        with mock.patch.object(auth, "_send_verification_email", side_effect=fake_send):
            self.assertEqual(auth.issue_verification_code(email), 60)

        self.assertEqual(captured["email"], email)
        code = captured["code"]

        # 模拟进程内缓存被清空（跨进程/重启场景）：DB 仍是权威。
        auth._verification_codes.clear()
        self.assertTrue(auth.verify_email_code(email, code))
        # 消费后不可复用
        self.assertFalse(auth.verify_email_code(email, code))

    def test_verification_code_rejects_too_many_attempts(self) -> None:
        email = f"attempts-{uuid.uuid4().hex[:8]}@example.com"
        captured: dict[str, str] = {}

        def fake_send(target: str, code: str) -> None:
            captured["code"] = code

        with mock.patch.object(auth, "_send_verification_email", side_effect=fake_send):
            auth.issue_verification_code(email)

        for _ in range(auth.MAX_VERIFY_ATTEMPTS):
            self.assertFalse(auth.verify_email_code(email, "000000"))
        # 超过尝试次数后，即使输入正确验证码也失败（防止爆破）。
        self.assertFalse(auth.verify_email_code(email, captured["code"]))


if __name__ == "__main__":
    unittest.main()
