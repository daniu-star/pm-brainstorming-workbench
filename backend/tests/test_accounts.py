"""应用内账号（站长开通成员、成员独立密码登录）。

背景：容器平台封 SMTP，登录只能走密码；而 ``AUTH_PASSWORD_EMAIL`` 是部署变量，
每加一个同事都要改配置并重启。这里验证「站长在应用内开通账号」这条路：
* 只有站长能增删改，成员账号看不到别人的账号；
* 成员账号用自己的密码登录，拿到的是自己的身份（不是站长的）；
* 停用/删除后立刻登不上。
"""
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from core import auth as auth_core
from core.config import settings
from tests.test_api_v2 import V2ApiTestBase

OWNER = "owner@example.com"
MASTER = "owner-master-pass"
MEMBER_EMAIL = "member@example.com"
MEMBER_PASS = "member-pass-8"


class AccountsApiTests(V2ApiTestBase):
    def setUp(self) -> None:
        super().setUp()
        self._patches = [
            mock.patch.object(settings, "auth_password_email", OWNER),
            mock.patch.object(settings, "auth_password", MASTER),
            mock.patch.object(settings, "auth_password_hash", ""),
        ]
        for item in self._patches:
            item.start()
        # 同一个测试类共享临时库：每个用例前清空账号表，避免「已存在」干扰
        from repositories import database as database_module
        from repositories.login_account_repo import delete_account, list_accounts

        with database_module.session_scope() as db:
            for row in list_accounts(db):
                delete_account(db, row.email)

    def tearDown(self) -> None:
        for item in reversed(self._patches):
            item.stop()
        super().tearDown()

    def _as_owner(self):
        return self.headers(OWNER)

    def _create_member(self, password: str = MEMBER_PASS):
        return self.client.post(
            "/api/v2/accounts",
            headers=self._as_owner(),
            json={"email": MEMBER_EMAIL, "password": password, "display_name": "测试同事"},
        )

    # -- 权限 -------------------------------------------------------------
    def test_only_owner_can_manage_accounts(self) -> None:
        resp = self.client.get("/api/v2/accounts", headers=self.headers("someone@example.com"))
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json()["error"]["code"], "FORBIDDEN")

    def test_owner_list_includes_self(self) -> None:
        resp = self.client.get("/api/v2/accounts", headers=self._as_owner())
        self.assertEqual(resp.status_code, 200)
        items = resp.json()["items"]
        self.assertEqual(items[0]["email"], OWNER)
        self.assertTrue(items[0]["is_owner"])

    # -- 开通与登录 -------------------------------------------------------
    def test_member_can_log_in_with_own_password(self) -> None:
        created = self._create_member()
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(created.json()["email"], MEMBER_EMAIL)

        resp = self.client.post(
            "/api/auth/password",
            json={"password": MEMBER_PASS, "email": MEMBER_EMAIL},
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(resp.json()["email"], MEMBER_EMAIL)
        self.assertEqual(resp.json()["method"], "password")

        # 成员不能用站长共享密码登录成自己的身份
        wrong = self.client.post(
            "/api/auth/password",
            json={"password": MASTER, "email": MEMBER_EMAIL},
        )
        self.assertEqual(wrong.status_code, 401)

    def test_master_password_still_works_for_owner(self) -> None:
        resp = self.client.post(
            "/api/auth/password",
            json={"password": MASTER, "email": OWNER},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["email"], OWNER)

    def test_duplicate_email_is_rejected(self) -> None:
        self.assertEqual(self._create_member().status_code, 201)
        again = self._create_member()
        self.assertEqual(again.status_code, 422)
        self.assertIn("已经开通", again.json()["error"]["message"])

    def test_short_password_is_rejected(self) -> None:
        resp = self.client.post(
            "/api/v2/accounts",
            headers=self._as_owner(),
            json={"email": "short@example.com", "password": "1234"},
        )
        self.assertEqual(resp.status_code, 422)

    # -- 改密码 / 停用 / 删除 --------------------------------------------
    def test_password_change_takes_effect(self) -> None:
        self.assertEqual(self._create_member().status_code, 201)
        new_pass = "member-pass-9"
        patched = self.client.patch(
            f"/api/v2/accounts/{MEMBER_EMAIL}",
            headers=self._as_owner(),
            json={"password": new_pass},
        )
        self.assertEqual(patched.status_code, 200, patched.text)
        old_login = self.client.post(
            "/api/auth/password", json={"password": MEMBER_PASS, "email": MEMBER_EMAIL}
        )
        self.assertEqual(old_login.status_code, 401)
        new_login = self.client.post(
            "/api/auth/password", json={"password": new_pass, "email": MEMBER_EMAIL}
        )
        self.assertEqual(new_login.status_code, 200)

    def test_disabled_account_cannot_log_in(self) -> None:
        self.assertEqual(self._create_member().status_code, 201)
        patched = self.client.patch(
            f"/api/v2/accounts/{MEMBER_EMAIL}",
            headers=self._as_owner(),
            json={"disabled": True},
        )
        self.assertEqual(patched.status_code, 200)
        self.assertFalse(patched.json()["disabled"] is False)
        resp = self.client.post(
            "/api/auth/password", json={"password": MEMBER_PASS, "email": MEMBER_EMAIL}
        )
        self.assertEqual(resp.status_code, 401)

    def test_deleted_account_cannot_log_in(self) -> None:
        self.assertEqual(self._create_member().status_code, 201)
        removed = self.client.delete(f"/api/v2/accounts/{MEMBER_EMAIL}", headers=self._as_owner())
        self.assertEqual(removed.status_code, 200)
        resp = self.client.post(
            "/api/auth/password", json={"password": MEMBER_PASS, "email": MEMBER_EMAIL}
        )
        self.assertEqual(resp.status_code, 401)

    def test_methods_reports_password_available_for_accounts(self) -> None:
        with mock.patch.object(settings, "auth_password", ""), mock.patch.object(
            settings, "auth_password_hash", ""
        ):
            # 站长没配共享密码，但成员账号存在 → 登录页仍应显示密码方式
            self.assertEqual(self._create_member().status_code, 201)
            resp = self.client.get("/api/auth/methods")
            self.assertEqual(resp.status_code, 200)
            self.assertTrue(resp.json()["password"])
            self.assertTrue(resp.json()["account_login"])

    def test_member_cannot_manage_accounts(self) -> None:
        self.assertEqual(self._create_member().status_code, 201)
        token = auth_core.create_session_token(MEMBER_EMAIL)
        resp = self.client.get(
            "/api/v2/accounts", headers={"Cookie": f"{settings.auth_cookie_name}={token}"}
        )
        self.assertEqual(resp.status_code, 403)


if __name__ == "__main__":
    unittest.main()
