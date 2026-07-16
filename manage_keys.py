# -*- coding: utf-8 -*-
"""管理员用：管理隐私邮箱查询 Key。"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from mailbox_auth import (
    DEFAULT_KEY_STORE,
    load_key_store,
    remove_mailbox_key,
    set_mailbox_enabled,
    upsert_mailbox_key,
    verify_mailbox_key,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="管理隐私邮箱查询 Key")
    parser.add_argument("--store", default=str(DEFAULT_KEY_STORE), help="Key 配置文件路径")
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_parser = subparsers.add_parser("add", help="新增邮箱并生成 Key")
    add_parser.add_argument("mailbox")
    add_parser.add_argument("--key", help="手动指定 Key；不填则自动生成")

    reset_parser = subparsers.add_parser("reset", help="重置邮箱 Key")
    reset_parser.add_argument("mailbox")
    reset_parser.add_argument("--key", help="手动指定新 Key；不填则自动生成")

    verify_parser = subparsers.add_parser("verify", help="校验某个邮箱和 Key 是否匹配")
    verify_parser.add_argument("mailbox")
    verify_parser.add_argument("key")

    enable_parser = subparsers.add_parser("enable", help="启用邮箱 Key")
    enable_parser.add_argument("mailbox")

    disable_parser = subparsers.add_parser("disable", help="禁用邮箱 Key")
    disable_parser.add_argument("mailbox")

    remove_parser = subparsers.add_parser("remove", help="删除邮箱 Key")
    remove_parser.add_argument("mailbox")

    subparsers.add_parser("list", help="列出已配置邮箱")

    args = parser.parse_args()
    store_path = Path(args.store)

    try:
        if args.command in {"add", "reset"}:
            key = upsert_mailbox_key(args.mailbox, args.key, store_path)
            print("邮箱：", args.mailbox)
            print("查询 Key：", key)
            print("注意：明文 Key 只在这里显示一次，请妥善保存。")
            return 0

        if args.command == "verify":
            result = verify_mailbox_key(args.mailbox, args.key, store_path)
            print(result.message)
            return 0 if result.ok else 1

        if args.command == "enable":
            set_mailbox_enabled(args.mailbox, True, store_path)
            print("已启用：", args.mailbox)
            return 0

        if args.command == "disable":
            set_mailbox_enabled(args.mailbox, False, store_path)
            print("已禁用：", args.mailbox)
            return 0

        if args.command == "remove":
            remove_mailbox_key(args.mailbox, store_path)
            print("已删除：", args.mailbox)
            return 0

        if args.command == "list":
            _print_list(store_path)
            return 0
    except Exception as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    parser.print_help()
    return 1


def _print_list(store_path: Path) -> None:
    data = load_key_store(store_path)
    mailboxes = data.get("mailboxes", {})
    if not mailboxes:
        print("暂无已配置邮箱。")
        return

    for mailbox, record in sorted(mailboxes.items()):
        status = "启用" if record.get("enabled", True) else "禁用"
        key_hint = record.get("key_hint", "未知")
        created_at = record.get("created_at", "未知")
        updated_at = record.get("updated_at", "未知")
        print(f"{mailbox}")
        print(f"  状态：{status}")
        print(f"  Key 尾号：...{key_hint}")
        print(f"  创建时间：{created_at}")
        print(f"  更新时间：{updated_at}")


if __name__ == "__main__":
    raise SystemExit(main())
