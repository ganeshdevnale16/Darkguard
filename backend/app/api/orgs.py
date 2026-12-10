"""Organisations, members, invitations, roles, API keys."""
import re
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import (
    OrgContext,
    Principal,
    audit_ctx,
    get_db,
    get_principal,
    get_user,
    require,
)
from app.core import audit, mailer
from app.core.config import get_settings
from app.core.db import set_context
from app.core.permissions import PERMISSIONS, ROLES
from app.core.security import new_api_key, new_opaque_token, sha256_hex
from app.models import ApiKey, Invitation, Membership, Organization, Subscription, User

router = APIRouter(tags=["organizations"])

ORG_TYPES = {"enterprise", "marketplace", "ecommerce_seller", "saas", "consulting_firm", "agency", "legal_firm", "other"}
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


class OrgIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    legal_name: str = Field(min_length=2, max_length=300)
    org_type: str
    industry: str | None = None
    country: str = Field(default="IN", min_length=2, max_length=2)
    address: str | None = None
    gstin: str | None = None
    primary_contact: str | None = None
    compliance_contact: str | None = None
    email: EmailStr | None = None
    phone: str | None = None

    @field_validator("org_type")
    @classmethod
    def _type(cls, v):
        if v not in ORG_TYPES:
            raise ValueError(f"org_type must be one of {sorted(ORG_TYPES)}")
        return v

    @field_validator("gstin")
    @classmethod
    def _gstin(cls, v):
        if v and not GSTIN_RE.match(v.upper()):
            raise ValueError("GSTIN format is invalid")
        return v.upper() if v else v


class OrgPatch(BaseModel):
    name: str | None = None
    industry: str | None = None
    address: str | None = None
    primary_contact: str | None = None
    compliance_contact: str | None = None
    email: EmailStr | None = None
    phone: str | None = None
    retention_months: int | None = Field(default=None, ge=12, le=84)
    risk_weights: dict | None = None
    hidden_nav: list[str] | None = None  # menu paths to hide, e.g. ["/quick-check"]


# Menu items an organization may hide (Overview, Organization and settings pages always stay visible).
HIDEABLE_NAV = {"/assets", "/marketplaces", "/quick-check", "/scans", "/findings", "/checklists", "/evidence",
                "/remediation", "/reports", "/notifications"}


def org_out(o: Organization) -> dict:
    return {k: getattr(o, k) for k in ("id", "name", "legal_name", "org_type", "industry", "country", "address",
                                       "gstin", "primary_contact", "compliance_contact", "email", "phone", "plan",
                                       "status", "verification_status", "retention_months", "risk_weights",
                                       "is_demo", "hidden_nav", "created_at")}


@router.post("/orgs", status_code=201)
def create_org(body: OrgIn, request: Request, principal: Principal = Depends(get_principal),
               db: Session = Depends(get_db)):
    user = principal.user
    if not user:
        raise HTTPException(403, "user session required")
    org = Organization(**body.model_dump())
    db.add(org)
    db.flush()
    set_context(db, org.id, user.id)
    db.add(Membership(org_id=org.id, user_id=user.id, role_codes=["org_owner"]))
    db.add(Subscription(org_id=org.id, plan="trial", status="trialing",
                        trial_ends_at=datetime.now(UTC) + timedelta(days=14)))
    ctx = audit_ctx(request, principal)
    audit.record(db, ctx, "org.created", org_id=org.id, resource_type="organization", resource_id=org.id,
                 after=body.model_dump())
    audit.record(db, ctx, "subscription.trial_started", org_id=org.id, resource_type="subscription")
    return org_out(org)


@router.get("/orgs/{org_id}")
def get_org(ctx: OrgContext = Depends(require("dashboard.view")), db: Session = Depends(get_db)):
    return org_out(db.get(Organization, ctx.org_id))


@router.patch("/orgs/{org_id}")
def update_org(body: OrgPatch, ctx: OrgContext = Depends(require("org.edit")), db: Session = Depends(get_db)):
    org = db.get(Organization, ctx.org_id)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("hidden_nav") is not None:
        bad = set(changes["hidden_nav"]) - HIDEABLE_NAV
        if bad:
            raise HTTPException(422, f"these menu items cannot be hidden: {sorted(bad)}")
        changes["hidden_nav"] = sorted(set(changes["hidden_nav"]))
    elif "hidden_nav" in changes:
        changes["hidden_nav"] = []
    before = {k: getattr(org, k) for k in changes}
    for k, v in changes.items():
        setattr(org, k, v)
    audit.record(db, ctx.audit, "org.updated", org_id=org.id, resource_type="organization", resource_id=org.id,
                 before=before, after=changes)
    return org_out(org)


@router.post("/orgs/{org_id}/deactivate")
def deactivate_org(ctx: OrgContext = Depends(require("org.deactivate")), db: Session = Depends(get_db)):
    org = db.get(Organization, ctx.org_id)
    org.status = "deactivated"
    audit.record(db, ctx.audit, "org.deactivated", org_id=org.id, resource_type="organization", resource_id=org.id)
    return org_out(org)


# ---------------------------------------------------------------- members
class InviteIn(BaseModel):
    email: EmailStr
    role_codes: list[str] = Field(min_length=1)
    access_expires_at: datetime | None = None


class MemberPatch(BaseModel):
    role_codes: list[str] | None = None
    status: str | None = None
    access_expires_at: datetime | None = None
    assigned_asset_ids: list[str] | None = None


def _check_roles(codes: list[str], ctx: OrgContext):
    bad = [c for c in codes if c not in ROLES]
    if bad:
        raise HTTPException(422, f"unknown roles: {bad}")
    if "org_owner" in codes and "org_owner" not in ctx.role_codes:
        raise HTTPException(403, "only an owner can grant the owner role")


@router.get("/orgs/{org_id}/members")
def list_members(ctx: OrgContext = Depends(require("dashboard.view")), db: Session = Depends(get_db)):
    rows = db.scalars(select(Membership).where(Membership.org_id == ctx.org_id).order_by(Membership.created_at))
    return [{"id": str(m.id), "user_id": str(m.user_id), "email": m.user.email, "full_name": m.user.full_name,
             "role_codes": m.role_codes, "status": m.status, "access_expires_at": m.access_expires_at,
             "mfa_enabled": m.user.mfa_enabled} for m in rows]


@router.post("/orgs/{org_id}/invitations", status_code=201)
def invite(body: InviteIn, ctx: OrgContext = Depends(require("user.manage")), db: Session = Depends(get_db)):
    _check_roles(body.role_codes, ctx)
    token = new_opaque_token()
    inv = Invitation(org_id=ctx.org_id, email=body.email.lower(), role_codes=body.role_codes,
                     token_hash=sha256_hex(token), expires_at=datetime.now(UTC) + timedelta(days=7),
                     invited_by=ctx.user_id)
    db.add(inv)
    db.flush()
    org = db.get(Organization, ctx.org_id)
    mailer.send(inv.email, f"You're invited to {org.name} on DarkGuard AI", f"Invitation token: {token}")
    audit.record(db, ctx.audit, "member.invited", org_id=ctx.org_id, resource_type="invitation", resource_id=inv.id,
                 after={"email": inv.email, "role_codes": body.role_codes})
    out = {"id": str(inv.id), "email": inv.email, "expires_at": inv.expires_at}
    if get_settings().env != "production":
        out["dev_invitation_token"] = token
    return out


@router.post("/invitations/accept")
def accept_invitation(body: dict, request: Request, principal: Principal = Depends(get_principal),
                      db: Session = Depends(get_db)):
    user = principal.user
    inv = db.scalar(select(Invitation).where(Invitation.token_hash == sha256_hex(str(body.get("token", "")))))
    if not inv or inv.accepted_at or inv.expires_at < datetime.now(UTC):
        raise HTTPException(400, "invitation invalid or expired")
    if inv.email != user.email.lower():
        raise HTTPException(403, "invitation was sent to a different email")
    set_context(db, inv.org_id, user.id)
    existing = db.scalar(select(Membership).where(Membership.org_id == inv.org_id, Membership.user_id == user.id))
    if existing:
        existing.role_codes, existing.status = inv.role_codes, "active"
    else:
        db.add(Membership(org_id=inv.org_id, user_id=user.id, role_codes=inv.role_codes))
    inv.accepted_at = datetime.now(UTC)
    audit.record(db, audit_ctx(request, principal), "member.joined", org_id=inv.org_id, resource_type="membership",
                 after={"user_id": str(user.id), "role_codes": inv.role_codes})
    return {"org_id": str(inv.org_id)}


@router.patch("/orgs/{org_id}/members/{member_id}")
def update_member(member_id: uuid.UUID, body: MemberPatch, ctx: OrgContext = Depends(require("user.manage")),
                  db: Session = Depends(get_db)):
    m = db.get(Membership, member_id)
    if not m or m.org_id != ctx.org_id:
        raise HTTPException(404, "member not found")
    changes = body.model_dump(exclude_unset=True)
    if "role_codes" in changes:
        _check_roles(changes["role_codes"], ctx)
        if "org_owner" in m.role_codes and "org_owner" not in changes["role_codes"]:
            owners = db.scalar(select(func.count()).select_from(Membership).where(
                Membership.org_id == ctx.org_id, Membership.role_codes.contains(["org_owner"]),
                Membership.status == "active"))
            if owners <= 1:
                raise HTTPException(409, "an organization needs at least one owner")
    if changes.get("status") not in (None, "active", "revoked"):
        raise HTTPException(422, "status must be active or revoked")
    before = {k: getattr(m, k) for k in changes}
    for k, v in changes.items():
        setattr(m, k, v)
    action = "member.revoked" if changes.get("status") == "revoked" else "member.updated"
    audit.record(db, ctx.audit, action, org_id=ctx.org_id, resource_type="membership", resource_id=m.id,
                 before=before, after=changes)
    return {"id": str(m.id), "role_codes": m.role_codes, "status": m.status}


@router.get("/orgs/{org_id}/roles")
def list_roles(ctx: OrgContext = Depends(require("dashboard.view"))):
    return [{"code": c, "name": r["name"], "permissions": sorted(r["perms"]), "assigned_only": r.get("assigned_only", False)}
            for c, r in ROLES.items()]


@router.get("/permissions")
def list_permissions(user: User = Depends(get_user)):
    return sorted(PERMISSIONS)


# ---------------------------------------------------------------- API keys
class ApiKeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    scopes: list[str] = Field(min_length=1)
    expires_in_days: int | None = Field(default=None, ge=1, le=730)


@router.get("/orgs/{org_id}/api-keys")
def list_keys(ctx: OrgContext = Depends(require("apikey.manage")), db: Session = Depends(get_db)):
    rows = db.scalars(select(ApiKey).where(ApiKey.org_id == ctx.org_id).order_by(ApiKey.created_at.desc()))
    return [{"id": str(k.id), "name": k.name, "prefix": k.prefix, "scopes": k.scopes, "last_used_at": k.last_used_at,
             "revoked_at": k.revoked_at, "expires_at": k.expires_at, "created_at": k.created_at} for k in rows]


@router.post("/orgs/{org_id}/api-keys", status_code=201)
def create_key(body: ApiKeyIn, ctx: OrgContext = Depends(require("apikey.manage")), db: Session = Depends(get_db)):
    bad = set(body.scopes) - PERMISSIONS
    if bad:
        raise HTTPException(422, f"unknown scopes: {sorted(bad)}")
    if not set(body.scopes) <= ctx.permissions:
        raise HTTPException(403, "an API key cannot have scopes you do not hold")
    raw, prefix, h = new_api_key()
    key = ApiKey(org_id=ctx.org_id, name=body.name, prefix=prefix, key_hash=h, scopes=body.scopes,
                 created_by=ctx.user_id,
                 expires_at=datetime.now(UTC) + timedelta(days=body.expires_in_days) if body.expires_in_days else None)
    db.add(key)
    db.flush()
    audit.record(db, ctx.audit, "apikey.created", org_id=ctx.org_id, resource_type="api_key", resource_id=key.id,
                 after={"name": body.name, "scopes": body.scopes})
    return {"id": str(key.id), "key": raw, "prefix": prefix, "note": "Store this key now; it is not shown again."}


@router.delete("/orgs/{org_id}/api-keys/{key_id}")
def revoke_key(key_id: uuid.UUID, ctx: OrgContext = Depends(require("apikey.manage")), db: Session = Depends(get_db)):
    key = db.get(ApiKey, key_id)
    if not key or key.org_id != ctx.org_id:
        raise HTTPException(404, "API key not found")
    key.revoked_at = datetime.now(UTC)
    audit.record(db, ctx.audit, "apikey.revoked", org_id=ctx.org_id, resource_type="api_key", resource_id=key.id)
    return {"ok": True}
