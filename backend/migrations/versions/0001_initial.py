"""Initial schema, row-level security and the append-only audit log.

Revision ID: 0001
"""
from alembic import op

from app import models  # noqa: F401  (registers all tables on Base.metadata)
from app.core.db import Base

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

APP_ROLE = "darkguard_app"

ORG = "current_setting('app.current_org_id', true)"
USER = "current_setting('app.current_user_id', true)"
ADMIN = "current_setting('app.platform_admin', true) = '1'"

# Tables platform admins may read across tenants (operations only, never evidence or findings).
ADMIN_READABLE = {"scan_jobs", "subscriptions", "invoices", "marketplace_connections", "ai_runs"}


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind)

    for table in models.TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} USING (org_id::text = {ORG}) WITH CHECK (org_id::text = {ORG})"
        )
        if table in ADMIN_READABLE:
            op.execute(f"CREATE POLICY platform_admin_read ON {table} FOR SELECT USING ({ADMIN})")

    # A user can always see their own memberships (to list and switch organisations).
    op.execute(f"CREATE POLICY member_self ON organization_members FOR SELECT USING (user_id::text = {USER})")
    # Invitations are looked up by token hash when accepting, before an org context exists.
    op.execute("CREATE POLICY invitation_accept ON invitations FOR SELECT USING (true)")

    op.execute("ALTER TABLE organizations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE organizations FORCE ROW LEVEL SECURITY")
    op.execute(
        f"""CREATE POLICY org_visible ON organizations FOR SELECT USING (
            id::text = {ORG} OR {ADMIN} OR id IN (
              SELECT org_id FROM organization_members WHERE user_id::text = {USER} AND status = 'active'))"""
    )
    op.execute("CREATE POLICY org_create ON organizations FOR INSERT WITH CHECK (true)")
    op.execute(f"CREATE POLICY org_update ON organizations FOR UPDATE USING (id::text = {ORG} OR {ADMIN})")

    # ---- audit log: readable per tenant, writable only through audit_append()
    op.execute("ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY audit_read ON audit_logs FOR SELECT USING (org_id::text = {ORG} OR ({ADMIN} AND org_id IS NULL))"
    )
    op.execute(
        """CREATE OR REPLACE FUNCTION audit_block_mutation() RETURNS trigger AS $$
           BEGIN RAISE EXCEPTION 'audit_logs is append-only'; END; $$ LANGUAGE plpgsql"""
    )
    op.execute(
        "CREATE TRIGGER audit_no_update BEFORE UPDATE OR DELETE ON audit_logs FOR EACH ROW EXECUTE FUNCTION audit_block_mutation()"
    )
    op.execute(
        """CREATE OR REPLACE FUNCTION audit_append(
             p_id uuid, p_chain text, p_org uuid, p_occurred timestamptz, p_actor_type text, p_actor_id text,
             p_session text, p_ip text, p_ua text, p_action text, p_rtype text, p_rid text,
             p_before jsonb, p_after jsonb, p_result text, p_failure text, p_corr text, p_canonical text)
           RETURNS text
           LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
           DECLARE v_prev text; v_seq bigint; v_hash text;
           BEGIN
             PERFORM pg_advisory_xact_lock(hashtext('audit:' || p_chain));
             SELECT hash, seq INTO v_prev, v_seq FROM audit_logs WHERE chain_key = p_chain ORDER BY seq DESC LIMIT 1;
             IF v_prev IS NULL THEN v_prev := repeat('0', 64); v_seq := 0; END IF;
             v_hash := encode(sha256(convert_to(v_prev || p_canonical, 'UTF8')), 'hex');
             INSERT INTO audit_logs (id, seq, chain_key, org_id, occurred_at, actor_type, actor_id, session_id, ip,
               user_agent, action, resource_type, resource_id, before, after, result, failure_reason,
               correlation_id, prev_hash, hash)
             VALUES (p_id, v_seq + 1, p_chain, p_org, p_occurred, p_actor_type, p_actor_id, p_session, p_ip, p_ua,
               p_action, p_rtype, p_rid, p_before, p_after, p_result, p_failure, p_corr, v_prev, v_hash);
             RETURN v_hash;
           END; $$"""
    )

    # ---- grants for the application role (no ownership, no BYPASSRLS)
    op.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE}")
    op.execute(f"REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON audit_logs FROM {APP_ROLE}")
    op.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE}")
    op.execute(f"GRANT EXECUTE ON FUNCTION audit_append TO {APP_ROLE}")
    # System role for cross-tenant platform jobs (BYPASSRLS); limited to what those jobs touch.
    op.execute("GRANT USAGE ON SCHEMA public TO darkguard_system")
    op.execute("GRANT SELECT ON ALL TABLES IN SCHEMA public TO darkguard_system")
    op.execute("GRANT UPDATE ON evidence, remediation_tasks, digital_assets TO darkguard_system")
    op.execute("GRANT EXECUTE ON FUNCTION audit_append TO darkguard_system")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS audit_append CASCADE")
    Base.metadata.drop_all(op.get_bind())
