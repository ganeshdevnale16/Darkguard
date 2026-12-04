"""Platform jobs that iterate over tenants: scheduled scans, overdue remediation, evidence retention.

They read across tenants through the BYPASSRLS system role, then do every write
inside a normal tenant-scoped session so RLS and auditing still apply."""
from datetime import UTC, datetime, timedelta

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import get_settings
from app.core.db import scoped_session
from app.core.notify import notify
from app.models import (
    DigitalAsset,
    Evidence,
    Finding,
    FindingEvidence,
    RemediationTask,
    ScanJob,
)

INTERVALS = {"daily": timedelta(days=1), "weekly": timedelta(days=7), "monthly": timedelta(days=30)}


def _system_session() -> Session:
    return Session(create_engine(get_settings().database_system_url))


def enqueue_due() -> int:
    from app.services.scans import create_scan_job, dispatch

    now = datetime.now(UTC)
    with _system_session() as sysdb:
        assets = sysdb.scalars(select(DigitalAsset).where(DigitalAsset.scan_frequency.in_(INTERVALS),
                                                          DigitalAsset.authorization_status == "verified",
                                                          DigitalAsset.deleted_at.is_(None))).all()
        due = [(a.org_id, a.id) for a in assets
               if not a.last_scanned_at or a.last_scanned_at + INTERVALS[a.scan_frequency] <= now]
    count = 0
    for org_id, asset_id in due:
        with scoped_session(org_id) as db:
            asset = db.get(DigitalAsset, asset_id)
            # Repeat the last journey someone set up for this asset (home -> product -> cart ...); otherwise crawl the site.
            last = db.scalar(select(ScanJob).where(ScanJob.asset_id == asset_id, ScanJob.config["journeys"].isnot(None))
                             .order_by(ScanJob.created_at.desc()).limit(1))
            if last:
                scan_type, config = last.scan_type, {**last.config, "trigger": "schedule"}
            else:
                scan_type = "website" if asset.base_url else "single_url"
                config = {"target_urls": [asset.base_url] if asset.base_url else [], "max_pages": 10,
                          "trigger": "schedule"}
            scan = create_scan_job(db, org_id, asset, scan_type=scan_type, config=config, user_id=None,
                                   ctx=audit.SYSTEM)
            asset.last_scanned_at = now  # prevents double-enqueue if the worker is slow
        dispatch(org_id, scan.id)
        count += 1
    return count


MARKETPLACE_SYNC_EVERY = timedelta(days=1)


def sync_due_marketplaces() -> int:
    """Daily re-check of every seller account connected through an official API (no clicks needed)."""
    from app.marketplaces.service import sync_connection
    from app.models import MarketplaceConnection

    now = datetime.now(UTC)
    with _system_session() as sysdb:
        conns = sysdb.scalars(select(MarketplaceConnection).where(
            MarketplaceConnection.integration_method == "official_api",
            MarketplaceConnection.authorization_status == "verified")).all()
        due = [(c.org_id, c.id) for c in conns
               if not c.last_sync_at or c.last_sync_at + MARKETPLACE_SYNC_EVERY <= now]
    for org_id, conn_id in due:
        try:
            sync_connection(org_id, conn_id)
        except Exception:  # one broken account must not stop the others
            import logging

            logging.getLogger(__name__).exception("scheduled marketplace sync failed for %s", conn_id)
    return len(due)


def run_all_due() -> dict:
    """Everything the scheduler does, in one call (used by the in-process scheduler on single-service deploys)."""
    return {"scans": enqueue_due(), "marketplaces": sync_due_marketplaces(), "overdue": flag_overdue()}


def start_in_process_scheduler(every_seconds: int = 900) -> None:
    """Free/single-service deploys have no Celery beat: run the scheduled jobs from a background thread."""
    import logging
    import threading
    import time

    log = logging.getLogger("darkguard.scheduler")

    def loop():
        time.sleep(60)  # let the app finish starting
        while True:
            try:
                log.info("scheduled jobs: %s", run_all_due())
            except Exception:
                log.exception("scheduled jobs failed")
            time.sleep(every_seconds)

    threading.Thread(target=loop, name="darkguard-scheduler", daemon=True).start()


def flag_overdue() -> int:
    now = datetime.now(UTC)
    with _system_session() as sysdb:
        rows = sysdb.execute(select(RemediationTask.org_id, RemediationTask.id).where(
            RemediationTask.due_date < now, RemediationTask.status.in_(("open", "in_progress")))).all()
    for org_id, task_id in rows:
        with scoped_session(org_id) as db:
            t = db.get(RemediationTask, task_id)
            notify(db, org_id, permission="remediation.update", kind="remediation.overdue",
                   title="Remediation overdue", body=t.recommended_fix[:200], link=f"/findings/{t.finding_id}",
                   dedup_key=f"overdue:{task_id}:{now.date()}",
                   user_ids=[t.owner_id] if t.owner_id else None)
    return len(rows)


def apply_retention() -> int:
    from pathlib import Path

    now = datetime.now(UTC)
    open_statuses = ("pending_review", "verified", "assigned", "remediation_in_progress", "pending_validation",
                     "requires_legal_review", "reopened")
    with _system_session() as sysdb:
        expired = sysdb.execute(select(Evidence.org_id, Evidence.id).where(
            Evidence.retention_until < now, Evidence.storage_key != "deleted")).all()
    removed = 0
    for org_id, eid in expired:
        with scoped_session(org_id) as db:
            linked_open = db.scalar(select(Finding.id).join(FindingEvidence, FindingEvidence.finding_id == Finding.id)
                                    .where(FindingEvidence.evidence_id == eid, Finding.status.in_(open_statuses)).limit(1))
            if linked_open:
                continue  # never delete evidence behind an open finding
            ev = db.get(Evidence, eid)
            s = get_settings()
            if s.evidence_backend == "local":
                Path(s.evidence_dir, ev.storage_key).unlink(missing_ok=True)
            else:
                from app.evidence.storage import _s3

                _s3().delete_object(Bucket=s.s3_bucket, Key=ev.storage_key)
            ev.meta = {**ev.meta, "deleted_at": now.isoformat(), "tombstone_sha256": ev.sha256}
            ev.storage_key = "deleted"
            audit.record(db, audit.SYSTEM, "evidence.retention_deleted", org_id=org_id, resource_type="evidence",
                         resource_id=eid)
            removed += 1
    return removed
