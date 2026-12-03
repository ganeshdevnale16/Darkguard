#!/usr/bin/env bash
# Creates DarkGuard's three database roles and prepares the database. Works locally and on managed
# Postgres (Neon, Supabase, Render, RDS, Azure) as long as the admin user can create roles.
#   darkguard_owner  owns the schema, runs migrations
#   darkguard_app    used by the API and workers; subject to row-level security
#   darkguard_system platform jobs (scheduler, retention); reads all tenants through dedicated RLS
#                    policies, so no BYPASSRLS/superuser privilege is needed
#
# Local:    PGHOST=localhost PGUSER=postgres ./scripts/bootstrap_db.sh [dbname]
# Managed:  PGHOST=... PGUSER=<admin> PGPASSWORD=... PGSSLMODE=require PGADMIN_DB=<existing db> \
#           ./scripts/bootstrap_db.sh <existing db>
# Role passwords come from DG_OWNER_DB_PASSWORD / DG_APP_DB_PASSWORD / DG_SYSTEM_DB_PASSWORD
# (dev defaults otherwise; always set them outside local development).
set -euo pipefail
DB="${1:-darkguard}"
ADMIN_DB="${PGADMIN_DB:-postgres}"
OWNER_PW="${DG_OWNER_DB_PASSWORD:-darkguard_owner}"
APP_PW="${DG_APP_DB_PASSWORD:-darkguard_app}"
SYSTEM_PW="${DG_SYSTEM_DB_PASSWORD:-darkguard_system}"

psql -v ON_ERROR_STOP=1 -d "$ADMIN_DB" <<SQL
DO \$\$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'darkguard_owner') THEN
    CREATE ROLE darkguard_owner LOGIN PASSWORD '$OWNER_PW';
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'darkguard_system') THEN
    CREATE ROLE darkguard_system LOGIN PASSWORD '$SYSTEM_PW' NOSUPERUSER NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'darkguard_app') THEN
    CREATE ROLE darkguard_app LOGIN PASSWORD '$APP_PW' NOSUPERUSER NOBYPASSRLS;
  END IF;
END \$\$;
SQL

if ! psql -tAc "SELECT 1 FROM pg_database WHERE datname = '$DB'" -d "$ADMIN_DB" | grep -q 1; then
  # Postgres 16+ requires the creating user to be able to act as the new owner.
  psql -d "$ADMIN_DB" -qc "GRANT darkguard_owner TO CURRENT_USER" >/dev/null 2>&1 || true
  psql -v ON_ERROR_STOP=1 -d "$ADMIN_DB" -c "CREATE DATABASE $DB OWNER darkguard_owner"
fi
# On a provider's pre-created database, let the owner role create the schema objects.
psql -v ON_ERROR_STOP=1 -d "$DB" -qc "GRANT CONNECT, CREATE ON DATABASE $DB TO darkguard_owner; GRANT USAGE, CREATE ON SCHEMA public TO darkguard_owner; GRANT CONNECT ON DATABASE $DB TO darkguard_app, darkguard_system;"
echo "database $DB ready"
