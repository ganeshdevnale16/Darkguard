"""Runs all available detectors over a scan's captures and turns detections into findings."""
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.prompts import classify_snippets, explain_finding
from app.detection import risk
from app.detection.base import Capture, Detection, DetectorContext
from app.detection.detectors.persuasion import (
    detect_confirm_shaming,
    detect_false_urgency,
)
from app.detection.detectors.pricing import (
    detect_basket_sneaking,
    detect_drip_pricing,
    detect_stated_charges,
)
from app.detection.detectors.subscription import detect_subscription_trap
from app.models import (
    Finding,
    FindingEvidence,
    FindingStatusHistory,
    Organization,
    ScanJob,
)
from app.rulepacks import category as pack_category

DETECTORS = {
    "DRIP_PRICING": detect_drip_pricing,
    "BASKET_SNEAKING": detect_basket_sneaking,
    "FALSE_URGENCY": detect_false_urgency,
    "CONFIRM_SHAMING": detect_confirm_shaming,
    "SUBSCRIPTION_TRAP": detect_subscription_trap,
}
OPEN_STATUSES = ("detected", "pending_review", "verified", "assigned", "remediation_in_progress", "pending_validation",
                 "requires_legal_review", "reopened", "accepted_risk")


EXTRA_DETECTORS = {"DRIP_PRICING": [detect_stated_charges]}


def detect(captures: list[Capture], categories: list[str] | None = None, ai_classify=None,
           rules: list[str] | None = None) -> tuple[list[Detection], list[str]]:
    """Runs the detectors of the chosen categories. `rules` limits them to individual checks (rule IDs)."""
    ctx = DetectorContext(captures=captures, ai_classify=ai_classify,
                          rules={r.split(":")[0] for r in rules} if rules is not None else None)
    out = []
    for code, fn in DETECTORS.items():
        if categories and code not in categories:
            continue
        for f in [fn, *EXTRA_DETECTORS.get(code, [])]:
            out.extend(d for d in f(ctx) if d.rules)
    return out, ctx.notes


def _sentence(t: str) -> str:
    t = t.strip()
    return (t[:1].upper() + t[1:]).rstrip(".") + "." if t else t


def _template_text(det: Detection, cat: dict) -> dict:
    f = det.facts
    if det.category == "DRIP_PRICING" and "late_fees" not in f:
        obs = f.get("observation", "")
    elif det.category == "DRIP_PRICING":
        fees = "; ".join(f"{x['label']} {x['amount']} first shown at '{x['first_seen_step']}'" for x in f["late_fees"])
        obs = f"Price started at {f['starting_price']} and the final total was {f['final_total']}. Charges that appeared late: {fees}."
    elif det.category == "BASKET_SNEAKING" and f.get("addon_label"):
        obs = (f"A paid add-on was already ticked before the shopper did anything: '{f['addon_label']}' "
               f"({f.get('addon_price')}), on '{f['step']}'.")
    elif det.category == "BASKET_SNEAKING":
        obs = (f"'{f.get('new_line_item')}' ({f.get('amount')}) appeared in the cart at '{f['step']}' although the "
               "shopper never added it.")
    elif det.category == "FALSE_URGENCY":
        obs = " ".join(_sentence(o) for o in f["observations"]) + (
            f" Claims seen: {', '.join(repr(c) for c in f['claims'][:4])}." if f.get("claims") else "")
    elif det.category == "CONFIRM_SHAMING":
        obs = (f"The option to say no is worded to make the shopper feel bad: '{f['decline_label']}'"
               + (f" (next to '{f['accept_label']}')." if f.get("accept_label") and f.get("in_popup") else "."))
    elif det.category == "SUBSCRIPTION_TRAP":
        if "signup_clicks" in f:
            obs = (f"Signing up took {f['signup_clicks']} click(s); cancelling took {f['cancel_clicks']}"
                   + ("" if f["cancellation_confirmed"] else " and no cancellation confirmation was reached") + ".")
        elif f.get("observation"):
            obs = _sentence(f["observation"])
        else:
            obs = f"An auto-renewing subscription option was already ticked before the shopper did anything: '{f.get('label')}'."
    else:
        obs = str(f)
    return {
        "observation": obs,
        "reasoning": f"Rules {', '.join(det.rules)} matched with detector confidence {det.confidence:.2f}. "
                     f"This may fall within the '{cat['official_name']}' category of the rule pack; it is a potential "
                     "dark pattern for human review, not a legal determination.",
        "potential_consumer_impact": cat["description"],
        "recommended_remediation": cat["recommended_remediation"],
        "limitations": det.limitations,
    }


def persist(db: Session, scan: ScanJob, detections: list[Detection], use_ai: bool = True) -> dict:
    """Creates or updates findings. Returns counts for the scan diff."""
    org = db.get(Organization, scan.org_id)
    weights = org.risk_weights if org else None
    by_fp: dict[str, list[Detection]] = {}
    for d in detections:
        by_fp.setdefault(d.fingerprint, []).append(d)
    new, recurring, reopened = [], [], []
    seen_fps = set()
    for fp, group in by_fp.items():
        det = max(group, key=lambda d: d.confidence)
        seen_fps.add(fp)
        cat = pack_category(scan.framework, det.category)
        existing = db.scalar(select(Finding).where(Finding.org_id == scan.org_id, Finding.asset_id == scan.asset_id,
                                                   Finding.category_code == det.category, Finding.fingerprint == fp)
                             .order_by(Finding.created_at.desc()).limit(1))
        prior = existing.occurrences if existing else 0
        evidence_ids = sorted({e for d in group for e in d.evidence_ids})
        s, sev, breakdown = risk.score(category=cat, confidence=det.confidence, pages_affected=len({d.url for d in group}),
                                       critical_journey=any(d.critical_journey for d in group), prior_occurrences=prior,
                                       evidence_count=len(evidence_ids), weights=weights)
        if existing and existing.status in OPEN_STATUSES:
            existing.occurrences += 1
            existing.last_seen_scan_id = scan.id
            existing.risk_score, existing.severity, existing.risk_breakdown = s, sev, breakdown
            _link_evidence(db, existing, evidence_ids)
            recurring.append(existing)
            continue
        if existing and existing.status == "resolved":
            # A fixed pattern came back: reopen the original finding rather than creating a duplicate.
            db.add(FindingStatusHistory(org_id=scan.org_id, finding_id=existing.id, from_status="resolved",
                                        to_status="reopened", reason=f"observed again in scan {scan.id}"))
            existing.status, existing.resolved_at = "reopened", None
            existing.occurrences += 1
            existing.last_seen_scan_id = scan.id
            existing.risk_score, existing.severity, existing.risk_breakdown = s, sev, breakdown
            _link_evidence(db, existing, evidence_ids)
            reopened.append(existing)
            continue
        if existing and existing.status in ("false_positive", "rejected"):
            # Reviewer already dismissed this exact pattern; record the sighting without a new finding.
            existing.occurrences += 1
            existing.last_seen_scan_id = scan.id
            continue
        text = _template_text(det, cat)
        run_id = None
        if use_ai:
            ai_text, run_id = explain_finding(db, scan.org_id, {"category": cat["official_name"], "rules": det.rules,
                                                                "facts": det.facts, "limitations": det.limitations},
                                              scan_id=scan.id)
            if ai_text:
                text = ai_text
        status = "requires_legal_review" if (det.legal_review or cat.get("legal_review_required")) else "pending_review"
        f = Finding(
            org_id=scan.org_id, asset_id=scan.asset_id, scan_id=scan.id, url=det.url, framework=scan.framework,
            framework_version=scan.framework_version, category_code=det.category, category_name=cat["official_name"],
            regulatory_reference={"framework": scan.framework, "version": scan.framework_version,
                                  "category_code": cat["code"], "guideline_reference": cat["guideline_reference"],
                                  "verified": cat.get("annexure_item_verified", False)},
            fingerprint=fp, detection_method=det.rules, signals={**det.signals, "facts": det.facts},
            confidence=round(det.confidence, 2), severity=sev, risk_score=s, risk_breakdown=breakdown,
            requires_human_review=True, legal_review_required=status == "requires_legal_review", status=status,
            occurrences=prior + 1, last_seen_scan_id=scan.id, ai_explanation_run_id=run_id,
            controlled_by=scan.config.get("controlled_by"), marketplace=scan.config.get("marketplace"), **text)
        db.add(f)
        db.flush()
        db.add(FindingStatusHistory(org_id=scan.org_id, finding_id=f.id, from_status=None, to_status=status,
                                    reason="created by scan"))
        _link_evidence(db, f, evidence_ids)
        new.append(f)
    resolved = []
    if scan.scan_type not in ("retest",):
        # Findings on this asset that were open but not seen in a comparable full scan are "not observed".
        prev_open = db.scalars(select(Finding).where(Finding.org_id == scan.org_id, Finding.asset_id == scan.asset_id,
                                                     Finding.status.in_(OPEN_STATUSES))).all()
        resolved = [f for f in prev_open if f.fingerprint not in seen_fps and f.last_seen_scan_id != scan.id]
        scope = scan.config.get("scope_urls")
        if scope:  # partial scans (selected SKUs) only speak for the pages they covered
            resolved = [f for f in resolved if f.url in scope]
    return {"new": [str(f.id) for f in new], "recurring": [str(f.id) for f in recurring],
            "reappeared": [str(f.id) for f in reopened], "not_observed": [str(f.id) for f in resolved],
            "generated_at": datetime.now(UTC).isoformat()}


def _link_evidence(db: Session, f: Finding, evidence_ids: list[str]):
    have = set(str(x) for x in db.scalars(select(FindingEvidence.evidence_id).where(FindingEvidence.finding_id == f.id)))
    for eid in evidence_ids:
        if eid not in have:
            db.add(FindingEvidence(finding_id=f.id, evidence_id=eid, org_id=f.org_id))


def ai_classifier(db: Session, org_id, scan_id):
    def _classify(category: str, snippets: dict[str, str]):
        return classify_snippets(db, org_id, category, snippets, scan_id=scan_id)
    return _classify
