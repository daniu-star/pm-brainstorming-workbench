"""管理员密码登录（第 67 批）：容器平台封 SMTP 时的登录兜底。

背景：Hugging Face Space 封出站 25/465/587，验证码只能落服务日志，用户必须去
平台日志里翻 6 位数字，体感极差。这里验证「密码登录」能把登录链路完全从邮件
通道上解耦，并且只允许绑定邮箱登录（不能冒充别人的工作区）。
"""
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from core import auth as auth_core
from core.config import settings
from tests.test_api_v2 import V2ApiTestBase

PASSWORD = "batch-67-local-test-pass"


class PasswordHashTests(unittest.TestCase):
    def test_hash_roundtrip(self) -> None:
        encoded = auth_core.hash_password(PASSWORD, iterations=1200)
        self.assertTrue(encoded.startswith("pbkdf2_sha256$1200$"))
        self.assertTrue(auth_core.verify_password_hash(PASSWORD, encoded))
        self.assertFalse(auth_core.verify_password_hash(PASSWORD + "x", encoded))

    def test_malformed_hashes_are_rejected_without_raising(self) -> None:
        for bad in ["", "plain", "pbkdf2_sha256$x$y$z", "scrypt$1000$aaa$bbb", "pbkdf2_sha256$0$aa$bb"]:
            self.assertFalse(auth_core.verify_password_hash(PASSWORD, bad))

    def test_same_password_hashes_differently(self) -> None:
        first = auth_core.hash_password(PASSWORD, iterations=1200)
        second = auth_core.hash_password(PASSWORD, iterations=1200)
        self.assertNotEqual(first, second)
        self.assertTrue(auth_core.verify_password_hash(PASSWORD, first))
        self.assertTrue(auth_core.verify_password_hash(PASSWORD, second))


class PasswordConfigTests(unittest.TestCase):
    def test_emails_are_normalized_and_split(self) -> None:
        with mock.patch.object(settings, "auth_password_email", " Owner@Example.com, second@example.com "):
            self.assertEqual(
                auth_core.password_login_emails(),
                ["owner@example.com", "second@example.com"],
            )

    def test_invalid_email_disables_password_login(self) -> None:
        with (
            mock.patch.object(settings, "auth_password_email", "not-an-email"),
            mock.patch.object(settings, "auth_password", PASSWORD),
        ):
            self.assertFalse(auth_core.password_login_is_configured())
            self.assertIsNone(auth_core.verify_admin_password(PASSWORD))

    def test_hash_takes_precedence_over_plaintext(self) -> None:
        with (
            mock.patch.object(settings, "auth_password_email", "owner@example.com"),
            mock.patch.object(settings, "auth_password_hash", auth_core.hash_password(PASSWORD, iterations=1200)),
            mock.patch.object(settings, "auth_password", "plain-text-fallback"),
        ):
            self.assertEqual(auth_core.verify_admin_password(PASSWORD), "owner@example.com")
            self.assertIsNone(auth_core.verify_admin_password("plain-text-fallback"))

    def test_plaintext_fallback_is_supported(self) -> None:
        with (
            mock.patch.object(settings, "auth_password_email", "owner@example.com"),
            mock.patch.object(settings, "auth_password_hash", ""),
            mock.patch.object(settings, "auth_password", PASSWORD),
        ):
            self.assertEqual(auth_core.verify_admin_password(PASSWORD), "owner@example.com")
            self.assertIsNone(auth_core.verify_admin_password("wrong"))


class PasswordLoginApiTests(V2ApiTestBase):
    """走真实 HTTP 路由：开关、成功、失败、限流、methods 探测。"""

    def _enable_password(self) -> dict:
        return {
            "auth_password_email": "owner@example.com",
            "auth_password_hash": auth_core.hash_password(PASSWORD, iterations=1200),
        }

    def test_disabled_returns_503(self) -> None:
        with mock.patch.object(settings, "auth_password_email", ""):
            response = self.client.post("/api/auth/password", json={"password": PASSWORD})
        self.assertEqual(response.status_code, 503)
        self.assertIn("未启用管理员密码登录", response.json()["detail"])

    def test_correct_password_sets_session_cookie(self) -> None:
        with mock.patch.multiple(settings, **self._enable_password()):
            response = self.client.post("/api/auth/password", json={"password": PASSWORD})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["email"], "owner@example.com")
        self.assertEqual(body["method"], "password")
        self.assertIn(settings.auth_cookie_name, response.cookies)

        # Cookie 能直接换到 /api/auth/me 的登录态，并且身份固定是绑定邮箱。
        me = self.client.get(
            "/api/auth/me",
            cookies={settings.auth_cookie_name: response.cookies[settings.auth_cookie_name]},
        )
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["email"], "owner@example.com")

    def test_wrong_password_returns_401(self) -> None:
        with mock.patch.multiple(settings, **self._enable_password()):
            response = self.client.post("/api/auth/password", json={"password": "wrong"})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "密码不正确")
        self.assertNotIn(settings.auth_cookie_name, response.cookies)

    def test_rate_limit_returns_429_with_retry_after(self) -> None:
        with (
            mock.patch.multiple(settings, **self._enable_password()),
            mock.patch(
                "api.auth_routes.check_password_rate_limit",
                side_effect=auth_core.AuthRateLimitError("密码尝试过于频繁，请 3600 秒后再试"),
            ),
        ):
            response = self.client.post("/api/auth/password", json={"password": PASSWORD})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json()["detail"]["retry_after"], 3600)

    def test_methods_reports_password_and_email_capability(self) -> None:
        with mock.patch.multiple(settings, **self._enable_password()):
            response = self.client.get("/api/auth/methods")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["password"])
        self.assertEqual(body["password_emails"], ["owner@example.com"])
        self.assertTrue(body["email_code"])
        self.assertIn(body["email_delivery"], {"email", "logs", "unavailable"})

    def test_log_fallback_message_points_to_password_login(self) -> None:
        with (
            mock.patch.multiple(settings, **self._enable_password()),
            mock.patch(
                "api.auth_routes.issue_verification_code_with_delivery",
                return_value=(60, "logs"),
            ),
        ):
            response = self.client.post("/api/auth/email/code", json={"email": "owner@example.com"})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["hint"], "password_login_available")
        self.assertIn("管理员密码登录", body["message"])


class PasswordRateLimitStorageTests(V2ApiTestBase):
    def test_rate_limit_hits_after_limit(self) -> None:
        settings_backup = auth_core.PASSWORD_IP_LIMIT_PER_HOUR
        try:
            auth_core.PASSWORD_IP_LIMIT_PER_HOUR = 2
            auth_core.check_password_rate_limit("10.0.0.99")
            auth_core.check_password_rate_limit("10.0.0.99")
            with self.assertRaises(auth_core.AuthRateLimitError):
                auth_core.check_password_rate_limit("10.0.0.99")
        finally:
            auth_core.PASSWORD_IP_LIMIT_PER_HOUR = settings_backup


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
