"""Dashboard, audit logs, notifications, regulatory frameworks, subscription, Super Admin."""
import csv
import io
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_db, get_user, require, require_platform_admin
from app.core import audit
from app.core.db import set_context
from app.models import (
    AIRun,
    AssetAuthorization,
    AuditLog,
    DigitalAsset,
    Finding,
    MarketplaceConnection,
    Notification,
    Organization,
    ScanJob,
    Subscription,
    User,
)
from app.rulepacks import frameworks, load_pack
from app.services import plans

router = APIRouter()
OPEN = ("pending_review", "verified", "assigned", "remediation_in_progress", "pending_validation",
        "requires_legal_review", "reopened")


# ---------------------------------------------------------------- dashboard
@router.get("/orgs/{org_id}/dashboard", tags=["dashboard"])
def dashboard(ctx: OrgContext = Depends(require("dashboard.view")), db: Session = Depends(get_db),
              date_from: datetime | None = None, date_to: datetime | None = None, asset_id: uuid.UUID | None = None,
              category: str | None = None, severity: str | None = None, marketplace: str | None = None):
    date_from = date_from or datetime.now(UTC) - timedelta(days=90)
    date_to = date_to or datetime.now(UTC)
    fq = select(Finding).where(Finding.org_id == ctx.org_id, Finding.created_at.between(date_from, date_to))
    for col, val in ((Finding.asset_id, asset_id), (Finding.category_code, category), (Finding.severity, severity),
                     (Finding.marketplace, marketplace)):
        if val:
            fq = fq.where(col == val)
    f = fq.subquery()
    counts = db.execute(select(
        func.count(),
        func.sum(case((f.c.status.in_(OPEN), 1), else_=0)),
        func.sum(case(((f.c.severity.in_(("critical", "high"))) & f.c.status.in_(OPEN), 1), else_=0)),
        func.sum(case(((f.c.severity == "medium") & f.c.status.in_(OPEN), 1), else_=0)),
        func.sum(case(((f.c.severity.in_(("low", "informational"))) & f.c.status.in_(OPEN), 1), else_=0)),
        func.sum(case((f.c.verified_fact.is_not(None), 1), else_=0)),
        func.sum(case((f.c.status == "false_positive", 1), else_=0)),
        func.sum(case((f.c.status == "resolved", 1), else_=0)),
        func.sum(case((f.c.status.in_(OPEN) & (f.c.due_date < datetime.now(UTC)), 1), else_=0)),
    )).one()
    total, active, high, medium, low, verified, fp, resolved, overdue = [int(x or 0) for x in counts]
    sq = select(ScanJob.state, func.count()).where(ScanJob.org_id == ctx.org_id,
                                                   ScanJob.created_at.between(date_from, date_to)).group_by(ScanJob.state)
    scans = dict(db.execute(sq).all())
    done, failed = scans.get("completed", 0), scans.get("failed", 0) + scans.get("needs_manual_intervention", 0)
    assets = db.execute(select(DigitalAsset.asset_type, func.count()).where(
        DigitalAsset.org_id == ctx.org_id, DigitalAsset.deleted_at.is_(None)).group_by(DigitalAsset.asset_type)).all()
    by_cat = db.execute(select(f.c.category_name, func.count()).group_by(f.c.category_name)).all()
    by_sev = db.execute(select(f.c.severity, func.count()).where(f.c.status.in_(OPEN)).group_by(f.c.severity)).all()
    by_asset = db.execute(select(DigitalAsset.name, func.count()).join(f, f.c.asset_id == DigitalAsset.id)
                          .group_by(DigitalAsset.name)).all()
    by_mkt = db.execute(select(f.c.marketplace, func.count()).where(f.c.marketplace.is_not(None))
                        .group_by(f.c.marketplace)).all()
    week = func.date_trunc("week", f.c.created_at)
    trend = db.execute(select(week, func.count(), func.avg(f.c.risk_score)).group_by(week).order_by(week)).all()
    tat = db.scalar(select(func.avg(func.extract("epoch", Finding.resolved_at - Finding.created_at) / 86400))
                    .where(Finding.org_id == ctx.org_id, Finding.resolved_at.is_not(None)))
    mkts = db.scalar(select(func.count()).select_from(MarketplaceConnection).where(MarketplaceConnection.org_id == ctx.org_id))
    # Posture: share of findings in scope that are not open high/critical. A transparent ratio, not a legal score.
    posture = round(100 * (1 - high / total), 1) if total else None
    return {
        "period": {"from": date_from, "to": date_to},
        "kpis": {"assets": sum(n for t, n in assets if t != "marketplace_storefront"), "websites": sum(n for t, n in assets if t not in
                                                                      ("android_app", "ios_app", "marketplace_storefront")),
                 "applications": sum(n for t, n in assets if t in ("android_app", "ios_app")), "marketplaces": mkts,
                 "scans": sum(scans.values()), "scans_completed": done, "scans_failed": failed,
                 "scan_success_rate": round(100 * done / (done + failed), 1) if done + failed else None,
                 "findings": total, "active_findings": active, "high_risk": high, "medium_risk": medium, "low_risk": low,
                 "verified": verified, "false_positives": fp, "resolved": resolved, "overdue_remediation": overdue,
                 "remediation_turnaround_days": round(tat, 1) if tat else None, "posture_score": posture},
        "by_category": [{"label": k, "count": v} for k, v in by_cat],
        "by_severity": [{"label": k, "count": v} for k, v in by_sev],
        "by_asset": [{"label": k, "count": v} for k, v in by_asset],
        "by_marketplace": [{"label": k, "count": v} for k, v in by_mkt],
        "trend": [{"week": w, "findings": n, "avg_risk": round(r or 0, 1)} for w, n, r in trend],
        "scan_states": scans,
    }


# ---------------------------------------------------------------- audit logs
def _audit_query(ctx, action, actor_id, resource_type, result, date_from, date_to, correlation_id):
    q = select(AuditLog).where(AuditLog.org_id == ctx.org_id)
    if action:
        q = q.where(AuditLog.action.ilike(f"{action}%"))
    for col, val in ((AuditLog.actor_id, actor_id), (AuditLog.resource_type, resource_type), (AuditLog.result, result),
                     (AuditLog.correlation_id, correlation_id)):
        if val:
            q = q.where(col == val)
    if date_from:
        q = q.where(AuditLog.occurred_at >= date_from)
    if date_to:
        q = q.where(AuditLog.occurred_at <= date_to)
    return q


def audit_out(a: AuditLog, mask_ip=True) -> dict:
    out = {k: getattr(a, k) for k in ("id", "seq", "occurred_at", "actor_type", "actor_id", "session_id", "user_agent",
                                      "action", "resource_type", "resource_id", "before", "after", "result",
                                      "failure_reason", "correlation_id", "prev_hash", "hash")}
    out["ip"] = (a.ip.rsplit(".", 1)[0] + ".x" if a.ip and "." in a.ip else a.ip) if mask_ip else a.ip
    return out


@router.get("/orgs/{org_id}/audit-logs", tags=["audit"])
def audit_logs(ctx: OrgContext = Depends(require("audit.view")), db: Session = Depends(get_db),
               action: str | None = None, actor_id: str | None = None, resource_type: str | None = None,
               result: str | None = None, date_from: datetime | None = None, date_to: datetime | None = None,
               correlation_id: str | None = None, offset: int = 0, limit: int = Query(100, le=500)):
    q = _audit_query(ctx, action, actor_id, resource_type, result, date_from, date_to, correlation_id)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(AuditLog.seq.desc()).offset(offset).limit(limit))
    full_ip = bool({"org_owner", "org_admin"} & set(ctx.role_codes))
    return {"total": total, "items": [audit_out(a, mask_ip=not full_ip) for a in rows]}


@router.get("/orgs/{org_id}/audit-logs/export", tags=["audit"])
def audit_export(ctx: OrgContext = Depends(require("audit.view")), db: Session = Depends(get_db),
                 action: str | None = None, date_from: datetime | None = None, date_to: datetime | None = None):
    rows = db.scalars(_audit_query(ctx, action, None, None, None, date_from, date_to, None).order_by(AuditLog.seq)).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["seq", "occurred_at", "actor_type", "actor_id", "action", "resource_type", "resource_id", "result",
                "failure_reason", "correlation_id", "prev_hash", "hash"])
    for a in rows:
        w.writerow([a.seq, a.occurred_at.isoformat(), a.actor_type, a.actor_id, a.action, a.resource_type, a.resource_id,
                    a.result, a.failure_reason, a.correlation_id, a.prev_hash, a.hash])
    audit.record(db, ctx.audit, "audit.exported", org_id=ctx.org_id, resource_type="audit_log", after={"rows": len(rows)})
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="audit-{ctx.org_id}.csv"'})


@router.get("/orgs/{org_id}/audit-logs/verify-chain", tags=["audit"])
def audit_verify(ctx: OrgContext = Depends(require("audit.view")), db: Session = Depends(get_db)):
    return audit.verify_chain(db, str(ctx.org_id))


# ---------------------------------------------------------------- notifications
@router.get("/orgs/{org_id}/notifications", tags=["notifications"])
def notifications(ctx: OrgContext = Depends(require("dashboard.view")), db: Session = Depends(get_db),
                  unread: bool = False):
    q = select(Notification).where(Notification.org_id == ctx.org_id, Notification.user_id == ctx.user_id)
    if unread:
        q = q.where(Notification.read_at.is_(None))
    return [{"id": str(n.id), "kind": n.kind, "title": n.title, "body": n.body, "link": n.link, "read_at": n.read_at,
             "created_at": n.created_at} for n in db.scalars(q.order_by(Notification.created_at.desc()).limit(100))]


@router.post("/orgs/{org_id}/notifications/read", tags=["notifications"])
def mark_read(body: dict, ctx: OrgContext = Depends(require("dashboard.view")), db: Session = Depends(get_db)):
    ids = [uuid.UUID(i) for i in body.get("ids", [])]
    q = select(Notification).where(Notification.org_id == ctx.org_id, Notification.user_id == ctx.user_id,
                                   Notification.read_at.is_(None))
    if ids:
        q = q.where(Notification.id.in_(ids))
    for n in db.scalars(q):
        n.read_at = datetime.now(UTC)
    return {"ok": True}


# ---------------------------------------------------------------- regulatory
@router.get("/frameworks", tags=["regulatory"])
def list_frameworks(user: User = Depends(get_user)):
    return frameworks()


@router.get("/frameworks/{framework}", tags=["regulatory"])
def get_framework(framework: str, user: User = Depends(get_user)):
    try:
        return load_pack(framework)
    except KeyError:
        raise HTTPException(404, "framework not found")


# ---------------------------------------------------------------- subscription
@router.get("/plans", tags=["billing"])
def list_plans():
    return plans.PLANS


@router.get("/orgs/{org_id}/subscription", tags=["billing"])
def subscription(ctx: OrgContext = Depends(require("dashboard.view")), db: Session = Depends(get_db)):
    sub = db.scalar(select(Subscription).where(Subscription.org_id == ctx.org_id).order_by(Subscription.created_at.desc()))
    org = db.get(Organization, ctx.org_id)
    return {"plan": org.plan, "limits": plans.limits(db, ctx.org_id), "usage": plans.usage(db, ctx.org_id),
            "subscription": {"status": sub.status, "billing_cycle": sub.billing_cycle, "trial_ends_at": sub.trial_ends_at,
                             "current_period_end": sub.current_period_end} if sub else None,
            "payments": "Razorpay checkout is enabled when DG_RAZORPAY_KEY_ID / DG_RAZORPAY_KEY_SECRET are configured."}


class PlanChange(BaseModel):
    plan: str
    billing_cycle: str = "monthly"


@router.post("/orgs/{org_id}/subscription/change-plan", tags=["billing"])
def change_plan(body: PlanChange, ctx: OrgContext = Depends(require("subscription.manage")), db: Session = Depends(get_db)):
    """Records the requested plan. Without a configured payment provider the change is held as 'pending_payment'
    and only a platform admin can activate it (no plan upgrade without payment)."""
    if body.plan not in plans.PLANS or body.plan == "trial":
        raise HTTPException(422, "unknown plan")
    sub = Subscription(org_id=ctx.org_id, plan=body.plan, billing_cycle=body.billing_cycle, status="pending_payment")
    db.add(sub)
    audit.record(db, ctx.audit, "subscription.change_requested", org_id=ctx.org_id, resource_type="subscription",
                 after=body.model_dump())
    return {"status": "pending_payment", "plan": body.plan}


# ---------------------------------------------------------------- Super Admin
admin = APIRouter(prefix="/admin", tags=["admin"])


@admin.get("/orgs")
def admin_orgs(_: User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    return [{"id": str(o.id), "name": o.name, "legal_name": o.legal_name, "org_type": o.org_type, "plan": o.plan,
             "status": o.status, "verification_status": o.verification_status, "created_at": o.created_at}
            for o in db.scalars(select(Organization).order_by(Organization.created_at.desc()))]


class AdminOrgPatch(BaseModel):
    status: str | None = None
    plan: str | None = None
    verification_status: str | None = None


@admin.patch("/orgs/{org_id}")
def admin_update_org(org_id: uuid.UUID, body: AdminOrgPatch, request: Request, user: User = Depends(require_platform_admin),
                     db: Session = Depends(get_db)):
    org = db.get(Organization, org_id)
    if not org:
        raise HTTPException(404, "organization not found")
    changes = body.model_dump(exclude_unset=True)
    if "plan" in changes and changes["plan"] not in plans.PLANS:
        raise HTTPException(422, "unknown plan")
    before = {k: getattr(org, k) for k in changes}
    for k, v in changes.items():
        setattr(org, k, v)
    if "plan" in changes:
        set_context(db, org_id, user.id)
        sub = db.scalar(select(Subscription).where(Subscription.org_id == org_id).order_by(Subscription.created_at.desc()))
        if sub:
            sub.plan, sub.status = changes["plan"], "active"
    from app.api.deps import Principal, audit_ctx

    audit.record(db, audit_ctx(request, Principal(user, None)), "admin.org_updated", org_id=org_id,
                 resource_type="organization", resource_id=org_id, before=before, after=changes)
    return {"ok": True}


@admin.get("/jobs")
def admin_jobs(_: User = Depends(require_platform_admin), db: Session = Depends(get_db), state: str | None = None):
    q = select(ScanJob)
    if state:
        q = q.where(ScanJob.state == state)
    return [{"id": str(s.id), "org_id": str(s.org_id), "scan_type": s.scan_type, "state": s.state,
             "failure_code": s.failure_code, "created_at": s.created_at, "finished_at": s.finished_at}
            for s in db.scalars(q.order_by(ScanJob.created_at.desc()).limit(200))]


@admin.get("/ai-usage")
def admin_ai_usage(_: User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    rows = db.execute(select(AIRun.org_id, AIRun.provider, func.count(), func.sum(AIRun.cost_usd))
                      .group_by(AIRun.org_id, AIRun.provider)).all()
    return [{"org_id": str(o), "provider": p, "calls": n, "cost_usd": round(c or 0, 4)} for o, p, n, c in rows]


@admin.get("/health")
def admin_health(_: User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    import redis

    from app.core.config import get_settings

    try:
        redis.from_url(get_settings().redis_url).ping()
        r = "ok"
    except Exception as e:
        r = f"error: {type(e).__name__}"
    db.execute(select(1))
    return {"database": "ok", "redis": r, "time": datetime.now(UTC)}


class AuthzDecision(BaseModel):
    org_id: uuid.UUID
    approve: bool
    note: str | None = None


@admin.post("/asset-authorizations/{auth_id}/decision")
def admin_authz(auth_id: uuid.UUID, body: AuthzDecision, request: Request, user: User = Depends(require_platform_admin),
                db: Session = Depends(get_db)):
    """Review of uploaded authorisation letters (app assets, authorised marketplace page inspection)."""
    set_context(db, body.org_id, user.id)
    a = db.get(AssetAuthorization, auth_id)
    if not a or a.org_id != body.org_id or a.method != "authorization_letter":
        raise HTTPException(404, "authorisation not found")
    now = datetime.now(UTC)
    a.result, a.detail, a.verified_by = ("verified" if body.approve else "rejected"), body.note, user.id
    if body.approve:
        a.expires_at = now + timedelta(days=365)
        asset = db.get(DigitalAsset, a.asset_id)
        asset.authorization_status, asset.verification_method = "verified", "authorization_letter"
        asset.verified_at, asset.authorization_expires_at = now, a.expires_at
    from app.api.deps import Principal, audit_ctx

    audit.record(db, audit_ctx(request, Principal(user, None)), "admin.authorization_reviewed", org_id=body.org_id,
                 resource_type="asset_authorization", resource_id=auth_id, after={"approved": body.approve})
    return {"ok": True}


@admin.get("/audit-logs")
def admin_audit(_: User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    return [audit_out(a, mask_ip=False) for a in db.scalars(select(AuditLog).where(AuditLog.org_id.is_(None))
                                                            .order_by(AuditLog.seq.desc()).limit(500))]

