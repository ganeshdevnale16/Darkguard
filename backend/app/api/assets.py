"""Digital assets: registration, ownership verification, authorisation letters, test credentials."""
import re
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_db, require
from app.core import audit
from app.core.crypto import encrypt_json
from app.core.security import new_opaque_token
from app.evidence import storage
from app.models import AssetAuthorization, DigitalAsset, Organization
from app.scanner.ssrf import BlockedTarget, check_url, normalise_host
from app.services import plans

router = APIRouter(tags=["assets"])

ASSET_TYPES = {"corporate_website", "ecommerce_website", "landing_page", "web_application", "android_app", "ios_app",
               "subscription_platform", "checkout_page", "customer_portal", "marketplace_storefront"}
WEB_TYPES = ASSET_TYPES - {"android_app", "ios_app"}
DOMAIN_RE = re.compile(r"^(?=.{1,253}$)(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))*$")


class AssetIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    asset_type: str
    base_url: str | None = None
    identifier: str | None = None  # app id for mobile apps; derived from base_url for web assets
    business_owner: str | None = None
    technical_owner: str | None = None
    country: str = "IN"
    primary_market: str | None = None
    language: str = "en"
    industry: str | None = None
    environment: str = "production"
    brand: str | None = None
    business_unit: str | None = None
    scan_frequency: str = "manual"
    allowed_third_party_domains: list[str] = []

    @field_validator("asset_type")
    @classmethod
    def _t(cls, v):
        if v not in ASSET_TYPES:
            raise ValueError(f"asset_type must be one of {sorted(ASSET_TYPES)}")
        return v

    @field_validator("scan_frequency")
    @classmethod
    def _f(cls, v):
        if v not in ("manual", "daily", "weekly", "monthly"):
            raise ValueError("scan_frequency must be manual, daily, weekly or monthly")
        return v


class AssetPatch(BaseModel):
    name: str | None = None
    business_owner: str | None = None
    technical_owner: str | None = None
    primary_market: str | None = None
    language: str | None = None
    environment: str | None = None
    brand: str | None = None
    business_unit: str | None = None
    scan_frequency: str | None = None
    allowed_third_party_domains: list[str] | None = None
    status: str | None = None


def asset_out(a: DigitalAsset, with_token: bool = False) -> dict:
    out = {k: getattr(a, k) for k in (
        "id", "name", "asset_type", "identifier", "base_url", "business_owner", "technical_owner", "country",
        "primary_market", "language", "industry", "environment", "brand", "business_unit", "scan_frequency",
        "allowed_third_party_domains", "authorization_status", "verification_method", "verified_at",
        "authorization_expires_at", "status", "last_scanned_at", "created_at", "marketplace_connection_id")}
    out["has_test_credentials"] = bool(a.test_credentials_enc)
    if with_token:
        out["verification"] = verification_instructions(a)
    return out


def verification_instructions(a: DigitalAsset) -> dict:
    return {
        "token": a.verification_token,
        "dns_txt": {"host": f"_darkguard-verify.{a.identifier}", "value": f"darkguard-verify={a.verification_token}"},
        "meta_tag": f'<meta name="darkguard-verify" content="{a.verification_token}">',
        "well_known_file": {"path": "/.well-known/darkguard-verify.txt", "content": a.verification_token},
    }


def _get(db, ctx, asset_id) -> DigitalAsset:
    a = db.get(DigitalAsset, asset_id)
    if not a or a.org_id != ctx.org_id or a.deleted_at:
        raise HTTPException(404, "asset not found")
    if ctx.assigned_only and str(a.id) not in (ctx.assigned_asset_ids or []):
        raise HTTPException(404, "asset not found")
    return a


@router.get("/orgs/{org_id}/assets")
def list_assets(ctx: OrgContext = Depends(require("dashboard.view")), db: Session = Depends(get_db)):
    from app.marketplaces.service import ensure_demo_accounts

    ensure_demo_accounts(db, ctx.org_id)  # demo workspaces only: newer demo accounts and SKUs
    q = select(DigitalAsset).where(DigitalAsset.org_id == ctx.org_id, DigitalAsset.deleted_at.is_(None))
    rows = db.scalars(q.order_by(DigitalAsset.created_at.desc())).all()
    if ctx.assigned_only:
        rows = [a for a in rows if str(a.id) in (ctx.assigned_asset_ids or [])]
    return [asset_out(a) for a in rows]


@router.post("/orgs/{org_id}/assets", status_code=201)
def create_asset(body: AssetIn, ctx: OrgContext = Depends(require("asset.create")), db: Session = Depends(get_db)):
    plans.enforce(db, ctx.org_id, "assets")
    data = body.model_dump()
    if body.asset_type in WEB_TYPES:
        if not body.base_url:
            raise HTTPException(422, "base_url is required for web assets")
        parts = urlsplit(body.base_url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise HTTPException(422, "base_url must be an http(s) URL")
        data["identifier"] = normalise_host(body.base_url)
        if not DOMAIN_RE.match(data["identifier"]) and data["identifier"] != "localhost":
            raise HTTPException(422, "base_url host is not a valid domain")
    elif not body.identifier:
        raise HTTPException(422, "identifier (package / bundle id) is required for app assets")
    data["allowed_third_party_domains"] = [normalise_host(d) for d in body.allowed_third_party_domains]
    if db.scalar(select(DigitalAsset).where(DigitalAsset.org_id == ctx.org_id, DigitalAsset.asset_type == body.asset_type,
                                            DigitalAsset.identifier == data["identifier"], DigitalAsset.deleted_at.is_(None))):
        raise HTTPException(409, "this asset is already registered")
    a = DigitalAsset(org_id=ctx.org_id, verification_token=new_opaque_token(18), **data)
    db.add(a)
    db.flush()
    audit.record(db, ctx.audit, "asset.created", org_id=ctx.org_id, resource_type="asset", resource_id=a.id, after=data)
    return asset_out(a, with_token=True)


@router.get("/orgs/{org_id}/assets/{asset_id}")
def get_asset(asset_id: uuid.UUID, ctx: OrgContext = Depends(require("dashboard.view")), db: Session = Depends(get_db)):
    a = _get(db, ctx, asset_id)
    out = asset_out(a, with_token=ctx.can("asset.create"))
    out["authorizations"] = [{"id": str(x.id), "method": x.method, "result": x.result, "detail": x.detail,
                              "created_at": x.created_at, "expires_at": x.expires_at}
                             for x in db.scalars(select(AssetAuthorization).where(AssetAuthorization.asset_id == a.id)
                                                 .order_by(AssetAuthorization.created_at.desc()))]
    return out


@router.patch("/orgs/{org_id}/assets/{asset_id}")
def update_asset(asset_id: uuid.UUID, body: AssetPatch, ctx: OrgContext = Depends(require("asset.create")),
                 db: Session = Depends(get_db)):
    a = _get(db, ctx, asset_id)
    changes = body.model_dump(exclude_unset=True)
    if "allowed_third_party_domains" in changes:
        changes["allowed_third_party_domains"] = [normalise_host(d) for d in changes["allowed_third_party_domains"]]
    if changes.get("scan_frequency") not in (None, "manual") and not plans.limits(db, ctx.org_id)["scheduled"]:
        raise HTTPException(402, "scheduled scans are not included in this plan")
    before = {k: getattr(a, k) for k in changes}
    for k, v in changes.items():
        setattr(a, k, v)
    audit.record(db, ctx.audit, "asset.updated", org_id=ctx.org_id, resource_type="asset", resource_id=a.id,
                 before=before, after=changes)
    return asset_out(a)


@router.delete("/orgs/{org_id}/assets/{asset_id}")
def delete_asset(asset_id: uuid.UUID, ctx: OrgContext = Depends(require("asset.delete")), db: Session = Depends(get_db)):
    a = _get(db, ctx, asset_id)
    a.deleted_at, a.status, a.scan_frequency = datetime.now(UTC), "deleted", "manual"
    audit.record(db, ctx.audit, "asset.deleted", org_id=ctx.org_id, resource_type="asset", resource_id=a.id)
    return {"ok": True}


class VerifyIn(BaseModel):
    method: str  # dns_txt | meta_tag | well_known_file


def _check(a: DigitalAsset, method: str) -> tuple[bool, str]:
    token = a.verification_token
    if method == "dns_txt":
        import dns.resolver

        try:
            answers = dns.resolver.resolve(f"_darkguard-verify.{a.identifier}", "TXT", lifetime=8)
        except Exception as e:
            return False, f"TXT record not found ({type(e).__name__})"
        values = [b"".join(r.strings).decode(errors="ignore") for r in answers]
        return (f"darkguard-verify={token}" in values), f"TXT values: {values[:5]}"
    base = urlsplit(a.base_url)
    origin = f"{base.scheme}://{base.netloc}"
    url = origin + ("/.well-known/darkguard-verify.txt" if method == "well_known_file" else "/")
    try:
        check_url(url, [a.identifier])
        r = httpx.get(url, timeout=10, follow_redirects=False, headers={"User-Agent": "DarkGuard-Verifier/1.0"})
    except BlockedTarget as e:
        return False, f"blocked: {e}"
    except httpx.HTTPError as e:
        return False, f"could not fetch {url}: {type(e).__name__}"
    if r.status_code != 200:
        return False, f"{url} returned HTTP {r.status_code}"
    if method == "well_known_file":
        return r.text.strip() == token, "file content matched" if r.text.strip() == token else "file content did not match"
    from bs4 import BeautifulSoup

    tag = BeautifulSoup(r.text[:500_000], "lxml").find("meta", attrs={"name": "darkguard-verify"})
    ok = bool(tag and tag.get("content") == token)
    return ok, "meta tag matched" if ok else "meta tag not found or did not match"


@router.post("/orgs/{org_id}/assets/{asset_id}/verification/check")
def verify_asset(asset_id: uuid.UUID, body: VerifyIn, ctx: OrgContext = Depends(require("asset.create")),
                 db: Session = Depends(get_db)):
    a = _get(db, ctx, asset_id)
    if body.method not in ("dns_txt", "meta_tag", "well_known_file"):
        raise HTTPException(422, "method must be dns_txt, meta_tag or well_known_file")
    if a.asset_type not in WEB_TYPES:
        raise HTTPException(422, "app assets are authorised by letter upload")
    org = db.get(Organization, ctx.org_id)
    if org is not None and org.is_demo:
        # Demo workspaces never browse live sites (scans replay recorded pages), so nothing real is unlocked here.
        ok, detail = True, "demo workspace: treated as verified; scans use recorded sample pages, not the live site"
    else:
        ok, detail = _check(a, body.method)
    now = datetime.now(UTC)
    db.add(AssetAuthorization(org_id=ctx.org_id, asset_id=a.id, method=body.method, result="verified" if ok else "failed",
                              detail=detail[:1000], verified_by=ctx.user_id,
                              expires_at=now + timedelta(days=365) if ok else None))
    if ok:
        a.authorization_status, a.verification_method, a.verified_at = "verified", body.method, now
        a.authorization_expires_at = now + timedelta(days=365)
    audit.record(db, ctx.audit, "asset.verified" if ok else "asset.verification_failed", org_id=ctx.org_id,
                 resource_type="asset", resource_id=a.id, after={"method": body.method, "detail": detail[:300]},
                 result="success" if ok else "failed")
    return {"verified": ok, "detail": detail, "asset": asset_out(a)}


@router.post("/orgs/{org_id}/assets/{asset_id}/authorizations", status_code=201)
async def upload_authorization(asset_id: uuid.UUID, file: UploadFile = File(...),
                               ctx: OrgContext = Depends(require("asset.create")), db: Session = Depends(get_db)):
    """Signed authorisation letter (required for authenticated journeys and app assets). Reviewed by a platform admin."""
    a = _get(db, ctx, asset_id)
    data = await file.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(413, "file larger than 10 MB")
    if not (data.startswith(b"%PDF") or data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff"):
        raise HTTPException(415, "upload a PDF, PNG or JPEG")
    ctype = "application/pdf" if data.startswith(b"%PDF") else "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"
    ev = storage.store(db, org_id=ctx.org_id, scan_id=None, evidence_type="authorisation_letter", data=data,
                       content_type=ctype, source="manual_upload", captured_by=ctx.user_id, masked=False,
                       meta={"filename": (file.filename or "")[:200], "asset_id": str(a.id)})
    auth = AssetAuthorization(org_id=ctx.org_id, asset_id=a.id, method="authorization_letter", result="pending_review",
                              evidence_id=ev.id, detail="awaiting platform review")
    db.add(auth)
    audit.record(db, ctx.audit, "asset.authorization_uploaded", org_id=ctx.org_id, resource_type="asset",
                 resource_id=a.id, after={"evidence_id": str(ev.id)})
    return {"evidence_id": str(ev.id), "status": "pending_review"}


class TestCredsIn(BaseModel):
    username: str
    password: str
    login_url: str | None = None


@router.put("/orgs/{org_id}/assets/{asset_id}/test-account")
def set_test_account(asset_id: uuid.UUID, body: TestCredsIn, ctx: OrgContext = Depends(require("asset.create")),
                     db: Session = Depends(get_db)):
    a = _get(db, ctx, asset_id)
    has_letter = db.scalar(select(AssetAuthorization).where(AssetAuthorization.asset_id == a.id,
                                                            AssetAuthorization.method == "authorization_letter"))
    if not has_letter:
        raise HTTPException(409, "upload a signed authorisation letter before adding test credentials")
    a.test_credentials_enc = encrypt_json(body.model_dump())
    audit.record(db, ctx.audit, "asset.test_account_set", org_id=ctx.org_id, resource_type="asset", resource_id=a.id)
    return {"ok": True}
