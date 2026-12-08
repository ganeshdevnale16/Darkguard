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
from app.checklists import checkpoint, load_pack
from app.checklists import library as lib
from app.checklists.auto import CHECKS as AUTO_CHECKS
from app.checklists.auto import run as run_checks
from app.checklists.auto import summarize
from app.core import audit
from app.evidence import storage
from app.models import (
    ChecklistCheckpoint,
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
    if body.asset_id:
        a = db.get(DigitalAsset, body.asset_id)
        if not a or a.org_id != ctx.org_id:
            raise HTTPException(422, "asset not found in this organization")
    if body.listing_id:
        li = db.get(MarketplaceListing, body.listing_id)
        if not li or li.org_id != ctx.org_id:
            raise HTTPException(422, "marketplace listing not found in this organization")
    rows = lib.ensure_library(db, ctx.org_id)
    if body.frameworks and set(body.frameworks) - set(lib.frameworks(rows)):
        raise HTTPException(422, f"frameworks must be from {sorted(lib.frameworks(rows))}")
    cps = lib.applicable(rows, body.product_types, body.frameworks)
    if not cps:
        raise HTTPException(422, "no checkpoints apply to that selection")
    r = ComplianceReview(org_id=ctx.org_id, pack=PACK, pack_version=pack["version"], created_by=ctx.user_id,
                         **body.model_dump())
    db.add(r)
    db.flush()
    for c in cps:
        db.add(ChecklistItem(org_id=ctx.org_id, review_id=r.id, checkpoint_id=c["id"], checkpoint=c))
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


def _cp(i: ChecklistItem) -> dict:
    """The item's own copy of its checkpoint; older items fall back to the built-in pack."""
    if i.checkpoint:
        return i.checkpoint
    try:
        return checkpoint(PACK, i.checkpoint_id)
    except KeyError:
        return {"id": i.checkpoint_id, "framework": "OTHER", "pillar": "", "section": "", "requirement": i.checkpoint_id,
                "details": "", "evidence_required": "", "reference_submitted": "", "reference_suggested": "",
                "reference_note": "", "reference_verified": False, "applies_to": ["all"], "auto_checks": []}


def item_out(i: ChecklistItem, names: dict, evidence: dict) -> dict:
    cp = _cp(i)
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
    catalog = lib.frameworks(lib.ensure_library(db, ctx.org_id))
    for it in out["items"]:
        fw = it["checkpoint"]["framework"]
        catalog.setdefault(fw, it["checkpoint"].get("framework_label") or fw)
    out["frameworks_catalog"] = catalog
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
    if changes.get("owner_id"):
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
    from app.models import Organization

    if db.get(Organization, ctx.org_id).is_demo:
        # Demo workspace: read the recorded DeskNest product page (no live browsing), whatever link was entered.
        from app.demo import fixture

        cap = fixture.product_page()
        shot = (fixture.DIR / f"{cap['index']:02d}.png").read_bytes()
        ev = storage.store(db, org_id=ctx.org_id, scan_id=None, evidence_type="screenshot_full", data=shot,
                           content_type="image/png", url=cap["url"], source="scanner",
                           meta={"review_id": str(r.id), "purpose": "checklist auto-check", "demo": True})
        data = cap["data"]
        links = data.get("links", []) + [c.get("href") or "" for c in data.get("controls", [])]
        return data.get("text", ""), links, str(ev.id), f"{cap['url']} (recorded demo page)"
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
        ids = [x for x in _cp(i).get("auto_checks", []) if x in AUTO_CHECKS]
        if not ids:
            continue
        results = run_checks(ids, text, links, context)
        i.auto_result = {"source": source, "evidence_id": ev_id, "checked_at": datetime.now(UTC).isoformat(),
                         "checks": results}
        i.auto_summary = summarize(results)
        checked += 1
        if i.status not in ("not_started", "in_review"):
            continue  # a person already decided this item: keep their decision and notes
        # Attach the page capture as evidence, write the finding into the notes, and propose a status:
        # anything missing -> Gap; everything found -> In review (a reviewer still confirms Compliant).
        if ev_id and ev_id not in (i.evidence_ids or []):
            i.evidence_ids = [*(i.evidence_ids or []), ev_id]
        lines = []
        for c in results.values():
            mark = {"found": "OK", "not_found": "MISSING", "review": "CHECK"}.get(c["result"], c["result"].upper())
            what = c.get("detail") or ", ".join(str(m) for m in (c.get("matches") or [])[:3]) or ""
            lines.append(f"[{mark}] {c['label']}" + (f": {what}" if what else ""))
        missing = any(c["result"] == "not_found" for c in results.values())
        note = (f"Automatic check {datetime.now(UTC):%d %b %Y %H:%M} UTC on {source}\n" + "\n".join(lines)
                + ("\nProposed: GAP. A reviewer should confirm." if missing
                   else "\nProposed: looks compliant. A second person confirms Compliant."))
        old = (i.notes or "").split("Automatic check ")[0].strip()  # keep a person's own notes, replace the last auto note
        i.notes = (old + "\n\n" if old else "") + note
        i.status = "gap" if missing else "in_review"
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
        {"org": {"name": org.name, "legal_name": org.legal_name}, "review": detail,
         "pack": {**load_pack(PACK), "frameworks": detail["frameworks_catalog"]}})
    ctype = "application/pdf" if format == "pdf" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    ev = storage.store(db, org_id=ctx.org_id, scan_id=None, evidence_type="report_file", data=data, content_type=ctype,
                       source="report", captured_by=ctx.user_id, meta={"report_type": "compliance_checklist",
                                                                       "review_id": str(rid)})
    audit.record(db, ctx.audit, "report.generated", org_id=ctx.org_id, resource_type="compliance_review",
                 resource_id=rid, after={"type": "compliance_checklist", "format": format, "evidence_id": str(ev.id)})
    return Response(data, media_type=ctype, headers={
        "Content-Disposition": f'attachment; filename="compliance-review-{str(rid)[:8]}.{format}"',
        "X-Report-SHA256": ev.sha256})


# ---------------------------------------------------------------- checkpoint library (add / edit / remove)
class CheckpointIn(BaseModel):
    code: str | None = Field(default=None, max_length=20)
    framework: str | None = Field(default=None, max_length=40)  # existing framework key
    framework_label: str | None = Field(default=None, max_length=120)  # or a new framework by name
    pillar: str = Field(default="", max_length=300)
    section: str = Field(default="", max_length=200)
    requirement: str = Field(min_length=2, max_length=300)
    details: str = Field(default="", max_length=4000)
    evidence_required: str = Field(default="", max_length=2000)
    reference_submitted: str = Field(default="", max_length=2000)
    reference_suggested: str = Field(default="", max_length=2000)
    reference_note: str = Field(default="", max_length=2000)
    applies_to: list[str] = Field(default=["all"], min_length=1)
    auto_checks: list[str] = []


class CheckpointPatch(BaseModel):
    framework: str | None = Field(default=None, max_length=40)
    framework_label: str | None = Field(default=None, max_length=120)
    pillar: str | None = Field(default=None, max_length=300)
    section: str | None = Field(default=None, max_length=200)
    requirement: str | None = Field(default=None, min_length=2, max_length=300)
    details: str | None = Field(default=None, max_length=4000)
    evidence_required: str | None = Field(default=None, max_length=2000)
    reference_submitted: str | None = Field(default=None, max_length=2000)
    reference_suggested: str | None = Field(default=None, max_length=2000)
    reference_note: str | None = Field(default=None, max_length=2000)
    applies_to: list[str] | None = None
    auto_checks: list[str] | None = None
    active: bool | None = None


def lib_out(r: ChecklistCheckpoint) -> dict:
    return {**lib.as_checkpoint(r), "source": r.source, "active": r.active,
            "edited": r.source == "system" and _differs_from_pack(r)}


def _differs_from_pack(r: ChecklistCheckpoint) -> bool:
    try:
        base = checkpoint(PACK, r.code)
    except KeyError:
        return False
    return any(r.data.get(k) != base.get(k) for k in (*lib.TEXT_FIELDS, "framework", "applies_to", "auto_checks"))


def _validate(values: dict, rows) -> dict:
    pack = load_pack(PACK)
    if "applies_to" in values and values["applies_to"] is not None:
        bad = set(values["applies_to"]) - set(pack["product_types"])
        if bad:
            raise HTTPException(422, f"applies_to must be from {sorted(pack['product_types'])}")
    if values.get("auto_checks"):
        bad = set(values["auto_checks"]) - set(AUTO_CHECKS)
        if bad:
            raise HTTPException(422, f"unknown automatic checks {sorted(bad)}")
    label = (values.pop("framework_label", None) or "").strip()
    if label:
        values["framework"], values["framework_label"] = lib.framework_key(label), label
    elif values.get("framework") and values["framework"] not in lib.frameworks(rows):
        raise HTTPException(422, f"framework must be one of {sorted(lib.frameworks(rows))}, or give framework_label")
    return values


def _lib_row(db, ctx, code: str) -> ChecklistCheckpoint:
    lib.ensure_library(db, ctx.org_id)
    row = db.scalar(select(ChecklistCheckpoint).where(ChecklistCheckpoint.org_id == ctx.org_id,
                                                      ChecklistCheckpoint.code == code.upper()))
    if not row:
        raise HTTPException(404, "checkpoint not found")
    return row


@router.get("/orgs/{org_id}/checkpoints")
def list_checkpoints(ctx: OrgContext = Depends(require("finding.view")), db: Session = Depends(get_db)):
    rows = lib.ensure_library(db, ctx.org_id)
    pack = load_pack(PACK)
    return {"checkpoints": [lib_out(r) for r in rows], "frameworks": lib.frameworks(rows),
            "product_types": pack["product_types"], "auto_checks": {k: v["label"] for k, v in AUTO_CHECKS.items()},
            "pack": {"name": pack["pack"], "version": pack["version"], "status": pack["status"]}}


@router.post("/orgs/{org_id}/checkpoints", status_code=201)
def add_checkpoint(body: CheckpointIn, ctx: OrgContext = Depends(require("checklist.manage")),
                   db: Session = Depends(get_db)):
    rows = lib.ensure_library(db, ctx.org_id)
    values = _validate(body.model_dump(exclude={"code"}), rows)
    if not values.get("framework"):
        raise HTTPException(422, "choose a framework or type a new framework name")
    code = (body.code or "").strip().upper() or lib.next_code(rows)
    if not lib.CODE_RE.match(code):
        raise HTTPException(422, "code: 2-20 capital letters, digits or dashes, e.g. CUS-01")
    if code in {r.code for r in rows}:
        raise HTTPException(409, f"checkpoint {code} already exists")
    values.setdefault("framework_label", lib.frameworks(rows).get(values["framework"]))
    values["reference_verified"] = False
    row = ChecklistCheckpoint(org_id=ctx.org_id, code=code, data=values, source="custom", active=True,
                              sort=max([r.sort for r in rows] + [0]) + 10)
    db.add(row)
    db.flush()
    audit.record(db, ctx.audit, "checklist.checkpoint_added", org_id=ctx.org_id, resource_type="checklist_checkpoint",
                 resource_id=row.id, after={"code": code, **values})
    return lib_out(row)


@router.patch("/orgs/{org_id}/checkpoints/{code}")
def edit_checkpoint(code: str, body: CheckpointPatch, ctx: OrgContext = Depends(require("checklist.manage")),
                    db: Session = Depends(get_db)):
    row = _lib_row(db, ctx, code)
    changes = body.model_dump(exclude_unset=True)
    active = changes.pop("active", None)
    values = _validate({k: v for k, v in changes.items() if v is not None or k == "framework_label"},
                       lib.ensure_library(db, ctx.org_id))
    before = {"active": row.active, **{k: row.data.get(k) for k in values}}
    row.data = {**row.data, **values}
    if active is not None:
        row.active = active
    audit.record(db, ctx.audit, "checklist.checkpoint_edited", org_id=ctx.org_id, resource_type="checklist_checkpoint",
                 resource_id=row.id, before=before, after={"code": row.code, "active": row.active, **values})
    return lib_out(row)


@router.delete("/orgs/{org_id}/checkpoints/{code}")
def remove_checkpoint(code: str, ctx: OrgContext = Depends(require("checklist.manage")), db: Session = Depends(get_db)):
    """Custom checkpoints are deleted; built-in ones are switched off (they can be switched on again)."""
    row = _lib_row(db, ctx, code)
    if row.source == "system":
        row.active = False
        result = "switched_off"
    else:
        db.delete(row)
        result = "deleted"
    audit.record(db, ctx.audit, "checklist.checkpoint_removed", org_id=ctx.org_id, resource_type="checklist_checkpoint",
                 resource_id=row.id, after={"code": row.code, "result": result})
    return {"code": row.code, "result": result}


@router.post("/orgs/{org_id}/checkpoints/{code}/restore")
def restore_checkpoint(code: str, ctx: OrgContext = Depends(require("checklist.manage")), db: Session = Depends(get_db)):
    """Puts a built-in checkpoint back to the pack's wording and switches it on."""
    row = _lib_row(db, ctx, code)
    if row.source != "system":
        raise HTTPException(409, "only built-in checkpoints can be restored")
    row.data, row.active = dict(checkpoint(PACK, row.code)), True
    audit.record(db, ctx.audit, "checklist.checkpoint_restored", org_id=ctx.org_id,
                 resource_type="checklist_checkpoint", resource_id=row.id, after={"code": row.code})
    return lib_out(row)


# ---------------------------------------------------------------- add / remove items in one review
class ItemAdd(BaseModel):
    code: str = Field(min_length=2, max_length=20)


@router.post("/orgs/{org_id}/compliance-reviews/{rid}/items", status_code=201)
def add_item(rid: uuid.UUID, body: ItemAdd, ctx: OrgContext = Depends(require("checklist.manage")),
             db: Session = Depends(get_db)):
    r = _review(db, ctx, rid)
    if r.status == "completed":
        raise HTTPException(409, "review is signed off; reopen it to make changes")
    row = _lib_row(db, ctx, body.code)
    if row.code in {i.checkpoint_id for i in _items(db, r.id)}:
        raise HTTPException(409, f"{row.code} is already in this review")
    cp = lib.as_checkpoint(row)
    i = ChecklistItem(org_id=ctx.org_id, review_id=r.id, checkpoint_id=row.code, checkpoint=cp)
    db.add(i)
    db.flush()
    audit.record(db, ctx.audit, "checklist.item_added", org_id=ctx.org_id, resource_type="checklist_item",
                 resource_id=i.id, after={"review_id": str(r.id), "checkpoint": row.code})
    return {"id": str(i.id), "checkpoint": cp, "status": i.status}


@router.delete("/orgs/{org_id}/compliance-reviews/{rid}/items/{iid}")
def remove_item(rid: uuid.UUID, iid: uuid.UUID, ctx: OrgContext = Depends(require("checklist.manage")),
                db: Session = Depends(get_db)):
    r, i = _item(db, ctx, rid, iid)
    if r.status == "completed":
        raise HTTPException(409, "review is signed off; reopen it to make changes")
    if i.evidence_ids or i.status in ("compliant", "gap", "not_applicable"):
        raise HTTPException(409, "this item already has evidence or a decision; mark it Not applicable with a note "
                                 "instead, so the record is kept")
    audit.record(db, ctx.audit, "checklist.item_removed", org_id=ctx.org_id, resource_type="checklist_item",
                 resource_id=i.id, before={"checkpoint": i.checkpoint_id, "status": i.status, "notes": i.notes},
                 after={"review_id": str(r.id)})
    db.delete(i)
    return {"removed": i.checkpoint_id}


@router.delete("/orgs/{org_id}/compliance-reviews/{rid}")
def delete_review(rid: uuid.UUID, ctx: OrgContext = Depends(require("checklist.manage")), db: Session = Depends(get_db)):
    """Deletes a review and its items (uploaded evidence files stay in the evidence register). A signed-off review
    must be reopened first, so a finished record is never removed by accident."""
    r = _review(db, ctx, rid)
    if r.status == "completed":
        raise HTTPException(409, "this review is signed off; reopen it first if you really want to delete it")
    items = _items(db, r.id)
    audit.record(db, ctx.audit, "checklist.review_deleted", org_id=ctx.org_id, resource_type="compliance_review",
                 resource_id=r.id, before={"name": r.name, "product": r.product_name, "items": len(items),
                                           "decided": sum(1 for i in items if i.status in ("compliant", "gap", "not_applicable"))})
    for i in items:
        db.delete(i)
    db.flush()
    db.delete(r)
    return {"deleted": str(rid)}
