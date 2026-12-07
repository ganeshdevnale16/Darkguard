"""Quick Check: open one public product page (any store), compare it with the product details the user entered,
and look for dark patterns. Every result carries proof: a hashed screenshot and the exact text quoted from the page.

Safeguards for stores the organization does not own: the user attests they may inspect the page; only that one
URL is opened (no clicks, logins or form filling); robots.txt is respected; CAPTCHA / bot walls stop the check;
the SSRF guard applies. Use a verified asset and full journeys for checkout / subscription flows.
"""
import json
import re
import time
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
from app.models import DigitalAsset, Organization, ScanJob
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
AMOUNT_RE = re.compile(r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d{1,2})?)", re.IGNORECASE)
MRP_RE = re.compile(r"\bm\.?r\.?p\.?\b(?:[^₹\d\n]{0,25}(?:₹|rs\.?|inr)\s*|[ \t]*[:\-][ \t]*)([\d,]*\d(?:\.\d{1,2})?)",
                    re.IGNORECASE)
# "₹2999 MRP" (amount first, same line), used only when no "MRP ₹2999" is on the page.
MRP_AFTER_RE = re.compile(r"(?:₹|rs\.?|inr)[ \t]*([\d,]*\d(?:\.\d{1,2})?)[ \t]*\(?[ \t]*m\.?r\.?p\b", re.IGNORECASE)


def _mrp_matches(text: str) -> list:
    return list(MRP_RE.finditer(text)) or list(MRP_AFTER_RE.finditer(text))


def _mrp_val(m) -> str:
    return m.group(1)
ORIGIN_RE = re.compile(r"country of origin\s*[:\-]?\s*([a-z]+(?:\s+[a-z]+)?)", re.IGNORECASE)
TWO_WORD_PREFIX = {"united", "south", "north", "sri", "hong", "new", "saudi", "czech", "costa", "el", "puerto"}
NETQ_RE = re.compile(r"net\s*(?:qty|quantity|wt|weight|content)\.?\s*[:\-]?\s*([^\n|;]{1,30})", re.IGNORECASE)
UNIT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*([a-z]+)", re.IGNORECASE)


FEE_RE = re.compile(r"\+\s*(?:₹|rs\.?|inr)\s*[\d,]+(?:\.\d+)?\s*[^.\n₹]{0,40}?\bfees?\b|"
                    r"\b(?:platform|convenience|handling|packaging|protect\w*|promise|service|small cart)\s+fees?\b|"
                    r"(?:₹|rs\.?|inr)\s*[\d,]+\s+(?:extra|additional)\s+charges?\b|"
                    r"\b(?:a|extra|additional|delivery|shipping|cod|handling)\s+charges?\s+of\s+(?:₹|rs\.?|inr)\s*[\d,]+", re.IGNORECASE)
COUNTDOWN_RE = re.compile(r"\b(?:ends?|starts?|expires?|left|closes?)\s+in\s*:?\s*\d{1,3}\s*(?:h|hrs?|hours?|m|mins?|minutes?|d|days?)\b"
                          r"|\b(?:ends?|starts?|expires?|closes?)\s+in\s*:?\s*\d{1,2}:\d{2}(?::\d{2})?"
                          r"|\b\d{1,2}\s*(?:hrs?|h)\s*[:\s]\s*\d{1,2}\s*(?:mins?|m)\s*[:\s]\s*\d{1,2}\s*(?:secs?|s)\b", re.IGNORECASE)


def review_signals(text: str) -> dict:
    """Wording a reviewer should look at on a single page (not findings by themselves)."""
    out = {}
    fees = sorted({_norm(m.group(0))[:80] for m in FEE_RE.finditer(text)})[:5]
    out["extra_fees"] = {"label": "Extra fees shown apart from the price (possible drip pricing; confirm at checkout)",
                         "result": "review" if fees else "none_seen", "matches": fees,
                         "detail": "" if fees else "no separate fee wording on the page"}
    timers = sorted({_norm(m.group(0))[:80] for m in COUNTDOWN_RE.finditer(text)})[:5]
    out["countdown"] = {"label": "Countdown or sale timer (possible false urgency; check whether it resets)",
                        "result": "review" if timers else "none_seen", "matches": timers,
                        "detail": "" if timers else "no countdown wording on the page"}
    return out


BUSY_RETRIES, BUSY_WAIT_S = 2, 10


class QuickCheckRefused(Exception):
    pass


# ---------------------------------------------------------------- helpers
def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\u200e\u200f\u200b\ufeff]", "", s or "")).strip()


def _num(s) -> float | None:
    try:
        return float(str(s).replace(",", "").replace("₹", "").strip())
    except ValueError:
        return None


def _quote(text: str, start: int, end: int, pad: int = 70) -> str:
    a, b = max(0, start - pad), min(len(text), end + pad)
    return ("…" if a else "") + text[a:b].strip() + ("…" if b < len(text) else "")


def _find(text: str, needle: str) -> tuple[int, int] | None:
    m = re.search(re.escape(needle), text, re.IGNORECASE)
    return (m.start(), m.end()) if m else None


def _amount(field: str, expected: str, text: str) -> dict:
    want = _num(expected)
    if want is None:
        return {"result": "not_checked", "note": "enter a number, e.g. 2999"}
    if field == "mrp":
        for m in _mrp_matches(text):
            got = _num(_mrp_val(m))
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
        pat = re.compile(rf"\b{re.escape(num)}\s*{re.escape(unit)}\b", re.IGNORECASE)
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
    hits = [w for w in words if re.search(rf"\b{re.escape(w)}\b", text, re.IGNORECASE)]
    if words and len(hits) / len(words) >= 0.6:
        m = re.search(rf"\b{re.escape(hits[0])}\b", text, re.IGNORECASE)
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


# ---------------------------------------------------------------- auto-extract
INVISIBLE = re.compile(r"[\u200e\u200f\u200b\u00a0\ufeff]")
STOP = (r"(?=\s+(?:and\s+|&\s+)?(?:country of origin|manufacturer|manufactured by|marketed by|packed by|imported by|packer|"
        r"importer|customer care|consumer care|best before|use by|item (?:weight|model)|net (?:qty|quantity)|asin|"
        r"generic name|best sellers|customer reviews|date first|included components|item part|brand|model|"
        r"sold by|ships from|fulfilled by|mrp|m\.r\.p|price|colour|color|material|special feature|"
        r"\d+ days|returns?|visit the)\b|[|;\n]|$)")
RULES = {
    "manufacturer": re.compile(r"\b(?:manufacturer|manufactured by|marketed by|packer|importer)\s*[:\-]?\s*:?\s*(.{3,140}?)" + STOP, re.IGNORECASE),
    "brand": re.compile(r"\bbrand\s*[:\-]?\s*:?\s*([A-Za-z0-9&'.\- ]{2,40}?)" + STOP, re.IGNORECASE),
    "seller": re.compile(r"\bsold by\s*[:\-]?\s*([A-Za-z0-9&'.,\- ]{2,60}?)" + STOP, re.IGNORECASE),
    "net_quantity": re.compile(r"\bnet\s*(?:qty|quantity|wt|weight|content)\.?\s*[:\-]?\s*:?\s*(.{1,30}?)" + STOP, re.IGNORECASE),
    "fssai_licence": re.compile(r"fssai[^0-9]{0,40}(\d{14})", re.IGNORECASE),
}
NET_QTY_UNIT_RE = re.compile(
    r"\bnet\s*(?:qty|quantity|wt|weight|content)\.?\s*[:\-]?\s*:?\s*"
    r"(\d+(?:[.,]\d+)?\s*(?:n|nos?|no\.|pcs?|pieces?|units?|u|count|pairs?|sets?|g|gm|gms|grams?|kg|mg|ml|l|ltrs?|litres?|"
    r"liters?|cm|m|mm)\b\.?(?:\s*\([^)]{1,30}\))?)", re.IGNORECASE)
MANDATORY = {"mrp", "net_quantity", "manufacturer", "country_of_origin"}


def _clean_title(title: str | None) -> str | None:
    if not title:
        return None
    t = re.sub(r"^(amazon\.[a-z.]+|flipkart\.com|buy)\s*[:|\-]\s*", "", title.strip(), flags=re.IGNORECASE)
    t = re.split(r"\s+[:|]\s+|\s+-\s+(?:buy|shop|online)", t, flags=re.IGNORECASE)[0]
    return t.strip()[:200] or None


def extract_rules(text: str, title: str | None = None) -> dict:
    text = INVISIBLE.sub(" ", text)
    out = {}

    def put(field, value, start, end):
        value = _norm(value).strip(" :-,.")
        if value:
            out[field] = {"value": value[:200], "quote": _quote(text, start, end, 50), "source": "rules"}

    if (name := _clean_title(title)) and (pos := _find(text, name[:60])):
        put("name", name, *pos)
    elif name:
        out["name"] = {"value": name, "quote": f"page title: {title}", "source": "rules"}
    if m := next(iter(_mrp_matches(text)), None):
        put("mrp", f"{_num(_mrp_val(m)):,.0f}", m.start(), m.end())
    mrp_val = _num(out["mrp"]["value"]) if "mrp" in out else None
    for m in AMOUNT_RE.finditer(text):
        v = _num(m.group(1))
        if v and (mrp_val is None or abs(v - mrp_val) > 0.5):
            put("selling_price", f"{v:,.0f}", m.start(), m.end())
            break
    if m := ORIGIN_RE.search(text):
        words = m.group(1).split()
        put("country_of_origin", " ".join(words if words[0].lower() in TWO_WORD_PREFIX else words[:1]), m.start(), m.end())
    if "brand" not in out and (m := re.search(r"visit the ([A-Za-z0-9&' .-]{2,40}?) store", text, re.IGNORECASE)):
        put("brand", m.group(1), m.start(), m.end())
    for field, rx in RULES.items():
        if field not in out and (m := rx.search(text)):
            put(field, m.group(1), m.start(), m.end())
    if "net_quantity" not in out and (m := NET_QTY_UNIT_RE.search(text)):  # label + "1 N (one piece)" style value
        put("net_quantity", m.group(1), m.start(), m.end())
    return out


EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {k: {"type": "object", "properties": {"value": {"type": "string"}, "page_quote": {"type": "string"}},
                       "required": ["value", "page_quote"], "additionalProperties": False} for k in FIELDS},
    "required": list(FIELDS), "additionalProperties": False,
}


def extract_details(db: Session, org_id, text: str, title: str | None = None, use_ai: bool = True,
                    scan_id=None) -> dict:
    """Product details found on the page: AI (when configured; each value must be backed by a quote that is really
    on the page) with rule-based extraction as fallback."""
    found = extract_rules(text, title)
    if not use_ai:
        return found
    system = ("Extract product details from the text of a product web page. " + INJECTION_RULES + " For each field "
              "give the value exactly as the page states it and page_quote: a short passage (max 200 characters) "
              "copied exactly from the page text that shows it. If the page does not state a field, use empty "
              "strings. Amounts: digits only, no currency sign. mrp is the maximum retail price; selling_price is the "
              "price the customer pays now.")
    user = json.dumps({"fields": FIELDS, "page_title": title, "page_text": text[:15000]}, ensure_ascii=False)
    out, _ = run_json(db, org_id, purpose="classification", prompt_id="quick_check_extract", prompt_version="1",
                      system=system, user=user, schema=EXTRACT_SCHEMA, scan_id=scan_id)
    if not out:
        return found
    flat = _norm(INVISIBLE.sub(" ", text)).lower()
    for k, v in out.items():
        val, q = _norm(v.get("value", "")), _norm(v.get("page_quote", ""))
        if val and q and q.lower() in flat:  # proof rule: only quotes that are really on the page count
            found[k] = {"value": val[:200], "quote": q, "source": "ai"}
    return found


def extracted_rows(found: dict) -> list[dict]:
    rows = []
    for k, label in FIELDS.items():
        if k in found:
            rows.append({"field": k, "label": label, **found[k], "status": "found"})
        elif k in MANDATORY:
            rows.append({"field": k, "label": label, "value": None, "quote": None, "source": None,
                         "status": "missing", "note": "required declaration not found on the page"})
    return rows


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


MARKETPLACE_HOSTS = ("amazon.", "flipkart.com", "meesho.com", "myntra.com", "nykaa.com", "ajio.com", "jiomart.com")
TRACKING = re.compile(r"^(utm_|gclid|gad_|gbraid|wbraid|fbclid|hv|mcid|tag$|linkcode|ref_?$|psc$|th$|smid$|pd_rd)", re.IGNORECASE)
PASTE_HINT = ("Use the DarkGuard browser extension on that page, or 'I'll paste the page' in Quick Check: open the "
              "page in your own browser, copy its text and add a screenshot.")


def clean_url(url: str) -> str:
    """Drops ad/tracking parameters; Amazon links become the canonical /dp/<ASIN> address."""
    parts = urlsplit(url.strip())
    m = re.search(r"/(?:dp|gp/product)/([A-Z0-9]{10})", parts.path)
    if m and "amazon." in parts.netloc:
        return f"{parts.scheme}://{parts.netloc}/dp/{m.group(1)}"
    query = "&".join(q for q in parts.query.split("&") if q and not TRACKING.match(q.split("=")[0]))
    return parts._replace(query=query, fragment="").geturl()


def is_marketplace(url: str) -> bool:
    host = normalise_host(url)
    return any(h in host for h in MARKETPLACE_HOSTS)


def _new_scan(db, org_id, asset, user_id, url, product, use_ai, source) -> ScanJob:
    pack = load_pack("IN-CCPA-2023")
    scan = ScanJob(org_id=org_id, asset_id=asset.id, scan_type="public_page", framework=pack["framework"],
                   framework_version=pack["version"], state="running", started_at=datetime.now(UTC), progress=10,
                   triggered_by=user_id, config={"source": "quick_check", "mode": source, "url": url, "product": product,
                                                  "use_ai": use_ai, "attested_by": str(user_id)})
    db.add(scan)
    db.flush()
    return scan


def _finish(db, scan: ScanJob, asset, caps, *, text: str, links: list[str], title: str | None, url: str,
            screenshot_id: str | None, dom_id: str | None, product: dict, use_ai: bool, user_id, notes: list[str],
            source: str) -> ScanJob:
    detections, dnotes = detect(caps)
    diff = persist(db, scan, detections, use_ai=use_ai)
    found = extract_details(db, scan.org_id, text, title, use_ai, scan.id)
    report = {
        "url": url, "title": title, "source": source, "screenshot_evidence_id": screenshot_id,
        "dom_evidence_id": dom_id, "fields": compare(product, text), "extracted": extracted_rows(found),
        "label_checks": {**run_label_checks(LABEL_CHECKS, text, links, {}), **review_signals(text)},
        "ai": ai_compare(db, scan.org_id, scan.id, product, text) if use_ai else None,
        "checked_at": datetime.now(UTC).isoformat(),
    }
    ev = storage.store(db, org_id=scan.org_id, scan_id=scan.id, evidence_type="extracted_text",
                       source="scanner" if source == "browser" else "manual_upload",
                       data=json.dumps(report, ensure_ascii=False, default=str).encode(), content_type="application/json",
                       url=url, meta={"kind": "quick_check_report"}, captured_by=user_id)
    report["report_evidence_id"] = str(ev.id)
    scan.config = {**scan.config, "report": report}
    scan.state, scan.progress, scan.finished_at = "completed", 100, datetime.now(UTC)
    scan.pages_captured, scan.findings_count, scan.diff = len(caps), len(detections), diff
    scan.notes = notes + [n for n in dnotes if "drip pricing" not in n]
    asset.last_scanned_at = scan.finished_at
    return scan


def run_quick_check(db: Session, org_id, user_id, url: str, product: dict, use_ai: bool = True) -> ScanJob:
    url = url.strip()
    if not re.match(r"^https?://", url, re.IGNORECASE):
        raise QuickCheckRefused("enter a full link starting with https://")
    url = clean_url(url)
    if (org := db.get(Organization, org_id)) is not None and org.is_demo:
        return run_demo_check(db, org_id, user_id, url, product, use_ai)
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
            raise QuickCheckRefused(f"{why}, so DarkGuard will not open it automatically. {PASTE_HINT}")
    scan = _new_scan(db, org_id, asset, user_id, url, product, use_ai, "browser")
    db.commit()  # the scan row exists even if the browser fails below
    notes = [why]
    try:
        return _browse_and_finish(db, scan, asset, url, host, product, use_ai, notes)
    except Exception as e:  # never leave a check stuck on "running"
        db.rollback()
        scan = db.get(ScanJob, scan.id)
        scan.state, scan.failure_code = "failed", "internal_error"
        scan.failure_reason = f"The check stopped with an error ({type(e).__name__}). Try again, or: {PASTE_HINT}"
        scan.finished_at = datetime.now(UTC)
        return scan


def _browse_and_finish(db, scan, asset, url, host, product, use_ai, notes):
    from app.scanner.browser import ManualIntervention
    from app.scanner.ssrf import BlockedTarget
    from app.workers.scan_runner import store_captures

    try:
        for attempt in range(BUSY_RETRIES + 1):
            try:
                result = JourneyRunner([host], max_seconds=120, nav_timeout_ms=45000).run(
                    [{"name": "quick_check", "steps": [{"action": "goto", "url": url, "label": "Product page"}]}])
                break
            except ManualIntervention as e:
                # A "busy, retry in a few seconds" page: wait as the site asks and try again (a couple of times only).
                if "busy/waiting page" not in str(e) or attempt == BUSY_RETRIES:
                    raise
                notes.append(f"site busy, waited {BUSY_WAIT_S}s and retried")
                time.sleep(BUSY_WAIT_S)
    except (ManualIntervention, BlockedTarget) as e:
        scan.state, scan.failure_code = "needs_manual_intervention", "blocked"
        scan.failure_reason = f"{str(e)[:400]}. {PASTE_HINT}"
        scan.finished_at, scan.notes = datetime.now(UTC), notes + [str(e)]
        return scan
    if not result.captures:
        scan.state, scan.failure_code = "failed", "page_not_loaded"
        timed_out = any("Timeout" in n for n in result.notes)
        if is_marketplace(url):
            scan.failure_reason = (f"{host} did not let an automated browser load the page"
                                   f"{' (no response within 45 seconds)' if timed_out else ''}. This is normal for "
                                   f"marketplaces, and DarkGuard does not get around it. {PASTE_HINT}")
        elif timed_out:
            scan.failure_reason = ("The page did not load within 45 seconds (slow site, or it blocks automated "
                                   f"browsers). Try again once, or: {PASTE_HINT}")
        else:
            scan.failure_reason = ("; ".join(result.notes)[:400] or "the page could not be loaded") + ". " + PASTE_HINT
        scan.finished_at, scan.notes = datetime.now(UTC), notes + result.notes
        return scan
    caps = store_captures(db, scan.org_id, scan.id, result.captures)
    cap = result.captures[0]
    page_text = _norm(cap.data.get("text", ""))
    if len(page_text) < 300 and not AMOUNT_RE.search(page_text):
        # Very little text and no price: a waiting, block or error page, not the product. Don't report "not on page".
        scan.state, scan.failure_code = "needs_manual_intervention", "not_a_product_page"
        scan.failure_reason = ("The page that loaded does not look like the product page (almost no text and no price): "
                               f"the site probably showed a waiting or block page. {PASTE_HINT}")
        scan.finished_at, scan.notes = datetime.now(UTC), notes + result.notes
        return scan
    links = cap.data.get("links", []) + [c.get("href") or "" for c in cap.data.get("controls", [])]
    full_text = cap.data.get("text", "")
    if cap.data.get("hidden_text"):
        # Text from collapsed sections (Product details, Specifications...) that the page keeps but does not show.
        full_text += "\n[collapsed section] " + cap.data["hidden_text"]
    return _finish(db, scan, asset, caps, text=full_text, links=links, title=cap.data.get("title"),
                   url=cap.url, screenshot_id=caps[0].evidence_ids[0], dom_id=caps[0].evidence_ids[1], product=product,
                   use_ai=use_ai, user_id=scan.triggered_by, notes=notes + result.notes, source="browser")


SHOT_TYPES = {b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg", b"RIFF": "image/webp", b"%PDF": "application/pdf"}


def run_demo_check(db: Session, org_id, user_id, url: str, product: dict, use_ai: bool = True) -> ScanJob:
    """Demo workspace: never opens the live site. Marketplace links use the matching sample listing, every other
    link the recorded DeskNest product page, and the normal checks run on that sample page."""
    from app.demo import fixture
    from app.demo import listings as demo_listings

    item = demo_listings.for_url(url)
    data = None
    if item:
        text, title = demo_listings.page_text(item), item[2]
        shot = demo_listings.image_path(item[1]).read_bytes()
    else:
        cap = fixture.product_page()
        # The recorded browser capture (buttons, checkboxes, timers, reload), so every check runs as on a live visit.
        data = cap["data"]
        text, title = data.get("text", ""), data.get("title")
        shot = (fixture.DIR / f"{cap['index']:02d}.png").read_bytes()
    return run_pasted_check(db, org_id, user_id, url, product, text, screenshot=shot, use_ai=use_ai, title=title,
                            via="demo", capture_data=data)


def run_pasted_check(db: Session, org_id, user_id, url: str, product: dict, page_text: str,
                     screenshot: bytes | None = None, use_ai: bool = True, title: str | None = None,
                     via: str = "pasted", capture_data: dict | None = None) -> ScanJob:
    """Same checks on page text the user copied from their own browser (for sites that block automated visits).
    The text and the user's screenshot are stored as hashed evidence marked as supplied by the user."""
    url = clean_url(url) if re.match(r"^https?://", url.strip(), re.IGNORECASE) else ""
    if not url:
        raise QuickCheckRefused("enter the product page link (starting with https://) the text was copied from")
    text = _norm(page_text)
    if len(text) < 40:
        raise QuickCheckRefused("paste the page text: open the product page, press Ctrl+A then Ctrl+C, and paste here")
    shot_type = None
    if screenshot:
        shot_type = next((t for sig, t in SHOT_TYPES.items() if screenshot.startswith(sig)), None)
        if not shot_type:
            raise QuickCheckRefused("the screenshot must be a PNG, JPEG, WebP image or a PDF")
    asset = _asset_for(db, org_id, url, user_id)
    scan = _new_scan(db, org_id, asset, user_id, url, product, use_ai, via)
    how = {"extension": "sent by the DarkGuard browser extension from the user's own browser",
           "demo": "demo workspace: sample page (DEMO DATA), the live site was not opened"}.get(
        via, "copied by the user from their own browser")
    meta = {"supplied_by": str(user_id), "how": how}
    txt_ev = storage.store(db, org_id=org_id, scan_id=scan.id, evidence_type="extracted_text", source="manual_upload",
                           data=page_text.encode(), content_type="text/plain; charset=utf-8", url=url, meta=meta,
                           captured_by=user_id)
    shot_ev = None
    if screenshot:
        shot_ev = storage.store(db, org_id=org_id, scan_id=scan.id,
                                evidence_type="screenshot_full" if shot_type != "application/pdf" else "document",
                                source="manual_upload", data=screenshot, content_type=shot_type, url=url, meta=meta,
                                captured_by=user_id)
    from app.detection.base import Capture

    ids = [str(e.id) for e in (shot_ev, txt_ev) if e]
    base = {"prices": [], "controls": [], "checkboxes": [], "timers": [], "links": []}
    caps = [Capture(0, "Product page" if capture_data else "Product page (pasted)", "quick_check", url,
                    {**base, **(capture_data or {}), "text": text}, ids, None)]
    notes = [how + ("" if screenshot else "; no screenshot attached")]
    return _finish(db, scan, asset, caps, text=text, links=[], title=title, url=url,
                   screenshot_id=str(shot_ev.id) if shot_ev and shot_type != "application/pdf" else None,
                   dom_id=None, product=product, use_ai=use_ai, user_id=user_id, notes=notes, source=via)
