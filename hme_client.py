# -*- coding: utf-8 -*-
"""iCloud 隐藏邮件地址网页接口客户端。"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any


DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
)
DEFAULT_LANG_CODE = "zh-tw"
DEFAULT_ORIGIN = "https://www.icloud.com"
DEFAULT_REFERER = "https://www.icloud.com/"
DEFAULT_TIMEOUT_SECONDS = 30
HME_HOST_SUFFIXES = (
    "-maildomainws.icloud.com",
    "-maildomainws.icloud.com.cn",
)
CORE_SESSION_COOKIE_NAMES = (
    "X-APPLE-DS-WEB-SESSION-TOKEN",
    "X-APPLE-WEBAUTH-USER",
    "X-APPLE-WEBAUTH-TOKEN",
)


class HmeError(Exception):
    """iCloud HME 配置、网络或响应异常。"""


@dataclass(frozen=True)
class HmeConfig:
    host: str
    dsid: str
    client_id: str
    client_build_number: str
    client_mastering_number: str
    cookie: str
    lang_code: str = DEFAULT_LANG_CODE
    origin: str = DEFAULT_ORIGIN
    referer: str = DEFAULT_REFERER
    user_agent: str = DEFAULT_USER_AGENT


Transport = Callable[[dict[str, Any]], tuple[int, Any]]


def load_hme_config(path: Path) -> HmeConfig:
    if not path.exists():
        raise HmeError("尚未导入此账号的 iCloud 网页会话。")
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HmeError("iCloud 网页会话配置无法读取，请重新导入。") from exc
    if not isinstance(loaded, dict):
        raise HmeError("iCloud 网页会话配置格式不正确，请重新导入。")
    return hme_config_from_data(loaded)


def hme_config_from_data(data: Mapping[str, Any]) -> HmeConfig:
    config = HmeConfig(
        host=_clean_host(_value(data, "host")),
        dsid=_value(data, "dsid"),
        client_id=_value(data, "clientId", "client_id"),
        client_build_number=_value(data, "clientBuildNumber", "client_build_number"),
        client_mastering_number=_value(data, "clientMasteringNumber", "client_mastering_number"),
        cookie=_value(data, "cookie"),
        lang_code=_value(data, "langCode", "lang_code", default=DEFAULT_LANG_CODE),
        origin=_value(data, "origin", default=DEFAULT_ORIGIN),
        referer=_value(data, "referer", default=DEFAULT_REFERER),
        user_agent=_value(data, "userAgent", "user_agent", default=DEFAULT_USER_AGENT),
    )
    _validate_config(config)
    return config


def default_transport(request: dict[str, Any]) -> tuple[int, Any]:
    body = request.get("body")
    raw_body = body.encode("utf-8") if isinstance(body, str) else None
    req = urllib.request.Request(
        request["url"],
        data=raw_body,
        headers=request["headers"],
        method=request["method"],
    )
    try:
        with urllib.request.urlopen(req, timeout=request.get("timeout", DEFAULT_TIMEOUT_SECONDS)) as response:
            return response.status, _decode_response(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, _decode_response(exc.read())
    except urllib.error.URLError as exc:
        raise HmeError(f"连接 iCloud 失败：{exc.reason}") from exc


class HmeClient:
    def __init__(self, config: HmeConfig, transport: Transport = default_transport):
        self.config = config
        self.transport = transport

    def check(self) -> dict[str, Any]:
        settings = self._list_settings()
        aliases = settings.get("hmeEmails") or []
        return {
            "selectedForwardTo": settings.get("selectedForwardTo", ""),
            "forwardToEmails": settings.get("forwardToEmails", []),
            "aliasCount": len(aliases) if isinstance(aliases, list) else 0,
        }

    def generate_alias(self) -> str:
        response = self._request("POST", "/v1/hme/generate", {"langCode": self.config.lang_code})
        hme = (response.get("result") or {}).get("hme")
        if not isinstance(hme, str) or not hme.strip():
            raise HmeError("iCloud 未返回候选隐私邮箱地址。")
        return hme.strip()

    def reserve_alias(self, hme: str, label: str, note: str = "") -> dict[str, Any]:
        response = self._request(
            "POST",
            "/v1/hme/reserve",
            {"hme": hme, "label": label, "note": note},
        )
        alias = (response.get("result") or {}).get("hme")
        if not isinstance(alias, dict):
            raise HmeError("iCloud 未返回已创建的隐私邮箱信息。")
        return alias

    def create_alias(self, label: str, note: str = "") -> dict[str, Any]:
        candidate = self.generate_alias()
        return self.reserve_alias(candidate, label=label, note=note)

    def _list_settings(self) -> dict[str, Any]:
        response = self._request("GET", "/v2/hme/list")
        result = response.get("result")
        if not isinstance(result, dict):
            raise HmeError("iCloud 会话检查响应格式不正确。")
        return result

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        request = {
            "method": method,
            "url": self._url(path),
            "headers": self._headers(),
            "body": json.dumps(payload, separators=(",", ":"), ensure_ascii=False) if payload is not None else None,
            "timeout": DEFAULT_TIMEOUT_SECONDS,
        }
        status, response = self.transport(request)
        if status in {401, 403}:
            raise HmeError("iCloud 网页会话已过期或无权访问，请重新导入 Session。")
        if status >= 400:
            raise HmeError(f"iCloud 请求失败（HTTP {status}）：{_safe_error(response)}")
        if not isinstance(response, dict):
            raise HmeError("iCloud 返回了无法识别的响应。")
        if response.get("success") is not True:
            raise HmeError(f"iCloud 拒绝了本次操作：{_safe_error(response)}")
        return response

    def _url(self, path: str) -> str:
        if path not in {"/v2/hme/list", "/v1/hme/generate", "/v1/hme/reserve"}:
            raise HmeError("HME 请求端点不在允许列表中。")
        query = urllib.parse.urlencode(
            {
                "clientBuildNumber": self.config.client_build_number,
                "clientMasteringNumber": self.config.client_mastering_number,
                "clientId": self.config.client_id,
                "dsid": self.config.dsid,
            }
        )
        return f"https://{self.config.host}{path}?{query}"

    def _headers(self) -> dict[str, str]:
        return {
            "Accept": "*/*",
            "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
            "Content-Type": "text/plain",
            "Origin": self.config.origin,
            "Referer": self.config.referer,
            "User-Agent": self.config.user_agent,
            "Cookie": self.config.cookie,
        }


def is_hme_host(host: str) -> bool:
    lowered = _clean_host(host).lower().rstrip(".")
    return any(lowered.endswith(suffix) for suffix in HME_HOST_SUFFIXES)


def _value(data: Mapping[str, Any], *keys: str, default: str | None = None) -> str:
    for key in keys:
        value = data.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    if default is not None:
        return default
    raise HmeError(f"iCloud 网页会话缺少字段：{keys[0]}")


def _clean_host(host: str) -> str:
    candidate = host.strip()
    parsed = urllib.parse.urlparse(candidate if "://" in candidate else f"//{candidate}")
    return (parsed.hostname or "").strip().lower()


def _validate_config(config: HmeConfig) -> None:
    if not is_hme_host(config.host):
        raise HmeError("iCloud HME 主机地址不在允许列表中。")
    cookie_names = {
        part.partition("=")[0].strip()
        for part in config.cookie.split(";")
        if part.partition("=")[0].strip()
    }
    missing = [name for name in CORE_SESSION_COOKIE_NAMES if name not in cookie_names]
    if missing:
        raise HmeError("iCloud Cookie 缺少必要会话字段：" + ", ".join(missing))


def _decode_response(raw: bytes) -> Any:
    text = raw.decode("utf-8", errors="replace")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def _safe_error(response: Any) -> str:
    text = json.dumps(response, ensure_ascii=False) if isinstance(response, (dict, list)) else str(response)
    for name in CORE_SESSION_COOKIE_NAMES:
        text = re.sub(rf"({re.escape(name)}\s*[=:]\s*)[^;,\s\"']+", rf"\1<已隐藏>", text)
    return text[:400]
