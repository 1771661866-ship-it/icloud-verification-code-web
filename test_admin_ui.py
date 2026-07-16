# -*- coding: utf-8 -*-

from pathlib import Path
import unittest


BASE_DIR = Path(__file__).resolve().parent


class AdminUiTest(unittest.TestCase):
    def test_admin_opens_on_key_management_and_can_enter_mailbox(self) -> None:
        template = (BASE_DIR / "templates" / "index.html").read_text(encoding="utf-8")
        script = (BASE_DIR / "static" / "admin-console.js").read_text(encoding="utf-8")

        landing_start = template.index('id="adminLoginView"')
        console_start = template.index('id="adminConsoleView"')
        landing = template[landing_start:console_start]

        for element_id in (
            'id="adminMailbox"',
            'id="generateKey"',
            'id="resetKey"',
            'id="adminOutput"',
            'id="adminPassword"',
            'id="adminLoginButton"',
        ):
            self.assertIn(element_id, landing)

        self.assertNotIn('id="adminKeyPanel"', template)
        self.assertIn('elements.loginButton.addEventListener("click", enterAdminMailbox)', script)
        self.assertIn("async function ensureAdminSession()", script)
        self.assertIn("async function enterAdminMailbox()", script)
        self.assertIn('role: ""', script)
        self.assertIn("function canReadAdminMail()", script)
        self.assertIn("当前密码仅有 Key 管理权限", script)

    def test_admin_mail_detail_has_translation_and_copyable_credentials(self) -> None:
        template = (BASE_DIR / "templates" / "index.html").read_text(encoding="utf-8")
        script = (BASE_DIR / "static" / "admin-console.js").read_text(encoding="utf-8")

        for element_id in (
            'id="adminTranslate"',
            'id="adminMailCredentials"',
            'id="adminRecipientMailbox"',
            'id="adminCopyRecipientMailbox"',
            'id="adminAccessKey"',
            'id="adminCopyAccessKey"',
        ):
            self.assertIn(element_id, template)

        self.assertIn('elements.translate.addEventListener("click"', script)
        self.assertIn('elements.copyRecipientMailbox.addEventListener("click"', script)
        self.assertIn('elements.copyAccessKey.addEventListener("click"', script)

    def test_full_admin_console_has_two_account_hme_management(self) -> None:
        template = (BASE_DIR / "templates" / "index.html").read_text(encoding="utf-8")
        script = (BASE_DIR / "static" / "admin-console.js").read_text(encoding="utf-8")

        for element_id in (
            'id="adminHmeTab"',
            'id="adminHmeProfiles"',
            'id="adminHmeSessionText"',
            'id="adminHmeImport"',
            'id="adminHmeCheck"',
            'id="adminHmeCreate"',
            'id="adminHmeOutput"',
            'id="adminHmeCopy"',
        ):
            self.assertIn(element_id, template)

        self.assertIn('adminRequest("/api/admin/hme/status"', script)
        self.assertIn('adminRequest("/api/admin/hme/session/import"', script)
        self.assertIn('adminRequest("/api/admin/hme/aliases"', script)
        self.assertIn('/v2/hme/list', template)
        self.assertNotIn('adminHmeAutoImport', template)
        self.assertNotIn('ICLOUD_HME_IMPORT_REQUEST', script)


if __name__ == "__main__":
    unittest.main()
