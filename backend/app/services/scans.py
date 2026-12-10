"""Scan job creation and dispatch (shared by the API, schedules and retests)."""
import threading

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import get_settings
from app.models import DigitalAsset, ScanJob
from app.rulepacks import load_pack
from app.services import plans

SCAN_TYPES = {"single_url", "website", "product", "checkout", "subscription", "cancellation", "marketplace_page",
              "journey", "retest", "full_organization"}


def create_scan_job(db: Session, org_id, asset: DigitalAsset, *, scan_type: str, config: dict, user_id, ctx,
                    framework: str | None = None, retest_of=None) -> ScanJob:
    if scan_type not in SCAN_TYPES:
        raise HTTPException(422, f"scan_type must be one of {sorted(SCAN_TYPES)}")
    from app.models import Organization

    if asset.authorization_status != "verified" and not db.get(Organization, org_id).is_demo:
        raise HTTPException(409, "verify ownership of this asset before scanning it")
    if asset.asset_type in ("android_app", "ios_app"):
        raise HTTPException(422, "mobile app scanning (Appium) is not available in this release")
    plans.enforce(db, org_id, "scans_per_month")
    fw = framework or get_settings().default_framework
    pack = load_pack(fw)
    prev = db.query(ScanJob).filter(ScanJob.asset_id == asset.id, ScanJob.state == "completed") \
        .order_by(ScanJob.finished_at.desc()).first()
    scan = ScanJob(org_id=org_id, asset_id=asset.id, scan_type=scan_type, config=config, framework=fw,
                   framework_version=pack["version"], state="queued", triggered_by=user_id,
                   retest_of_finding_id=retest_of, previous_scan_id=prev.id if prev else None)
    db.add(scan)
    db.flush()
    audit.record(db, ctx, "scan.started", org_id=org_id, resource_type="scan", resource_id=scan.id,
                 after={"asset_id": str(asset.id), "scan_type": scan_type, "config": config, "framework": fw})
    return scan


def dispatch(org_id, scan_id) -> None:
    """Queue the scan on Celery, or (DG_CELERY_EAGER=true, local dev) run it in a background thread.
    Callers must commit the scan row first."""
    s = get_settings()
    if s.env == "test":
        from app.workers.scan_runner import execute_scan

        execute_scan(org_id, scan_id)  # synchronous in tests
        return
    if s.celery_eager:
        from app.workers.scan_runner import execute_scan

        threading.Thread(target=execute_scan, args=(org_id, scan_id), daemon=True).start()
        return
    from app.workers.celery_app import run_scan

    run_scan.delay(str(org_id), str(scan_id))
