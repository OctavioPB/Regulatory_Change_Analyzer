"""The radar's daily run (ADR-004, ADR-005, ADR-010): ``python -m src.radar.run``.

1. Connect (retrying while a sleeping Neon database wakes up) and open a ``radar_runs`` row.
2. Read the four sources over the last ``RADAR_WINDOW_DAYS`` days. Each reports ok / empty /
   blocked / failed; known items are skipped, so overlapping windows are idempotent.
3. Summarise each new item with the bounded agent behind the gate, within the request budget.
   Without a model (no key, budget spent, 429, gate failed twice) the item is published as a
   fallback entry: track A with the code-written diff, track B with title, issuer, date and link,
   marked "not summarised" and retried by later runs while it is inside the window.
4. Close the run (ok / degraded / failed), render the static site, ping the dead-man's switch and
   open or update a GitHub issue when needed.

Exit code: 0 when every source answered; 1 when a source was blocked or failed or the run failed
(the site is still published with what there is); 2 on a configuration or connection error.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.models.document import RegulatoryDocument
from src.models.radar import RadarEntry, RadarRun
from src.radar import agent, alerts, sources
from src.radar.items import BLOCKED, FAILED, Change, RadarItem, SourceOutcome, slugify

logger = logging.getLogger("radar")

SOURCE_NAMES = ("dof", "fr", "ecfr", "mx_laws")
MAX_ATTEMPTS = 3            # model attempts per fallback entry across runs, then it stays as is
CONNECT_RETRIES = 6


def today_mx() -> date:
    """The DOF's calendar day (Mexico City has no daylight saving time since 2022: UTC-6)."""
    return (datetime.now(timezone.utc) - timedelta(hours=6)).date()


async def connect(session_factory, retries: int = CONNECT_RETRIES) -> AsyncSession:
    """Open a session, retrying while a scaled-to-zero database wakes up (ADR-006)."""
    delay = 2.0
    for attempt in range(1, retries + 1):
        db = session_factory()
        try:
            await db.execute(text("SELECT 1"))
            return db
        except Exception as exc:
            await db.close()
            if attempt == retries:
                raise
            logger.warning("Database not ready (%s), retry %d/%d in %.0fs", type(exc).__name__,
                           attempt, retries, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30.0)
    raise RuntimeError("unreachable")


# ── entries ───────────────────────────────────────────────────────────────────

def readable(track: str, text: str | None, changes) -> bool:
    """Whether the model has anything to read: track B needs the text, track A the code diff.
    A title alone (robots.txt, unreadable note) is never sent to the model."""
    return bool((text or "").strip()) if track == "B" else bool(changes)


async def retry_items(db: AsyncSession, since: date) -> list[RadarItem]:
    """Fallback entries still inside the window: the model gets another chance (ADR-007)."""
    rows = await db.execute(
        select(RadarEntry)
        .where(RadarEntry.summarised.is_(False), RadarEntry.status == "published",
               RadarEntry.published_on >= since, RadarEntry.attempts < MAX_ATTEMPTS)
        .order_by(RadarEntry.published_on.desc()))
    items: list[RadarItem] = []
    for e in rows.scalars():
        body = ""
        if e.track == "B" and e.document_id:
            doc = await db.get(RegulatoryDocument, e.document_id)
            body = (doc.raw_text or "") if doc else ""
        if not readable(e.track, body, e.changes):
            continue  # nothing to read (robots.txt): it stays a title-and-link entry
        items.append(RadarItem(
            external_id=e.external_id, track=e.track, country=e.country, issuer=e.issuer, title=e.title,
            url=e.official_url, published_on=e.published_on, text=body,
            changes=[Change(**c) for c in (e.changes or [])], document_id=e.document_id,
        ))
    return items


async def save_entry(db: AsyncSession, run: RadarRun, item: RadarItem, outcome: agent.AgentOutcome | None,
                     *, model: str | None) -> RadarEntry:
    entry = (await db.execute(select(RadarEntry).where(RadarEntry.external_id == item.external_id))
             ).scalar_one_or_none()
    if entry is None:
        entry = RadarEntry(
            external_id=item.external_id, slug=slugify(item.external_id), run_id=run.id,
            document_id=item.document_id, track=item.track, country=item.country, issuer=item.issuer[:120],
            title=item.title[:1000], official_url=item.url, published_on=item.published_on,
            changes=[asdict(c) for c in item.changes], summarised=False, status="published",
            affected=[], quotes=[], steps=[], gate_failures=[], attempts=0,
        )
        db.add(entry)
    if outcome is not None:
        entry.attempts = (entry.attempts or 0) + 1
        entry.steps = [*(entry.steps or []), *outcome.steps][-40:]
        entry.gate_failures = [*(entry.gate_failures or []), *outcome.gate_failures][-10:]
        if outcome.output is not None:
            o = outcome.output
            entry.relevance, entry.reason, entry.affected = o.relevance, o.reason, list(o.affected)
            entry.summary_es, entry.summary_en = o.summary_es or None, o.summary_en or None
            entry.quotes = [q.model_dump() for q in o.quotes]
            entry.summarised = True
            entry.model, entry.prompt_version = model, settings.radar_prompt_version
    await db.flush()
    return entry


# ── run ───────────────────────────────────────────────────────────────────────

def run_status(outcomes: list[SourceOutcome], *, fallbacks: int, published_ok: bool) -> str:
    if not published_ok or (outcomes and all(o.status in (BLOCKED, FAILED) for o in outcomes)):
        return "failed"
    if any(o.status in (BLOCKED, FAILED) for o in outcomes) or fallbacks:
        return "degraded"
    return "ok"


async def previous_runs(db: AsyncSession, current_id, limit: int = 1) -> list[RadarRun]:
    rows = await db.execute(select(RadarRun).where(RadarRun.id != current_id, RadarRun.status != "running")
                            .order_by(RadarRun.started_at.desc()).limit(limit))
    return list(rows.scalars())


async def execute(db: AsyncSession, *, names: tuple[str, ...] = SOURCE_NAMES, use_llm: bool = True,
                  render: bool = True, since: date | None = None, readers: dict | None = None) -> RadarRun:
    """One full run against ``db``. ``readers`` replaces source readers (tests)."""
    until = today_mx()
    since = since or until - timedelta(days=settings.radar_window_days)
    llm = use_llm and settings.llm_enabled
    model = settings.llm_model if llm else None
    run = RadarRun(status="running", commit=os.environ.get("GITHUB_SHA", "")[:64] or None, sources={},
                   counts={}, model=model, prompt_version=settings.radar_prompt_version if llm else None,
                   errors=[])
    db.add(run)
    await db.commit()
    logger.info("Radar run %s: %s → %s, sources=%s, llm=%s", run.id, since, until, ",".join(names), llm)

    default_readers = {
        "dof": lambda: sources.read_dof(db, since, until),
        "fr": lambda: sources.read_fr(db, since),
        "ecfr": lambda: sources.read_ecfr(db, since),
        "mx_laws": lambda: sources.read_mx_laws(db),
    }
    readers = {**default_readers, **(readers or {})}
    outcomes: list[SourceOutcome] = []
    errors: list[str] = []
    for name in names:
        try:
            outcome = await readers[name]()
        except Exception as exc:  # a reader bug is still a source failure, never a quiet day
            logger.error("Source %s raised: %s", name, sources.safe_error(exc))
            outcome = SourceOutcome(name, FAILED, detail=sources.safe_error(exc))
        if outcome.status in (BLOCKED, FAILED):
            await db.rollback()          # drop whatever the failed source had half-written
            await db.refresh(run)        # rollback expires the run row; async cannot lazy-load it
            errors.append(f"{name}: {outcome.status}: {outcome.detail}"[:500])
        outcomes.append(outcome)
        run.sources = {o.name: o.as_dict() for o in outcomes}
        run.errors = list(errors)
        await db.commit()
        logger.info("Source %s: %s (seen=%d candidates=%d new=%d) %s", name, outcome.status, outcome.seen,
                    outcome.candidates, len(outcome.items), outcome.detail[:200])

    new_items = [i for o in outcomes for i in o.items]
    fresh = {i.external_id for i in new_items}
    retries = [i for i in await retry_items(db, since) if i.external_id not in fresh] if llm else []
    counts = {"new": len(new_items), "retried": len(retries), "published": 0, "summarised": 0,
              "set_aside": 0, "fallbacks": 0, "gate_failed": 0, "gate_checks": {}}
    quota_hit = False
    for item in [*new_items, *retries]:
        outcome = None
        budget_left = settings.radar_max_model_requests - run.model_requests
        if (llm and not quota_hit and budget_left >= settings.radar_max_turns * 2
                and readable(item.track, item.text, item.changes)):
            try:
                outcome = await agent.summarise(db, item)
            except agent.ProviderUnavailable as exc:
                quota_hit = True
                kind = "quota" if isinstance(exc, agent.QuotaExhausted) else "unavailable"
                errors.append(f"model {kind}: {exc}"[:500])
                run.errors = list(errors)
                logger.warning("Model %s: the rest of the run uses fallback entries", kind)
            if outcome is not None:
                run.model_requests += outcome.requests
                run.input_tokens += outcome.input_tokens
                run.output_tokens += outcome.output_tokens
                if outcome.error:
                    errors.append(f"{item.external_id}: {outcome.error}"[:500])
                    run.errors = list(errors)
                for attempt in outcome.gate_failures:
                    for f in attempt["failures"]:
                        counts["gate_checks"][f["check"]] = counts["gate_checks"].get(f["check"], 0) + 1
                if outcome.output is None and outcome.gate_failures:
                    counts["gate_failed"] += 1
        entry = await save_entry(db, run, item, outcome, model=model)
        await db.commit()
        if item.external_id in fresh:
            counts["published"] += 1
        if entry.summarised and outcome is not None and outcome.output is not None:
            counts["summarised"] += 1
            if entry.relevance == "not_relevant":
                counts["set_aside"] += 1
        elif not entry.summarised and item.external_id in fresh:
            counts["fallbacks"] += 1

    # A fallback is only a degradation when a model was meant to write the entry
    fallbacks = counts["fallbacks"] if llm else 0
    published_ok = True
    run.counts = counts
    if render:
        from src.radar import site
        try:
            await site.render(db, settings.radar_site_dir, current_run=run, outcomes=outcomes)
        except Exception as exc:
            logger.exception("Site render failed")
            errors.append(f"site: {type(exc).__name__}: {exc}"[:500])
            run.errors = list(errors)
            published_ok = False
    run.status = run_status(outcomes, fallbacks=fallbacks, published_ok=published_ok)
    run.finished_at = datetime.now(timezone.utc)
    await db.commit()
    if render and published_ok:
        # Re-render so the status page shows this run as finished
        from src.radar import site
        await site.render(db, settings.radar_site_dir, current_run=run, outcomes=outcomes)
    logger.info("Radar run %s finished: %s %s", run.id, run.status, counts)
    return run


async def notify(db: AsyncSession, run: RadarRun) -> None:
    await alerts.heartbeat(settings.radar_heartbeat_url, failed=run.status == "failed")
    problems: list[tuple[str, str]] = []
    if run.status == "failed":
        problems.append(("Radar: run failed", "\n".join(run.errors) or "No detail recorded."))
    prev = await previous_runs(db, run.id)
    for name, info in (run.sources or {}).items():
        if info.get("status") not in (BLOCKED, FAILED):
            continue
        before = (prev[0].sources or {}).get(name, {}) if prev else {}
        if before.get("status") in (BLOCKED, FAILED):
            problems.append((f"Radar: source {name} failing",
                             f"`{name}` reported **{info.get('status')}** in two runs in a row.\n\n"
                             f"Latest detail: {info.get('detail') or '(none)'}"))
    for title, body in problems:
        footer = f"\n\nRun `{run.id}` · {run.started_at:%Y-%m-%d %H:%M} UTC · commit {run.commit or '-'}"
        url = await alerts.open_or_update_issue(title, body + footer)
        logger.warning("%s%s", title, f" → {url}" if url else "")


def model_config_problem() -> str | None:
    """The model id is pinned by the owner (ADR-007); the app's Claude default is never sent to Gemini."""
    if settings.llm_provider == "gemini" and settings.gemini_api_key and \
            not settings.llm_model.startswith("gemini"):
        return f"LLM_MODEL is {settings.llm_model!r}, not a Gemini model id; set the RADAR_LLM_MODEL variable"
    return None


def exit_code(run: RadarRun) -> int:
    if run.status == "failed":
        return 1
    return 1 if any(s.get("status") in (BLOCKED, FAILED) for s in (run.sources or {}).values()) else 0


async def fail_run(reason: str) -> int:
    """A run that cannot start: log it, ping the heartbeat's /fail, open or update the issue. Exit 2."""
    logger.error("Radar run failed: %s", reason)
    await alerts.heartbeat(settings.radar_heartbeat_url, failed=True)
    await alerts.open_or_update_issue("Radar: run failed", reason)
    return 2


async def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m src.radar.run", description=__doc__.splitlines()[0])
    p.add_argument("--sources", default=",".join(SOURCE_NAMES),
                   help=f"comma-separated subset of {', '.join(SOURCE_NAMES)}")
    p.add_argument("--no-llm", action="store_true", help="publish fallback entries only")
    p.add_argument("--no-site", action="store_true", help="do not render the static site")
    p.add_argument("--since", type=date.fromisoformat, help="first day to read (default: the window)")
    p.add_argument("--render-only", action="store_true", help="render the site from the database and exit")
    p.add_argument("--init-db", action="store_true", help="create the tables (owner role only) and exit")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # httpx logs every URL at INFO, query string included (the GovInfo api_key): logs are public
    logging.getLogger("httpx").setLevel(logging.WARNING)

    names = tuple(n.strip() for n in args.sources.split(",") if n.strip())
    unknown = [n for n in names if n not in SOURCE_NAMES]
    if unknown:
        p.error(f"unknown source(s): {', '.join(unknown)}")
    if settings.llm_provider == "gemini" and not settings.radar_mode:
        logger.error("LLM_PROVIDER=gemini needs RADAR_MODE=true")
        return 2

    # Checked before importing src.database: an empty URL makes the engine raise at import, which would
    # end the run with a traceback, no heartbeat and no issue (an unset RADAR_DATABASE_URL secret)
    if not settings.database_url.strip():
        return await fail_run("DATABASE_URL is empty: set the RADAR_DATABASE_URL secret (docs/radar/README.md)")

    from src.database import AsyncSessionLocal, engine, init_db
    if args.init_db:
        await init_db()
        await engine.dispose()
        return 0
    try:
        db = await connect(AsyncSessionLocal)
    except Exception as exc:
        # The exception text could carry the host or user of the connection string: never log it
        return await fail_run(f"Cannot connect to the database: {type(exc).__name__}")
    try:
        if args.render_only:
            from src.radar import site
            await site.render(db, settings.radar_site_dir)
            return 0
        problem = model_config_problem()
        if problem:
            logger.error("%s: publishing fallback entries only", problem)
            await alerts.open_or_update_issue("Radar: configuration", problem)
        run = await execute(db, names=names, use_llm=not args.no_llm and not problem, render=not args.no_site,
                            since=args.since)
        await notify(db, run)
        return max(exit_code(run), 1 if problem else 0)
    finally:
        await db.close()
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
