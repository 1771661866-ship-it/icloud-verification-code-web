# -*- coding: utf-8 -*-

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import main
from admin_mailbox import AdminMailboxPage
from mail_core import CachedMail, MailHeaderPreview
from mailbox_auth import AdminMailboxKeyInfo


class AdminApiTest(unittest.TestCase):
    def test_login_returns_non_expiring_session_and_account_labels(self) -> None:
        request = SimpleNamespace(client=SimpleNamespace(host="admin-login-test"), headers={})
        accounts = (
            ("账号 1", "account-1@example.com", "example-password-1"),
            ("账号 2", "account-2@example.com", "example-password-2"),
        )
        with (
            patch.object(main, "_resolve_admin_role", return_value=main.ADMIN_ROLE_FULL),
            patch.object(main, "BUILTIN_ACCOUNTS", accounts),
        ):
            response = main.admin_login(main.AdminLoginRequest(password="correct"), request)

        payload = json.loads(response.body)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload["ok"])
        self.assertGreater(len(payload["token"]), 30)
        self.assertIsNone(payload["expires_in"])
        self.assertEqual(payload["accounts"], ["账号 1", "账号 2"])
        self.assertEqual(payload["role"], main.ADMIN_ROLE_FULL)
        self.assertEqual(payload["permissions"], ["key:manage", "mail:read", "hme:create"])
        self.assertEqual(main.admin_sessions.role(payload["token"]), main.ADMIN_ROLE_FULL)

    def test_key_manager_login_does_not_receive_mail_permission(self) -> None:
        request = SimpleNamespace(client=SimpleNamespace(host="key-login-test"), headers={})
        with patch.object(main, "_resolve_admin_role", return_value=main.ADMIN_ROLE_KEY_MANAGER):
            response = main.admin_login(main.AdminLoginRequest(password="limited"), request)

        payload = json.loads(response.body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["role"], main.ADMIN_ROLE_KEY_MANAGER)
        self.assertEqual(payload["permissions"], ["key:manage"])
        self.assertEqual(payload["accounts"], [])
        self.assertEqual(main.admin_sessions.role(payload["token"]), main.ADMIN_ROLE_KEY_MANAGER)

    def test_mail_list_requires_session_and_returns_page(self) -> None:
        header = MailHeaderPreview(
            account="账号 1",
            uid="88",
            subject="登录验证码",
            sender="OpenAI <noreply@example.com>",
            recipients="alias@icloud.com",
            date_text="2026-07-08 12:00:00",
            sort_timestamp=100.0,
            unread=True,
        )
        page = AdminMailboxPage(
            items=(header,),
            total=1,
            page=1,
            page_size=40,
            total_pages=1,
            account_counts=(("账号 1", 1), ("账号 2", 0)),
        )
        token = main.admin_sessions.create()
        authorized_request = SimpleNamespace(
            client=SimpleNamespace(host="admin-list-test"),
            headers={"authorization": f"Bearer {token}"},
        )
        unauthorized_request = SimpleNamespace(client=SimpleNamespace(host="admin-list-test"), headers={})

        with patch.object(main.admin_mailbox, "list_messages", return_value=page) as list_messages:
            response = main.admin_mail_list(main.AdminMailListRequest(), authorized_request)
            unauthorized = main.admin_mail_list(main.AdminMailListRequest(), unauthorized_request)

        payload = json.loads(response.body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["mails"][0]["uid"], "88")
        self.assertTrue(payload["mails"][0]["unread"])
        self.assertEqual(payload["account_counts"], {"账号 1": 1, "账号 2": 0})
        self.assertEqual(unauthorized.status_code, 401)
        list_messages.assert_called_once()

    def test_mail_list_rejects_key_manager_session(self) -> None:
        token = main.admin_sessions.create(role=main.ADMIN_ROLE_KEY_MANAGER)
        request = SimpleNamespace(
            client=SimpleNamespace(host="limited-list-test"),
            headers={"authorization": f"Bearer {token}"},
        )

        with patch.object(main.admin_mailbox, "list_messages") as list_messages:
            response = main.admin_mail_list(main.AdminMailListRequest(), request)

        payload = json.loads(response.body)
        self.assertEqual(response.status_code, 403)
        self.assertIn("仅允许 Key 管理", payload["message"])
        list_messages.assert_not_called()

    def test_mail_detail_returns_full_original_message(self) -> None:
        message = CachedMail(
            account="账号 2",
            uid="99",
            subject="完整邮件",
            sender="sender@example.com",
            recipients="alias@icloud.com",
            date_text="2026-07-08 12:30:00",
            sort_timestamp=100.0,
            recipient_fields=(("To", ("alias@icloud.com",)),),
            verification_code="AB12CD",
            body="文本正文",
            html_body="<p>HTML 正文</p>",
            inline_assets=(("logo", "data:image/png;base64,YWJj"),),
        )
        token = main.admin_sessions.create()
        request = SimpleNamespace(
            client=SimpleNamespace(host="admin-detail-test"),
            headers={"authorization": f"Bearer {token}"},
        )

        key_info = AdminMailboxKeyInfo(
            mailbox="alias@icloud.com",
            key="AbC123xyZ9",
            status="available",
            key_hint="Z9",
            enabled=True,
        )
        with (
            patch.object(main.admin_mailbox, "get_message", return_value=message),
            patch.object(main, "list_configured_mailboxes", return_value=("alias@icloud.com",)),
            patch.object(main, "get_admin_mailbox_key_info", return_value=key_info),
        ):
            response = main.admin_mail_detail(
                main.AdminMailDetailRequest(account="账号 2", uid="99"),
                request,
            )

        payload = json.loads(response.body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["mail"]["verification_code"], "AB12CD")
        self.assertEqual(payload["mail"]["body"], "文本正文")
        self.assertEqual(payload["mail"]["html_body"], "<p>HTML 正文</p>")
        self.assertEqual(payload["mail"]["recipient_mailbox"], "alias@icloud.com")
        self.assertEqual(payload["mail"]["access_key"], "AbC123xyZ9")
        self.assertEqual(payload["mail"]["key_status"], "available")

    def test_mail_detail_rejects_key_manager_session(self) -> None:
        token = main.admin_sessions.create(role=main.ADMIN_ROLE_KEY_MANAGER)
        request = SimpleNamespace(
            client=SimpleNamespace(host="limited-detail-test"),
            headers={"authorization": f"Bearer {token}"},
        )

        with patch.object(main.admin_mailbox, "get_message") as get_message:
            response = main.admin_mail_detail(
                main.AdminMailDetailRequest(account="账号 1", uid="88"),
                request,
            )

        self.assertEqual(response.status_code, 403)
        get_message.assert_not_called()

    def test_existing_key_management_accepts_admin_session(self) -> None:
        token = main.admin_sessions.create(role=main.ADMIN_ROLE_KEY_MANAGER)
        request = SimpleNamespace(
            client=SimpleNamespace(host="admin-key-test"),
            headers={"authorization": f"Bearer {token}"},
        )

        with patch.object(main, "create_mailbox_key_if_missing", return_value="AbC123xyZ9"):
            response = main.admin_mailbox_key(
                main.AdminMailboxKeyRequest(mailbox="new-user@icloud.com", action="generate"),
                request,
            )

        payload = json.loads(response.body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["credential"], "new-user@icloud.com=AbC123xyZ9")

    def test_key_management_accepts_downgraded_password_without_session(self) -> None:
        request = SimpleNamespace(client=SimpleNamespace(host="limited-key-test"), headers={})
        with (
            patch.object(main, "MAIL_ADMIN_PASSWORD", "full-password"),
            patch.object(main, "MAIL_KEY_ADMIN_PASSWORD", "key-password"),
            patch.object(main, "create_mailbox_key_if_missing", return_value="AbC123xyZ9"),
        ):
            response = main.admin_mailbox_key(
                main.AdminMailboxKeyRequest(
                    admin_password="key-password",
                    mailbox="new-user@icloud.com",
                    action="generate",
                ),
                request,
            )

        payload = json.loads(response.body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["credential"], "new-user@icloud.com=AbC123xyZ9")

    def test_passwords_resolve_to_separate_admin_roles(self) -> None:
        with (
            patch.object(main, "MAIL_ADMIN_PASSWORD", "full-password"),
            patch.object(main, "MAIL_KEY_ADMIN_PASSWORD", "key-password"),
        ):
            self.assertEqual(main._resolve_admin_role("full-password"), main.ADMIN_ROLE_FULL)
            self.assertEqual(main._resolve_admin_role("key-password"), main.ADMIN_ROLE_KEY_MANAGER)
            self.assertIsNone(main._resolve_admin_role("wrong-password"))

    def test_equal_passwords_do_not_enable_downgraded_role(self) -> None:
        with (
            patch.object(main, "MAIL_ADMIN_PASSWORD", "same-password"),
            patch.object(main, "MAIL_KEY_ADMIN_PASSWORD", "same-password"),
        ):
            self.assertEqual(main._resolve_admin_role("same-password"), main.ADMIN_ROLE_FULL)

    def test_logout_revokes_admin_session(self) -> None:
        token = main.admin_sessions.create()
        request = SimpleNamespace(
            client=SimpleNamespace(host="admin-logout-test"),
            headers={"authorization": f"Bearer {token}"},
        )

        response = main.admin_logout(request)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(main.admin_sessions.verify(token))


if __name__ == "__main__":
    unittest.main()
