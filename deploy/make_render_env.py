"""Writes deploy/secrets/render.env.json and deploy/secrets/render.env with freshly generated secrets.

    python deploy/make_render_env.py

The output folder is git-ignored. Replace the two NEON_* placeholders with values from your Neon
connection string, then paste the .env file into Render (Environment -> Add from .env).
"""
import json
import secrets
import string
from pathlib import Path

from cryptography.fernet import Fernet


def pw(n=28):
    alphabet = string.ascii_letters + string.digits  # URL-safe without escaping
    return "".join(secrets.choice(alphabet) for _ in range(n))


owner, app, system = pw(), pw(), pw()
host = "NEON_HOST"  # e.g. ep-cool-name-123456.ap-southeast-1.aws.neon.tech
db = "neondb"
env = {
    "DG_ENV": "production",
    "DG_CELERY_EAGER": "true",
    "DG_AUTO_MIGRATE": "true",
    "DG_COOKIE_SECURE": "true",
    "DG_ENFORCE_MFA": "true",
    "DG_JWT_SECRET": secrets.token_urlsafe(48),
    "DG_SECRETS_KEY": Fernet.generate_key().decode(),
    "DG_DATABASE_ADMIN_URL": "NEON_CONNECTION_STRING",
    "DG_DATABASE_OWNER_URL": f"postgresql+psycopg://darkguard_owner:{owner}@{host}/{db}?sslmode=require",
    "DG_DATABASE_URL": f"postgresql+psycopg://darkguard_app:{app}@{host}/{db}?sslmode=require",
    "DG_DATABASE_SYSTEM_URL": f"postgresql+psycopg://darkguard_system:{system}@{host}/{db}?sslmode=require",
}
out = Path(__file__).parent / "secrets"
out.mkdir(exist_ok=True)
(out / "render.env.json").write_text(json.dumps(env, indent=2) + "\n")
(out / "render.env").write_text("".join(f"{k}={v}\n" for k, v in env.items()))
(out / "vercel.env.json").write_text("{}\n")
print("wrote", ", ".join(p.name for p in sorted(out.iterdir())))
