"""账户级配额（第 32 批）：计量口径 / 门禁 / API。

覆盖三件事：
1. 计量口径：终结 Run 用真实 usage，在途/排队 Run 按预算上限预占；
2. 门禁：模型类命令超额抛 ``ACCOUNT_QUOTA_EXCEEDED``，同步命令仍可执行；
3. 接口：``GET /api/v2/quota`` 返回可用额度，超额时命令返回 429。
"""
from __future__ import annotations

import json
import shutil
import tempfile
import time
import unittest
import uuid
from pathlib import Path

from api.v2 import common as v2_common
from core.config import settings
from domain import contracts as C
from domain.errors import AppError, ErrorCode
from repositories import database, run_repo, session_repo
from repositories.database import RunRow
from services import quota_service
from tests.test_api_v2 import V2ApiTestBase

BACKEND = Path(__file__).resolve().parent.parent


class _QuotaCase(unittest.TestCase):
    """临时库 + 一个会话，用于直接读计量结果。"""

    def setUp(self) -> None:
        self._tmpdir = tempfile.mkdtemp(prefix="quota_", dir=str(BACKEND / ".tmp_tests"))
        database.configure(
            f"sqlite+pysqlite:///{(Path(self._tmpdir) / 'quota.db').as_posix()}", force=True
        )
        database.initialize_database(drop_first=True)
        self.owner = f"quota-{uuid.uuid4().hex[:8]}@example.com"
        with database.session_scope() as db:
            session = session_repo.create_session(
                db, owner_email=self.owner, problem_statement="配额测试会话"
            )
            self.session_id = session.id

    def tearDown(self) -> None:
        database.dispose_engine()
        shutil.rmtree(self._tmpdir, ignore_errors=True)

    def _add_run(
        self,
        *,
        status: str,
        usage: dict | None = None,
        budget: dict | None = None,
        owner_email: str | None = None,
    ) -> str:
        with database.session_scope() as db:
            run = run_repo.create_run(
                db,
                session_id=self.session_id,
                owner_email=owner_email or self.owner,
                request_id=f"quota-{uuid.uuid4().hex[:12]}",
                action=C.Action.clarify.value,
                input_hash="quota-hash",
                base_session_version=1,
                base_product_version=1,
                budget=budget
                or {"max_run_input_tokens": 1000, "max_run_output_tokens": 200, "max_upstream_calls": 2},
            )
            row = db.get(RunRow, run.id)
            row.status = C.RunStatus(status).value
            if usage is not None:
                row.usage_json = json.dumps(usage, ensure_ascii=False)
            return run.id

    def _limits(self, *, tokens: int = 0, calls: int = 0) -> None:
        original = (settings.account_daily_token_limit, settings.account_daily_call_limit)
        settings.account_daily_token_limit = tokens
        settings.account_daily_call_limit = calls
        self.addCleanup(
            lambda: (
                setattr(settings, "account_daily_token_limit", original[0]),
                setattr(settings, "account_daily_call_limit", original[1]),
            )
        )


class UsageTests(_QuotaCase):
    def test_terminal_usage_and_queued_reservation_are_both_counted(self) -> None:
        self._add_run(
            status="succeeded",
            usage={"prompt_tokens": 100, "completion_tokens": 50, "upstream_calls": 1},
        )
        self._add_run(status="queued")
        with database.session_scope() as db:
            stats = quota_service.usage_since(
                db, owner_email=self.owner, since_iso="2000-01-01T00:00:00Z"
            )
        self.assertEqual(stats["used_tokens"], 150)
        self.assertEqual(stats["used_calls"], 1)
        # Round155：排队且未开始的 Run 只按「一次最小上游调用」预占（4000 token / 1 次），
        # 不再按整段预算（1200 token / 2 次）预占；这里的预算比预占上限小，取预算值。
        self.assertEqual(stats["reserved_tokens"], 1200)
        self.assertEqual(stats["reserved_calls"], 1)

    def test_queued_reservation_is_capped_so_a_queue_cannot_exhaust_quota(self) -> None:
        """06-data P1-5：若干条排队任务不得凭整段预算把账户额度看起来顶爆。

        旧口径下 2 条排队 Run 各按 60000+14000 预占，直接把 5 万日限打穿；实际它们
        一次模型调用都没花。新口径只按最小调用预占，同样的排队量远低于上限。
        """

        queue_budget = {
            "max_run_input_tokens": 60000,
            "max_run_output_tokens": 14000,
            "max_upstream_calls": 8,
        }
        self._add_run(status="queued", budget=queue_budget)
        self._add_run(status="queued", budget=queue_budget)
        self._limits(tokens=50000, calls=0)
        with database.session_scope() as db:
            snap = quota_service.snapshot(db, owner_email=self.owner, now_epoch=int(time.time()))
        self.assertEqual(snap["reserved_tokens"], 8000)  # 2 * QUEUED_RESERVATION_TOKENS
        self.assertEqual(snap["reserved_calls"], 2)  # 2 * QUEUED_RESERVATION_CALLS
        self.assertFalse(snap["exceeded"])

    def test_started_run_reserves_its_full_budget(self) -> None:
        """已开始（被领取过）的 Run 仍按整段预算预占，在途任务不能越过配额。"""

        run_id = self._add_run(status="running")
        with database.session_scope() as db:
            row = db.get(RunRow, run_id)
            row.started_at = "2026-01-01T00:00:00Z"
        with database.session_scope() as db:
            stats = quota_service.usage_since(
                db, owner_email=self.owner, since_iso="2000-01-01T00:00:00Z"
            )
        self.assertEqual(stats["reserved_tokens"], 1200)
        self.assertEqual(stats["reserved_calls"], 2)

    def test_usage_is_attributed_to_run_owner_not_session_owner(self) -> None:
        """06-data P1-5：按 runs.owner_email 归集，共享会话不能把消耗串到会话所有者头上。"""

        other = "shared-collaborator@example.com"
        self._add_run(
            status="succeeded", usage={"prompt_tokens": 100, "completion_tokens": 0}
        )
        self._add_run(
            status="succeeded",
            usage={"prompt_tokens": 200, "completion_tokens": 0},
            owner_email=other,
        )
        with database.session_scope() as db:
            owner_stats = quota_service.usage_since(
                db, owner_email=self.owner, since_iso="2000-01-01T00:00:00Z"
            )
            other_stats = quota_service.usage_since(
                db, owner_email=other, since_iso="2000-01-01T00:00:00Z"
            )
        self.assertEqual(owner_stats["used_tokens"], 100)
        self.assertEqual(owner_stats["scanned_runs"], 1)
        self.assertEqual(other_stats["used_tokens"], 200)
        self.assertEqual(other_stats["scanned_runs"], 1)

    def test_other_owners_are_not_counted(self) -> None:
        self._add_run(status="succeeded", usage={"prompt_tokens": 500, "completion_tokens": 500})
        with database.session_scope() as db:
            stats = quota_service.usage_since(
                db, owner_email="someone-else@example.com", since_iso="2000-01-01T00:00:00Z"
            )
        self.assertEqual(stats["scanned_runs"], 0)
        self.assertEqual(stats["used_tokens"], 0)


class GateTests(_QuotaCase):
    def test_snapshot_is_disabled_when_limits_are_zero(self) -> None:
        # 0 表示不限；默认配额改为非 0（1_000_000 token / 200 调用）后必须显式置 0。
        self._limits(tokens=0, calls=0)
        with database.session_scope() as db:
            snap = quota_service.snapshot(
                db, owner_email=self.owner, now_epoch=int(time.time())
            )
        self.assertFalse(snap["enabled"])
        self.assertFalse(snap["exceeded"])
        self.assertEqual(snap["window_hours"], 24)
        self.assertTrue(snap["reset_at"].endswith("Z"))

    def test_reset_at_is_a_rolling_window_not_now_plus_24h(self) -> None:
        """06-data P1-5：reset_at 是「最老消耗离开窗口」的时刻，不是恒定 now+24h。"""

        now = int(time.time())
        run_id = self._add_run(status="succeeded", usage={"prompt_tokens": 100})
        created = now - 3600
        with database.session_scope() as db:
            db.get(RunRow, run_id).created_at = quota_service._iso(created)
        with database.session_scope() as db:
            snap = quota_service.snapshot(db, owner_email=self.owner, now_epoch=now)
        self.assertEqual(snap["reset_at"], quota_service._iso(created + 86400))
        self.assertNotEqual(snap["reset_at"], quota_service._iso(now + 86400))

    def test_reset_at_skips_to_the_run_that_brings_usage_back_under_limit(self) -> None:
        """超额时：从最老一条开始移出窗口，直到回到上限以下——reset_at 是那一刻。"""

        now = int(time.time())
        self._limits(tokens=100, calls=0)
        oldest = self._add_run(status="succeeded", usage={"prompt_tokens": 200})
        newest = self._add_run(status="succeeded", usage={"prompt_tokens": 50})
        oldest_created = now - 7200
        newest_created = now - 600
        with database.session_scope() as db:
            db.get(RunRow, oldest).created_at = quota_service._iso(oldest_created)
            db.get(RunRow, newest).created_at = quota_service._iso(newest_created)
        with database.session_scope() as db:
            snap = quota_service.snapshot(db, owner_email=self.owner, now_epoch=now)
        self.assertTrue(snap["exceeded"])
        self.assertEqual(snap["total_tokens"], 250)
        # 移出最老那条（200）后仅剩 50 < 100，所以 reset_at = 最老那条过期时刻。
        self.assertEqual(snap["reset_at"], quota_service._iso(oldest_created + 86400))
        self.assertNotEqual(snap["reset_at"], quota_service._iso(now + 86400))

    def test_runs_outside_the_window_are_not_counted(self) -> None:
        now = int(time.time())
        stale = self._add_run(status="succeeded", usage={"prompt_tokens": 900})
        with database.session_scope() as db:
            db.get(RunRow, stale).created_at = quota_service._iso(now - 90000)  # 25h 前
        self._limits(tokens=1000, calls=0)
        with database.session_scope() as db:
            snap = quota_service.snapshot(db, owner_email=self.owner, now_epoch=now)
        self.assertEqual(snap["used_tokens"], 0)
        self.assertFalse(snap["exceeded"])

    def test_default_limits_are_finite_and_enabled(self) -> None:
        """F8：默认配额必须有合理上限（不能让新账号无限烧，也不能小到拦掉一次 8 席 Run）。"""

        from core.config import settings

        self.assertGreater(settings.account_daily_token_limit, 0)
        self.assertGreater(settings.account_daily_call_limit, 0)
        self.assertGreaterEqual(settings.account_daily_call_limit, 16)  # 单轮八席最坏 16 次调用
        with database.session_scope() as db:
            snap = quota_service.snapshot(
                db, owner_email=self.owner, now_epoch=int(time.time())
            )
        self.assertTrue(snap["enabled"])
        self.assertFalse(snap["exceeded"])
        self.assertEqual(snap["token_limit"], settings.account_daily_token_limit)
        self.assertEqual(snap["call_limit"], settings.account_daily_call_limit)

    def test_async_action_is_rejected_when_quota_is_used_up(self) -> None:
        self._limits(tokens=1000, calls=0)
        # 一条在途 Run 的预算预占（1200 token）就已经超过 1000 上限
        self._add_run(status="queued")
        with database.session_scope() as db:
            with self.assertRaises(AppError) as ctx:
                quota_service.ensure_within_quota(
                    db,
                    owner_email=self.owner,
                    action=C.Action.brainstorm.value,
                    now_epoch=int(time.time()),
                )
        self.assertEqual(ctx.exception.code, ErrorCode.ACCOUNT_QUOTA_EXCEEDED)
        self.assertEqual(ctx.exception.http_status, 429)
        self.assertIn("额度", ctx.exception.message)
        self.assertEqual(ctx.exception.details["token_limit"], 1000)
        self.assertGreaterEqual(ctx.exception.details["total_tokens"], 1000)

    def test_sync_action_still_allowed_when_quota_is_used_up(self) -> None:
        self._limits(tokens=1000, calls=0)
        self._add_run(status="queued")
        with database.session_scope() as db:
            snap = quota_service.ensure_within_quota(
                db,
                owner_email=self.owner,
                action=C.Action.revise_brief.value,
                now_epoch=int(time.time()),
            )
        self.assertTrue(snap["exceeded"])
        self.assertTrue(
            C.Action.revise_brief.value in quota_service.EXEMPT_ACTION_VALUES
        )

    def test_call_limit_alone_can_reject(self) -> None:
        self._limits(tokens=0, calls=1)
        self._add_run(status="succeeded", usage={"upstream_calls": 1, "prompt_tokens": 10})
        with database.session_scope() as db:
            with self.assertRaises(AppError) as ctx:
                quota_service.ensure_within_quota(
                    db,
                    owner_email=self.owner,
                    action=C.Action.clarify.value,
                    now_epoch=int(time.time()),
                )
        self.assertEqual(ctx.exception.code, ErrorCode.ACCOUNT_QUOTA_EXCEEDED)
        self.assertEqual(ctx.exception.details["call_limit"], 1)


class QuotaApiTests(V2ApiTestBase):
    def setUp(self) -> None:
        super().setUp()
        database.reset_for_tests(
            f"sqlite+pysqlite:///{(Path(self._tmpdir) / 'test.db').as_posix()}"
        )
        v2_common.reset_module_cache()

    def test_quota_endpoint_reports_usage_and_limits(self) -> None:
        created = self.create_session()
        session_id = created["id"]
        original = (settings.account_daily_token_limit, settings.account_daily_call_limit)
        settings.account_daily_token_limit = 5_000_000
        settings.account_daily_call_limit = 100
        self.addCleanup(
            lambda: (
                setattr(settings, "account_daily_token_limit", original[0]),
                setattr(settings, "account_daily_call_limit", original[1]),
            )
        )
        resp = self.get("/api/v2/quota")
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertTrue(body["enabled"])
        self.assertEqual(body["token_limit"], 5_000_000)
        self.assertEqual(body["call_limit"], 100)
        self.assertGreaterEqual(body["reserved_tokens"], 0)
        self.assertIn("reset_at", body)
        # 新建会话时已排入一个 clarify Run（预算 60000+14000），应体现在预占里
        self.assertGreater(body["reserved_tokens"], 0)
        self.assertFalse(body["exceeded"])
        self.assertTrue(session_id)

    def test_command_is_rejected_with_429_when_quota_used_up(self) -> None:
        created = self.create_session()
        session_id = created["id"]
        original = (settings.account_daily_token_limit, settings.account_daily_call_limit)
        settings.account_daily_token_limit = 1_000
        settings.account_daily_call_limit = 0
        self.addCleanup(
            lambda: (
                setattr(settings, "account_daily_token_limit", original[0]),
                setattr(settings, "account_daily_call_limit", original[1]),
            )
        )
        resp = self.post(
            f"/api/v2/sessions/{session_id}/commands",
            json={
                "request_id": f"quota-api-{uuid.uuid4().hex[:10]}",
                "action": "brainstorm",
                "expected_session_version": created["session_version"],
                "payload": {"content": "请四位专家给出评审意见。", "target": "all"},
            },
        )
        self.assertEqual(resp.status_code, 429, resp.text)
        body = resp.json()
        self.assertEqual(body["error"]["code"], ErrorCode.ACCOUNT_QUOTA_EXCEEDED)
        self.assertIn("额度", body["error"]["message"])


    def test_creating_session_is_rejected_when_quota_used_up(self) -> None:
        original = (settings.account_daily_token_limit, settings.account_daily_call_limit)
        settings.account_daily_token_limit = 1_000
        settings.account_daily_call_limit = 0
        self.addCleanup(
            lambda: (
                setattr(settings, "account_daily_token_limit", original[0]),
                setattr(settings, "account_daily_call_limit", original[1]),
            )
        )
        # 第一个会话此时没有已用/预占，可以创建；但它会排入一个 clarify Run（预占 74000 token）
        first = self.post("/api/v2/sessions", json={"problem_statement": "配额门禁会话一"})
        self.assertEqual(first.status_code, 201, first.text)
        # 第二个会话立刻被拒：预占已经超过 1000 token 上限
        second = self.post("/api/v2/sessions", json={"problem_statement": "配额门禁会话二"})
        self.assertEqual(second.status_code, 429, second.text)
        self.assertEqual(
            second.json()["error"]["code"], ErrorCode.ACCOUNT_QUOTA_EXCEEDED
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
