import argparse
import asyncio

from app.core.db import get_sessionmaker
from app.services.auth import create_referral_code


async def _create_invite(args: argparse.Namespace) -> None:
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as db:
        row, raw_code = await create_referral_code(
            db,
            created_by_user_id=None,
            max_uses=args.max_uses,
            ttl_hours=args.ttl_hours,
            grants_role=args.role,
            note=args.note,
        )
    print(f"Referral code ({row.grants_role}, max_uses={row.max_uses}): {raw_code}")
    if row.expires_at is not None:
        print(f"Expires at: {row.expires_at.isoformat()}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="datamix-cli")
    sub = parser.add_subparsers(dest="command", required=True)

    invite = sub.add_parser("create-invite", help="Create a referral code")
    invite.add_argument("--role", choices=["member", "admin"], default="member")
    invite.add_argument("--max-uses", type=int, default=1)
    invite.add_argument("--ttl-hours", type=int, default=24)
    invite.add_argument("--note", type=str, default="CLI bootstrap invite")

    args = parser.parse_args()
    if args.command == "create-invite":
        asyncio.run(_create_invite(args))


if __name__ == "__main__":
    main()
