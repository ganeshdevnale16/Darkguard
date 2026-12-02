#!/usr/bin/env bash
# Creates the database and its three roles for local development.
#   darkguard_owner  owns the schema, runs migrations
#   darkguard_app    used by the API and workers; subject to row-level security
#   darkguard_system platform jobs (scheduler, retention) that iterate over all tenants
# Usage: PGHOST=localhost PGUSER=postgres ./scripts/bootstrap_db.sh [dbname]
# Role passwords come from DG_OWNER_DB_PASSWORD / DG_APP_DB_PASSWORD / DG_SYSTEM_DB_PASSWORD (dev defaults otherwise).
set -euo pipefail
DB="${1:-darkguard}"
OWNER_PW="${DG_OWNER_DB_PASSWORD:-darkguard_owner}"
APP_PW="${DG_APP_DB_PASSWORD:-darkguard_app}"
SYSTEM_PW="${DG_SYSTEM_DB_PASSWORD:-darkguard_system}"
psql -v ON_ERROR_STOP=1 -d postgres <<SQL
DO \$\$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'darkguard_owner') THEN
    CREATE ROLE darkguard_owner LOGIN PASSWORD '$OWNER_PW';
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'darkguard_system') THEN
    -- scheduler/retention jobs that must see every tenant; never used for user requests
    CREATE ROLE darkguard_system LOGIN PASSWORD '$SYSTEM_PW' NOSUPERUSER BYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'darkguard_app') THEN
    CREATE ROLE darkguard_app LOGIN PASSWORD '$APP_PW' NOSUPERUSER NOBYPASSRLS;
  END IF;
END \$\$;
SQL
if ! psql -tAc "SELECT 1 FROM pg_database WHERE datname = '$DB'" -d postgres | grep -q 1; then
  psql -v ON_ERROR_STOP=1 -d postgres -c "CREATE DATABASE $DB OWNER darkguard_owner"
fi
echo "database $DB ready"
