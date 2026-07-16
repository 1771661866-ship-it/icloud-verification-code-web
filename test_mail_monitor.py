# -*- coding: utf-8 -*-

import unittest
from unittest.mock import patch

from mail_core import CachedMail
from mail_monitor import MailCacheMonitor


class MailCacheMonitorTest(unittest.TestCase):
    def test_publishes_fetched_mail_while_full_cache_is_still_loading(self) -> None:
        monitor = MailCacheMonitor(
            [("账号 1", "account@example.com", "password")],
            scan_limit=0,
            poll_seconds=8,
            reconnect_seconds=10,
        )
        latest_mail = CachedMail(
            account="账号 1",
            uid="1034",
            subject="验证码",
            sender="sender@example.com",
            recipients="target@icloud.com",
            date_text="2026-07-15 15:00:00",
            sort_timestamp=1.0,
            recipient_fields=(("To", ("target@icloud.com",)),),
            verification_code="123456",
            body="验证码是 123456",
        )

        with (
            patch("mail_monitor.list_recent_uids", return_value=["1034", "1033"]),
            patch(
                "mail_monitor.fetch_cached_mail_by_uid",
                side_effect=[latest_mail, RuntimeError("模拟后续历史邮件读取失败")],
            ),
            self.assertRaisesRegex(RuntimeError, "模拟后续历史邮件读取失败"),
        ):
            monitor._refresh_account("账号 1", object())

        matched = monitor.find("target@icloud.com")
        self.assertEqual([mail.verification_code for mail in matched], ["123456"])
        self.assertEqual(monitor.status()["accounts"][0]["cached_count"], 1)


if __name__ == "__main__":
    unittest.main()
