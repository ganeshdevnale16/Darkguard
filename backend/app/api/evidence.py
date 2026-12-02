"""Evidence: metadata, verified download (every access logged), manual upload, ZIP export with hash manifest."""
import io
import json
import uuid
import zipfile
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_db, require
from app.api.findings import _finding, finding_out
from app.core import audit
from app.core.security import sha256_hex
from app.evidence import storage
from app.models import Evidence, EvidenceAccess, FindingEvidence

router = APIRouter(tags=["evidence"])
UPLOAD_TYPES = {b"%PDF": "application/pdf", b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg"}


def _evidence(db, ctx, eid) -> Evidence:
    ev = db.get(Evidence, eid)
    if not ev or ev.org_id != ctx.org_id:
        raise HTTPException(404, "evidence not found")
    return ev


@router.get("/orgs/{org_id}/evidence/{eid}")
def evidence_meta(eid: uuid.UUID, ctx: OrgContext = Depends(require("evidence.access")), db: Session = Depends(get_db)):
    ev = _evidence(db, ctx, eid)
    return {k: getattr(ev, k) for k in ("id", "scan_id", "evidence_type", "source", "url", "sha256", "size_bytes",
                                        "content_type", "masked", "meta", "captured_at", "retention_until")}


@router.get("/orgs/{org_id}/evidence/{eid}/content")
def evidence_content(eid: uuid.UUID, ctx: OrgContext = Depends(require("evidence.access")), db: Session = Depends(get_db)):
    ev = _evidence(db, ctx, eid)
    if ev.storage_key == "deleted":
        raise HTTPException(410, "evidence deleted under the retention policy")
    try:
        data = storage.read_verified(ev)
        ok = True
    except storage.IntegrityError:
        ok, data = False, b""
    db.add(EvidenceAccess(org_id=ctx.org_id, evidence_id=ev.id, user_id=ctx.user_id, action="download", integrity_ok=ok))
    audit.record(db, ctx.audit, "evidence.accessed", org_id=ctx.org_id, resource_type="evidence", resource_id=ev.id,
                 result="success" if ok else "failed", failure_reason=None if ok else "integrity_check_failed")
    if not ok:
        db.commit()
        raise HTTPException(409, "evidence failed its integrity check; access blocked and the incident recorded")
    headers = {"X-Evidence-SHA256": ev.sha256, "Cache-Control": "private, no-store"}
    if ev.content_type == "text/html":
        # Never render captured third-party HTML in the app origin.
        headers["Content-Disposition"] = f'attachment; filename="{ev.id}.html"'
        headers["Content-Security-Policy"] = "sandbox"
    return Response(data, media_type=ev.content_type, headers=headers)


@router.get("/orgs/{org_id}/evidence/{eid}/access-log")
def evidence_access_log(eid: uuid.UUID, ctx: OrgContext = Depends(require("audit.view")), db: Session = Depends(get_db)):
    _evidence(db, ctx, eid)
    rows = db.scalars(select(EvidenceAccess).where(EvidenceAccess.evidence_id == eid).order_by(EvidenceAccess.id.desc()))
    return [{"user_id": r.user_id, "action": r.action, "integrity_ok": r.integrity_ok, "at": r.created_at} for r in rows]


@router.post("/orgs/{org_id}/evidence", status_code=201)
async def upload_evidence(file: UploadFile = File(...), finding_id: uuid.UUID | None = Form(None),
                          description: str = Form(""), url: str | None = Form(None),
                          ctx: OrgContext = Depends(require("evidence.access")), db: Session = Depends(get_db)):
    """Customer-provided screenshots/PDFs (e.g. marketplace pages that cannot be scanned automatically)."""
    data = await file.read(15 * 1024 * 1024 + 1)
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(413, "file larger than 15 MB")
    ctype = next((t for magic, t in UPLOAD_TYPES.items() if data.startswith(magic)), None)
    if not ctype:
        raise HTTPException(415, "upload a PDF, PNG or JPEG")
    ev = storage.store(db, org_id=ctx.org_id, scan_id=None, evidence_type="manual_upload", data=data, content_type=ctype,
                       source="manual_upload", url=url, captured_by=ctx.user_id, masked=False,
                       meta={"filename": (file.filename or "")[:200], "description": description[:1000]})
    if finding_id:
        f = _finding(db, ctx, finding_id)
        db.add(FindingEvidence(finding_id=f.id, evidence_id=ev.id, org_id=ctx.org_id, role="manual"))
    audit.record(db, ctx.audit, "evidence.uploaded", org_id=ctx.org_id, resource_type="evidence", resource_id=ev.id,
                 after={"finding_id": str(finding_id) if finding_id else None})
    return {"id": str(ev.id), "sha256": ev.sha256}


@router.get("/orgs/{org_id}/findings/{fid}/evidence-export")
def export_evidence(fid: uuid.UUID, ctx: OrgContext = Depends(require("evidence.access")), db: Session = Depends(get_db)):
    f = _finding(db, ctx, fid)
    evs = db.scalars(select(Evidence).join(FindingEvidence, FindingEvidence.evidence_id == Evidence.id)
                     .where(FindingEvidence.finding_id == f.id)).all()
    buf = io.BytesIO()
    manifest = {"finding": json.loads(json.dumps(finding_out(f), default=str)), "exported_at": datetime.now(UTC).isoformat(),
                "exported_by": str(ctx.user_id), "items": []}
    ext = {"image/png": "png", "image/jpeg": "jpg", "text/html": "html", "application/json": "json", "application/pdf": "pdf"}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for ev in evs:
            if ev.storage_key == "deleted":
                manifest["items"].append({"id": str(ev.id), "deleted": True, "sha256": ev.sha256})
                continue
            data = storage.read_verified(ev)
            name = f"evidence/{ev.evidence_type}-{ev.id}.{ext.get(ev.content_type, 'bin')}"
            z.writestr(name, data)
            manifest["items"].append({"id": str(ev.id), "file": name, "sha256": ev.sha256, "type": ev.evidence_type,
                                      "url": ev.url, "captured_at": ev.captured_at.isoformat(), "meta": ev.meta})
            db.add(EvidenceAccess(org_id=ctx.org_id, evidence_id=ev.id, user_id=ctx.user_id, action="export"))
        body = json.dumps(manifest, indent=2, default=str).encode()
        z.writestr("manifest.json", body)
        z.writestr("manifest.sha256", sha256_hex(body))
    audit.record(db, ctx.audit, "evidence.exported", org_id=ctx.org_id, resource_type="finding", resource_id=f.id,
                 after={"items": len(evs)})
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="finding-{f.id}-evidence.zip"'})
