#!/bin/sh
# Container entrypoint for the API. When a provider admin URL is configured (or DG_AUTO_MIGRATE=true),
# it prepares the database first (roles + migrations; idempotent) and stops with a clear message if the
# app's database users cannot log in. Works on hosts without a shell (e.g. Render free tier).
set -e
if [ -n "${DG_DATABASE_ADMIN_URL:-}" ] || [ "${DG_AUTO_MIGRATE:-false}" = "true" ]; then
  python -m app.bootstrap
fi
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips '*'
