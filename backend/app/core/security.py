"""Passwords, tokens, MFA and API-key hashing."""
import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings

# Argon2id, ~64 MiB memory, 3 passes.
_ph = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=2)


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(hashed: str, password: str) -> bool:
    try:
        return _ph.verify(hashed, password)
    except (VerificationError, InvalidHashError):
        return False


def create_access_token(user_id: UUID, session_id: UUID, mfa: bool) -> str:
    s = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "sid": str(session_id),
        "mfa": mfa,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=s.access_token_minutes)).timestamp()),
        "typ": "access",
    }
    return jwt.encode(payload, s.jwt_secret, algorithm="HS256")


def create_mfa_challenge_token(user_id: UUID) -> str:
    s = get_settings()
    now = datetime.now(UTC)
    return jwt.encode(
        {"sub": str(user_id), "typ": "mfa_challenge", "exp": int((now + timedelta(minutes=5)).timestamp())},
        s.jwt_secret,
        algorithm="HS256",
    )


def decode_token(token: str, typ: str) -> dict:
    data = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])
    if data.get("typ") != typ:
        raise jwt.InvalidTokenError("wrong token type")
    return data


def new_opaque_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def sha256_hex(value: str | bytes) -> str:
    if isinstance(value, str):
        value = value.encode()
    return hashlib.sha256(value).hexdigest()


def new_totp_secret() -> str:
    return pyotp.random_base32()


def verify_totp(secret: str, code: str) -> bool:
    return pyotp.TOTP(secret).verify(code, valid_window=1)


def totp_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name="DarkGuard AI")


def new_api_key() -> tuple[str, str, str]:
    """Returns (full_key, prefix, sha256). Only the hash and prefix are stored."""
    raw = "dg_" + secrets.token_urlsafe(32)
    return raw, raw[:10], sha256_hex(raw)
