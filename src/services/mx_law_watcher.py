"""Weekly watcher of Mexican federal financial laws (Cámara de Diputados consolidated texts).

One run:
1. Reads the "Leyes Federales Vigentes" index — one request — and, for each law in the closed
   registry (``ingestion/mx_federal_laws.py``), compares its "last reform" date with the latest
   version stored.
2. A law never seen before is downloaded once and stored as a **baseline** (``is_baseline``): the
   reference for later diffs, never analysed itself.
3. A law whose index date is newer is downloaded; the date printed on the consolidated text
   ("Última reforma publicada DOF …") must be newer too — Diputados sometimes updates the index
   before the PDF, which is reported as ``pending`` and retried next run. The new version is stored
   with a link to the DOF decree (the official text); NLP analysis then diffs it, article by article,
   against the previous version of the same law (``regulation_key`` → ``law:…``).

Network manners (from Legal_AI_Assistant ADR-017/026): generic User-Agent with no personal data,
sequential requests with a pause, no retries against a block — a 403/429 is recorded and the run
stops — and an index that parses to too few rows fails the run instead of marking laws as gone.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.ingestion.base import RawDocument
from src.ingestion.mx_federal_laws import (
    DIPUTADOS, FEDERAL_FINANCIAL_LAWS, INDEX_URL, IndexLayoutError, LawSpec, parse_index,
)
from src.ingestion.mx_law_text import clean, law_name, parse_reform_links, pdf_text, version_date
from src.models.document import RegulatoryDocument
from src.nlp.deadlines import decree_block, transitorios
from src.repositories import audit_repo, document_repo
from src.storage.local_storage import save_processed_text, save_raw_file

logger = logging.getLogger(__name__)

SOURCE = "DOF"
USER_AGENT = "regulatory-change-analyzer/0.1 (regulatory monitoring)"
PAUSE_S = 1.0  # between downloads from the same host


class SourceBlocked(RuntimeError):
    def __init__(self, url: str, status: int):
        super().__init__(f"{urlparse(url).hostname} answered {status} for {url}")
        self.status = status


@dataclass
class LawOutcome:
    slug: str
    action: str            # baseline | new_version | unchanged | pending | missing | error
    version: date | None = None
    detail: str = ""


@dataclass
class WatchResult:
    checked: int = 0
    baselines: int = 0
    new_versions: int = 0
    unchanged: int = 0
    pending: int = 0
    errors: list[str] = field(default_factory=list)
    blocked: str | None = None
    outcomes: list[LawOutcome] = field(default_factory=list)


def external_id(slug: str, version: date) -> str:
    return f"MX-LEY-{slug.upper()}-{version:%Y%m%d}"


async def latest_version(db: AsyncSession, slug: str) -> RegulatoryDocument | None:
    result = await db.execute(
        select(RegulatoryDocument)
        .where(RegulatoryDocument.source == SOURCE)
        .where(RegulatoryDocument.external_id.like(f"MX-LEY-{slug.upper()}-%"))
        .order_by(RegulatoryDocument.publication_date.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _get(client: httpx.AsyncClient, url: str) -> bytes:
    response = await client.get(url)
    if response.status_code in (401, 403, 429):  # a block is recorded, never evaded or retried
        raise SourceBlocked(url, response.status_code)
    response.raise_for_status()
    return response.content


async def run(
    db: AsyncSession,
    *,
    client: httpx.AsyncClient | None = None,
    laws: tuple[LawSpec, ...] = FEDERAL_FINANCIAL_LAWS,
    pause_s: float = PAUSE_S,
    keep_files: bool = True,
) -> WatchResult:
    """Check the index and store new versions of the registered laws (caller commits).

    `keep_files=False` (the radar: its runner disk is deleted after each run) stores the URL, the
    SHA-256 of the download and the extracted text, and no file.
    """
    result = WatchResult()
    own_client = client is None
    client = client or httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=180.0, follow_redirects=True)
    try:
        try:
            index = parse_index((await _get(client, INDEX_URL)).decode("latin-1"))
        except (SourceBlocked, IndexLayoutError, httpx.HTTPError) as exc:
            result.errors.append(f"index: {exc}")
            if isinstance(exc, SourceBlocked):
                result.blocked = str(exc)
            await audit_repo.log(db, action="mx_laws_watch_failed", entity_type="Source",
                                 entity_id=SOURCE, detail=str(exc)[:500])
            return result

        for spec in laws:
            result.checked += 1
            try:
                outcome = await _check_law(db, client, spec, index.get(spec.slug), pause_s, keep_files)
            except SourceBlocked as exc:
                result.blocked = str(exc)
                result.errors.append(str(exc))
                await audit_repo.log(db, action="source_blocked", entity_type="Source",
                                     entity_id=SOURCE, detail=str(exc)[:500])
                break  # one block stops the run: no other request goes to that host
            except Exception as exc:  # one bad PDF must not stop the other laws
                logger.exception("Federal-law watcher failed on %s", spec.slug)
                outcome = LawOutcome(spec.slug, "error", detail=f"{type(exc).__name__}: {exc}"[:300])
                result.errors.append(f"{spec.slug}: {outcome.detail}")
            result.outcomes.append(outcome)
            if outcome.action == "baseline":
                result.baselines += 1
            elif outcome.action == "new_version":
                result.new_versions += 1
            elif outcome.action == "unchanged":
                result.unchanged += 1
            elif outcome.action == "pending":
                result.pending += 1
    finally:
        if own_client:
            await client.aclose()

    logger.info("Federal laws: checked=%d baselines=%d new=%d unchanged=%d pending=%d errors=%d",
                result.checked, result.baselines, result.new_versions, result.unchanged,
                result.pending, len(result.errors))
    return result


async def _check_law(db: AsyncSession, client: httpx.AsyncClient, spec: LawSpec, entry, pause_s: float,
                     keep_files: bool = True) -> LawOutcome:
    if entry is None:  # repealed, renamed or moved: report it, never delete anything
        return LawOutcome(spec.slug, "missing", detail="not in the federal-law index")
    latest = await latest_version(db, spec.slug)
    stored = latest.publication_date.date() if latest else None
    if stored and (entry.last_reform is None or entry.last_reform <= stored):
        return LawOutcome(spec.slug, "unchanged", stored)

    pdf_url = f"{DIPUTADOS}/pdf/{entry.pdf}.pdf"
    data = await _get(client, pdf_url)
    await asyncio.sleep(pause_s)
    raw = await asyncio.to_thread(pdf_text, data)
    version = version_date(raw) or entry.last_reform or entry.published
    if version is None:
        return LawOutcome(spec.slug, "error", detail="no reform date in the index or the text")
    if stored and version <= stored:
        return LawOutcome(spec.slug, "pending", version,
                          f"index lists a reform on {entry.last_reform}, consolidated text still {version}")

    ext_id = external_id(spec.slug, version)
    if await document_repo.get_by_external_id(db, ext_id) is not None:
        return LawOutcome(spec.slug, "unchanged", version)

    decree_url = None
    if latest is not None:  # link the new version to its DOF decree, the official text
        refs = parse_reform_links((await _get(client, f"{DIPUTADOS}/ref/{spec.slug}.htm")).decode("latin-1"))
        await asyncio.sleep(pause_s)
        decree_url = next((f"{DIPUTADOS}/ref/{href}" for d, href in refs if d == version), None)

    name = law_name(raw) or spec.name
    text = clean(raw, name)
    raw_doc = RawDocument(
        external_id=ext_id,
        source=SOURCE,
        title=f"{spec.name} — texto vigente, última reforma DOF {version:%d-%m-%Y}",
        url=decree_url or pdf_url,
        publication_date=datetime(version.year, version.month, version.day, tzinfo=timezone.utc),
        raw_text=text,
    )
    saved = None
    if keep_files:
        saved = save_raw_file(SOURCE, ext_id, data, "pdf")
        save_processed_text(SOURCE, ext_id, text)
    doc = await document_repo.create_from_raw(db, raw_doc, raw_text=text, file_path=str(saved) if saved else None)
    doc.is_baseline = latest is None
    doc.content_sha256 = hashlib.sha256(data).hexdigest()
    block = decree_block(raw, version)   # the decree's transitorios: entry into force, deadlines (ADR-002)
    doc.transitory_text = transitorios(block) if block else None
    await db.flush()
    action = "baseline" if latest is None else "new_version"
    await audit_repo.log(db, action=f"mx_law_{action}", entity_type="RegulatoryDocument",
                         entity_id=str(doc.id),
                         detail=f"{spec.slug} version {version}" + (f" decree {decree_url}" if decree_url else ""))
    return LawOutcome(spec.slug, action, version, decree_url or "")
