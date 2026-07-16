# -*- coding: utf-8 -*-
"""邮件正文翻译服务。"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from server_config import (
    TRANSLATE_API_KEY,
    TRANSLATE_API_URL,
    TRANSLATE_PROVIDER,
    TRANSLATE_TARGET_LANGUAGE,
    TRANSLATE_TIMEOUT_SECONDS,
)


class TranslateError(RuntimeError):
    """翻译失败时抛出给接口层的中文错误。"""


@dataclass(frozen=True)
class TranslationResult:
    subject: str
    body: str
    provider: str


@dataclass(frozen=True)
class TextListTranslationResult:
    texts: list[str]
    provider: str


def translate_mail(subject: str, body: str) -> TranslationResult:
    subject = subject.strip()
    body = body.strip()
    if not subject and not body:
        raise TranslateError("没有可翻译的内容。")

    provider = TRANSLATE_PROVIDER.strip().lower()
    if provider == "libretranslate":
        return TranslationResult(
            subject=_translate_with_libretranslate(subject) if subject else "",
            body=_translate_long_text_with_libretranslate(body) if body else "",
            provider="libretranslate",
        )
    if provider == "mymemory":
        return TranslationResult(
            subject=_translate_with_mymemory(subject) if subject else "",
            body=_translate_long_text_with_mymemory(body) if body else "",
            provider="mymemory",
        )
    if provider == "google":
        return TranslationResult(
            subject=_translate_with_google(subject) if subject else "",
            body=_translate_long_text_with_google(body) if body else "",
            provider="google",
        )

    raise TranslateError("翻译服务未启用。")


def translate_texts(texts: list[str]) -> TextListTranslationResult:
    clean_texts = [text for text in texts if text.strip()]
    if not clean_texts:
        raise TranslateError("没有可翻译的内容。")

    separator = "\n\n<<<ICLOUD_MAIL_TRANSLATE_SPLIT>>>\n\n"
    result = translate_mail("", separator.join(clean_texts))
    translated_texts = result.body.split(separator)

    if len(translated_texts) != len(clean_texts):
        translated_texts = [translate_mail("", text).body for text in clean_texts]

    return TextListTranslationResult(texts=translated_texts, provider=result.provider)


def _translate_long_text_with_mymemory(text: str) -> str:
    return _translate_chunks(text, max_bytes=480, translate_chunk=_translate_with_mymemory)


def _translate_long_text_with_libretranslate(text: str) -> str:
    return _translate_chunks(text, max_bytes=4200, translate_chunk=_translate_with_libretranslate)


def _translate_long_text_with_google(text: str) -> str:
    return _translate_chunks(text, max_bytes=4200, translate_chunk=_translate_with_google)


def _translate_chunks(text: str, max_bytes: int, translate_chunk) -> str:
    chunks = _split_text_by_bytes(text, max_bytes=max_bytes)
    translated: list[str] = []
    for chunk in chunks:
        if chunk.strip():
            translated.append(translate_chunk(chunk))
        else:
            translated.append(chunk)
    return "".join(translated)


def _split_text_by_bytes(text: str, max_bytes: int) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    current_size = 0

    for piece in _split_preserving_newlines(text):
        encoded_size = len(piece.encode("utf-8"))
        if current and current_size + encoded_size > max_bytes:
            chunks.append("".join(current))
            current = []
            current_size = 0

        if encoded_size <= max_bytes:
            current.append(piece)
            current_size += encoded_size
            continue

        for char in piece:
            char_size = len(char.encode("utf-8"))
            if current and current_size + char_size > max_bytes:
                chunks.append("".join(current))
                current = []
                current_size = 0
            current.append(char)
            current_size += char_size

    if current:
        chunks.append("".join(current))
    return chunks


def _split_preserving_newlines(text: str) -> list[str]:
    pieces: list[str] = []
    for line in text.splitlines(keepends=True):
        if len(line.encode("utf-8")) <= 480:
            pieces.append(line)
            continue
        words = line.split(" ")
        if len(words) == 1:
            pieces.append(line)
            continue
        for index, word in enumerate(words):
            suffix = " " if index < len(words) - 1 else ""
            pieces.append(word + suffix)
    return pieces


def _translate_with_mymemory(text: str) -> str:
    query = urllib.parse.urlencode(
        {
            "q": text,
            "langpair": f"auto|{TRANSLATE_TARGET_LANGUAGE}",
            "mt": "1",
        }
    )
    url = f"https://api.mymemory.translated.net/get?{query}"
    data = _request_json(url, method="GET")
    translated = data.get("responseData", {}).get("translatedText")
    if not translated:
        message = data.get("responseDetails") or "MyMemory 没有返回翻译结果。"
        raise TranslateError(str(message))
    return str(translated)


def _translate_with_google(text: str) -> str:
    query = urllib.parse.urlencode(
        {
            "client": "gtx",
            "sl": "auto",
            "tl": TRANSLATE_TARGET_LANGUAGE,
            "dt": "t",
            "q": text,
        }
    )
    url = f"https://translate.googleapis.com/translate_a/single?{query}"
    data = _request_json(url, method="GET")
    try:
        translated_parts = [part[0] for part in data[0] if part and part[0]]
    except (TypeError, IndexError) as exc:
        raise TranslateError("Google 翻译没有返回可用结果。") from exc
    translated = "".join(str(part) for part in translated_parts).strip()
    if not translated:
        raise TranslateError("Google 翻译没有返回可用结果。")
    return translated


def _translate_with_libretranslate(text: str) -> str:
    if not TRANSLATE_API_URL:
        raise TranslateError("未配置 LibreTranslate 地址。")

    payload = {
        "q": text,
        "source": "auto",
        "target": TRANSLATE_TARGET_LANGUAGE,
        "format": "text",
    }
    if TRANSLATE_API_KEY:
        payload["api_key"] = TRANSLATE_API_KEY

    data = _request_json(
        TRANSLATE_API_URL,
        method="POST",
        payload=payload,
    )
    translated = data.get("translatedText")
    if not translated:
        raise TranslateError("LibreTranslate 没有返回翻译结果。")
    return str(translated)


def _request_json(url: str, method: str, payload: dict[str, str] | None = None) -> dict[str, object]:
    body = None
    headers = {"User-Agent": "icloud-mail-web/1.0"}
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=TRANSLATE_TIMEOUT_SECONDS) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise TranslateError(f"翻译服务返回错误：HTTP {exc.code} {detail}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise TranslateError(f"无法连接翻译服务：{exc}") from exc
    except json.JSONDecodeError as exc:
        raise TranslateError("翻译服务返回了无法解析的数据。") from exc
