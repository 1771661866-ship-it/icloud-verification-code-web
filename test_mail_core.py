# -*- coding: utf-8 -*-

import unittest
from dataclasses import replace
from email.message import EmailMessage

from mail_core import (
    CachedMail,
    _to_cached_mail,
    extract_verification_code,
    fetch_mail_headers_by_uids,
    list_recent_uids,
    match_cached_mails,
)


class MatchCachedMailsTest(unittest.TestCase):
    def test_lists_only_undeleted_uids(self) -> None:
        class FakeMailbox:
            def uid(self, command, charset, criterion):
                self.call = (command, charset, criterion)
                return "OK", [b"100 101 103"]

        mailbox = FakeMailbox()

        uids = list_recent_uids(mailbox, 2)

        self.assertEqual(uids, ["103", "101"])
        self.assertEqual(mailbox.call, ("search", None, "UNDELETED"))

    def test_sorts_unordered_search_results_by_numeric_uid(self) -> None:
        class FakeMailbox:
            def uid(self, command, charset, criterion):
                return "OK", [b"1024 1 1025 514 1023"]

        mailbox = FakeMailbox()

        uids = list_recent_uids(mailbox, 3)

        self.assertEqual(uids, ["1025", "1024", "1023"])

    def test_zero_scan_limit_returns_all_undeleted_uids(self) -> None:
        class FakeMailbox:
            def uid(self, command, charset, criterion):
                return "OK", [b"12 3 20 7"]

        mailbox = FakeMailbox()

        uids = list_recent_uids(mailbox, 0)

        self.assertEqual(uids, ["20", "12", "7", "3"])

    def test_fetches_mail_headers_in_uid_order(self) -> None:
        class FakeMailbox:
            def uid(self, command, message_set, query):
                self.call = (command, message_set, query)
                return (
                    "OK",
                    [
                        (
                            b'1 (UID 10 FLAGS (\\Seen) BODY[HEADER.FIELDS (SUBJECT FROM TO DATE)] {150}',
                            b"Subject: First\r\nFrom: one@example.com\r\nTo: user@icloud.com\r\nDate: Wed, 08 Jul 2026 10:00:00 +0800\r\n\r\n",
                        ),
                        b")",
                        (
                            b'2 (UID 11 FLAGS () BODY[HEADER.FIELDS (SUBJECT FROM TO DATE)] {151}',
                            b"Subject: Second\r\nFrom: two@example.com\r\nTo: user@icloud.com\r\nDate: Wed, 08 Jul 2026 11:00:00 +0800\r\n\r\n",
                        ),
                        b")",
                    ],
                )

        mailbox = FakeMailbox()
        headers = fetch_mail_headers_by_uids(mailbox, ["11", "10"], "账号 1")

        self.assertEqual([header.uid for header in headers], ["11", "10"])
        self.assertEqual([header.subject for header in headers], ["Second", "First"])
        self.assertEqual([header.unread for header in headers], [True, False])
        self.assertEqual(mailbox.call[0:2], ("fetch", "11,10"))

    def test_matches_latest_two_by_hidden_address(self) -> None:
        mails = [
            _mail("1", 100, "old@example.com", "111111"),
            _mail("2", 300, "target@icloud.com", "333333"),
            _mail("3", 200, "target@icloud.com", "222222"),
        ]

        matched = match_cached_mails(mails, "target@icloud.com", limit=2)

        self.assertEqual([mail.verification_code for mail in matched], ["333333", "222222"])
        self.assertEqual([mail.matched_field for mail in matched], ["To", "To"])

    def test_returns_empty_when_address_not_found(self) -> None:
        mails = [_mail("1", 100, "other@icloud.com", "111111")]

        self.assertEqual(match_cached_mails(mails, "target@icloud.com"), [])

    def test_does_not_match_partial_recipient_address(self) -> None:
        mails = [_mail("1", 100, "victim_alias@icloud.com", "111111")]

        self.assertEqual(match_cached_mails(mails, "@"), [])
        self.assertEqual(match_cached_mails(mails, "alias@icloud.com"), [])

    def test_matches_exact_address_in_original_recipient_header(self) -> None:
        mail = _mail("1", 100, "未显示", "111111")
        mail = replace(mail, recipient_fields=(("Original-Recipient", ("rfc822; target@icloud.com",)),))

        matched = match_cached_mails([mail], "target@icloud.com")

        self.assertEqual(len(matched), 1)
        self.assertEqual(matched[0].matched_field, "Original-Recipient")

    def test_extracts_html_body_and_inline_assets(self) -> None:
        message = EmailMessage()
        message["Subject"] = "验证码"
        message["From"] = "sender@example.com"
        message["To"] = "target@icloud.com"
        message["Date"] = "Sun, 05 Jul 2026 12:00:00 +0800"
        message.set_content("验证码是 123456")
        message.add_alternative(
            '<html><body><img src="cid:logo">验证码是 <b>123456</b></body></html>',
            subtype="html",
        )
        html_part = message.get_body(preferencelist=("html",))
        self.assertIsNotNone(html_part)
        html_part.add_related(b"abc", maintype="image", subtype="png", cid="<logo>")  # type: ignore[union-attr]

        cached = _to_cached_mail(message, "1", "账号 1")

        self.assertIn("<img", cached.html_body or "")
        self.assertIn(("logo", "data:image/png;base64,YWJj"), cached.inline_assets)
        self.assertIn(("cid:logo", "data:image/png;base64,YWJj"), cached.inline_assets)

    def test_displays_utc_mail_date_in_china_standard_time(self) -> None:
        message = EmailMessage()
        message["Subject"] = "你的临时 ChatGPT 登录代码"
        message["From"] = "noreply@example.com"
        message["To"] = "target@icloud.com"
        message["Date"] = "Sun, 12 Jul 2026 16:35:02 +0000"
        message.set_content("验证码是 642332")

        cached = _to_cached_mail(message, "1", "账号 1")

        self.assertEqual(cached.date_text, "2026-07-13 00:35:02")

    def test_extracts_hyphenated_alphanumeric_code(self) -> None:
        text = """
        W2Z-MSC xAI confirmation code

        Please use the code below to validate your email address.
        W2Z-MSC
        """

        self.assertEqual(extract_verification_code(text), "W2Z-MSC")

    def test_extracts_common_verification_code_formats(self) -> None:
        cases = {
            "Your verification code is 730785.": "730785",
            "Security code AB12CD expires in 10 minutes.": "AB12CD",
            "确认码为 XY9-2K8，请勿泄露。": "XY9-2K8",
        }

        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(extract_verification_code(text), expected)

    def test_ignores_login_metadata_without_code(self) -> None:
        text = """
        New login to your account
        Time: Sun, 5 Jul 2026 04:07:32 +0000
        IP address: 140.235.39.153
        Location: Taipei, TW
        """

        self.assertIsNone(extract_verification_code(text))


def _mail(uid: str, timestamp: float, recipient: str, code: str) -> CachedMail:
    return CachedMail(
        account="账号 1",
        uid=uid,
        subject="验证码",
        sender="sender@example.com",
        recipients=recipient,
        date_text="2026-07-05 12:00:00",
        sort_timestamp=timestamp,
        recipient_fields=(("To", (recipient,)),),
        verification_code=code,
        body=f"验证码是 {code}",
    )


if __name__ == "__main__":
    unittest.main()
