"""Demo workspaces: organizations.is_demo marks a pre-filled sample organization.

Revision ID: 0004
"""
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 0001 builds tables from the current models, so a fresh database already has the column.
    op.execute("ALTER TABLE organizations ADD COLUMN IF NOT EXISTS is_demo boolean NOT NULL DEFAULT false")


def downgrade() -> None:
    op.drop_column("organizations", "is_demo")
