"""Named users: users table and the reviewer of each impact item.

Revision ID: 006
Revises: 005
Create Date: 2026-12-21

Personal API keys (stored as SHA-256 digests) replace anonymous role keys for people, so every
review decision records who made it. Idempotent: safe after init_db() already created the objects.
"""

from alembic import op

revision = "006"
down_revision = "005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id UUID PRIMARY KEY,
            name VARCHAR(200) NOT NULL,
            email VARCHAR(254) NOT NULL UNIQUE,
            role VARCHAR(30) NOT NULL,
            key_digest VARCHAR(64) NOT NULL UNIQUE,
            key_prefix VARCHAR(16) NOT NULL,
            is_active BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "ALTER TABLE impact_items "
        "ADD COLUMN IF NOT EXISTS reviewed_by_id UUID REFERENCES users(id) ON DELETE SET NULL"
    )
    op.execute("ALTER TABLE impact_items ADD COLUMN IF NOT EXISTS reviewed_by VARCHAR(200)")


def downgrade() -> None:
    op.execute("ALTER TABLE impact_items DROP COLUMN IF EXISTS reviewed_by")
    op.execute("ALTER TABLE impact_items DROP COLUMN IF EXISTS reviewed_by_id")
    op.execute("DROP TABLE IF EXISTS users")
