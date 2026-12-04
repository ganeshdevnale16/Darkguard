"""Findings register and workflow. Status changes go only through /transitions, which enforces
the state machine, permissions and maker-checker rules."""
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_db, require
from app.core import audit
from app.core.notify import notify
from app.models import (
    DigitalAsset,
    Evidence,
    Finding,
    FindingComment,
    FindingEvidence,
    FindingStatusHistory,
    Membership,
    RemediationTask,
    User,
)

router = APIRouter(tags=["findings"])

# status -> {target: permission}
TRANSITIONS = {
    "pending_review": {"verified": "finding.verify", "false_positive": "finding.reject", "rejected": "finding.reject",
                       "requires_legal_review": "finding.verify"},
    "requires_legal_review": {"verified": "finding.legal_assess", "false_positive": "finding.legal_assess",
                              "rejected": "finding.legal_assess", "accepted_risk": "finding.legal_assess"},
    "verified": {"assigned": "finding.assign", "accepted_risk": "finding.close", "requires_legal_review": "finding.verify"},
    "assigned": {"remediation_in_progress": "remediation.update", "accepted_risk": "finding.close"},
    "remediation_in_progress": {"pending_validation": "remediation.update"},
    "pending_validation": {"resolved": "finding.close", "remediation_in_progress": "remediation.approve"},
    "reopened": {"assigned": "finding.assign", "verified": "finding.verify", "false_positive": "finding.reject",
                 "remediation_in_progress": "remediation.update"},
    "resolved": {"reopened": "finding.verify"},
    "accepted_risk": {"reopened": "finding.verify"},
    "false_positive": {"pending_review": "finding.verify"},
    "rejected": {"pending_review": "finding.verify"},
}
SLA_DAYS = {"critical": 7, "high": 14, "medium": 30, "low": 60, "informational": 90}


def finding_out(f: Finding, brief=False) -> dict:
    base = {k: getattr(f, k) for k in ("id", "asset_id", "scan_id", "url", "framework", "framework_version",
                                       "category_code", "category_name", "severity", "confidence", "risk_score", "status",
                                       "assigned_to", "due_date", "created_at", "updated_at", "occurrences", "marketplace",
                                       "controlled_by", "legal_review_required")}
    if brief:
        return base
    base.update({k: getattr(f, k) for k in ("regulatory_reference", "observation", "reasoning",
                                            "potential_consumer_impact", "recommended_remediation", "limitations",
                                            "detection_method", "signals", "risk_breakdown", "requires_human_review",
                                            "verified_fact", "verified_by", "verified_at", "legal_assessment",
                                            "legal_assessed_by", "resolved_at", "ai_explanation_run_id")})
    base["disclaimer"] = "Potential dark pattern identified by automated analysis. Not a legal determination."
    return base


def _finding(db, ctx: OrgContext, fid) -> Finding:
    f = db.get(Finding, fid)
    if not f or f.org_id != ctx.org_id:
        raise HTTPException(404, "finding not found")
    if ctx.assigned_only and f.assigned_to != ctx.user_id and str(f.asset_id) not in (ctx.assigned_asset_ids or []):
        raise HTTPException(404, "finding not found")
    return f


@router.get("/orgs/{org_id}/findings")
def list_findings(ctx: OrgContext = Depends(require("finding.view")), db: Session = Depends(get_db),
                  asset_id: uuid.UUID | None = None, category: str | None = None, severity: str | None = None,
                  status: str | None = None, marketplace: str | None = None, q: str | None = None,
                  date_from: datetime | None = None, date_to: datetime | None = None, assigned_to_me: bool = False,
                  offset: int = 0, limit: int = Query(50, le=200)):
    stmt = select(Finding).where(Finding.org_id == ctx.org_id)
    for col, val in ((Finding.asset_id, asset_id), (Finding.category_code, category), (Finding.marketplace, marketplace)):
        if val:
            stmt = stmt.where(col == val)
    if severity:
        stmt = stmt.where(Finding.severity.in_(severity.split(",")))
    unfiltered_status = stmt
    if status:
        stmt = stmt.where(Finding.status.in_(status.split(",")))
    if date_from:
        stmt = stmt.where(Finding.created_at >= date_from)
    if date_to:
        stmt = stmt.where(Finding.created_at <= date_to)
    if q:
        stmt = stmt.where(or_(Finding.observation.ilike(f"%{q}%"), Finding.url.ilike(f"%{q}%")))
    if assigned_to_me or ctx.assigned_only:
        cond = Finding.assigned_to == ctx.user_id
        if ctx.assigned_only and ctx.assigned_asset_ids:
            cond = or_(cond, Finding.asset_id.in_([uuid.UUID(a) for a in ctx.assigned_asset_ids]))
        stmt = stmt.where(cond)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Finding.risk_score.desc(), Finding.created_at.desc()).offset(offset).limit(limit))
    assets = {a.id: a.name for a in db.scalars(select(DigitalAsset).where(DigitalAsset.org_id == ctx.org_id))}
    # Counts per status with every other filter applied (for the stage tabs on the Findings page).
    counts_q = unfiltered_status
    if date_from:
        counts_q = counts_q.where(Finding.created_at >= date_from)
    if date_to:
        counts_q = counts_q.where(Finding.created_at <= date_to)
    if q:
        counts_q = counts_q.where(or_(Finding.observation.ilike(f"%{q}%"), Finding.url.ilike(f"%{q}%")))
    if assigned_to_me or ctx.assigned_only:
        counts_q = counts_q.where(cond)
    sub = counts_q.subquery()
    status_counts = {k: n for k, n in db.execute(select(sub.c.status, func.count()).group_by(sub.c.status))}
    return {"total": total, "status_counts": status_counts,
            "items": [{**finding_out(f, True), "asset_name": assets.get(f.asset_id)} for f in rows]}


@router.get("/orgs/{org_id}/findings/{fid}")
def get_finding(fid: uuid.UUID, ctx: OrgContext = Depends(require("finding.view")), db: Session = Depends(get_db)):
    f = _finding(db, ctx, fid)
    out = finding_out(f)
    out["evidence"] = [{"id": str(e.id), "type": e.evidence_type, "url": e.url, "sha256": e.sha256,
                        "captured_at": e.captured_at, "meta": e.meta}
                       for e in db.scalars(select(Evidence).join(FindingEvidence, FindingEvidence.evidence_id == Evidence.id)
                                           .where(FindingEvidence.finding_id == f.id).order_by(Evidence.captured_at))]
    out["history"] = [{"from": h.from_status, "to": h.to_status, "actor_id": h.actor_id, "reason": h.reason,
                       "at": h.created_at} for h in db.scalars(select(FindingStatusHistory).where(
                           FindingStatusHistory.finding_id == f.id).order_by(FindingStatusHistory.id))]
    comments = db.scalars(select(FindingComment).where(FindingComment.finding_id == f.id).order_by(FindingComment.created_at))
    names = {u.id: u.full_name or u.email for u in db.scalars(select(User).join(Membership, Membership.user_id == User.id)
                                                               .where(Membership.org_id == ctx.org_id))}
    out["comments"] = [{"id": str(c.id), "author": names.get(c.author_id), "body": c.body, "internal": c.internal,
                        "at": c.created_at} for c in comments]
    out["remediation"] = [{"id": str(t.id), "status": t.status, "owner_id": t.owner_id, "due_date": t.due_date,
                           "recommended_fix": t.recommended_fix, "retest_result": t.retest_result,
                           "retest_scan_id": t.retest_scan_id}
                          for t in db.scalars(select(RemediationTask).where(RemediationTask.finding_id == f.id))]
    asset = db.get(DigitalAsset, f.asset_id)
    out["asset_name"] = asset.name if asset else None
    return out


class TransitionIn(BaseModel):
    to: str
    reason: str | None = Field(default=None, max_length=4000)
    verified_fact: str | None = Field(default=None, max_length=4000)
    legal_assessment: str | None = Field(default=None, max_length=8000)


def change_status(db, ctx: OrgContext, f: Finding, to: str, reason: str | None):
    allowed = TRANSITIONS.get(f.status, {})
    if to not in allowed:
        raise HTTPException(409, f"cannot move from {f.status} to {to}")
    if not ctx.can(allowed[to]):
        raise HTTPException(403, f"missing permission: {allowed[to]}")
    if to == "resolved" and f.severity == "critical" and not ctx.can("finding.close_critical"):
        raise HTTPException(403, "only a Compliance Head can close critical findings")
    db.add(FindingStatusHistory(org_id=ctx.org_id, finding_id=f.id, from_status=f.status, to_status=to,
                                actor_id=ctx.user_id, reason=reason))
    before = f.status
    f.status = to
    if to == "resolved":
        f.resolved_at = datetime.now(UTC)
    audit.record(db, ctx.audit, f"finding.{to}", org_id=ctx.org_id, resource_type="finding", resource_id=f.id,
                 before={"status": before}, after={"status": to, "reason": reason})


@router.post("/orgs/{org_id}/findings/{fid}/transitions")
def transition(fid: uuid.UUID, body: TransitionIn, ctx: OrgContext = Depends(require("finding.view")),
               db: Session = Depends(get_db)):
    f = _finding(db, ctx, fid)
    if body.to == "verified":
        if not body.verified_fact and not f.verified_fact:
            raise HTTPException(422, "state the verified technical fact when verifying")
        f.verified_fact, f.verified_by, f.verified_at = body.verified_fact or f.verified_fact, ctx.user_id, datetime.now(UTC)
    if body.legal_assessment:
        if not ctx.can("finding.legal_assess"):
            raise HTTPException(403, "only a Legal Reviewer can record a legal assessment")
        f.legal_assessment, f.legal_assessed_by = body.legal_assessment, ctx.user_id
    if f.status == "resolved" and body.to == "reopened":
        f.resolved_at = None
    change_status(db, ctx, f, body.to, body.reason)
    if body.to == "reopened":
        notify(db, ctx.org_id, permission="finding.assign", kind="finding.reopened", title=f"Finding reopened: {f.category_name}",
               body=body.reason or "", link=f"/findings/{f.id}", dedup_key=f"finding:{f.id}:reopened:{datetime.now(UTC).date()}")
    return finding_out(f)


class AssignIn(BaseModel):
    user_id: uuid.UUID
    due_date: datetime | None = None
    department: str | None = None


@router.post("/orgs/{org_id}/findings/{fid}/assignments")
def assign(fid: uuid.UUID, body: AssignIn, ctx: OrgContext = Depends(require("finding.assign")), db: Session = Depends(get_db)):
    f = _finding(db, ctx, fid)
    member = db.scalar(select(Membership).where(Membership.org_id == ctx.org_id, Membership.user_id == body.user_id,
                                                Membership.status == "active"))
    if not member:
        raise HTTPException(422, "assignee must be an active member of this organization")
    due = body.due_date or datetime.now(UTC) + timedelta(days=SLA_DAYS.get(f.severity, 30))
    before = {"assigned_to": f.assigned_to, "due_date": f.due_date}
    f.assigned_to, f.due_date = body.user_id, due
    if f.status in ("verified", "reopened"):
        change_status(db, ctx, f, "assigned", "assigned to remediation owner")
    task = db.scalar(select(RemediationTask).where(RemediationTask.finding_id == f.id,
                                                   RemediationTask.status.in_(("open", "in_progress", "rejected"))))
    if not task:
        task = RemediationTask(org_id=ctx.org_id, finding_id=f.id, recommended_fix=f.recommended_remediation)
        db.add(task)
    task.owner_id, task.due_date, task.department = body.user_id, due, body.department
    audit.record(db, ctx.audit, "finding.assigned", org_id=ctx.org_id, resource_type="finding", resource_id=f.id,
                 before=before, after={"assigned_to": str(body.user_id), "due_date": due})
    notify(db, ctx.org_id, permission="remediation.update", kind="finding.assigned",
           title=f"Assigned to you: {f.category_name}", body=f.observation[:200], link=f"/findings/{f.id}",
           dedup_key=f"assign:{f.id}:{body.user_id}", user_ids=[body.user_id])
    return finding_out(f)


class SeverityIn(BaseModel):
    severity: str
    reason: str = Field(min_length=3)


@router.patch("/orgs/{org_id}/findings/{fid}/severity")
def set_severity(fid: uuid.UUID, body: SeverityIn, ctx: OrgContext = Depends(require("finding.verify")),
                 db: Session = Depends(get_db)):
    if body.severity not in SLA_DAYS:
        raise HTTPException(422, f"severity must be one of {list(SLA_DAYS)}")
    f = _finding(db, ctx, fid)
    before = f.severity
    f.severity = body.severity
    f.risk_breakdown = {**f.risk_breakdown, "manual_override": {"from": before, "to": body.severity, "reason": body.reason,
                                                                "by": str(ctx.user_id)}}
    audit.record(db, ctx.audit, "finding.severity_changed", org_id=ctx.org_id, resource_type="finding", resource_id=f.id,
                 before={"severity": before}, after={"severity": body.severity, "reason": body.reason})
    return finding_out(f)


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=8000)
    internal: bool = False


@router.post("/orgs/{org_id}/findings/{fid}/comments", status_code=201)
def comment(fid: uuid.UUID, body: CommentIn, ctx: OrgContext = Depends(require("finding.view")), db: Session = Depends(get_db)):
    f = _finding(db, ctx, fid)
    if ctx.user_id is None:
        raise HTTPException(403, "comments require a user session")
    c = FindingComment(org_id=ctx.org_id, finding_id=f.id, author_id=ctx.user_id, body=body.body, internal=body.internal)
    db.add(c)
    db.flush()
    audit.record(db, ctx.audit, "finding.commented", org_id=ctx.org_id, resource_type="finding", resource_id=f.id)
    return {"id": str(c.id)}
