"""Quick Check API: check one public product page against entered product details, with proof."""
import json
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_db, require
from app.api.findings import finding_out
from app.core import audit
from app.models import Finding, ScanJob
from app.quickcheck import (
    FIELDS,
    QuickCheckRefused,
    extract_details,
    run_pasted_check,
    run_quick_check,
)
from app.scanner.ssrf import BlockedTarget

router = APIRouter(tags=["quick-check"])


class ProductIn(BaseModel):
    name: str | None = Field(default=None, max_length=300)
    brand: str | None = Field(default=None, max_length=200)
    mrp: str | None = Field(default=None, max_length=30)
    selling_price: str | None = Field(default=None, max_length=30)
    net_quantity: str | None = Field(default=None, max_length=60)
    manufacturer: str | None = Field(default=None, max_length=300)
    country_of_origin: str | None = Field(default=None, max_length=60)
    fssai_licence: str | None = Field(default=None, max_length=30)
    seller: str | None = Field(default=None, max_length=200)


class QuickCheckIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    product: ProductIn = ProductIn()
    attest: bool = False
    use_ai: bool = True


STALE_AFTER = timedelta(minutes=4)


def _expire_if_stuck(db: Session, s: ScanJob) -> None:
    """A check still 'running' long after it started was cut off (server restart or out of memory)."""
    started = s.started_at or s.created_at
    if s.state in ("queued", "running") and started and datetime.now(UTC) - started > STALE_AFTER:
        s.state, s.failure_code, s.finished_at = "failed", "interrupted", datetime.now(UTC)
        s.failure_reason = ("The check was interrupted before it finished (the server restarted, usually because it "
                            "ran out of memory on a long page). Run it again, or use the DarkGuard browser extension "
                            "for this page.")
        db.commit()


def _out(db: Session, s: ScanJob, full: bool = False) -> dict:
    _expire_if_stuck(db, s)
    cfg = s.config or {}
    report = cfg.get("report") or {}
    out = {"id": str(s.id), "url": cfg.get("url"), "mode": cfg.get("mode", "browser"), "state": s.state, "created_at": s.created_at,
           "finished_at": s.finished_at, "findings_count": s.findings_count, "failure_reason": s.failure_reason,
           "product_name": (cfg.get("product") or {}).get("name"),
           "summary": {r: sum(1 for f in report.get("fields", []) if f["result"] == r)
                       for r in ("match", "partial", "mismatch", "not_found")}}
    if full:
        findings = db.scalars(select(Finding).where(Finding.org_id == s.org_id, Finding.last_seen_scan_id == s.id)).all()
        out.update(product=cfg.get("product"), report=report, notes=s.notes,
                   findings=[_finding_reason(f) for f in findings])
    return out


@router.get("/orgs/{org_id}/quick-checks/fields")
def fields(ctx: OrgContext = Depends(require("finding.view"))):
    return FIELDS


@router.post("/orgs/{org_id}/quick-checks", status_code=201)
def create(body: QuickCheckIn, ctx: OrgContext = Depends(require("scan.start")), db: Session = Depends(get_db)):
    if not body.attest:
        raise HTTPException(422, "confirm that you may inspect this public page")
    try:
        scan = run_quick_check(db, ctx.org_id, ctx.user_id, body.url, body.product.model_dump(), body.use_ai)
    except QuickCheckRefused as e:
        raise HTTPException(409, str(e))
    except BlockedTarget as e:
        raise HTTPException(422, f"this address cannot be checked: {e}")
    audit.record(db, ctx.audit, "quick_check.run", org_id=ctx.org_id, resource_type="scan", resource_id=scan.id,
                 after={"url": body.url, "state": scan.state, "attested": True})
    return _out(db, scan, full=True)


@router.post("/orgs/{org_id}/quick-checks/pasted", status_code=201)
async def create_pasted(url: str = Form(...), page_text: str = Form(...), product: str = Form("{}"),
                        attest: bool = Form(False), use_ai: bool = Form(True), screenshot: UploadFile | None = File(None),
                        title: str | None = Form(None), via: str = Form("pasted"),
                        ctx: OrgContext = Depends(require("scan.start")), db: Session = Depends(get_db)):
    """For sites that block automated visits (Amazon, Flipkart, ...): the user copies the page text from their own
    browser and attaches a screenshot; DarkGuard runs the same comparison and checks on it."""
    if not attest:
        raise HTTPException(422, "confirm that you may check this page")
    if len(page_text) > 300_000:
        raise HTTPException(413, "page text is too long (max 300,000 characters)")
    try:
        details = ProductIn(**json.loads(product or "{}")).model_dump()
    except (ValueError, TypeError) as e:
        raise HTTPException(422, f"invalid product details: {e}")
    shot = None
    if screenshot is not None and screenshot.filename:
        shot = await screenshot.read(15 * 1024 * 1024 + 1)
        if len(shot) > 15 * 1024 * 1024:
            raise HTTPException(413, "screenshot is too large (max 15 MB)")
    try:
        scan = run_pasted_check(db, ctx.org_id, ctx.user_id, url, details, page_text, shot or None, use_ai,
                                title=(title or "")[:500] or None, via="extension" if via == "extension" else "pasted")
    except QuickCheckRefused as e:
        raise HTTPException(422, str(e))
    audit.record(db, ctx.audit, "quick_check.run", org_id=ctx.org_id, resource_type="scan", resource_id=scan.id,
                 after={"url": scan.config.get("url"), "mode": scan.config.get("mode"), "screenshot": bool(shot), "attested": True})
    return _out(db, scan, full=True)


class ExtractIn(BaseModel):
    page_text: str = Field(min_length=1, max_length=300_000)
    title: str | None = Field(default=None, max_length=500)
    use_ai: bool = True


@router.post("/orgs/{org_id}/quick-checks/extract")
def extract(body: ExtractIn, ctx: OrgContext = Depends(require("scan.start")), db: Session = Depends(get_db)):
    """Product details found in pasted page text, to pre-fill the Quick Check form."""
    found = extract_details(db, ctx.org_id, body.page_text, body.title, body.use_ai)
    return {k: v for k, v in found.items() if k in FIELDS}


@router.get("/orgs/{org_id}/quick-checks")
def list_checks(ctx: OrgContext = Depends(require("finding.view")), db: Session = Depends(get_db)):
    rows = db.scalars(select(ScanJob).where(ScanJob.org_id == ctx.org_id, ScanJob.scan_type == "public_page")
                      .order_by(ScanJob.created_at.desc()).limit(50)).all()
    return [_out(db, s) for s in rows if (s.config or {}).get("source") == "quick_check"]


@router.get("/orgs/{org_id}/quick-checks/{sid}")
def get_check(sid: uuid.UUID, ctx: OrgContext = Depends(require("finding.view")), db: Session = Depends(get_db)):
    s = db.get(ScanJob, sid)
    if not s or s.org_id != ctx.org_id or (s.config or {}).get("source") != "quick_check":
        raise HTTPException(404, "quick check not found")
    return _out(db, s, full=True)


def _finding_reason(f: Finding) -> dict:
    """Brief finding plus the short reason it was flagged: what was seen and which check matched."""
    from app.rulepacks import checks

    names = {}
    try:
        names = {c["id"]: c["name"] for c in checks(f.framework, f.category_code)}
    except Exception:  # unknown framework/category: show rule IDs only
        pass
    rules = [r.split(":")[0] for r in (f.detection_method or [])]
    return {**finding_out(f, brief=True), "observation": f.observation,
            "rules": [{"id": r, "name": names.get(r, r)} for r in rules],
            "guideline_reference": (f.regulatory_reference or {}).get("guideline_reference")}

