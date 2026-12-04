"""Remediation tasks with maker-checker approval and retest."""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_db, require
from app.api.findings import change_status
from app.core import audit
from app.models import (
    DigitalAsset,
    Finding,
    RemediationApproval,
    RemediationTask,
    ScanJob,
)
from app.services.scans import create_scan_job, dispatch

router = APIRouter(tags=["remediation"])


def task_out(t: RemediationTask, f: Finding | None = None) -> dict:
    out = {k: getattr(t, k) for k in ("id", "finding_id", "recommended_fix", "department", "owner_id", "due_date", "status",
                                      "notes", "submitted_by", "submitted_at", "retest_scan_id", "retest_result",
                                      "evidence_ids", "created_at", "updated_at")}
    if f:
        out.update(category_name=f.category_name, severity=f.severity, finding_status=f.status, url=f.url)
    return out


def _task(db, ctx, tid) -> RemediationTask:
    t = db.get(RemediationTask, tid)
    if not t or t.org_id != ctx.org_id:
        raise HTTPException(404, "task not found")
    if ctx.assigned_only and t.owner_id != ctx.user_id:
        raise HTTPException(404, "task not found")
    return t


@router.get("/orgs/{org_id}/remediation-tasks")
def list_tasks(ctx: OrgContext = Depends(require("finding.view")), db: Session = Depends(get_db), status: str | None = None,
               mine: bool = False):
    q = select(RemediationTask, Finding).join(Finding, Finding.id == RemediationTask.finding_id).where(
        RemediationTask.org_id == ctx.org_id)
    if status:
        q = q.where(RemediationTask.status.in_(status.split(",")))
    if mine or ctx.assigned_only:
        q = q.where(RemediationTask.owner_id == ctx.user_id)
    rows = list(db.execute(q.order_by(RemediationTask.due_date.asc().nulls_last())))
    from app.models import Membership, RemediationApproval, User

    names = {u.id: u.full_name or u.email for u in db.scalars(
        select(User).join(Membership, Membership.user_id == User.id).where(Membership.org_id == ctx.org_id))}
    last_comment = {}
    if rows:
        for ap in db.scalars(select(RemediationApproval).where(
                RemediationApproval.task_id.in_([t.id for t, _ in rows])).order_by(RemediationApproval.created_at)):
            last_comment[ap.task_id] = ap.comment if ap.decision == "reject" else None
    return [{**task_out(t, f), "owner_name": names.get(t.owner_id), "decision_comment": last_comment.get(t.id)}
            for t, f in rows]


class TaskPatch(BaseModel):
    notes: str | None = Field(default=None, max_length=8000)
    status: str | None = None  # in_progress
    evidence_ids: list[str] | None = None


@router.patch("/orgs/{org_id}/remediation-tasks/{tid}")
def update_task(tid: uuid.UUID, body: TaskPatch, ctx: OrgContext = Depends(require("remediation.update")),
                db: Session = Depends(get_db)):
    t = _task(db, ctx, tid)
    f = db.get(Finding, t.finding_id)
    if body.status and body.status not in ("in_progress",):
        raise HTTPException(422, "use /submit to send work for approval")
    before = {"status": t.status, "notes": t.notes}
    if body.notes is not None:
        t.notes = body.notes
    if body.evidence_ids is not None:
        t.evidence_ids = body.evidence_ids
    if body.status == "in_progress":
        t.status = "in_progress"
        if f.status in ("assigned", "reopened"):
            change_status(db, ctx, f, "remediation_in_progress", "work started")
    audit.record(db, ctx.audit, "remediation.updated", org_id=ctx.org_id, resource_type="remediation_task",
                 resource_id=t.id, before=before, after=body.model_dump(exclude_unset=True))
    return task_out(t, f)


@router.post("/orgs/{org_id}/remediation-tasks/{tid}/submit")
def submit_task(tid: uuid.UUID, ctx: OrgContext = Depends(require("remediation.update")), db: Session = Depends(get_db)):
    t = _task(db, ctx, tid)
    f = db.get(Finding, t.finding_id)
    if t.status not in ("open", "in_progress", "rejected"):
        raise HTTPException(409, f"task is {t.status}")
    t.status, t.submitted_by, t.submitted_at = "submitted", ctx.user_id, datetime.now(UTC)
    if f.status in ("assigned", "reopened"):
        change_status(db, ctx, f, "remediation_in_progress", "work started")
    if f.status == "remediation_in_progress":
        change_status(db, ctx, f, "pending_validation", "fix submitted for validation")
    audit.record(db, ctx.audit, "remediation.submitted", org_id=ctx.org_id, resource_type="remediation_task",
                 resource_id=t.id)
    return task_out(t, f)


@router.post("/orgs/{org_id}/remediation-tasks/{tid}/retest", status_code=201)
def retest(tid: uuid.UUID, ctx: OrgContext = Depends(require("scan.start")), db: Session = Depends(get_db)):
    """Re-runs the original scan configuration and checks whether the same pattern is still observed."""
    t = _task(db, ctx, tid)
    f = db.get(Finding, t.finding_id)
    original = db.get(ScanJob, f.scan_id)
    asset = db.get(DigitalAsset, f.asset_id)
    cfg = {**original.config, "categories": [f.category_code], "retest_fingerprint": f.fingerprint}
    scan = create_scan_job(db, ctx.org_id, asset, scan_type="retest", config=cfg, user_id=ctx.user_id, ctx=ctx.audit,
                           framework=f.framework, retest_of=f.id)
    t.retest_scan_id, t.retest_result = scan.id, None
    db.commit()
    dispatch(ctx.org_id, scan.id)
    db.expire_all()
    _record_retest(db, ctx.org_id, t.id)
    return task_out(db.get(RemediationTask, t.id), db.get(Finding, f.id))


def _record_retest(db, org_id, task_id):
    """Fill retest_result once the retest scan has finished (synchronous in tests/eager mode; otherwise the
    approval endpoint evaluates it lazily)."""
    t = db.get(RemediationTask, task_id)
    scan = db.get(ScanJob, t.retest_scan_id) if t.retest_scan_id else None
    if not scan or scan.state != "completed":
        return
    f = db.get(Finding, t.finding_id)
    still = f.last_seen_scan_id == scan.id
    t.retest_result = "failed" if still else "passed"


class DecisionIn(BaseModel):
    decision: str  # approve | reject
    comment: str | None = None


@router.post("/orgs/{org_id}/remediation-tasks/{tid}/decision")
def decide(tid: uuid.UUID, body: DecisionIn, ctx: OrgContext = Depends(require("remediation.approve")),
           db: Session = Depends(get_db)):
    t = _task(db, ctx, tid)
    f = db.get(Finding, t.finding_id)
    if t.status != "submitted":
        raise HTTPException(409, "only submitted work can be approved or rejected")
    if t.submitted_by == ctx.user_id or t.owner_id == ctx.user_id:
        raise HTTPException(403, "maker-checker: the person who did the work cannot approve it")
    if body.decision not in ("approve", "reject"):
        raise HTTPException(422, "decision must be approve or reject")
    _record_retest(db, ctx.org_id, t.id)
    if body.decision == "approve":
        if t.retest_result != "passed":
            raise HTTPException(409, "run a retest that no longer observes the pattern before approving")
        t.status = "approved"
        change_status(db, ctx, f, "resolved", body.comment or "fix approved after passing retest")
    else:
        t.status = "rejected"
        change_status(db, ctx, f, "remediation_in_progress", body.comment or "fix rejected")
    db.add(RemediationApproval(org_id=ctx.org_id, task_id=t.id, approver_id=ctx.user_id, decision=body.decision,
                               comment=body.comment))
    audit.record(db, ctx.audit, f"remediation.{body.decision}d", org_id=ctx.org_id, resource_type="remediation_task",
                 resource_id=t.id, after={"comment": body.comment, "retest_result": t.retest_result})
    return task_out(t, f)


@router.get("/orgs/{org_id}/remediation-tasks/{tid}/comparison")
def before_after(tid: uuid.UUID, ctx: OrgContext = Depends(require("evidence.access")), db: Session = Depends(get_db)):
    """Screenshot evidence from the original detection and from the retest, for a side-by-side view."""
    from app.models import PageCapture

    t = _task(db, ctx, tid)
    f = db.get(Finding, t.finding_id)

    def shots(scan_id):
        if not scan_id:
            return []
        rows = db.scalars(select(PageCapture).where(PageCapture.scan_id == scan_id).order_by(PageCapture.step_index))
        return [{"label": c.step_label, "url": c.url, "screenshot_evidence_id": str(c.screenshot_evidence_id)} for c in rows]

    return {"before": shots(f.scan_id), "after": shots(t.retest_scan_id), "retest_result": t.retest_result}
