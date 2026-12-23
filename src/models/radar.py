"""Public radar records (ADR-006, ADR-010): one row per run and one per published entry.

The radar lives in its own database (public data only). These tables are created there by
``init_db()`` / migration 007; in the app's database they simply stay empty.
"""
import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.database import Base


class RadarRun(Base):
    __tablename__ = "radar_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")  # running|ok|degraded|failed
    commit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # {"dof": {"status": "ok", "seen": 640, "candidates": 4, "new": 1, "detail": "", "seconds": 12.3}, ...}
    sources: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    # items_new, published, set_aside, fallbacks, retried, gate_failures: {check: n}
    counts: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    model_requests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    errors: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)


class RadarEntry(Base):
    __tablename__ = "radar_entries"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Stable per item: "DOF-5808107", "FR-2026-25756", "CFR-240.15c6-1-2026-11-30", "MX-LEY-CFF-20261121"
    external_id: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)   # public URL: /e/<slug>/
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("radar_runs.id", ondelete="SET NULL"), nullable=True)
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("regulatory_documents.id", ondelete="SET NULL"), nullable=True)
    track: Mapped[str] = mapped_column(String(1), nullable=False)          # "A" version diff | "B" new publication
    country: Mapped[str] = mapped_column(String(2), nullable=False)        # MX | US
    issuer: Mapped[str] = mapped_column(String(120), nullable=False)
    title: Mapped[str] = mapped_column(String(1000), nullable=False)
    official_url: Mapped[str] = mapped_column(String(2000), nullable=False)
    published_on: Mapped[date] = mapped_column(Date, nullable=False)
    # Model judgement; NULL when the entry was not summarised (fallback)
    relevance: Mapped[str | None] = mapped_column(String(20), nullable=True)   # high|medium|low|not_relevant
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    affected: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    summary_es: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    quotes: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)       # [{"tag", "text"}]
    # Track A: [{"ref", "type", "old", "new", "summary"}], written by code from the diff
    changes: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    summarised: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="published")  # published|retracted
    retract_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    retracted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # Agent steps (tool, input, ok, seconds) and gate verdicts, so any entry can be explained later
    steps: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    gate_failures: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
