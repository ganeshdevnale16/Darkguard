"""Let the platform-jobs role read across tenants through explicit RLS policies instead of BYPASSRLS,
so DarkGuard runs on managed Postgres providers that do not grant BYPASSRLS.

Revision ID: 0002
"""
from alembic import op

from app import models

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

SYSTEM = "darkguard_system"
# Tables the scheduler / retention jobs touch, and whether they also update them.
TABLES = {"digital_assets": True, "evidence": True, "remediation_tasks": True, "findings": False,
          "finding_evidence": False, "organizations": False, "organization_members": False, "scan_jobs": False}


def upgrade() -> None:
    for table, writes in TABLES.items():
        op.execute(f"DROP POLICY IF EXISTS system_jobs ON {table}")
        cmd = "ALL" if writes else "SELECT"
        check = " WITH CHECK (true)" if writes else ""
        op.execute(f"CREATE POLICY system_jobs ON {table} FOR {cmd} TO {SYSTEM} USING (true){check}")
    # The role no longer needs (and on managed providers often cannot have) BYPASSRLS.
    op.execute(f"""DO $$ BEGIN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname = '{SYSTEM}' AND rolbypassrls) THEN
          BEGIN EXECUTE 'ALTER ROLE {SYSTEM} NOBYPASSRLS'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
        END IF; END $$""")
    assert set(TABLES) - {"organizations"} <= set(models.TENANT_TABLES)


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP POLICY IF EXISTS system_jobs ON {table}")
