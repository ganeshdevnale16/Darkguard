"""Compliance checklist reviews: product-level reviews against the checklist packs (Legal Metrology, FSSAI,
Consumer Protection / E-Commerce, Cosmetics), with owners, evidence, automatic page checks, sign-off and reports.

Rules:
- an item is marked `compliant` only with at least one evidence file attached
- `gap` and `not_applicable` need a note
- the item's owner cannot mark their own item compliant (a second person confirms: maker-checker)
- automatic checks only record observations; people set the status
"""
import json
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_db, get_user, require
from app.checklists import applicable, checkpoint, load_pack
from app.checklists.auto import run as run_checks
from app.checklists.auto import summarize
from app.core import audit
from app.evidence import storage
from app.models import (
    ChecklistItem,
    ComplianceReview,
    DigitalAsset,
    Evidence,
    Finding,
    MarketplaceListing,
    Membership,
    User,
)

router = APIRouter(tags=["checklists"])
STATUSES = ("not_started", "in_review", "compliant", "gap", "not_applicable")
PACK = "IN-PRODUCT-COMPLIANCE"
OPEN_FINDINGS = ("pending_review", "verified", "assigned", "remediation_in_progress", "pending_validation",
                 "requires_legal_review", "reopened")
UPLOAD_TYPES = {b"%PDF": "application/pdf", b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg"}


@router.get("/checklists/packs")
def packs(user: User = Depends(get_user)):
    return load_pack(PACK)


class ReviewIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    product_name: str | None = Field(default=None, max_length=300)
    brand: str | None = Field(default=None, max_length=200)
    sku: str | None = Field(default=None, max_length=120)
    product_types: list[str] = Field(min_length=1)
    frameworks: list[str] | None = None
    asset_id: uuid.UUID | None = None
    product_url: str | None = Field(default=None, max_length=2000)
    listing_id: uuid.UUID | None = None


def _counts(items: list[ChecklistItem]) -> dict:
    c = {s: 0 for s in STATUSES}
    for i in items:
        c[i.status] += 1
    decided = c["compliant"] + c["gap"] + c["not_applicable"]
    return {**c, "total": len(items), "decided": decided,
            "progress": round(100 * decided / len(items)) if items else 0}


def review_out(r: ComplianceReview, items: list[ChecklistItem]) -> dict:
    out = {k: getattr(r, k) for k in ("id", "name", "pack", "pack_version", "product_name", "brand", "sku",
                                      "product_types", "frameworks", "asset_id", "product_url", "listing_id", "status",
                                      "created_by", "created_at", "last_auto_check_at", "signed_off_by", "signed_off_at")}
    out["counts"] = _counts(items)
    return out


def _review(db, ctx, rid) -> ComplianceReview:
    r = db.get(ComplianceReview, rid)
    if not r or r.org_id != ctx.org_id:
        raise HTTPException(404, "review not found")
    return r


def _items(db, rid) -> list[ChecklistItem]:
    return list(db.scalars(select(ChecklistItem).where(ChecklistItem.review_id == rid)
                           .order_by(ChecklistItem.checkpoint_id)))


@router.post("/orgs/{org_id}/compliance-reviews", status_code=201)
def create_review(body: ReviewIn, ctx: OrgContext = Depends(require("checklist.manage")), db: Session = Depends(get_db)):
    pack = load_pack(PACK)
    bad = set(body.product_types) - set(pack["product_types"])
    if bad:
        raise HTTPException(422, f"unknown product types {sorted(bad)}; use {sorted(pack['product_types'])}")
    if body.frameworks and set(body.frameworks) - set(pack["frameworks"]):
        raise HTTPException(422, f"frameworks must be from {sorted(pack['frameworks'])}")
    if body.asset_id:
        a = db.get(DigitalAsset, body.asset_id)
        if not a or a.org_id != ctx.org_id:
            raise HTTPException(422, "asset not found in this organization")
    if body.listing_id:
        li = db.get(MarketplaceListing, body.listing_id)
        if not li or li.org_id != ctx.org_id:
            raise HTTPException(422, "marketplace listing not found in this organization")
    cps = applicable(PACK, body.product_types, body.frameworks)
    if not cps:
        raise HTTPException(422, "no checkpoints apply to that selection")
    r = ComplianceReview(org_id=ctx.org_id, pack=PACK, pack_version=pack["version"], created_by=ctx.user_id,
                         **body.model_dump())
    db.add(r)
    db.flush()
    for c in cps:
        db.add(ChecklistItem(org_id=ctx.org_id, review_id=r.id, checkpoint_id=c["id"]))
    db.flush()
    audit.record(db, ctx.audit, "checklist.review_created", org_id=ctx.org_id, resource_type="compliance_review",
                 resource_id=r.id, after={**body.model_dump(mode="json"), "items": len(cps)})
    return review_out(r, _items(db, r.id))


@router.get("/orgs/{org_id}/compliance-reviews")
def list_reviews(ctx: OrgContext = Depends(require("finding.view")), db: Session = Depends(get_db)):
    reviews = db.scalars(select(ComplianceReview).where(ComplianceReview.org_id == ctx.org_id)
                         .order_by(ComplianceReview.created_at.desc())).all()
    items: dict = {}
    for i in db.scalars(select(ChecklistItem).where(ChecklistItem.org_id == ctx.org_id)):
        items.setdefault(i.review_id, []).append(i)
    return [review_out(r, items.get(r.id, [])) for r in reviews]


def item_out(i: ChecklistItem, names: dict, evidence: dict) -> dict:
    cp = checkpoint(PACK, i.checkpoint_id)
    return {"id": str(i.id), "checkpoint": cp, "status": i.status, "owner_id": i.owner_id,
            "owner_name": names.get(i.owner_id), "reviewer_id": i.reviewer_id, "reviewer_name": names.get(i.reviewer_id),
            "due_date": i.due_date, "notes": i.notes, "reviewed_at": i.reviewed_at, "auto_result": i.auto_result,
            "auto_summary": i.auto_summary,
            "evidence": [evidence[e] for e in i.evidence_ids if e in evidence]}


def _names(db, org_id) -> dict:
    return {u.id: u.full_name or u.email for u in db.scalars(
        select(User).join(Membership, Membership.user_id == User.id).where(Membership.org_id == org_id))}


@router.get("/orgs/{org_id}/compliance-reviews/{rid}")
def get_review(rid: uuid.UUID, ctx: OrgContext = Depends(require("finding.view")), db: Session = Depends(get_db)):
    r = _review(db, ctx, rid)
    items = _items(db, r.id)
    ev_ids = {uuid.UUID(e) for i in items for e in i.evidence_ids}
    evidence = {str(e.id): {"id": str(e.id), "type": e.evidence_type, "sha256": e.sha256, "content_type": e.content_type,
                            "filename": e.meta.get("filename"), "captured_at": e.captured_at}
                for e in (db.scalars(select(Evidence).where(Evidence.id.in_(ev_ids))) if ev_ids else [])}
    names = _names(db, ctx.org_id)
    out = review_out(r, items)
    out["items"] = [item_out(i, names, evidence) for i in items]
    out["frameworks_catalog"] = load_pack(PACK)["frameworks"]
    out["pack_status"] = {"status": load_pack(PACK)["status"], "note": load_pack(PACK)["status_note"]}
    return out


class ItemPatch(BaseModel):
    status: str | None = None
    notes: str | None = Field(default=None, max_length=8000)
    owner_id: uuid.UUID | None = None
    due_date: datetime | None = None


def _item(db, ctx, rid, iid) -> tuple[ComplianceReview, ChecklistItem]:
    r = _review(db, ctx, rid)
    i = db.get(ChecklistItem, iid)
    if not i or i.review_id != r.id:
        raise HTTPException(404, "checklist item not found")
    return r, i


@router.patch("/orgs/{org_id}/compliance-reviews/{rid}/items/{iid}")
def update_item(rid: uuid.UUID, iid: uuid.UUID, body: ItemPatch, ctx: OrgContext = Depends(require("checklist.contribute")),
                db: Session = Depends(get_db)):
    r, i = _item(db, ctx, rid, iid)
    if r.status == "completed":
        raise HTTPException(409, "review is signed off; reopen it to make changes")
    changes = body.model_dump(exclude_unset=True)
    if ("owner_id" in changes or "due_date" in changes) and not ctx.can("checklist.manage"):
        raise HTTPException(403, "missing permission: checklist.manage")
    if "owner_id" in changes and changes["owner_id"]:
        if not db.scalar(select(Membership).where(Membership.org_id == ctx.org_id, Membership.user_id == changes["owner_id"],
                                                  Membership.status == "active")):
            raise HTTPException(422, "owner must be an active member of this organization")
    new_status = changes.get("status")
    notes = changes.get("notes", i.notes)
    if new_status:
        if new_status not in STATUSES:
            raise HTTPException(422, f"status must be one of {STATUSES}")
        if new_status in ("compliant", "gap", "not_applicable"):
            if not ctx.can("checklist.review"):
                raise HTTPException(403, "missing permission: checklist.review")
            if i.owner_id and i.owner_id == ctx.user_id and new_status == "compliant":
                raise HTTPException(403, "maker-checker: the item owner cannot confirm their own item as compliant")
        if new_status == "compliant" and not i.evidence_ids:
            raise HTTPException(422, "attach at least one evidence file before marking compliant")
        if new_status in ("gap", "not_applicable") and not (notes or "").strip():
            raise HTTPException(422, f"add a note explaining why the item is {new_status.replace('_', ' ')}")
    before = {k: getattr(i, k) for k in changes}
    for k, v in changes.items():
        setattr(i, k, v)
    if new_status in ("compliant", "gap", "not_applicable"):
        i.reviewer_id, i.reviewed_at = ctx.user_id, datetime.now(UTC)
    audit.record(db, ctx.audit, "checklist.item_updated", org_id=ctx.org_id, resource_type="checklist_item",
                 resource_id=i.id, before=before, after={**changes, "checkpoint": i.checkpoint_id})
    return {"id": str(i.id), "status": i.status, "notes": i.notes, "owner_id": i.owner_id, "due_date": i.due_date}


@router.post("/orgs/{org_id}/compliance-reviews/{rid}/items/{iid}/evidence", status_code=201)
async def add_evidence(rid: uuid.UUID, iid: uuid.UUID, file: UploadFile = File(...),
                       ctx: OrgContext = Depends(require("checklist.contribute")), db: Session = Depends(get_db)):
    r, i = _item(db, ctx, rid, iid)
    if r.status == "completed":
        raise HTTPException(409, "review is signed off")
    data = await file.read(15 * 1024 * 1024 + 1)
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(413, "file larger than 15 MB")
    ctype = next((t for magic, t in UPLOAD_TYPES.items() if data.startswith(magic)), None)
    if not ctype:
        raise HTTPException(415, "upload a PDF, PNG or JPEG")
    ev = storage.store(db, org_id=ctx.org_id, scan_id=None, evidence_type="checklist_evidence", data=data,
                       content_type=ctype, source="manual_upload", captured_by=ctx.user_id, masked=False,
                       meta={"filename": (file.filename or "")[:200], "review_id": str(r.id),
                             "checkpoint": i.checkpoint_id})
    i.evidence_ids = [*i.evidence_ids, str(ev.id)]
    if i.status == "not_started":
        i.status = "in_review"
    audit.record(db, ctx.audit, "checklist.evidence_added", org_id=ctx.org_id, resource_type="checklist_item",
                 resource_id=i.id, after={"evidence_id": str(ev.id), "checkpoint": i.checkpoint_id})
    return {"evidence_id": str(ev.id), "sha256": ev.sha256, "status": i.status}


def _page_text(db, ctx, r: ComplianceReview) -> tuple[str, list[str], str | None, str]:
    """Returns (text, links, evidence_id, source description) for automatic checks."""
    if r.listing_id:
        li = db.get(MarketplaceListing, r.listing_id)
        text = f"{li.title}\n{li.description or ''}\n" + json.dumps(li.raw, ensure_ascii=False)[:20000]
        return text, [], None, f"marketplace listing {li.external_id}"
    if not r.product_url:
        raise HTTPException(422, "add a product page URL or a marketplace listing to run automatic checks")
    if not r.asset_id:
        raise HTTPException(422, "link the review to a verified digital asset to check its product page")
    asset = db.get(DigitalAsset, r.asset_id)
    from app.scanner.ssrf import host_allowed, normalise_host

    if asset.authorization_status != "verified":
        raise HTTPException(409, "verify ownership of the linked asset first")
    if not host_allowed(normalise_host(r.product_url), [asset.identifier]):
        raise HTTPException(422, "product URL is not on the linked asset's domain")
    from app.scanner.browser import JourneyRunner, ManualIntervention
    from app.scanner.ssrf import BlockedTarget

    runner = JourneyRunner([asset.identifier] + list(asset.allowed_third_party_domains or []), max_seconds=120)
    try:
        res = runner.run([{"name": "checklist", "steps": [{"action": "goto", "url": r.product_url, "label": "Product page"}]}])
    except (ManualIntervention, BlockedTarget) as e:
        raise HTTPException(409, f"page could not be checked: {e}")
    if not res.captures:
        raise HTTPException(502, "the product page could not be loaded: " + "; ".join(res.notes)[:300])
    cap = res.captures[0]
    ev = storage.store(db, org_id=ctx.org_id, scan_id=None, evidence_type="screenshot_full", data=cap.screenshot,
                       content_type="image/png", url=cap.url, source="scanner",
                       meta={"review_id": str(r.id), "purpose": "checklist auto-check"})
    links = cap.data.get("links", []) + [c.get("href") or "" for c in cap.data.get("controls", [])]
    return cap.data.get("text", ""), links, str(ev.id), cap.url


@router.post("/orgs/{org_id}/compliance-reviews/{rid}/auto-check")
def auto_check(rid: uuid.UUID, ctx: OrgContext = Depends(require("checklist.manage")), db: Session = Depends(get_db)):
    r = _review(db, ctx, rid)
    text, links, ev_id, source = _page_text(db, ctx, r)
    context = {}
    if r.asset_id:
        context["open_dark_pattern_findings"] = db.scalar(select(func.count()).select_from(Finding).where(
            Finding.org_id == ctx.org_id, Finding.asset_id == r.asset_id, Finding.status.in_(OPEN_FINDINGS)))
    checked = 0
    for i in _items(db, r.id):
        ids = checkpoint(PACK, i.checkpoint_id)["auto_checks"]
        if not ids:
            continue
        results = run_checks(ids, text, links, context)
        i.auto_result = {"source": source, "evidence_id": ev_id, "checked_at": datetime.now(UTC).isoformat(),
                         "checks": results}
        i.auto_summary = summarize(results)
        checked += 1
    r.last_auto_check_at = datetime.now(UTC)
    audit.record(db, ctx.audit, "checklist.auto_checked", org_id=ctx.org_id, resource_type="compliance_review",
                 resource_id=r.id, after={"items_checked": checked, "source": source})
    return {"items_checked": checked, "source": source, "evidence_id": ev_id}


@router.post("/orgs/{org_id}/compliance-reviews/{rid}/sign-off")
def sign_off(rid: uuid.UUID, ctx: OrgContext = Depends(require("checklist.manage")), db: Session = Depends(get_db)):
    r = _review(db, ctx, rid)
    pending = [i.checkpoint_id for i in _items(db, r.id) if i.status in ("not_started", "in_review")]
    if pending:
        raise HTTPException(409, f"decide every item before sign-off; still open: {', '.join(pending)}")
    r.status, r.signed_off_by, r.signed_off_at = "completed", ctx.user_id, datetime.now(UTC)
    audit.record(db, ctx.audit, "checklist.signed_off", org_id=ctx.org_id, resource_type="compliance_review",
                 resource_id=r.id, after=_counts(_items(db, r.id)))
    return review_out(r, _items(db, r.id))


@router.post("/orgs/{org_id}/compliance-reviews/{rid}/reopen")
def reopen(rid: uuid.UUID, ctx: OrgContext = Depends(require("checklist.manage")), db: Session = Depends(get_db)):
    r = _review(db, ctx, rid)
    r.status, r.signed_off_by, r.signed_off_at = "open", None, None
    audit.record(db, ctx.audit, "checklist.reopened", org_id=ctx.org_id, resource_type="compliance_review",
                 resource_id=r.id)
    return review_out(r, _items(db, r.id))


@router.get("/orgs/{org_id}/compliance-reviews/{rid}/report")
def report(rid: uuid.UUID, format: str = Query("pdf", pattern="^(pdf|xlsx)$"),
           ctx: OrgContext = Depends(require("report.export")), db: Session = Depends(get_db)):
    from app.models import Organization
    from app.reports.checklist_report import build_checklist_pdf, build_checklist_xlsx

    detail = get_review(rid, ctx, db)
    org = db.get(Organization, ctx.org_id)
    data = (build_checklist_pdf if format == "pdf" else build_checklist_xlsx)(
        {"org": {"name": org.name, "legal_name": org.legal_name}, "review": detail, "pack": load_pack(PACK)})
    ctype = "application/pdf" if format == "pdf" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    ev = storage.store(db, org_id=ctx.org_id, scan_id=None, evidence_type="report_file", data=data, content_type=ctype,
                       source="report", captured_by=ctx.user_id, meta={"report_type": "compliance_checklist",
                                                                       "review_id": str(rid)})
    audit.record(db, ctx.audit, "report.generated", org_id=ctx.org_id, resource_type="compliance_review",
                 resource_id=rid, after={"type": "compliance_checklist", "format": format, "evidence_id": str(ev.id)})
    return Response(data, media_type=ctype, headers={
        "Content-Disposition": f'attachment; filename="compliance-review-{str(rid)[:8]}.{format}"',
        "X-Report-SHA256": ev.sha256})
