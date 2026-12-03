"""Application settings. All values come from environment variables (prefix DG_)."""
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DG_", env_file=".env", extra="ignore")

    env: str = "development"
    # The app connects as a non-owner role so Postgres row-level security applies.
    database_url: str = "postgresql+psycopg://darkguard_app:darkguard_app@localhost:5432/darkguard"
    # Owner/migration role: creates tables and RLS policies. Never used for request handling.
    database_owner_url: str = "postgresql+psycopg://darkguard_owner:darkguard_owner@localhost:5432/darkguard"
    # Cross-tenant platform jobs only (scheduler, retention). Role has BYPASSRLS; never used for requests.
    database_system_url: str = "postgresql+psycopg://darkguard_system:darkguard_system@localhost:5432/darkguard"
    redis_url: str = "redis://localhost:6379/0"
    celery_eager: bool = False

    jwt_secret: str = Field(default="dev-only-change-me-dev-only-change-me", min_length=32)
    access_token_minutes: int = 10
    refresh_token_days: int = 14
    # Fernet key (urlsafe base64, 32 bytes) used to encrypt provider/marketplace credentials at rest.
    secrets_key: str = "ZGV2LW9ubHktZGFya2d1YXJkLXNlY3JldHMta2V5ISE="
    cors_origins: list[str] = ["http://localhost:5173"]
    cookie_secure: bool = False

    evidence_backend: str = "local"  # local | s3
    evidence_dir: str = "var/evidence"
    s3_bucket: str | None = None
    s3_region: str | None = None
    s3_endpoint_url: str | None = None  # for S3-compatible stores (R2, MinIO); empty = AWS S3

    chromium_path: str | None = None
    scan_max_pages: int = 25
    scan_timeout_seconds: int = 900
    # Only for local development and tests: lets the scanner reach localhost/private targets
    # (e.g. the bundled demo shop). Must stay false in production.
    allow_private_targets: bool = False

    lockout_threshold: int = 5
    lockout_window_minutes: int = 15

    default_framework: str = "IN-CCPA-2023"


@lru_cache
def get_settings() -> Settings:
    return Settings()
