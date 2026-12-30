import logging
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from src.config import settings

logger = logging.getLogger(__name__)

# An unset secret in CI arrives as "". create_async_engine would raise at import, and every model imports
# this module, so no entry point could report it. Creating the engine does not connect: with this
# placeholder (RFC 2606 reserves .invalid) callers check settings.database_url and fail with a clear message.
_UNSET_URL = "postgresql+asyncpg://unset@database-url-unset.invalid/unset"
if not settings.database_url.strip():
    logger.warning("DATABASE_URL is empty: no database is reachable until it is set")

engine = create_async_engine(
    settings.database_url.strip() or _UNSET_URL,
    echo=settings.db_echo,
    pool_pre_ping=True,
)

AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency that yields a database session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def init_db() -> None:
    """Create all tables and enable the pgvector extension."""
    from sqlalchemy import text

    import src.models  # noqa: F401 — registers all ORM models with Base.metadata
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)
        from src.mapping.embedder import check_schema
        await check_schema(conn)
    logger.info("Database initialized")
