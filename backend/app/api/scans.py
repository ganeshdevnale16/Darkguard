"""Scan jobs: start, list, detail, cancel, retry, logs, captures, diff."""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.assets import _get as get_asset
from app.api.deps import OrgContext, get_db, require
from app.core import audit
from app.models import (
    Finding,
    MarketplaceConnection,
    MarketplaceListing,
    PageCapture,
    ScanJob,
    ScanLog,
)
from app.rulepacks import PACK_FILES, SCAN_CONTEXTS, checks, load_pack, resolve_rules
from app.services.scans import create_scan_job, dispatch

router = APIRouter(tags=["scans"])
STEP_ACTIONS = {"goto", "click", "fill", "check", "uncheck", "select", "wait", "capture"}


class JourneyStep(BaseModel):
    action: str
    url: str | None = None
    selector: str | None = None
    text: str | None = None
    value: str | None = None
    label: str | None = None
    ms: int | None = None
    capture: bool = False

    @field_validator("action")
    @classmethod
    def _a(cls, v):
        if v not in STEP_ACTIONS:
            raise ValueError(f"action must be one of {sorted(STEP_ACTIONS)}")
        return v


class Journey(BaseModel):
    name: str = Field(pattern=r"^[a-z0-9_-]{1,40}$")
    steps: list[JourneyStep] = Field(min_length=1, max_length=60)


class ScanIn(BaseModel):
    asset_id: uuid.UUID
    scan_type: str = "single_url"
    target_urls: list[str] = []
    journeys: list[Journey] = []
    framework: str = "IN-CCPA-2023"
    categories: list[str] | None = None
    rules: list[str] | None = None  # individual checks (rule IDs) within the categories; None = all
    listing_ids: list[uuid.UUID] = Field(default=[], max_length=500)  # marketplace assets: SKUs to scan
    device: str = "desktop"
    locale: str = "en-IN"
    max_pages: int = Field(default=10, ge=1, le=100)
    max_seconds: int = Field(default=600, ge=30, le=1800)
    use_ai: bool = True
    controlled_by: str | None = None  # marketplace | seller | third_party_ad | payment_provider | shared_checkout
    marketplace: str | None = None


def scan_out(s: ScanJob) -> dict:
    return {k: getattr(s, k) for k in ("id", "asset_id", "scan_type", "config", "framework", "framework_version", "state",
                                       "progress", "started_at", "finished_at", "failure_code", "failure_reason",
                                       "pages_captured", "findings_count", "notes", "created_at", "triggered_by",
                                       "retest_of_finding_id", "previous_scan_id", "diff")}


@router.post("/orgs/{org_id}/scans", status_code=201)
def start_scan(body: ScanIn, ctx: OrgContext = Depends(require("scan.start")), db: Session = Depends(get_db)):
    if body.framework not in PACK_FILES:
        raise HTTPException(422, f"framework must be one of {sorted(PACK_FILES)}")
    asset = get_asset(db, ctx, body.asset_id)
    try:
        body.rules = resolve_rules(body.framework, body.categories, body.rules)
    except ValueError as e:
        raise HTTPException(422, str(e))
    if asset.marketplace_connection_id:
        return _start_listing_scan(body, asset, ctx, db)
    if body.listing_ids:
        raise HTTPException(422, "listing_ids can only be used with a marketplace asset")
    from app.models import Organization

    demo = bool(db.get(Organization, ctx.org_id).is_demo)
    for u in body.target_urls:
        from app.scanner.ssrf import host_allowed, normalise_host

        # Demo workspaces replay the recorded DeskNest pages, so any URL is accepted there.
        if not demo and not host_allowed(normalise_host(u), [asset.identifier]):
            raise HTTPException(422, f"target URL is not on the asset's domain: {u}")
    config = body.model_dump(mode="json", exclude={"asset_id", "scan_type", "framework"})
    scan = create_scan_job(db, ctx.org_id, asset, scan_type=body.scan_type, config=config, user_id=ctx.user_id,
                           ctx=ctx.audit, framework=body.framework)
    db.commit()
    dispatch(ctx.org_id, scan.id)
    db.refresh(scan)
    return scan_out(scan)


def _start_listing_scan(body: ScanIn, asset, ctx: OrgContext, db: Session) -> dict:
    """A scan of selected SKUs of a marketplace connection. Reads the stored listing content; no browsing."""
    conn = db.get(MarketplaceConnection, asset.marketplace_connection_id)
    if not conn or conn.org_id != ctx.org_id:
        raise HTTPException(404, "marketplace connection not found")
    if not body.listing_ids:
        raise HTTPException(422, "select at least one SKU (listing_ids) for a marketplace asset")
    wanted = {str(x) for x in body.listing_ids}
    rows = [r for r in db.scalars(select(MarketplaceListing).where(MarketplaceListing.connection_id == conn.id))
            if str(r.id) in wanted]
    if len(rows) != len(wanted):
        raise HTTPException(422, "some selected SKUs do not belong to this marketplace account")
    config = body.model_dump(mode="json", exclude={"asset_id", "scan_type", "framework", "target_urls", "journeys"})
    config.update({"source": "marketplace_listings", "connection_id": str(conn.id), "marketplace": conn.marketplace,
                   "controlled_by": "seller", "listing_ids": [str(r.id) for r in rows],
                   "skus": [r.external_id for r in rows],
                   "scope_urls": [r.url or f"{conn.marketplace}://listing/{r.external_id}" for r in rows]})
    scan = create_scan_job(db, ctx.org_id, asset, scan_type="marketplace_page", config=config, user_id=ctx.user_id,
                           ctx=ctx.audit, framework=body.framework)
    db.commit()
    dispatch(ctx.org_id, scan.id)
    db.refresh(scan)
    return scan_out(scan)


WHERE = {"web": "a browser scan of your website pages", "journey": "a Checkout or Custom journey scan",
         "subscription": "a Subscription + cancellation scan", "listing": "a marketplace SKU scan"}


def _why_not(chk: dict, contexts: set[str]) -> str:
    if not chk["available"]:
        return "Detector not built yet."
    needs = " or ".join(WHERE[w] for w in chk["works_on"])
    if contexts == {"listing"}:
        return f"Not possible on listing content (it has no buttons, cart or page reloads). Needs {needs}."
    return f"Needs {needs}. Change the scan type above to use it."


@router.get("/orgs/{org_id}/frameworks/{framework}/checks")
def framework_checks(framework: str, scan_type: str = "single_url", ctx: OrgContext = Depends(require("scan.start"))):
    """Category -> individual checks tree for the New scan form. `applicable` says whether the check can run in
    the given scan type ('listings' for SKU scans of a marketplace asset)."""
    if framework not in PACK_FILES:
        raise HTTPException(404, "unknown framework")
    contexts = SCAN_CONTEXTS.get(scan_type, {"web"})
    out = []
    for c in load_pack(framework)["categories"]:
        items = []
        for chk in checks(framework, c["code"]):
            ok = chk["available"] and bool(contexts & set(chk["works_on"]))
            reason = None if ok else _why_not(chk, contexts)
            items.append({**chk, "applicable": ok, "reason": reason})
        out.append({"code": c["code"], "name": c["official_name"], "annexure_item": c["annexure_item"],
                    "detector_available": c.get("detector_available", False), "checks": items})
    return out


@router.get("/orgs/{org_id}/scans")
def list_scans(ctx: OrgContext = Depends(require("finding.view")), db: Session = Depends(get_db),
               asset_id: uuid.UUID | None = None, state: str | None = None, limit: int = Query(50, le=200)):
    q = select(ScanJob).where(ScanJob.org_id == ctx.org_id)
    if asset_id:
        q = q.where(ScanJob.asset_id == asset_id)
    if state:
        q = q.where(ScanJob.state == state)
    if ctx.assigned_only:
        q = q.where(ScanJob.asset_id.in_([uuid.UUID(a) for a in (ctx.assigned_asset_ids or [])]))
    return [scan_out(s) for s in db.scalars(q.order_by(ScanJob.created_at.desc()).limit(limit))]


def _scan(db, ctx, scan_id) -> ScanJob:
    s = db.get(ScanJob, scan_id)
    if not s or s.org_id != ctx.org_id:
        raise HTTPException(404, "scan not found")
    if ctx.assigned_only:
        get_asset(db, ctx, s.asset_id)
    return s


@router.get("/orgs/{org_id}/scans/{scan_id}")
def get_scan(scan_id: uuid.UUID, ctx: OrgContext = Depends(require("finding.view")), db: Session = Depends(get_db)):
    s = _scan(db, ctx, scan_id)
    out = scan_out(s)
    out["findings"] = [{"id": str(f.id), "category_name": f.category_name, "severity": f.severity, "status": f.status,
                        "url": f.url} for f in db.scalars(select(Finding).where(Finding.last_seen_scan_id == s.id))]
    return out


@router.post("/orgs/{org_id}/scans/{scan_id}/cancel")
def cancel_scan(scan_id: uuid.UUID, ctx: OrgContext = Depends(require("scan.cancel")), db: Session = Depends(get_db)):
    s = _scan(db, ctx, scan_id)
    if s.state in ("completed", "failed", "cancelled"):
        raise HTTPException(409, f"scan already {s.state}")
    s.state, s.finished_at = "cancelled", datetime.now(UTC)
    audit.record(db, ctx.audit, "scan.cancelled", org_id=ctx.org_id, resource_type="scan", resource_id=s.id)
    return scan_out(s)


@router.post("/orgs/{org_id}/scans/{scan_id}/retry", status_code=201)
def retry_scan(scan_id: uuid.UUID, ctx: OrgContext = Depends(require("scan.start")), db: Session = Depends(get_db)):
    s = _scan(db, ctx, scan_id)
    if s.state not in ("failed", "cancelled", "needs_manual_intervention"):
        raise HTTPException(409, "only failed, cancelled or blocked scans can be retried")
    asset = get_asset(db, ctx, s.asset_id)
    new = create_scan_job(db, ctx.org_id, asset, scan_type=s.scan_type, config=s.config, user_id=ctx.user_id,
                          ctx=ctx.audit, framework=s.framework)
    db.commit()
    dispatch(ctx.org_id, new.id)
    db.refresh(new)
    return scan_out(new)


@router.get("/orgs/{org_id}/scans/{scan_id}/logs")
def scan_logs(scan_id: uuid.UUID, ctx: OrgContext = Depends(require("finding.view")), db: Session = Depends(get_db),
              after: int = 0):
    _scan(db, ctx, scan_id)
    rows = db.scalars(select(ScanLog).where(ScanLog.scan_id == scan_id, ScanLog.id > after).order_by(ScanLog.id).limit(500))
    return [{"id": r.id, "level": r.level, "message": r.message, "data": r.data, "at": r.created_at} for r in rows]


@router.get("/orgs/{org_id}/scans/{scan_id}/captures")
def scan_captures(scan_id: uuid.UUID, ctx: OrgContext = Depends(require("evidence.access")), db: Session = Depends(get_db)):
    _scan(db, ctx, scan_id)
    rows = db.scalars(select(PageCapture).where(PageCapture.scan_id == scan_id).order_by(PageCapture.step_index))
    return [{"id": str(c.id), "step_index": c.step_index, "label": c.step_label, "url": c.url,
             "journey": c.data.get("journey"), "title": c.data.get("title"),
             "prices": c.data.get("prices", [])[:30], "timers": c.data.get("timers", []),
             "screenshot_evidence_id": str(c.screenshot_evidence_id), "dom_evidence_id": str(c.dom_evidence_id)}
            for c in rows]
