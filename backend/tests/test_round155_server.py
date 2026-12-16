"""Round155（09-server / 06-data / 07-growth）服务端修复回归测试。

本文件集中覆盖本轮每一项修动的「机制性」证据；与既有测试重复的部分只在必要
时保留（既有测试文件仍负责各自的原有覆盖意图）。
"""
from __future__ import annotations

import ast
import importlib.util
import os
import threading
import unittest
import uuid
from pathlib import Path
from unittest import mock

from sqlalchemy import func, inspect, select, text

import main
from domain.contracts import Action, CommandRequest, new_request_id
from domain.errors import AppError, ErrorCode
from repositories import database, run_repo, session_repo
from repositories.database import RunRow, session_scope
from services import command_service
from tests._command_service_helpers import CommandTestCase, NOW_EPOCH, NOW_ISO, OWNER
from tests.test_api_v2 import ErrorCode as ApiErrorCode
from tests.test_api_v2 import V2ApiTestBase
from tests.test_api_v2_audit import AuditEndpointTests


class SharedAuditReadTests(AuditEndpointTests):
    """09-server P1：共享会话的 editor/viewer 也能读审计（不再只认 owner）。"""

    def _share(self, session_id: str, email: str, role: str) -> None:
        resp = self.post(
            f"/api/v2/sessions/{session_id}/shares",
            json={"email": email, "role": role},
        )
        self.assertEqual(resp.status_code, 201, resp.text)

    def test_shared_viewer_can_read_audit(self) -> None:
        session = self.create_session()
        audit_id, active_question_id = self._seed_active_audit(session["id"])
        viewer = f"viewer-{uuid.uuid4().hex[:8]}@example.com"
        self._share(session["id"], viewer, "viewer")

        resp = self.get(f"/api/v2/audits/{audit_id}", email=viewer)
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["id"], audit_id)
        self.assertEqual(body["session_id"], session["id"])
        self.assertEqual(body["active_question_id"], active_question_id)
        self.assertEqual([q["ordinal"] for q in body["questions"]], [1, 2])

    def test_shared_editor_can_read_audit(self) -> None:
        session = self.create_session()
        audit_id, _ = self._seed_active_audit(session["id"])
        editor = f"editor-{uuid.uuid4().hex[:8]}@example.com"
        self._share(session["id"], editor, "editor")

        resp = self.get(f"/api/v2/audits/{audit_id}", email=editor)
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(resp.json()["id"], audit_id)

    def test_non_member_still_gets_403_without_leaking_body(self) -> None:
        session = self.create_session()
        audit_id, _ = self._seed_active_audit(session["id"])
        stranger = f"stranger-{uuid.uuid4().hex[:8]}@example.com"

        resp = self.get(f"/api/v2/audits/{audit_id}", email=stranger)
        self.assertEqual(resp.status_code, 403, resp.text)
        self.assertEqual(resp.json()["error"]["code"], ApiErrorCode.FORBIDDEN)
        self.assertNotIn("questions", resp.json())

    def test_missing_audit_is_404(self) -> None:
        session = self.create_session()
        resp = self.get(f"/api/v2/audits/{uuid.uuid4().hex}")
        self.assertEqual(resp.status_code, 404, resp.text)
        self.assertEqual(resp.json()["error"]["code"], ApiErrorCode.NOT_FOUND)


class SingleActiveRunTests(CommandTestCase):
    """09-server P1：单会话至多一个活动 Run（条件 UPDATE 占位，非「检查后建行」）。"""

    def _submit_clarify(self, session_id: str, request_id: str | None = None):
        command = CommandRequest(
            request_id=request_id or new_request_id(),
            action=Action.clarify,
            payload={"content": f"并发提交问题 {uuid.uuid4().hex[:6]}"},
        )
        with session_scope() as db:
            return command_service.submit_command(
                db,
                owner_email=OWNER,
                session_id=session_id,
                command=command,
                now_iso=NOW_ISO,
                now_epoch=NOW_EPOCH,
            )

    def test_second_submit_is_rejected_with_active_run_id(self) -> None:
        session_id = self.make_session()
        first = self._submit_clarify(session_id)

        with self.assertRaises(AppError) as ctx:
            self._submit_clarify(session_id)
        self.assertEqual(ctx.exception.code, ErrorCode.SESSION_BUSY)
        self.assertEqual(ctx.exception.details.get("active_run_id"), first.run_id)

        with session_scope() as db:
            session = session_repo.require_session(db, session_id, owner_email=OWNER)
            # 占位 token 必须已被真实 Run ID 覆盖，不能把 "pending:*" 留在库里。
            self.assertEqual(session.active_run_id, first.run_id)
            self.assertEqual(session.active_run_id, run_repo.active_run_for_session(db, session_id).id)

    def test_concurrent_submits_create_exactly_one_run(self) -> None:
        """两个连接同时提交不同 request_id：恰好一个 Run 建出，另一个收到冲突。

        旧实现「先查活动 Run、再建行」时两个事务都可能通过检查；新实现把占位做成
        会话行的条件 UPDATE，写事务串行化后落败方只能拿到 SESSION_BUSY。
        """

        session_id = self.make_session()
        request_ids = [new_request_id(), new_request_id()]
        barrier = threading.Barrier(2)
        results: list[tuple[str, object]] = []
        lock = threading.Lock()

        def race(request_id: str) -> None:
            command = CommandRequest(
                request_id=request_id,
                action=Action.clarify,
                payload={"content": f"并发提交 {request_id}"},
            )
            try:
                barrier.wait(timeout=10)
                with session_scope() as db:
                    receipt = command_service.submit_command(
                        db,
                        owner_email=OWNER,
                        session_id=session_id,
                        command=command,
                        now_iso=NOW_ISO,
                        now_epoch=NOW_EPOCH,
                    )
                outcome: tuple[str, object] = ("ok", receipt)
            except AppError as exc:  # 预期的冲突路径
                outcome = ("conflict", exc.code)
            except Exception as exc:  # noqa: BLE001 - 记录真实异常用于断言
                outcome = ("error", repr(exc))
            with lock:
                results.append(outcome)

        threads = [
            threading.Thread(target=race, args=(request_id,), daemon=True)
            for request_id in request_ids
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        self.assertEqual(len(results), 2, results)

        succeeded = [payload for kind, payload in results if kind == "ok"]
        conflicts = [payload for kind, payload in results if kind == "conflict"]
        self.assertEqual(len(succeeded), 1, results)
        self.assertEqual(conflicts, [ErrorCode.SESSION_BUSY], results)

        winner_run_id = succeeded[0].run_id
        with session_scope() as db:
            from sqlalchemy import func, select

            from repositories.database import RunRow

            run_count = db.execute(
                select(func.count(RunRow.id)).where(
                    RunRow.session_id == session_id,
                    RunRow.request_id.in_(request_ids),
                )
            ).scalar_one()
            session = session_repo.require_session(db, session_id, owner_email=OWNER)
            self.assertEqual(run_count, 1)
            self.assertEqual(session.active_run_id, winner_run_id)
            # 数据不能被冲突请求破坏：只有一个活动 Run，且它就是胜出者的 Run。
            self.assertEqual(run_repo.active_run_for_session(db, session_id).id, winner_run_id)


class ClaimPaginationTests(CommandTestCase):
    """09-server P2：候选被挡住时继续翻页，而不是只看最早 8 条就收手。"""

    def _make_run(
        self,
        session_id: str,
        *,
        run_id: str,
        created_at: str,
        blocked: bool = False,
    ) -> str:
        from repositories.database import RunRow

        with session_scope() as db:
            run = run_repo.create_run(
                db,
                session_id=session_id,
                owner_email=OWNER,
                request_id=new_request_id(),
                action="clarify",
                input_hash="hash",
                base_session_version=1,
                base_product_version=1,
                now_iso=created_at,
                run_id=run_id,
            )
            if blocked:
                # 模拟「看起来是候选、但条件 UPDATE 会挡住」的行：queued 却残留
                # lease_owner（例如异常进程留下的一致性瑕疵）。SELECT 只看 status，
                # 真正领取的 UPDATE 还要求 lease_owner IS NULL，于是 rowcount=0 被跳过。
                row = db.get(RunRow, run.id)
                row.lease_owner = "ghost-worker"
                row.lease_expires_at = NOW_EPOCH + 3600
            db.flush()
        return run_id

    def test_candidate_beyond_first_eight_is_claimed(self) -> None:
        session_id = self.make_session()
        # 前 9 条候选全部会被条件 UPDATE 挡住（旧实现只看 8 条 → 返回 None）。
        for index in range(9):
            self._make_run(
                session_id,
                run_id=f"blocked-{index}",
                created_at=f"2026-01-01T00:00:{index:02d}Z",
                blocked=True,
            )
        # 第 10 条是真正可领取的排队任务（created_at 排在最后）。
        good_id = self._make_run(
            session_id, run_id="claimable-good", created_at="2026-01-01T00:00:59Z"
        )

        from repositories import run_claim

        with session_scope() as db:
            claimed = run_repo.claim_next_run(
                db, worker_id="w-page", now_epoch=NOW_EPOCH, lease_seconds=30
            )
        self.assertIsNotNone(claimed, "第 9 条之后的可领取 Run 不应被前 8 条挡住")
        self.assertEqual(claimed.id, good_id)
        self.assertEqual(claimed.lease_owner, "w-page")
        self.assertEqual(claimed.status, "running")
        # 被跳过的行原样保留，不能因跳过而被误改。
        with session_scope() as db:
            from repositories.database import RunRow

            blocked = db.get(RunRow, "blocked-0")
            self.assertEqual(blocked.status, "queued")
            self.assertEqual(blocked.lease_owner, "ghost-worker")

    def test_scan_limit_prevents_unbounded_scan(self) -> None:
        from repositories import run_claim

        session_id = self.make_session()
        # 超过扫描上限（512）的候选全部被挡住；claim 必须停在 512 条以内而不是无限扫。
        for index in range(run_claim._CLAIM_CANDIDATE_SCAN_LIMIT + 1):
            self._make_run(
                session_id,
                run_id=f"blocked-scan-{index:04d}",
                created_at=f"2026-01-01T{index // 3600:02d}:{(index // 60) % 60:02d}:{index % 60:02d}Z",
                blocked=True,
            )
        self._make_run(
            session_id, run_id="claimable-after-limit", created_at="2026-01-02T00:00:00Z"
        )
        with session_scope() as db:
            claimed = run_repo.claim_next_run(
                db, worker_id="w-limit", now_epoch=NOW_EPOCH, lease_seconds=30
            )
        self.assertIsNone(claimed)


class ObservabilityCounterTests(CommandTestCase):
    """09-server P1：claim_retry / lease_lost / discarded_tx 在异常发生点累加。"""

    def setUp(self) -> None:
        super().setUp()
        from repositories import run_claim

        run_claim.reset_observability_counters()

    def tearDown(self) -> None:
        from repositories import run_claim

        run_claim.reset_observability_counters()
        super().tearDown()

    def test_counters_start_at_zero_and_are_readable(self) -> None:
        from repositories import run_claim

        counters = run_claim.observability_counters()
        self.assertEqual(
            set(counters),
            {"claim_retry", "claim_failed", "lease_lost", "discarded_tx"},
        )
        self.assertTrue(all(value == 0 for value in counters.values()), counters)

    def test_lease_loss_paths_increment_counter(self) -> None:
        from repositories import run_claim

        session_id = self.make_session()
        with session_scope() as db:
            run = run_repo.create_run(
                db,
                session_id=session_id,
                owner_email=OWNER,
                request_id=new_request_id(),
                action="clarify",
                input_hash="hash",
                base_session_version=1,
                base_product_version=1,
                now_iso=NOW_ISO,
                run_id="lease-counter-run",
            )
            claimed = run_repo.claim_next_run(
                db, worker_id="w-owner", now_epoch=NOW_EPOCH, lease_seconds=30
            )
        self.assertEqual(claimed.id, run.id)
        self.assertEqual(run_claim.observability_counters()["lease_lost"], 0)

        # 1) 续租失败 → lease_lost +1
        with session_scope() as db:
            row = run_repo.get_run(db, run.id)
            self.assertFalse(
                run_repo.renew_lease(
                    db,
                    row,
                    worker_id="w-other",
                    lease_epoch=row.lease_epoch,
                    now_epoch=NOW_EPOCH,
                    lease_seconds=30,
                )
            )
        self.assertEqual(run_claim.observability_counters()["lease_lost"], 1)

        # 2) 账本写回失败 → lease_lost +1
        with session_scope() as db:
            row = run_repo.get_run(db, run.id)
            self.assertFalse(
                run_repo.save_usage(
                    db,
                    row,
                    usage={"prompt_tokens": 1},
                    worker_id="w-other",
                    lease_epoch=int(row.lease_epoch),
                )
            )
        self.assertEqual(run_claim.observability_counters()["lease_lost"], 2)

        # 3) 迟到终结提交 → LEASE_LOST 且 lease_lost +1
        with session_scope() as db:
            row = run_repo.get_run(db, run.id)
            with self.assertRaises(AppError) as ctx:
                run_repo.release_run(
                    db,
                    row,
                    worker_id="w-other",
                    lease_epoch=int(row.lease_epoch),
                    status="succeeded",
                )
        self.assertEqual(ctx.exception.code, ErrorCode.LEASE_LOST)
        self.assertEqual(run_claim.observability_counters()["lease_lost"], 3)
        # 计数器同时落盘：Worker 与 API 分进程部署时，API 的 /health 仍能读到。
        persisted = run_claim.persisted_observability()
        self.assertEqual(persisted["lease_lost"], 3)
        self.assertEqual(persisted["claim_retry"], 0)

    def test_claim_retry_and_discarded_tx_are_counted(self) -> None:
        from unittest import mock

        from sqlalchemy.exc import OperationalError

        from repositories import run_claim

        locked = OperationalError("UPDATE runs SET ...", None, Exception("database is locked"))
        with session_scope() as db, mock.patch.object(
            run_claim, "_claim_once", side_effect=[locked, None]
        ) as patched, mock.patch.object(run_claim.time, "sleep"):
            result = run_claim.claim_next_run(db, worker_id="w-retry", now_epoch=NOW_EPOCH, attempts=2)
        self.assertIsNone(result)
        self.assertEqual(patched.call_count, 2)
        counters = run_claim.observability_counters()
        self.assertEqual(counters["claim_retry"], 1)
        self.assertEqual(counters["discarded_tx"], 1)
        self.assertEqual(counters["claim_failed"], 0)

        # 重试耗尽：claim_failed 也要累加。
        with session_scope() as db, mock.patch.object(
            run_claim, "_claim_once", side_effect=[locked, locked]
        ), mock.patch.object(run_claim.time, "sleep"):
            result = run_claim.claim_next_run(db, worker_id="w-retry", now_epoch=NOW_EPOCH, attempts=2)
        self.assertIsNone(result)
        counters = run_claim.observability_counters()
        self.assertEqual(counters["claim_retry"], 3)
        self.assertEqual(counters["discarded_tx"], 3)
        self.assertEqual(counters["claim_failed"], 1)
        persisted = run_claim.persisted_observability()
        self.assertEqual(persisted["claim_retry"], 3)
        self.assertEqual(persisted["discarded_tx"], 3)
        self.assertEqual(persisted["claim_failed"], 1)

    def test_worker_counters_are_persisted_for_the_api_process(self) -> None:
        """Worker 进程累加的计数器落盘；API 进程模块计数为 0 时 /health 合并仍可见。"""

        from repositories import run_claim

        run_claim.record_observability("claim_retry")
        persisted = run_claim.persisted_observability()
        self.assertEqual(persisted["claim_retry"], 1)
        self.assertEqual(persisted["lease_lost"], 0)
        zeros = {"claim_retry": 0, "claim_failed": 0, "lease_lost": 0, "discarded_tx": 0}
        with mock.patch.object(run_claim, "observability_counters", return_value=zeros):
            merged = main._health_observability()
        self.assertEqual(merged["claim_retry"], 1)
        self.assertEqual(merged["lease_lost"], 0)


class Round155HealthTests(V2ApiTestBase):
    """/health 可观测字段（09-server P1 + 03-knowledge P2-1/P2-3）。"""

    def test_health_reports_queue_and_observability_fields(self) -> None:
        resp = self.get("/health")
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertIn("queue", body)
        self.assertEqual(
            set(body["queue"]),
            {"queued", "running", "interrupted", "cancel_requested"},
        )
        self.assertIn("restore_failed", body)
        self.assertIn("upload_blocked", body)
        self.assertIn("claim_retry", body)
        self.assertIn("lease_lost", body)
        self.assertIn("knowledge_chunks", body)
        self.assertIn("knowledge_index_mtime", body)
        self.assertIn("rag_health", body)
        # 既有字段必须保留
        self.assertIn("status", body)
        self.assertIn("build", body)
        self.assertIn("features", body)

    def test_queue_counts_match_run_status_distribution(self) -> None:
        # 造四种状态各一条（直接写库，不经过命令层），/health 必须与 DB 聚合一致。
        created = self.create_session()
        session_id = created["id"]
        with session_scope() as db:
            base = run_repo.active_run_for_session(db, session_id)
            self.assertIsNotNone(base)
            for status in ("running", "interrupted", "cancel_requested"):
                run = run_repo.create_run(
                    db,
                    session_id=session_id,
                    owner_email=self.email,
                    request_id=f"req-{uuid.uuid4().hex}",
                    action="clarify",
                    input_hash="hash",
                    base_session_version=1,
                    base_product_version=1,
                )
                row = db.get(RunRow, run.id)
                row.status = status
            queued_row = db.get(RunRow, base.id)
            queued_row.status = "queued"
        with session_scope() as db:
            expected = {
                str(status): int(count)
                for status, count in db.execute(
                    select(RunRow.status, func.count())
                    .where(
                        RunRow.status.in_(
                            ["queued", "running", "interrupted", "cancel_requested"]
                        )
                    )
                    .group_by(RunRow.status)
                ).all()
            }
        resp = self.get("/health")
        self.assertEqual(resp.status_code, 200, resp.text)
        queue = resp.json()["queue"]
        for key in ("queued", "running", "interrupted", "cancel_requested"):
            self.assertEqual(queue[key], expected.get(key, 0), key)
        self.assertEqual(queue["running"], 1)
        self.assertEqual(queue["interrupted"], 1)
        self.assertEqual(queue["cancel_requested"], 1)
        self.assertGreaterEqual(queue["queued"], 1)

    def test_uploader_restore_failure_is_surfaced_without_leaking_error(self) -> None:
        class _FailedUploader:
            def status(self):
                return {
                    "restore_failed": True,
                    "upload_blocked": True,
                    "restore_error": "restore failed: secret-repo-name/token",
                }

        with mock.patch.object(main, "_SNAPSHOT_UPLOADER", _FailedUploader()):
            resp = self.get("/health")
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertTrue(body["restore_failed"])
        self.assertTrue(body["upload_blocked"])
        # 公开 /health 不暴露恢复错误细节（仓库名/路径/令牌等）
        self.assertNotIn("secret-repo-name", resp.text)
        self.assertNotIn("restore_error", body)

    def test_restore_failure_marker_is_read_when_uploader_is_absent(self) -> None:
        # 恢复失败后容器降级运行、上传线程未启动：仍要能从标记文件看出异常。
        with (
            mock.patch.object(main, "_SNAPSHOT_UPLOADER", None),
            mock.patch(
                "core.db_snapshot.snapshot_config",
                return_value={"enabled": False, "local_path": "/tmp/x/app.db"},
            ),
            mock.patch(
                "core.db_snapshot.read_restore_failure",
                return_value={"reason": "download failed"},
            ),
        ):
            resp = self.get("/health")
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertTrue(body["restore_failed"])
        self.assertTrue(body["upload_blocked"])

    def test_observability_counters_are_surfaced(self) -> None:
        fake = {
            "claim_retry": 7,
            "claim_failed": 2,
            "lease_lost": 3,
            "discarded_tx": 5,
        }
        with (
            mock.patch(
                "repositories.run_claim.observability_counters", return_value=fake
            ),
            mock.patch("repositories.run_claim.persisted_observability", return_value={}),
        ):
            resp = self.get("/health")
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["claim_retry"], 7)
        self.assertEqual(body["lease_lost"], 3)
        self.assertEqual(body["claim_failed"], 2)
        self.assertEqual(body["discarded_tx"], 5)

    def test_worker_side_counters_are_merged_into_health(self) -> None:
        # API 与 Worker 分进程：API 进程模块计数为 0，Worker 的落盘计数要能透出；
        # 同键取较大值，避免同进程时重复累加。
        zeros = {"claim_retry": 0, "claim_failed": 0, "lease_lost": 0, "discarded_tx": 0}
        persisted = {
            "claim_retry": 4,
            "claim_failed": 1,
            "lease_lost": 2,
            "discarded_tx": 3,
        }
        with (
            mock.patch(
                "repositories.run_claim.observability_counters", return_value=zeros
            ),
            mock.patch(
                "repositories.run_claim.persisted_observability", return_value=persisted
            ),
        ):
            resp = self.get("/health")
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["claim_retry"], 4)
        self.assertEqual(body["claim_failed"], 1)
        self.assertEqual(body["lease_lost"], 2)
        self.assertEqual(body["discarded_tx"], 3)

    def test_health_stays_200_when_rag_and_queue_probes_fail(self) -> None:
        with (
            mock.patch("rag.retriever.health", side_effect=RuntimeError("rag down")),
            mock.patch(
                "repositories.database.session_scope",
                side_effect=RuntimeError("db down"),
            ),
        ):
            resp = self.get("/health")
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["rag_health"], {})
        self.assertIsNone(body["knowledge_chunks"])
        self.assertIsNone(body["knowledge_index_mtime"])
        self.assertEqual(
            body["queue"],
            {"queued": 0, "running": 0, "interrupted": 0, "cancel_requested": 0},
        )
        # 既有字段仍在
        self.assertIn("status", body)
        self.assertIn("build", body)

    def test_rag_health_reports_chunks_and_index_mtime(self) -> None:
        resp = self.get("/health")
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertIsInstance(body["rag_health"], dict)
        chunks = body["rag_health"].get("chunks")
        if chunks is not None:
            self.assertEqual(body["knowledge_chunks"], int(chunks))
        if body["knowledge_index_mtime"] is not None:
            self.assertRegex(
                body["knowledge_index_mtime"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"
            )


class EvidenceSingleTransactionTests(V2ApiTestBase):
    """09-server P2：证据读取的鉴权与读取在同一事务内完成（不再两次 open_db）。"""

    def _seed_private_evidence(self) -> tuple[str, str]:
        session = self.create_session()
        session_id = session["id"]
        with session_scope() as db:
            row = session_repo.require_session(db, session_id, owner_email=self.email)
            evidence = session_repo.add_evidence(
                db,
                row,
                kind="user_statement",
                title="用户访谈",
                excerpt="用户说周报最耗时的是整理群聊记录",
                created_by=self.email,
            )
            return session_id, evidence.id

    def test_evidence_read_opens_one_transaction_for_auth_and_payload(self) -> None:
        from api.v2 import common as v2_common

        _session_id, evidence_id = self._seed_private_evidence()
        real_open_db = v2_common.open_db
        calls: list[int] = []

        def counting_open_db():
            calls.append(1)
            return real_open_db()

        with mock.patch.object(v2_common, "open_db", side_effect=counting_open_db):
            resp = self.get(f"/api/v2/evidence/{evidence_id}")
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(resp.json()["id"], evidence_id)
        self.assertEqual(len(calls), 1, "鉴权+读取必须共用同一个事务")

    def test_nested_evidence_read_opens_one_transaction(self) -> None:
        from api.v2 import common as v2_common

        session_id, evidence_id = self._seed_private_evidence()
        real_open_db = v2_common.open_db
        calls: list[int] = []

        def counting_open_db():
            calls.append(1)
            return real_open_db()

        with mock.patch.object(v2_common, "open_db", side_effect=counting_open_db):
            resp = self.get(
                f"/api/v2/sessions/{session_id}/evidence/{evidence_id}"
            )
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(resp.json()["id"], evidence_id)
        self.assertEqual(len(calls), 1, "鉴权+读取必须共用同一个事务")

    def test_non_member_cannot_read_private_evidence(self) -> None:
        _session_id, evidence_id = self._seed_private_evidence()
        resp = self.get(
            f"/api/v2/evidence/{evidence_id}",
            email=f"stranger-{uuid.uuid4().hex[:8]}@example.com",
        )
        self.assertEqual(resp.status_code, 403, resp.text)
        self.assertEqual(resp.json()["error"]["code"], ApiErrorCode.FORBIDDEN)
        self.assertNotIn("用户访谈", resp.text)

    def test_shared_viewer_can_read_private_evidence(self) -> None:
        session_id, evidence_id = self._seed_private_evidence()
        viewer = f"viewer-{uuid.uuid4().hex[:8]}@example.com"
        shared = self.post(
            f"/api/v2/sessions/{session_id}/shares",
            json={"email": viewer, "role": "viewer"},
        )
        self.assertEqual(shared.status_code, 201, shared.text)
        resp = self.get(f"/api/v2/evidence/{evidence_id}", email=viewer)
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(resp.json()["id"], evidence_id)


class SchemaUpgradeTests(V2ApiTestBase):
    """09-server P1（可选 schema 迁移）：无版本号迁移框架的现状回归。

    round154 只新增 ``report_links`` 表：``create_all`` 会为旧库补建缺失表，已有表的
    加列由 ``add_missing_columns`` / ``_additive_schema_upgrade`` 幂等兜底。真正引入
    ``schema_migrations`` 版本表需要改 ``repositories/database.py``（不在本任务写域），
    已写入交付报告交给 lead 评估。
    """

    def test_create_all_recreates_missing_new_table_and_upgrade_is_idempotent(self) -> None:
        with session_scope() as db:
            self.assertIn("report_links", set(inspect(db.get_bind()).get_table_names()))
            db.execute(text("DROP TABLE report_links"))
        database.initialize_database()
        with session_scope() as db:
            self.assertIn("report_links", set(inspect(db.get_bind()).get_table_names()))
        # 重复执行升级路径不报错、不丢表（幂等）。
        database.initialize_database()
        with session_scope() as db:
            self.assertIn("report_links", set(inspect(db.get_bind()).get_table_names()))


class ContainerStartDefaultsTests(unittest.TestCase):
    """09-server P1：容器启动器默认只信任回环+私网代理，且仍可用环境变量覆盖。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.path = Path(__file__).resolve().parents[2] / "scripts" / "container_start.py"
        spec = importlib.util.spec_from_file_location("round155_container_start", cls.path)
        assert spec and spec.loader
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)
        cls.source = cls.path.read_text(encoding="utf-8")

    def test_default_does_not_trust_arbitrary_forwarded_for(self) -> None:
        default = self.module.DEFAULT_FORWARDED_ALLOW_IPS
        self.assertNotIn("*", default)
        trusted = [part.strip() for part in default.split(",") if part.strip()]
        self.assertEqual(
            trusted,
            ["127.0.0.1", "::1", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"],
        )

    def test_env_override_still_wins_and_empty_value_falls_back(self) -> None:
        with mock.patch.dict(os.environ, {"FORWARDED_ALLOW_IPS": "203.0.113.7,10.0.0.0/8"}):
            self.assertEqual(
                self.module._default_forwarded_allow_ips(), "203.0.113.7,10.0.0.0/8"
            )
        with mock.patch.dict(os.environ, {"FORWARDED_ALLOW_IPS": "  "}):
            self.assertEqual(
                self.module._default_forwarded_allow_ips(),
                self.module.DEFAULT_FORWARDED_ALLOW_IPS,
            )
        # 环境变量未设置（删除）时也回落安全默认，而不是 "*"。
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FORWARDED_ALLOW_IPS", None)
            self.assertEqual(
                self.module._default_forwarded_allow_ips(),
                self.module.DEFAULT_FORWARDED_ALLOW_IPS,
            )

    def test_parser_wires_helper_and_keeps_proxy_headers(self) -> None:
        self.assertIn("default=_default_forwarded_allow_ips()", self.source)
        self.assertIn('"--proxy-headers"', self.source)
        self.assertIn("args.forwarded_allow_ips", self.source)
        # 启动器保持纯标准库（与 test_deployment_assets 的约束一致）。
        tree = ast.parse(self.source)
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertLessEqual(
            imported,
            {"argparse", "os", "signal", "subprocess", "sys", "time", "__future__"},
        )

    def test_shutdown_grace_is_long_enough_for_inflight_work(self) -> None:
        # 单次快照上传超时 60s、Worker 收尾可能正在写库：宽限不应再是 15s。
        self.assertGreaterEqual(self.module.SHUTDOWN_GRACE_SECONDS, 30.0)
        self.assertIn("SHUTDOWN_GRACE_SECONDS", self.source)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
