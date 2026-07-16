# -*- coding: utf-8 -*-

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest

from mailbox_auth import (
    CONTACT_ADMIN_MESSAGE,
    MISSING_KEY_MESSAGE,
    UNAMBIGUOUS_CHARACTERS,
    ACCESS_KEY_LENGTH,
    create_mailbox_key_if_missing,
    generate_access_key,
    get_admin_mailbox_key_info,
    load_key_store,
    mailbox_key_exists,
    parse_mailbox_and_key,
    set_mailbox_enabled,
    upsert_mailbox_key,
    verify_mailbox_key,
)


class MailboxAuthTest(unittest.TestCase):
    def test_parses_inline_mailbox_key(self) -> None:
        mailbox, key = parse_mailbox_and_key(" user@icloud.com = abc123 ")

        self.assertEqual(mailbox, "user@icloud.com")
        self.assertEqual(key, "abc123")

    def test_explicit_key_wins_over_inline_value(self) -> None:
        mailbox, key = parse_mailbox_and_key("user@icloud.com=inline", "explicit")

        self.assertEqual(mailbox, "user@icloud.com=inline")
        self.assertEqual(key, "explicit")

    def test_verifies_matching_mailbox_and_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "mailbox_keys.json"
            key = upsert_mailbox_key("User@iCloud.com", store_path=store)

            result = verify_mailbox_key("user@icloud.com", key, store_path=store)

            self.assertTrue(result.ok)

    def test_existing_eight_character_key_remains_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "mailbox_keys.json"
            upsert_mailbox_key("user@icloud.com", "Ab12Cd34", store_path=store)

            result = verify_mailbox_key("user@icloud.com", "Ab12Cd34", store_path=store)

            self.assertTrue(result.ok)

    def test_rejects_wrong_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "mailbox_keys.json"
            upsert_mailbox_key("user@icloud.com", "right-key", store_path=store)

            result = verify_mailbox_key("user@icloud.com", "wrong-key", store_path=store)

            self.assertFalse(result.ok)
            self.assertEqual(result.message, CONTACT_ADMIN_MESSAGE)

    def test_rejects_unknown_mailbox(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "mailbox_keys.json"
            upsert_mailbox_key("user@icloud.com", "right-key", store_path=store)

            result = verify_mailbox_key("other@icloud.com", "right-key", store_path=store)

            self.assertFalse(result.ok)
            self.assertEqual(result.message, CONTACT_ADMIN_MESSAGE)

    def test_rejects_missing_key_with_admin_contact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "mailbox_keys.json"
            upsert_mailbox_key("user@icloud.com", "right-key", store_path=store)

            result = verify_mailbox_key("user@icloud.com", "", store_path=store)

            self.assertFalse(result.ok)
            self.assertEqual(result.message, MISSING_KEY_MESSAGE)

    def test_rejects_disabled_mailbox(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "mailbox_keys.json"
            key = upsert_mailbox_key("user@icloud.com", store_path=store)
            set_mailbox_enabled("user@icloud.com", False, store_path=store)

            result = verify_mailbox_key("user@icloud.com", key, store_path=store)

            self.assertFalse(result.ok)

    def test_store_does_not_keep_plaintext_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "mailbox_keys.json"
            key = upsert_mailbox_key("user@icloud.com", store_path=store)
            data = load_key_store(store)

            self.assertNotIn(key, str(data))

    def test_generated_key_can_be_recovered_for_authenticated_admin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "mailbox_keys.json"
            key = upsert_mailbox_key("user@icloud.com", store_path=store)

            info = get_admin_mailbox_key_info("user@icloud.com", store_path=store)

            self.assertEqual(info.status, "available")
            self.assertEqual(info.key, key)
            self.assertEqual(info.key_hint, key[-2:])
            self.assertNotIn(key, str(load_key_store(store)))

    def test_manual_hash_only_key_is_reported_without_resetting_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "mailbox_keys.json"
            upsert_mailbox_key("user@icloud.com", "Existing123", store_path=store)

            info = get_admin_mailbox_key_info("user@icloud.com", store_path=store)

            self.assertEqual(info.status, "hash_only")
            self.assertEqual(info.key, "")
            self.assertEqual(info.key_hint, "23")
            self.assertTrue(verify_mailbox_key("user@icloud.com", "Existing123", store_path=store).ok)

    def test_checks_existing_mailbox_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "mailbox_keys.json"
            upsert_mailbox_key("User@iCloud.com", store_path=store)

            self.assertTrue(mailbox_key_exists("user@icloud.com", store_path=store))
            self.assertFalse(mailbox_key_exists("other@icloud.com", store_path=store))

    def test_generates_short_access_key(self) -> None:
        key = generate_access_key()

        self.assertEqual(ACCESS_KEY_LENGTH, 10)
        self.assertEqual(len(key), ACCESS_KEY_LENGTH)
        self.assertTrue(set(key).issubset(set(UNAMBIGUOUS_CHARACTERS)))

    def test_key_hint_only_keeps_last_two_characters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "mailbox_keys.json"
            upsert_mailbox_key("user@icloud.com", "ABCD123456", store_path=store)

            record = load_key_store(store)["mailboxes"]["user@icloud.com"]

            self.assertEqual(record["key_hint"], "56")

    def test_concurrent_upserts_keep_every_mailbox(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "mailbox_keys.json"
            mailboxes = [f"user{index}@icloud.com" for index in range(40)]

            with ThreadPoolExecutor(max_workers=20) as executor:
                keys = list(executor.map(lambda mailbox: upsert_mailbox_key(mailbox, store_path=store), mailboxes))

            data = load_key_store(store)
            self.assertEqual(len(keys), len(mailboxes))
            self.assertEqual(set(data["mailboxes"]), set(mailboxes))

    def test_concurrent_first_bind_only_creates_one_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "mailbox_keys.json"

            with ThreadPoolExecutor(max_workers=20) as executor:
                results = list(
                    executor.map(
                        lambda _: create_mailbox_key_if_missing("new-user@icloud.com", store_path=store),
                        range(40),
                    )
                )

            created_keys = [key for key in results if key is not None]
            self.assertEqual(len(created_keys), 1)
            self.assertTrue(verify_mailbox_key("new-user@icloud.com", created_keys[0], store_path=store).ok)


if __name__ == "__main__":
    unittest.main()
