"""Implementation tracking (ADR-002): what was done about an approved impact, by whom, by when, with what proof.

An approved or modified ``ImpactItem`` creates one ``RemediationAction``; the analyst can split it. Closure
is four-eyes: ``implemented`` needs evidence, and ``verified`` is set by a person other than the owner.
"""
import enum
import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Enum, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID

from src.database import Base


class ActionStatus(str, enum.Enum):
    open = "open"
    in_progress = "in_progress"
    implemented = "implemented"
    verified = "verified"
    cancelled = "cancelled"


class DueDateSource(str, enum.Enum):
    entry_into_force = "entry_into_force"
    transitory = "transitory"
    regulator_deadline = "regulator_deadline"
    manual = "manual"


class RemediationAction(Base):
    __tablename__ = "remediation_actions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # An impact item (ADR-002), or a control to review after its obligation changed (ADR-003)
    impact_item_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("impact_items.id", ondelete="CASCADE"), nullable=True, index=True)
    control_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("controls.id", ondelete="SET NULL"), nullable=True, index=True)
    obligation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("obligations.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    owner: Mapped[str | None] = mapped_column(String(200), nullable=True)
    department: Mapped[str | None] = mapped_column(String(100), nullable=True)

    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_date_source: Mapped[DueDateSource] = mapped_column(
        Enum(DueDateSource), nullable=False, default=DueDateSource.manual)
    due_date_quote: Mapped[str | None] = mapped_column(Text, nullable=True)       # verbatim source sentence
    due_date_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    due_date_confirmed_by: Mapped[str | None] = mapped_column(String(200), nullable=True)

    status: Mapped[ActionStatus] = mapped_column(Enum(ActionStatus), nullable=False, default=ActionStatus.open)
    status_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    implemented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    implemented_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    implemented_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    verified_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    split_from_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("remediation_actions.id", ondelete="SET NULL"), nullable=True)

    # Reminders (daily job): "due_soon" | "overdue" | None, and when it was last flagged
    flag: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    flagged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Jira/Asana mirror: the app's record stays authoritative; the external status is only displayed
    external_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)
    external_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    external_status: Mapped[str | None] = mapped_column(String(100), nullable=True)
    external_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    evidence: Mapped[list["RemediationEvidence"]] = relationship(
        "RemediationEvidence", back_populates="action", cascade="all, delete-orphan",
        order_by="RemediationEvidence.uploaded_at")
    item: Mapped["ImpactItem"] = relationship("ImpactItem")  # noqa: F821


class RemediationEvidence(Base):
    """A file proving an action was done. Stored by content hash; the bytes never change after upload."""

    __tablename__ = "remediation_evidence"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    action_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("remediation_actions.id", ondelete="CASCADE"), nullable=False, index=True)
    filename: Mapped[str] = mapped_column(String(300), nullable=False)
    content_type: Mapped[str | None] = mapped_column(String(150), nullable=True)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    path: Mapped[str] = mapped_column(String(1000), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    uploaded_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    action: Mapped[RemediationAction] = relationship("RemediationAction", back_populates="evidence")
