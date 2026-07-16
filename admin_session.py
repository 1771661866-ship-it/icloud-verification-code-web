# -*- coding: utf-8 -*-
"""管理员内存会话。"""

from __future__ import annotations

import secrets
import threading
from dataclasses import dataclass


ADMIN_ROLE_FULL = "full"
ADMIN_ROLE_KEY_MANAGER = "key_manager"
ADMIN_SESSION_ROLES = frozenset({ADMIN_ROLE_FULL, ADMIN_ROLE_KEY_MANAGER})


@dataclass(frozen=True)
class _AdminSession:
    role: str


class AdminSessionManager:
    def __init__(self, ttl_seconds: int | None = None) -> None:
        # 保留参数兼容旧调用；管理员会话不再按时间自动失效。
        del ttl_seconds
        self._lock = threading.RLock()
        self._sessions: dict[str, _AdminSession] = {}

    def create(self, role: str = ADMIN_ROLE_FULL) -> str:
        normalized_role = role.strip().lower()
        if normalized_role not in ADMIN_SESSION_ROLES:
            raise ValueError("管理员会话角色不正确。")
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._sessions[token] = _AdminSession(role=normalized_role)
        return token

    def verify(self, token: str) -> bool:
        return self.role(token) is not None

    def role(self, token: str) -> str | None:
        normalized = token.strip()
        if not normalized:
            return None
        with self._lock:
            session = self._sessions.get(normalized)
            return session.role if session else None

    def revoke(self, token: str) -> None:
        with self._lock:
            self._sessions.pop(token.strip(), None)
