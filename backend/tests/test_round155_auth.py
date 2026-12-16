"""round155：登录链路收尾（验证码三态、回站链接、日志脱敏）。

覆盖：
1. ``mask_email`` / ``public_site_url`` 两个小工具；
2. ``verify_email_code_detail`` 的 ok / malformed / expired / mismatch / too_many 五态；
3. ``/api/auth/email/verify`` 对四种失败给出可行动的 401 文案（含剩余次数）；
4. 验证码邮件正文与 HTML 都带「回到站点」链接（默认地址 + ``PUBLIC_SITE_URL`` 覆盖）。
"""
from __future__ import annotations

import os
import unittest
from unittest import mock

from core import auth as auth_core
from core.config import settings
from tests.test_api_v2 import V2ApiTestBase


class AuthMaskAndSiteTests(unittest.TestCase):
    def test_mask_email_keeps_domain_only(self) -> None:
        self.assertEqual(auth_core.mask_email("alice@example.com"), "a***@example.com")
        self.assertEqual(auth_core.mask_email("  Bob@Example.COM  "), "B***@Example.COM")
        self.assertEqual(auth_core.mask_email("not-an-email"), "***")
        self.assertEqual(auth_core.mask_email(""), "***")

    def test_public_site_url_default_and_env_override(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("PUBLIC_SITE_URL", None)
            self.assertEqual(auth_core.public_site_url(), auth_core.DEFAULT_PUBLIC_SITE_URL)
        with mock.patch.dict(os.environ, {"PUBLIC_SITE_URL": "https://pm.example.com/"}):
            self.assertEqual(auth_core.public_site_url(), "https://pm.example.com")


class EmailTemplateTests(unittest.TestCase):
    def test_email_contains_back_to_site_link(self) -> None:
        captured = {}

        def fake_proxy(message):
            captured["message"] = message
            return True

        with (
            mock.patch.dict(os.environ, {"PUBLIC_SITE_URL": "https://pm.example.com"}),
            mock.patch.object(settings, "smtp_from", "noreply@example.com"),
            mock.patch.object(auth_core, "_send_via_proxy", side_effect=fake_proxy),
        ):
            delivery = auth_core._send_verification_email("owner@example.com", "123456")  # noqa: SLF001

        self.assertEqual(delivery, "proxy")
        message = captured["message"]
        plain = message.get_body(preferencelist=("plain",)).get_content()
        html = message.get_body(preferencelist=("html",)).get_content()
        self.assertIn("https://pm.example.com/login", plain)
        self.assertIn("https://pm.example.com/login", html)
        self.assertIn("123456", plain)


class VerifyCodeDetailTests(V2ApiTestBase):
    """真库真码，验证五态与剩余次数。"""

    def _issue(self, email: str) -> str:
        captured: list[str] = []

        def fake_send(to_email: str, code: str) -> str:
            captured.append(code)
            return "logs"

        with (
            mock.patch.object(auth_core, "check_send_rate_limit", return_value=None),
            mock.patch.object(auth_core, "_send_verification_email", side_effect=fake_send),
        ):
            auth_core.issue_verification_code_with_delivery(email)
        return captured[-1]

    def test_malformed_and_expired(self) -> None:
        self.assertEqual(auth_core.verify_email_code_detail("nobody@example.com", "12ab"), ("malformed", 0))
        self.assertEqual(auth_core.verify_email_code_detail("nobody@example.com", "123456"), ("expired", 0))

    def test_mismatch_reports_remaining_then_ok_consumes(self) -> None:
        email = "detail-ok@example.com"
        code = self._issue(email)
        wrong = "000000" if code != "000000" else "111111"

        self.assertEqual(auth_core.verify_email_code_detail(email, wrong), ("mismatch", 4))
        self.assertEqual(auth_core.verify_email_code_detail(email, wrong), ("mismatch", 3))
        self.assertEqual(auth_core.verify_email_code_detail(email, code), ("ok", 0))
        # 用过的码不能再验。
        self.assertEqual(auth_core.verify_email_code_detail(email, code)[0], "expired")

    def test_five_mistakes_burn_the_code(self) -> None:
        email = "detail-burn@example.com"
        code = self._issue(email)
        wrong = "000000" if code != "000000" else "111111"

        statuses = [auth_core.verify_email_code_detail(email, wrong) for _ in range(5)]
        self.assertEqual(statuses[:4], [("mismatch", 4), ("mismatch", 3), ("mismatch", 2), ("mismatch", 1)])
        self.assertEqual(statuses[4], ("too_many", 0))
        # 次数用尽后码已失效：再输正确码也只算过期。
        self.assertEqual(auth_core.verify_email_code_detail(email, code)[0], "expired")

    def test_legacy_boolean_wrapper(self) -> None:
        email = "detail-bool@example.com"
        code = self._issue(email)
        wrong = "000000" if code != "000000" else "111111"
        self.assertEqual(auth_core.verify_email_code_detail(email, wrong), ("mismatch", 4))
        self.assertFalse(auth_core.verify_email_code(email, wrong))
        self.assertTrue(auth_core.verify_email_code(email, code))
        self.assertFalse(auth_core.verify_email_code(email, code))


class VerifyEndpointTests(V2ApiTestBase):
    """HTTP 层：401 文案必须区分输错 / 过期 / 次数用尽。"""

    def _issue(self, email: str) -> str:
        captured: list[str] = []

        def fake_send(to_email: str, code: str) -> str:
            captured.append(code)
            return "logs"

        with (
            mock.patch.object(auth_core, "check_send_rate_limit", return_value=None),
            mock.patch.object(auth_core, "_send_verification_email", side_effect=fake_send),
        ):
            auth_core.issue_verification_code_with_delivery(email)
        return captured[-1]

    def test_wrong_code_tells_remaining_attempts_then_succeeds(self) -> None:
        email = "verify-api@example.com"
        code = self._issue(email)
        wrong = "000000" if code != "000000" else "111111"

        first = self.client.post("/api/auth/email/verify", json={"email": email, "code": wrong})
        self.assertEqual(first.status_code, 401, first.text)
        self.assertEqual(first.json()["detail"], "验证码错误，还可尝试 4 次")

        ok = self.client.post("/api/auth/email/verify", json={"email": email, "code": code})
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertTrue(ok.json()["authenticated"])
        self.assertEqual(ok.json()["method"], "email_code")

    def test_expired_code_message(self) -> None:
        resp = self.client.post(
            "/api/auth/email/verify", json={"email": "verify-none@example.com", "code": "123456"}
        )
        self.assertEqual(resp.status_code, 401, resp.text)
        self.assertEqual(resp.json()["detail"], "验证码已过期或已使用，请重新获取")

    def test_too_many_message(self) -> None:
        email = "verify-burn@example.com"
        code = self._issue(email)
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(4):
            resp = self.client.post("/api/auth/email/verify", json={"email": email, "code": wrong})
            self.assertEqual(resp.status_code, 401, resp.text)
        burned = self.client.post("/api/auth/email/verify", json={"email": email, "code": wrong})
        self.assertEqual(burned.status_code, 401, burned.text)
        self.assertEqual(burned.json()["detail"], "验证码错误次数过多，已失效，请重新获取")


if __name__ == "__main__":
    unittest.main()
