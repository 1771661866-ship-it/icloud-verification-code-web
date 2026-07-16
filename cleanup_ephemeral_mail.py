# -*- coding: utf-8 -*-
"""定期清理两个 iCloud 收件箱中的临时代码与新登录通知。"""

from __future__ import annotations

import argparse
import imaplib
import json
import os
import re
import ssl
import sys
import unicodedata
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email import policy
from email.header import decode_header, make_header
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Iterator, Sequence

from mail_core import IMAP_HOST, IMAP_PORT
from server_config import BASE_DIR, BUILTIN_ACCOUNTS


SHANGHAI = timezone(timedelta(hours=8), name="Asia/Shanghai")
FETCH_BATCH_SIZE = 200
MUTATION_BATCH_SIZE = 100
LOCK_FILE = Path("/tmp/icloud-mail-cleanup.lock")

_TEMPORARY_CODE_PATTERNS = (
    re.compile(
        r"^(?:your\s+)?temporary\s+(?:chatgpt|openai)\s+"
        r"(?:verification|login|authentication)\s+code$",
        re.I,
    ),
    re.compile(
        r"^(?:chatgpt|openai)\s+temporary\s+"
        r"(?:verification|login|authentication)\s+code$",
        re.I,
    ),
    re.compile(
        r"^(?:你的)?\s*(?:临时|臨時)\s*(?:chatgpt|openai)\s*"
        r"(?:登录代码|登入代碼|验证码|驗證碼|认证码|認證碼)$",
        re.I,
    ),
    re.compile(
        r"^(?:你的)?\s*(?:chatgpt|openai)\s*(?:临时|臨時)\s*"
        r"(?:登录代码|登入代碼|验证码|驗證碼|认证码|認證碼)$",
        re.I,
    ),
    re.compile(
        r"^(?:chatgpt|openai)\s*(?:の|用の)?\s*一時(?:的な)?\s*"
        r"(?:認証|ログイン)コード$",
        re.I,
    ),
)
_XAI_CONFIRMATION_PATTERN = re.compile(
    r"^[a-z0-9]{2,}(?:-[a-z0-9]{2,})+\s+xai\s+confirmation\s+code$",
    re.I,
)
_NEW_LOGIN_PATTERN = re.compile(
    r"^new\s+(?:sign[ -]?in|login)\s+to\s+your\s+"
    r"(?:openai|chatgpt|xai)\s+account$",
    re.I,
)
_BRAND_PATTERN = re.compile(r"\b(?:openai|chatgpt|xai)\b", re.I)
_LOCALIZED_NEW_LOGIN_PATTERN = re.compile(
    r"(?:新(?:的)?登录|新登入|新しいログイン|新規ログイン)",
    re.I,
)


@dataclass(frozen=True)
class CleanupCandidate:
    uid: str
    subject: str
    category: str
    message_time: datetime
    date_source: str


@dataclass
class AccountScan:
    label: str
    account: str
    mailbox: imaplib.IMAP4_SSL
    trash_mailbox: str | None
    candidates: list[CleanupCandidate]
    recent_counts: Counter[str]
    unknown_date_counts: Counter[str]
    preexisting_deleted_uids: set[str]


def normalize_subject(subject: str) -> str:
    value = unicodedata.normalize("NFKC", subject).strip()
    return re.sub(r"\s+", " ", value)


def classify_ephemeral_subject(subject: str) -> str | None:
    """只识别明确允许清理的 OpenAI、ChatGPT、xAI 临时邮件。"""

    normalized = normalize_subject(subject)
    if any(pattern.fullmatch(normalized) for pattern in _TEMPORARY_CODE_PATTERNS):
        return "临时代码"
    if _XAI_CONFIRMATION_PATTERN.fullmatch(normalized):
        return "xAI 确认码"
    if _NEW_LOGIN_PATTERN.fullmatch(normalized):
        return "新登录通知"
    if _BRAND_PATTERN.search(normalized) and _LOCALIZED_NEW_LOGIN_PATTERN.search(normalized):
        return "新登录通知"
    return None


def decode_subject(raw_value: object) -> str:
    if raw_value is None:
        return ""
    try:
        return str(make_header(decode_header(str(raw_value)))).strip()
    except (LookupError, UnicodeError, ValueError):
        return str(raw_value).strip()


def parse_internal_date(metadata: bytes) -> datetime | None:
    match = re.search(rb'\bINTERNALDATE\s+"([^"]+)"', metadata, flags=re.I)
    if not match:
        return None
    try:
        value = match.group(1).decode("ascii")
        return datetime.strptime(value, "%d-%b-%Y %H:%M:%S %z")
    except (UnicodeDecodeError, ValueError):
        return None


def resolve_message_time(date_header: str, metadata: bytes) -> tuple[datetime | None, str]:
    if date_header:
        try:
            parsed = parsedate_to_datetime(date_header)
            if parsed is not None:
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=SHANGHAI)
                return parsed.astimezone(timezone.utc), "Date"
        except (TypeError, ValueError, OverflowError):
            pass

    internal_date = parse_internal_date(metadata)
    if internal_date is not None:
        return internal_date.astimezone(timezone.utc), "INTERNALDATE"
    return None, "unknown"


def supports_capability(mailbox: imaplib.IMAP4_SSL, name: str) -> bool:
    target = name.upper()
    for raw_value in mailbox.capabilities:
        value = raw_value.decode("ascii", errors="ignore") if isinstance(raw_value, bytes) else str(raw_value)
        if value.upper() == target:
            return True
    return False


def search_deleted_uids(mailbox: imaplib.IMAP4_SSL) -> set[str]:
    status, data = mailbox.uid("search", None, "DELETED")
    if status != "OK":
        raise RuntimeError("无法检查收件箱中的待删除标记。")
    return {
        item.decode("ascii")
        for item in (data[0].split() if data and data[0] else [])
        if item
    }


def find_trash_mailbox(mailbox: imaplib.IMAP4_SSL) -> str | None:
    status, rows = mailbox.list()
    if status != "OK" or not rows:
        return None
    for raw_row in rows:
        if not isinstance(raw_row, bytes) or b"\\Trash" not in raw_row:
            continue
        row = raw_row.decode("ascii", errors="replace")
        quoted = re.search(r'"((?:\\.|[^"])*)"\s*$', row)
        if quoted:
            return quoted.group(1).replace(r'\"', '"').replace(r"\\", "\\")
        return row.rsplit(" ", 1)[-1]
    return None


def quote_mailbox_name(mailbox_name: str) -> str:
    escaped = mailbox_name.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def open_account_mailbox(account: str, password: str, readonly: bool) -> imaplib.IMAP4_SSL:
    mailbox = imaplib.IMAP4_SSL(
        IMAP_HOST,
        IMAP_PORT,
        ssl_context=ssl.create_default_context(),
        timeout=30,
    )
    try:
        mailbox.login(account, password)
        status, _ = mailbox.select("INBOX", readonly=readonly)
        if status != "OK":
            raise RuntimeError("无法打开收件箱 INBOX。")
        return mailbox
    except Exception:
        try:
            mailbox.logout()
        except imaplib.IMAP4.error:
            pass
        raise


def close_mailbox(mailbox: imaplib.IMAP4_SSL) -> None:
    try:
        mailbox.unselect()
    except (AttributeError, imaplib.IMAP4.error):
        pass
    try:
        mailbox.logout()
    except imaplib.IMAP4.error:
        pass


def scan_account(
    label: str,
    account: str,
    password: str,
    cutoff: datetime,
    readonly: bool,
) -> AccountScan:
    mailbox = open_account_mailbox(account, password, readonly=readonly)
    try:
        status, data = mailbox.uid("search", None, "ALL")
        if status != "OK":
            raise RuntimeError(f"{label} 无法读取邮件 UID。")
        uids = [item.decode("ascii") for item in (data[0].split() if data and data[0] else [])]

        candidates: list[CleanupCandidate] = []
        recent_counts: Counter[str] = Counter()
        unknown_date_counts: Counter[str] = Counter()

        for batch in iter_batches(uids, FETCH_BATCH_SIZE):
            status, rows = mailbox.uid(
                "fetch",
                ",".join(batch),
                "(UID INTERNALDATE BODY.PEEK[HEADER.FIELDS (SUBJECT DATE)])",
            )
            if status != "OK":
                raise RuntimeError(f"{label} 读取邮件头失败。")

            for row in rows:
                if not isinstance(row, tuple) or len(row) < 2 or not isinstance(row[1], bytes):
                    continue
                metadata = row[0] if isinstance(row[0], bytes) else str(row[0]).encode("ascii", errors="ignore")
                uid_match = re.search(rb"\bUID\s+(\d+)\b", metadata, flags=re.I)
                if not uid_match:
                    continue
                message = BytesParser(policy=policy.default).parsebytes(row[1], headersonly=True)
                subject = decode_subject(message.get("Subject"))
                category = classify_ephemeral_subject(subject)
                if not category:
                    continue

                message_time, date_source = resolve_message_time(str(message.get("Date", "")), metadata)
                if message_time is None:
                    unknown_date_counts[category] += 1
                elif message_time >= cutoff:
                    recent_counts[category] += 1
                else:
                    candidates.append(
                        CleanupCandidate(
                            uid=uid_match.group(1).decode("ascii"),
                            subject=subject,
                            category=category,
                            message_time=message_time,
                            date_source=date_source,
                        )
                    )

        return AccountScan(
            label=label,
            account=account,
            mailbox=mailbox,
            trash_mailbox=find_trash_mailbox(mailbox),
            candidates=candidates,
            recent_counts=recent_counts,
            unknown_date_counts=unknown_date_counts,
            preexisting_deleted_uids=search_deleted_uids(mailbox),
        )
    except Exception:
        close_mailbox(mailbox)
        raise


def iter_batches(values: Sequence[str], size: int) -> Iterator[list[str]]:
    for offset in range(0, len(values), size):
        yield list(values[offset : offset + size])


def safe_delete_method(scan: AccountScan) -> str | None:
    if not scan.candidates:
        return "无需清理"
    if not scan.trash_mailbox:
        return None
    if supports_capability(scan.mailbox, "MOVE"):
        return "MOVE"
    if supports_capability(scan.mailbox, "UIDPLUS"):
        return "COPY+UID_EXPUNGE"
    if not scan.preexisting_deleted_uids:
        return "COPY+CHECKED_EXPUNGE"
    return None


def scan_report(scan: AccountScan) -> dict[str, object]:
    candidate_counts = Counter(item.category for item in scan.candidates)
    subject_counts = Counter(item.subject for item in scan.candidates)
    return {
        "account": scan.label,
        "candidate_count": len(scan.candidates),
        "candidate_categories": dict(sorted(candidate_counts.items())),
        "candidate_subjects": dict(subject_counts.most_common()),
        "recent_24h_preserved": dict(sorted(scan.recent_counts.items())),
        "unknown_date_preserved": dict(sorted(scan.unknown_date_counts.items())),
        "preexisting_deleted_count": len(scan.preexisting_deleted_uids),
        "trash_mailbox": scan.trash_mailbox,
        "safe_delete_method": safe_delete_method(scan),
    }


def _copy_to_trash(scan: AccountScan, uid_batches: list[list[str]]) -> None:
    if not scan.trash_mailbox:
        raise RuntimeError(f"{scan.label} 未找到废纸篓。")
    quoted_trash = quote_mailbox_name(scan.trash_mailbox)
    for batch in uid_batches:
        status, response = scan.mailbox.uid("COPY", ",".join(batch), quoted_trash)
        if status != "OK":
            raise RuntimeError(f"{scan.label} 复制到废纸篓失败：{response!r}")


def _set_deleted_flag(scan: AccountScan, uid_batches: list[list[str]], enabled: bool) -> None:
    operation = "+FLAGS.SILENT" if enabled else "-FLAGS.SILENT"
    for batch in uid_batches:
        status, response = scan.mailbox.uid("STORE", ",".join(batch), operation, r"(\Deleted)")
        if status != "OK":
            raise RuntimeError(f"{scan.label} 更新待删除标记失败：{response!r}")


def move_candidates_to_trash(scan: AccountScan) -> int:
    if not scan.candidates:
        return 0
    method = safe_delete_method(scan)
    if not method:
        raise RuntimeError(f"{scan.label} 不满足可恢复删除条件，已停止。")

    candidate_uids = [item.uid for item in scan.candidates]
    uid_batches = list(iter_batches(candidate_uids, MUTATION_BATCH_SIZE))

    if method == "MOVE":
        if not scan.trash_mailbox:
            raise RuntimeError(f"{scan.label} 未找到废纸篓。")
        quoted_trash = quote_mailbox_name(scan.trash_mailbox)
        for batch in uid_batches:
            status, response = scan.mailbox.uid("MOVE", ",".join(batch), quoted_trash)
            if status != "OK":
                raise RuntimeError(f"{scan.label} 移入废纸篓失败：{response!r}")
        return len(candidate_uids)

    if method == "COPY+UID_EXPUNGE":
        _copy_to_trash(scan, uid_batches)
        for batch in uid_batches:
            _set_deleted_flag(scan, [batch], enabled=True)
            status, response = scan.mailbox.uid("EXPUNGE", ",".join(batch))
            if status != "OK":
                _set_deleted_flag(scan, [batch], enabled=False)
                raise RuntimeError(f"{scan.label} 定向清除失败：{response!r}")
        return len(candidate_uids)

    if search_deleted_uids(scan.mailbox):
        raise RuntimeError(f"{scan.label} 出现其他待删除邮件，已在修改前停止。")
    _copy_to_trash(scan, uid_batches)
    if search_deleted_uids(scan.mailbox):
        raise RuntimeError(f"{scan.label} 复制期间出现其他待删除邮件，已停止。")

    _set_deleted_flag(scan, uid_batches, enabled=True)
    expected_uids = set(candidate_uids)
    if search_deleted_uids(scan.mailbox) != expected_uids:
        _set_deleted_flag(scan, uid_batches, enabled=False)
        raise RuntimeError(f"{scan.label} 待删除 UID 校验不一致，已撤销标记。")

    status, response = scan.mailbox.expunge()
    if status != "OK":
        _set_deleted_flag(scan, uid_batches, enabled=False)
        raise RuntimeError(f"{scan.label} 清除候选邮件失败：{response!r}")
    return len(candidate_uids)


def remaining_candidate_uids(scan: AccountScan) -> list[str]:
    candidate_uids = {item.uid for item in scan.candidates}
    if not candidate_uids:
        return []
    status, data = scan.mailbox.uid("search", None, "ALL")
    if status != "OK":
        raise RuntimeError(f"{scan.label} 无法执行删除后校验。")
    inbox_uids = {
        item.decode("ascii")
        for item in (data[0].split() if data and data[0] else [])
        if item
    }
    return sorted(candidate_uids & inbox_uids, key=int)


def write_audit(audit_dir: Path, payload: dict[str, object], audit_name: str) -> Path:
    audit_dir.mkdir(parents=True, exist_ok=True)
    target = audit_dir / audit_name
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, target)
    return target


@contextmanager
def single_instance_lock() -> Iterator[None]:
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    lock_handle = LOCK_FILE.open("a+", encoding="utf-8")
    try:
        try:
            import fcntl

            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except ImportError:
            pass
        except BlockingIOError as exc:
            raise RuntimeError("已有邮件清理任务正在运行。") from exc
        yield
    finally:
        lock_handle.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="清理临时代码和新登录通知，默认仅预演。")
    parser.add_argument("--apply", action="store_true", help="实际移动邮件到废纸篓")
    parser.add_argument("--keep-hours", type=int, default=24, help="保留最近多少小时，默认 24")
    parser.add_argument(
        "--audit-dir",
        type=Path,
        default=BASE_DIR / "cleanup-audits",
        help="实际清理时保存审计记录的目录",
    )
    return parser.parse_args()


def run(args: argparse.Namespace) -> dict[str, object]:
    if args.keep_hours < 1:
        raise ValueError("保留小时数必须大于 0。")

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=args.keep_hours)
    scans: list[AccountScan] = []
    audit_path: Path | None = None
    audit_name = f"cleanup-{now.astimezone(SHANGHAI):%Y%m%d-%H%M%S}.json"
    result: dict[str, object] = {
        "mode": "apply" if args.apply else "dry-run",
        "keep_hours": args.keep_hours,
        "cutoff_utc": cutoff.isoformat(),
        "status": "scanning",
    }

    try:
        for label, account, password in BUILTIN_ACCOUNTS:
            scans.append(scan_account(label, account, password, cutoff, readonly=not args.apply))

        result["accounts"] = [scan_report(scan) for scan in scans]
        result["status"] = "planned" if args.apply else "dry-run-complete"

        if not args.apply:
            return result

        unsafe_accounts = [scan.label for scan in scans if safe_delete_method(scan) is None]
        if unsafe_accounts:
            raise RuntimeError(f"以下账户不满足安全删除条件：{', '.join(unsafe_accounts)}")

        result["candidate_uids"] = {
            scan.label: [item.uid for item in scan.candidates] for scan in scans
        }
        audit_path = write_audit(args.audit_dir, result, audit_name)
        moved: dict[str, int] = {}
        remaining: dict[str, list[str]] = {}
        for scan in scans:
            moved[scan.label] = move_candidates_to_trash(scan)
            remaining[scan.label] = remaining_candidate_uids(scan)
            result["moved_to_trash"] = moved
            result["remaining_candidate_uids"] = remaining
            write_audit(args.audit_dir, result, audit_name)

        failed_verification = {
            label: uids for label, uids in remaining.items() if uids
        }
        if failed_verification:
            raise RuntimeError(f"删除后仍发现候选 UID：{failed_verification}")

        result["moved_to_trash"] = moved
        result["remaining_candidate_uids"] = remaining
        result["status"] = "completed"
        result["audit_file"] = str(audit_path)
        write_audit(args.audit_dir, result, audit_name)
        return result
    except Exception as exc:
        result["status"] = "failed"
        result["error"] = str(exc)
        if args.apply:
            try:
                audit_path = write_audit(args.audit_dir, result, audit_name)
                result["audit_file"] = str(audit_path)
            except OSError:
                pass
        raise
    finally:
        for scan in scans:
            close_mailbox(scan.mailbox)


def main() -> int:
    args = parse_args()
    try:
        with single_instance_lock():
            result = run(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(f"清理任务失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
