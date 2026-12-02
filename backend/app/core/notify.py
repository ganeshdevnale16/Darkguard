"""In-app notifications (+ email for urgent kinds), de-duplicated per user by dedup_key."""
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import mailer
from app.core.permissions import permissions_for
from app.models import Membership, Notification

EMAIL_KINDS = {"finding.critical", "finding.high", "scan.failed", "remediation.overdue", "finding.reopened",
               "marketplace.connection_failed"}


def notify(db: Session, org_id, *, permission: str, kind: str, title: str, body: str = "", link: str | None = None,
           dedup_key: str, user_ids: list | None = None) -> int:
    members = db.scalars(select(Membership).where(Membership.org_id == org_id, Membership.status == "active")).all()
    sent = 0
    for m in members:
        if user_ids is not None and m.user_id not in user_ids:
            continue
        if permission not in permissions_for(m.role_codes):
            continue
        res = db.execute(insert(Notification).values(org_id=org_id, user_id=m.user_id, kind=kind, title=title,
                                                     body=body, link=link, dedup_key=dedup_key)
                         .on_conflict_do_nothing(index_elements=["org_id", "user_id", "dedup_key"]))
        if res.rowcount and kind in EMAIL_KINDS:
            mailer.send(m.user.email, f"[DarkGuard AI] {title}", f"{body}\n\n{link or ''}")
        sent += res.rowcount or 0
    return sent
