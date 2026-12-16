"""F1 匿名埋点端点 + F6 登录方式邮箱脱敏用例。

覆盖：
1. ``POST /api/v2/events`` 匿名可写、落 jsonl、不落明文 IP/邮箱/查询串；
2. 未知事件/超限 props 被静默忽略或裁剪，不报错；
3. 单 IP 超过 60 次/分钟返回 429；
4. 真实 app 里该路径在鉴权中间件白名单内（匿名可达），其他受保护接口仍 401；
5. ``/api/auth/methods`` 的 ``password_emails`` 只返回脱敏形态。
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import auth_routes
from api.errors import install_error_handlers
from api.v2 import events
from tests.test_api_v2 import V2ApiTestBase


class EventsEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._events_path = Path(self._tmp.name) / "analytics" / "events.jsonl"
        self._env = patch.dict(
            os.environ, {"ANALYTICS_EVENTS_PATH": str(self._events_path)}, clear=False
        )
        self._env.start()
        events._ip_windows.clear()
        events._global_window = (0, 0)
        app = FastAPI()
        install_error_handlers(app)
        app.include_router(events.router)
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        self._env.stop()
        self._tmp.cleanup()

    def _rows(self) -> list[dict]:
        if not self._events_path.exists():
            return []
        text = self._events_path.read_text(encoding="utf-8")
        return [json.loads(line) for line in text.splitlines() if line.strip()]

    def test_anonymous_event_is_appended_without_pii(self) -> None:
        resp = self.client.post(
            "/api/v2/events",
            json={
                "event": "landing_view",
                "props": {
                    "source": "google",
                    "q": "x" * 500,
                    "nested": {"a": 1},
                    "count": 3,
                    "flag": True,
                },
                "path": "/?token=secret-value#frag",
            },
        )
        self.assertEqual(resp.status_code, 202, resp.text)
        self.assertEqual(resp.json(), {"ok": True, "recorded": True})

        rows = self._rows()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["event"], "landing_view")
        self.assertEqual(row["path"], "/")
        self.assertEqual(row["props"]["source"], "google")
        self.assertEqual(len(row["props"]["q"]), events.MAX_PROP_STR)
        self.assertNotIn("nested", row["props"])
        self.assertEqual(row["props"]["count"], 3)
        self.assertTrue(row["props"]["flag"])
        self.assertFalse(row["authed"])
        self.assertIsNone(row["user"])
        self.assertEqual(len(row["ip"]), 16)
        raw = self._events_path.read_text(encoding="utf-8")
        self.assertNotIn("secret-value", raw)
        self.assertNotIn("127.0.0.1", raw)

    def test_unknown_event_is_ignored_without_writing(self) -> None:
        resp = self.client.post("/api/v2/events", json={"event": "not_a_real_event"})
        self.assertEqual(resp.status_code, 202, resp.text)
        self.assertEqual(resp.json(), {"ok": True, "recorded": False})
        self.assertEqual(self._rows(), [])

    def test_props_are_capped_at_eight_keys(self) -> None:
        props = {f"k{index}": index for index in range(20)}
        resp = self.client.post("/api/v2/events", json={"event": "problem_submit", "props": props})
        self.assertEqual(resp.status_code, 202, resp.text)
        row = self._rows()[0]
        self.assertEqual(len(row["props"]), events.MAX_PROPS)

    def test_payload_too_large_is_rejected(self) -> None:
        resp = self.client.post(
            "/api/v2/events",
            content=json.dumps({"event": "landing_view", "props": {"blob": "x" * 8192}}),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(resp.status_code, 422, resp.text)
        self.assertEqual(self._rows(), [])

    def test_rate_limit_per_ip(self) -> None:
        for _ in range(events.IP_RATE_LIMIT):
            resp = self.client.post("/api/v2/events", json={"event": "landing_view"})
            self.assertEqual(resp.status_code, 202, resp.text)
        resp = self.client.post("/api/v2/events", json={"event": "landing_view"})
        self.assertEqual(resp.status_code, 429, resp.text)
        self.assertEqual(resp.json()["error"]["code"], "RATE_LIMITED")
        # 被限流的请求不写文件
        self.assertEqual(len(self._rows()), events.IP_RATE_LIMIT)


class EventsPublicRouteTests(V2ApiTestBase):
    """真实 app：埋点路径必须在鉴权中间件白名单里，其他接口仍需登录。"""

    def setUp(self) -> None:
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory()
        self._events_path = Path(self._tmp.name) / "events.jsonl"
        self._env = patch.dict(
            os.environ, {"ANALYTICS_EVENTS_PATH": str(self._events_path)}, clear=False
        )
        self._env.start()
        events._ip_windows.clear()
        events._global_window = (0, 0)

    def tearDown(self) -> None:
        self._env.stop()
        self._tmp.cleanup()
        super().tearDown()

    def test_anonymous_post_reaches_endpoint_through_auth_middleware(self) -> None:
        resp = self.client.post("/api/v2/events", json={"event": "landing_view"})
        self.assertEqual(resp.status_code, 202, resp.text)
        self.assertEqual(resp.json(), {"ok": True, "recorded": True})
        self.assertTrue(self._events_path.exists())

        protected = self.client.get("/api/v2/sessions")
        self.assertEqual(protected.status_code, 401, protected.text)


class AuthMethodsMaskingTests(unittest.TestCase):
    def test_mask_email_shapes(self) -> None:
        self.assertEqual(auth_routes.mask_email("admin@example.com"), "a***@example.com")
        self.assertEqual(auth_routes.mask_email("bob@corp.example"), "b***@corp.example")
        self.assertEqual(auth_routes.mask_email("not-an-email"), "***")

    def test_methods_returns_masked_password_emails(self) -> None:
        # 不碰数据库：把通道探测与最近投递状态都替换成固定值。
        with (
            patch("core.auth.smtp_is_configured", return_value=False),
            patch.object(auth_routes, "read_login_channel_state", return_value=None),
            patch.object(
                auth_routes,
                "password_login_emails",
                return_value=["admin@example.com", "bob@corp.example"],
            ),
            patch.object(auth_routes, "password_login_is_configured", return_value=True),
        ):
            payload = asyncio.run(auth_routes.auth_methods())
        self.assertEqual(
            payload["password_emails"], ["a***@example.com", "b***@corp.example"]
        )
        self.assertNotIn("admin@example.com", json.dumps(payload, ensure_ascii=False))
        self.assertTrue(payload["email_code"])


if __name__ == "__main__":
    unittest.main()
