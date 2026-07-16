# -*- coding: utf-8 -*-
"""Web 收件服务配置。"""

from __future__ import annotations

import json
import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
MAIL_DATA_DIR = Path(os.getenv("MAIL_DATA_DIR", BASE_DIR / "data"))
HME_SESSION_DIR = Path(os.getenv("HME_SESSION_DIR", MAIL_DATA_DIR / "hme-sessions"))
# 0 表示缓存收件箱内的全部未删除邮件。
SCAN_LIMIT = 0
POLL_INTERVAL_SECONDS = 8
RECONNECT_INTERVAL_SECONDS = 10
REQUEST_REFRESH_TIMEOUT_SECONDS = 6
TRANSLATE_PROVIDER = os.getenv("TRANSLATE_PROVIDER", "google")
TRANSLATE_API_URL = os.getenv("TRANSLATE_API_URL", "")
TRANSLATE_API_KEY = os.getenv("TRANSLATE_API_KEY", "")
TRANSLATE_TARGET_LANGUAGE = os.getenv("TRANSLATE_TARGET_LANGUAGE", "zh-CN")
TRANSLATE_TIMEOUT_SECONDS = 20
MAIL_ADMIN_PASSWORD = os.getenv("MAIL_ADMIN_PASSWORD", "")
MAIL_KEY_ADMIN_PASSWORD = os.getenv("MAIL_KEY_ADMIN_PASSWORD", "")
ICLOUD_ACCOUNTS_FILE = Path(
    os.getenv("ICLOUD_ACCOUNTS_FILE", BASE_DIR / "accounts.json")
)


def load_icloud_accounts(config_path: Path) -> tuple[tuple[str, str, str], ...]:
    """从本地配置文件加载 iCloud 账号，文件不存在时返回空列表。"""
    if not config_path.exists():
        return ()

    try:
        payload = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"无法读取 iCloud 账号配置：{config_path}") from exc

    raw_accounts = payload.get("accounts") if isinstance(payload, dict) else None
    if not isinstance(raw_accounts, list):
        raise RuntimeError("iCloud 账号配置必须包含 accounts 数组。")

    accounts: list[tuple[str, str, str]] = []
    for index, item in enumerate(raw_accounts, start=1):
        if not isinstance(item, dict):
            raise RuntimeError(f"第 {index} 个 iCloud 账号配置格式错误。")

        values = (item.get("label"), item.get("email"), item.get("app_password"))
        if any(not isinstance(value, str) or not value.strip() for value in values):
            raise RuntimeError(
                f"第 {index} 个 iCloud 账号必须填写 label、email 和 app_password。"
            )
        accounts.append(tuple(value.strip() for value in values))

    return tuple(accounts)


BUILTIN_ACCOUNTS = load_icloud_accounts(ICLOUD_ACCOUNTS_FILE)
