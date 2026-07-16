# -*- coding: utf-8 -*-

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import main


class HmeApiTest(unittest.TestCase):
    def test_full_admin_can_read_hme_profiles(self) -> None:
        request = _request(main.ADMIN_ROLE_FULL)
        profiles = [{"id": "account-1", "label": "账号 1", "configured": False}]
        with patch.object(main.hme_manager, "statuses", return_value=profiles):
            response = main.admin_hme_status(request)

        payload = json.loads(response.body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["profiles"], profiles)

    def test_key_manager_cannot_use_hme_endpoints(self) -> None:
        request = _request(main.ADMIN_ROLE_KEY_MANAGER)
        with patch.object(main.hme_manager, "statuses") as statuses:
            response = main.admin_hme_status(request)

        payload = json.loads(response.body)
        self.assertEqual(response.status_code, 403)
        self.assertIn("不能创建隐私邮箱", payload["message"])
        statuses.assert_not_called()

    def test_create_alias_binds_existing_ten_character_key(self) -> None:
        request = _request(main.ADMIN_ROLE_FULL)
        with (
            patch.object(main.hme_manager, "create_alias", return_value={"hme": "new.alias@icloud.com"}),
            patch.object(main, "upsert_mailbox_key", return_value="AbC234xyZ9") as upsert,
        ):
            response = main.admin_hme_create_alias(
                main.AdminHmeCreateAliasRequest(profile="account-2", label="验证码收件台"),
                request,
            )

        payload = json.loads(response.body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["credential"], "new.alias@icloud.com=AbC234xyZ9")
        self.assertEqual(len(payload["key"]), 10)
        upsert.assert_called_once_with("new.alias@icloud.com")

    def test_created_alias_is_returned_when_key_save_fails(self) -> None:
        request = _request(main.ADMIN_ROLE_FULL)
        with (
            patch.object(main.hme_manager, "create_alias", return_value={"hme": "saved.alias@icloud.com"}),
            patch.object(main, "upsert_mailbox_key", side_effect=OSError("磁盘写入失败")),
        ):
            response = main.admin_hme_create_alias(
                main.AdminHmeCreateAliasRequest(profile="account-1", label="验证码收件台"),
                request,
            )

        payload = json.loads(response.body)
        self.assertEqual(response.status_code, 500)
        self.assertEqual(payload["code"], "key_save_failed")
        self.assertEqual(payload["mailbox"], "saved.alias@icloud.com")
        self.assertIn("已创建", payload["message"])


def _request(role: str):
    token = main.admin_sessions.create(role=role)
    return SimpleNamespace(
        client=SimpleNamespace(host="hme-api-test"),
        headers={"authorization": f"Bearer {token}"},
    )


if __name__ == "__main__":
    unittest.main()
