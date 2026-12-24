"""Implementation tracking (ADR-002): remediation actions, evidence, calendar, board report, Jira/Asana mirror.

Reading needs viewer; any change needs analyst and is signed by a person; extending a confirmed due date
and cancelling need a compliance officer (checked in ``remediation_service``); the board export needs a
compliance officer, like every export.
"""
import math
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.schemas import Page
from src.auth.dependencies import (
    Principal,
    RequireAnalyst,
    RequireComplianceOfficer,
    RequireViewer,
    require_person,
)
from src.auth.roles import Role, has_role
from src.config import settings
from src.database import get_db
from src.models.remediation import ActionStatus, RemediationAction
from src.models.user import User
from src.services import export_service
from src.services import remediation_service as svc


def _today() -> date:
    """Today in UTC: timestamps are UTC, so a local date drops late-evening rows from the period."""
    return datetime.now(timezone.utc).date()

router = APIRouter(prefix="/actions", tags=["actions"])


class EvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    filename: str
    content_type: str | None
    size: int
    sha256: str
    note: str | None
    uploaded_by: str | None
    uploaded_at: datetime


class ActionOut(BaseModel):
    id: uuid.UUID
    impact_item_id: uuid.UUID | None
    control_id: uuid.UUID | None
    obligation_id: uuid.UUID | None
    alert_id: uuid.UUID | None
    alert_title: str | None
    severity: str | None
    title: str
    description: str | None
    owner_id: uuid.UUID | None
    owner: str | None
    department: str | None
    due_date: date | None
    due_date_source: str
    due_date_quote: str | None
    due_date_confirmed: bool
    due_date_confirmed_by: str | None
    status: str
    status_note: str | None
    flag: str | None
    implemented_by: str | None
    implemented_at: datetime | None
    verified_by: str | None
    verified_at: datetime | None
    split_from_id: uuid.UUID | None
    external_ref: str | None
    external_url: str | None
    external_status: str | None
    created_by: str | None
    created_at: datetime
    evidence: list[EvidenceOut]

    @classmethod
    def of(cls, a: RemediationAction) -> "ActionOut":
        item, alert = a.item, (a.item.alert if a.item else None)
        return cls(
            id=a.id, impact_item_id=a.impact_item_id, control_id=a.control_id,
            obligation_id=a.obligation_id, alert_id=alert.id if alert else None,
            alert_title=alert.title if alert else None, severity=item.severity.value if item else None,
            title=a.title, description=a.description, owner_id=a.owner_id, owner=a.owner, department=a.department,
            due_date=a.due_date, due_date_source=a.due_date_source.value, due_date_quote=a.due_date_quote,
            due_date_confirmed=a.due_date_confirmed, due_date_confirmed_by=a.due_date_confirmed_by,
            status=a.status.value, status_note=a.status_note, flag=svc.flag_for(a, _today()),
            implemented_by=a.implemented_by, implemented_at=a.implemented_at, verified_by=a.verified_by,
            verified_at=a.verified_at, split_from_id=a.split_from_id, external_ref=a.external_ref,
            external_url=a.external_url, external_status=a.external_status, created_by=a.created_by,
            created_at=a.created_at, evidence=[EvidenceOut.model_validate(e) for e in a.evidence])


class ActionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=10000)
    owner_id: uuid.UUID | None = None
    clear_owner: bool = False
    department: str | None = Field(default=None, max_length=100)
    due_date: date | None = None
    confirm_due_date: bool = False
    rationale: str | None = Field(default=None, max_length=4000)


class SplitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titles: list[str] = Field(min_length=2, max_length=20)


class StatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["open", "in_progress", "implemented", "verified", "cancelled"]
    note: str | None = Field(default=None, max_length=4000)


def _actor(p: Principal) -> svc.Actor:
    return svc.Actor(actor=p.actor, user_id=p.user_id, name=p.name,
                     is_officer=has_role(p.role, Role.compliance_officer))


async def _get(db: AsyncSession, action_id: uuid.UUID) -> RemediationAction:
    a = (await db.execute(svc.action_query().where(RemediationAction.id == action_id))).scalar_one_or_none()
    if a is None:
        raise HTTPException(404, "Action not found")
    return a


async def _reload(db: AsyncSession, action_id: uuid.UUID) -> ActionOut:
    await db.flush()
    db.expire_all()
    return ActionOut.of(await _get(db, action_id))


def _refused(e: svc.RemediationError) -> HTTPException:
    return HTTPException(422, str(e))


# ── collection routes (static paths before /{action_id}) ──────────────────────

@router.get("/stats", response_model=dict, dependencies=[RequireViewer])
async def stats(db: AsyncSession = Depends(get_db)) -> dict:
    return await svc.stats(db)


@router.get("/calendar", response_model=list[ActionOut], dependencies=[RequireViewer])
async def calendar(start: date | None = None, end: date | None = None, department: str | None = None,
                   db: AsyncSession = Depends(get_db)) -> list[ActionOut]:
    """Open actions due from ``start`` to ``end`` (default: the next 90 days), plus every overdue one."""
    start = start or _today()
    end = end or start + timedelta(days=90)
    if end < start:
        raise HTTPException(422, "end is before start")
    return [ActionOut.of(a) for a in await svc.calendar(db, start, end, department)]


@router.get("/export", dependencies=[RequireComplianceOfficer])
async def export_board(start: date | None = None, end: date | None = None,
                       fmt: Literal["xlsx", "pdf"] = Query("xlsx", alias="format"),
                       db: AsyncSession = Depends(get_db)) -> Response:
    """Board report: open, overdue and awaiting verification now; verified within the period."""
    end = end or _today()
    start = start or end - timedelta(days=90)
    sections = await svc.board_rows(db, start, end)
    name = f"remediation_{start:%Y%m%d}_{end:%Y%m%d}.{fmt}"
    if fmt == "pdf":
        return Response(export_service.export_board_pdf(sections, start, end), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})
    return Response(export_service.export_board_xlsx(sections, start, end),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/owners", response_model=list[dict], dependencies=[RequireViewer])
async def owners(db: AsyncSession = Depends(get_db)) -> list[dict]:
    """Active people who can own an action: id and name only (the user list itself is admin-only)."""
    rows = (await db.execute(select(User.id, User.name).where(User.is_active.is_(True)).order_by(User.name))).all()
    return [{"id": str(i), "name": n} for i, n in rows]


@router.post("/backfill", response_model=dict)
async def backfill(db: AsyncSession = Depends(get_db), principal: Principal = RequireAnalyst) -> dict:
    """Create actions for items approved before tracking existed."""
    require_person(principal)
    return {"created": await svc.backfill(db, created_by=principal.name)}


@router.post("/flag-due", response_model=dict, dependencies=[RequireAnalyst])
async def flag_due(db: AsyncSession = Depends(get_db)) -> dict:
    """Run the daily reminder pass now (the Celery beat job runs it every morning)."""
    return await svc.flag_due(db)


@router.post("/sync", response_model=dict, dependencies=[RequireAnalyst])
async def sync(db: AsyncSession = Depends(get_db)) -> dict:
    """Pull the status of mirrored Jira/Asana issues now (also a daily job)."""
    return await svc.sync_external(db)


@router.get("/", response_model=Page[ActionOut], dependencies=[RequireViewer])
async def list_actions(
    status: Literal["open", "in_progress", "implemented", "verified", "cancelled", "active"] | None = "active",
    department: str | None = None,
    owner_id: uuid.UUID | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> Page[ActionOut]:
    """``active`` (default): open, in progress, or implemented and awaiting verification."""
    base = select(RemediationAction)
    if status == "active":
        base = base.where(RemediationAction.status.in_(
            [ActionStatus.open, ActionStatus.in_progress, ActionStatus.implemented]))
    elif status:
        base = base.where(RemediationAction.status == ActionStatus(status))
    if department:
        base = base.where(RemediationAction.department == department)
    if owner_id:
        base = base.where(RemediationAction.owner_id == owner_id)
    total = (await db.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    q = svc.action_query().where(RemediationAction.id.in_(select(base.subquery().c.id)))
    rows = (await db.execute(q.order_by(RemediationAction.due_date.nulls_last(), RemediationAction.id)
                             .offset((page - 1) * page_size).limit(page_size))).scalars().all()
    return Page(items=[ActionOut.of(a) for a in rows], total=total, page=page, page_size=page_size,
                pages=max(1, math.ceil(total / page_size)))


# ── one action ────────────────────────────────────────────────────────────────

@router.get("/{action_id}", response_model=ActionOut, dependencies=[RequireViewer])
async def get_action(action_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> ActionOut:
    return ActionOut.of(await _get(db, action_id))


@router.patch("/{action_id}", response_model=ActionOut)
async def patch_action(action_id: uuid.UUID, body: ActionPatch, db: AsyncSession = Depends(get_db),
                       principal: Principal = RequireAnalyst) -> ActionOut:
    require_person(principal)
    a = await _get(db, action_id)
    owner_name = None
    if body.owner_id is not None:
        user = await db.get(User, body.owner_id)
        if user is None or not user.is_active:
            raise HTTPException(422, "owner must be an active user")
        owner_name = user.name
    try:
        await svc.update(db, a, _actor(principal), title=body.title, description=body.description,
                         owner_id=body.owner_id, owner=owner_name, department=body.department,
                         due_date=body.due_date, confirm_due_date=body.confirm_due_date, rationale=body.rationale,
                         clear_owner=body.clear_owner)
    except svc.RemediationError as e:
        raise _refused(e) from None
    return await _reload(db, action_id)


@router.post("/{action_id}/split", response_model=list[ActionOut])
async def split_action(action_id: uuid.UUID, body: SplitIn, db: AsyncSession = Depends(get_db),
                       principal: Principal = RequireAnalyst) -> list[ActionOut]:
    require_person(principal)
    a = await _get(db, action_id)
    try:
        parts = await svc.split(db, a, _actor(principal), body.titles)
    except svc.RemediationError as e:
        raise _refused(e) from None
    ids = [p.id for p in parts]
    await db.flush()
    db.expire_all()
    return [ActionOut.of(await _get(db, i)) for i in ids]


@router.post("/{action_id}/status", response_model=ActionOut)
async def set_status(action_id: uuid.UUID, body: StatusIn, db: AsyncSession = Depends(get_db),
                     principal: Principal = RequireAnalyst) -> ActionOut:
    require_person(principal)
    a = await _get(db, action_id)
    try:
        await svc.transition(db, a, ActionStatus(body.status), _actor(principal), body.note)
    except svc.RemediationError as e:
        raise _refused(e) from None
    return await _reload(db, action_id)


@router.post("/{action_id}/evidence", response_model=ActionOut, status_code=201)
async def upload_evidence(action_id: uuid.UUID, file: UploadFile = File(...), note: str | None = Form(None),
                          db: AsyncSession = Depends(get_db), principal: Principal = RequireAnalyst) -> ActionOut:
    require_person(principal)
    a = await _get(db, action_id)
    content = await file.read(settings.max_upload_bytes + 1)
    try:
        await svc.add_evidence(db, a, _actor(principal), filename=file.filename or "evidence", content=content,
                               content_type=file.content_type, note=note)
    except svc.RemediationError as e:
        raise HTTPException(413 if "too large" in str(e) else 422, str(e)) from None
    return await _reload(db, action_id)


@router.get("/{action_id}/evidence/{evidence_id}", dependencies=[RequireViewer])
async def download_evidence(action_id: uuid.UUID, evidence_id: uuid.UUID,
                            db: AsyncSession = Depends(get_db)) -> FileResponse:
    a = await _get(db, action_id)
    ev = next((e for e in a.evidence if e.id == evidence_id), None)
    if ev is None or not Path(ev.path).is_file():
        raise HTTPException(404, "Evidence not found")
    return FileResponse(ev.path, filename=ev.filename, media_type=ev.content_type or "application/octet-stream")


@router.post("/{action_id}/push", response_model=ActionOut)
async def push_action(action_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                      principal: Principal = RequireAnalyst) -> ActionOut:
    require_person(principal)
    a = await _get(db, action_id)
    try:
        await svc.push_external(db, a, _actor(principal))
    except svc.RemediationError as e:
        raise HTTPException(400, str(e)) from None
    return await _reload(db, action_id)

