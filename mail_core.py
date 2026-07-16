# -*- coding: utf-8 -*-
"""iCloud 邮件读取与解析核心逻辑。"""

from __future__ import annotations

import base64
import html
import imaplib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email import policy
from email.header import decode_header, make_header
from email.message import EmailMessage, Message
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime
from typing import Iterable


IMAP_HOST = "imap.mail.me.com"
IMAP_PORT = 993
DISPLAY_TIMEZONE = timezone(timedelta(hours=8), name="Asia/Shanghai")

TARGET_HEADER_FIELDS = (
    "To",
    "Cc",
    "Bcc",
    "Delivered-To",
    "X-Original-To",
    "Envelope-To",
    "X-Forwarded-To",
    "Apparently-To",
    "Original-Recipient",
)
EMAIL_ADDRESS_PATTERN = re.compile(
    r"(?<![A-Za-z0-9._%+\-])([A-Za-z0-9._%+\-]+@[A-Za-z0-9](?:[A-Za-z0-9.\-]*[A-Za-z0-9])?)(?![A-Za-z0-9._%+\-])"
)

VERIFICATION_KEYWORDS = (
    "验证码",
    "驗證碼",
    "校验码",
    "动态码",
    "认证码",
    "認証コード",
    "認証番号",
    "確認コード",
    "确认码",
    "確認碼",
    "verification code",
    "verify code",
    "confirmation code",
    "confirm code",
    "validation code",
    "validate your email",
    "code below",
    "security code",
    "one-time code",
    "one time code",
    "login code",
    "auth code",
)


@dataclass(frozen=True)
class MailPreview:
    """界面展示用的邮件摘要。"""

    account: str
    subject: str
    sender: str
    recipients: str
    date_text: str
    sort_timestamp: float
    matched_field: str
    verification_code: str | None
    body: str
    html_body: str | None = None
    inline_assets: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class MailHeaderPreview:
    """管理员邮箱列表使用的轻量邮件头。"""

    account: str
    uid: str
    subject: str
    sender: str
    recipients: str
    date_text: str
    sort_timestamp: float
    unread: bool


@dataclass(frozen=True)
class CachedMail:
    """后台常驻缓存里的邮件数据。"""

    account: str
    uid: str
    subject: str
    sender: str
    recipients: str
    date_text: str
    sort_timestamp: float
    recipient_fields: tuple[tuple[str, tuple[str, ...]], ...]
    verification_code: str | None
    body: str
    html_body: str | None = None
    inline_assets: tuple[tuple[str, str], ...] = ()

    def to_preview(self, matched_field: str) -> MailPreview:
        return MailPreview(
            account=self.account,
            subject=self.subject,
            sender=self.sender,
            recipients=self.recipients,
            date_text=self.date_text,
            sort_timestamp=self.sort_timestamp,
            matched_field=matched_field,
            verification_code=self.verification_code,
            body=self.body,
            html_body=self.html_body,
            inline_assets=self.inline_assets,
        )


class MailReceiveError(RuntimeError):
    """收件失败时抛出给界面层的中文错误。"""


def receive_first_two(
    account: str,
    app_password: str,
    target_address: str,
    scan_limit: int = 300,
    account_label: str | None = None,
) -> list[MailPreview]:
    """读取收件箱里匹配指定隐私邮箱地址的最新两封邮件。"""

    account = account.strip()
    target_address = target_address.strip().lower()
    if not account:
        raise MailReceiveError("请输入苹果邮箱账号。")
    if not app_password:
        raise MailReceiveError("请输入 App 专用密码。")
    if not target_address or "@" not in target_address:
        raise MailReceiveError("请输入完整的隐私邮箱地址。")
    if scan_limit < 0:
        raise MailReceiveError("扫描数量不能小于 0。")

    mail = open_icloud_inbox(account, app_password)
    try:
        cached_mails = receive_recent_from_open_mailbox(mail, scan_limit, account_label or account)
        return match_cached_mails(cached_mails, target_address, limit=2)
    finally:
        close_icloud_mailbox(mail)


def open_icloud_inbox(account: str, app_password: str) -> imaplib.IMAP4_SSL:
    mail = _login_icloud(account, app_password)
    try:
        status, _ = mail.select("INBOX", readonly=True)
        if status != "OK":
            raise MailReceiveError("无法打开收件箱 INBOX。")
        return mail
    except Exception:
        close_icloud_mailbox(mail)
        raise


def close_icloud_mailbox(mail: imaplib.IMAP4_SSL) -> None:
    try:
        mail.close()
    except imaplib.IMAP4.error:
        pass
    try:
        mail.logout()
    except imaplib.IMAP4.error:
        pass


def list_recent_uids(mail: imaplib.IMAP4_SSL, scan_limit: int) -> list[str]:
    status, data = mail.uid("search", None, "UNDELETED")
    if status != "OK" or not data or not data[0]:
        return []
    uids = [
        uid
        for raw_uid in data[0].split()
        if (uid := raw_uid.decode("ascii", errors="ignore")).isdigit()
    ]
    uids.sort(key=int, reverse=True)
    return uids if scan_limit == 0 else uids[:scan_limit]


def receive_recent_from_open_mailbox(
    mail: imaplib.IMAP4_SSL,
    scan_limit: int,
    account_label: str,
) -> list[CachedMail]:
    return [fetch_cached_mail_by_uid(mail, uid, account_label) for uid in list_recent_uids(mail, scan_limit)]


def fetch_cached_mail_by_uid(mail: imaplib.IMAP4_SSL, uid: str, account_label: str) -> CachedMail:
    full_msg = _fetch_full_message_by_uid(mail, uid)
    return _to_cached_mail(full_msg, uid, account_label)


def fetch_mail_headers_by_uids(
    mail: imaplib.IMAP4_SSL,
    uids: Iterable[str],
    account_label: str,
) -> list[MailHeaderPreview]:
    ordered_uids = [uid for uid in uids if uid]
    if not ordered_uids:
        return []

    message_set = ",".join(ordered_uids)
    status, data = mail.uid(
        "fetch",
        message_set,
        "(UID FLAGS BODY.PEEK[HEADER.FIELDS (SUBJECT FROM TO DATE)])",
    )
    if status != "OK":
        raise MailReceiveError("读取邮件列表失败。")

    headers_by_uid: dict[str, MailHeaderPreview] = {}
    for item in data:
        if not isinstance(item, tuple) or len(item) < 2 or not isinstance(item[1], bytes):
            continue
        metadata = item[0] if isinstance(item[0], bytes) else str(item[0]).encode("ascii", errors="ignore")
        uid_match = re.search(rb"\bUID\s+(\d+)\b", metadata, flags=re.I)
        if not uid_match:
            continue
        uid = uid_match.group(1).decode("ascii")
        message = BytesParser(policy=policy.default).parsebytes(item[1])
        date_value = _parse_date(message.get("Date", ""))
        headers_by_uid[uid] = MailHeaderPreview(
            account=account_label,
            uid=uid,
            subject=_decode_text(message.get("Subject", "无主题")) or "无主题",
            sender=_decode_text(message.get("From", "未知发件人")) or "未知发件人",
            recipients=_decode_text(message.get("To", "")) or "未显示",
            date_text=_format_date(message.get("Date", ""), date_value),
            sort_timestamp=date_value.timestamp() if date_value else 0.0,
            unread=b"\\Seen" not in metadata,
        )

    return [headers_by_uid[uid] for uid in ordered_uids if uid in headers_by_uid]


def match_cached_mails(cached_mails: Iterable[CachedMail], target_address: str, limit: int = 2) -> list[MailPreview]:
    target = target_address.strip().lower()
    matched: list[MailPreview] = []
    for cached_mail in sorted(cached_mails, key=lambda item: item.sort_timestamp, reverse=True):
        matched_field = _matched_cached_recipient_field(cached_mail, target)
        if not matched_field:
            continue
        matched.append(cached_mail.to_preview(matched_field))
        if len(matched) >= limit:
            break
    return matched


def _login_icloud(account: str, app_password: str) -> imaplib.IMAP4_SSL:
    """按苹果文档优先尝试原始账号，失败后尝试邮箱名前缀。"""

    candidates = [account]
    if "@" in account:
        candidates.append(account.split("@", 1)[0])

    last_error = ""
    for username in _dedupe(candidates):
        try:
            mail = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT)
            mail.login(username, app_password)
            return mail
        except imaplib.IMAP4.error as exc:
            last_error = str(exc)
            try:
                mail.logout()  # type: ignore[possibly-undefined]
            except Exception:
                pass
        except OSError as exc:
            raise MailReceiveError(f"无法连接 iCloud 邮件服务器：{exc}") from exc

    detail = f"服务器返回：{last_error}" if last_error else "请检查账号和 App 专用密码。"
    raise MailReceiveError(f"登录失败。{detail}")


def _dedupe(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        key = value.strip().lower()
        if key and key not in seen:
            seen.add(key)
            result.append(value.strip())
    return result


def _fetch_headers(mail: imaplib.IMAP4_SSL, message_id: bytes) -> EmailMessage:
    fields = " ".join(TARGET_HEADER_FIELDS)
    query = f"(BODY.PEEK[HEADER.FIELDS ({fields})])"
    status, data = mail.fetch(message_id, query)
    if status != "OK":
        raise MailReceiveError("读取邮件头失败。")
    return _parse_fetch_bytes(data)


def _fetch_full_message(mail: imaplib.IMAP4_SSL, message_id: bytes) -> EmailMessage:
    status, data = mail.fetch(message_id, "(BODY.PEEK[])")
    if status != "OK":
        raise MailReceiveError("读取邮件内容失败。")
    return _parse_fetch_bytes(data)


def _fetch_full_message_by_uid(mail: imaplib.IMAP4_SSL, uid: str) -> EmailMessage:
    status, data = mail.uid("fetch", uid.encode("ascii"), "(BODY.PEEK[])")
    if status != "OK":
        raise MailReceiveError("读取邮件内容失败。")
    return _parse_fetch_bytes(data)


def _parse_fetch_bytes(fetch_data: list[object]) -> EmailMessage:
    for item in fetch_data:
        if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], bytes):
            return BytesParser(policy=policy.default).parsebytes(item[1])
    raise MailReceiveError("服务器返回了无法解析的邮件数据。")


def _matched_recipient_field(message: Message, target_address: str) -> str | None:
    target = target_address.lower()
    for field in TARGET_HEADER_FIELDS:
        values = message.get_all(field, [])
        if not values:
            continue

        if target in _extract_recipient_addresses(values):
            return field
    return None


def _matched_cached_recipient_field(cached_mail: CachedMail, target_address: str) -> str | None:
    for field, values in cached_mail.recipient_fields:
        if target_address in _extract_recipient_addresses(values):
            return field
    return None


def _extract_recipient_addresses(values: Iterable[object]) -> set[str]:
    return set(extract_recipient_addresses(values))


def extract_recipient_addresses(values: Iterable[object]) -> tuple[str, ...]:
    """按邮件头出现顺序提取并去重收件地址。"""

    decoded_values = [_decode_text(value) for value in values]
    addresses: list[str] = []
    seen: set[str] = set()

    def append(address: str) -> None:
        normalized = address.strip().lower()
        if normalized and normalized not in seen:
            seen.add(normalized)
            addresses.append(normalized)

    for _, address in getaddresses(decoded_values):
        append(address)
    for value in decoded_values:
        for match in EMAIL_ADDRESS_PATTERN.finditer(value):
            append(match.group(1))
    return tuple(addresses)


def _to_preview(message: EmailMessage, matched_field: str, account: str) -> MailPreview:
    subject = _decode_text(message.get("Subject", "无主题")) or "无主题"
    sender = _decode_text(message.get("From", "未知发件人")) or "未知发件人"
    recipients = _decode_text(message.get("To", "")) or "未显示"
    date_value = _parse_date(message.get("Date", ""))
    date_text = _format_date(message.get("Date", ""), date_value)
    sort_timestamp = date_value.timestamp() if date_value else 0.0
    body = _extract_body(message).strip() or "（邮件没有可显示的文本正文）"
    html_body = _extract_html_body(message)
    inline_assets = _extract_inline_assets(message)
    verification_code = extract_verification_code(f"{subject}\n{_extract_code_search_text(message)}")

    return MailPreview(
        account=account,
        subject=subject,
        sender=sender,
        recipients=recipients,
        date_text=date_text,
        sort_timestamp=sort_timestamp,
        matched_field=matched_field,
        verification_code=verification_code,
        body=body,
        html_body=html_body,
        inline_assets=inline_assets,
    )


def _to_cached_mail(message: EmailMessage, uid: str, account: str) -> CachedMail:
    subject = _decode_text(message.get("Subject", "无主题")) or "无主题"
    sender = _decode_text(message.get("From", "未知发件人")) or "未知发件人"
    recipients = _decode_text(message.get("To", "")) or "未显示"
    date_value = _parse_date(message.get("Date", ""))
    date_text = _format_date(message.get("Date", ""), date_value)
    sort_timestamp = date_value.timestamp() if date_value else 0.0
    body = _extract_body(message).strip() or "（邮件没有可显示的文本正文）"
    html_body = _extract_html_body(message)
    inline_assets = _extract_inline_assets(message)
    verification_code = extract_verification_code(f"{subject}\n{_extract_code_search_text(message)}")
    recipient_fields = tuple(
        (field, tuple(message.get_all(field, [])))
        for field in TARGET_HEADER_FIELDS
        if message.get_all(field, [])
    )

    return CachedMail(
        account=account,
        uid=uid,
        subject=subject,
        sender=sender,
        recipients=recipients,
        date_text=date_text,
        sort_timestamp=sort_timestamp,
        recipient_fields=recipient_fields,
        verification_code=verification_code,
        body=body,
        html_body=html_body,
        inline_assets=inline_assets,
    )


def extract_verification_code(text: str) -> str | None:
    """从邮件文本里识别最可能的验证码。"""

    normalized = _normalize_body(text)
    if not normalized:
        return None

    lowered = normalized.lower()
    candidates: list[tuple[int, int, str]] = []
    for match in re.finditer(r"(?<![\w@.-])(\d{4,8})(?![\w@-])", normalized):
        _add_code_candidate(candidates, match.group(1), match.start(1), lowered)

    for match in re.finditer(r"(?<![A-Za-z0-9])([A-Z0-9]{5,10})(?![A-Za-z0-9])", normalized, flags=re.I):
        code = match.group(1)
        if code.isdigit() or code.isalpha():
            continue
        _add_code_candidate(candidates, code, match.start(1), lowered, score_offset=-10)

    for match in re.finditer(r"(?<![A-Za-z0-9@._-])([A-Z0-9]{2,8}(?:[-‐‑‒–—][A-Z0-9]{2,8}){1,3})(?![A-Za-z0-9@_-])", normalized):
        _add_code_candidate(candidates, match.group(1), match.start(1), lowered, score_offset=12)

    if not candidates:
        return None
    candidates.sort(reverse=True)
    return candidates[0][2]


def _add_code_candidate(
    candidates: list[tuple[int, int, str]],
    code: str,
    start: int,
    lowered_text: str,
    score_offset: int = 0,
) -> None:
    normalized_code = _normalize_code_token(code)
    if not _compact_code(normalized_code):
        return
    score = _score_code_candidate(normalized_code, start, lowered_text) + score_offset
    if score > 0:
        candidates.append((score, -start, normalized_code))


def _normalize_code_token(code: str) -> str:
    return re.sub(r"[‐‑‒–—]", "-", code.strip())


def _compact_code(code: str) -> str:
    return re.sub(r"[-\s]", "", code)


def _score_code_candidate(code: str, start: int, lowered_text: str) -> int:
    compact_code = _compact_code(code)
    if not 4 <= len(compact_code) <= 16:
        return -100
    if re.fullmatch(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}", code):
        return -100
    if re.fullmatch(r"\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}", code):
        return -100
    if compact_code.isdigit() and len(compact_code) == 4 and 1900 <= int(compact_code) <= 2099:
        return -100

    score = 0
    if len(compact_code) == 6:
        score += 40
    elif len(compact_code) in {5, 7, 8}:
        score += 20
    elif len(compact_code) == 4:
        score += 8
    elif 9 <= len(compact_code) <= 12:
        score += 6

    if "-" in code:
        score += 16
    if any(char.isalpha() for char in compact_code) and any(char.isdigit() for char in compact_code):
        score += 18

    nearest_keyword_distance = _nearest_keyword_distance(start, lowered_text)
    if nearest_keyword_distance is not None:
        if nearest_keyword_distance <= 80:
            score += 120
        elif nearest_keyword_distance <= 200:
            score += 50
    elif compact_code.isdigit() and len(compact_code) == 6:
        score += 10
    else:
        score -= 30

    context = lowered_text[max(0, start - 16) : start + len(code) + 16]
    if re.search(r"\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}", context):
        score -= 80
    if re.search(r"\d{1,2}:\d{2}(:\d{2})?", context):
        score -= 40
    return score


def _nearest_keyword_distance(start: int, lowered_text: str) -> int | None:
    distances: list[int] = []
    for keyword in VERIFICATION_KEYWORDS:
        keyword = keyword.lower()
        search_from = 0
        while True:
            index = lowered_text.find(keyword, search_from)
            if index == -1:
                break
            distances.append(abs(start - index))
            search_from = index + len(keyword)
    if not distances:
        return None
    return min(distances)


def _decode_text(value: object) -> str:
    if value is None:
        return ""
    text = str(value)
    try:
        return str(make_header(decode_header(text)))
    except Exception:
        return text


def _parse_date(value: str) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return parsed
    return parsed.astimezone(DISPLAY_TIMEZONE)


def _format_date(value: str, date_value: datetime | None = None) -> str:
    if not value:
        return "未知时间"
    dt = date_value if date_value is not None else _parse_date(value)
    if dt is None:
        return _decode_text(value)
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _extract_body(message: Message) -> str:
    plain_parts, html_parts = _collect_body_parts(message)
    if plain_parts:
        return _normalize_body("\n\n".join(plain_parts))
    if html_parts:
        return _normalize_body(_html_to_text("\n\n".join(html_parts)))
    return ""


def _extract_html_body(message: Message) -> str | None:
    _, html_parts = _collect_body_parts(message)
    if not html_parts:
        return None
    return "\n\n".join(part.strip() for part in html_parts if part.strip()) or None


def _extract_code_search_text(message: Message) -> str:
    plain_parts, html_parts = _collect_body_parts(message)
    text_parts = [*plain_parts, *(_html_to_text(part) for part in html_parts)]
    return _normalize_body("\n\n".join(text_parts))


def _collect_body_parts(message: Message) -> tuple[list[str], list[str]]:
    plain_parts: list[str] = []
    html_parts: list[str] = []

    if message.is_multipart():
        for part in message.walk():
            if part.is_multipart():
                continue
            if _is_attachment(part):
                continue
            _append_body_part(part, plain_parts, html_parts)
    else:
        _append_body_part(message, plain_parts, html_parts)

    return plain_parts, html_parts


def _extract_inline_assets(message: Message) -> tuple[tuple[str, str], ...]:
    if not message.is_multipart():
        return ()

    assets: list[tuple[str, str]] = []
    seen: set[str] = set()
    for part in message.walk():
        if part.is_multipart():
            continue
        content_type = part.get_content_type()
        if not content_type.startswith("image/"):
            continue

        raw_payload = part.get_payload(decode=True)
        if not raw_payload:
            continue

        data_url = f"data:{content_type};base64,{base64.b64encode(raw_payload).decode('ascii')}"
        for key in _inline_asset_keys(part):
            if key and key not in seen:
                seen.add(key)
                assets.append((key, data_url))

    return tuple(assets)


def _inline_asset_keys(part: Message) -> tuple[str, ...]:
    keys: list[str] = []
    content_id = _normalize_content_reference(part.get("Content-ID", ""))
    if content_id:
        keys.extend((content_id, f"cid:{content_id}"))

    content_location = _decode_text(part.get("Content-Location", "")).strip()
    if content_location:
        keys.append(content_location)

    return tuple(_dedupe(keys))


def _normalize_content_reference(value: object) -> str:
    text = _decode_text(value).strip()
    if text.startswith("<") and text.endswith(">"):
        text = text[1:-1].strip()
    return text


def _is_attachment(part: Message) -> bool:
    disposition = part.get_content_disposition()
    return disposition == "attachment"


def _append_body_part(part: Message, plain_parts: list[str], html_parts: list[str]) -> None:
    content_type = part.get_content_type()
    if content_type not in {"text/plain", "text/html"}:
        return

    try:
        payload = part.get_content()
    except LookupError:
        raw_payload = part.get_payload(decode=True) or b""
        charset = part.get_content_charset() or "utf-8"
        payload = raw_payload.decode(charset, errors="replace")

    if content_type == "text/plain":
        plain_parts.append(str(payload))
    else:
        html_parts.append(str(payload))


def _html_to_text(value: str) -> str:
    value = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", value)
    value = re.sub(r"(?i)<br\s*/?>", "\n", value)
    value = re.sub(r"(?i)</p\s*>", "\n", value)
    value = re.sub(r"<[^>]+>", " ", value)
    return html.unescape(value)


def _normalize_body(value: str) -> str:
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()
