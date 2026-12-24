"""CLI tạo đối tác M6.

    python -m app.partners create --name "Ngân hàng X" --origin https://app.example.com
        [--color "#0055aa"] [--logo-url https://.../logo.png] [--rate-limit 120]

Khoá API chỉ in đúng một lần ở lệnh này (chỉ lưu bản băm trong kho).
"""

import argparse

from app.partners.store import create_partner, get_partner_store


def cmd_create(args: argparse.Namespace) -> int:
    record, raw_key = create_partner(
        get_partner_store(),
        name=args.name,
        allowed_origins=args.origin or [],
        color=args.color,
        logo_url=args.logo_url,
        rate_limit_per_min=args.rate_limit,
    )
    print(f"partner_id={record.id}")
    print(f"api_key={raw_key}")
    print("Lưu ý: khoá trên chỉ hiển thị một lần này. Hãy lưu vào nơi bí mật phía đối tác.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.partners")
    sub = parser.add_subparsers(dest="command", required=True)
    create_p = sub.add_parser("create")
    create_p.add_argument("--name", required=True)
    create_p.add_argument("--origin", action="append", default=[])
    create_p.add_argument("--color", default=None)
    create_p.add_argument("--logo-url", default=None)
    create_p.add_argument("--rate-limit", type=int, default=60)
    create_p.set_defaults(func=cmd_create)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
