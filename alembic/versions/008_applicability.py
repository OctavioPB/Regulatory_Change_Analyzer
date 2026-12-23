"""Applicability triage: the institution profile and one assessment per document (ADR-001).

Revision ID: 008
Revises: 007
Create Date: 2026-12-23

Idempotent: safe after init_db() already created the objects. Documents that were already mapped to
contracts are recorded as ``applies``, signed by the system, so mapping history is not reopened.
"""

from alembic import op

revision = "008"
down_revision = "007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
            CREATE TYPE applicability AS ENUM ('applies', 'partially_applies', 'not_applicable');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;
        """
    )
    op.execute(
        """
        DO $$ BEGIN
            CREATE TYPE decision AS ENUM ('pending', 'applies', 'partially_applies', 'not_applicable');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS institution_profiles (
            id UUID PRIMARY KEY,
            name VARCHAR(200) NOT NULL,
            entity_types JSONB NOT NULL DEFAULT '[]'::jsonb,
            jurisdictions JSONB NOT NULL DEFAULT '[]'::jsonb,
            licences JSONB NOT NULL DEFAULT '[]'::jsonb,
            products JSONB NOT NULL DEFAULT '[]'::jsonb,
            rule_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
            version INTEGER NOT NULL DEFAULT 1,
            updated_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
            updated_by VARCHAR(200),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS applicability_assessments (
            id UUID PRIMARY KEY,
            document_id UUID NOT NULL UNIQUE REFERENCES regulatory_documents(id) ON DELETE CASCADE,
            suggestion applicability NOT NULL,
            reasons JSONB NOT NULL DEFAULT '[]'::jsonb,
            profile_version INTEGER,
            decision decision NOT NULL DEFAULT 'pending',
            rationale TEXT,
            scope_note TEXT,
            decided_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
            decided_by VARCHAR(200),
            decided_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_applicability_decision ON applicability_assessments (decision)")
    op.execute(
        """
        INSERT INTO applicability_assessments
            (id, document_id, suggestion, reasons, decision, rationale, decided_by, decided_at)
        SELECT gen_random_uuid(), d.id, 'applies',
               '[{"kind": "default", "detail": "mapped before applicability triage existed"}]'::jsonb,
               'applies', 'Mapped to contracts before applicability triage existed.', 'system', now()
        FROM regulatory_documents d
        WHERE EXISTS (SELECT 1 FROM impact_alerts a WHERE a.document_id = d.id)
        ON CONFLICT (document_id) DO NOTHING
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS applicability_assessments")
    op.execute("DROP TABLE IF EXISTS institution_profiles")
    op.execute("DROP TYPE IF EXISTS decision")
    op.execute("DROP TYPE IF EXISTS applicability")
