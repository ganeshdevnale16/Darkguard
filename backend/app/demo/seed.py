"""Builds a pre-filled demo workspace: the fictional DeskNest Retail organization with its store scanned,
findings at every lifecycle stage, remediation work, a team, marketplace seller accounts and a product
compliance checklist. Scans replay the recorded DeskNest pages (app/demo/fixture) through the real detection
pipeline, so every finding, score and piece of evidence is produced by DarkGuard itself.

Everything is labelled as demo data. Marketplace accounts hold sample listings only; nothing is fetched from
Amazon, Flipkart or Meesho.
"""
import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.checklists import applicable, checkpoint
from app.checklists import load_pack as load_checklist_pack
from app.checklists.auto import run as run_checks
from app.checklists.auto import summarize
from app.core import audit
from app.core.db import set_context
from app.core.notify import notify
from app.core.security import hash_password, new_opaque_token
from app.demo import fixture
from app.detection.base import Capture
from app.detection.pipeline import detect, persist
from app.evidence import storage
from app.marketplaces.connectors import Listing
from app.marketplaces.service import check_listings
from app.models import (
    ChecklistItem,
    ComplianceReview,
    DigitalAsset,
    Evidence,
    Finding,
    FindingComment,
    FindingStatusHistory,
    MarketplaceConnection,
    MarketplaceListing,
    Membership,
    Organization,
    PageCapture,
    RemediationApproval,
    RemediationTask,
    ScanJob,
    Subscription,
    User,
)
from app.rulepacks import load_pack

DEMO_NAME = "DeskNest Retail (Demo)"
TEAM = [
    ("Priya Sharma", "compliance_analyst"),
    ("Arjun Mehta", "compliance_manager"),
    ("Neha Iyer", "legal_reviewer"),
    ("Rahul Verma", "remediation_owner"),
]

LISTINGS = {
    "amazon_in": ("Amazon India seller account (demo data)", "official_api", [
        ("B0DESK0001", "DeskNest ErgoLift Aluminium Laptop Stand, Adjustable Height, 10-17 inch", 1499, 2999,
         "Hurry! Only 2 left in stock. Deal ends tonight, order now before it's gone. Anodised aluminium, foldable."),
        ("B0DESK0002", "DeskNest 7-in-1 USB-C Docking Hub with 4K HDMI and 100W PD", 2799, 4499,
         "Seven ports: 4K HDMI, 3 x USB-A, SD, microSD, 100 W power delivery. 1-year warranty."),
    ]),
    "flipkart": ("Flipkart seller account (demo data)", "official_api", [
        ("DNSTAND02", "DeskNest DualView Monitor and Laptop Riser", 2299, 3999,
         "Selling fast! 48 people bought this in the last hour. Offer ends in 00:09:59."),
        ("DNSLEEVE1", "DeskNest ShieldPro 15.6 inch Laptop Sleeve", 899, 1499,
         "Water-resistant neoprene sleeve with accessory pocket."),
    ]),
    "meesho": ("Meesho supplier listings (demo data, manual evidence)", "manual_evidence", [
        ("MSH-77812", "DeskNest Foldable Laptop Stand (Supplier pack)", 749, 1299,
         "Limited stock! Only 3 left. Price going up tomorrow."),
    ]),
}


def _ago(days: float, hours: float = 0) -> datetime:
    return datetime.now(UTC) - timedelta(days=days, hours=hours)


def _replay_scan(db: Session, org_id, asset: DigitalAsset, journeys: list[str], when: datetime, user_id) -> ScanJob:
    pack = load_pack("IN-CCPA-2023")
    scan_type = "checkout" if journeys == ["checkout"] else ("subscription" if "checkout" not in journeys else "website")
    scan = ScanJob(org_id=org_id, asset_id=asset.id, scan_type=scan_type, framework=pack["framework"],
                   framework_version=pack["version"], state="running", progress=5, triggered_by=user_id,
                   config={"journeys": [{"name": j} for j in journeys], "use_ai": False, "device": "desktop",
                           "locale": "en-IN", "demo": True},
                   created_at=when, started_at=when)
    db.add(scan)
    db.flush()
    result = fixture.replay(journeys)
    caps = []
    for c in result.captures:
        shot = storage.store(db, org_id=org_id, scan_id=scan.id, evidence_type="screenshot_full", data=c.screenshot,
                             content_type="image/png", url=c.url, meta={"step": c.label, "journey": c.journey,
                                                                        "device": "desktop", "locale": "en-IN"})
        dom = storage.store(db, org_id=org_id, scan_id=scan.id, evidence_type="dom_snapshot", data=c.dom,
                            content_type="text/html", url=c.url, meta={"step": c.label, "journey": c.journey})
        extracted = storage.store(db, org_id=org_id, scan_id=scan.id, evidence_type="extracted_text",
                                  data=json.dumps(c.data, ensure_ascii=False).encode(), content_type="application/json",
                                  url=c.url, meta={"step": c.label, "journey": c.journey})
        for ev in (shot, dom, extracted):
            ev.captured_at = when
        db.add(PageCapture(org_id=org_id, scan_id=scan.id, step_index=c.index, step_label=c.label, url=c.url,
                           data={**c.data, "journey": c.journey, "action": c.action},
                           screenshot_evidence_id=shot.id, dom_evidence_id=dom.id, created_at=when))
        caps.append(Capture(c.index, c.label, c.journey, c.url, c.data, [str(shot.id), str(dom.id), str(extracted.id)],
                            c.action))
    detections, notes = detect(caps)
    diff = persist(db, scan, detections, use_ai=False)
    db.flush()
    for fid in diff["new"]:
        f = db.get(Finding, uuid.UUID(fid))
        f.created_at = when
        for h in db.scalars(select(FindingStatusHistory).where(FindingStatusHistory.finding_id == f.id)):
            h.created_at = when
    scan.state, scan.progress, scan.finished_at = "completed", 100, when + timedelta(minutes=3)
    scan.pages_captured, scan.findings_count, scan.diff = len(caps), len(detections), diff
    scan.notes = result.notes + notes
    asset.last_scanned_at = scan.finished_at
    return scan


def _move(db, org_id, f: Finding, to: str, actor, when: datetime, reason: str | None = None):
    db.add(FindingStatusHistory(org_id=org_id, finding_id=f.id, from_status=f.status, to_status=to, actor_id=actor,
                                reason=reason, created_at=when))
    f.status = to
    f.updated_at = when


def _verify(db, org_id, f: Finding, analyst, when: datetime):
    if f.status == "requires_legal_review":
        return
    _move(db, org_id, f, "verified", analyst, when, "confirmed against the screenshots and DOM evidence")
    f.verified_by, f.verified_at = analyst, when
    f.verified_fact = f.observation


def seed_demo_workspace(db: Session, user: User, ctx: audit.AuditContext) -> Organization:
    org = Organization(name=DEMO_NAME, legal_name="DeskNest Retail Private Limited (fictional)", org_type="ecommerce",
                       industry="Consumer electronics accessories", country="IN",
                       address="Plot 14, MIDC Bhosari, Pune 411026 (fictional)", primary_contact="Arjun Mehta",
                       compliance_contact="Priya Sharma", email="compliance@desknest.example", plan="enterprise",
                       verification_status="verified", is_demo=True)
    db.add(org)
    db.flush()
    oid = org.id
    set_context(db, oid, user.id)
    db.add(Membership(org_id=oid, user_id=user.id, role_codes=["org_owner"]))
    db.add(Subscription(org_id=oid, plan="enterprise", status="active", provider="demo",
                        current_period_end=datetime.now(UTC) + timedelta(days=30)))

    # --- the team (sample people; they cannot sign in)
    tag = uuid.uuid4().hex[:6]
    team = {}
    for name, role in TEAM:
        u = User(email=f"{name.split()[0].lower()}.{tag}@desknest.example", full_name=name, email_verified=True,
                 password_hash=hash_password(new_opaque_token()), status="active")
        db.add(u)
        db.flush()
        db.add(Membership(org_id=oid, user_id=u.id, role_codes=[role]))
        team[role] = u.id
    analyst, manager, legal, fixer = (team[r] for r in ("compliance_analyst", "compliance_manager", "legal_reviewer",
                                                         "remediation_owner"))

    # --- the DeskNest website, verified
    base = fixture.base_url()
    asset = DigitalAsset(org_id=oid, name="DeskNest web store", asset_type="ecommerce_website",
                         identifier=base.split("//", 1)[1], base_url=base, business_owner="Arjun Mehta",
                         technical_owner="Rahul Verma", primary_market="India", industry="Consumer electronics accessories",
                         brand="DeskNest", business_unit="D2C", scan_frequency="weekly",
                         verification_token=new_opaque_token(16), verification_method="well_known_file",
                         authorization_status="verified", verified_at=_ago(30),
                         authorization_expires_at=datetime.now(UTC) + timedelta(days=335), created_at=_ago(30))
    db.add(asset)
    db.flush()
    # recorded scans spread over a month, so dashboards show a trend
    _replay_scan(db, oid, asset, ["checkout"], _ago(27), analyst)
    _replay_scan(db, oid, asset, ["signup", "cancel"], _ago(13), analyst)
    latest = _replay_scan(db, oid, asset, ["checkout", "signup", "cancel"], _ago(2), analyst)
    db.flush()

    # --- move findings through the workflow
    findings = db.scalars(select(Finding).where(Finding.org_id == oid, Finding.asset_id == asset.id)
                          .order_by(Finding.created_at, Finding.risk_score.desc())).all()
    by_cat: dict[str, list[Finding]] = {}
    for f in findings:
        by_cat.setdefault(f.category_code, []).append(f)

    def first(code, i=0):
        lst = by_cat.get(code, [])
        return lst[i] if len(lst) > i else None

    if f := first("BASKET_SNEAKING"):
        t0 = f.created_at
        _verify(db, oid, f, analyst, t0 + timedelta(hours=5))
        _move(db, oid, f, "assigned", manager, t0 + timedelta(days=1), "assigned to the checkout team")
        f.assigned_to, f.due_date = fixer, t0 + timedelta(days=14)
        _move(db, oid, f, "remediation_in_progress", fixer, t0 + timedelta(days=2))
        task = RemediationTask(org_id=oid, finding_id=f.id, recommended_fix=f.recommended_remediation,
                               department="Checkout engineering", owner_id=fixer, due_date=f.due_date,
                               status="approved", notes="Warranty add-on is now unticked by default (release 4.12).",
                               submitted_by=fixer, submitted_at=t0 + timedelta(days=6), retest_scan_id=latest.id,
                               retest_result="passed", created_at=t0 + timedelta(days=1))
        db.add(task)
        db.flush()
        db.add(RemediationApproval(org_id=oid, task_id=task.id, approver_id=manager, decision="approved",
                                   comment="Retest passed; evidence attached.", created_at=t0 + timedelta(days=8)))
        _move(db, oid, f, "pending_validation", fixer, t0 + timedelta(days=6), "fix deployed")
        _move(db, oid, f, "resolved", manager, t0 + timedelta(days=8), "retest passed")
        f.resolved_at = t0 + timedelta(days=8)
    if f := first("DRIP_PRICING"):
        t0 = f.created_at
        _verify(db, oid, f, analyst, t0 + timedelta(hours=3))
        _move(db, oid, f, "assigned", manager, t0 + timedelta(days=1), "assigned to pricing and checkout")
        f.assigned_to, f.due_date = fixer, datetime.now(UTC) + timedelta(days=5)
        _move(db, oid, f, "remediation_in_progress", fixer, t0 + timedelta(days=3))
        db.add(RemediationTask(org_id=oid, finding_id=f.id, recommended_fix=f.recommended_remediation,
                               department="Pricing and checkout", owner_id=fixer, due_date=f.due_date,
                               status="in_progress", notes="Showing platform and convenience fees on the product page.",
                               created_at=t0 + timedelta(days=1)))
        db.add(FindingComment(org_id=oid, finding_id=f.id, author_id=legal, created_at=t0 + timedelta(days=1, hours=2),
                              body="Fees must be shown in the first price the customer sees, not only at checkout."))
    if f := first("FALSE_URGENCY"):
        _verify(db, oid, f, analyst, f.created_at + timedelta(hours=6))
        _move(db, oid, f, "assigned", manager, f.created_at + timedelta(days=1), "marketing to remove the resetting timer")
        f.assigned_to, f.due_date = fixer, datetime.now(UTC) + timedelta(days=9)
        db.add(FindingComment(org_id=oid, finding_id=f.id, author_id=analyst, created_at=f.created_at + timedelta(hours=7),
                              body="Timer restarts at 09:59 on every reload; see the before/after timer values."))
    if f := first("FALSE_URGENCY", 1):
        _move(db, oid, f, "false_positive", manager, f.created_at + timedelta(days=1),
              "stock count comes from the live inventory feed (verified with the warehouse report)")
    if f := first("CONFIRM_SHAMING"):
        _verify(db, oid, f, analyst, f.created_at + timedelta(hours=4))
        db.add(FindingComment(org_id=oid, finding_id=f.id, author_id=legal, created_at=f.created_at + timedelta(days=1),
                              body="Decline text shames the customer. Replace with a neutral 'No thanks'."))
    if f := first("SUBSCRIPTION_TRAP"):
        if f.status == "requires_legal_review":
            _move(db, oid, f, "verified", legal, f.created_at + timedelta(days=2), "legal review: pattern confirmed")
            f.legal_assessment = ("Free trial needs card details and auto-renew is pre-ticked; cancellation takes four "
                                  "steps against one to sign up. Treat as a likely subscription trap.")
            f.legal_assessed_by, f.verified_by, f.verified_at = legal, legal, f.created_at + timedelta(days=2)

    # --- marketplace seller accounts with sample listings
    for market, (label, method, items) in LISTINGS.items():
        conn = MarketplaceConnection(org_id=oid, marketplace=market, display_name=label, integration_method=method,
                                     settings={"demo": True}, permission_scopes=["listings:read"],
                                     authorization_status="verified", health="ok", last_sync_at=_ago(1),
                                     api_calls=0 if method != "official_api" else 12, created_at=_ago(20))
        db.add(conn)
        db.flush()
        objs = []
        for ext, title, price, mrp, desc in items:
            url = f"{market}://listing/{ext}"
            db.add(MarketplaceListing(org_id=oid, connection_id=conn.id, external_id=ext, title=title, description=desc,
                                      price=price, mrp=mrp, url=url, raw={"demo": True, "brand": "DeskNest"}))
            objs.append(Listing(ext, title, desc, price, mrp, url, "seller", {"demo": True}))
        check_listings(db, conn, objs, use_ai=False)

    # --- product compliance checklist for the laptop stand
    page = fixture.product_page()
    shot = db.scalar(select(Evidence).where(Evidence.org_id == oid, Evidence.scan_id == latest.id,
                                            Evidence.evidence_type == "screenshot_full",
                                            Evidence.url == page["url"]).limit(1))
    pack = load_checklist_pack()
    review = ComplianceReview(org_id=oid, name="ErgoLift laptop stand: launch review", pack="IN-PRODUCT-COMPLIANCE", pack_version=pack["version"],
                              product_name="ErgoLift Aluminium Laptop Stand", brand="DeskNest", sku="DN-ELS-01",
                              product_types=["all", "packaged"], asset_id=asset.id, product_url=page["url"],
                              created_by=manager, last_auto_check_at=_ago(1), created_at=_ago(6))
    db.add(review)
    db.flush()
    text = page["data"].get("text", "")
    links = page["data"].get("links", []) + [c.get("href") or "" for c in page["data"].get("controls", [])]
    open_count = sum(1 for f in findings if f.status not in ("resolved", "false_positive", "rejected", "accepted_risk"))
    manual = {
        "LM-01": ("compliant", "MRP ₹2,999 shown with 'inclusive of all taxes' on the product page."),
        "LM-02": ("compliant", "Net quantity '1 N (one stand)' shown in product information."),
        "CP-02": ("in_review", "Returns page linked; checking refund timelines against the E-Commerce Rules."),
        "CP-03": ("gap", "'Doctor recommended' and 'Guaranteed results for neck pain' have no substantiation. "
                         "Remove the claims or attach evidence."),
        "CP-04": ("gap", "Open dark pattern findings on checkout (drip pricing, false urgency). See Findings."),
        "CP-05": ("compliant", "Manufacturer name and address and country of origin (India) are shown."),
    }
    for c in applicable(review.pack, review.product_types, None):
        item = ChecklistItem(org_id=oid, review_id=review.id, checkpoint_id=c["id"], owner_id=analyst,
                             reviewer_id=manager, due_date=datetime.now(UTC) + timedelta(days=7))
        ids = checkpoint(review.pack, c["id"])["auto_checks"]
        if ids:
            results = run_checks(ids, text, links, {"open_dark_pattern_findings": open_count})
            item.auto_result = {"source": page["url"], "evidence_id": str(shot.id) if shot else None,
                                "checked_at": _ago(1).isoformat(), "checks": results}
            item.auto_summary = summarize(results)
        if c["id"] in manual:
            status, note = manual[c["id"]]
            item.status, item.notes = status, note
            if status == "compliant" and shot:
                item.evidence_ids = [str(shot.id)]
                item.reviewed_at = _ago(1)
        db.add(item)

    # --- notifications for the presenter
    notify(db, oid, permission="finding.view", kind="finding.high", title="New high potential finding: Drip Pricing",
           body="Platform and convenience fees appear only at checkout.", link="/findings",
           dedup_key=f"demo:{oid}:drip", user_ids=[user.id])
    notify(db, oid, permission="finding.view", kind="remediation.approved", title="Remediation approved: Basket Sneaking",
           body="Pre-ticked warranty removed; retest passed.", link="/remediation", dedup_key=f"demo:{oid}:basket",
           user_ids=[user.id])
    audit.record(db, ctx, "demo.workspace_created", org_id=oid, resource_type="organization", resource_id=oid,
                 after={"findings": len(findings)})
    return org
