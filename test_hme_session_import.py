# -*- coding: utf-8 -*-

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from hme_session_import import parse_import_text, save_imported_session


class HmeSessionImportTest(unittest.TestCase):
    def test_parses_hme_curl(self) -> None:
        config = parse_import_text(_curl())

        self.assertEqual(config["host"], "p123-maildomainws.icloud.com")
        self.assertEqual(config["dsid"], "123456")
        self.assertEqual(config["clientId"], "client-1")
        self.assertIn("X-APPLE-WEBAUTH-TOKEN=token", config["cookie"])

    def test_rejects_non_apple_host(self) -> None:
        text = _curl().replace("p123-maildomainws.icloud.com", "attacker.example")

        with self.assertRaisesRegex(ValueError, "maildomainws"):
            parse_import_text(text)

    def test_rejects_missing_core_cookie(self) -> None:
        text = _curl().replace("X-APPLE-WEBAUTH-TOKEN=token; ", "")

        with self.assertRaisesRegex(ValueError, "缺少必要"):
            parse_import_text(text)

    def test_parses_generate_request_curl(self) -> None:
        config = parse_import_text(_curl(path="/v1/hme/generate"))

        self.assertEqual(config["host"], "p123-maildomainws.icloud.com")
        self.assertEqual(config["dsid"], "123456")

    def test_rejects_removed_apple_account_endpoint(self) -> None:
        text = "curl 'https://appleid.apple.com/account/manage/email/private' -b 'session=value'"

        with self.assertRaisesRegex(ValueError, "maildomainws"):
            parse_import_text(text)

    def test_session_save_replaces_file_without_temporary_artifacts(self) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "account-1.json"
            config = parse_import_text(_curl())

            save_imported_session(config, path)

            self.assertTrue(path.exists())
            self.assertIn("X-APPLE-WEBAUTH-TOKEN", path.read_text(encoding="utf-8"))
            self.assertEqual(list(path.parent.glob("*.tmp")), [])


def _curl(path: str = "/v2/hme/list") -> str:
    return f"""curl 'https://p123-maildomainws.icloud.com{path}?clientBuildNumber=2614Build17&clientMasteringNumber=2614Build17&clientId=client-1&dsid=123456' \\
  -H 'Origin: https://www.icloud.com' \\
  -H 'Cookie: X-APPLE-DS-WEB-SESSION-TOKEN=session; X-APPLE-WEBAUTH-USER=user; X-APPLE-WEBAUTH-TOKEN=token; other=value'"""


if __name__ == "__main__":
    unittest.main()
