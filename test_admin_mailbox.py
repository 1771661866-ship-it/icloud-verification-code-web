# -*- coding: utf-8 -*-

import unittest
from unittest.mock import patch

from admin_mailbox import AdminMailboxBrowser
from mail_core import MailHeaderPreview, MailReceiveError


class AdminMailboxBrowserTest(unittest.TestCase):
    def test_retries_when_initial_connection_fails(self) -> None:
        browser = AdminMailboxBrowser((("账号 1", "one@icloud.com", "password-one"),))

        class FakeMailbox:
            def noop(self):
                return "OK", []

        with (
            patch(
                "admin_mailbox.open_icloud_inbox",
                side_effect=(MailReceiveError("临时连接失败"), FakeMailbox()),
            ) as open_mailbox,
            patch("admin_mailbox.list_recent_uids", return_value=[]),
            patch("admin_mailbox.close_icloud_mailbox"),
        ):
            page = browser.list_messages(account="账号 1", force_refresh=True)

        self.assertEqual(page.total, 0)
        self.assertEqual(open_mailbox.call_count, 2)

    def test_lists_searches_and_paginates_both_accounts(self) -> None:
        accounts = (
            ("账号 1", "one@icloud.com", "password-one"),
            ("账号 2", "two@icloud.com", "password-two"),
        )
        browser = AdminMailboxBrowser(accounts, cache_seconds=60)
        uids = {
            "one@icloud.com": ["3", "1"],
            "two@icloud.com": ["2", "1"],
        }
        headers = {
            ("账号 1", "3"): _header("账号 1", "3", "Alpha newest", 300),
            ("账号 1", "1"): _header("账号 1", "1", "Older", 100),
            ("账号 2", "2"): _header("账号 2", "2", "Beta message", 250),
            ("账号 2", "1"): _header("账号 2", "1", "Oldest", 50),
        }

        class FakeMailbox:
            def __init__(self, account):
                self.account = account

            def noop(self):
                return "OK", []

        def fake_headers(mailbox, requested_uids, label):
            return [headers[(label, uid)] for uid in requested_uids]

        with (
            patch("admin_mailbox.open_icloud_inbox", side_effect=lambda account, _: FakeMailbox(account)),
            patch("admin_mailbox.list_recent_uids", side_effect=lambda mailbox, _: uids[mailbox.account]),
            patch("admin_mailbox.fetch_mail_headers_by_uids", side_effect=fake_headers),
            patch("admin_mailbox.close_icloud_mailbox"),
        ):
            page = browser.list_messages(account="all", query="", page=1, page_size=2, force_refresh=True)
            search_page = browser.list_messages(account="all", query="beta", page=1, page_size=20)
            browser.close()

        self.assertEqual([(item.account, item.uid) for item in page.items], [("账号 1", "3"), ("账号 2", "2")])
        self.assertEqual(page.total, 4)
        self.assertEqual(page.total_pages, 2)
        self.assertEqual(dict(page.account_counts), {"账号 1": 2, "账号 2": 2})
        self.assertEqual([(item.account, item.uid) for item in search_page.items], [("账号 2", "2")])


def _header(account: str, uid: str, subject: str, timestamp: float) -> MailHeaderPreview:
    return MailHeaderPreview(
        account=account,
        uid=uid,
        subject=subject,
        sender=f"sender-{uid}@example.com",
        recipients="target@icloud.com",
        date_text=f"2026-07-08 12:00:{uid.zfill(2)}",
        sort_timestamp=timestamp,
        unread=True,
    )


if __name__ == "__main__":
    unittest.main()
