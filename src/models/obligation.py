"""Obligations register (ADR-003): obligations in force, the institution's controls, and the links between them.

An obligation is ``proposed`` by the extractor and enters the register (``active``) only when a person
confirms it. When its article changes, it becomes ``superseded`` and the new version points back to it
through ``previous_id``; links are carried to the new version on confirmation.
"""
import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.database import Base


class ObligationStatus(str, enum.Enum):
    proposed = "proposed"
    active = "active"
    rejected = "rejected"
    superseded = "superseded"


class LinkKind(str, enum.Enum):
    control = "control"
    policy = "policy"
    clause = "clause"


class Obligation(Base):
    __tablename__ = "obligations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("regulatory_documents.id", ondelete="CASCADE"), nullable=False, index=True)
    regulation_key: Mapped[str | None] = mapped_column(String(300), nullable=True, index=True)
    article_key: Mapped[str] = mapped_column(String(100), nullable=False)
    sentence: Mapped[str] = mapped_column(Text, nullable=False)          # the candidate the model was shown
    span: Mapped[str] = mapped_column(Text, nullable=False)              # verified verbatim in the article
    kind: Mapped[str] = mapped_column(String(20), nullable=False)        # obligation | prohibition
    subject: Mapped[str] = mapped_column(String(500), nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    condition: Mapped[str | None] = mapped_column(Text, nullable=True)
    deadline: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[ObligationStatus] = mapped_column(
        Enum(ObligationStatus), nullable=False, default=ObligationStatus.proposed, index=True)
    previous_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("obligations.id", ondelete="SET NULL"), nullable=True)
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    edited: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    links: Mapped[list["ObligationLink"]] = relationship(
        "ObligationLink", back_populates="obligation", cascade="all, delete-orphan")
    document: Mapped["RegulatoryDocument"] = relationship("RegulatoryDocument")  # noqa: F821


class Control(Base):
    """A control or procedure of the institution, usually imported from its GRC tool or spreadsheet."""

    __tablename__ = "controls"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    external_id: Mapped[str | None] = mapped_column(String(100), nullable=True, unique=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner: Mapped[str | None] = mapped_column(String(200), nullable=True)
    department: Mapped[str | None] = mapped_column(String(100), nullable=True)
    frequency: Mapped[str | None] = mapped_column(String(50), nullable=True)   # testing frequency, free text
    review_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    review_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    links: Mapped[list["ObligationLink"]] = relationship("ObligationLink", back_populates="control")


class ObligationLink(Base):
    """Obligation → control, policy (a named document) or contract clause."""

    __tablename__ = "obligation_links"
    __table_args__ = (UniqueConstraint("obligation_id", "kind", "control_id", "clause_id", "reference",
                                       name="uq_obligation_link"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    obligation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("obligations.id", ondelete="CASCADE"), nullable=False, index=True)
    kind: Mapped[LinkKind] = mapped_column(Enum(LinkKind), nullable=False)
    control_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("controls.id", ondelete="CASCADE"), nullable=True, index=True)
    clause_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contract_clauses.id", ondelete="CASCADE"), nullable=True)
    reference: Mapped[str | None] = mapped_column(String(500), nullable=True)   # policy name / URL
    carried_from_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    obligation: Mapped[Obligation] = relationship("Obligation", back_populates="links")
    control: Mapped[Control | None] = relationship("Control", back_populates="links")


class ExtractionRun(Base):
    """One extraction pass over a document: what was attempted, kept, discarded, and by which model."""

    __tablename__ = "obligation_extraction_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("regulatory_documents.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")   # running|done|failed
    articles: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    candidates: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    structured: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    not_obligation: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    discarded: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    regenerations: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    requested_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
