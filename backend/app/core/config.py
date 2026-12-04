"""Application settings. All values come from environment variables (prefix DG_).

Minimal production setup: DG_ENV=production, DG_SECRETS_KEY (any long random string) and
DG_DATABASE_ADMIN_URL (the provider's connection string, e.g. from Neon). From those, the three
DarkGuard database role URLs and the JWT signing secret are derived automatically, so nobody has to
copy hosts or passwords between settings. Explicit DG_DATABASE_URL / _OWNER_URL / _SYSTEM_URL and
DG_JWT_SECRET still take precedence when set.
"""
import hashlib
import hmac
import os
from functools import lru_cache
from urllib.parse import urlsplit, urlunsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_JWT = "dev-only-change-me-dev-only-change-me"
DEV_SECRETS = "ZGV2LW9ubHktZGFya2d1YXJkLXNlY3JldHMta2V5ISE="
ROLE_FIELDS = {"database_url": "darkguard_app", "database_owner_url": "darkguard_owner",
               "database_system_url": "darkguard_system"}


def derive(secret: str, purpose: str, length: int = 32) -> str:
    """Stable secret derived from the master secret (hex, URL-safe)."""
    return hmac.new(secret.encode(), purpose.encode(), hashlib.sha256).hexdigest()[:length]


def role_url(admin_url: str, role: str, password: str) -> str:
    """Build a SQLAlchemy URL for `role` on the same host/database as the admin URL. A Neon '-pooler' host is
    replaced by the direct host (session features such as advisory locks work reliably there)."""
    u = urlsplit(admin_url.replace("postgres://", "postgresql://", 1))
    host = u.hostname or "localhost"
    first, _, rest = host.partition(".")
    if first.endswith("-pooler"):
        host = first[: -len("-pooler")] + ("." + rest if rest else "")
    netloc = f"{role}:{password}@{host}" + (f":{u.port}" if u.port else "")
    return urlunsplit(("postgresql+psycopg", netloc, u.path or "/postgres", u.query, ""))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DG_", env_file=".env", extra="ignore")

    env: str = "development"
    # Provider admin connection string (e.g. Neon). Used only to create roles/migrate and to derive role URLs.
    database_admin_url: str | None = None
    # The app connects as a non-owner role so Postgres row-level security applies.
    database_url: str = "postgresql+psycopg://darkguard_app:darkguard_app@localhost:5432/darkguard"
    # Owner/migration role: creates tables and RLS policies. Never used for request handling.
    database_owner_url: str = "postgresql+psycopg://darkguard_owner:darkguard_owner@localhost:5432/darkguard"
    # Cross-tenant platform jobs only (scheduler, retention), via dedicated RLS policies.
    database_system_url: str = "postgresql+psycopg://darkguard_system:darkguard_system@localhost:5432/darkguard"
    redis_url: str = "redis://localhost:6379/0"
    celery_eager: bool = False

    jwt_secret: str = Field(default=DEV_JWT, min_length=32)
    access_token_minutes: int = 10
    refresh_token_days: int = 14
    # Master secret: encrypts stored provider/marketplace credentials. Any long random string works
    # (a non-Fernet value is turned into a Fernet key by hashing).
    secrets_key: str = DEV_SECRETS
    cors_origins: list[str] = ["http://localhost:5173"]
    cookie_secure: bool = False
    # Built frontend to serve from the API (single-service deploys). Empty/missing directory = API only.
    static_dir: str | None = None

    evidence_backend: str = "local"  # local | s3
    evidence_dir: str = "var/evidence"
    s3_bucket: str | None = None
    s3_region: str | None = None
    s3_endpoint_url: str | None = None  # for S3-compatible stores (R2, MinIO, Supabase); empty = AWS S3

    chromium_path: str | None = None
    scan_max_pages: int = 25
    scan_timeout_seconds: int = 900
    # Only for local development and tests: lets the scanner reach localhost/private targets
    # (e.g. the bundled demo shop). Must stay false in production.
    allow_private_targets: bool = False

    # Email verification on sign-up. Unset = required only when an email service is configured
    # (DG_MAIL_BACKEND=smtp), so a fresh deployment without email lets people sign in straight away.
    require_email_verification: bool | None = None

    @property
    def email_verification_required(self) -> bool:
        if self.require_email_verification is not None:
            return self.require_email_verification
        return os.environ.get("DG_MAIL_BACKEND", "console") == "smtp"

    lockout_threshold: int = 5
    lockout_window_minutes: int = 15

    default_framework: str = "IN-CCPA-2023"

    @model_validator(mode="after")
    def _derive_and_check(self):
        if self.env == "production" and self.secrets_key == DEV_SECRETS:
            raise ValueError("DG_SECRETS_KEY must be set in production (any long random string)")
        if self.jwt_secret == DEV_JWT and self.secrets_key != DEV_SECRETS:
            self.jwt_secret = derive(self.secrets_key, "jwt-signing", 64)
        if self.database_admin_url:
            for field, role in ROLE_FIELDS.items():
                given = os.environ.get("DG_" + field.upper(), "")
                if not given or "NEON_" in given or "<" in given:  # unset, or an unfilled template value
                    setattr(self, field, role_url(self.database_admin_url, role,
                                                  derive(self.secrets_key, f"db-role:{role}")))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
