"""Retract a published radar entry (ADR-008): ``python -m src.radar.retract --id DOF-123 --reason "…"``.

The entry stays visible, marked retracted with the reason and the date; nothing is deleted. Run by
the owner through the radar workflow's ``retract`` mode, which re-renders and redeploys the site.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.radar import RadarEntry

logger = logging.getLogger("radar")


async def retract(db: AsyncSession, external_id: str, reason: str) -> RadarEntry:
    reason = " ".join((reason or "").split())
    if len(reason) < 10:
        raise ValueError("the reason must say what was wrong (at least 10 characters)")
    entry = (await db.execute(select(RadarEntry).where(RadarEntry.external_id == external_id.strip()))
             ).scalar_one_or_none()
    if entry is None:
        raise LookupError(f"no radar entry {external_id!r}")
    entry.status = "retracted"
    entry.retract_reason = reason[:1000]
    entry.retracted_at = datetime.now(timezone.utc)
    await db.commit()
    return entry


async def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m src.radar.retract")
    p.add_argument("--id", required=True, help="external id, e.g. DOF-5808107")
    p.add_argument("--reason", required=True)
    p.add_argument("--no-site", action="store_true")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # httpx logs every URL at INFO, query string included (the GovInfo api_key): logs are public
    logging.getLogger("httpx").setLevel(logging.WARNING)

    from src.config import settings
    if not settings.database_url.strip():
        logger.error("DATABASE_URL is empty: set the RADAR_DATABASE_URL secret (docs/radar/README.md)")
        return 2
    from src.database import AsyncSessionLocal, engine
    from src.radar.run import connect
    db = await connect(AsyncSessionLocal)
    try:
        entry = await retract(db, args.id, args.reason)
        logger.info("Retracted %s: %s", entry.external_id, entry.retract_reason)
        if not args.no_site:
            from src.radar import site
            await site.render(db, settings.radar_site_dir)
        return 0
    except (LookupError, ValueError) as exc:
        logger.error("%s", exc)
        return 1
    finally:
        await db.close()
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
