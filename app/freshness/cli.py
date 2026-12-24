"""CLI quản trị độ mới M5.

    python -m app.freshness pending add --so-hieu X --url <url> [--high-impact]
    python -m app.freshness pending list
    python -m app.freshness pending triage --id N
    python -m app.freshness pending approve --id N --reviewer NAME
    python -m app.freshness pending reject --id N
    python -m app.freshness touch-checked
"""

import argparse
import asyncio
import sys

from app.freshness.status import (
    add_pending,
    approve_pending,
    get_store,
    reject_pending,
    touch_checked,
    triage_pending,
)


def _store():
    return get_store()


def cmd_pending_add(args: argparse.Namespace) -> int:
    record = add_pending(args.so_hieu, args.url, args.high_impact, store=_store())
    print(f"Đã thêm pending id={record.id} so_hieu={record.so_hieu} status={record.status}")
    return 0


def cmd_pending_list(args: argparse.Namespace) -> int:
    for record in _store().list_pending():
        print(
            f"id={record.id} so_hieu={record.so_hieu} status={record.status} "
            f"high_impact={record.high_impact} detected_at={record.detected_at.isoformat()} "
            f"approvals={record.approvals}"
        )
    return 0


def cmd_pending_triage(args: argparse.Namespace) -> int:
    record = asyncio.run(triage_pending(args.id, store=_store()))
    print(f"pending id={record.id} status={record.status} proposal={record.proposal}")
    print("(Đề xuất của LLM chỉ ghi vào proposal_json, chưa áp dụng thay đổi nào.)")
    return 0


def cmd_pending_approve(args: argparse.Namespace) -> int:
    record = approve_pending(args.id, args.reviewer, store=_store())
    print(f"pending id={record.id} status={record.status} approvals={record.approvals}")
    if record.status == "approved":
        print(
            "Đã ghi changelog. Lưu ý: người duyệt PHẢI tự cập nhật rules/rules.json "
            "và nạp văn bản bằng M3 (python -m app.ingest run); hệ thống không tự sửa quy tắc."
        )
    elif record.high_impact:
        print("Văn bản high_impact cần reviewer khác thứ hai mới được approved.")
    return 0


def cmd_pending_reject(args: argparse.Namespace) -> int:
    record = reject_pending(args.id, store=_store())
    print(f"pending id={record.id} status={record.status}")
    return 0


def cmd_touch_checked(args: argparse.Namespace) -> int:
    at = touch_checked(store=_store())
    print(f"last_checked_at={at.isoformat()}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.freshness")
    sub = parser.add_subparsers(dest="command", required=True)

    pending = sub.add_parser("pending")
    pending_sub = pending.add_subparsers(dest="pending_command", required=True)

    add_p = pending_sub.add_parser("add")
    add_p.add_argument("--so-hieu", required=True)
    add_p.add_argument("--url", default=None)
    add_p.add_argument("--high-impact", action="store_true")
    add_p.set_defaults(func=cmd_pending_add)

    list_p = pending_sub.add_parser("list")
    list_p.set_defaults(func=cmd_pending_list)

    triage_p = pending_sub.add_parser("triage")
    triage_p.add_argument("--id", type=int, required=True)
    triage_p.set_defaults(func=cmd_pending_triage)

    approve_p = pending_sub.add_parser("approve")
    approve_p.add_argument("--id", type=int, required=True)
    approve_p.add_argument("--reviewer", required=True)
    approve_p.set_defaults(func=cmd_pending_approve)

    reject_p = pending_sub.add_parser("reject")
    reject_p.add_argument("--id", type=int, required=True)
    reject_p.set_defaults(func=cmd_pending_reject)

    touch_p = sub.add_parser("touch-checked")
    touch_p.set_defaults(func=cmd_touch_checked)
    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
        return args.func(args)
    except LookupError as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
