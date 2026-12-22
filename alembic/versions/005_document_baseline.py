"""Add regulatory_documents.is_baseline (reference versions that are never analysed).

Revision ID: 005
Revises: 004
Create Date: 2026-12-09

The weekly federal-law watcher stores the first version of each law it starts following as a
baseline for later diffs. Idempotent: safe after init_db() already created the column.
"""

from alembic import op

revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE regulatory_documents "
        "ADD COLUMN IF NOT EXISTS is_baseline BOOLEAN NOT NULL DEFAULT false"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE regulatory_documents DROP COLUMN IF EXISTS is_baseline")
