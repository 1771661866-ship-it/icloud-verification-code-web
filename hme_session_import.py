# -*- coding: utf-8 -*-
"""从浏览器开发者工具导入 iCloud HME 网页会话。"""

from __future__ import annotations

import json
import os
import re
import secrets
import threading
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from hme_client import CORE_SESSION_COOKIE_NAMES, is_hme_host


MAX_IMPORT_TEXT_LENGTH = 2_000_000
_SAVE_LOCK = threading.RLock()


def parse_import_text(text: str) -> dict[str, str]:
    stripped = text.strip()
    if not stripped:
        raise ValueError("请粘贴 /v2/hme/list 的 cURL 或 HAR JSON。")
    if len(stripped) > MAX_IMPORT_TEXT_LENGTH:
        raise ValueError("导入内容过大，请只复制 /v2/hme/list 请求的 cURL。")
    try:
        data = json.loads(stripped)
    except json.JSONDecodeError:
        return parse_hme_curl(text)
    if isinstance(data, dict) and isinstance(data.get("log"), dict):
        return _parse_har(data)
    return parse_hme_curl(text)


def parse_hme_curl(curl_text: str) -> dict[str, str]:
    normalized = _normalize_curl_text(curl_text)
    parsed = _parse_hme_url(_extract_url(normalized))
    config = _config_from_url(parsed, _extract_cookie(normalized))
    _add_optional_curl_header(config, normalized, "Origin", "origin")
    _add_optional_curl_header(config, normalized, "Referer", "referer")
    _add_optional_curl_header(config, normalized, "User-Agent", "userAgent")
    return config


def save_imported_session(config: dict[str, str], config_path: Path) -> None:
    """原子保存敏感会话文件，避免并发写入产生半截 JSON。"""
    payload = json.dumps(config, ensure_ascii=False, indent=2) + "\n"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = config_path.with_name(f".{config_path.name}.{secrets.token_hex(6)}.tmp")
    with _SAVE_LOCK:
        try:
            temporary.write_text(payload, encoding="utf-8")
            _restrict_permissions(temporary)
            os.replace(temporary, config_path)
            _restrict_permissions(config_path)
        finally:
            if temporary.exists():
                temporary.unlink()


def _parse_har(data: dict[str, Any]) -> dict[str, str]:
    request = _find_har_hme_request(data)
    parsed = _parse_hme_url(str(request.get("url", "")))
    config = _config_from_url(parsed, _extract_cookie_from_har_request(request))
    _add_optional_har_header(config, request, "Origin", "origin")
    _add_optional_har_header(config, request, "Referer", "referer")
    _add_optional_har_header(config, request, "User-Agent", "userAgent")
    return config


def _find_har_hme_request(data: dict[str, Any]) -> dict[str, Any]:
    entries = data.get("log", {}).get("entries", [])
    if not isinstance(entries, list):
        raise ValueError("HAR log.entries 必须是数组。")
    fallback = None
    for entry in entries:
        request = entry.get("request") if isinstance(entry, dict) else None
        if not isinstance(request, dict):
            continue
        parsed = urlparse(str(request.get("url", "")))
        if is_hme_host(parsed.hostname or "") and parsed.path.startswith("/v2/hme/list"):
            return request
        if fallback is None and is_hme_host(parsed.hostname or "") and "/hme/" in parsed.path:
            fallback = request
    if fallback is None:
        raise ValueError("HAR 中没有找到 HME 请求，请打开隐藏邮件地址页面后重新导出。")
    return fallback


def _parse_hme_url(url: str):
    parsed = urlparse(url)
    if not is_hme_host(parsed.hostname or ""):
        raise ValueError("cURL URL 必须是 Apple 的 maildomainws.icloud.com HME 请求。")
    if not (parsed.path.startswith("/v2/hme/list") or parsed.path.startswith("/v1/hme/")):
        raise ValueError("cURL URL 必须指向 /v2/hme/list 或 /v1/hme/ 端点。")
    return parsed


def _config_from_url(parsed: Any, cookie: str) -> dict[str, str]:
    _require_core_session_cookies(cookie)
    query = parse_qs(parsed.query)
    return {
        "host": parsed.hostname or "",
        "dsid": _query_value(query, "dsid"),
        "clientId": _query_value(query, "clientId"),
        "clientBuildNumber": _query_value(query, "clientBuildNumber"),
        "clientMasteringNumber": _query_value(query, "clientMasteringNumber"),
        "cookie": cookie,
        "langCode": "zh-tw",
    }


def _extract_url(curl_text: str) -> str:
    patterns = (
        r"""curl\s+(?:--location\s+)?(?P<quote>['"])(?P<url>https://.+?)(?P=quote)""",
        r"""curl\s+(?P<url>https://[^\s\\^'"]+)""",
    )
    for pattern in patterns:
        match = re.search(pattern, curl_text, re.S)
        if match:
            return match.group("url").strip()
    raise ValueError("没有在 cURL 文本中找到 URL。")


def _extract_cookie(curl_text: str) -> str:
    for cookie in _iter_option_values(curl_text, ("-b", "--cookie")):
        if cookie.strip():
            return cookie.strip()
    for header in _iter_option_values(curl_text, ("-H", "--header")):
        name, separator, value = header.partition(":")
        if separator and name.strip().lower() == "cookie" and value.strip():
            return value.strip()
    raise ValueError("没有在 cURL 中找到 Cookie，请对 /v2/hme/list 使用 Copy as cURL。")


def _extract_cookie_from_har_request(request: dict[str, Any]) -> str:
    headers = request.get("headers", [])
    if isinstance(headers, list):
        for header in headers:
            if not isinstance(header, dict):
                continue
            if str(header.get("name", "")).lower() == "cookie" and str(header.get("value", "")).strip():
                return str(header["value"]).strip()
    cookies = request.get("cookies", [])
    if isinstance(cookies, list):
        pairs = [
            f"{item.get('name')}={item.get('value')}"
            for item in cookies
            if isinstance(item, dict) and str(item.get("name", "")).strip()
        ]
        if pairs:
            return "; ".join(pairs)
    raise ValueError("HAR HME 请求中没有 Cookie，请导出包含请求 Cookie 的 HAR。")


def _add_optional_curl_header(config: dict[str, str], text: str, header_name: str, config_key: str) -> None:
    for header in _iter_option_values(text, ("-H", "--header")):
        name, separator, value = header.partition(":")
        if separator and name.strip().lower() == header_name.lower() and value.strip():
            config[config_key] = value.strip()
            return


def _add_optional_har_header(
    config: dict[str, str],
    request: dict[str, Any],
    header_name: str,
    config_key: str,
) -> None:
    headers = request.get("headers", [])
    if not isinstance(headers, list):
        return
    for header in headers:
        if isinstance(header, dict) and str(header.get("name", "")).lower() == header_name.lower():
            value = str(header.get("value", "")).strip()
            if value:
                config[config_key] = value
            return


def _require_core_session_cookies(cookie_header: str) -> None:
    names = {
        part.partition("=")[0].strip()
        for part in cookie_header.split(";")
        if part.partition("=")[0].strip()
    }
    missing = [name for name in CORE_SESSION_COOKIE_NAMES if name not in names]
    if missing:
        raise ValueError("Cookie 缺少必要 iCloud Session 字段：" + ", ".join(missing))


def _query_value(query: dict[str, list[str]], key: str) -> str:
    values = query.get(key)
    if not values or not values[0]:
        raise ValueError(f"HME 请求缺少查询参数：{key}")
    return values[0]


def _normalize_curl_text(text: str) -> str:
    normalized = re.sub(r"\^\s*\r?\n", " ", text)
    normalized = normalized.replace('^\\^"', '\\"')
    normalized = normalized.replace('^"', '"')
    return re.sub(r"\^([&|<>()])", r"\1", normalized)


def _iter_option_values(curl_text: str, option_names: tuple[str, ...]):
    escaped = "|".join(re.escape(name) for name in sorted(option_names, key=len, reverse=True))
    pattern = rf"(?<!\S)(?:{escaped})(?=\s)"
    for match in re.finditer(pattern, curl_text):
        value = _read_option_value(curl_text, match.end())
        if value is not None:
            yield value


def _read_option_value(text: str, start: int) -> str | None:
    index = start
    while index < len(text) and text[index].isspace():
        index += 1
    if index >= len(text):
        return None
    if text[index] not in {"'", '"'}:
        end = index
        while end < len(text) and not text[end].isspace():
            end += 1
        return text[index:end]

    quote = text[index]
    chars = []
    index += 1
    while index < len(text):
        char = text[index]
        if char == "\\" and index + 1 < len(text):
            chars.append(text[index + 1])
            index += 2
            continue
        if char == quote:
            return "".join(chars)
        chars.append(char)
        index += 1
    raise ValueError("cURL 参数引号没有闭合。")


def _restrict_permissions(path: Path) -> None:
    try:
        path.chmod(0o600)
    except OSError:
        # Windows 权限模型不使用 POSIX mode；Linux 部署时会执行成功。
        pass
