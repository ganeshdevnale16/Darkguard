"""Celery app: scan, marketplace-sync and scheduling tasks. Run with:
    celery -A app.workers.celery_app worker -Q scans,default -l info
    celery -A app.workers.celery_app beat -l info
"""
from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings

s = get_settings()
celery = Celery("darkguard", broker=s.redis_url, backend=s.redis_url)
celery.conf.update(
    task_always_eager=s.celery_eager,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_time_limit=s.scan_timeout_seconds + 120,
    task_routes={"darkguard.run_scan": {"queue": "scans"}},
    beat_schedule={
        "scheduled-scans": {"task": "darkguard.enqueue_scheduled_scans", "schedule": crontab(minute=7)},
        "marketplace-sync": {"task": "darkguard.sync_marketplaces", "schedule": crontab(minute=27)},
        "overdue-remediation": {"task": "darkguard.flag_overdue_remediation", "schedule": crontab(minute=17, hour="*/6")},
        "evidence-retention": {"task": "darkguard.apply_retention", "schedule": crontab(minute=37, hour=2)},
    },
)


@celery.task(name="darkguard.run_scan", bind=True, max_retries=0)
def run_scan(self, org_id: str, scan_id: str):
    from app.workers.scan_runner import execute_scan

    return execute_scan(org_id, scan_id)


@celery.task(name="darkguard.sync_marketplace")
def sync_marketplace(org_id: str, connection_id: str):
    from app.marketplaces.service import sync_connection

    return sync_connection(org_id, connection_id)


@celery.task(name="darkguard.sync_marketplaces")
def sync_marketplaces():
    from app.workers.schedules import sync_due_marketplaces

    return sync_due_marketplaces()


@celery.task(name="darkguard.enqueue_scheduled_scans")
def enqueue_scheduled_scans():
    from app.workers.schedules import enqueue_due

    return enqueue_due()


@celery.task(name="darkguard.flag_overdue_remediation")
def flag_overdue_remediation():
    from app.workers.schedules import flag_overdue

    return flag_overdue()


@celery.task(name="darkguard.apply_retention")
def apply_retention():
    from app.workers.schedules import apply_retention as run

    return run()
