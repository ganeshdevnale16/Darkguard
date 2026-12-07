"""Marketplace sync: pull the seller's listings through an official API, store them, and run the
text-based detectors (False Urgency) on listing content. Listing content is seller-controlled."""
import json
from datetime import UTC, datetime

from sqlalchemy import select, text

from app.core import audit
from app.core.crypto import decrypt_json
from app.core.db import scoped_session
from app.core.notify import notify
from app.detection.base import Capture
from app.detection.pipeline import ai_classifier, detect, persist
from app.evidence import storage
from app.marketplaces import labels as label_checks
from app.marketplaces.connectors import CONNECTORS, ConnectorError, Listing
from app.models import DigitalAsset, MarketplaceConnection, MarketplaceListing, ScanJob
from app.rulepacks import load_pack


def connector_for(conn: MarketplaceConnection):
    return CONNECTORS[conn.marketplace](conn.settings or {}, decrypt_json(conn.credentials_enc))


def ensure_asset(db, conn: MarketplaceConnection) -> DigitalAsset:
    asset = db.scalar(select(DigitalAsset).where(DigitalAsset.org_id == conn.org_id,
                                                 DigitalAsset.marketplace_connection_id == conn.id))
    if asset:
        return asset
    identifier = f"{conn.marketplace}:{conn.id}"
    asset = DigitalAsset(org_id=conn.org_id, name=f"{conn.display_name} listings", asset_type="marketplace_storefront",
                         identifier=identifier, verification_token="marketplace-api",
                         authorization_status="verified", verification_method="marketplace_api",
                         verified_at=datetime.now(UTC), marketplace_connection_id=conn.id)
    db.add(asset)
    db.flush()
    return asset


def sync_connection(org_id, connection_id, ctx=None) -> dict:
    ctx = ctx or audit.SYSTEM
    with scoped_session(org_id) as db:
        conn = db.get(MarketplaceConnection, connection_id)
        if (conn.settings or {}).get("demo"):
            # Demo workspace: no real seller account; re-check the stored sample listings.
            from app.demo import listings as demo_listings

            items = demo_listings.as_listings(conn.marketplace)
            if not items:  # a demo account of another marketplace: re-check what is stored
                rows = db.scalars(select(MarketplaceListing).where(MarketplaceListing.connection_id == conn.id)).all()
                items = [Listing(r.external_id, r.title, r.description, r.price, r.mrp, r.url, r.controlled_by, r.raw)
                         for r in rows]
            for it in items:
                row = db.scalar(select(MarketplaceListing).where(MarketplaceListing.connection_id == conn.id,
                                                                 MarketplaceListing.external_id == it.external_id))
                if not row:
                    row = MarketplaceListing(org_id=org_id, connection_id=conn.id, external_id=it.external_id,
                                             title=it.title)
                    db.add(row)
                row.title, row.description, row.price, row.mrp, row.url = it.title, it.description, it.price, it.mrp, it.url
                row.raw = {**(row.raw or {}), **(it.raw or {})}
            db.flush()
            conn.health, conn.last_error, conn.last_sync_at = "ok", None, datetime.now(UTC)
            conn.api_calls += 2
            return {"synced": len(items), "note": "demo data", **check_listings(db, conn, items, use_ai=False)}
        if conn.integration_method != "official_api":
            return {"synced": 0, "note": "this connection has no API; upload evidence or run an authorised scan"}
        try:
            c = connector_for(conn)
            items = c.listings()
            conn.api_calls += c.calls
        except ConnectorError as e:
            conn.health, conn.last_error = "error", f"{e.code}: {e}"
            audit.record(db, ctx, "marketplace.sync_failed", org_id=org_id, resource_type="marketplace_connection",
                         resource_id=conn.id, result="failed", failure_reason=e.code)
            notify(db, org_id, permission="marketplace.connect", kind="marketplace.connection_failed",
                   title=f"{conn.display_name}: sync failed", body=str(e), link="/marketplaces",
                   dedup_key=f"mkt:{conn.id}:{datetime.now(UTC).date()}")
            return {"synced": 0, "error": str(e)}
        for it in items:
            row = db.scalar(select(MarketplaceListing).where(MarketplaceListing.connection_id == conn.id,
                                                             MarketplaceListing.external_id == it.external_id))
            if not row:
                row = MarketplaceListing(org_id=org_id, connection_id=conn.id, external_id=it.external_id)
                db.add(row)
            row.title, row.description, row.price, row.mrp, row.url = it.title, it.description, it.price, it.mrp, it.url
            row.controlled_by, row.raw = it.controlled_by, it.raw
        conn.health, conn.last_error, conn.last_sync_at = "ok", None, datetime.now(UTC)
        result = check_listings(db, conn, items)
        audit.record(db, ctx, "marketplace.synced", org_id=org_id, resource_type="marketplace_connection",
                     resource_id=conn.id, after={"listings": len(items), "detections": result["detections"]})
        return {"synced": len(items), **result}


MARKET_NAMES = {"amazon_in": "Amazon", "flipkart": "Flipkart", "meesho": "Meesho", "myntra": "Myntra"}

# Categories whose checks can read listing content (see `works_on: listing` in the rule pack).
LISTING_CATEGORIES = ["FALSE_URGENCY", "DRIP_PRICING", "CONFIRM_SHAMING"]


def check_listings(db, conn: MarketplaceConnection, items: list, use_ai: bool = True, scan: ScanJob | None = None,
                   categories: list[str] | None = None, rules: list[str] | None = None) -> dict:
    """Stores each listing's content as evidence and runs the listing checks on it (one marketplace scan).
    Sync creates its own scan; a SKU scan started from the Scan Engine passes its queued scan job."""
    org_id = conn.org_id
    if scan is None:
        asset = ensure_asset(db, conn)
        pack = load_pack("IN-CCPA-2023")
        scan = ScanJob(org_id=org_id, asset_id=asset.id, scan_type="marketplace_page", framework=pack["framework"],
                       framework_version=pack["version"], state="running", started_at=datetime.now(UTC),
                       config={"source": "marketplace_api", "connection_id": str(conn.id),
                               "marketplace": conn.marketplace, "controlled_by": "seller"})
        db.add(scan)
        db.flush()
    cats = [c for c in (categories or LISTING_CATEGORIES) if c in LISTING_CATEGORIES]
    caps = []
    labels = []  # labelling checks per SKU (MRP, net quantity, manufacturer, origin, MRP vs your website)
    refs = label_checks.website_prices(db, org_id)
    for i, it in enumerate(items):
        url = it.url or f"{conn.marketplace}://listing/{it.external_id}"
        ev = storage.store(db, org_id=org_id, scan_id=scan.id, evidence_type="extracted_text", source="marketplace_api",
                           data=json.dumps({"external_id": it.external_id, "title": it.title,
                                            "description": it.description, "price": it.price, "mrp": it.mrp,
                                            "url": it.url}, ensure_ascii=False).encode(),
                           content_type="application/json", url=url,
                           meta={"marketplace": conn.marketplace, "listing": it.external_id})
        ev_ids = [str(ev.id)]
        if (it.raw or {}).get("demo"):
            from app.demo import listings as demo_listings

            img = demo_listings.image_path(it.external_id)
            if img.exists():
                shot = storage.store(db, org_id=org_id, scan_id=scan.id, evidence_type="screenshot_full",
                                     source="marketplace_api", data=img.read_bytes(), content_type="image/png", url=url,
                                     meta={"marketplace": conn.marketplace, "listing": it.external_id, "demo": True})
                ev_ids.insert(0, str(shot.id))
                row = db.scalar(select(MarketplaceListing).where(MarketplaceListing.connection_id == conn.id,
                                                                 MarketplaceListing.external_id == it.external_id))
                if row:
                    row.raw = {**(row.raw or {}), "image_evidence_id": str(shot.id)}
        text = (it.raw or {}).get("page_text") or f"{it.title}. {it.description or ''}"
        res = label_checks.check_listing(text, it.title, it.mrp, refs, MARKET_NAMES.get(conn.marketplace, conn.marketplace))
        labels.append({"sku": it.external_id, "title": it.title, "url": url, "price": it.price, "mrp": it.mrp,
                       "evidence_ids": ev_ids, **res})
        caps.append(Capture(i, f"listing {it.external_id}", "listings", url,
                            {"text": text, "prices": [], "controls": [], "checkboxes": []}, ev_ids))
    detections, notes = detect(caps, cats, ai_classifier(db, org_id, scan.id) if use_ai else None, rules=rules) \
        if cats else ([], ["none of the selected categories has a check that reads listing content"])
    diff = persist(db, scan, detections, use_ai=use_ai)
    scan.state, scan.finished_at, scan.pages_captured = "completed", datetime.now(UTC), len(items)
    scan.findings_count, scan.notes, scan.diff, scan.progress = len(detections), notes, diff, 100
    scan.config = {**(scan.config or {}), "label_checks": labels}
    return {"detections": len(detections), "scan_id": str(scan.id),
            "label_issues": sum(1 for x in labels if x["issues"])}


def listing_objects(rows) -> list[Listing]:
    return [Listing(r.external_id, r.title, r.description, r.price, r.mrp, r.url, r.controlled_by, r.raw or {})
            for r in rows]


def run_listing_scan(org_id, scan_id) -> str:
    """Executes a Scan Engine job over selected SKUs of a marketplace connection (config.listing_ids)."""
    from app.workers.scan_runner import _notify_results

    with scoped_session(org_id) as db:
        scan = db.get(ScanJob, scan_id)
        if not scan or scan.state in ("cancelled", "completed"):
            return scan.state if scan else "missing"
        cfg = scan.config
        conn = db.get(MarketplaceConnection, cfg["connection_id"])
        ids = [str(x) for x in cfg.get("listing_ids", [])]
        rows = [r for r in db.scalars(select(MarketplaceListing).where(MarketplaceListing.connection_id == conn.id))
                if str(r.id) in ids]
        scan.state, scan.started_at, scan.progress = "running", datetime.now(UTC), 10
        result = check_listings(db, conn, listing_objects(rows), use_ai=bool(cfg.get("use_ai", True)), scan=scan,
                                categories=cfg.get("categories"), rules=cfg.get("rules"))
        missing = len(ids) - len(rows)
        if missing:
            scan.notes = (scan.notes or []) + [f"{missing} selected listing(s) no longer exist and were skipped"]
        asset = db.get(DigitalAsset, scan.asset_id)
        asset.last_scanned_at = scan.finished_at
        audit.record(db, audit.SYSTEM, "scan.completed", org_id=org_id, resource_type="scan", resource_id=scan.id,
                     after={"listings": len(rows), "detections": result["detections"],
                            "new_findings": len(scan.diff["new"])})
        for fid in scan.diff["new"] + scan.diff["reappeared"]:
            audit.record(db, audit.SYSTEM, "finding.created" if fid in scan.diff["new"] else "finding.reopened",
                         org_id=org_id, resource_type="finding", resource_id=fid)
        _notify_results(db, scan, scan.diff)
        return scan.state


def ensure_demo_accounts(db, org_id) -> bool:
    """Demo workspaces only: adds any demo marketplace account, SKU or SKU text that is newer than the workspace
    (workspaces created before a demo-data update). Returns True when something changed."""
    from app.demo import listings as demo_listings
    from app.models import Organization

    org = db.get(Organization, org_id)
    if not org or not org.is_demo:
        return False
    # Two page loads can top up at the same time; serialise them per workspace (lock ends with the transaction).
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"demo-topup:{org_id}"})
    changed = False
    conns = {c.marketplace: c for c in db.scalars(select(MarketplaceConnection).where(
        MarketplaceConnection.org_id == org_id)) if (c.settings or {}).get("demo")}
    for market, (label, _short, method) in demo_listings.MARKETS.items():
        conn = conns.get(market)
        if not conn:
            conn = MarketplaceConnection(org_id=org_id, marketplace=market, display_name=label,
                                         integration_method=method, settings={"demo": True},
                                         permission_scopes=["listings:read"], authorization_status="verified",
                                         health="ok", last_sync_at=datetime.now(UTC))
            db.add(conn)
            db.flush()
        rows = {r.external_id: r for r in db.scalars(select(MarketplaceListing).where(
            MarketplaceListing.connection_id == conn.id))}
        to_check = []
        for it in demo_listings.as_listings(market):
            row = rows.get(it.external_id)
            if (row and row.description == it.description and row.title == it.title and float(row.mrp or 0) == it.mrp
                    and (row.raw or {}).get("details") == (it.raw or {}).get("details")):
                continue
            if not row:
                row = MarketplaceListing(org_id=org_id, connection_id=conn.id, external_id=it.external_id,
                                         title=it.title)
                db.add(row)
            row.title, row.description, row.price, row.mrp, row.url = it.title, it.description, it.price, it.mrp, it.url
            row.raw = {**(row.raw or {}), **(it.raw or {})}
            to_check.append(it)
        if to_check:
            db.flush()
            check_listings(db, conn, to_check, use_ai=False)
            changed = True
        else:
            ensure_asset(db, conn)
    return changed
