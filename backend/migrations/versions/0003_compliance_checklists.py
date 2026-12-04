"""Compliance checklist reviews and items, with tenant row-level security.

Revision ID: 0003
"""
from alembic import op

from app import models
from app.core.db import Base

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

ORG = "current_setting('app.current_org_id', true)"


def upgrade() -> None:
    tables = [Base.metadata.tables[t] for t in models.CHECKLIST_TABLES]
    Base.metadata.create_all(op.get_bind(), tables=tables, checkfirst=True)
    for t in models.CHECKLIST_TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {t}")
        op.execute(f"CREATE POLICY tenant_isolation ON {t} USING (org_id::text = {ORG}) WITH CHECK (org_id::text = {ORG})")
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {t} TO darkguard_app")


def downgrade() -> None:
    for t in reversed(models.CHECKLIST_TABLES):
        op.execute(f"DROP TABLE IF EXISTS {t} CASCADE")
