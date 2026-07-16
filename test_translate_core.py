# -*- coding: utf-8 -*-

import unittest
from unittest.mock import patch

import translate_core


class TranslateCoreTest(unittest.TestCase):
    def test_google_translation_result(self) -> None:
        def fake_request(url, method, payload=None):
            self.assertEqual(method, "GET")
            self.assertIn("sl=auto", url)
            self.assertIn("tl=zh-CN", url)
            return [[["你好", "Hello", None, None]]]

        with patch.object(translate_core, "_request_json", side_effect=fake_request):
            result = translate_core.translate_mail("Hello", "")

        self.assertEqual(result.subject, "你好")
        self.assertEqual(result.provider, "google")

    def test_empty_content_raises_error(self) -> None:
        with self.assertRaises(translate_core.TranslateError):
            translate_core.translate_mail("", "")

    def test_translate_texts_keeps_order(self) -> None:
        with patch.object(
            translate_core,
            "translate_mail",
            return_value=translate_core.TranslationResult(
                subject="",
                body="你好\n\n<<<ICLOUD_MAIL_TRANSLATE_SPLIT>>>\n\n世界",
                provider="google",
            ),
        ):
            result = translate_core.translate_texts(["Hello", "World"])

        self.assertEqual(result.texts, ["你好", "世界"])
        self.assertEqual(result.provider, "google")


if __name__ == "__main__":
    unittest.main()
