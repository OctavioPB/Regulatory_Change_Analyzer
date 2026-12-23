"""Obligations register (ADR-003): extraction runs, confirmation, controls, links, lineage, reports.

- Extraction runs only on documents decided ``applies`` / ``partially_applies`` (ADR-001), only through the
  configured model, and stores ``proposed`` obligations. Only a person makes them ``active``.
- Lineage: when a new version of a law is analysed, obligations of the articles it changed become
  ``superseded``; controls linked to them are flagged and get an ADR-002 review action; the changed
  articles can then be re-extracted, and each new obligation points to the one it replaces.
- Every decision and every run is audited.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.config import settings
from src.models.applicability import MAPPED_DECISIONS, ApplicabilityAssessment
from src.models.audit import AuditLog
from src.models.contract import ContractClause
from src.models.document import RegulatoryChange, RegulatoryDocument
from src.models.obligation import Control, ExtractionRun, LinkKind, Obligation, ObligationLink, ObligationStatus
from src.models.remediation import ActionStatus, DueDateSource, RemediationAction
from src.nlp import deadlines as dl
from src.nlp.regulation_id import regulation_key
from src.nlp.section_splitter import split_into_sections
from src.obligations import structure as st
from src.obligations.candidates import article_candidates
from src.services.remediation_service import source_deadlines

logger = logging.getLogger(__name__)

LIVE = (ObligationStatus.proposed, ObligationStatus.active)


class ObligationError(ValueError):
    """A request the ADR-003 rules refuse."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _audit(db: AsyncSession, actor: str, action: str, entity: str, entity_id, **detail) -> None:
    db.add(AuditLog(actor=actor, action=action, entity_type=entity, entity_id=str(entity_id),
                    detail=json.dumps(detail, ensure_ascii=False, default=str) if detail else None))


# ── extraction ────────────────────────────────────────────────────────────────

async def check_extractable(db: AsyncSession, doc: RegulatoryDocument) -> None:
    """ADR-001 scopes extraction: the document must have been decided as applying."""
    from src.services.applicability_service import ensure_assessment

    a = (await db.execute(select(ApplicabilityAssessment).where(
        ApplicabilityAssessment.document_id == doc.id))).scalar_one_or_none()
    if a is None:
        a = await ensure_assessment(db, doc)
    if a.decision not in MAPPED_DECISIONS:
        raise ObligationError(f"the document's applicability is '{a.decision.value}': decide it applies first")
    if not (doc.raw_text or "").strip():
        raise ObligationError("the document has no text")


def plan(doc: RegulatoryDocument, articles: set[str] | None) -> list[tuple[str, str, list]]:
    """[(article_key, article_text, candidates)] for the requested articles (all when ``articles`` is None)."""
    out = []
    for key, body in split_into_sections(doc.raw_text or "").items():
        if articles is not None and key not in articles:
            continue
        cands = article_candidates(key, body)
        if cands:
            out.append((key, body, cands))
    return out


async def start_run(db: AsyncSession, doc: RegulatoryDocument, *, requested_by: str,
                    articles: set[str] | None = None, max_candidates: int = 300) -> ExtractionRun:
    await check_extractable(db, doc)
    if not settings.llm_enabled:
        raise ObligationError("no model configured: set LLM_PROVIDER/ANTHROPIC_API_KEY, or LLM_PROVIDER=ollama")
    work = plan(doc, articles)
    n = sum(len(c) for _, _, c in work)
    if n == 0:
        raise ObligationError("no deontic sentences found in the requested articles")
    if n > max_candidates:
        raise ObligationError(f"{n} candidate sentences exceed max_candidates={max_candidates}: "
                              "narrow the articles or raise the limit")
    run = ExtractionRun(document_id=doc.id, status="running", articles=len(work), candidates=n,
                        model=settings.llm_model, prompt_version=st.PROMPT_VERSION, requested_by=requested_by)
    db.add(run)
    await db.flush()
    _audit(db, requested_by, "obligations_extraction_started", "RegulatoryDocument", doc.id, run_id=str(run.id),
           articles=len(work), candidates=n, model=settings.llm_model)
    return run


async def _previous_for(db: AsyncSession, reg_key: str | None, article_key: str, doc_id: uuid.UUID) -> uuid.UUID | None:
    if not reg_key:
        return None
    return (await db.execute(
        select(Obligation.id).where(Obligation.regulation_key == reg_key, Obligation.article_key == article_key,
                                    Obligation.document_id != doc_id, Obligation.status == ObligationStatus.superseded)
        # prefer the one a person had confirmed, then the most recently superseded
        .order_by(Obligation.reviewed_at.is_(None), Obligation.superseded_at.desc().nulls_last(),
                  Obligation.created_at.desc()).limit(1))).scalar()


async def execute_run(db: AsyncSession, run_id: uuid.UUID, *, client=None, articles: set[str] | None = None) -> ExtractionRun:
    """Structure every candidate of the run and store the verified ones as ``proposed``. Background job."""
    from src.services.llm import get_client

    run = await db.get(ExtractionRun, run_id)
    doc = await db.get(RegulatoryDocument, run.document_id)
    client = client or get_client()
    reg_key = regulation_key(doc.title or "")
    try:
        for key, body, cands in plan(doc, articles):
            previous = await _previous_for(db, reg_key, key, doc.id)
            existing = set((await db.execute(select(Obligation.sentence).where(
                Obligation.document_id == doc.id, Obligation.article_key == key))).scalars())
            for c in cands:
                if c.sentence in existing:
                    continue   # re-running a document does not duplicate proposals
                out = await st.structure(client, settings.llm_model, c, body)
                run.tokens += out.tokens
                run.regenerations += out.attempts - 1
                if out.status == "structured":
                    s = out.structured
                    db.add(Obligation(document_id=doc.id, regulation_key=reg_key, article_key=key, sentence=c.sentence,
                                      span=s.span, kind=c.kind, subject=s.subject, action=s.action,
                                      condition=s.condition, deadline=s.deadline, status=ObligationStatus.proposed,
                                      previous_id=previous, model=settings.llm_model, prompt_version=st.PROMPT_VERSION))
                    run.structured += 1
                elif out.status == "not_obligation":
                    run.not_obligation += 1
                else:
                    run.discarded += 1
                await db.flush()
        run.status = "done"
    except Exception as e:  # noqa: BLE001 - the run records its failure; partial proposals stay
        run.status, run.error = "failed", f"{type(e).__name__}: {str(e)[:500]}"
        logger.exception("Obligation extraction run %s failed", run_id)
    run.finished_at = _now()
    _audit(db, "system", "obligations_extraction_finished", "RegulatoryDocument", doc.id, run_id=str(run.id),
           status=run.status, structured=run.structured, not_obligation=run.not_obligation, discarded=run.discarded,
           regenerations=run.regenerations, tokens=run.tokens)
    return run


# ── confirmation ──────────────────────────────────────────────────────────────

EDITABLE = ("subject", "action", "condition", "deadline")


async def confirm(db: AsyncSession, ob: Obligation, *, actor: str, user_id: uuid.UUID | None, name: str,
                  edits: dict | None = None, note: str | None = None) -> Obligation:
    """A person confirms (optionally editing the paraphrase; never the verified span). Links of the
    obligation it replaces are carried over."""
    if ob.status != ObligationStatus.proposed:
        raise ObligationError(f"only proposed obligations can be confirmed (this one is {ob.status.value})")
    changed = {}
    for k, v in (edits or {}).items():
        if k not in EDITABLE:
            raise ObligationError(f"{k} cannot be edited")
        if v is not None and v != getattr(ob, k):
            changed[k] = (getattr(ob, k), v)
            setattr(ob, k, v)
    if not (ob.subject or "").strip() or not (ob.action or "").strip():
        raise ObligationError("subject and action cannot be empty")
    ob.edited = ob.edited or bool(changed)
    ob.status, ob.reviewed_by_id, ob.reviewed_by, ob.reviewed_at = ObligationStatus.active, user_id, name, _now()
    ob.review_note = (note or "").strip() or None
    carried = 0
    if ob.previous_id:
        prev_links = (await db.execute(select(ObligationLink).where(ObligationLink.obligation_id == ob.previous_id))).scalars().all()
        mine = {(lk.kind, lk.control_id, lk.clause_id, lk.reference) for lk in ob.links}
        for lk in prev_links:
            if (lk.kind, lk.control_id, lk.clause_id, lk.reference) in mine:
                continue
            db.add(ObligationLink(obligation_id=ob.id, kind=lk.kind, control_id=lk.control_id, clause_id=lk.clause_id,
                                  reference=lk.reference, carried_from_id=lk.id, created_by="lineage"))
            carried += 1
    _audit(db, actor, "obligation_confirmed", "Obligation", ob.id, edits=changed or None, note=ob.review_note,
           carried_links=carried)
    return ob


async def reject(db: AsyncSession, ob: Obligation, *, actor: str, user_id: uuid.UUID | None, name: str,
                 reason: str) -> Obligation:
    if ob.status != ObligationStatus.proposed:
        raise ObligationError(f"only proposed obligations can be rejected (this one is {ob.status.value})")
    if len((reason or "").strip()) < 5:
        raise ObligationError("rejecting needs a reason")
    ob.status, ob.reviewed_by_id, ob.reviewed_by, ob.reviewed_at = ObligationStatus.rejected, user_id, name, _now()
    ob.review_note = reason.strip()
    _audit(db, actor, "obligation_rejected", "Obligation", ob.id, reason=ob.review_note)
    return ob


# ── controls and links ────────────────────────────────────────────────────────

CONTROL_FIELDS = ("external_id", "name", "description", "owner", "department", "frequency")


def parse_controls(filename: str, content: bytes) -> list[dict]:
    """Rows of a CSV or XLSX control catalogue. Header names are matched case-insensitively; ``name`` is
    required, the rest optional."""
    lower = (filename or "").lower()
    if lower.endswith(".xlsx"):
        from openpyxl import load_workbook

        ws = load_workbook(io.BytesIO(content), read_only=True, data_only=True).active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return []
        header = [str(h or "").strip().lower() for h in rows[0]]
        records = [dict(zip(header, r)) for r in rows[1:]]
    elif lower.endswith(".csv"):
        text = content.decode("utf-8-sig", errors="replace")
        sample = text[:2000]
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t") if sample.strip() else csv.excel
        records = [{(k or "").strip().lower(): v for k, v in r.items()} for r in csv.DictReader(io.StringIO(text), dialect=dialect)]
    else:
        raise ObligationError("upload a .csv or .xlsx file")
    out = []
    for r in records:
        row = {k: (str(r.get(k)).strip() if r.get(k) not in (None, "") else None) for k in CONTROL_FIELDS}
        if row["name"]:
            out.append(row)
    return out


async def import_controls(db: AsyncSession, rows: list[dict], *, actor: str) -> dict:
    """Upsert by external_id, else by exact name. Never deletes."""
    created = updated = 0
    for row in rows:
        existing = None
        if row.get("external_id"):
            existing = (await db.execute(select(Control).where(Control.external_id == row["external_id"]))).scalar_one_or_none()
        if existing is None:
            existing = (await db.execute(select(Control).where(Control.name == row["name"]))).scalars().first()
        if existing is None:
            db.add(Control(**{k: row.get(k) for k in CONTROL_FIELDS}))
            created += 1
        else:
            for k in CONTROL_FIELDS:
                if row.get(k) is not None:
                    setattr(existing, k, row[k])
            updated += 1
    await db.flush()
    db.add(AuditLog(actor=actor, action="controls_imported", entity_type="Control", entity_id="-",
                    detail=json.dumps({"created": created, "updated": updated})))
    return {"created": created, "updated": updated}


async def add_link(db: AsyncSession, ob: Obligation, *, kind: LinkKind, actor: str, name: str,
                   control_id: uuid.UUID | None = None, clause_id: uuid.UUID | None = None,
                   reference: str | None = None) -> ObligationLink:
    if ob.status != ObligationStatus.active:
        raise ObligationError("link controls to confirmed (active) obligations only")
    if kind == LinkKind.control:
        if control_id is None or await db.get(Control, control_id) is None:
            raise ObligationError("unknown control")
        clause_id, reference = None, None
    elif kind == LinkKind.clause:
        if clause_id is None or await db.get(ContractClause, clause_id) is None:
            raise ObligationError("unknown contract clause")
        control_id, reference = None, None
    else:
        if not (reference or "").strip():
            raise ObligationError("a policy link needs the policy's name or URL")
        control_id, clause_id, reference = None, None, reference.strip()[:500]
    dup = (await db.execute(select(ObligationLink).where(
        ObligationLink.obligation_id == ob.id, ObligationLink.kind == kind,
        ObligationLink.control_id.is_(None) if control_id is None else ObligationLink.control_id == control_id,
        ObligationLink.clause_id.is_(None) if clause_id is None else ObligationLink.clause_id == clause_id,
        ObligationLink.reference.is_(None) if reference is None else ObligationLink.reference == reference,
    ))).scalar_one_or_none()
    if dup:
        return dup
    link = ObligationLink(obligation_id=ob.id, kind=kind, control_id=control_id, clause_id=clause_id,
                          reference=reference, created_by=name)
    db.add(link)
    await db.flush()
    _audit(db, actor, "obligation_linked", "Obligation", ob.id, kind=kind.value, control_id=control_id,
           clause_id=clause_id, reference=reference)
    return link


async def remove_link(db: AsyncSession, link: ObligationLink, *, actor: str) -> None:
    _audit(db, actor, "obligation_unlinked", "Obligation", link.obligation_id, link_id=str(link.id),
           kind=link.kind.value, control_id=link.control_id, reference=link.reference)
    await db.delete(link)


async def clear_review(db: AsyncSession, control: Control, *, actor: str, note: str) -> Control:
    if len((note or "").strip()) < 10:
        raise ObligationError("closing a control review needs a note of at least 10 characters")
    control.review_required, control.review_reason = False, None
    _audit(db, actor, "control_reviewed", "Control", control.id, note=note.strip())
    return control


# ── lineage ───────────────────────────────────────────────────────────────────

async def apply_new_version(db: AsyncSession, doc: RegulatoryDocument) -> dict:
    """After a new version of a regulation is analysed: supersede the obligations of the changed articles,
    flag their controls and open one ADR-002 review action per control. Idempotent per document."""
    reg_key = regulation_key(doc.title or "")
    if not reg_key:
        return {"superseded": 0, "controls_flagged": 0, "actions": 0, "changed_articles": []}
    changed = sorted({c.article_ref for c in (await db.execute(select(RegulatoryChange).where(
        RegulatoryChange.document_id == doc.id))).scalars() if c.article_ref})
    if not changed:
        return {"superseded": 0, "controls_flagged": 0, "actions": 0, "changed_articles": []}
    old = (await db.execute(select(Obligation).options(selectinload(Obligation.links)).where(
        Obligation.regulation_key == reg_key, Obligation.article_key.in_(changed),
        Obligation.document_id != doc.id, Obligation.status.in_(LIVE)))).scalars().all()
    due, source, quote = dl.due_date_proposal(source_deadlines(doc))
    flagged, actions = set(), 0
    for ob in old:
        was_active = ob.status == ObligationStatus.active
        ob.status, ob.superseded_at = ObligationStatus.superseded, _now()
        _audit(db, "system", "obligation_superseded", "Obligation", ob.id, by_document=str(doc.id),
               article=ob.article_key)
        if not was_active:
            continue
        for lk in ob.links:
            if lk.kind != LinkKind.control or lk.control_id is None:
                continue
            control = await db.get(Control, lk.control_id)
            reason = f"{ob.article_key} of {reg_key} changed ({doc.title})"
            control.review_required = True
            control.review_reason = reason[:2000]
            if control.id in flagged:
                continue
            flagged.add(control.id)
            already = (await db.execute(select(RemediationAction.id).where(
                RemediationAction.control_id == control.id, RemediationAction.obligation_id == ob.id))).first()
            if already:
                continue
            a = RemediationAction(control_id=control.id, obligation_id=ob.id,
                                  title=f"Review control '{control.name}': {ob.article_key} changed"[:500],
                                  description=f"{reason}.\n\nObligation before the change: {ob.span}",
                                  owner=control.owner, department=control.department, due_date=due,
                                  due_date_source=DueDateSource(source), due_date_quote=quote or None,
                                  status=ActionStatus.open, created_by="system")
            db.add(a)
            await db.flush()
            db.add(AuditLog(actor="system", action="action_created", entity_type="RemediationAction",
                            entity_id=str(a.id), detail=json.dumps({"control_id": str(control.id),
                                                                    "obligation_id": str(ob.id)})))
            actions += 1
    return {"superseded": len(old), "controls_flagged": len(flagged), "actions": actions, "changed_articles": changed}


async def apply_recent_versions(db: AsyncSession, days: int = 8) -> dict:
    """Lineage for every non-baseline document fetched in the last ``days`` days (the weekly watcher)."""
    since = _now() - timedelta(days=days)
    docs = (await db.execute(select(RegulatoryDocument).where(
        RegulatoryDocument.is_baseline.is_(False), RegulatoryDocument.fetched_at >= since))).scalars().all()
    totals = {"documents": 0, "superseded": 0, "controls_flagged": 0, "actions": 0}
    for doc in docs:
        r = await apply_new_version(db, doc)
        if r["changed_articles"]:
            totals["documents"] += 1
            for k in ("superseded", "controls_flagged", "actions"):
                totals[k] += r[k]
    return totals


# ── reports ───────────────────────────────────────────────────────────────────

async def coverage(db: AsyncSession) -> dict:
    """Active obligations, and how many have at least one control (ADR-003 product metric)."""
    has_control = exists().where(and_(ObligationLink.obligation_id == Obligation.id,
                                      ObligationLink.kind == LinkKind.control))
    rows = (await db.execute(select(Obligation.regulation_key, func.count(), func.count().filter(has_control))
                             .where(Obligation.status == ObligationStatus.active)
                             .group_by(Obligation.regulation_key))).all()
    per = [{"regulation": k or "—", "active": n, "with_control": c} for k, n, c in rows]
    active = sum(r["active"] for r in per)
    covered = sum(r["with_control"] for r in per)
    proposed = (await db.execute(select(func.count()).where(Obligation.status == ObligationStatus.proposed))).scalar()
    review = (await db.execute(select(func.count()).where(Control.review_required.is_(True)))).scalar()
    return {"active": active, "with_control": covered, "without_control": active - covered,
            "coverage": round(covered / active, 3) if active else None, "proposed": proposed,
            "controls_to_review": review, "by_regulation": sorted(per, key=lambda r: r["regulation"])}


async def exposure(db: AsyncSession, start: date, end: date) -> list[dict]:
    """Controls linked to obligations superseded in [start, end]: what a reform exposed this period."""
    t0 = datetime.combine(start, datetime.min.time(), tzinfo=timezone.utc)
    t1 = datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
    rows = (await db.execute(
        select(Control, Obligation).join(ObligationLink, ObligationLink.control_id == Control.id)
        .join(Obligation, Obligation.id == ObligationLink.obligation_id)
        .where(Obligation.status == ObligationStatus.superseded, Obligation.superseded_at >= t0,
               Obligation.superseded_at < t1)
        .order_by(Control.name, Obligation.article_key))).all()
    return [{"control_id": str(c.id), "control": c.name, "owner": c.owner, "department": c.department,
             "review_required": c.review_required, "obligation_id": str(o.id), "regulation": o.regulation_key,
             "article": o.article_key, "superseded_at": o.superseded_at} for c, o in rows]


def obligation_query():
    return select(Obligation).options(selectinload(Obligation.links).selectinload(ObligationLink.control),
                                      selectinload(Obligation.document))


def search_filter(q: str):
    like = f"%{q}%"
    return or_(Obligation.subject.ilike(like), Obligation.action.ilike(like), Obligation.span.ilike(like),
               Obligation.article_key.ilike(like))


def export_register_xlsx(obligations: list[Obligation]) -> bytes:
    """Examiner export: every active obligation with its verbatim source, reviewer and links."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Register"
    cols = ["Regulation", "Article", "Kind", "Subject", "Action", "Condition", "Deadline", "Verbatim source",
            "Source document", "Source URL", "Confirmed by", "Confirmed at", "Edited", "Controls", "Policies",
            "Contract clauses"]
    ws.append(cols)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for o in obligations:
        ctrls = "; ".join(lk.control.name for lk in o.links if lk.kind == LinkKind.control and lk.control)
        pols = "; ".join(lk.reference or "" for lk in o.links if lk.kind == LinkKind.policy)
        clauses = str(sum(1 for lk in o.links if lk.kind == LinkKind.clause))
        ws.append([o.regulation_key or "", o.article_key, o.kind, o.subject, o.action, o.condition or "",
                   o.deadline or "", o.span, o.document.title if o.document else "",
                   o.document.url if o.document else "", o.reviewed_by or "",
                   o.reviewed_at.strftime("%Y-%m-%d") if o.reviewed_at else "", "yes" if o.edited else "no",
                   ctrls, pols, clauses])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
