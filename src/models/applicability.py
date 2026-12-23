"""Applicability triage (ADR-001): the institution profile and one assessment per document.

A document is mapped to contracts only once a person has decided it ``applies`` or
``partially_applies``. Code only *suggests*; the suggestion and its reasons are kept beside the decision
so the record shows what was proposed, what was decided, by whom and why.
"""
import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.database import Base


class Applicability(str, enum.Enum):
    applies = "applies"
    partially_applies = "partially_applies"
    not_applicable = "not_applicable"


class Decision(str, enum.Enum):
    pending = "pending"
    applies = "applies"
    partially_applies = "partially_applies"
    not_applicable = "not_applicable"


MAPPED_DECISIONS = (Decision.applies, Decision.partially_applies)


class InstitutionProfile(Base):
    """The regulatory footprint of the deployment: one row, versioned. Edited by a compliance officer;
    every version is also written to the audit log with its full content."""

    __tablename__ = "institution_profiles"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    entity_types: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    jurisdictions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    licences: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    products: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    rule_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)   # R001–R008 of interest
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class ApplicabilityAssessment(Base):
    """Whether one regulatory document applies to the institution: the suggestion, the decision, the why."""

    __tablename__ = "applicability_assessments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("regulatory_documents.id", ondelete="CASCADE"), nullable=False,
        unique=True)
    suggestion: Mapped[Applicability] = mapped_column(Enum(Applicability), nullable=False)
    # [{"kind": "jurisdiction" | "entity" | "rule" | "default" | "profile", "detail": "..."}]
    reasons: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    profile_version: Mapped[int | None] = mapped_column(Integer, nullable=True)   # None: no profile
    decision: Mapped[Decision] = mapped_column(Enum(Decision), nullable=False, default=Decision.pending)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    scope_note: Mapped[str | None] = mapped_column(Text, nullable=True)           # partially_applies: what
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    document: Mapped["RegulatoryDocument"] = relationship("RegulatoryDocument")  # noqa: F821
