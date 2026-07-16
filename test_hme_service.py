# -*- coding: utf-8 -*-

from pathlib import Path
from tempfile import TemporaryDirectory
import inspect
import time
import unittest
from unittest.mock import patch

from hme_client import HmeError
from hme_service import HmeManager
from test_hme_session_import import _curl


KEEPALIVE_SUPPORTED = "keepalive_min_seconds" in inspect.signature(HmeManager).parameters


class HmeServiceTest(unittest.TestCase):
    def test_two_accounts_keep_independent_session_files(self) -> None:
        accounts = (
            ("账号 1", "one@icloud.com", "unused"),
            ("账号 2", "two@icloud.com", "unused"),
        )
        with TemporaryDirectory() as directory:
            manager = HmeManager(accounts, Path(directory))
            with patch("hme_service.HmeClient") as client:
                client.return_value.check.return_value = {"selectedForwardTo": "one@icloud.com", "aliasCount": 2}
                result = manager.import_session("account-1", _curl())

            statuses = manager.statuses()
            self.assertTrue(statuses[0]["configured"])
            self.assertFalse(statuses[1]["configured"])
            self.assertEqual(result["check"]["aliasCount"], 2)

    def test_create_alias_uses_selected_profile(self) -> None:
        accounts = (("账号 1", "one@icloud.com", "unused"),)
        with TemporaryDirectory() as directory:
            manager = HmeManager(accounts, Path(directory))
            with patch("hme_service.HmeClient") as client:
                client.return_value.check.return_value = {"aliasCount": 0}
                manager.import_session("account-1", _curl())
                client.return_value.create_alias.return_value = {"hme": "new.alias@icloud.com"}

                alias = manager.create_alias("account-1", "验证码收件台")

            self.assertEqual(alias["hme"], "new.alias@icloud.com")
            client.return_value.create_alias.assert_called_once_with("验证码收件台", "")

    @unittest.skipUnless(KEEPALIVE_SUPPORTED, "服务器稳定基线未启用 HME 后台保活")
    def test_keepalive_runs_multiple_read_only_checks_per_burst(self) -> None:
        accounts = (("账号 1", "one@icloud.com", "unused"),)
        with TemporaryDirectory() as directory:
            manager = HmeManager(
                accounts,
                Path(directory),
                keepalive_min_seconds=0.02,
                keepalive_max_seconds=0.02,
                keepalive_burst_min=2,
                keepalive_burst_max=2,
                keepalive_burst_gap_min_seconds=0.005,
                keepalive_burst_gap_max_seconds=0.005,
            )
            with patch("hme_service.HmeClient") as client:
                client.return_value.check.return_value = {"aliasCount": 0}
                manager.import_session("account-1", _curl())
                client.return_value.check.reset_mock()
                manager.start_keepalive()
                try:
                    completed = _wait_until(
                        lambda: manager.statuses()[0]["keepalive"]["lastBurstSuccesses"] >= 2
                    )
                    status = manager.statuses()[0]["keepalive"]
                finally:
                    manager.stop_keepalive()

            self.assertTrue(completed)
            self.assertGreaterEqual(client.return_value.check.call_count, 2)
            self.assertEqual(status["status"], "healthy")
            self.assertIsNotNone(status["lastSuccessAt"])

    @unittest.skipUnless(KEEPALIVE_SUPPORTED, "服务器稳定基线未启用 HME 后台保活")
    def test_expired_session_stops_keepalive_until_reimported(self) -> None:
        accounts = (("账号 1", "one@icloud.com", "unused"),)
        with TemporaryDirectory() as directory:
            manager = HmeManager(
                accounts,
                Path(directory),
                keepalive_min_seconds=0.01,
                keepalive_max_seconds=0.01,
                keepalive_burst_min=4,
                keepalive_burst_max=4,
                keepalive_burst_gap_min_seconds=0,
                keepalive_burst_gap_max_seconds=0,
            )
            with patch("hme_service.HmeClient") as client:
                client.return_value.check.return_value = {"aliasCount": 0}
                manager.import_session("account-1", _curl())
                client.return_value.check.reset_mock()
                client.return_value.check.side_effect = HmeError("iCloud 网页会话已过期或无权访问")
                manager.start_keepalive()
                try:
                    expired = _wait_until(
                        lambda: manager.statuses()[0]["keepalive"]["status"] == "expired"
                    )
                    calls_after_expiry = client.return_value.check.call_count
                    time.sleep(0.06)
                    calls_after_wait = client.return_value.check.call_count
                finally:
                    manager.stop_keepalive()

            self.assertTrue(expired)
            self.assertEqual(calls_after_expiry, 1)
            self.assertEqual(calls_after_wait, calls_after_expiry)


def _wait_until(predicate, timeout: float = 1.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return False


if __name__ == "__main__":
    unittest.main()
