"""Obligations register (ADR-003): extraction, confirmation, controls, links, lineage and reports.

Reading needs viewer. Extraction spends model tokens and every change writes data: analyst, signed by a
person. The examiner export needs a compliance officer, like every export.
"""
import math
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.background import run_with_session
from src.api.schemas import Page
from src.auth.dependencies import (
    Principal,
    RequireAnalyst,
    RequireComplianceOfficer,
    RequireViewer,
    require_person,
)
from src.config import settings
from src.database import get_db
from src.models.document import RegulatoryDocument
from src.models.obligation import Control, ExtractionRun, LinkKind, Obligation, ObligationLink, ObligationStatus
from src.services import obligation_service as svc


def _today() -> date:
    """Today in UTC: timestamps are UTC, so a local date drops late-evening rows from the period."""
    return datetime.now(timezone.utc).date()

router = APIRouter(prefix="/obligations", tags=["obligations"])


class LinkOut(BaseModel):
    id: uuid.UUID
    kind: str
    control_id: uuid.UUID | None
    control_name: str | None
    clause_id: uuid.UUID | None
    reference: str | None
    carried: bool
    created_by: str | None


class ObligationOut(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    document_title: str | None
    document_url: str | None
    regulation_key: str | None
    article_key: str
    sentence: str
    span: str
    kind: str
    subject: str
    action: str
    condition: str | None
    deadline: str | None
    status: str
    previous_id: uuid.UUID | None
    model: str | None
    edited: bool
    reviewed_by: str | None
    reviewed_at: datetime | None
    review_note: str | None
    superseded_at: datetime | None
    created_at: datetime
    links: list[LinkOut]

    @classmethod
    def of(cls, o: Obligation) -> "ObligationOut":
        return cls(
            id=o.id, document_id=o.document_id, document_title=o.document.title if o.document else None,
            document_url=o.document.url if o.document else None, regulation_key=o.regulation_key,
            article_key=o.article_key, sentence=o.sentence, span=o.span, kind=o.kind, subject=o.subject,
            action=o.action, condition=o.condition, deadline=o.deadline, status=o.status.value,
            previous_id=o.previous_id, model=o.model, edited=o.edited, reviewed_by=o.reviewed_by,
            reviewed_at=o.reviewed_at, review_note=o.review_note, superseded_at=o.superseded_at,
            created_at=o.created_at,
            links=[LinkOut(id=lk.id, kind=lk.kind.value, control_id=lk.control_id,
                           control_name=lk.control.name if lk.control else None, clause_id=lk.clause_id,
                           reference=lk.reference, carried=lk.carried_from_id is not None, created_by=lk.created_by)
                   for lk in o.links])


class ControlIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=2, max_length=300)
    external_id: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=5000)
    owner: str | None = Field(default=None, max_length=200)
    department: str | None = Field(default=None, max_length=100)
    frequency: str | None = Field(default=None, max_length=50)


class ControlOut(ControlIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    review_required: bool
    review_reason: str | None
    obligations: int = 0


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    document_id: uuid.UUID
    status: str
    articles: int
    candidates: int
    structured: int
    not_obligation: int
    discarded: int
    regenerations: int
    tokens: int
    model: str | None
    prompt_version: str | None
    requested_by: str | None
    error: str | None
    started_at: datetime
    finished_at: datetime | None


class ExtractIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    articles: list[str] | None = Field(default=None, max_length=500)
    max_candidates: int = Field(default=300, ge=1, le=5000)


class ConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: str | None = Field(default=None, max_length=500)
    action: str | None = Field(default=None, max_length=1500)
    condition: str | None = Field(default=None, max_length=1500)
    deadline: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=2000)


class RejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=5, max_length=2000)


class LinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["control", "policy", "clause"]
    control_id: uuid.UUID | None = None
    clause_id: uuid.UUID | None = None
    reference: str | None = Field(default=None, max_length=500)


class ReviewedIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(min_length=10, max_length=2000)


async def _get(db: AsyncSession, obligation_id: uuid.UUID) -> Obligation:
    o = (await db.execute(svc.obligation_query().where(Obligation.id == obligation_id))).scalar_one_or_none()
    if o is None:
        raise HTTPException(404, "Obligation not found")
    return o


async def _reload(db: AsyncSession, obligation_id: uuid.UUID) -> ObligationOut:
    await db.flush()
    db.expire_all()
    return ObligationOut.of(await _get(db, obligation_id))


# ── reports and runs (static paths first) ─────────────────────────────────────

@router.get("/coverage", response_model=dict, dependencies=[RequireViewer])
async def coverage(db: AsyncSession = Depends(get_db)) -> dict:
    return await svc.coverage(db)


@router.get("/exposure", response_model=list[dict], dependencies=[RequireViewer])
async def exposure(start: date | None = None, end: date | None = None, db: AsyncSession = Depends(get_db)) -> list[dict]:
    end = end or _today()
    start = start or end - timedelta(days=90)
    return await svc.exposure(db, start, end)


@router.get("/export", dependencies=[RequireComplianceOfficer])
async def export_register(db: AsyncSession = Depends(get_db)) -> Response:
    rows = (await db.execute(svc.obligation_query().where(Obligation.status == ObligationStatus.active)
                             .order_by(Obligation.regulation_key, Obligation.article_key, Obligation.id))).scalars().all()
    return Response(svc.export_register_xlsx(list(rows)),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="obligations_register_{_today():%Y%m%d}.xlsx"'})


@router.get("/runs", response_model=list[RunOut], dependencies=[RequireViewer])
async def runs(document_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db)) -> list[ExtractionRun]:
    q = select(ExtractionRun).order_by(ExtractionRun.started_at.desc()).limit(50)
    if document_id:
        q = q.where(ExtractionRun.document_id == document_id)
    return list((await db.execute(q)).scalars())


@router.post("/extract/{document_id}", response_model=RunOut, status_code=202)
async def extract(document_id: uuid.UUID, body: ExtractIn, background: BackgroundTasks,
                  db: AsyncSession = Depends(get_db), principal: Principal = RequireAnalyst) -> ExtractionRun:
    """Queue extraction for a document decided as applying (ADR-001). Spends model tokens."""
    require_person(principal)
    doc = await db.get(RegulatoryDocument, document_id)
    if doc is None:
        raise HTTPException(404, "Document not found")
    articles = set(body.articles) if body.articles else None
    try:
        run = await svc.start_run(db, doc, requested_by=principal.name, articles=articles,
                                  max_candidates=body.max_candidates)
    except svc.ObligationError as e:
        raise HTTPException(409 if "applicability" in str(e) else 422, str(e)) from None
    await db.commit()   # the background job reads the run in its own session
    run_id = run.id
    background.add_task(run_with_session, f"obligations:{run_id}",
                        lambda s: svc.execute_run(s, run_id, articles=articles))
    return run


@router.post("/lineage/{document_id}", response_model=dict)
async def lineage(document_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                  principal: Principal = RequireAnalyst) -> dict:
    """Apply a new version's changes to the register now (the weekly watcher also does it)."""
    require_person(principal)
    doc = await db.get(RegulatoryDocument, document_id)
    if doc is None:
        raise HTTPException(404, "Document not found")
    return await svc.apply_new_version(db, doc)


@router.get("/controls", response_model=list[ControlOut], dependencies=[RequireViewer])
async def list_controls(review_only: bool = False, db: AsyncSession = Depends(get_db)) -> list[ControlOut]:
    n = (select(ObligationLink.control_id, func.count().label("n")).where(ObligationLink.control_id.is_not(None))
         .group_by(ObligationLink.control_id).subquery())
    q = select(Control, func.coalesce(n.c.n, 0)).outerjoin(n, n.c.control_id == Control.id).order_by(Control.name)
    if review_only:
        q = q.where(Control.review_required.is_(True))
    return [ControlOut.model_validate(c).model_copy(update={"obligations": k}) for c, k in (await db.execute(q)).all()]


@router.post("/controls", response_model=ControlOut, status_code=201)
async def create_control(body: ControlIn, db: AsyncSession = Depends(get_db),
                         principal: Principal = RequireAnalyst) -> ControlOut:
    require_person(principal)
    out = await svc.import_controls(db, [body.model_dump()], actor=principal.actor)
    c = (await db.execute(select(Control).where(Control.name == body.name))).scalars().first()
    if out["created"] == 0 and body.external_id:
        c = (await db.execute(select(Control).where(Control.external_id == body.external_id))).scalar_one()
    return ControlOut.model_validate(c)


@router.post("/controls/import", response_model=dict)
async def import_controls(file: UploadFile = File(...), db: AsyncSession = Depends(get_db),
                          principal: Principal = RequireAnalyst) -> dict:
    """CSV or XLSX with a ``name`` column and optional external_id, description, owner, department, frequency."""
    require_person(principal)
    content = await file.read(settings.max_upload_bytes + 1)
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(413, "File too large")
    try:
        rows = svc.parse_controls(file.filename or "", content)
    except svc.ObligationError as e:
        raise HTTPException(422, str(e)) from None
    except Exception as e:  # noqa: BLE001 - a malformed spreadsheet is the caller's error
        raise HTTPException(422, f"could not read the file: {type(e).__name__}") from None
    if not rows:
        raise HTTPException(422, "no rows with a name")
    return {"rows": len(rows), **await svc.import_controls(db, rows, actor=principal.actor)}


@router.post("/controls/{control_id}/reviewed", response_model=ControlOut)
async def control_reviewed(control_id: uuid.UUID, body: ReviewedIn, db: AsyncSession = Depends(get_db),
                           principal: Principal = RequireAnalyst) -> ControlOut:
    require_person(principal)
    c = await db.get(Control, control_id)
    if c is None:
        raise HTTPException(404, "Control not found")
    try:
        await svc.clear_review(db, c, actor=principal.actor, note=body.note)
    except svc.ObligationError as e:
        raise HTTPException(422, str(e)) from None
    return ControlOut.model_validate(c)


@router.get("/", response_model=Page[ObligationOut], dependencies=[RequireViewer])
async def list_obligations(
    status: Literal["proposed", "active", "rejected", "superseded"] = "active",
    q: str | None = Query(default=None, max_length=200),
    document_id: uuid.UUID | None = None,
    without_control: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> Page[ObligationOut]:
    base = select(Obligation.id).where(Obligation.status == ObligationStatus(status))
    if q:
        base = base.where(svc.search_filter(q))
    if document_id:
        base = base.where(Obligation.document_id == document_id)
    if without_control:
        base = base.where(~Obligation.links.any(ObligationLink.kind == LinkKind.control))
    total = (await db.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    rows = (await db.execute(svc.obligation_query().where(Obligation.id.in_(base))
                             .order_by(Obligation.regulation_key, Obligation.article_key, Obligation.created_at, Obligation.id)
                             .offset((page - 1) * page_size).limit(page_size))).scalars().all()
    return Page(items=[ObligationOut.of(o) for o in rows], total=total, page=page, page_size=page_size,
                pages=max(1, math.ceil(total / page_size)))


# ── one obligation ────────────────────────────────────────────────────────────

@router.get("/{obligation_id}", response_model=ObligationOut, dependencies=[RequireViewer])
async def get_obligation(obligation_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> ObligationOut:
    return ObligationOut.of(await _get(db, obligation_id))


@router.post("/{obligation_id}/confirm", response_model=ObligationOut)
async def confirm(obligation_id: uuid.UUID, body: ConfirmIn, db: AsyncSession = Depends(get_db),
                  principal: Principal = RequireAnalyst) -> ObligationOut:
    require_person(principal)
    o = await _get(db, obligation_id)
    edits = body.model_dump(exclude={"note"}, exclude_none=True)
    try:
        await svc.confirm(db, o, actor=principal.actor, user_id=principal.user_id, name=principal.name,
                          edits=edits, note=body.note)
    except svc.ObligationError as e:
        raise HTTPException(422, str(e)) from None
    return await _reload(db, obligation_id)


@router.post("/{obligation_id}/reject", response_model=ObligationOut)
async def reject(obligation_id: uuid.UUID, body: RejectIn, db: AsyncSession = Depends(get_db),
                 principal: Principal = RequireAnalyst) -> ObligationOut:
    require_person(principal)
    o = await _get(db, obligation_id)
    try:
        await svc.reject(db, o, actor=principal.actor, user_id=principal.user_id, name=principal.name,
                         reason=body.reason)
    except svc.ObligationError as e:
        raise HTTPException(422, str(e)) from None
    return await _reload(db, obligation_id)


@router.post("/{obligation_id}/links", response_model=ObligationOut, status_code=201)
async def add_link(obligation_id: uuid.UUID, body: LinkIn, db: AsyncSession = Depends(get_db),
                   principal: Principal = RequireAnalyst) -> ObligationOut:
    require_person(principal)
    o = await _get(db, obligation_id)
    try:
        await svc.add_link(db, o, kind=LinkKind(body.kind), actor=principal.actor, name=principal.name,
                           control_id=body.control_id, clause_id=body.clause_id, reference=body.reference)
    except svc.ObligationError as e:
        raise HTTPException(422, str(e)) from None
    return await _reload(db, obligation_id)


@router.delete("/{obligation_id}/links/{link_id}", response_model=ObligationOut)
async def remove_link(obligation_id: uuid.UUID, link_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                      principal: Principal = RequireAnalyst) -> ObligationOut:
    require_person(principal)
    link = await db.get(ObligationLink, link_id)
    if link is None or link.obligation_id != obligation_id:
        raise HTTPException(404, "Link not found")
    await svc.remove_link(db, link, actor=principal.actor)
    return await _reload(db, obligation_id)
