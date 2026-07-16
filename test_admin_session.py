# -*- coding: utf-8 -*-

import unittest

from admin_session import AdminSessionManager


class AdminSessionManagerTest(unittest.TestCase):
    def test_session_does_not_expire_and_can_be_revoked(self) -> None:
        manager = AdminSessionManager(ttl_seconds=0)
        token = manager.create()

        self.assertTrue(manager.verify(token))
        manager.revoke(token)
        self.assertFalse(manager.verify(token))

    def test_session_keeps_role_until_revoked(self) -> None:
        manager = AdminSessionManager()
        token = manager.create(role="key_manager")

        self.assertTrue(manager.verify(token))
        self.assertEqual(manager.role(token), "key_manager")

        manager.revoke(token)
        self.assertIsNone(manager.role(token))

    def test_rejects_unknown_role(self) -> None:
        manager = AdminSessionManager()

        with self.assertRaises(ValueError):
            manager.create(role="unknown")


if __name__ == "__main__":
    unittest.main()
