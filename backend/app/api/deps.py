"""Request dependencies: DB session, authentication, tenant context, permission checks.

Every protected route declares the permission it needs with `require("x.y")`.
Checks, in order: valid session -> active membership in the org in the URL ->
role grants the permission -> (route-level) resource rule. Postgres RLS then
enforces the same org boundary a second time.
"""
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime

import jwt
from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.audit import SYSTEM, AuditContext
from app.core.db import new_session, set_context
from app.core.permissions import is_assigned_only, permissions_for
from app.core.security import decode_token, sha256_hex
from app.models import ApiKey, AuthSession, Membership, User

MFA_REQUIRED_ROLES = {"org_owner", "org_admin", "compliance_head", "legal_reviewer"}


def get_db() -> Iterator[Session]:
    db = new_session()
    try:
        set_context(db, None, None)
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@dataclass
class Principal:
    user: User | None
    session_id: uuid.UUID | None
    api_key: ApiKey | None = None
    mfa: bool = False


@dataclass
class OrgContext:
    org_id: uuid.UUID
    principal: Principal
    role_codes: list[str]
    permissions: set[str]
    assigned_only: bool
    assigned_asset_ids: list[str] | None
    audit: AuditContext = field(default_factory=lambda: SYSTEM)

    @property
    def user_id(self) -> uuid.UUID | None:
        return self.principal.user.id if self.principal.user else None

    def can(self, perm: str) -> bool:
        return perm in self.permissions


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def audit_ctx(request: Request, principal: Principal | None) -> audit.AuditContext:
    if principal and principal.api_key:
        return audit.AuditContext("api_key", principal.api_key.id, None, _client_ip(request),
                                  request.headers.get("user-agent"), request.headers.get("x-correlation-id"))
    return audit.AuditContext(
        "user" if principal and principal.user else "anonymous",
        principal.user.id if principal and principal.user else None,
        principal.session_id if principal else None,
        _client_ip(request), request.headers.get("user-agent"), request.headers.get("x-correlation-id"),
    )


def get_principal(request: Request, db: Session = Depends(get_db),
                  authorization: str | None = Header(default=None)) -> Principal:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "authentication required")
    token = authorization.split(" ", 1)[1].strip()
    if token.startswith("dg_"):
        # Org API key: resolved inside get_org_context, under that org's RLS scope.
        return Principal(user=None, session_id=None, api_key=ApiKey(key_hash=sha256_hex(token)), mfa=True)
    try:
        data = decode_token(token, "access")
    except jwt.PyJWTError:
        raise HTTPException(401, "invalid or expired token")
    sess = db.get(AuthSession, uuid.UUID(data["sid"]))
    if not sess or sess.revoked_at or sess.expires_at < datetime.now(UTC):
        raise HTTPException(401, "session ended")
    user = db.get(User, uuid.UUID(data["sub"]))
    if not user or user.status != "active":
        raise HTTPException(401, "account not active")
    set_context(db, None, user.id)
    return Principal(user=user, session_id=sess.id, mfa=bool(data.get("mfa")))


def get_user(principal: Principal = Depends(get_principal)) -> User:
    if not principal.user:
        raise HTTPException(403, "user session required")
    return principal.user


def get_org_context(org_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                    principal: Principal = Depends(get_principal)) -> OrgContext:
    if principal.api_key is not None and principal.user is None:
        # Bind to the org first so RLS lets us see that org's keys only.
        set_context(db, org_id, None)
        key = db.scalar(select(ApiKey).where(ApiKey.key_hash == principal.api_key.key_hash))
        if not key or key.revoked_at or (key.expires_at and key.expires_at < datetime.now(UTC)):
            raise HTTPException(401, "invalid API key")
        key.last_used_at = datetime.now(UTC)
        principal.api_key = key
        return OrgContext(org_id, principal, ["api_key"], set(key.scopes), False, None, audit_ctx(request, principal))

    user = principal.user
    m = db.scalar(select(Membership).where(Membership.org_id == org_id, Membership.user_id == user.id))
    if not m or m.status != "active" or (m.access_expires_at and m.access_expires_at < datetime.now(UTC)):
        # Same response whether the org exists or not, so IDs cannot be probed.
        raise HTTPException(404, "organization not found")
    if get_settings_enforce_mfa() and MFA_REQUIRED_ROLES & set(m.role_codes) and not (user.mfa_enabled and principal.mfa):
        raise HTTPException(403, "mfa_required: enable MFA and sign in with it to use this organization")
    set_context(db, org_id, user.id)
    return OrgContext(org_id, principal, list(m.role_codes), permissions_for(m.role_codes),
                      is_assigned_only(m.role_codes), m.assigned_asset_ids, audit_ctx(request, principal))


def get_settings_enforce_mfa() -> bool:
    """MFA is optional unless DG_ENFORCE_MFA=true (then owner/admin/compliance-head/legal roles must use it)."""
    import os

    return os.environ.get("DG_ENFORCE_MFA", "false").lower() == "true"


def require(permission: str):
    def checker(request: Request, ctx: OrgContext = Depends(get_org_context), db: Session = Depends(get_db)) -> OrgContext:
        if not ctx.can(permission):
            audit.record(db, ctx.audit, "authz.denied", org_id=ctx.org_id, resource_type="permission",
                         resource_id=None, after={"permission": permission, "path": request.url.path},
                         result="denied")
            db.commit()
            raise HTTPException(403, f"missing permission: {permission}")
        return ctx

    return checker


def require_platform_admin(user: User = Depends(get_user), db: Session = Depends(get_db)) -> User:
    if not user.is_platform_admin:
        raise HTTPException(403, "platform admin only")
    set_context(db, db.info.get("org"), user.id, admin=True)
    return user
