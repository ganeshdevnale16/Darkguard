"""Labelling checks for marketplace listings (Legal Metrology / Consumer Protection (E-Commerce) Rules disclosures)
and a cross-channel check: does the listing's MRP match the MRP on the brand's own website?

Results are observations for a reviewer, stored on the scan (config.label_checks), not dark-pattern findings."""
import re

from sqlalchemy import select

from app.checklists.auto import run as run_checks
from app.models import ScanJob

LISTING_LABEL_CHECKS = ["mrp_shown", "net_quantity_shown", "manufacturer_details", "country_of_origin"]
STOP_WORDS = {"desknest", "with", "and", "for", "the", "inch", "pack"}


def _words(name: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (name or "").lower()) if len(w) >= 3 and w not in STOP_WORDS}


def _num(v) -> float | None:
    try:
        return float(str(v).replace(",", "").replace("₹", "").strip())
    except (TypeError, ValueError):
        return None


def website_prices(db, org_id) -> list[dict]:
    """Product name + MRP found on the organization's own website: its latest Quick Checks of web pages, and for demo
    workspaces the recorded DeskNest product page."""
    out, seen = [], set()
    rows = db.scalars(select(ScanJob).where(ScanJob.org_id == org_id, ScanJob.state == "completed",
                                            ScanJob.config["source"].astext == "quick_check")
                      .order_by(ScanJob.finished_at.desc()).limit(50))
    for s in rows:
        rep = (s.config or {}).get("report") or {}
        url = rep.get("url") or ""
        if not url.startswith("http") or any(m in url for m in ("amazon.", "flipkart.", "meesho.", "myntra.")):
            continue
        vals = {r["field"]: r.get("value") for r in rep.get("extracted", []) if r.get("value")}
        mrp, name = _num(vals.get("mrp")), vals.get("name")
        if mrp and name and name not in seen:
            seen.add(name)
            out.append({"name": name, "mrp": mrp, "url": url, "source": "Quick Check of your website"})
    from app.models import Organization

    org = db.get(Organization, org_id)
    if org and org.is_demo:
        from app.demo import fixture

        cap = fixture.product_page()
        text = cap["data"].get("text", "")
        m = re.search(r"MRP\s*₹\s*([\d,]+)", text)
        name = re.split(r"\s+·\s+", cap["data"].get("title") or "")[0]
        if m and name and name not in seen:
            out.append({"name": name, "mrp": _num(m.group(1)), "url": cap["url"], "source": "DeskNest website (demo)"})
    return out


def _match(title: str, refs: list[dict]) -> dict | None:
    tw = _words(title)
    best, score = None, 0.0
    for r in refs:
        rw = _words(r["name"])
        if not rw:
            continue
        s = len(rw & tw) / len(rw)
        if s > score:
            best, score = r, s
    return best if score >= 0.75 else None


def check_listing(text: str, title: str, mrp, refs: list[dict], marketplace: str) -> dict:
    checks = run_checks(LISTING_LABEL_CHECKS, text, [], {})
    ref = _match(title, refs)
    if ref and mrp:
        same = abs(float(mrp) - ref["mrp"]) < 0.5
        checks["mrp_matches_website"] = {
            "label": "MRP same as on your website", "result": "found" if same else "review", "matches": [],
            "detail": (f"same MRP ₹{ref['mrp']:,.0f} as {ref['url']}" if same else
                       f"{marketplace} MRP ₹{float(mrp):,.0f} but ₹{ref['mrp']:,.0f} on your website ({ref['url']}); "
                       "the price variance must be justified (pricing disclosure)"),
            "website_url": ref["url"]}
    issues = sum(1 for c in checks.values() if c["result"] != "found")
    return {"checks": checks, "issues": issues}
