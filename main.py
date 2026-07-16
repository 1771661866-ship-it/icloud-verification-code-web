# -*- coding: utf-8 -*-
"""iCloud 隐私邮箱验证码 Web 面板。"""

from __future__ import annotations

from contextlib import asynccontextmanager
import secrets
import time
from collections import defaultdict, deque
from typing import Deque

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from admin_mailbox import AdminMailboxBrowser, AdminMailboxError
from admin_session import ADMIN_ROLE_FULL, ADMIN_ROLE_KEY_MANAGER, AdminSessionManager
from hme_client import HmeError
from hme_service import HmeManager
from mail_core import CachedMail, MailHeaderPreview, MailPreview, extract_recipient_addresses
from mail_monitor import MailCacheMonitor
from mailbox_auth import (
    create_mailbox_key_if_missing,
    get_admin_mailbox_key_info,
    is_valid_mailbox,
    list_configured_mailboxes,
    normalize_mailbox,
    parse_mailbox_and_key,
    upsert_mailbox_key,
    verify_mailbox_key,
)
from server_config import (
    BASE_DIR,
    BUILTIN_ACCOUNTS,
    HME_SESSION_DIR,
    MAIL_ADMIN_PASSWORD,
    MAIL_KEY_ADMIN_PASSWORD,
    POLL_INTERVAL_SECONDS,
    RECONNECT_INTERVAL_SECONDS,
    REQUEST_REFRESH_TIMEOUT_SECONDS,
    SCAN_LIMIT,
)
from translate_core import TranslateError, translate_mail, translate_texts


RATE_LIMIT_WINDOW_SECONDS = 60
RATE_LIMIT_MAX_REQUESTS = 12
ADMIN_RATE_LIMIT_MAX_REQUESTS = 6


mail_monitor = MailCacheMonitor(
    BUILTIN_ACCOUNTS,
    SCAN_LIMIT,
    poll_seconds=POLL_INTERVAL_SECONDS,
    reconnect_seconds=RECONNECT_INTERVAL_SECONDS,
)
admin_sessions = AdminSessionManager()
admin_mailbox = AdminMailboxBrowser(BUILTIN_ACCOUNTS)
hme_manager = HmeManager(BUILTIN_ACCOUNTS, HME_SESSION_DIR)


@asynccontextmanager
async def lifespan(_: FastAPI):
    mail_monitor.start()
    try:
        yield
    finally:
        mail_monitor.stop()
        admin_mailbox.close()


app = FastAPI(title="iCloud 验证码收件", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")
_request_times: dict[str, Deque[float]] = defaultdict(deque)
_admin_request_times: dict[str, Deque[float]] = defaultdict(deque)


class ReceiveRequest(BaseModel):
    mailbox: str
    access_key: str = ""


class TranslateRequest(BaseModel):
    subject: str = ""
    body: str = ""


class TranslateTextsRequest(BaseModel):
    texts: list[str]


class AdminMailboxKeyRequest(BaseModel):
    admin_password: str = ""
    mailbox: str
    action: str = "generate"


class AdminLoginRequest(BaseModel):
    password: str


class AdminMailListRequest(BaseModel):
    account: str = "all"
    query: str = ""
    page: int = 1
    page_size: int = 40
    refresh: bool = False


class AdminMailDetailRequest(BaseModel):
    account: str
    uid: str


class AdminHmeProfileRequest(BaseModel):
    profile: str


class AdminHmeSessionImportRequest(AdminHmeProfileRequest):
    text: str


class AdminHmeCreateAliasRequest(AdminHmeProfileRequest):
    label: str = "验证码收件台"
    note: str = ""


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request=request, name="index.html", context={"scan_limit": SCAN_LIMIT})


@app.get("/health")
def health() -> dict[str, object]:
    return {"status": "ok", "mail_monitor": mail_monitor.status()}


@app.post("/api/receive")
def receive_code(payload: ReceiveRequest, request: Request) -> JSONResponse:
    client_ip = request.client.host if request.client else "unknown"
    if not _allow_request(client_ip):
        return JSONResponse({"ok": False, "message": "请求过快，请稍后再试。"}, status_code=429)

    mailbox, access_key = parse_mailbox_and_key(payload.mailbox, payload.access_key)

    if not is_valid_mailbox(mailbox):
        return JSONResponse({"ok": False, "message": "请输入完整的隐私邮箱地址。"}, status_code=400)

    normalized_mailbox = normalize_mailbox(mailbox)
    key = create_mailbox_key_if_missing(normalized_mailbox)
    if key is not None:
        return JSONResponse(
            {
                "ok": False,
                "code": "mailbox_bound",
                "message": "此邮箱首次使用，已自动绑定查询 Key。请立即保存，丢失后将无法取件。",
                "mailbox": normalized_mailbox,
                "key": key,
                "credential": f"{normalized_mailbox}={key}",
            },
            status_code=409,
        )

    auth_result = verify_mailbox_key(mailbox, access_key)
    if not auth_result.ok:
        return JSONResponse({"ok": False, "message": auth_result.message}, status_code=403)

    result = _receive_mails(mailbox)
    if isinstance(result, str):
        return JSONResponse({"ok": False, "message": result})

    mails = result[:2]
    first_code = next((mail.verification_code for mail in mails if mail.verification_code), None)
    return JSONResponse(
        {
            "ok": True,
            "message": f"已找到 {len(mails)} 封匹配邮件。",
            "code": first_code,
            "mails": [_mail_to_payload(mail) for mail in mails],
        }
    )


@app.post("/api/translate")
def translate_message(payload: TranslateRequest, request: Request) -> JSONResponse:
    client_ip = request.client.host if request.client else "unknown"
    if not _allow_request(client_ip):
        return JSONResponse({"ok": False, "message": "请求过快，请稍后再试。"}, status_code=429)

    try:
        result = translate_mail(payload.subject, payload.body)
    except TranslateError as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=502)

    return JSONResponse(
        {
            "ok": True,
            "subject": result.subject,
            "body": result.body,
            "provider": result.provider,
        }
    )


@app.post("/api/translate-texts")
def translate_text_nodes(payload: TranslateTextsRequest, request: Request) -> JSONResponse:
    client_ip = request.client.host if request.client else "unknown"
    if not _allow_request(client_ip):
        return JSONResponse({"ok": False, "message": "请求过快，请稍后再试。"}, status_code=429)

    texts = [text for text in payload.texts if text.strip()]
    if not texts:
        return JSONResponse({"ok": False, "message": "没有可翻译的内容。"}, status_code=400)
    if len(texts) > 160:
        return JSONResponse({"ok": False, "message": "HTML 文本片段过多，请切回文本视图翻译。"}, status_code=400)

    try:
        result = translate_texts(texts)
    except TranslateError as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=502)

    return JSONResponse(
        {
            "ok": True,
            "texts": result.texts,
            "provider": result.provider,
        }
    )


@app.post("/api/admin/mailbox-key")
def admin_mailbox_key(payload: AdminMailboxKeyRequest, request: Request) -> JSONResponse:
    client_ip = request.client.host if request.client else "unknown"
    if not _verify_admin_session(request) and not _verify_key_admin_password(payload.admin_password):
        if not _allow_admin_request(client_ip):
            return JSONResponse({"ok": False, "message": "管理员密码错误次数过多，请稍后再试。"}, status_code=429)
        return JSONResponse({"ok": False, "message": "管理员密码错误，或服务端未启用管理员功能。"}, status_code=403)

    raw_mailbox, _ = parse_mailbox_and_key(payload.mailbox)
    mailbox = normalize_mailbox(raw_mailbox)
    if not is_valid_mailbox(mailbox):
        return JSONResponse({"ok": False, "message": "请输入完整的隐私邮箱地址。"}, status_code=400)

    action = payload.action.strip().lower()
    if action not in {"generate", "reset"}:
        return JSONResponse({"ok": False, "message": "操作类型不正确。"}, status_code=400)

    if action == "generate":
        key = create_mailbox_key_if_missing(mailbox)
        if key is None:
            return JSONResponse({"ok": False, "message": "此邮箱已绑定 Key；需要更换请点重置。"}, status_code=409)
    else:
        key = upsert_mailbox_key(mailbox)
    credential = f"{mailbox}={key}"
    message = "已生成邮箱查询 Key。" if action == "generate" else "已重置邮箱查询 Key，旧 Key 已失效。"
    return JSONResponse(
        {
            "ok": True,
            "message": message,
            "mailbox": mailbox,
            "key": key,
            "credential": credential,
        }
    )


@app.post("/api/admin/login")
def admin_login(payload: AdminLoginRequest, request: Request) -> JSONResponse:
    client_ip = request.client.host if request.client else "unknown"
    role = _resolve_admin_role(payload.password)
    if role is None:
        if not _allow_admin_request(client_ip):
            return JSONResponse({"ok": False, "message": "管理员密码错误次数过多，请稍后再试。"}, status_code=429)
        return JSONResponse({"ok": False, "message": "管理员密码错误，或服务端未启用管理员功能。"}, status_code=403)

    token = admin_sessions.create(role=role)
    can_read_mail = role == ADMIN_ROLE_FULL
    permissions = ["key:manage"]
    if can_read_mail:
        permissions.extend(("mail:read", "hme:create"))
    return JSONResponse(
        {
            "ok": True,
            "token": token,
            "expires_in": None,
            "role": role,
            "permissions": permissions,
            "accounts": [label for label, _, _ in BUILTIN_ACCOUNTS] if can_read_mail else [],
        },
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/admin/mails")
def admin_mail_list(payload: AdminMailListRequest, request: Request) -> JSONResponse:
    auth_error = _mail_admin_auth_error(request)
    if auth_error is not None:
        return auth_error

    try:
        page = admin_mailbox.list_messages(
            account=payload.account,
            query=payload.query,
            page=payload.page,
            page_size=payload.page_size,
            force_refresh=payload.refresh,
        )
    except AdminMailboxError as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=502)

    return JSONResponse(
        {
            "ok": True,
            "mails": [_mail_header_to_payload(mail) for mail in page.items],
            "total": page.total,
            "page": page.page,
            "page_size": page.page_size,
            "total_pages": page.total_pages,
            "account_counts": dict(page.account_counts),
        },
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/admin/logout")
def admin_logout(request: Request) -> JSONResponse:
    token = _admin_session_token(request)
    if token:
        admin_sessions.revoke(token)
    return JSONResponse({"ok": True}, headers={"Cache-Control": "no-store"})


@app.post("/api/admin/mail")
def admin_mail_detail(payload: AdminMailDetailRequest, request: Request) -> JSONResponse:
    auth_error = _mail_admin_auth_error(request)
    if auth_error is not None:
        return auth_error

    try:
        mail = admin_mailbox.get_message(payload.account, payload.uid)
    except AdminMailboxError as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=502)

    return JSONResponse(
        {"ok": True, "mail": _admin_mail_to_payload(mail)},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/admin/hme/status")
def admin_hme_status(request: Request) -> JSONResponse:
    auth_error = _hme_admin_auth_error(request)
    if auth_error is not None:
        return auth_error
    return JSONResponse(
        {"ok": True, "profiles": hme_manager.statuses()},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/admin/hme/session/import")
def admin_hme_session_import(payload: AdminHmeSessionImportRequest, request: Request) -> JSONResponse:
    auth_error = _hme_admin_auth_error(request)
    if auth_error is not None:
        return auth_error
    try:
        result = hme_manager.import_session(payload.profile, payload.text)
    except ValueError as exc:
        return _admin_error(str(exc), 400)
    except HmeError as exc:
        return _admin_error(str(exc), 502)
    except OSError:
        return _admin_error("保存 iCloud 网页会话失败，请检查数据目录权限。", 500)
    return JSONResponse(
        {"ok": True, "message": "iCloud 网页会话已导入并验证。", **result},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/admin/hme/session/check")
def admin_hme_session_check(payload: AdminHmeProfileRequest, request: Request) -> JSONResponse:
    auth_error = _hme_admin_auth_error(request)
    if auth_error is not None:
        return auth_error
    try:
        check = hme_manager.check_session(payload.profile)
    except ValueError as exc:
        return _admin_error(str(exc), 400)
    except HmeError as exc:
        return _admin_error(str(exc), 502)
    return JSONResponse(
        {"ok": True, "message": "iCloud 网页会话有效。", "check": check},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/admin/hme/aliases")
def admin_hme_create_alias(payload: AdminHmeCreateAliasRequest, request: Request) -> JSONResponse:
    auth_error = _hme_admin_auth_error(request)
    if auth_error is not None:
        return auth_error
    try:
        alias = hme_manager.create_alias(payload.profile, payload.label, payload.note)
        mailbox = normalize_mailbox(str(alias["hme"]))
        if not is_valid_mailbox(mailbox):
            raise HmeError("iCloud 返回的隐私邮箱地址格式不正确。")
    except ValueError as exc:
        return _admin_error(str(exc), 400)
    except HmeError as exc:
        return _admin_error(str(exc), 502)

    try:
        key = upsert_mailbox_key(mailbox)
    except OSError:
        return JSONResponse(
            {
                "ok": False,
                "code": "key_save_failed",
                "message": f"隐私邮箱已创建：{mailbox}，但查询 Key 保存失败，请在 Key 管理中为该邮箱生成 Key。",
                "alias": alias,
                "mailbox": mailbox,
            },
            status_code=500,
            headers={"Cache-Control": "no-store"},
        )
    return JSONResponse(
        {
            "ok": True,
            "message": "隐私邮箱已创建，并已生成查询 Key。",
            "alias": alias,
            "mailbox": mailbox,
            "key": key,
            "credential": f"{mailbox}={key}",
        },
        headers={"Cache-Control": "no-store"},
    )


def _receive_mails(mailbox: str) -> list[MailPreview] | str:
    mail_monitor.refresh_now(timeout_seconds=REQUEST_REFRESH_TIMEOUT_SECONDS)
    mails = mail_monitor.find(mailbox, limit=2)
    if mails:
        return mails

    monitor_status = mail_monitor.status()
    if not monitor_status["has_cache"]:
        return "后台收件正在初始化，请稍后再试。"

    accounts = monitor_status["accounts"]
    if isinstance(accounts, list) and accounts and not any(account.get("ok") for account in accounts):
        return "后台收件连接异常，请稍后重试或检查服务日志。"

    return "没有找到匹配邮件。"


def _mail_to_payload(mail: MailPreview) -> dict[str, object]:
    return {
        "account": mail.account,
        "subject": mail.subject,
        "sender": mail.sender,
        "recipients": mail.recipients,
        "date": mail.date_text,
        "matched_field": mail.matched_field,
        "verification_code": mail.verification_code,
        "body": mail.body,
        "html_body": mail.html_body,
        "inline_assets": dict(mail.inline_assets),
    }


def _mail_header_to_payload(mail: MailHeaderPreview) -> dict[str, object]:
    return {
        "account": mail.account,
        "uid": mail.uid,
        "subject": mail.subject,
        "sender": mail.sender,
        "recipients": mail.recipients,
        "date": mail.date_text,
        "unread": mail.unread,
    }


def _admin_mail_to_payload(mail: CachedMail) -> dict[str, object]:
    payload = _mail_to_payload(mail.to_preview("管理员查看"))
    recipient_mailbox = _resolve_admin_recipient_mailbox(mail)
    key_info = get_admin_mailbox_key_info(recipient_mailbox)
    payload.update(
        {
            "recipient_mailbox": recipient_mailbox,
            "access_key": key_info.key,
            "key_status": key_info.status,
            "key_hint": key_info.key_hint,
            "key_enabled": key_info.enabled,
        }
    )
    return payload


def _resolve_admin_recipient_mailbox(mail: CachedMail) -> str:
    addresses: list[str] = []
    for _, values in mail.recipient_fields:
        addresses.extend(extract_recipient_addresses(values))
    if not addresses:
        addresses.extend(extract_recipient_addresses((mail.recipients,)))

    ordered_addresses = tuple(dict.fromkeys(addresses))
    configured = set(list_configured_mailboxes())
    builtin_addresses = {normalize_mailbox(account) for _, account, _ in BUILTIN_ACCOUNTS}

    for address in ordered_addresses:
        if address in configured:
            return address
    for address in ordered_addresses:
        if address not in builtin_addresses and address.endswith("@icloud.com"):
            return address
    for address in ordered_addresses:
        if address not in builtin_addresses:
            return address
    return ordered_addresses[0] if ordered_addresses else ""


def _allow_request(client_ip: str) -> bool:
    return _allow_limited_request(_request_times[client_ip], RATE_LIMIT_MAX_REQUESTS)


def _allow_admin_request(client_ip: str) -> bool:
    return _allow_limited_request(_admin_request_times[client_ip], ADMIN_RATE_LIMIT_MAX_REQUESTS)


def _allow_limited_request(queue: Deque[float], max_requests: int) -> bool:
    now = time.monotonic()
    while queue and now - queue[0] > RATE_LIMIT_WINDOW_SECONDS:
        queue.popleft()
    if len(queue) >= max_requests:
        return False
    queue.append(now)
    return True


def _verify_admin_password(password: str) -> bool:
    expected = MAIL_ADMIN_PASSWORD.strip()
    provided = password.strip()
    return bool(expected) and secrets.compare_digest(provided, expected)


def _verify_key_admin_password(password: str) -> bool:
    return _resolve_admin_role(password) is not None


def _resolve_admin_role(password: str) -> str | None:
    provided = password.strip()
    if _verify_admin_password(provided):
        return ADMIN_ROLE_FULL

    expected = MAIL_KEY_ADMIN_PASSWORD.strip()
    full_password = MAIL_ADMIN_PASSWORD.strip()
    if not expected:
        return None
    if full_password and secrets.compare_digest(expected, full_password):
        return None
    return ADMIN_ROLE_KEY_MANAGER if secrets.compare_digest(provided, expected) else None


def _verify_admin_session(request: Request) -> bool:
    return admin_sessions.verify(_admin_session_token(request))


def _admin_session_role(request: Request) -> str | None:
    return admin_sessions.role(_admin_session_token(request))


def _mail_admin_auth_error(request: Request) -> JSONResponse | None:
    return _full_admin_auth_error(request, "当前密码仅允许 Key 管理，不能查看全部邮件。")


def _hme_admin_auth_error(request: Request) -> JSONResponse | None:
    return _full_admin_auth_error(request, "当前密码仅允许 Key 管理，不能创建隐私邮箱。")


def _full_admin_auth_error(request: Request, denied_message: str) -> JSONResponse | None:
    role = _admin_session_role(request)
    if role is None:
        return JSONResponse(
            {"ok": False, "message": "管理员登录已失效，请重新输入密码。"},
            status_code=401,
        )
    if role != ADMIN_ROLE_FULL:
        return JSONResponse(
            {"ok": False, "message": denied_message},
            status_code=403,
            headers={"Cache-Control": "no-store"},
        )
    return None


def _admin_error(message: str, status_code: int) -> JSONResponse:
    return JSONResponse(
        {"ok": False, "message": message},
        status_code=status_code,
        headers={"Cache-Control": "no-store"},
    )


def _admin_session_token(request: Request) -> str:
    authorization = request.headers.get("authorization", "")
    scheme, _, token = authorization.partition(" ")
    return token.strip() if scheme.lower() == "bearer" else ""
