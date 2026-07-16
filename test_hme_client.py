# -*- coding: utf-8 -*-

import json
import unittest

from hme_client import HmeClient, HmeConfig, HmeError


class FakeTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, request):
        self.calls.append(request)
        return self.responses.pop(0)


class HmeClientTest(unittest.TestCase):
    def test_create_alias_generates_then_reserves(self) -> None:
        transport = FakeTransport(
            [
                (200, {"success": True, "result": {"hme": "new.alias@icloud.com"}}),
                (200, {"success": True, "result": {"hme": {"hme": "new.alias@icloud.com"}}}),
            ]
        )
        client = HmeClient(_config(), transport=transport)

        alias = client.create_alias("验证码收件台", "测试")

        self.assertEqual(alias["hme"], "new.alias@icloud.com")
        self.assertIn("/v1/hme/generate?", transport.calls[0]["url"])
        self.assertIn("/v1/hme/reserve?", transport.calls[1]["url"])
        self.assertEqual(json.loads(transport.calls[0]["body"]), {"langCode": "zh-tw"})
        self.assertEqual(json.loads(transport.calls[1]["body"])["label"], "验证码收件台")

    def test_check_returns_forward_target_and_alias_count(self) -> None:
        transport = FakeTransport(
            [(200, {"success": True, "result": {"selectedForwardTo": "owner@icloud.com", "hmeEmails": [{}, {}]}})]
        )

        result = HmeClient(_config(), transport=transport).check()

        self.assertEqual(result["selectedForwardTo"], "owner@icloud.com")
        self.assertEqual(result["aliasCount"], 2)

    def test_expired_session_has_clear_message(self) -> None:
        client = HmeClient(_config(), transport=FakeTransport([(401, "unauthorized")]))

        with self.assertRaisesRegex(HmeError, "重新导入 Session"):
            client.check()

def _config() -> HmeConfig:
    return HmeConfig(
        host="p123-maildomainws.icloud.com",
        dsid="123456",
        client_id="client-1",
        client_build_number="2614Build17",
        client_mastering_number="2614Build17",
        cookie=(
            "X-APPLE-DS-WEB-SESSION-TOKEN=session; "
            "X-APPLE-WEBAUTH-USER=user; "
            "X-APPLE-WEBAUTH-TOKEN=token"
        ),
    )
if __name__ == "__main__":
    unittest.main()
