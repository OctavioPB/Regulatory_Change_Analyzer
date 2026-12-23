"""Applicability triage (ADR-001): suggest, decide, and gate impact mapping on the decision.

The suggestion is deterministic and explained, never a decision. Its bias is deliberate: when the signals
are weak or mixed it suggests ``applies``, because the cost of a wrongly dropped change is far higher than
the cost of a triage click (the eval target is recall >= 0.95 on "applies"). It suggests
``not_applicable`` only on a positive reason: the document's jurisdiction is not in the profile, or the
entities it addresses are all outside the profile and none of the profile's domains is touched.

Flow:
- ``ensure_assessment`` creates the row for a document (on mapping, see ``impact_service.map_all_pending``).
  With **no institution profile** triage is off: the row is created as ``applies``, signed by the system,
  with that reason, so nothing silently changes for a deployment that has not set one up.
- A document that already had impact alerts before triage existed is recorded as ``applies`` too.
- Every decision and every profile version is written to the audit log.
"""
from __future__ import annotations

import json
import logging
import re
import statistics
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.mapping.rules_engine import apply_rules
from src.models.applicability import (
    MAPPED_DECISIONS,
    Applicability,
    ApplicabilityAssessment,
    Decision,
    InstitutionProfile,
)
from src.models.audit import AuditLog
from src.models.document import RegulatoryChange, RegulatoryDocument
from src.models.impact import ImpactAlert

logger = logging.getLogger(__name__)

SYSTEM = "system"

# Where a document comes from says which jurisdiction it belongs to
SOURCE_JURISDICTION = {"CNBV": "MX", "DOF": "MX", "SEC": "US"}
JURISDICTIONS = ("MX", "US")

# Entity types an institution can be, and the words a regulatory text uses to address them
ENTITY_TYPES: dict[str, tuple[str, ...]] = {
    "banco_multiple": (r"instituci(?:ón|ones) de banca múltiple", r"\bbanca múltiple\b",
                       r"instituci(?:ón|ones) de crédito", r"\bLey de Instituciones de Crédito\b"),
    "banca_desarrollo": (r"\bbanca de desarrollo\b", r"instituci(?:ón|ones) de banca de desarrollo"),
    "sofom": (r"\bSOFOM(?:ES|s)?\b", r"sociedad(?:es)? financieras? de objeto múltiple"),
    "itf": (r"\bITF\b", r"instituci(?:ón|ones) de tecnología financiera", r"fondos? de pago electrónico",
            r"financiamiento colectivo", r"\bLey (?:Fintech|para Regular las Instituciones de Tecnología)"),
    "casa_de_bolsa": (r"\bcasas? de bolsa\b", r"\bLey del Mercado de Valores\b", r"intermediari[oa]s? del mercado"),
    "fondo_de_inversion": (r"fondos? de inversión", r"sociedades? operadoras? de fondos"),
    "aseguradora": (r"instituci(?:ón|ones) de seguros", r"\baseguradoras?\b", r"instituci(?:ón|ones) de fianzas"),
    "afore": (r"\bAFORES?\b", r"administradoras? de fondos para el retiro", r"\bSIEFORES?\b"),
    "sector_popular": (r"sociedades? cooperativas? de ahorro y préstamo", r"\bSOCAPS?\b", r"\bSOFIPOS?\b",
                       r"sociedades? financieras? populares"),
    "organizacion_auxiliar": (r"almacenes generales de depósito", r"organizaciones? auxiliares? del crédito",
                              r"\bLey General de Organizaciones y Actividades Auxiliares del Crédito\b"),
    "broker_dealer": (r"\bbroker-dealers?\b", r"\bbrokers? (?:and|or) dealers?\b"),
    "investment_adviser": (r"\binvestment advis[eo]rs?\b",),
    "investment_company": (r"\binvestment compan(?:y|ies)\b", r"\bmutual funds?\b", r"\bfund names?\b"),
    "issuer": (r"\bissuers?\b", r"\bemisoras?\b", r"\bpublic companies\b"),
}
# Words that address every financial entity: never a reason for "not applicable"
ALL_ENTITIES = (r"entidades financieras", r"sistema financiero", r"\bfinancial institutions\b",
                r"Ley Federal para la Prevención e Identificación de Operaciones con Recursos de Procedencia Ilícita",
                r"\bLFPIORPI\b")

_ENTITY_RX = {k: [re.compile(p, re.IGNORECASE) for p in v] for k, v in ENTITY_TYPES.items()}
_ALL_RX = [re.compile(p, re.IGNORECASE) for p in ALL_ENTITIES]


@dataclass(frozen=True)
class ProfileView:
    """What the suggestion needs from a profile (pure, testable without a database)."""
    entity_types: frozenset[str]
    jurisdictions: frozenset[str]
    rule_ids: frozenset[str]
    version: int | None = None

    @classmethod
    def of(cls, p: InstitutionProfile) -> ProfileView:
        return cls(frozenset(p.entity_types or ()), frozenset(p.jurisdictions or ()),
                   frozenset(p.rule_ids or ()), p.version)


@dataclass(frozen=True)
class Suggestion:
    applicability: Applicability
    reasons: list[dict]


def _reason(kind: str, detail: str) -> dict:
    return {"kind": kind, "detail": detail}


def entities_addressed(text: str) -> tuple[set[str], bool]:
    """Entity types the text names, and whether it addresses all financial entities."""
    found = {k for k, rxs in _ENTITY_RX.items() if any(r.search(text) for r in rxs)}
    return found, any(r.search(text) for r in _ALL_RX)


def suggest(source: str, text: str, profile: ProfileView) -> Suggestion:
    """Suggest whether a document applies to the institution, with every reason that led there."""
    reasons: list[dict] = []
    jurisdiction = SOURCE_JURISDICTION.get((source or "").upper())
    if jurisdiction:
        if profile.jurisdictions and jurisdiction not in profile.jurisdictions:
            reasons.append(_reason("jurisdiction", f"{source} is a {jurisdiction} source; the profile covers "
                                                   f"{', '.join(sorted(profile.jurisdictions))}"))
            return Suggestion(Applicability.not_applicable, reasons)
        reasons.append(_reason("jurisdiction", f"{source} is a {jurisdiction} source, in the profile"))
    else:
        reasons.append(_reason("jurisdiction", f"unknown jurisdiction for source {source!r}"))

    rules = apply_rules(text)
    fired = {m.rule_id for m in rules}
    of_interest = sorted(fired & profile.rule_ids) if profile.rule_ids else sorted(fired)
    if fired:
        reasons.append(_reason("rule", "rules fired: " + ", ".join(sorted(fired))
                               + (f"; of interest: {', '.join(of_interest)}" if of_interest
                                  else "; none of them in the profile")))

    entities, everyone = entities_addressed(text)
    if everyone:
        reasons.append(_reason("entity", "addresses financial entities in general"))
        return Suggestion(Applicability.applies, reasons)
    ours = sorted(entities & profile.entity_types)
    others = sorted(entities - profile.entity_types)
    if ours:
        reasons.append(_reason("entity", "addresses " + ", ".join(ours) + " (in the profile)"
                               + (f"; also {', '.join(others)}" if others else "")))
        return Suggestion(Applicability.applies, reasons)
    if others:
        reasons.append(_reason("entity", "addresses " + ", ".join(others) + ", none in the profile"))
        if of_interest:
            reasons.append(_reason("default", "but touches a domain of the profile: review the scope"))
            return Suggestion(Applicability.partially_applies, reasons)
        return Suggestion(Applicability.not_applicable, reasons)
    if fired and not of_interest:
        reasons.append(_reason("default", "no entity named; only domains outside the profile: review the scope"))
        return Suggestion(Applicability.partially_applies, reasons)
    reasons.append(_reason("default", "no entity named: applies unless a person decides otherwise"))
    return Suggestion(Applicability.applies, reasons)


def document_text(doc: RegulatoryDocument, changes: list[RegulatoryChange]) -> str:
    parts = [doc.title or ""]
    parts += [c.summary or "" for c in changes]
    parts += [c.new_text or "" for c in changes]
    if not changes:
        parts.append((doc.raw_text or "")[:20000])
    return "\n".join(parts)


# ── profile ───────────────────────────────────────────────────────────────────

async def get_profile(db: AsyncSession) -> InstitutionProfile | None:
    return (await db.execute(select(InstitutionProfile).limit(1))).scalar_one_or_none()


PROFILE_FIELDS = ("name", "entity_types", "jurisdictions", "licences", "products", "rule_ids")


async def save_profile(db: AsyncSession, data: dict, *, actor: str, user_id: uuid.UUID | None,
                       name: str) -> InstitutionProfile:
    """Create or replace the profile, bump its version, audit the full content, and re-suggest every
    pending assessment (a decided one keeps its decision)."""
    profile = await get_profile(db)
    if profile is None:
        profile = InstitutionProfile(version=1, **{k: data[k] for k in PROFILE_FIELDS})
        db.add(profile)
    else:
        for k in PROFILE_FIELDS:
            setattr(profile, k, data[k])
        profile.version = (profile.version or 0) + 1
    profile.updated_by_id, profile.updated_by = user_id, name
    profile.updated_at = datetime.now(timezone.utc)   # set here: a server onupdate can't be read async
    await db.flush()
    db.add(AuditLog(actor=actor, action="institution_profile_saved", entity_type="InstitutionProfile",
                    entity_id=str(profile.id),
                    detail=json.dumps({"version": profile.version, **{k: data[k] for k in PROFILE_FIELDS}},
                                      ensure_ascii=False)))
    await resuggest_pending(db, profile)
    return profile


# ── assessments ───────────────────────────────────────────────────────────────

async def _changes(db: AsyncSession, document_id: uuid.UUID) -> list[RegulatoryChange]:
    return list((await db.execute(
        select(RegulatoryChange).where(RegulatoryChange.document_id == document_id))).scalars())


async def ensure_assessment(db: AsyncSession, doc: RegulatoryDocument,
                            profile: InstitutionProfile | None = None) -> ApplicabilityAssessment:
    existing = (await db.execute(select(ApplicabilityAssessment).where(
        ApplicabilityAssessment.document_id == doc.id))).scalar_one_or_none()
    if existing is not None:
        return existing
    if profile is None:
        profile = await get_profile(db)
    now = datetime.now(timezone.utc)
    had_alerts = (await db.execute(select(exists().where(ImpactAlert.document_id == doc.id)))).scalar()
    if profile is None:
        a = ApplicabilityAssessment(
            document_id=doc.id, suggestion=Applicability.applies, profile_version=None,
            reasons=[_reason("profile", "no institution profile: triage is off, every document applies")],
            decision=Decision.applies, rationale="No institution profile configured: triage off.",
            decided_by=SYSTEM, decided_at=now)
    else:
        s = suggest(doc.source, document_text(doc, await _changes(db, doc.id)), ProfileView.of(profile))
        a = ApplicabilityAssessment(document_id=doc.id, suggestion=s.applicability, reasons=s.reasons,
                                    profile_version=profile.version, decision=Decision.pending)
        if had_alerts:
            a.decision, a.decided_by, a.decided_at = Decision.applies, SYSTEM, now
            a.rationale = "Mapped to contracts before applicability triage existed."
    db.add(a)
    await db.flush()
    db.add(AuditLog(actor=SYSTEM, action="applicability_suggested", entity_type="ApplicabilityAssessment",
                    entity_id=str(a.id), detail=json.dumps(
                        {"document_id": str(doc.id), "suggestion": a.suggestion.value, "decision": a.decision.value,
                         "profile_version": a.profile_version, "reasons": a.reasons}, ensure_ascii=False)))
    return a


async def resuggest_pending(db: AsyncSession, profile: InstitutionProfile) -> int:
    rows = (await db.execute(select(ApplicabilityAssessment).where(
        ApplicabilityAssessment.decision == Decision.pending))).scalars().all()
    view = ProfileView.of(profile)
    for a in rows:
        doc = await db.get(RegulatoryDocument, a.document_id)
        s = suggest(doc.source, document_text(doc, await _changes(db, doc.id)), view)
        a.suggestion, a.reasons, a.profile_version = s.applicability, s.reasons, profile.version
    return len(rows)


class DecisionError(ValueError):
    """A decision that the rules refuse (missing rationale, analyst overriding, ...)."""


def check_decision(a: ApplicabilityAssessment, decision: Decision, rationale: str | None,
                   scope_note: str | None, *, is_officer: bool) -> None:
    """The rules of ADR-001, in one place:
    - pending is not a decision (use reopen);
    - a rationale is required for not_applicable and whenever the decision differs from the suggestion;
    - partially_applies needs a scope note (which products, which entities);
    - an analyst decides once; changing a decision already made needs a compliance officer."""
    rationale = (rationale or "").strip()
    if decision == Decision.pending:
        raise DecisionError("pending is not a decision: reopen the assessment instead")
    if (decision == Decision.not_applicable or decision.value != a.suggestion.value) and len(rationale) < 10:
        raise DecisionError("a rationale of at least 10 characters is required when the decision is "
                            "not_applicable or differs from the suggestion")
    if decision == Decision.partially_applies and not (scope_note or "").strip():
        raise DecisionError("partially_applies needs a scope note: which products or entities")
    if a.decision != Decision.pending and not is_officer:
        raise DecisionError("this document was already decided: only a compliance officer can override")
    if a.decision != Decision.pending and len(rationale) < 10:
        raise DecisionError("an override needs a rationale of at least 10 characters")


async def decide(db: AsyncSession, a: ApplicabilityAssessment, decision: Decision, *, rationale: str | None,
                 scope_note: str | None, actor: str, user_id: uuid.UUID | None, name: str,
                 is_officer: bool) -> bool:
    """Record a decision. Returns True when the document must now be mapped to contracts."""
    check_decision(a, decision, rationale, scope_note, is_officer=is_officer)
    previous = a.decision
    a.decision = decision
    a.rationale = (rationale or "").strip() or None
    a.scope_note = ((scope_note or "").strip() or None) if decision == Decision.partially_applies else None
    a.decided_by_id, a.decided_by, a.decided_at = user_id, name, datetime.now(timezone.utc)
    action = "applicability_overridden" if previous != Decision.pending else "applicability_decided"
    db.add(AuditLog(actor=actor, action=action, entity_type="ApplicabilityAssessment", entity_id=str(a.id),
                    detail=json.dumps({"document_id": str(a.document_id), "from": previous.value,
                                       "to": decision.value, "suggestion": a.suggestion.value,
                                       "rationale": a.rationale, "scope_note": a.scope_note}, ensure_ascii=False)))
    return decision in MAPPED_DECISIONS and previous not in MAPPED_DECISIONS


async def reopen(db: AsyncSession, a: ApplicabilityAssessment, *, rationale: str, actor: str) -> None:
    if a.decision == Decision.pending:
        raise DecisionError("the assessment is already pending")
    if len((rationale or "").strip()) < 10:
        raise DecisionError("reopening needs a rationale of at least 10 characters")
    previous = a.decision
    a.decision, a.decided_by_id, a.decided_by, a.decided_at = Decision.pending, None, None, None
    a.rationale, a.scope_note = None, None
    db.add(AuditLog(actor=actor, action="applicability_reopened", entity_type="ApplicabilityAssessment",
                    entity_id=str(a.id), detail=json.dumps({"document_id": str(a.document_id),
                                                            "from": previous.value, "rationale": rationale.strip()},
                                                           ensure_ascii=False)))


async def stats(db: AsyncSession) -> dict:
    """ADR-001 product metrics: backlog, median hours to decision, share of suggestions overridden."""
    rows = (await db.execute(select(ApplicabilityAssessment))).scalars().all()
    by_person = [a for a in rows if a.decision != Decision.pending and a.decided_by != SYSTEM]
    hours = [(a.decided_at - a.created_at).total_seconds() / 3600 for a in by_person
             if a.decided_at and a.created_at]
    differ = [a for a in by_person if a.decision.value != a.suggestion.value]
    counts = dict((await db.execute(select(ApplicabilityAssessment.decision, func.count())
                                    .group_by(ApplicabilityAssessment.decision))).all())
    return {"pending": counts.get(Decision.pending, 0),
            "by_decision": {d.value: counts.get(d, 0) for d in Decision},
            "decided_by_people": len(by_person),
            "median_hours_to_decision": round(statistics.median(hours), 2) if hours else None,
            "override_share": round(len(differ) / len(by_person), 3) if by_person else None}


async def mappable_document_ids(db: AsyncSession) -> list[uuid.UUID]:
    """Documents with changes and no alert yet whose decision lets them be mapped. Creates the missing
    assessments on the way (a document seen for the first time gets its suggestion here)."""
    profile = await get_profile(db)
    candidates = (await db.execute(
        select(RegulatoryDocument)
        .where(exists().where(RegulatoryChange.document_id == RegulatoryDocument.id))
        .where(~exists().where(ImpactAlert.document_id == RegulatoryDocument.id))
    )).scalars().all()
    out = []
    for doc in candidates:
        a = await ensure_assessment(db, doc, profile)
        if a.decision in MAPPED_DECISIONS:
            out.append(doc.id)
    return out
