# -*- coding: utf-8 -*-

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import main
from mailbox_auth import CONTACT_ADMIN_MESSAGE, MISSING_KEY_MESSAGE


class ReceiveAuthFlowTest(unittest.TestCase):
    def test_invalid_mailbox_is_rejected_before_first_bind(self) -> None:
        with patch.object(main, "create_mailbox_key_if_missing") as create_key:
            response = main.receive_code(
                main.ReceiveRequest(mailbox="@"),
                SimpleNamespace(client=SimpleNamespace(host="unit-test-invalid")),
            )

        payload = json.loads(response.body)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["message"], "请输入完整的隐私邮箱地址。")
        create_key.assert_not_called()

    def test_unbound_mailbox_auto_generates_customer_key(self) -> None:
        with (
            patch.object(main, "create_mailbox_key_if_missing", return_value="AbC123xyZ9"),
        ):
            response = main.receive_code(
                main.ReceiveRequest(mailbox=" NewUser@iCloud.com "),
                SimpleNamespace(client=SimpleNamespace(host="unit-test-unbound")),
            )

        payload = json.loads(response.body)
        self.assertEqual(response.status_code, 409)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["code"], "mailbox_bound")
        self.assertEqual(payload["mailbox"], "newuser@icloud.com")
        self.assertEqual(payload["credential"], "newuser@icloud.com=AbC123xyZ9")

    def test_no_matching_mail_stays_json_without_server_error_status(self) -> None:
        with (
            patch.object(main, "create_mailbox_key_if_missing", return_value=None),
            patch.object(main, "verify_mailbox_key", return_value=SimpleNamespace(ok=True, message="")),
            patch.object(main, "_receive_mails", return_value="没有找到匹配邮件。"),
        ):
            response = main.receive_code(
                main.ReceiveRequest(mailbox="target@icloud.com=AbC123xyZ9"),
                SimpleNamespace(client=SimpleNamespace(host="unit-test-no-mail")),
            )

        payload = json.loads(response.body)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["message"], "没有找到匹配邮件。")

    def test_customer_key_messages_do_not_expose_contact_info(self) -> None:
        self.assertNotIn("QQ", CONTACT_ADMIN_MESSAGE)
        self.assertNotIn("VX", CONTACT_ADMIN_MESSAGE)
        self.assertNotIn("QQ", MISSING_KEY_MESSAGE)
        self.assertNotIn("VX", MISSING_KEY_MESSAGE)


if __name__ == "__main__":
    unittest.main()
