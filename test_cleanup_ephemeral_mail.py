# -*- coding: utf-8 -*-

import unittest
from collections import Counter
from datetime import datetime, timezone

from cleanup_ephemeral_mail import (
    AccountScan,
    CleanupCandidate,
    classify_ephemeral_subject,
    move_candidates_to_trash,
    quote_mailbox_name,
    remaining_candidate_uids,
    resolve_message_time,
)


class SubjectClassificationTest(unittest.TestCase):
    def test_matches_supported_temporary_code_languages(self) -> None:
        subjects = (
            "你的临时 ChatGPT 登录代码",
            "你的临时 OpenAI 登录代码",
            "你的 ChatGPT 临时验证码",
            "Your temporary ChatGPT verification code",
            "Your temporary ChatGPT login code",
            "ChatGPT の一時的な認証コード",
            "ChatGPT 用の一時ログインコード",
        )

        for subject in subjects:
            with self.subTest(subject=subject):
                self.assertEqual(classify_ephemeral_subject(subject), "临时代码")

    def test_matches_supported_login_notifications(self) -> None:
        subjects = (
            "New sign-in to your OpenAI account",
            "New login to your xAI account",
            "OpenAI 新登录通知",
            "ChatGPT 新しいログイン",
        )

        for subject in subjects:
            with self.subTest(subject=subject):
                self.assertEqual(classify_ephemeral_subject(subject), "新登录通知")

    def test_matches_dynamic_xai_confirmation_code(self) -> None:
        self.assertEqual(classify_ephemeral_subject("W2Z-MSC xAI confirmation code"), "xAI 确认码")

    def test_preserves_non_temporary_security_and_billing_mail(self) -> None:
        subjects = (
            "ChatGPT - Your new plan",
            "Your multi-factor authentication settings have been changed",
            "A new security key or passkey was added to your account",
            "Your receipt from Grok xAI #2910-7178",
            "¥5,035 payment to Grok xAI was unsuccessful again",
            "[GitHub] Please verify your device",
            "WhatsApp 验证码: 123-456",
            "Windows 上来自 ChromeDesktop 的 X 新登录操作",
        )

        for subject in subjects:
            with self.subTest(subject=subject):
                self.assertIsNone(classify_ephemeral_subject(subject))


class MessageDateTest(unittest.TestCase):
    def test_uses_date_header_and_converts_to_utc(self) -> None:
        parsed, source = resolve_message_time(
            "Fri, 10 Jul 2026 08:00:00 +0800",
            b'1 (UID 10 INTERNALDATE "10-Jul-2026 08:01:00 +0800")',
        )

        self.assertEqual(parsed, datetime(2026, 7, 10, 0, 0, tzinfo=timezone.utc))
        self.assertEqual(source, "Date")

    def test_falls_back_to_internal_date(self) -> None:
        parsed, source = resolve_message_time(
            "invalid",
            b'1 (UID 10 INTERNALDATE "10-Jul-2026 08:01:00 +0800")',
        )

        self.assertEqual(parsed, datetime(2026, 7, 10, 0, 1, tzinfo=timezone.utc))
        self.assertEqual(source, "INTERNALDATE")

    def test_quotes_mailbox_name_for_uid_commands(self) -> None:
        self.assertEqual(quote_mailbox_name("Deleted Messages"), '"Deleted Messages"')
        self.assertEqual(quote_mailbox_name('A "quoted" folder'), '"A \\"quoted\\" folder"')


class SafeDeletionTest(unittest.TestCase):
    def test_checked_expunge_only_deletes_candidate_uids(self) -> None:
        mailbox = _FakeMailbox()
        scan = _scan(mailbox)

        moved = move_candidates_to_trash(scan)

        self.assertEqual(moved, 2)
        self.assertEqual(mailbox.copied_uids, {"10", "11"})
        self.assertEqual(mailbox.expunged_uids, {"10", "11"})
        self.assertEqual(remaining_candidate_uids(scan), [])

    def test_aborts_when_unrelated_deleted_flag_exists(self) -> None:
        mailbox = _FakeMailbox(deleted_uids={"99"})
        scan = _scan(mailbox, preexisting_deleted_uids={"99"})

        with self.assertRaises(RuntimeError):
            move_candidates_to_trash(scan)

        self.assertEqual(mailbox.copied_uids, set())
        self.assertEqual(mailbox.expunged_uids, set())


class _FakeMailbox:
    capabilities = (b"IMAP4REV1",)

    def __init__(self, deleted_uids: set[str] | None = None) -> None:
        self.deleted_uids = set(deleted_uids or set())
        self.copied_uids: set[str] = set()
        self.expunged_uids: set[str] = set()

    def uid(self, command, *args):
        command = command.upper()
        if command == "SEARCH":
            if args and args[-1] == "ALL":
                remaining = {"10", "11"} - self.expunged_uids
                return "OK", [" ".join(sorted(remaining)).encode("ascii")]
            return "OK", [" ".join(sorted(self.deleted_uids)).encode("ascii")]
        uid_set = set(str(args[0]).split(","))
        if command == "COPY":
            self.copied_uids.update(uid_set)
            return "OK", [b"copied"]
        if command == "STORE":
            operation = args[1]
            if operation.startswith("+"):
                self.deleted_uids.update(uid_set)
            else:
                self.deleted_uids.difference_update(uid_set)
            return "OK", [b"stored"]
        raise AssertionError(f"未预期的 UID 命令：{command}")

    def expunge(self):
        self.expunged_uids.update(self.deleted_uids)
        self.deleted_uids.clear()
        return "OK", [b"expunged"]


def _scan(mailbox: _FakeMailbox, preexisting_deleted_uids: set[str] | None = None) -> AccountScan:
    candidates = [
        CleanupCandidate(
            uid=uid,
            subject="Your temporary ChatGPT login code",
            category="临时代码",
            message_time=datetime(2026, 7, 8, tzinfo=timezone.utc),
            date_source="Date",
        )
        for uid in ("10", "11")
    ]
    return AccountScan(
        label="账号 1",
        account="example@icloud.com",
        mailbox=mailbox,  # type: ignore[arg-type]
        trash_mailbox="Deleted Messages",
        candidates=candidates,
        recent_counts=Counter(),
        unknown_date_counts=Counter(),
        preexisting_deleted_uids=set(preexisting_deleted_uids or set()),
    )


if __name__ == "__main__":
    unittest.main()
