"""Implementation tracking (ADR-002): actions, due dates from the source, four-eyes closure, reminders.

Rules, all enforced here (the router only maps errors to HTTP):
- An approved or modified impact item gets one action (idempotent); the analyst can split it.
- The due date is first a **proposal** taken from the source (transitorios, SEC DATES) with its verbatim
  sentence, or 30 days before entry into force (ADR-002 open question 1). A person confirms it.
- Changing a confirmed due date is an extension: compliance officer only, with a rationale (question 3).
- ``implemented`` needs at least one evidence file. ``verified`` must be set by a person who is neither the
  owner nor the one who marked it implemented. ``verified`` and ``cancelled`` are final.
- Every change is written to the audit log.
"""
from __future__ import annotations

import hashlib
import json
import re
import statistics
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.config import settings
from src.models.audit import AuditLog
from src.models.contract import Contract
from src.models.document import RegulatoryChange, RegulatoryDocument
from src.models.impact import ApprovalStatus, ImpactItem
from src.models.remediation import ActionStatus, DueDateSource, RemediationAction, RemediationEvidence
from src.nlp import deadlines as dl

DUE_SOON_DAYS = 15
LEAD_DAYS = 30
OPEN_STATES = (ActionStatus.open, ActionStatus.in_progress)
FINAL_STATES = (ActionStatus.verified, ActionStatus.cancelled)
EVIDENCE_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".pptx", ".csv", ".txt", ".png", ".jpg", ".jpeg", ".eml",
                       ".msg", ".zip"}

_CHANGE_TYPE_DEPT = {"new_requirement": "Compliance", "limit_modification": "Risk", "repeal": "Legal",
                     "clarification": "Legal", "deadline": "Compliance", "other": "Compliance"}

_TRANSITIONS: dict[ActionStatus, set[ActionStatus]] = {
    ActionStatus.open: {ActionStatus.in_progress, ActionStatus.implemented, ActionStatus.cancelled},
    ActionStatus.in_progress: {ActionStatus.open, ActionStatus.implemented, ActionStatus.cancelled},
    ActionStatus.implemented: {ActionStatus.verified, ActionStatus.in_progress, ActionStatus.cancelled},
    ActionStatus.verified: set(),
    ActionStatus.cancelled: set(),
}


class RemediationError(ValueError):
    """A change the ADR-002 rules refuse."""


@dataclass(frozen=True)
class Actor:
    """Who is acting: a named person (decisions are signed)."""
    actor: str
    user_id: uuid.UUID | None
    name: str
    is_officer: bool = False


def _audit(db: AsyncSession, who: Actor | str, action: str, a: RemediationAction, **detail) -> None:
    db.add(AuditLog(actor=who if isinstance(who, str) else who.actor, action=action,
                    entity_type="RemediationAction", entity_id=str(a.id),
                    detail=json.dumps(detail, ensure_ascii=False, default=str) if detail else None))


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ── due dates from the source ─────────────────────────────────────────────────

_TRANSITORIOS_IN_TEXT = re.compile(r"(?m)^\s*(?:ART[ÍI]CULOS?\s+)?TRANSITORIOS?\s*\.?\s*$", re.I)


def source_deadlines(doc: RegulatoryDocument) -> list[dl.Deadline]:
    """Deadlines stated by a document: the stored decree transitorios (federal laws), the Federal Register
    DATES section, or the transitorios at the end of a circular's own text."""
    published = (doc.publication_date or doc.fetched_at or _now()).date()
    if doc.transitory_text:
        return dl.extract_mx(doc.transitory_text, published)
    raw = doc.raw_text or ""
    if (dates := dl.fr_dates_section(raw)) is not None:
        return dl.extract_fr_dates(dates)
    if (m := _TRANSITORIOS_IN_TEXT.search(raw)) is not None:
        return dl.extract_mx(dl.transitorios(raw[m.start():]), published)
    return []


async def _department(db: AsyncSession, item: ImpactItem, change: RegulatoryChange | None) -> str:
    if item.impact_type == "contract":
        area = (await db.execute(select(Contract.area).where(Contract.name == item.affected_name))).scalar()
        if area:
            stripped = area.strip().title()
            return {"Aml": "AML", "It": "IT"}.get(stripped, stripped)
    ct = change.change_type.value if change and change.change_type else "other"
    return _CHANGE_TYPE_DEPT.get(ct, "Compliance")


async def create_for_item(db: AsyncSession, item: ImpactItem, *, created_by: str) -> RemediationAction | None:
    """One action for an approved or modified item; None if it already has one or is not approved."""
    if item.approval_status not in (ApprovalStatus.approved, ApprovalStatus.modified):
        return None
    if (await db.execute(select(RemediationAction.id).where(RemediationAction.impact_item_id == item.id))).first():
        return None
    change = await db.get(RegulatoryChange, item.change_id)
    doc = await db.get(RegulatoryDocument, change.document_id) if change else None
    due, source, quote = dl.due_date_proposal(source_deadlines(doc) if doc else [], lead_days=LEAD_DAYS)
    description = item.suggestion
    if item.approval_status == ApprovalStatus.modified and item.reviewer_notes:
        description = f"{item.suggestion}\n\nReviewer: {item.reviewer_notes}"
    a = RemediationAction(
        impact_item_id=item.id, title=f"{item.affected_name}: {item.suggestion}"[:500], description=description,
        department=await _department(db, item, change), due_date=due, due_date_source=DueDateSource(source),
        due_date_quote=quote or None, due_date_confirmed=False, status=ActionStatus.open, created_by=created_by)
    db.add(a)
    await db.flush()
    _audit(db, created_by, "action_created", a, impact_item_id=str(item.id), due_date=due,
           due_date_source=source, due_date_quote=quote or None)
    return a


async def backfill(db: AsyncSession, *, created_by: str = "system") -> int:
    """Actions for items approved before ADR-002 existed. Idempotent."""
    items = (await db.execute(select(ImpactItem).where(
        ImpactItem.approval_status.in_([ApprovalStatus.approved, ApprovalStatus.modified])))).scalars().all()
    n = 0
    for item in items:
        n += await create_for_item(db, item, created_by=created_by) is not None
    return n


# ── edits ─────────────────────────────────────────────────────────────────────

def _check_open(a: RemediationAction) -> None:
    if a.status in FINAL_STATES:
        raise RemediationError(f"the action is {a.status.value}: it can no longer change")


async def update(db: AsyncSession, a: RemediationAction, who: Actor, *, title: str | None = None,
                 description: str | None = None, owner_id: uuid.UUID | None = None, owner: str | None = None,
                 department: str | None = None, due_date: date | None = None, confirm_due_date: bool = False,
                 rationale: str | None = None, clear_owner: bool = False) -> RemediationAction:
    _check_open(a)
    changes: dict = {}
    if title is not None and title.strip() and title != a.title:
        changes["title"] = (a.title, title.strip())
        a.title = title.strip()[:500]
    if description is not None and description != a.description:
        changes["description"] = "changed"
        a.description = description
    if clear_owner:
        changes["owner"] = (a.owner, None)
        a.owner_id, a.owner = None, None
    elif owner_id is not None or owner:
        changes["owner"] = (a.owner, owner)
        a.owner_id, a.owner = owner_id, owner
    if department is not None and department != a.department:
        changes["department"] = (a.department, department)
        a.department = department
    if due_date is not None and due_date != a.due_date:
        if a.due_date_confirmed:
            if not who.is_officer:
                raise RemediationError("the due date was confirmed: only a compliance officer can extend it")
            if len((rationale or "").strip()) < 10:
                raise RemediationError("changing a confirmed due date needs a rationale of at least 10 characters")
            _audit(db, who, "action_due_date_extended", a, old=a.due_date, new=due_date, rationale=rationale.strip())
        else:
            changes["due_date"] = (a.due_date, due_date)
            a.due_date_source, a.due_date_quote = DueDateSource.manual, None
        a.due_date = due_date
        a.due_date_confirmed, a.due_date_confirmed_by = True, who.name
        a.flag = None
    elif confirm_due_date and not a.due_date_confirmed:
        if a.due_date is None:
            raise RemediationError("there is no due date to confirm: set one")
        a.due_date_confirmed, a.due_date_confirmed_by = True, who.name
        changes["due_date_confirmed"] = (str(a.due_date), a.due_date_source.value)
    if changes:
        _audit(db, who, "action_updated", a, **{k: v for k, v in changes.items()})
    a.updated_at = _now()
    return a


async def split(db: AsyncSession, a: RemediationAction, who: Actor, titles: list[str]) -> list[RemediationAction]:
    """Split one action into several; the original keeps the first title and the others copy its fields."""
    _check_open(a)
    titles = [t.strip() for t in titles if t.strip()]
    if len(titles) < 2:
        raise RemediationError("a split needs at least two titles")
    old = a.title
    a.title = titles[0][:500]
    out = [a]
    for t in titles[1:]:
        b = RemediationAction(
            impact_item_id=a.impact_item_id, control_id=a.control_id, obligation_id=a.obligation_id, title=t[:500], description=a.description, owner_id=a.owner_id,
            owner=a.owner, department=a.department, due_date=a.due_date, due_date_source=a.due_date_source,
            due_date_quote=a.due_date_quote, due_date_confirmed=a.due_date_confirmed,
            due_date_confirmed_by=a.due_date_confirmed_by, status=ActionStatus.open, split_from_id=a.id,
            created_by=who.name)
        db.add(b)
        out.append(b)
    await db.flush()
    _audit(db, who, "action_split", a, old_title=old, into=[str(x.id) for x in out])
    return out


async def transition(db: AsyncSession, a: RemediationAction, to: ActionStatus, who: Actor,
                     note: str | None = None) -> RemediationAction:
    if to not in _TRANSITIONS[a.status]:
        raise RemediationError(f"cannot go from {a.status.value} to {to.value}")
    note = (note or "").strip() or None
    if to == ActionStatus.implemented:
        if not a.evidence:
            raise RemediationError("implemented needs at least one evidence file")
        a.implemented_at, a.implemented_by_id, a.implemented_by = _now(), who.user_id, who.name
    elif to == ActionStatus.verified:
        if who.user_id is None:
            raise RemediationError("verification must be signed by a named person")
        if who.user_id in {a.owner_id, a.implemented_by_id}:
            raise RemediationError("four-eyes: the verifier must be neither the owner nor the implementer")
        a.verified_at, a.verified_by_id, a.verified_by = _now(), who.user_id, who.name
    elif to == ActionStatus.cancelled:
        if not who.is_officer:
            raise RemediationError("only a compliance officer can cancel an action")
        if not note or len(note) < 10:
            raise RemediationError("cancelling needs a rationale of at least 10 characters")
    elif a.status == ActionStatus.implemented and to == ActionStatus.in_progress:
        if not note:
            raise RemediationError("sending an action back needs a note saying what is missing")
        a.implemented_at, a.implemented_by_id, a.implemented_by = None, None, None
    previous = a.status
    a.status, a.status_note = to, note
    if to not in OPEN_STATES:
        a.flag = None
    a.updated_at = _now()
    _audit(db, who, f"action_{to.value}", a, previous=previous.value, note=note)
    return a


# ── evidence ──────────────────────────────────────────────────────────────────

def _safe_name(filename: str) -> str:
    name = Path(filename or "evidence").name
    return re.sub(r"[^\w.\- ()áéíóúñÁÉÍÓÚÑ]", "_", name)[:300] or "evidence"


async def add_evidence(db: AsyncSession, a: RemediationAction, who: Actor, *, filename: str, content: bytes,
                       content_type: str | None, note: str | None = None) -> RemediationEvidence:
    """Store a file by its SHA-256 under ``settings.evidence_dir``; the client's file name is kept only as a
    label, never used as a path."""
    _check_open(a)
    if not content:
        raise RemediationError("the file is empty")
    if len(content) > settings.max_upload_bytes:
        raise RemediationError("file too large")
    name = _safe_name(filename)
    if Path(name).suffix.lower() not in EVIDENCE_EXTENSIONS:
        raise RemediationError(f"file type not accepted; use one of {', '.join(sorted(EVIDENCE_EXTENSIONS))}")
    digest = hashlib.sha256(content).hexdigest()
    path = Path(settings.evidence_dir) / digest[:2] / digest
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    ev = RemediationEvidence(action_id=a.id, filename=name, content_type=content_type, size=len(content),
                             sha256=digest, path=str(path), note=(note or "").strip() or None,
                             uploaded_by_id=who.user_id, uploaded_by=who.name)
    db.add(ev)
    await db.flush()
    _audit(db, who, "action_evidence_added", a, evidence_id=str(ev.id), filename=name, sha256=digest, size=len(content))
    return ev


# ── reminders, calendar, metrics ──────────────────────────────────────────────

def flag_for(a: RemediationAction, today: date) -> str | None:
    if a.status not in OPEN_STATES or a.due_date is None:
        return None
    if a.due_date < today:
        return "overdue"
    if a.due_date <= today + timedelta(days=DUE_SOON_DAYS):
        return "due_soon"
    return None


async def flag_due(db: AsyncSession, today: date | None = None) -> dict:
    """Daily job: mark actions due within 15 days or overdue; audit each newly flagged one."""
    today = today or _now().date()
    rows = (await db.execute(select(RemediationAction).where(
        RemediationAction.status.in_(OPEN_STATES)))).scalars().all()
    counts = {"due_soon": 0, "overdue": 0, "newly_flagged": 0}
    for a in rows:
        f = flag_for(a, today)
        if f:
            counts[f] += 1
        if f != a.flag:
            a.flag, a.flagged_at = f, _now() if f else None
            if f:
                counts["newly_flagged"] += 1
                _audit(db, "system", f"action_{f}", a, due_date=a.due_date, owner=a.owner, department=a.department)
    return counts


def _days(a: datetime | None, b: datetime | None) -> float | None:
    return (b - a).total_seconds() / 86400 if a and b else None


async def stats(db: AsyncSession, today: date | None = None) -> dict:
    """ADR-002 product metrics: overdue per department, median days from approval to verified, and the share
    of verified actions closed with evidence (target 100%)."""
    today = today or _now().date()
    rows = (await db.execute(select(RemediationAction).options(
        selectinload(RemediationAction.evidence), selectinload(RemediationAction.item)))).scalars().all()
    by_status = {s.value: 0 for s in ActionStatus}
    overdue: dict[str, int] = {}
    for a in rows:
        by_status[a.status.value] += 1
        if flag_for(a, today) == "overdue":
            overdue[a.department or "General"] = overdue.get(a.department or "General", 0) + 1
    verified = [a for a in rows if a.status == ActionStatus.verified]
    days = [d for a in verified if (d := _days(a.item.reviewed_at if a.item else None, a.verified_at)) is not None]
    return {"by_status": by_status, "overdue_by_department": dict(sorted(overdue.items())),
            "due_soon": sum(1 for a in rows if flag_for(a, today) == "due_soon"),
            "median_days_approval_to_verified": round(statistics.median(days), 1) if days else None,
            "verified_with_evidence_share": (round(sum(1 for a in verified if a.evidence) / len(verified), 3)
                                             if verified else None),
            "unconfirmed_due_dates": sum(1 for a in rows if a.status in OPEN_STATES and not a.due_date_confirmed)}


def action_query():
    return select(RemediationAction).options(
        selectinload(RemediationAction.evidence),
        selectinload(RemediationAction.item).selectinload(ImpactItem.alert),
    )


async def calendar(db: AsyncSession, start: date, end: date, department: str | None = None,
                   include_overdue: bool = True) -> list[RemediationAction]:
    """Open actions due in [start, end], plus every overdue one, ordered by due date."""
    q = action_query().where(RemediationAction.status.in_(OPEN_STATES), RemediationAction.due_date.is_not(None))
    if include_overdue:
        q = q.where(RemediationAction.due_date <= end)
    else:
        q = q.where(RemediationAction.due_date >= start, RemediationAction.due_date <= end)
    if department:
        q = q.where(RemediationAction.department == department)
    return list((await db.execute(q.order_by(RemediationAction.due_date, RemediationAction.id))).scalars())


async def board_rows(db: AsyncSession, start: date, end: date) -> dict[str, list[RemediationAction]]:
    """For the board report: actions open or overdue now, and those closed in [start, end]."""
    rows = list((await db.execute(action_query().order_by(RemediationAction.due_date.nulls_last(),
                                                         RemediationAction.id))).scalars())
    today = _now().date()
    closed = [a for a in rows if a.status == ActionStatus.verified and a.verified_at
              and start <= a.verified_at.date() <= end]
    return {"overdue": [a for a in rows if flag_for(a, today) == "overdue"],
            "open": [a for a in rows if a.status in OPEN_STATES and flag_for(a, today) != "overdue"],
            "awaiting_verification": [a for a in rows if a.status == ActionStatus.implemented],
            "closed": closed}


# ── Jira / Asana mirror ───────────────────────────────────────────────────────

async def push_external(db: AsyncSession, a: RemediationAction, who: Actor) -> RemediationAction:
    """Create the action's issue in the configured tool, once. The app's record stays authoritative."""
    from src.integrations.task_manager import get_task_manager

    manager = get_task_manager()
    if manager is None:
        raise RemediationError("no task manager configured (TASK_MANAGER=none)")
    if a.external_ref:
        return a
    priority = a.item.severity.value if a.item else "medium"
    body = (f"{a.description or ''}\n\nDue: {a.due_date or 'not set'} ({a.due_date_source.value})"
            f"\nOwner: {a.owner or 'unassigned'} · Department: {a.department or '—'}"
            f"\nRegulatory Change Analyzer action {a.id}")
    ref = await manager.create_task(f"[RCA] {a.title[:200]}", body, priority)
    a.external_ref, a.external_url, a.external_synced_at = ref, manager.task_url(ref), _now()
    _audit(db, who, "action_pushed", a, external_ref=ref, external_url=a.external_url)
    return a


async def sync_external(db: AsyncSession) -> dict:
    """Pull each mirrored issue's status. Displayed only: it never changes the action's own status, because
    implemented needs evidence and verified needs a second person, which an external tool cannot prove."""
    from src.integrations.task_manager import get_task_manager

    manager = get_task_manager()
    if manager is None:
        return {"synced": 0, "skipped": "no task manager configured"}
    rows = (await db.execute(select(RemediationAction).where(RemediationAction.external_ref.is_not(None),
                                                             RemediationAction.status.not_in(FINAL_STATES)))).scalars().all()
    synced = errors = 0
    for a in rows:
        try:
            status = await manager.get_status(a.external_ref)
        except Exception:  # noqa: BLE001 - one bad issue must not stop the sync
            errors += 1
            continue
        if status != a.external_status:
            _audit(db, "system", "action_external_status", a, old=a.external_status, new=status)
        a.external_status, a.external_synced_at = status, _now()
        synced += 1
    return {"synced": synced, "errors": errors}
