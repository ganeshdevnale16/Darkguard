#!/bin/sh
# Container entrypoint for the API. With DG_AUTO_MIGRATE=true it prepares the database first
# (roles + migrations; idempotent), which lets hosts without a shell (e.g. Render free tier) work.
set -e
if [ "${DG_AUTO_MIGRATE:-false}" = "true" ]; then
  python -m app.bootstrap
fi
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips '*'
