# -*- coding: utf-8 -*-
"""隐私邮箱查询 Key 管理与校验。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import threading
from typing import Any

from server_config import BASE_DIR


DEFAULT_KEY_STORE = BASE_DIR / "mailbox_keys.json"
PBKDF2_ITERATIONS = 120_000
UNAMBIGUOUS_CHARACTERS = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
ACCESS_KEY_LENGTH = 10
KEY_HINT_LENGTH = 2
KEY_RECOVERY_SCHEME = "hmac-sha256-v1"
KEY_RECOVERY_CONTEXT = b"icloud-mailbox-key-recovery-v1"
CONTACT_ADMIN_MESSAGE = "查询 Key 错误，需要联系上家处理。"
MISSING_KEY_MESSAGE = "请输入邮箱=Key；Key 缺失或错误需要联系上家处理。"
_STORE_LOCK = threading.RLock()
_LOCAL_PART_PATTERN = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+")
_DOMAIN_LABEL_PATTERN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")


@dataclass(frozen=True)
class MailboxKeyResult:
    ok: bool
    message: str


@dataclass(frozen=True)
class AdminMailboxKeyInfo:
    mailbox: str
    key: str
    status: str
    key_hint: str
    enabled: bool


def normalize_mailbox(mailbox: str) -> str:
    return mailbox.strip().lower()


def is_valid_mailbox(mailbox: str) -> bool:
    normalized = normalize_mailbox(mailbox)
    if len(normalized) > 254 or normalized.count("@") != 1:
        return False
    local_part, domain = normalized.split("@", 1)
    if not 1 <= len(local_part) <= 64 or local_part.startswith(".") or local_part.endswith(".") or ".." in local_part:
        return False
    if not _LOCAL_PART_PATTERN.fullmatch(local_part):
        return False
    labels = domain.split(".")
    return len(labels) >= 2 and all(_DOMAIN_LABEL_PATTERN.fullmatch(label) for label in labels)


def parse_mailbox_and_key(mailbox_input: str, access_key_input: str = "") -> tuple[str, str]:
    mailbox = mailbox_input.strip()
    access_key = access_key_input.strip()
    if "=" in mailbox and not access_key:
        mailbox, access_key = (part.strip() for part in mailbox.split("=", 1))
    return mailbox, access_key


def generate_access_key() -> str:
    return "".join(secrets.choice(UNAMBIGUOUS_CHARACTERS) for _ in range(ACCESS_KEY_LENGTH))


def create_key_record(access_key: str | None = None) -> tuple[dict[str, Any], str]:
    key = access_key or generate_access_key()
    salt = secrets.token_hex(16)
    digest = _hash_key(key, salt)
    return (
        {
            "enabled": True,
            "hash": f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest}",
            "key_hint": key[-KEY_HINT_LENGTH:],
            "created_at": _now_iso(),
            "updated_at": _now_iso(),
        },
        key,
    )


def verify_mailbox_key(mailbox: str, access_key: str, store_path: Path = DEFAULT_KEY_STORE) -> MailboxKeyResult:
    normalized = normalize_mailbox(mailbox)
    key = access_key.strip()
    if not is_valid_mailbox(normalized):
        return MailboxKeyResult(False, "请输入完整的隐私邮箱地址。")
    if not key:
        return MailboxKeyResult(False, MISSING_KEY_MESSAGE)

    data = load_key_store(store_path)
    record = data.get("mailboxes", {}).get(normalized)
    if not record or not record.get("enabled", True):
        return MailboxKeyResult(False, CONTACT_ADMIN_MESSAGE)

    stored_hash = str(record.get("hash", ""))
    if not _verify_key_hash(key, stored_hash):
        return MailboxKeyResult(False, CONTACT_ADMIN_MESSAGE)
    return MailboxKeyResult(True, "校验通过。")


def load_key_store(store_path: Path = DEFAULT_KEY_STORE) -> dict[str, Any]:
    with _STORE_LOCK:
        if not store_path.exists():
            return {"version": 1, "mailboxes": {}}

        with store_path.open("r", encoding="utf-8") as file:
            data = json.load(file)
        if not isinstance(data, dict):
            raise ValueError("邮箱 Key 配置格式不正确。")
        data.setdefault("version", 1)
        data.setdefault("mailboxes", {})
        return data


def mailbox_key_exists(mailbox: str, store_path: Path = DEFAULT_KEY_STORE) -> bool:
    normalized = normalize_mailbox(mailbox)
    if not is_valid_mailbox(normalized):
        return False
    data = load_key_store(store_path)
    return normalized in data.get("mailboxes", {})


def list_configured_mailboxes(store_path: Path = DEFAULT_KEY_STORE) -> tuple[str, ...]:
    data = load_key_store(store_path)
    return tuple(sorted(str(mailbox) for mailbox in data.get("mailboxes", {})))


def get_admin_mailbox_key_info(
    mailbox: str,
    store_path: Path = DEFAULT_KEY_STORE,
) -> AdminMailboxKeyInfo:
    """返回管理员可查看的 Key；不会尝试篡改或重置旧 Key。"""

    normalized = normalize_mailbox(mailbox)
    if not is_valid_mailbox(normalized):
        return AdminMailboxKeyInfo(normalized, "", "unbound", "", False)

    data = load_key_store(store_path)
    record = data.get("mailboxes", {}).get(normalized)
    if not isinstance(record, dict):
        return AdminMailboxKeyInfo(normalized, "", "unbound", "", False)

    key = _recover_generated_key(record, store_path)
    if not key:
        key = _load_legacy_exported_key(normalized, store_path)
        if key and not _verify_key_hash(key, str(record.get("hash", ""))):
            key = ""

    return AdminMailboxKeyInfo(
        mailbox=normalized,
        key=key,
        status="available" if key else "hash_only",
        key_hint=str(record.get("key_hint", "")),
        enabled=bool(record.get("enabled", True)),
    )


def save_key_store(data: dict[str, Any], store_path: Path = DEFAULT_KEY_STORE) -> None:
    with _STORE_LOCK:
        store_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = store_path.with_suffix(store_path.suffix + ".tmp")
        with tmp_path.open("w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2, sort_keys=True)
            file.write("\n")
        tmp_path.replace(store_path)


def upsert_mailbox_key(mailbox: str, access_key: str | None = None, store_path: Path = DEFAULT_KEY_STORE) -> str:
    normalized = normalize_mailbox(mailbox)
    if not is_valid_mailbox(normalized):
        raise ValueError("请输入完整的隐私邮箱地址。")

    with _STORE_LOCK:
        data = load_key_store(store_path)
        record, key = (
            create_key_record(access_key)
            if access_key is not None
            else _create_recoverable_key_record(store_path)
        )
        data["mailboxes"][normalized] = record
        save_key_store(data, store_path)
        return key


def create_mailbox_key_if_missing(mailbox: str, store_path: Path = DEFAULT_KEY_STORE) -> str | None:
    """首次绑定邮箱；并发请求中只允许一个请求获得新 Key。"""

    normalized = normalize_mailbox(mailbox)
    if not is_valid_mailbox(normalized):
        raise ValueError("请输入完整的隐私邮箱地址。")

    with _STORE_LOCK:
        data = load_key_store(store_path)
        if normalized in data.get("mailboxes", {}):
            return None
        record, key = _create_recoverable_key_record(store_path)
        data["mailboxes"][normalized] = record
        save_key_store(data, store_path)
        return key


def set_mailbox_enabled(mailbox: str, enabled: bool, store_path: Path = DEFAULT_KEY_STORE) -> None:
    normalized = normalize_mailbox(mailbox)
    with _STORE_LOCK:
        data = load_key_store(store_path)
        record = data.get("mailboxes", {}).get(normalized)
        if not record:
            raise KeyError(f"未找到邮箱：{normalized}")
        record["enabled"] = enabled
        record["updated_at"] = _now_iso()
        save_key_store(data, store_path)


def remove_mailbox_key(mailbox: str, store_path: Path = DEFAULT_KEY_STORE) -> None:
    normalized = normalize_mailbox(mailbox)
    with _STORE_LOCK:
        data = load_key_store(store_path)
        if normalized not in data.get("mailboxes", {}):
            raise KeyError(f"未找到邮箱：{normalized}")
        del data["mailboxes"][normalized]
        save_key_store(data, store_path)


def _hash_key(access_key: str, salt_hex: str) -> str:
    salt = bytes.fromhex(salt_hex)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        access_key.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS,
    )
    return digest.hex()


def _verify_key_hash(access_key: str, stored_hash: str) -> bool:
    try:
        algorithm, iterations_text, salt, digest = stored_hash.split("$", 3)
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    try:
        iterations = int(iterations_text)
    except ValueError:
        return False
    if iterations != PBKDF2_ITERATIONS:
        return False

    expected = _hash_key(access_key, salt)
    return secrets.compare_digest(expected, digest)


def _create_recoverable_key_record(store_path: Path) -> tuple[dict[str, Any], str]:
    seed = secrets.token_hex(16)
    secret = _load_recovery_secret(store_path, create=True)
    if secret is None:  # pragma: no cover - create=True 时只会在磁盘异常时抛错
        raise RuntimeError("无法创建 Key 恢复密钥。")
    key = _derive_access_key(seed, secret)
    record, _ = create_key_record(key)
    record["key_scheme"] = KEY_RECOVERY_SCHEME
    record["key_seed"] = seed
    return record, key


def _recover_generated_key(record: dict[str, Any], store_path: Path) -> str:
    if record.get("key_scheme") != KEY_RECOVERY_SCHEME:
        return ""
    seed = str(record.get("key_seed", ""))
    secret = _load_recovery_secret(store_path, create=False)
    if not seed or secret is None:
        return ""
    try:
        key = _derive_access_key(seed, secret)
    except ValueError:
        return ""
    return key if _verify_key_hash(key, str(record.get("hash", ""))) else ""


def _derive_access_key(seed_hex: str, secret: bytes) -> str:
    seed = bytes.fromhex(seed_hex)
    output: list[str] = []
    counter = 0
    alphabet_size = len(UNAMBIGUOUS_CHARACTERS)
    acceptance_limit = 256 - (256 % alphabet_size)
    while len(output) < ACCESS_KEY_LENGTH:
        block = hmac.new(
            secret,
            KEY_RECOVERY_CONTEXT + seed + counter.to_bytes(4, "big"),
            hashlib.sha256,
        ).digest()
        output.extend(
            UNAMBIGUOUS_CHARACTERS[value % alphabet_size]
            for value in block
            if value < acceptance_limit
        )
        counter += 1
    return "".join(output[:ACCESS_KEY_LENGTH])


def _load_recovery_secret(store_path: Path, *, create: bool) -> bytes | None:
    secret_path = store_path.with_name(".mailbox_key_secret")
    with _STORE_LOCK:
        if secret_path.exists():
            raw = secret_path.read_text(encoding="ascii").strip()
            try:
                secret = bytes.fromhex(raw)
            except ValueError as exc:
                raise ValueError("Key 恢复密钥格式不正确。") from exc
            if len(secret) != 32:
                raise ValueError("Key 恢复密钥长度不正确。")
            return secret
        if not create:
            return None

        secret_path.parent.mkdir(parents=True, exist_ok=True)
        secret = secrets.token_bytes(32)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        try:
            descriptor = os.open(secret_path, flags, 0o600)
        except FileExistsError:
            return _load_recovery_secret(store_path, create=False)
        with os.fdopen(descriptor, "w", encoding="ascii") as file:
            file.write(secret.hex())
            file.write("\n")
        try:
            secret_path.chmod(0o600)
        except OSError:
            pass
        return secret


def _load_legacy_exported_key(mailbox: str, store_path: Path) -> str:
    export_path = store_path.with_name("mailbox_keys.generated.txt")
    if not export_path.exists():
        return ""

    current_mailbox = ""
    try:
        lines = export_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    for raw_line in lines:
        label, separator, value = raw_line.partition("：")
        if not separator:
            label, separator, value = raw_line.partition(":")
        if not separator:
            continue
        normalized_label = label.strip().lower()
        if normalized_label == "邮箱":
            current_mailbox = normalize_mailbox(value)
        elif normalized_label in {"查询 key", "key"} and current_mailbox == mailbox:
            return value.strip()
    return ""


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
