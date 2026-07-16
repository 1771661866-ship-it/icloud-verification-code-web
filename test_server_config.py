# -*- coding: utf-8 -*-

import json
from pathlib import Path
import tempfile
import unittest

from server_config import load_icloud_accounts


class ServerConfigTest(unittest.TestCase):
    def test_missing_accounts_file_returns_empty_tuple(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "accounts.json"

            self.assertEqual(load_icloud_accounts(config_path), ())

    def test_loads_accounts_from_utf8_json(self) -> None:
        payload = {
            "accounts": [
                {
                    "label": "账号 1",
                    "email": "account@example.com",
                    "app_password": "example-password",
                }
            ]
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "accounts.json"
            config_path.write_text(
                json.dumps(payload, ensure_ascii=False),
                encoding="utf-8",
            )

            self.assertEqual(
                load_icloud_accounts(config_path),
                (("账号 1", "account@example.com", "example-password"),),
            )

    def test_rejects_incomplete_account_without_echoing_values(self) -> None:
        payload = {
            "accounts": [
                {
                    "label": "账号 1",
                    "email": "private@example.com",
                    "app_password": "",
                }
            ]
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "accounts.json"
            config_path.write_text(json.dumps(payload), encoding="utf-8")

            with self.assertRaisesRegex(RuntimeError, "必须填写") as context:
                load_icloud_accounts(config_path)

        self.assertNotIn("private@example.com", str(context.exception))


if __name__ == "__main__":
    unittest.main()
