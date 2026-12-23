"""Obligations register: obligations, controls, links, extraction runs; control-review actions (ADR-003).

Revision ID: 010
Revises: 009
Create Date: 2026-12-23

Idempotent: safe after init_db() already created the objects.
"""

from alembic import op

revision = "010"
down_revision = "009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name, values in (("obligationstatus", "'proposed', 'active', 'rejected', 'superseded'"),
                         ("linkkind", "'control', 'policy', 'clause'")):
        op.execute(f"DO $$ BEGIN CREATE TYPE {name} AS ENUM ({values}); "
                   "EXCEPTION WHEN duplicate_object THEN NULL; END $$;")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS obligations (
            id UUID PRIMARY KEY,
            document_id UUID NOT NULL REFERENCES regulatory_documents(id) ON DELETE CASCADE,
            regulation_key VARCHAR(300),
            article_key VARCHAR(100) NOT NULL,
            sentence TEXT NOT NULL,
            span TEXT NOT NULL,
            kind VARCHAR(20) NOT NULL,
            subject VARCHAR(500) NOT NULL,
            action TEXT NOT NULL,
            condition TEXT,
            deadline VARCHAR(500),
            status obligationstatus NOT NULL DEFAULT 'proposed',
            previous_id UUID REFERENCES obligations(id) ON DELETE SET NULL,
            model VARCHAR(120),
            prompt_version VARCHAR(40),
            edited BOOLEAN NOT NULL DEFAULT false,
            reviewed_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
            reviewed_by VARCHAR(200),
            reviewed_at TIMESTAMPTZ,
            review_note TEXT,
            superseded_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    for col in ("document_id", "regulation_key", "status"):
        op.execute(f"CREATE INDEX IF NOT EXISTS ix_obligations_{col} ON obligations ({col})")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS controls (
            id UUID PRIMARY KEY,
            external_id VARCHAR(100) UNIQUE,
            name VARCHAR(300) NOT NULL,
            description TEXT,
            owner VARCHAR(200),
            department VARCHAR(100),
            frequency VARCHAR(50),
            review_required BOOLEAN NOT NULL DEFAULT false,
            review_reason TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_controls_review_required ON controls (review_required)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS obligation_links (
            id UUID PRIMARY KEY,
            obligation_id UUID NOT NULL REFERENCES obligations(id) ON DELETE CASCADE,
            kind linkkind NOT NULL,
            control_id UUID REFERENCES controls(id) ON DELETE CASCADE,
            clause_id UUID REFERENCES contract_clauses(id) ON DELETE CASCADE,
            reference VARCHAR(500),
            carried_from_id UUID,
            created_by VARCHAR(200),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_obligation_link UNIQUE (obligation_id, kind, control_id, clause_id, reference)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_obligation_links_obligation_id ON obligation_links (obligation_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_obligation_links_control_id ON obligation_links (control_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS obligation_extraction_runs (
            id UUID PRIMARY KEY,
            document_id UUID NOT NULL REFERENCES regulatory_documents(id) ON DELETE CASCADE,
            status VARCHAR(20) NOT NULL DEFAULT 'running',
            articles INTEGER NOT NULL DEFAULT 0,
            candidates INTEGER NOT NULL DEFAULT 0,
            structured INTEGER NOT NULL DEFAULT 0,
            not_obligation INTEGER NOT NULL DEFAULT 0,
            discarded INTEGER NOT NULL DEFAULT 0,
            regenerations INTEGER NOT NULL DEFAULT 0,
            tokens INTEGER NOT NULL DEFAULT 0,
            model VARCHAR(120),
            prompt_version VARCHAR(40),
            requested_by VARCHAR(200),
            error TEXT,
            started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            finished_at TIMESTAMPTZ
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_obligation_extraction_runs_document_id "
               "ON obligation_extraction_runs (document_id)")
    # ADR-003: an action can be a control review instead of an impact item
    op.execute("ALTER TABLE remediation_actions ALTER COLUMN impact_item_id DROP NOT NULL")
    op.execute("ALTER TABLE remediation_actions ADD COLUMN IF NOT EXISTS control_id UUID "
               "REFERENCES controls(id) ON DELETE SET NULL")
    op.execute("ALTER TABLE remediation_actions ADD COLUMN IF NOT EXISTS obligation_id UUID "
               "REFERENCES obligations(id) ON DELETE SET NULL")
    op.execute("CREATE INDEX IF NOT EXISTS ix_remediation_actions_control_id ON remediation_actions (control_id)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_remediation_actions_control_id")
    op.execute("ALTER TABLE remediation_actions DROP COLUMN IF EXISTS obligation_id")
    op.execute("ALTER TABLE remediation_actions DROP COLUMN IF EXISTS control_id")
    op.execute("DROP TABLE IF EXISTS obligation_extraction_runs")
    op.execute("DROP TABLE IF EXISTS obligation_links")
    op.execute("DROP TABLE IF EXISTS controls")
    op.execute("DROP TABLE IF EXISTS obligations")
    op.execute("DROP TYPE IF EXISTS linkkind")
    op.execute("DROP TYPE IF EXISTS obligationstatus")
