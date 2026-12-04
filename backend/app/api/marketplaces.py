"""Marketplace connections (credentials write-only), health test, sync, listings."""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_db, require
from app.core import audit
from app.core.crypto import decrypt_json, encrypt_json
from app.marketplaces.connectors import CONNECTORS, ConnectorError
from app.marketplaces.service import (
    connector_for,
    ensure_demo_accounts,
    sync_connection,
)
from app.models import MarketplaceConnection, MarketplaceListing
from app.services import plans

router = APIRouter(tags=["marketplaces"])


@router.get("/marketplaces")
def catalog():
    return [{"marketplace": k, "label": c.label, "methods": list(c.methods), "settings": list(c.settings_fields),
             "secrets": list(c.secret_fields), "docs_verified": c.docs_verified} for k, c in CONNECTORS.items()]


class ConnIn(BaseModel):
    marketplace: str
    display_name: str = Field(min_length=1, max_length=200)
    integration_method: str = "official_api"
    settings: dict = {}
    credentials: dict | None = None
    permission_scopes: list[str] = []
    retention_days: int = Field(default=365, ge=30, le=3650)


def conn_out(c: MarketplaceConnection) -> dict:
    out = {k: getattr(c, k) for k in ("id", "marketplace", "display_name", "integration_method", "settings",
                                      "permission_scopes", "authorization_status", "health", "last_sync_at", "last_error",
                                      "api_calls", "retention_days", "created_at")}
    out["has_credentials"] = bool(decrypt_json(c.credentials_enc))
    out["label"] = CONNECTORS[c.marketplace].label
    out["demo"] = bool((c.settings or {}).get("demo"))
    return out


def _conn(db, ctx, cid) -> MarketplaceConnection:
    c = db.get(MarketplaceConnection, cid)
    if not c or c.org_id != ctx.org_id:
        raise HTTPException(404, "connection not found")
    return c


@router.get("/orgs/{org_id}/marketplace-connections")
def list_connections(ctx: OrgContext = Depends(require("dashboard.view")), db: Session = Depends(get_db)):
    ensure_demo_accounts(db, ctx.org_id)
    return [conn_out(c) for c in db.scalars(select(MarketplaceConnection).where(
        MarketplaceConnection.org_id == ctx.org_id).order_by(MarketplaceConnection.created_at))]


@router.post("/orgs/{org_id}/marketplace-connections", status_code=201)
def create_connection(body: ConnIn, ctx: OrgContext = Depends(require("marketplace.connect")), db: Session = Depends(get_db)):
    cls = CONNECTORS.get(body.marketplace)
    if not cls:
        raise HTTPException(422, f"marketplace must be one of {sorted(CONNECTORS)}")
    if body.integration_method not in cls.methods:
        raise HTTPException(422, f"{cls.label} supports: {list(cls.methods)}")
    extra = set(body.settings) - set(cls.settings_fields)
    if extra:
        raise HTTPException(422, f"unknown settings: {sorted(extra)}")
    plans.enforce(db, ctx.org_id, "marketplaces")
    c = MarketplaceConnection(org_id=ctx.org_id, marketplace=body.marketplace, display_name=body.display_name,
                              integration_method=body.integration_method, settings=body.settings,
                              credentials_enc=encrypt_json(body.credentials) if body.credentials else None,
                              permission_scopes=body.permission_scopes, retention_days=body.retention_days,
                              authorization_status="credentials_provided" if body.credentials else "pending")
    db.add(c)
    db.flush()
    audit.record(db, ctx.audit, "marketplace.connected", org_id=ctx.org_id, resource_type="marketplace_connection",
                 resource_id=c.id, after={"marketplace": c.marketplace, "method": c.integration_method,
                                          "settings": c.settings})
    return conn_out(c)


class ConnPatch(BaseModel):
    display_name: str | None = None
    settings: dict | None = None
    credentials: dict | None = None


@router.patch("/orgs/{org_id}/marketplace-connections/{cid}")
def update_connection(cid: uuid.UUID, body: ConnPatch, ctx: OrgContext = Depends(require("marketplace.connect")),
                      db: Session = Depends(get_db)):
    c = _conn(db, ctx, cid)
    if body.display_name:
        c.display_name = body.display_name
    if body.settings is not None:
        extra = set(body.settings) - set(CONNECTORS[c.marketplace].settings_fields)
        if extra:
            raise HTTPException(422, f"unknown settings: {sorted(extra)}")
        c.settings = body.settings
    if body.credentials is not None:
        c.credentials_enc = encrypt_json(body.credentials)
        c.authorization_status = "credentials_provided"
    audit.record(db, ctx.audit, "marketplace.updated", org_id=ctx.org_id, resource_type="marketplace_connection",
                 resource_id=c.id, after={"settings": c.settings, "credentials_changed": body.credentials is not None})
    return conn_out(c)


@router.delete("/orgs/{org_id}/marketplace-connections/{cid}")
def delete_connection(cid: uuid.UUID, ctx: OrgContext = Depends(require("marketplace.connect")), db: Session = Depends(get_db)):
    c = _conn(db, ctx, cid)
    c.credentials_enc, c.health, c.authorization_status = None, "unknown", "disconnected"
    audit.record(db, ctx.audit, "marketplace.disconnected", org_id=ctx.org_id, resource_type="marketplace_connection",
                 resource_id=c.id)
    return conn_out(c)


@router.post("/orgs/{org_id}/marketplace-connections/{cid}/test")
def test_connection(cid: uuid.UUID, ctx: OrgContext = Depends(require("marketplace.connect")), db: Session = Depends(get_db)):
    c = _conn(db, ctx, cid)
    if (c.settings or {}).get("demo"):
        c.health, c.last_error, c.authorization_status = "ok", None, "verified"
        return {"ok": True, "message": f"Connected to {c.display_name} (demo account with sample listings)",
                "connection": conn_out(c)}
    try:
        conn = connector_for(c)
        msg = conn.test()
        c.api_calls += conn.calls
        c.health, c.last_error, ok = "ok", None, True
        if c.integration_method == "official_api":
            c.authorization_status = "verified"
    except ConnectorError as e:
        c.health, c.last_error, ok, msg = "error", f"{e.code}: {e}", False, str(e)
    audit.record(db, ctx.audit, "marketplace.tested", org_id=ctx.org_id, resource_type="marketplace_connection",
                 resource_id=c.id, result="success" if ok else "failed", failure_reason=None if ok else c.last_error)
    return {"ok": ok, "message": msg, "connection": conn_out(c)}


@router.post("/orgs/{org_id}/marketplace-connections/{cid}/sync")
def sync(cid: uuid.UUID, ctx: OrgContext = Depends(require("scan.start")), db: Session = Depends(get_db)):
    c = _conn(db, ctx, cid)
    if (c.settings or {}).get("demo"):
        c.authorization_status = "verified"
    elif c.authorization_status != "verified":
        raise HTTPException(409, "test the connection successfully before syncing")
    db.commit()
    return sync_connection(ctx.org_id, c.id, ctx.audit)


@router.get("/orgs/{org_id}/marketplace-connections/{cid}/listings")
def listings(cid: uuid.UUID, ctx: OrgContext = Depends(require("finding.view")), db: Session = Depends(get_db),
             q: str | None = None):
    c = _conn(db, ctx, cid)
    if (c.settings or {}).get("demo"):
        ensure_demo_accounts(db, ctx.org_id)
    query = select(MarketplaceListing).where(MarketplaceListing.connection_id == cid)
    if q:
        like = f"%{q.strip()[:100]}%"
        query = query.where(MarketplaceListing.title.ilike(like) | MarketplaceListing.external_id.ilike(like))
    rows = db.scalars(query.order_by(MarketplaceListing.external_id).limit(500))
    return [{"id": str(r.id), "external_id": r.external_id, "title": r.title, "price": r.price, "mrp": r.mrp,
             "url": r.url, "controlled_by": r.controlled_by, "updated_at": r.updated_at, "description": r.description,
             "image_evidence_id": (r.raw or {}).get("image_evidence_id"), "details": (r.raw or {}).get("details"),
             "demo": bool((r.raw or {}).get("demo"))} for r in rows]
