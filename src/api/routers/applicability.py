"""Applicability triage (ADR-001): the institution profile, the triage inbox, and decisions.

- Profile: anyone can read it; only a compliance officer can change it (signed, audited, versioned).
- Decide: an analyst decides a pending document; changing a decision already made is an override and
  needs a compliance officer. Every decision is signed by a person and audited.
- A decision that makes a document mappable starts impact mapping in the background.
"""
import math
import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.api.background import run_with_session
from src.api.schemas import Page
from src.auth.dependencies import (
    Principal,
    RequireAnalyst,
    RequireComplianceOfficer,
    RequireViewer,
    require_person,
)
from src.auth.roles import Role, has_role
from src.database import get_db
from src.mapping.rules_engine import rule_catalog
from src.models.applicability import ApplicabilityAssessment, Decision
from src.services import applicability_service as svc

router = APIRouter(prefix="/applicability", tags=["applicability"])

Jurisdiction = Literal["MX", "US"]


class ProfileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=2, max_length=200)
    entity_types: list[str] = Field(min_length=1)
    jurisdictions: list[Jurisdiction] = Field(min_length=1)
    licences: list[str] = []
    products: list[str] = []
    rule_ids: list[str] = []


class ProfileOut(ProfileIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    version: int
    updated_by: str | None
    updated_at: datetime


class OptionsOut(BaseModel):
    entity_types: list[str]
    jurisdictions: list[str]
    rules: list[dict]


class AssessmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    document_source: str
    document_url: str | None
    publication_date: datetime | None
    suggestion: str
    reasons: list[dict]
    profile_version: int | None
    decision: str
    rationale: str | None
    scope_note: str | None
    decided_by: str | None
    decided_at: datetime | None
    created_at: datetime

    @classmethod
    def of(cls, a: ApplicabilityAssessment) -> "AssessmentOut":
        d = a.document
        return cls(id=a.id, document_id=a.document_id, document_title=d.title, document_source=d.source,
                   document_url=d.url, publication_date=d.publication_date, suggestion=a.suggestion.value,
                   reasons=a.reasons or [], profile_version=a.profile_version, decision=a.decision.value,
                   rationale=a.rationale, scope_note=a.scope_note, decided_by=a.decided_by,
                   decided_at=a.decided_at, created_at=a.created_at)


class DecideIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["applies", "partially_applies", "not_applicable"]
    rationale: str | None = Field(default=None, max_length=4000)
    scope_note: str | None = Field(default=None, max_length=2000)


class BatchDecideIn(DecideIn):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


class ReopenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rationale: str = Field(min_length=10, max_length=4000)


async def _map_pending(db: AsyncSession, background: BackgroundTasks) -> None:
    """Commit the decision first: the mapping job runs in its own session after the response."""
    from src.services.impact_service import map_all_pending
    await db.commit()
    background.add_task(run_with_session, "map-all-after-triage", map_all_pending)


# ── profile (static routes first) ─────────────────────────────────────────────

@router.get("/options", response_model=OptionsOut, dependencies=[RequireViewer])
async def options() -> OptionsOut:
    return OptionsOut(entity_types=sorted(svc.ENTITY_TYPES), jurisdictions=list(svc.JURISDICTIONS),
                      rules=rule_catalog())


@router.get("/profile", response_model=ProfileOut | None, dependencies=[RequireViewer])
async def get_profile(db: AsyncSession = Depends(get_db)) -> ProfileOut | None:
    p = await svc.get_profile(db)
    return ProfileOut.model_validate(p) if p else None


@router.put("/profile", response_model=ProfileOut)
async def put_profile(body: ProfileIn, db: AsyncSession = Depends(get_db),
                      principal: Principal = RequireComplianceOfficer) -> ProfileOut:
    require_person(principal)
    unknown = set(body.entity_types) - set(svc.ENTITY_TYPES)
    if unknown:
        raise HTTPException(422, f"unknown entity types: {', '.join(sorted(unknown))}")
    bad_rules = set(body.rule_ids) - {r["id"] for r in rule_catalog()}
    if bad_rules:
        raise HTTPException(422, f"unknown rules: {', '.join(sorted(bad_rules))}")
    p = await svc.save_profile(db, body.model_dump(), actor=principal.actor, user_id=principal.user_id,
                               name=principal.name)
    return ProfileOut.model_validate(p)


@router.get("/stats", response_model=dict, dependencies=[RequireViewer])
async def stats(db: AsyncSession = Depends(get_db)) -> dict:
    return await svc.stats(db)


@router.post("/batch", response_model=dict)
async def batch_decide(body: BatchDecideIn, background: BackgroundTasks, db: AsyncSession = Depends(get_db),
                       principal: Principal = RequireAnalyst) -> dict:
    """Apply one decision to many documents: all or nothing, so a refused one refuses the batch."""
    require_person(principal)
    rows = (await db.execute(select(ApplicabilityAssessment).where(
        ApplicabilityAssessment.id.in_(body.ids)))).scalars().all()
    if len(rows) != len(set(body.ids)):
        raise HTTPException(404, "one or more assessments not found")
    officer = has_role(principal.role, Role.compliance_officer)
    decision = Decision(body.decision)
    for a in rows:
        try:
            svc.check_decision(a, decision, body.rationale, body.scope_note, is_officer=officer)
        except svc.DecisionError as e:
            raise HTTPException(422, f"{a.id}: {e}") from None
    mapped = 0
    for a in rows:
        mapped += await svc.decide(db, a, decision, rationale=body.rationale, scope_note=body.scope_note,
                                   actor=principal.actor, user_id=principal.user_id, name=principal.name,
                                   is_officer=officer)
    if mapped:
        await _map_pending(db, background)
    return {"decided": len(rows), "to_map": mapped}


@router.get("/", response_model=Page[AssessmentOut], dependencies=[RequireViewer])
async def list_assessments(
    decision: Literal["pending", "applies", "partially_applies", "not_applicable"] | None = "pending",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> Page[AssessmentOut]:
    """The triage inbox: pending by default, oldest first so nothing waits forever."""
    base = select(ApplicabilityAssessment)
    if decision:
        base = base.where(ApplicabilityAssessment.decision == Decision(decision))
    total = (await db.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    order = (ApplicabilityAssessment.created_at.asc() if decision == "pending"
             else ApplicabilityAssessment.updated_at.desc())
    rows = (await db.execute(base.options(selectinload(ApplicabilityAssessment.document))
                             .order_by(order, ApplicabilityAssessment.id)
                             .offset((page - 1) * page_size).limit(page_size))).scalars().all()
    return Page(items=[AssessmentOut.of(a) for a in rows], total=total, page=page, page_size=page_size,
                pages=max(1, math.ceil(total / page_size)))


# ── one assessment ────────────────────────────────────────────────────────────

async def _get(db: AsyncSession, assessment_id: uuid.UUID) -> ApplicabilityAssessment:
    a = (await db.execute(select(ApplicabilityAssessment)
                          .options(selectinload(ApplicabilityAssessment.document))
                          .where(ApplicabilityAssessment.id == assessment_id))).scalar_one_or_none()
    if a is None:
        raise HTTPException(404, "Assessment not found")
    return a


@router.get("/{assessment_id}", response_model=AssessmentOut, dependencies=[RequireViewer])
async def get_assessment(assessment_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> AssessmentOut:
    return AssessmentOut.of(await _get(db, assessment_id))


@router.post("/{assessment_id}/decide", response_model=AssessmentOut)
async def decide(assessment_id: uuid.UUID, body: DecideIn, background: BackgroundTasks,
                 db: AsyncSession = Depends(get_db), principal: Principal = RequireAnalyst) -> AssessmentOut:
    require_person(principal)
    a = await _get(db, assessment_id)
    try:
        to_map = await svc.decide(db, a, Decision(body.decision), rationale=body.rationale,
                                  scope_note=body.scope_note, actor=principal.actor, user_id=principal.user_id,
                                  name=principal.name,
                                  is_officer=has_role(principal.role, Role.compliance_officer))
    except svc.DecisionError as e:
        raise HTTPException(422, str(e)) from None
    if to_map:
        await _map_pending(db, background)
    await db.flush()
    return AssessmentOut.of(a)


@router.post("/{assessment_id}/reopen", response_model=AssessmentOut)
async def reopen(assessment_id: uuid.UUID, body: ReopenIn, db: AsyncSession = Depends(get_db),
                 principal: Principal = RequireComplianceOfficer) -> AssessmentOut:
    """Send a decided document back to the inbox. Alerts already created stay: reopening only stops
    future mapping of a document that has none."""
    require_person(principal)
    a = await _get(db, assessment_id)
    try:
        await svc.reopen(db, a, rationale=body.rationale, actor=principal.actor)
    except svc.DecisionError as e:
        raise HTTPException(422, str(e)) from None
    await db.flush()
    return AssessmentOut.of(a)
