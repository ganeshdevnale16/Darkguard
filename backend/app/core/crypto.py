"""Encryption of third-party credentials at rest (AI providers, marketplaces).

Credentials are encrypted with Fernet before they reach the database and are
never returned by any API. In production the key comes from a secrets manager
(DG_SECRETS_KEY); rotate by re-encrypting with MultiFernet.
"""
import json

from cryptography.fernet import Fernet

from app.core.config import get_settings


def _fernet() -> Fernet:
    return Fernet(get_settings().secrets_key.encode())


def encrypt_json(data: dict) -> str:
    return _fernet().encrypt(json.dumps(data, sort_keys=True).encode()).decode()


def decrypt_json(token: str | None) -> dict:
    if not token:
        return {}
    return json.loads(_fernet().decrypt(token.encode()))


def mask_secret(value: str | None) -> str | None:
    if not value:
        return None
    return value[:3] + "…" + value[-2:] if len(value) > 8 else "•••"
