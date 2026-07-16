# -*- coding: utf-8 -*-
"""常驻在线的 iCloud 收件缓存。"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Iterable

from mail_core import (
    CachedMail,
    MailPreview,
    close_icloud_mailbox,
    fetch_cached_mail_by_uid,
    list_recent_uids,
    match_cached_mails,
    open_icloud_inbox,
)


@dataclass(frozen=True)
class AccountMonitorState:
    label: str
    ok: bool
    message: str
    cached_count: int
    last_refresh: float | None


class MailCacheMonitor:
    """每个账号保持一个后台 IMAP 连接，并把未删除邮件缓存到内存。"""

    def __init__(
        self,
        accounts: Iterable[tuple[str, str, str]],
        scan_limit: int,
        poll_seconds: int,
        reconnect_seconds: int,
    ) -> None:
        self._accounts = list(accounts)
        self._scan_limit = scan_limit
        self._poll_seconds = poll_seconds
        self._reconnect_seconds = reconnect_seconds
        self._lock = threading.RLock()
        self._condition = threading.Condition(self._lock)
        self._stop_event = threading.Event()
        self._threads: list[threading.Thread] = []
        self._refresh_events: dict[str, threading.Event] = {
            label: threading.Event()
            for label, _, _ in self._accounts
        }
        self._refresh_versions: dict[str, int] = {
            label: 0
            for label, _, _ in self._accounts
        }
        self._account_mails: dict[str, dict[str, CachedMail]] = {}
        self._states: dict[str, AccountMonitorState] = {
            label: AccountMonitorState(label, False, "等待启动", 0, None)
            for label, _, _ in self._accounts
        }

    def start(self) -> None:
        if self._threads:
            return
        self._stop_event.clear()
        for label, account, password in self._accounts:
            thread = threading.Thread(
                target=self._run_account,
                args=(label, account, password),
                name=f"mail-monitor-{label}",
                daemon=True,
            )
            thread.start()
            self._threads.append(thread)

    def stop(self) -> None:
        self._stop_event.set()
        for thread in self._threads:
            thread.join(timeout=5)
        self._threads.clear()

    def find(self, target_address: str, limit: int = 2) -> list[MailPreview]:
        with self._lock:
            cached_mails = [
                mail
                for account_mails in self._account_mails.values()
                for mail in account_mails.values()
            ]
        return match_cached_mails(cached_mails, target_address, limit=limit)

    def refresh_now(self, timeout_seconds: float) -> bool:
        """唤醒后台连接立即检查新邮件，并等待本轮刷新尽量完成。"""

        with self._condition:
            labels = [
                label
                for label in self._refresh_events
                if self._states.get(label) and self._states[label].ok
            ]
            versions = dict(self._refresh_versions)
            for label in labels:
                self._refresh_events[label].set()

            deadline = time.monotonic() + timeout_seconds
            while True:
                pending = [
                    label
                    for label in labels
                    if self._refresh_versions.get(label, 0) <= versions.get(label, 0)
                ]
                if not pending:
                    return True

                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._condition.wait(timeout=remaining)

    def status(self) -> dict[str, object]:
        with self._lock:
            states = list(self._states.values())
        return {
            "running": bool(self._threads),
            "has_cache": any(state.cached_count > 0 for state in states),
            "accounts": [
                {
                    "label": state.label,
                    "ok": state.ok,
                    "message": state.message,
                    "cached_count": state.cached_count,
                    "last_refresh": state.last_refresh,
                }
                for state in states
            ],
        }

    def _run_account(self, label: str, account: str, password: str) -> None:
        while not self._stop_event.is_set():
            try:
                self._monitor_account_session(label, account, password)
            except Exception as exc:
                self._set_state(label, False, f"连接异常，准备重连：{exc}")
                self._stop_event.wait(self._reconnect_seconds)

    def _monitor_account_session(self, label: str, account: str, password: str) -> None:
        mail = open_icloud_inbox(account, password)
        try:
            self._set_state(label, True, "已连接，正在刷新")
            while not self._stop_event.is_set():
                self._refresh_account(label, mail)
                if self._wait_for_next_refresh(label):
                    break
                status, _ = mail.noop()
                if status != "OK":
                    raise RuntimeError("IMAP NOOP 失败")
        finally:
            close_icloud_mailbox(mail)

    def _wait_for_next_refresh(self, label: str) -> bool:
        refresh_event = self._refresh_events[label]
        end_time = time.monotonic() + self._poll_seconds
        while not self._stop_event.is_set():
            remaining = end_time - time.monotonic()
            if remaining <= 0:
                return False
            if refresh_event.wait(timeout=min(remaining, 0.5)):
                refresh_event.clear()
                return False
        return True

    def _refresh_account(self, label: str, mail) -> None:
        uids = list_recent_uids(mail, self._scan_limit)
        with self._condition:
            current_mails = dict(self._account_mails.get(label, {}))

        refreshed: dict[str, CachedMail] = {
            uid: current_mails[uid]
            for uid in uids
            if uid in current_mails
        }
        for uid in uids:
            cached_mail = current_mails.get(uid)
            if cached_mail is None:
                cached_mail = fetch_cached_mail_by_uid(mail, uid, label)
                refreshed[uid] = cached_mail
                self._publish_partial_cache(label, refreshed)
                continue
            refreshed[uid] = cached_mail

        with self._condition:
            self._account_mails[label] = refreshed
            self._refresh_versions[label] = self._refresh_versions.get(label, 0) + 1
            self._states[label] = AccountMonitorState(label, True, "在线", len(refreshed), time.time())
            self._condition.notify_all()

    def _publish_partial_cache(self, label: str, refreshed: dict[str, CachedMail]) -> None:
        with self._condition:
            old_state = self._states.get(label)
            self._account_mails[label] = dict(refreshed)
            self._states[label] = AccountMonitorState(
                label,
                True,
                "正在同步全部邮件",
                len(refreshed),
                old_state.last_refresh if old_state else None,
            )
            self._condition.notify_all()

    def _set_state(
        self,
        label: str,
        ok: bool,
        message: str,
        cached_count: int | None = None,
        last_refresh: float | None = None,
    ) -> None:
        with self._lock:
            old_state = self._states.get(label)
            if cached_count is None:
                cached_count = old_state.cached_count if old_state else 0
            if last_refresh is None:
                last_refresh = old_state.last_refresh if old_state else None
            self._states[label] = AccountMonitorState(label, ok, message, cached_count, last_refresh)
