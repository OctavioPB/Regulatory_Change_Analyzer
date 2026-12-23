"""The radar's four sources (ADR-004). Each returns a :class:`SourceOutcome` with an explicit status.

Track A, version diff (code says what changed):
    * ``mx_laws``  the 21 federal financial laws (Cámara de Diputados), via ``mx_law_watcher``;
    * ``ecfr``     SEC sections of 17 CFR (parts 200–399), from the eCFR versioner.
Track B, new publication (code says only that it was published):
    * ``dof``      DOF notes from financial issuers whose title names a rule (SIDOF);
    * ``fr``       SEC rules and proposed rules in the Federal Register.

Only items whose external id is not yet a radar entry are returned; the runner retries entries that
were published without a summary. A source never reports a failure as a quiet day.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from datetime import date, datetime, timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.ingestion import dof_sidof
from src.ingestion.base import RawDocument
from src.ingestion.ecfr import EcfrClient, SectionText
from src.ingestion.federal_register import FederalRegisterClient, FrBlocked, FrDocument
from src.models.document import RegulatoryDocument
from src.models.radar import RadarEntry
from src.nlp.pipeline import analyze
from src.radar.items import BLOCKED, EMPTY, FAILED, OK, Change, RadarItem, SourceOutcome
from src.repositories import document_repo
from src.services import mx_law_watcher

logger = logging.getLogger(__name__)

MAX_TEXT_CHARS = 120_000     # stored per publication; the agent reads it in tagged chunks
MAX_CHANGES = 40             # per track A item; the rest is counted, not listed
MAX_CHANGE_CHARS = 1_500
SEC_PARTS = range(200, 400)  # 17 CFR parts 200–399 are the SEC's (1–199 are the CFTC's)


async def known_ids(db: AsyncSession, ids: list[str]) -> set[str]:
    if not ids:
        return set()
    rows = await db.execute(select(RadarEntry.external_id).where(RadarEntry.external_id.in_(ids)))
    return set(rows.scalars())


async def _store(db: AsyncSession, *, external_id: str, source: str, title: str, url: str,
                 published: date, text: str, data: bytes | None = None) -> RegulatoryDocument:
    """Keep the URL, the digest and the text, never the file (ADR-006)."""
    doc = await document_repo.get_by_external_id(db, external_id)
    if doc is not None:
        return doc
    doc = await document_repo.create_from_raw(db, RawDocument(
        external_id=external_id, source=source, title=title[:500], url=url,
        publication_date=datetime(published.year, published.month, published.day, tzinfo=timezone.utc),
        raw_text=text[:MAX_TEXT_CHARS],
    ), raw_text=text[:MAX_TEXT_CHARS])
    doc.content_sha256 = hashlib.sha256(data if data is not None else text.encode("utf-8")).hexdigest()
    await db.flush()
    return doc


def safe_error(exc: BaseException) -> str:
    """Error text for public logs and pages: query strings (API keys) removed."""
    return re.sub(r"\?[^\s'\"]*", "?…", f"{type(exc).__name__}: {exc}")[:500]


def _clip(text: str | None) -> str:
    text = (text or "").strip()
    return text if len(text) <= MAX_CHANGE_CHARS else text[:MAX_CHANGE_CHARS] + " […]"


# ── DOF (track B) ──────────────────────────────────────────────────────────────

async def read_dof(db: AsyncSession, since: date, until: date, *, client: dof_sidof.SidofClient | None = None
                   ) -> SourceOutcome:
    out = SourceOutcome("dof")
    started = time.monotonic()
    sidof = client or dof_sidof.SidofClient(pause_s=_pause())
    try:
        notes: list[dof_sidof.DofNote] = []
        day = since
        while day <= until:
            notes += await sidof.notes_for_day(day)
            day += timedelta(days=1)
        out.seen = len(notes)
        candidates = [n for n in notes if dof_sidof.is_candidate(n)]
        out.candidates = len(candidates)
        known = await known_ids(db, [n.external_id for n in candidates])
        skipped: list[str] = []
        for note in candidates:
            if note.external_id in known:
                continue
            try:
                text = await sidof.note_text(note.cod)
            except PermissionError:
                text = ""   # robots.txt: published with title and link only, never summarised
                skipped.append(str(note.cod))
            issuer = dof_sidof.issuer_from_text(text, note.org_two) if text else \
                dof_sidof.issuer_from_text("", note.org_two)
            doc = await _store(db, external_id=note.external_id, source="DOF", title=note.title,
                               url=note.url, published=note.day, text=text) if text else None
            out.items.append(RadarItem(
                external_id=note.external_id, track="B", country="MX", issuer=issuer, title=note.title,
                url=note.url, published_on=note.day, text=text, document_id=doc.id if doc else None,
            ))
        out.status = OK if notes else EMPTY
        if skipped:
            out.detail = f"robots.txt disallows {len(skipped)} note(s): {', '.join(skipped[:10])}"
    except dof_sidof.SidofBlocked as exc:
        out.status, out.detail = BLOCKED, str(exc)
    except Exception as exc:  # layout change, timeout, bad JSON: loud, never "no news"
        logger.error("DOF source failed: %s", safe_error(exc))
        out.status, out.detail = FAILED, safe_error(exc)
    finally:
        if client is None:
            await sidof.close()
        out.seconds = time.monotonic() - started
    if out.status in (BLOCKED, FAILED):
        out.items = []
    return out


# ── Federal Register (track B) ─────────────────────────────────────────────────

def _fr_text(client: FederalRegisterClient, doc: FrDocument) -> str:
    header = f"{doc.type or 'Document'} — {doc.citation}. Published {doc.publication_date}." + (
        f" Effective {doc.effective_on}." if doc.effective_on else "")
    try:
        body = client.full_text(doc)
    except Exception as exc:  # GovInfo granules lag a day or two: the abstract stands in
        logger.info("FR full text unavailable for %s: %s", doc.document_number, safe_error(exc))
        body = doc.abstract
    return "\n".join(p for p in (header, doc.title, body) if p)


async def read_fr(db: AsyncSession, since: date, *, client: FederalRegisterClient | None = None) -> SourceOutcome:
    out = SourceOutcome("fr")
    started = time.monotonic()
    fr = client or FederalRegisterClient()
    try:
        docs = await asyncio.to_thread(fr.list_documents, since=since)
        out.seen = out.candidates = len(docs)
        known = await known_ids(db, [f"FR-{d.document_number}" for d in docs])
        for d in docs:
            ext = f"FR-{d.document_number}"
            if ext in known:
                continue
            text = await asyncio.to_thread(_fr_text, fr, d)
            published = date.fromisoformat(d.publication_date)
            doc = await _store(db, external_id=ext, source="SEC", title=d.title, url=d.html_url,
                               published=published, text=text)
            out.items.append(RadarItem(
                external_id=ext, track="B", country="US", issuer="SEC", title=d.title, url=d.html_url,
                published_on=published, text=text, document_id=doc.id,
            ))
        out.status = OK if docs else EMPTY
    except FrBlocked as exc:
        out.status, out.detail = BLOCKED, str(exc)
    except Exception as exc:
        logger.error("Federal Register source failed: %s", safe_error(exc))
        out.status, out.detail = FAILED, safe_error(exc)
    out.seconds = time.monotonic() - started
    if out.status in (BLOCKED, FAILED):
        out.items = []
    return out


# ── eCFR, SEC sections of 17 CFR (track A) ─────────────────────────────────────

def ecfr_changes(before: SectionText | None, after: SectionText | None) -> list[Change]:
    """Paragraph-level changes by official label, written by code."""
    b = before.by_path() if before else {}
    a = after.by_path() if after else {}
    changes: list[Change] = []
    for path, text in a.items():
        ref = path or "(intro)"
        if path not in b:
            changes.append(Change(ref, "new_requirement", "", _clip(text), f"Paragraph {ref} added."))
        elif " ".join(text.split()).lower() != " ".join(b[path].split()).lower():
            changes.append(Change(ref, "modification", _clip(b[path]), _clip(text), f"Paragraph {ref} amended."))
    for path, text in b.items():
        if path not in a:
            ref = path or "(intro)"
            changes.append(Change(ref, "deletion", _clip(text), "", f"Paragraph {ref} removed."))
    return changes


def _ecfr_item(client: EcfrClient, v) -> RadarItem | None:
    ident = v.identifier
    on = date.fromisoformat(v.date)
    before_day = on - timedelta(days=1)
    try:
        before = client.section(17, ident, before_day)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code != 404:
            raise
        before = None   # a new section
    after = None if v.removed else client.section(17, ident, on)
    changes = ecfr_changes(before, after)
    if not changes:
        return None
    heading = (after or before).heading if (after or before) else f"§ {ident}"
    url = f"https://www.ecfr.gov/on/{on.isoformat()}/title-17/section-{ident}"
    return RadarItem(
        external_id=f"CFR-{ident}-{on.isoformat()}", track="A", country="US", issuer="SEC",
        title=f"17 CFR {heading.lstrip('§ ').strip()}" if heading else f"17 CFR {ident}",
        url=url, published_on=date.fromisoformat(v.issue_date or v.date), changes=changes[:MAX_CHANGES],
    )


async def read_ecfr(db: AsyncSession, since: date, *, client: EcfrClient | None = None) -> SourceOutcome:
    out = SourceOutcome("ecfr")
    started = time.monotonic()
    ecfr = client or EcfrClient()
    try:
        versions = await asyncio.to_thread(ecfr.versions_since, 17, since)
        out.seen = len(versions)
        sec = [v for v in versions if v.substantive and v.identifier
               and v.identifier.split(".", 1)[0].isdigit() and int(v.identifier.split(".", 1)[0]) in SEC_PARTS]
        unique = list({(v.identifier, v.date): v for v in sec}.values())
        out.candidates = len(unique)
        known = await known_ids(db, [f"CFR-{v.identifier}-{v.date}" for v in unique])
        for v in unique:
            if f"CFR-{v.identifier}-{v.date}" in known:
                continue
            item = await asyncio.to_thread(_ecfr_item, ecfr, v)
            if item is not None:
                out.items.append(item)
        out.status = OK if versions else EMPTY
    except Exception as exc:
        logger.error("eCFR source failed: %s", safe_error(exc))
        status = getattr(getattr(exc, "response", None), "status_code", 0)
        out.status = BLOCKED if status in (401, 403, 429) else FAILED
        out.detail = safe_error(exc)
    out.seconds = time.monotonic() - started
    if out.status in (BLOCKED, FAILED):
        out.items = []
    return out


# ── Federal laws (track A) ─────────────────────────────────────────────────────

def law_changes(old_text: str, new_text: str) -> list[Change]:
    result = analyze(new_text, old_text)
    return [Change(c.section_ref, c.change_type.value, _clip(c.old_text), _clip(c.new_text), c.summary)
            for c in result.changes]


async def _previous_version(db: AsyncSession, doc: RegulatoryDocument) -> RegulatoryDocument | None:
    prefix = doc.external_id.rsplit("-", 1)[0]
    rows = await db.execute(
        select(RegulatoryDocument)
        .where(RegulatoryDocument.external_id.like(f"{prefix}-%"))
        .where(RegulatoryDocument.publication_date < doc.publication_date)
        .order_by(RegulatoryDocument.publication_date.desc()).limit(1))
    return rows.scalar_one_or_none()


async def read_mx_laws(db: AsyncSession, *, client: httpx.AsyncClient | None = None) -> SourceOutcome:
    out = SourceOutcome("mx_laws")
    started = time.monotonic()
    try:
        result = await mx_law_watcher.run(db, client=client, pause_s=_pause(), keep_files=False)
        out.seen = result.checked
        new_ids = [mx_law_watcher.external_id(o.slug, o.version) for o in result.outcomes
                   if o.action == "new_version" and o.version]
        out.candidates = len(new_ids)
        known = await known_ids(db, new_ids)
        for ext in new_ids:
            if ext in known:
                continue
            doc = await document_repo.get_by_external_id(db, ext)
            prev = await _previous_version(db, doc) if doc else None
            if doc is None or prev is None:
                continue
            changes = await asyncio.to_thread(law_changes, prev.raw_text or "", doc.raw_text or "")
            out.items.append(RadarItem(
                external_id=ext, track="A", country="MX", issuer="Congreso de la Unión", title=doc.title,
                url=doc.url or "", published_on=doc.publication_date.date(), changes=changes[:MAX_CHANGES],
                document_id=doc.id,
            ))
        if result.blocked:
            out.status, out.detail = BLOCKED, result.blocked
        elif result.errors and result.checked and len(result.errors) >= result.checked:
            out.status, out.detail = FAILED, "; ".join(result.errors)[:500]
        elif result.errors and not result.outcomes:
            out.status, out.detail = FAILED, "; ".join(result.errors)[:500]
        else:
            out.status = OK if result.checked else EMPTY
            if result.errors:
                out.detail = "; ".join(result.errors)[:500]
    except Exception as exc:
        logger.error("Federal-law source failed: %s", safe_error(exc))
        out.status, out.detail = FAILED, safe_error(exc)
    out.seconds = time.monotonic() - started
    if out.status in (BLOCKED, FAILED):
        out.items = []
    return out


def _pause() -> float:
    from src.config import settings
    return settings.radar_pause_s
