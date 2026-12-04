"""Demo workspace switch (Settings → Demo mode): one click creates a pre-filled sample organization for
product demonstrations; reset rebuilds it; turning it off archives it. Each user has at most one."""
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Principal, audit_ctx, get_db, get_principal, get_user
from app.core import audit
from app.core.db import set_context
from app.demo.seed import seed_demo_workspace
from app.models import Membership, Organization, User

router = APIRouter(prefix="/me/demo-workspace", tags=["demo"])


class DemoIn(BaseModel):
    reset: bool = False


def _current(db: Session, user: User) -> Organization | None:
    row = db.execute(select(Organization).join(Membership, Membership.org_id == Organization.id)
                     .where(Membership.user_id == user.id, Membership.status == "active",
                            Membership.role_codes.contains(["org_owner"]), Organization.is_demo.is_(True),
                            Organization.deleted_at.is_(None)).order_by(Organization.created_at.desc())).first()
    return row[0] if row else None


def _out(org: Organization | None, created: bool = False) -> dict:
    return {"enabled": org is not None, "org_id": str(org.id) if org else None, "name": org.name if org else None,
            "created_at": org.created_at if org else None, "created": created}


def _archive(db: Session, org: Organization, user: User, ctx):
    set_context(db, org.id, user.id)
    org.deleted_at, org.status = datetime.now(UTC), "deactivated"
    audit.record(db, ctx, "demo.workspace_archived", org_id=org.id, resource_type="organization", resource_id=org.id)


@router.get("")
def status(user: User = Depends(get_user), db: Session = Depends(get_db)):
    return _out(_current(db, user))


@router.post("")
def enable(body: DemoIn, request: Request, principal: Principal = Depends(get_principal),
           user: User = Depends(get_user), db: Session = Depends(get_db)):
    ctx = audit_ctx(request, principal)
    existing = _current(db, user)
    if existing and not body.reset:
        return _out(existing)
    if existing:
        _archive(db, existing, user, ctx)
        db.flush()
    set_context(db, None, user.id)
    org = seed_demo_workspace(db, user, ctx)
    return _out(org, created=True)


@router.delete("")
def disable(request: Request, principal: Principal = Depends(get_principal), user: User = Depends(get_user),
            db: Session = Depends(get_db)):
    existing = _current(db, user)
    if existing:
        _archive(db, existing, user, audit_ctx(request, principal))
    return _out(None)
