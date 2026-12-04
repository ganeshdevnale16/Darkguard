"""Marketplace sync: pull the seller's listings through an official API, store them, and run the
text-based detectors (False Urgency) on listing content. Listing content is seller-controlled."""
import json
from datetime import UTC, datetime

from sqlalchemy import select

from app.core import audit
from app.core.crypto import decrypt_json
from app.core.db import scoped_session
from app.core.notify import notify
from app.detection.base import Capture
from app.detection.pipeline import ai_classifier, detect, persist
from app.evidence import storage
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


def check_listings(db, conn: MarketplaceConnection, items: list, use_ai: bool = True) -> dict:
    """Stores each listing's content as evidence and runs the text detectors on it (one marketplace scan)."""
    org_id = conn.org_id
    asset = ensure_asset(db, conn)
    pack = load_pack("IN-CCPA-2023")
    scan = ScanJob(org_id=org_id, asset_id=asset.id, scan_type="marketplace_page", framework=pack["framework"],
                   framework_version=pack["version"], state="running", started_at=datetime.now(UTC),
                   config={"source": "marketplace_api", "connection_id": str(conn.id), "marketplace": conn.marketplace,
                           "controlled_by": "seller"})
    db.add(scan)
    db.flush()
    caps = []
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
        caps.append(Capture(i, f"listing {it.external_id}", "listings", url,
                            {"text": text, "prices": [], "controls": [], "checkboxes": []}, ev_ids))
    detections, notes = detect(caps, ["FALSE_URGENCY"], ai_classifier(db, org_id, scan.id) if use_ai else None)
    diff = persist(db, scan, detections, use_ai=use_ai)
    scan.state, scan.finished_at, scan.pages_captured = "completed", datetime.now(UTC), len(items)
    scan.findings_count, scan.notes, scan.diff, scan.progress = len(detections), notes, diff, 100
    return {"detections": len(detections), "scan_id": str(scan.id)}
