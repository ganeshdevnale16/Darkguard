"""Let the scheduler role list marketplace connections (read only) so seller accounts are re-checked daily.

Revision ID: 0005
"""
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DROP POLICY IF EXISTS system_jobs ON marketplace_connections")
    op.execute("CREATE POLICY system_jobs ON marketplace_connections FOR SELECT TO darkguard_system USING (true)")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS system_jobs ON marketplace_connections")
