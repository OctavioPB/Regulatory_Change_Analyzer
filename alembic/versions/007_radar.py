"""Public radar: run history, published entries, and the digest of downloads not kept on disk.

Revision ID: 007
Revises: 006
Create Date: 2026-12-22

ADR-006 and ADR-010. The radar runs in its own database; in the app's database these tables stay
empty. Idempotent: safe after init_db() already created the objects.
"""

from alembic import op

revision = "007"
down_revision = "006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE regulatory_documents ADD COLUMN IF NOT EXISTS content_sha256 VARCHAR(64)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS radar_runs (
            id UUID PRIMARY KEY,
            started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            finished_at TIMESTAMPTZ,
            status VARCHAR(20) NOT NULL,
            commit VARCHAR(64),
            sources JSONB NOT NULL DEFAULT '{}'::jsonb,
            counts JSONB NOT NULL DEFAULT '{}'::jsonb,
            model VARCHAR(120),
            prompt_version VARCHAR(40),
            model_requests INTEGER NOT NULL DEFAULT 0,
            input_tokens INTEGER NOT NULL DEFAULT 0,
            output_tokens INTEGER NOT NULL DEFAULT 0,
            errors JSONB NOT NULL DEFAULT '[]'::jsonb
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS radar_entries (
            id UUID PRIMARY KEY,
            external_id VARCHAR(255) NOT NULL UNIQUE,
            slug VARCHAR(255) NOT NULL UNIQUE,
            run_id UUID REFERENCES radar_runs(id) ON DELETE SET NULL,
            document_id UUID REFERENCES regulatory_documents(id) ON DELETE SET NULL,
            track VARCHAR(1) NOT NULL,
            country VARCHAR(2) NOT NULL,
            issuer VARCHAR(120) NOT NULL,
            title VARCHAR(1000) NOT NULL,
            official_url VARCHAR(2000) NOT NULL,
            published_on DATE NOT NULL,
            relevance VARCHAR(20),
            reason TEXT,
            affected JSONB NOT NULL DEFAULT '[]'::jsonb,
            summary_es TEXT,
            summary_en TEXT,
            quotes JSONB NOT NULL DEFAULT '[]'::jsonb,
            changes JSONB NOT NULL DEFAULT '[]'::jsonb,
            summarised BOOLEAN NOT NULL DEFAULT false,
            status VARCHAR(20) NOT NULL DEFAULT 'published',
            retract_reason TEXT,
            retracted_at TIMESTAMPTZ,
            model VARCHAR(120),
            prompt_version VARCHAR(40),
            steps JSONB NOT NULL DEFAULT '[]'::jsonb,
            gate_failures JSONB NOT NULL DEFAULT '[]'::jsonb,
            attempts INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_radar_entries_published_on ON radar_entries (published_on DESC)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_radar_runs_started_at ON radar_runs (started_at DESC)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS radar_entries")
    op.execute("DROP TABLE IF EXISTS radar_runs")
    op.execute("ALTER TABLE regulatory_documents DROP COLUMN IF EXISTS content_sha256")
