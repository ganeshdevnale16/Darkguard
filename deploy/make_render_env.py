"""Writes ready-to-paste environment files into the git-ignored deploy/secrets/ folder.

    python deploy/make_render_env.py

Files (paste with Render -> Environment -> "Add from .env"):
  render-free.env            the FREE single service (website + API) - this is all you need to start
  render-full-api.env        paid setup: web service
  render-full-worker.env     paid setup: scan worker  (same values for the scheduler)
  render-full-scheduler.env  paid setup: scheduler
  vercel.env.json            Vercel needs no variables (the Render service already serves the website)

Only one value must be replaced by hand: NEON_CONNECTION_STRING (your Neon connection string).
Database users, their passwords and the login-token secret are derived from DG_SECRETS_KEY.
"""
import json
import secrets
from pathlib import Path

secret = secrets.token_urlsafe(48)
common = {
    "DG_ENV": "production",
    "DG_COOKIE_SECURE": "true",
    "DG_ENFORCE_MFA": "false",
    "DG_SECRETS_KEY": secret,
    "DG_DATABASE_ADMIN_URL": "NEON_CONNECTION_STRING",
}
free = {**common, "DG_CELERY_EAGER": "true", "DG_AUTO_MIGRATE": "true"}
full_api = {**common, "DG_AUTO_MIGRATE": "true", "DG_REDIS_URL": "RENDER_KEY_VALUE_INTERNAL_URL",
            "DG_EVIDENCE_BACKEND": "s3", "DG_S3_BUCKET": "BUCKET", "DG_S3_REGION": "REGION",
            "DG_S3_ENDPOINT_URL": "S3_ENDPOINT_OR_EMPTY_FOR_AWS", "AWS_ACCESS_KEY_ID": "KEY",
            "AWS_SECRET_ACCESS_KEY": "SECRET"}
full_worker = {k: v for k, v in full_api.items() if k not in ("DG_AUTO_MIGRATE", "DG_COOKIE_SECURE", "DG_ENFORCE_MFA")}

out = Path(__file__).parent / "secrets"
out.mkdir(exist_ok=True)
for old in out.glob("render*.env*"):
    old.unlink()


def write(name, env):
    (out / name).write_text("".join(f"{k}={v}\n" for k, v in env.items()))


write("render-free.env", free)
(out / "render-free.env.json").write_text(json.dumps(free, indent=2) + "\n")
write("render-full-api.env", full_api)
write("render-full-worker.env", full_worker)
write("render-full-scheduler.env", full_worker)
(out / "vercel.env.json").write_text("{}\n")
print("wrote", ", ".join(sorted(p.name for p in out.iterdir())))
