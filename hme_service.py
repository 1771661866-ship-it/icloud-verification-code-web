# -*- coding: utf-8 -*-
"""双账户 iCloud 隐藏邮件地址管理。"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hme_client import HmeClient, HmeError, hme_config_from_data, load_hme_config
from hme_session_import import parse_import_text, save_imported_session


DEFAULT_ALIAS_LABEL = "验证码收件台"
MAX_LABEL_LENGTH = 128
MAX_NOTE_LENGTH = 500


@dataclass(frozen=True)
class HmeProfile:
    profile_id: str
    label: str
    account_email: str
    config_path: Path


class HmeManager:
    def __init__(self, accounts: tuple[tuple[str, str, str], ...], data_dir: Path) -> None:
        self._profiles = tuple(
            HmeProfile(
                profile_id=f"account-{index}",
                label=label,
                account_email=email,
                config_path=data_dir / f"account-{index}.json",
            )
            for index, (label, email, _password) in enumerate(accounts, start=1)
        )
        self._profiles_by_id = {profile.profile_id: profile for profile in self._profiles}
        self._locks = {profile.profile_id: threading.RLock() for profile in self._profiles}

    def statuses(self) -> list[dict[str, Any]]:
        return [self._status(profile) for profile in self._profiles]

    def import_session(self, profile_id: str, text: str) -> dict[str, Any]:
        profile = self._profile(profile_id)
        config_data = parse_import_text(text)
        config = hme_config_from_data(config_data)
        with self._locks[profile.profile_id]:
            # 先验证后替换，错误导入不会破坏当前可用会话。
            check = HmeClient(config).check()
            save_imported_session(config_data, profile.config_path)
        return {"profile": self._status(profile), "check": check}

    def check_session(self, profile_id: str) -> dict[str, Any]:
        profile = self._profile(profile_id)
        with self._locks[profile.profile_id]:
            return HmeClient(load_hme_config(profile.config_path)).check()

    def create_alias(self, profile_id: str, label: str, note: str = "") -> dict[str, Any]:
        profile = self._profile(profile_id)
        cleaned_label = label.strip() or DEFAULT_ALIAS_LABEL
        cleaned_note = note.strip()
        if len(cleaned_label) > MAX_LABEL_LENGTH:
            raise ValueError(f"创建标签不能超过 {MAX_LABEL_LENGTH} 个字符。")
        if len(cleaned_note) > MAX_NOTE_LENGTH:
            raise ValueError(f"备注不能超过 {MAX_NOTE_LENGTH} 个字符。")

        with self._locks[profile.profile_id]:
            alias = HmeClient(load_hme_config(profile.config_path)).create_alias(cleaned_label, cleaned_note)
        hme = str(alias.get("hme", "")).strip()
        if not hme or "@" not in hme:
            raise HmeError("iCloud 创建成功响应中没有隐私邮箱地址。")
        return alias

    def _status(self, profile: HmeProfile) -> dict[str, Any]:
        status: dict[str, Any] = {
            "id": profile.profile_id,
            "label": profile.label,
            "account": profile.account_email,
            "configured": profile.config_path.exists(),
        }
        if not profile.config_path.exists():
            return status
        try:
            config = load_hme_config(profile.config_path)
        except HmeError:
            status["validConfig"] = False
            return status
        status.update(
            {
                "validConfig": True,
                "host": config.host,
                "updatedAt": int(profile.config_path.stat().st_mtime),
            }
        )
        return status

    def _profile(self, profile_id: str) -> HmeProfile:
        normalized = profile_id.strip().lower()
        profile = self._profiles_by_id.get(normalized)
        if profile is None:
            raise ValueError("请选择有效的 iCloud 账号。")
        return profile
