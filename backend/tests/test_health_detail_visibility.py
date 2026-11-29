"""第 58 批：``/health/detail`` 的匿名可见性策略。

背景（R6 P2⑥）：``/health/detail`` 原先对匿名一律 401，外部监控只能看到
``/health`` 的一行状态——Worker 卡死、存档失败这类「能跑但坏了」的问题全被遮住。

策略：匿名可读「监控必需、不含业务数据」的子集；登录后仍是全量。
本用例守两件事：

1. 匿名视图确实带够监控字段（status / worker / queues / persistence / sandbox）；
2. 匿名视图确实漏不出去（无 llm 配置、无表行数、无命令白名单、无私有 dataset 名、无告警全文）。
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import unittest
from unittest import mock

BACKEND = pathlib.Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:  # pragma: no cover
    sys.path.insert(0, str(BACKEND))

import main  # noqa: E402
from core.config import settings  # noqa: E402
from tests.test_api_v2 import V2ApiTestBase  # noqa: E402

PRIVATE_REPO = "owner/private-db-sentinel"


class AnonymousDetailTests(V2ApiTestBase):
    def _anonymous(self) -> dict:
        resp = self.client.get("/health/detail")
        self.assertEqual(resp.status_code, 200, resp.text)
        return resp.json()

    def _full(self) -> dict:
        resp = self.get("/health/detail")
        self.assertEqual(resp.status_code, 200, resp.text)
        return resp.json()

    def test_anonymous_view_carries_monitoring_fields(self) -> None:
        body = self._anonymous()
        self.assertEqual(body["view"], "anonymous")
        for key in ("status", "services", "worker", "queues", "persistence", "storage", "sandbox"):
            self.assertIn(key, body, f"匿名视图缺监控字段 {key}")
        self.assertIn(body["status"], {"ok", "degraded"})
        worker = body["worker"]
        for key in ("running_runs", "queued_runs", "stalled", "hint", "db"):
            self.assertIn(key, worker, f"worker 块缺 {key}")
        self.assertIn("queued", body["queues"])
        self.assertIn("durable", body["persistence"])
        self.assertGreaterEqual(int(body["storage"]["db_bytes"]), 0)

    def test_anonymous_view_hides_business_and_config_detail(self) -> None:
        body = self._anonymous()
        payload = json.dumps(body, ensure_ascii=False).lower()
        self.assertNotIn("llm", body)
        self.assertNotIn("budget_limits", body)
        self.assertNotIn("report_quality", body)
        self.assertNotIn("warnings", body)
        self.assertNotIn("counts", body["storage"])
        self.assertNotIn("allowed_commands", body["sandbox"])
        for secret in ("api_key", "sk-", "base_url"):
            self.assertNotIn(secret, payload)
        self.assertIn("anonymous", payload)

    def test_anonymous_view_hides_private_snapshot_repo(self) -> None:
        """把环境伪装成 Space + 快照模式，确认 dataset 名不会漏给匿名调用。"""

        env = {
            "SPACE_ID": "owner/space",
            "DATABASE_URL": "",
            "DB_SNAPSHOT_REPO": PRIVATE_REPO,
            "DB_SNAPSHOT_TOKEN": "hf_token_for_test",
            "DB_SNAPSHOT_WRITE_DEBOUNCE_SECONDS": "5",
            "HF_TOKEN": "",
            "HF_API_TOKEN": "",
            "DB_SYNC_TOKEN": "",
        }
        with mock.patch.dict(os.environ, env, clear=False):
            body = self._anonymous()
            self.assertEqual(body["persistence"]["kind"], "snapshot")
            raw = json.dumps(body, ensure_ascii=False)
            self.assertNotIn(PRIVATE_REPO, raw, "匿名响应不得包含私有 dataset 名")
            self.assertTrue(body["persistence"]["write_triggered"])
            self.assertEqual(body["persistence"]["write_debounce_seconds"], 5)
            self.assertEqual(body["persistence"]["worst_case_loss_seconds"], 15)
            # 告警全文里本来带 repo 名 → 匿名视图必须整块不给
            self.assertNotIn("warnings", body)

            full = self._full()
            full_raw = json.dumps(full, ensure_ascii=False)
            self.assertIn(PRIVATE_REPO, full_raw, "登录后的全量视图应当能看到 repo 名")

    def test_status_matches_between_anonymous_and_full(self) -> None:
        anonymous = self._anonymous()["status"]
        full = self._full()["status"]
        self.assertEqual(anonymous, full, "同一次请求下两视图的顶层判定必须一致")

    def test_sandbox_flag_is_visible_but_allowlist_is_not(self) -> None:
        settings.loop_sandbox_enabled = True
        settings.loop_sandbox_allowed_commands = "python,node"
        body = self._anonymous()
        self.assertTrue(body["sandbox"]["enabled"])
        self.assertIn("沙箱", body["sandbox"]["note"] or "")
        full = self._full()
        self.assertEqual(full["sandbox"]["allowed_commands"], ["python", "node"])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
