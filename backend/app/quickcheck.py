"""Quick Check: open one public product page (any store), compare it with the product details the user entered,
and look for dark patterns. Every result carries proof: a hashed screenshot and the exact text quoted from the page.

Safeguards for stores the organization does not own: the user attests they may inspect the page; only that one
URL is opened (no clicks, logins or form filling); robots.txt is respected; CAPTCHA / bot walls stop the check;
the SSRF guard applies. Use a verified asset and full journeys for checkout / subscription flows.
"""
import json
import re
import urllib.robotparser
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.prompts import INJECTION_RULES
from app.ai.service import run_json
from app.checklists.auto import run as run_label_checks
from app.core.config import get_settings
from app.detection.pipeline import detect, persist
from app.evidence import storage
from app.models import DigitalAsset, ScanJob
from app.rulepacks import load_pack
from app.scanner.browser import JourneyRunner
from app.scanner.ssrf import check_url, normalise_host

FIELDS = {
    "name": "Product name", "brand": "Brand", "mrp": "MRP", "selling_price": "Selling price",
    "net_quantity": "Net quantity", "manufacturer": "Manufacturer / packer / importer",
    "country_of_origin": "Country of origin", "fssai_licence": "FSSAI licence number", "seller": "Seller name",
}
LABEL_CHECKS = ["mrp_shown", "incl_taxes", "net_quantity_shown", "manufacturer_details", "country_of_origin",
                "return_policy", "claim_language"]
AMOUNT_RE = re.compile(r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d{1,2})?)", re.I)
MRP_RE = re.compile(r"\bm\.?r\.?p\.?\b[^₹\d]{0,25}(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d{1,2})?)", re.I)
ORIGIN_RE = re.compile(r"country of origin\s*[:\-]?\s*([a-z]+(?:\s+[a-z]+)?)", re.I)
TWO_WORD_PREFIX = {"united", "south", "north", "sri", "hong", "new", "saudi", "czech", "costa", "el", "puerto"}
NETQ_RE = re.compile(r"net\s*(?:qty|quantity|wt|weight|content)\.?\s*[:\-]?\s*([^\n|;]{1,30})", re.I)
UNIT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*([a-z]+)", re.I)


class QuickCheckRefused(Exception):
    pass


# ---------------------------------------------------------------- helpers
def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _num(s) -> float | None:
    try:
        return float(str(s).replace(",", "").replace("₹", "").strip())
    except ValueError:
        return None


def _quote(text: str, start: int, end: int, pad: int = 70) -> str:
    a, b = max(0, start - pad), min(len(text), end + pad)
    return ("…" if a else "") + text[a:b].strip() + ("…" if b < len(text) else "")


def _find(text: str, needle: str) -> tuple[int, int] | None:
    m = re.search(re.escape(needle), text, re.I)
    return (m.start(), m.end()) if m else None


def _amount(field: str, expected: str, text: str) -> dict:
    want = _num(expected)
    if want is None:
        return {"result": "not_checked", "note": "enter a number, e.g. 2999"}
    if field == "mrp":
        for m in MRP_RE.finditer(text):
            got = _num(m.group(1))
            if got is not None and abs(got - want) > 0.5:
                return {"result": "mismatch", "found": f"₹{got:,.0f}", "quote": _quote(text, m.start(), m.end()),
                        "note": f"page shows MRP ₹{got:,.0f}, you entered ₹{want:,.0f}"}
            if got is not None:
                return {"result": "match", "found": f"₹{got:,.0f}", "quote": _quote(text, m.start(), m.end())}
    for m in AMOUNT_RE.finditer(text):
        got = _num(m.group(1))
        if got is not None and abs(got - want) <= 0.5:
            return {"result": "match", "found": f"₹{got:,.0f}", "quote": _quote(text, m.start(), m.end())}
    seen = sorted({f"₹{_num(m.group(1)):,.0f}" for m in AMOUNT_RE.finditer(text) if _num(m.group(1))})[:8]
    return {"result": "not_found", "note": "amount not on the page" + (f"; prices seen: {', '.join(seen)}" if seen else "")}


def _quantity(expected: str, text: str) -> dict:
    m = UNIT_RE.search(expected)
    if m:
        num, unit = m.group(1), m.group(2).lower()
        pat = re.compile(rf"\b{re.escape(num)}\s*{re.escape(unit)}\b", re.I)
        if hit := pat.search(text):
            return {"result": "match", "found": hit.group(0), "quote": _quote(text, hit.start(), hit.end())}
    if hit := NETQ_RE.search(text):
        return {"result": "mismatch", "found": _norm(hit.group(1)), "quote": _quote(text, hit.start(), hit.end()),
                "note": "the page states a different net quantity"}
    return _text(expected, text)


def _text(expected: str, text: str, field: str = "") -> dict:
    exp = _norm(expected)
    if pos := _find(text, exp):
        return {"result": "match", "found": text[pos[0]:pos[1]], "quote": _quote(text, *pos)}
    if field == "country_of_origin" and (m := ORIGIN_RE.search(text)):
        words = m.group(1).split()
        country = " ".join(words if words[0].lower() in TWO_WORD_PREFIX else words[:1])
        return {"result": "mismatch", "found": country, "quote": _quote(text, m.start(), m.end()),
                "note": "the page names a different country of origin"}
    words = [w for w in re.findall(r"[a-z0-9]+", exp.lower()) if len(w) >= 3]
    hits = [w for w in words if re.search(rf"\b{re.escape(w)}\b", text, re.I)]
    if words and len(hits) / len(words) >= 0.6:
        m = re.search(rf"\b{re.escape(hits[0])}\b", text, re.I)
        return {"result": "partial", "found": f"{len(hits)} of {len(words)} words", "quote": _quote(text, m.start(), m.end()),
                "note": "wording differs from what you entered"}
    return {"result": "not_found", "note": "not shown on the page"}


def compare(product: dict, text: str) -> list[dict]:
    rows = []
    for key, label in FIELDS.items():
        val = (product.get(key) or "").strip()
        if not val:
            continue
        if key in ("mrp", "selling_price"):
            r = _amount(key, val, text)
        elif key == "net_quantity":
            r = _quantity(val, text)
        elif key == "fssai_licence":
            digits = re.sub(r"\D", "", val)
            pos = _find(text, digits) if digits else None
            r = ({"result": "match", "found": digits, "quote": _quote(text, *pos)} if pos
                 else {"result": "not_found", "note": "licence number not shown on the page"})
        else:
            r = _text(val, text, key)
        rows.append({"field": key, "label": label, "expected": val, **r})
    return rows


def _robots_allows(url: str) -> tuple[bool, str]:
    parts = urlsplit(url)
    robots = f"{parts.scheme}://{parts.netloc}/robots.txt"
    try:
        r = httpx.get(robots, timeout=8, follow_redirects=True)
    except httpx.HTTPError:
        return True, "robots.txt not reachable; treated as allowed"
    if r.status_code >= 400:
        return True, f"no robots.txt ({r.status_code})"
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(r.text.splitlines())
    ok = rp.can_fetch("DarkGuardBot", url)
    return ok, "allowed by robots.txt" if ok else "disallowed by the site's robots.txt"


AI_SCHEMA = {
    "type": "object",
    "properties": {
        "fields": {"type": "array", "items": {"type": "object", "properties": {
            "field": {"type": "string"}, "verdict": {"type": "string", "enum": ["match", "mismatch", "not_found"]},
            "page_quote": {"type": "string"}, "note": {"type": "string"}},
            "required": ["field", "verdict", "page_quote", "note"], "additionalProperties": False}},
        "summary": {"type": "string"},
    },
    "required": ["fields", "summary"], "additionalProperties": False,
}


def ai_compare(db: Session, org_id, scan_id, product: dict, text: str) -> dict | None:
    expected = {FIELDS[k]: v for k, v in product.items() if k in FIELDS and (v or "").strip()}
    if not expected:
        return None
    system = ("You compare product details a compliance team expects with the text of a product web page. "
              + INJECTION_RULES + " For each expected field decide: match, mismatch (the page states a different "
              "value) or not_found. page_quote MUST be copied exactly from the page text (max 200 characters) and prove "
              "your verdict; use an empty string for not_found. Do not give legal conclusions. Summary: 1-3 sentences.")
    user = json.dumps({"expected": expected, "page_text": text[:15000]}, ensure_ascii=False)
    out, run_id = run_json(db, org_id, purpose="classification", prompt_id="quick_check_compare", prompt_version="1",
                           system=system, user=user, schema=AI_SCHEMA, scan_id=scan_id)
    if not out:
        return None
    flat = _norm(text).lower()
    for f in out["fields"]:
        q = _norm(f["page_quote"]).lower()
        # Proof rule: a quote counts only if it really is on the captured page.
        f["quote_verified"] = bool(q) and q in flat
        if f["verdict"] != "not_found" and not f["quote_verified"]:
            f["note"] = (f["note"] + " [quote not found on the page; verdict not proven]").strip()
    return {"run_id": str(run_id) if run_id else None, **out}


def _asset_for(db: Session, org_id, url: str, user_id) -> DigitalAsset:
    host = normalise_host(url)
    own = db.scalar(select(DigitalAsset).where(DigitalAsset.org_id == org_id, DigitalAsset.identifier == host,
                                               DigitalAsset.deleted_at.is_(None))
                    .order_by(DigitalAsset.authorization_status != "verified").limit(1))
    if own:
        return own
    a = DigitalAsset(org_id=org_id, name=f"{host} (public page checks)", asset_type="third_party_public",
                     identifier=host, base_url=f"{urlsplit(url).scheme}://{urlsplit(url).netloc}",
                     verification_token="public-page-check", authorization_status="public_inspection",
                     verification_method="user_attestation", status="active")
    db.add(a)
    db.flush()
    return a


def run_quick_check(db: Session, org_id, user_id, url: str, product: dict, use_ai: bool = True) -> ScanJob:
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        raise QuickCheckRefused("enter a full link starting with https://")
    host = normalise_host(url)
    check_url(url, [host])
    asset = _asset_for(db, org_id, url, user_id)
    if asset.authorization_status == "verified":
        why = "your verified asset (ownership proven)"
    elif get_settings().allow_private_targets:
        why = "robots.txt check skipped (local testing)"
    else:
        ok, why = _robots_allows(url)
        if not ok:
            raise QuickCheckRefused(f"{why}. Ask the store owner for access, use the marketplace's official seller API, "
                                    "or upload screenshots as evidence.")
    pack = load_pack("IN-CCPA-2023")
    scan = ScanJob(org_id=org_id, asset_id=asset.id, scan_type="public_page", framework=pack["framework"],
                   framework_version=pack["version"], state="running", started_at=datetime.now(UTC), progress=10,
                   triggered_by=user_id, config={"source": "quick_check", "url": url, "product": product,
                                                  "use_ai": use_ai, "attested_by": str(user_id)})
    db.add(scan)
    db.flush()
    db.commit()  # the scan row exists even if the browser fails below

    from app.scanner.browser import ManualIntervention
    from app.scanner.ssrf import BlockedTarget
    from app.workers.scan_runner import store_captures

    notes = [why]
    try:
        result = JourneyRunner([host], max_seconds=90).run(
            [{"name": "quick_check", "steps": [{"action": "goto", "url": url, "label": "Product page"}]}])
    except (ManualIntervention, BlockedTarget) as e:
        scan.state, scan.failure_code, scan.failure_reason = "needs_manual_intervention", "blocked", str(e)[:500]
        scan.finished_at, scan.notes = datetime.now(UTC), notes + [str(e)]
        return scan
    if not result.captures:
        scan.state, scan.failure_code = "failed", "page_not_loaded"
        scan.failure_reason = "; ".join(result.notes)[:500] or "the page could not be loaded"
        scan.finished_at, scan.notes = datetime.now(UTC), notes + result.notes
        return scan
    caps = store_captures(db, org_id, scan.id, result.captures)
    cap = result.captures[0]
    text = cap.data.get("text", "")
    links = cap.data.get("links", []) + [c.get("href") or "" for c in cap.data.get("controls", [])]
    detections, dnotes = detect(caps)
    diff = persist(db, scan, detections, use_ai=use_ai)
    report = {
        "url": cap.url, "title": cap.data.get("title"), "screenshot_evidence_id": caps[0].evidence_ids[0],
        "dom_evidence_id": caps[0].evidence_ids[1], "fields": compare(product, text),
        "label_checks": run_label_checks(LABEL_CHECKS, text, links, {}),
        "ai": ai_compare(db, org_id, scan.id, product, text) if use_ai else None,
        "checked_at": datetime.now(UTC).isoformat(),
    }
    ev = storage.store(db, org_id=org_id, scan_id=scan.id, evidence_type="extracted_text", source="scanner",
                       data=json.dumps(report, ensure_ascii=False, default=str).encode(), content_type="application/json",
                       url=cap.url, meta={"kind": "quick_check_report"}, captured_by=user_id)
    report["report_evidence_id"] = str(ev.id)
    scan.config = {**scan.config, "report": report}
    scan.state, scan.progress, scan.finished_at = "completed", 100, datetime.now(UTC)
    scan.pages_captured, scan.findings_count, scan.diff = len(caps), len(detections), diff
    scan.notes = notes + result.notes + [n for n in dnotes if "drip pricing" not in n]
    asset.last_scanned_at = scan.finished_at
    return scan
