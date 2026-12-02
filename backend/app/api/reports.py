"""Report generation (PDF/Excel), stored as hashed evidence."""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_db, require
from app.api.findings import finding_out
from app.core import audit
from app.core.audit import verify_chain
from app.evidence import storage
from app.models import (
    AuditLog,
    ComplianceReport,
    DigitalAsset,
    Evidence,
    Finding,
    FindingEvidence,
    Organization,
    RemediationTask,
)
from app.reports.builders import REPORT_TYPES, build_pdf, build_xlsx
from app.rulepacks import load_pack
from app.services import plans

router = APIRouter(tags=["reports"])
OPEN = ("pending_review", "verified", "assigned", "remediation_in_progress", "pending_validation",
        "requires_legal_review", "reopened")


class ReportIn(BaseModel):
    report_type: str = "assessment"
    file_format: str = "pdf"
    asset_ids: list[uuid.UUID] = []
    date_from: datetime | None = None
    date_to: datetime | None = None
    framework: str = "IN-CCPA-2023"


def report_out(r: ComplianceReport) -> dict:
    return {k: getattr(r, k) for k in ("id", "report_type", "title", "scope", "file_format", "evidence_id", "status",
                                       "generated_by", "created_at")}


@router.get("/orgs/{org_id}/reports")
def list_reports(ctx: OrgContext = Depends(require("report.export")), db: Session = Depends(get_db)):
    return [report_out(r) for r in db.scalars(select(ComplianceReport).where(ComplianceReport.org_id == ctx.org_id)
                                              .order_by(ComplianceReport.created_at.desc()))]


@router.post("/orgs/{org_id}/reports", status_code=201)
def generate(body: ReportIn, ctx: OrgContext = Depends(require("report.export")), db: Session = Depends(get_db)):
    if body.report_type not in REPORT_TYPES:
        raise HTTPException(422, f"report_type must be one of {sorted(REPORT_TYPES)}")
    if body.file_format not in ("pdf", "xlsx"):
        raise HTTPException(422, "file_format must be pdf or xlsx")
    if body.file_format == "xlsx" and not plans.limits(db, ctx.org_id)["excel"]:
        raise HTTPException(402, "Excel export is not included in this plan")
    if body.report_type == "audit_trail" and not ctx.can("audit.view"):
        raise HTTPException(403, "missing permission: audit.view")
    org = db.get(Organization, ctx.org_id)
    q = select(Finding).where(Finding.org_id == ctx.org_id, Finding.framework == body.framework)
    if body.asset_ids:
        q = q.where(Finding.asset_id.in_(body.asset_ids))
    if body.date_from:
        q = q.where(Finding.created_at >= body.date_from)
    if body.date_to:
        q = q.where(Finding.created_at <= body.date_to)
    if body.report_type == "open_findings":
        q = q.where(Finding.status.in_(OPEN))
    rows = db.scalars(q.order_by(Finding.risk_score.desc())).all()
    assets = {a.id: a.name for a in db.scalars(select(DigitalAsset).where(DigitalAsset.org_id == ctx.org_id))}
    findings = []
    for f in rows:
        d = finding_out(f)
        d["asset_name"] = assets.get(f.asset_id)
        d["evidence"] = [{"type": e.evidence_type, "sha256": e.sha256} for e in db.scalars(
            select(Evidence).join(FindingEvidence, FindingEvidence.evidence_id == Evidence.id)
            .where(FindingEvidence.finding_id == f.id))]
        d["id"] = str(f.id)
        findings.append(d)
    tasks = [{"id": t.id, "category_name": f.category_name, "status": t.status, "due_date": t.due_date,
              "retest_result": t.retest_result}
             for t, f in db.execute(select(RemediationTask, Finding).join(Finding, Finding.id == RemediationTask.finding_id)
                                    .where(RemediationTask.org_id == ctx.org_id))]
    audit_rows, chain = [], None
    if body.report_type == "audit_trail":
        audit_rows = [{"seq": a.seq, "occurred_at": a.occurred_at, "action": a.action,
                       "actor": f"{a.actor_type}:{(a.actor_id or '')[:8]}", "result": a.result}
                      for a in db.scalars(select(AuditLog).where(AuditLog.org_id == ctx.org_id).order_by(AuditLog.seq))]
        chain = verify_chain(db, str(ctx.org_id))
    scope_text = ", ".join(assets[a] for a in body.asset_ids if a in assets) or "All assets"
    period = f"{(body.date_from or org.created_at):%Y-%m-%d} to {(body.date_to or datetime.now(UTC)):%Y-%m-%d}"
    title = f"{REPORT_TYPES[body.report_type]} — {org.name}"
    rctx = {"org": {"name": org.name, "legal_name": org.legal_name}, "report_type": body.report_type, "title": title,
            "scope_text": scope_text, "period": period, "pack": load_pack(body.framework), "findings": findings,
            "tasks": tasks, "audit": audit_rows, "audit_chain": chain}
    data = build_pdf(rctx) if body.file_format == "pdf" else build_xlsx(rctx)
    ctype = "application/pdf" if body.file_format == "pdf" else \
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    ev = storage.store(db, org_id=ctx.org_id, scan_id=None, evidence_type="report_file", data=data, content_type=ctype,
                       source="report", captured_by=ctx.user_id, meta={"report_type": body.report_type})
    r = ComplianceReport(org_id=ctx.org_id, report_type=body.report_type, title=title,
                         scope=body.model_dump(mode="json"), file_format=body.file_format, evidence_id=ev.id,
                         generated_by=ctx.user_id or uuid.UUID(int=0))
    db.add(r)
    db.flush()
    audit.record(db, ctx.audit, "report.generated", org_id=ctx.org_id, resource_type="report", resource_id=r.id,
                 after={"type": body.report_type, "format": body.file_format, "findings": len(findings)})
    return report_out(r)


@router.get("/orgs/{org_id}/reports/{rid}/download")
def download(rid: uuid.UUID, ctx: OrgContext = Depends(require("report.export")), db: Session = Depends(get_db)):
    r = db.get(ComplianceReport, rid)
    if not r or r.org_id != ctx.org_id:
        raise HTTPException(404, "report not found")
    ev = db.get(Evidence, r.evidence_id)
    data = storage.read_verified(ev)
    audit.record(db, ctx.audit, "report.downloaded", org_id=ctx.org_id, resource_type="report", resource_id=r.id)
    return Response(data, media_type=ev.content_type, headers={
        "Content-Disposition": f'attachment; filename="darkguard-{r.report_type}-{r.created_at:%Y%m%d}.{r.file_format}"',
        "X-Report-SHA256": ev.sha256})
