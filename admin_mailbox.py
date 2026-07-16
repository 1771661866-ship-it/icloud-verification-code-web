# -*- coding: utf-8 -*-
"""管理员全量邮箱浏览。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import imaplib
import math
import threading
import time
from typing import Callable, Iterable, TypeVar

from mail_core import (
    CachedMail,
    MailHeaderPreview,
    MailReceiveError,
    close_icloud_mailbox,
    fetch_cached_mail_by_uid,
    fetch_mail_headers_by_uids,
    list_recent_uids,
    open_icloud_inbox,
)


ALL_MAIL_SCAN_LIMIT = 1_000_000
HEADER_BATCH_SIZE = 100
_T = TypeVar("_T")


class AdminMailboxError(RuntimeError):
    """管理员邮箱读取失败。"""


@dataclass(frozen=True)
class AdminMailboxPage:
    items: tuple[MailHeaderPreview, ...]
    total: int
    page: int
    page_size: int
    total_pages: int
    account_counts: tuple[tuple[str, int], ...]


@dataclass
class _AccountMailboxState:
    label: str
    account: str
    password: str
    lock: threading.RLock = field(default_factory=threading.RLock)
    mailbox: imaplib.IMAP4_SSL | None = None
    headers: dict[str, MailHeaderPreview] = field(default_factory=dict)
    last_refresh: float = 0.0


class AdminMailboxBrowser:
    """按账号维护独立 IMAP 连接，只缓存轻量邮件头。"""

    def __init__(self, accounts: Iterable[tuple[str, str, str]], cache_seconds: int = 20) -> None:
        self._cache_seconds = cache_seconds
        self._states = {
            label: _AccountMailboxState(label=label, account=account, password=password)
            for label, account, password in accounts
        }

    @property
    def account_labels(self) -> tuple[str, ...]:
        return tuple(self._states)

    def list_messages(
        self,
        account: str = "all",
        query: str = "",
        page: int = 1,
        page_size: int = 40,
        force_refresh: bool = False,
    ) -> AdminMailboxPage:
        labels = self._selected_labels(account)
        page = max(1, page)
        page_size = min(100, max(1, page_size))

        if len(labels) > 1:
            with ThreadPoolExecutor(max_workers=len(labels)) as executor:
                groups = list(executor.map(lambda label: self._account_headers(label, force_refresh), labels))
        else:
            groups = [self._account_headers(labels[0], force_refresh)]

        messages = [message for group in groups for message in group]
        normalized_query = query.strip().casefold()
        if normalized_query:
            messages = [message for message in messages if _matches_query(message, normalized_query)]
        messages.sort(key=lambda message: (message.sort_timestamp, int(message.uid)), reverse=True)

        total = len(messages)
        total_pages = max(1, math.ceil(total / page_size))
        page = min(page, total_pages)
        start = (page - 1) * page_size
        items = tuple(messages[start : start + page_size])
        account_counts = tuple((label, len(self._states[label].headers)) for label in self.account_labels)
        return AdminMailboxPage(items, total, page, page_size, total_pages, account_counts)

    def get_message(self, account: str, uid: str) -> CachedMail:
        if account not in self._states or not uid.isdigit():
            raise AdminMailboxError("邮件账号或 UID 不正确。")
        state = self._states[account]
        with state.lock:
            return self._run_with_reconnect(
                state,
                lambda mailbox: fetch_cached_mail_by_uid(mailbox, uid, state.label),
            )

    def close(self) -> None:
        for state in self._states.values():
            with state.lock:
                self._discard_mailbox(state)

    def _selected_labels(self, account: str) -> tuple[str, ...]:
        if account == "all":
            labels = self.account_labels
            if labels:
                return labels
        elif account in self._states:
            return (account,)
        raise AdminMailboxError("管理员邮箱账号不存在。")

    def _account_headers(self, label: str, force_refresh: bool) -> list[MailHeaderPreview]:
        state = self._states[label]
        with state.lock:
            now = time.monotonic()
            if not force_refresh and state.headers and now - state.last_refresh < self._cache_seconds:
                return list(state.headers.values())

            def refresh(mailbox: imaplib.IMAP4_SSL) -> list[MailHeaderPreview]:
                uids = list_recent_uids(mailbox, ALL_MAIL_SCAN_LIMIT)
                current = {uid: state.headers[uid] for uid in uids if uid in state.headers}
                missing = [uid for uid in uids if uid not in current]
                for start in range(0, len(missing), HEADER_BATCH_SIZE):
                    batch = missing[start : start + HEADER_BATCH_SIZE]
                    current.update(
                        (header.uid, header)
                        for header in fetch_mail_headers_by_uids(mailbox, batch, state.label)
                    )
                state.headers = current
                state.last_refresh = time.monotonic()
                return list(current.values())

            return self._run_with_reconnect(state, refresh)

    def _run_with_reconnect(
        self,
        state: _AccountMailboxState,
        operation: Callable[[imaplib.IMAP4_SSL], _T],
    ) -> _T:
        last_error: Exception | None = None
        for _ in range(2):
            try:
                mailbox = self._ensure_mailbox(state)
                return operation(mailbox)
            except (imaplib.IMAP4.error, MailReceiveError, OSError, EOFError) as exc:
                last_error = exc
                self._discard_mailbox(state)
        raise AdminMailboxError(f"读取 {state.label} 失败：{last_error}")

    def _ensure_mailbox(self, state: _AccountMailboxState) -> imaplib.IMAP4_SSL:
        if state.mailbox is not None:
            try:
                status, _ = state.mailbox.noop()
                if status == "OK":
                    return state.mailbox
            except (imaplib.IMAP4.error, OSError, EOFError):
                pass
            self._discard_mailbox(state)
        state.mailbox = open_icloud_inbox(state.account, state.password)
        return state.mailbox

    def _discard_mailbox(self, state: _AccountMailboxState) -> None:
        mailbox = state.mailbox
        state.mailbox = None
        if mailbox is None:
            return
        try:
            close_icloud_mailbox(mailbox)
        except OSError:
            pass


def _matches_query(message: MailHeaderPreview, query: str) -> bool:
    haystack = "\n".join(
        (message.account, message.subject, message.sender, message.recipients)
    ).casefold()
    return query in haystack
