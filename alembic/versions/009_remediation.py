"""Implementation tracking: remediation actions and evidence; decree transitorios on documents (ADR-002).

Revision ID: 009
Revises: 008
Create Date: 2026-12-23

Idempotent: safe after init_db() already created the objects. Actions for items approved before this
revision are created by ``POST /api/v1/actions/backfill`` (it needs the deadline extractor, in Python).
"""

from alembic import op

revision = "009"
down_revision = "008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE regulatory_documents ADD COLUMN IF NOT EXISTS transitory_text TEXT")
    for name, values in (("actionstatus", "'open', 'in_progress', 'implemented', 'verified', 'cancelled'"),
                         ("duedatesource", "'entry_into_force', 'transitory', 'regulator_deadline', 'manual'")):
        op.execute(f"DO $$ BEGIN CREATE TYPE {name} AS ENUM ({values}); "
                   "EXCEPTION WHEN duplicate_object THEN NULL; END $$;")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS remediation_actions (
            id UUID PRIMARY KEY,
            impact_item_id UUID NOT NULL REFERENCES impact_items(id) ON DELETE CASCADE,
            title VARCHAR(500) NOT NULL,
            description TEXT,
            owner_id UUID REFERENCES users(id) ON DELETE SET NULL,
            owner VARCHAR(200),
            department VARCHAR(100),
            due_date DATE,
            due_date_source duedatesource NOT NULL DEFAULT 'manual',
            due_date_quote TEXT,
            due_date_confirmed BOOLEAN NOT NULL DEFAULT false,
            due_date_confirmed_by VARCHAR(200),
            status actionstatus NOT NULL DEFAULT 'open',
            status_note TEXT,
            implemented_at TIMESTAMPTZ,
            implemented_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
            implemented_by VARCHAR(200),
            verified_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
            verified_by VARCHAR(200),
            verified_at TIMESTAMPTZ,
            split_from_id UUID REFERENCES remediation_actions(id) ON DELETE SET NULL,
            flag VARCHAR(20),
            flagged_at TIMESTAMPTZ,
            external_ref VARCHAR(200),
            external_url VARCHAR(1000),
            external_status VARCHAR(100),
            external_synced_at TIMESTAMPTZ,
            created_by VARCHAR(200),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_remediation_actions_impact_item_id ON remediation_actions (impact_item_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_remediation_actions_flag ON remediation_actions (flag)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_remediation_actions_due ON remediation_actions (status, due_date)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS remediation_evidence (
            id UUID PRIMARY KEY,
            action_id UUID NOT NULL REFERENCES remediation_actions(id) ON DELETE CASCADE,
            filename VARCHAR(300) NOT NULL,
            content_type VARCHAR(150),
            size INTEGER NOT NULL,
            sha256 VARCHAR(64) NOT NULL,
            path VARCHAR(1000) NOT NULL,
            note TEXT,
            uploaded_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
            uploaded_by VARCHAR(200),
            uploaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_remediation_evidence_action_id ON remediation_evidence (action_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS remediation_evidence")
    op.execute("DROP TABLE IF EXISTS remediation_actions")
    op.execute("DROP TYPE IF EXISTS duedatesource")
    op.execute("DROP TYPE IF EXISTS actionstatus")
    op.execute("ALTER TABLE regulatory_documents DROP COLUMN IF EXISTS transitory_text")
