"""
Create a named user, or issue a new key for an existing one, from the command line.

Usage:
    python scripts/create_user.py --name "Ana Pérez" --email ana@example.com --role admin
    python scripts/create_user.py --email ana@example.com --rotate-key      # lost key / lockout

The personal API key is printed once; only its digest is stored. The first user must be an admin,
and creating it turns authentication on (requests without a key then get 401).
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from pydantic import ValidationError  # noqa: E402

from src.api.routers.users import UserCreate  # noqa: E402
from src.auth.roles import Role  # noqa: E402
from src.database import AsyncSessionLocal, init_db  # noqa: E402
from src.repositories import audit_repo, user_repo  # noqa: E402


async def main(args: argparse.Namespace) -> int:
    await init_db()
    async with AsyncSessionLocal() as db:
        if args.rotate_key:
            user = await user_repo.get_by_email(db, args.email)
            if user is None:
                print(f"No user with email {args.email}", file=sys.stderr)
                return 1
            key = user_repo.rotate_key(user)
            user.is_active = True
            await audit_repo.log(db, action="user_key_rotated", entity_type="User",
                                 entity_id=str(user.id), detail=user.email, actor="cli")
        else:
            try:
                body = UserCreate(name=args.name or "", email=args.email, role=Role(args.role))
            except (ValidationError, ValueError) as exc:
                print(f"Invalid input: {exc}", file=sys.stderr)
                return 1
            if not await user_repo.any_exist(db) and body.role != Role.admin:
                print("The first user must be an admin", file=sys.stderr)
                return 1
            if await user_repo.get_by_email(db, body.email) is not None:
                print(f"A user with email {body.email} already exists (use --rotate-key)", file=sys.stderr)
                return 1
            user, key = await user_repo.create(db, name=body.name, email=body.email, role=body.role.value)
            await audit_repo.log(db, action="user_created", entity_type="User", entity_id=str(user.id),
                                 detail=f"{user.email} role={user.role}", actor="cli")
        await db.commit()

    print(f"User:    {user.name} <{user.email}>  role={user.role}")
    print(f"API key: {key}")
    print("Store this key now: it is not shown again.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create a named user or rotate their API key")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", help="Full name (required when creating)")
    parser.add_argument("--role", choices=[r.value for r in Role], default=Role.viewer.value)
    parser.add_argument("--rotate-key", action="store_true",
                        help="Issue a new key for an existing user (and reactivate them)")
    args = parser.parse_args()
    if not args.rotate_key and not args.name:
        parser.error("--name is required when creating a user")
    sys.exit(asyncio.run(main(args)))
