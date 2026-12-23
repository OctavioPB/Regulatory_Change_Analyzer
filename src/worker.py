import asyncio
import logging

from celery import Celery
from celery.schedules import crontab

from src.config import settings

logger = logging.getLogger(__name__)

celery_app = Celery(
    "rca_worker",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    # prefork pool uses named Win32 semaphores that are denied across spawned
    # child processes on Windows — solo runs tasks in the main process instead
    worker_pool="solo",
    beat_schedule={
        "scrape-all-sources": {
            "task": "src.worker.scrape_all_sources",
            "schedule": settings.scrape_interval_hours * 3600,
        },
        # Mondays 12:00 UTC (06:00 in Mexico City): federal financial laws, Cámara de Diputados
        "watch-mx-federal-laws": {
            "task": "src.worker.watch_mx_federal_laws",
            "schedule": crontab(day_of_week="mon", hour=12, minute=0),
        },
        # Daily 13:00 UTC (07:00 in Mexico City): remediation actions due within 15 days or overdue (ADR-002)
        "flag-due-actions": {
            "task": "src.worker.flag_due_actions",
            "schedule": crontab(hour=13, minute=0),
        },
        # Daily 13:30 UTC: pull the status of Jira/Asana issues mirroring actions (display only)
        "sync-external-actions": {
            "task": "src.worker.sync_external_actions",
            "schedule": crontab(hour=13, minute=30),
        },
    },
)


@celery_app.task(name="src.worker.scrape_all_sources")
def scrape_all_sources() -> dict:
    """Celery task: fetch and persist latest documents from all configured sources."""
    from src.database import AsyncSessionLocal, init_db
    from src.services import ingestion_service

    async def _run() -> dict:
        await init_db()
        totals: dict[str, int] = {"fetched": 0, "new": 0, "skipped": 0, "failed": 0}

        for source in ingestion_service.SUPPORTED_SOURCES:
            async with AsyncSessionLocal() as db:
                result = await ingestion_service.run(source, db)
                await db.commit()

            totals["fetched"] += result.fetched
            totals["new"] += result.new
            totals["skipped"] += result.skipped
            totals["failed"] += result.failed

            logger.info(
                "[%s] new=%d skipped=%d failed=%d",
                result.source, result.new, result.skipped, result.failed,
            )

        return totals

    return asyncio.run(_run())


@celery_app.task(name="src.worker.watch_mx_federal_laws")
def watch_mx_federal_laws() -> dict:
    """Celery task (weekly): new versions of the federal financial laws → analysis → impact alerts."""
    from src.database import AsyncSessionLocal, init_db
    from src.services import impact_service, mx_law_watcher, nlp_service, obligation_service

    async def _run() -> dict:
        await init_db()
        async with AsyncSessionLocal() as db:
            result = await mx_law_watcher.run(db)
            await db.commit()
        summary = {"checked": result.checked, "baselines": result.baselines, "new_versions": result.new_versions,
                   "unchanged": result.unchanged, "pending": result.pending, "errors": len(result.errors),
                   "blocked": result.blocked}
        if result.new_versions:  # diff against the previous version, then map to contracts
            async with AsyncSessionLocal() as db:
                summary["analysis"] = await nlp_service.analyze_all_pending(db)
                summary["mapped_documents"] = await impact_service.map_all_pending(db)
                # ADR-003: supersede obligations of the changed articles, flag their controls
                summary["obligation_lineage"] = await obligation_service.apply_recent_versions(db)
                await db.commit()
        logger.info("Federal-law watch: %s", summary)
        return summary

    return asyncio.run(_run())


def _with_session(fn) -> dict:
    from src.database import AsyncSessionLocal, init_db

    async def _run() -> dict:
        await init_db()
        async with AsyncSessionLocal() as db:
            out = await fn(db)
            await db.commit()
        return out

    return asyncio.run(_run())


@celery_app.task(name="src.worker.flag_due_actions")
def flag_due_actions() -> dict:
    """Celery task (daily): flag actions due within 15 days and overdue ones, on the dashboard and audit log."""
    from src.services import remediation_service

    summary = _with_session(remediation_service.flag_due)
    logger.info("Due-action flags: %s", summary)
    return summary


@celery_app.task(name="src.worker.sync_external_actions")
def sync_external_actions() -> dict:
    """Celery task (daily): pull mirrored Jira/Asana issue status; the app's own status never changes."""
    from src.services import remediation_service

    summary = _with_session(remediation_service.sync_external)
    logger.info("External action sync: %s", summary)
    return summary
