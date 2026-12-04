"""Executes one scan job end to end. Called by the Celery task, or in-process when DG_CELERY_EAGER=true."""
import json
import logging
import traceback
from datetime import UTC, datetime
from urllib.parse import urlsplit

from app.core import audit
from app.core.config import get_settings
from app.core.db import scoped_session
from app.core.notify import notify
from app.detection.base import Capture
from app.detection.pipeline import ai_classifier, detect, persist
from app.evidence import storage
from app.models import DigitalAsset, Organization, PageCapture, ScanJob, ScanLog
from app.scanner.browser import JourneyRunner, ManualIntervention
from app.scanner.ssrf import BlockedTarget, normalise_host

log = logging.getLogger("darkguard.scan")


def _log(org_id, scan_id):
    def write(level, message, data=None):
        with scoped_session(org_id) as db:
            db.add(ScanLog(org_id=org_id, scan_id=scan_id, level=level, message=message[:2000], data=data))
    return write


def _progress(org_id, scan_id, **fields):
    with scoped_session(org_id) as db:
        scan = db.get(ScanJob, scan_id)
        for k, v in fields.items():
            setattr(scan, k, v)


def store_captures(db, org_id, scan_id, captures, device: str = "desktop", locale: str = "en-IN") -> list[Capture]:
    """Stores screenshot, DOM and extracted data of each captured page as hashed evidence."""
    caps: list[Capture] = []
    for c in captures:
        shot = storage.store(db, org_id=org_id, scan_id=scan_id, evidence_type="screenshot_full", data=c.screenshot,
                             content_type="image/png", url=c.url, meta={"step": c.label, "journey": c.journey,
                                                                        "device": device, "locale": locale})
        dom = storage.store(db, org_id=org_id, scan_id=scan_id, evidence_type="dom_snapshot", data=c.dom,
                            content_type="text/html", url=c.url, meta={"step": c.label, "journey": c.journey})
        extracted = storage.store(db, org_id=org_id, scan_id=scan_id, evidence_type="extracted_text",
                                  data=json.dumps(c.data, ensure_ascii=False).encode(), content_type="application/json",
                                  url=c.url, meta={"step": c.label, "journey": c.journey})
        db.add(PageCapture(org_id=org_id, scan_id=scan_id, step_index=c.index, step_label=c.label, url=c.url,
                           data={**c.data, "journey": c.journey, "action": c.action},
                           screenshot_evidence_id=shot.id, dom_evidence_id=dom.id))
        caps.append(Capture(c.index, c.label, c.journey, c.url, c.data, [str(shot.id), str(dom.id), str(extracted.id)],
                            c.action))
    return caps


def build_journeys(scan: ScanJob, asset: DigitalAsset) -> tuple[list[dict], str | None, int]:
    cfg = scan.config
    if cfg.get("journeys"):
        return cfg["journeys"], None, 0
    targets = cfg.get("target_urls") or ([asset.base_url] if asset.base_url else [])
    if scan.scan_type == "website":
        return [], targets[0] if targets else None, min(int(cfg.get("max_pages", 10)), get_settings().scan_max_pages)
    steps = [{"action": "goto", "url": u, "label": urlsplit(u).path or "/"} for u in targets]
    return [{"name": cfg.get("journey_name", "main"), "steps": steps}], None, 0


def execute_scan(org_id, scan_id) -> str:
    write = _log(org_id, scan_id)
    with scoped_session(org_id) as db:
        scan = db.get(ScanJob, scan_id)
        source = (scan.config or {}).get("source") if scan else None
        skus = list((scan.config or {}).get("skus", [])) if scan else []
    if source == "marketplace_listings":  # selected SKUs of a marketplace connection: no browser needed
        from app.marketplaces.service import run_listing_scan

        write("info", "listing scan started", {"skus": skus})
        try:
            state = run_listing_scan(org_id, scan_id)
        except Exception as e:
            log.exception("listing scan %s crashed", scan_id)
            write("error", f"listing scan error: {type(e).__name__}: {e}")
            return _finish_failed(org_id, scan_id, "failed", "scanner_error", f"{type(e).__name__}: {str(e)[:300]}")
        write("info", f"listing scan {state}")
        return state
    with scoped_session(org_id) as db:
        scan = db.get(ScanJob, scan_id)
        if not scan or scan.state in ("cancelled", "completed"):
            return scan.state if scan else "missing"
        asset = db.get(DigitalAsset, scan.asset_id)
        now = datetime.now(UTC)
        if asset.authorization_status != "verified" or (asset.authorization_expires_at and asset.authorization_expires_at < now):
            scan.state, scan.failure_code = "failed", "not_authorized"
            scan.failure_reason = "asset ownership/authorisation is not verified or has expired"
            scan.finished_at = now
            audit.record(db, audit.SYSTEM, "scan.failed", org_id=org_id, resource_type="scan", resource_id=scan_id,
                         result="failed", failure_reason=scan.failure_code)
            return scan.state
        scan.state, scan.started_at, scan.progress = "running", now, 5
        journeys, crawl_start, crawl_pages = build_journeys(scan, asset)
        allowed = [asset.identifier] + list(asset.allowed_third_party_domains or [])
        device, locale = scan.config.get("device", "desktop"), scan.config.get("locale", "en-IN")
        categories = scan.config.get("categories")
        max_seconds = int(scan.config.get("max_seconds", get_settings().scan_timeout_seconds))
        is_demo = bool(db.get(Organization, org_id).is_demo)
    write("info", "scan started", {"journeys": [j.get("name") for j in journeys], "crawl": crawl_pages})

    try:
        if is_demo:
            # Demo workspaces replay the recorded DeskNest pages; detection below runs for real.
            from app.demo.fixture import replay

            names = [j.get("name") for j in journeys if j.get("name") in ("checkout", "signup", "cancel")]
            result = replay(names or None)
        else:
            runner = JourneyRunner(allowed, device=device, locale=locale, max_seconds=max_seconds, log=write)
            result = runner.run(journeys, start_url=crawl_start, crawl=crawl_pages)
    except ManualIntervention as e:
        write("warn", str(e))
        return _finish_failed(org_id, scan_id, "needs_manual_intervention", "bot_protection", str(e))
    except BlockedTarget as e:
        write("error", str(e))
        return _finish_failed(org_id, scan_id, "failed", "blocked_target", str(e))
    except Exception as e:  # browser crash, timeout, etc.
        log.exception("scan %s crashed", scan_id)
        write("error", f"scanner error: {type(e).__name__}: {e}", {"trace": traceback.format_exc()[-2000:]})
        return _finish_failed(org_id, scan_id, "failed", "scanner_error", f"{type(e).__name__}: {str(e)[:300]}")

    _progress(org_id, scan_id, progress=60, pages_captured=len(result.captures))
    with scoped_session(org_id) as db:
        scan = db.get(ScanJob, scan_id)
        if scan.state == "cancelled":
            return "cancelled"
        caps = store_captures(db, org_id, scan_id, result.captures, device, locale)
        if result.downloads:
            storage.store(db, org_id=org_id, scan_id=scan_id, evidence_type="network_meta",
                          data=json.dumps({"refused_downloads": result.downloads}).encode(),
                          content_type="application/json", meta={"kind": "downloads"})
        use_ai = bool(scan.config.get("use_ai", True))
        detections, notes = detect(caps, categories, ai_classifier(db, org_id, scan_id) if use_ai else None,
                                   rules=scan.config.get("rules"))
        diff = persist(db, scan, detections, use_ai=use_ai)
        scan.state, scan.progress, scan.finished_at = "completed", 100, datetime.now(UTC)
        scan.notes = result.notes + notes + ([f"{result.blocked_requests} request(s) blocked by the network guard"]
                                             if result.blocked_requests else [])
        scan.findings_count = len(detections)
        scan.diff = diff
        asset = db.get(DigitalAsset, scan.asset_id)
        asset.last_scanned_at = scan.finished_at
        audit.record(db, audit.SYSTEM, "scan.completed", org_id=org_id, resource_type="scan", resource_id=scan_id,
                     after={"pages": len(caps), "detections": len(detections), "new_findings": len(diff["new"])})
        for fid in diff["new"] + diff["reappeared"]:
            audit.record(db, audit.SYSTEM, "finding.created" if fid in diff["new"] else "finding.reopened",
                         org_id=org_id, resource_type="finding", resource_id=fid)
        _notify_results(db, scan, diff)
    write("info", "scan completed", {"detections": len(detections)})
    return "completed"


def _notify_results(db, scan: ScanJob, diff: dict):
    from app.models import Finding

    notify(db, scan.org_id, permission="scan.start", kind="scan.completed", title="Scan completed",
           body=f"{len(diff['new'])} new potential finding(s).", link=f"/scans/{scan.id}", dedup_key=f"scan:{scan.id}:done")
    for fid in diff["new"] + diff["reappeared"]:
        f = db.get(Finding, fid)
        if f.severity in ("critical", "high"):
            notify(db, scan.org_id, permission="finding.view", kind=f"finding.{f.severity}",
                   title=f"New {f.severity} potential finding: {f.category_name}", body=f.observation[:300],
                   link=f"/findings/{f.id}", dedup_key=f"finding:{f.id}:{f.status}")


def _finish_failed(org_id, scan_id, state: str, code: str, reason: str) -> str:
    with scoped_session(org_id) as db:
        scan = db.get(ScanJob, scan_id)
        scan.state, scan.failure_code, scan.failure_reason = state, code, reason[:2000]
        scan.finished_at = datetime.now(UTC)
        audit.record(db, audit.SYSTEM, "scan.failed", org_id=org_id, resource_type="scan", resource_id=scan_id,
                     result="failed", failure_reason=code)
        notify(db, org_id, permission="scan.start", kind="scan.failed",
               title="Scan needs attention" if state == "needs_manual_intervention" else "Scan failed",
               body=reason[:300], link=f"/scans/{scan_id}", dedup_key=f"scan:{scan_id}:failed")
    return state


def _host(asset: DigitalAsset) -> str:
    return normalise_host(asset.identifier)
