"""DB access for named users. Keys are matched by digest only; the plain key is never stored."""
import uuid

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.keys import key_digest, new_key, visible_prefix
from src.models.user import User


async def any_exist(db: AsyncSession) -> bool:
    """True once any user was ever created (deactivated ones count: no silent return to dev mode)."""
    return bool((await db.execute(select(exists().where(User.id.isnot(None))))).scalar())


async def get_active_by_key(db: AsyncSession, key: str) -> User | None:
    stmt = select(User).where(User.key_digest == key_digest(key), User.is_active.is_(True))
    return (await db.execute(stmt)).scalar_one_or_none()


async def get(db: AsyncSession, user_id: uuid.UUID) -> User | None:
    return await db.get(User, user_id)


async def get_by_email(db: AsyncSession, email: str) -> User | None:
    stmt = select(User).where(func.lower(User.email) == email.strip().lower())
    return (await db.execute(stmt)).scalar_one_or_none()


async def list_all(db: AsyncSession) -> list[User]:
    return list((await db.execute(select(User).order_by(User.name))).scalars().all())


async def create(db: AsyncSession, *, name: str, email: str, role: str) -> tuple[User, str]:
    """Create a user and return it with its key. The key is not recoverable afterwards."""
    key = new_key()
    user = User(
        name=name.strip(), email=email.strip().lower(), role=role,
        key_digest=key_digest(key), key_prefix=visible_prefix(key), is_active=True,
    )
    db.add(user)
    await db.flush()
    return user, key


def rotate_key(user: User) -> str:
    """Replace the user's key; the old one stops working when the transaction commits."""
    key = new_key()
    user.key_digest = key_digest(key)
    user.key_prefix = visible_prefix(key)
    return key
