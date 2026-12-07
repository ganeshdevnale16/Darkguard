"""Automatic observations for checklist items, from a captured product page or marketplace listing text.

These are hints for the reviewer, never a compliance decision: each returns
  found      - the expected disclosure appears on the page
  not_found  - it does not appear on the captured page (it may still be elsewhere, or only on the pack)
  review     - wording or findings that a person should look at
"""
import re

CHECKS: dict[str, dict] = {}


def check(cid: str, label: str):
    def deco(fn):
        CHECKS[cid] = {"label": label, "fn": fn}
        return fn
    return deco


def _find(pattern: str, text: str, flags=re.IGNORECASE) -> list[str]:
    return sorted({m.group(0).strip()[:80] for m in re.finditer(pattern, text, flags)})[:5]


@check("mrp_shown", "MRP shown on the product page")
def mrp_shown(text: str, links: list[str], ctx: dict) -> dict:
    m = _find(r"\b(MRP|M\.R\.P\.?|maximum retail price)\b[^\n]{0,30}?(₹|rs\.?|inr)\s*[0-9][0-9,]*(\.\d+)?", text)
    if m:
        return {"result": "found", "matches": m}
    loose = _find(r"\b(MRP|M\.R\.P\.?|maximum retail price)\b", text)
    return {"result": "review" if loose else "not_found", "matches": loose,
            "detail": "the word MRP appears but no amount next to it" if loose else "no MRP declaration on the page"}


@check("incl_taxes", "Price stated as inclusive of all taxes")
def incl_taxes(text, links, ctx):
    m = _find(r"(incl(usive|\.|uding)?\s*(of)?\s*all\s*taxes|inclusive\s*of\s*(gst|taxes)|incl\.?\s*gst|including\s*gst)", text)
    return {"result": "found", "matches": m} if m else {"result": "not_found",
                                                        "detail": "no 'inclusive of all taxes' statement on the page"}


@check("net_quantity_shown", "Net quantity (weight / volume / count) shown")
def net_quantity_shown(text, links, ctx):
    m = _find(r"\b(net\s*(wt|weight|qty|quantity|vol|volume|content)s?\.?)\s*[:\-]?\s*[0-9.,]+\s*(mg|g|gm|kg|ml|l|ltr|litre|units?|n|pcs|pieces)?\b", text)
    if m:
        return {"result": "found", "matches": m}
    loose = _find(r"\b[0-9]+(\.[0-9]+)?\s*(mg|g|gm|kg|ml|l|ltr|litre)\b", text)
    return {"result": "review" if loose else "not_found", "matches": loose,
            "detail": ("no 'Net quantity' declaration; only other measurements appear (e.g. weight or capacity in the "
                       "specifications)") if loose else "no net quantity on the page"}


@check("manufacturer_details", "Manufacturer / packer / importer details shown")
def manufacturer_details(text, links, ctx):
    m = _find(r"\b(manufactured\s+by|mfd\.?\s+by|marketed\s+by|packed\s+by|imported\s+by|manufacturer|importer|packer)\b[^\n]{0,80}", text)
    return {"result": "found", "matches": m} if m else {"result": "not_found",
                                                        "detail": "no manufacturer/packer/importer details on the page"}


@check("country_of_origin", "Country of origin shown")
def country_of_origin(text, links, ctx):
    m = _find(r"\b(country\s+of\s+origin|made\s+in\s+[A-Z][a-z]+)\b[^\n]{0,30}", text)
    return {"result": "found", "matches": m} if m else {"result": "not_found", "detail": "no country of origin on the page"}


@check("fssai_number_shown", "FSSAI licence number shown")
def fssai_number_shown(text, links, ctx):
    m = _find(r"fssai[^\n]{0,40}?\b\d{14}\b", text)
    if m:
        return {"result": "found", "matches": m}
    loose = _find(r"\bfssai\b", text)
    return {"result": "review" if loose else "not_found", "matches": loose,
            "detail": "FSSAI mentioned but no 14-digit licence number" if loose else "no FSSAI licence number on the page"}


@check("ingredients_shown", "Ingredient list shown")
def ingredients_shown(text, links, ctx):
    m = _find(r"\bingredients?\s*[:\-][^\n]{0,80}", text)
    return {"result": "found", "matches": m} if m else {"result": "not_found", "detail": "no ingredient list on the page"}


@check("return_policy", "Return / refund policy available")
def return_policy(text, links, ctx):
    link = [u for u in links if re.search(r"return|refund|exchange|cancellation", u, re.IGNORECASE)][:3]
    words = _find(r"\b(return|refund|exchange)\s+(policy|window|within\s+\d+\s+days)[^\n]{0,40}", text)
    if link or words:
        return {"result": "found", "matches": words + link}
    return {"result": "not_found", "detail": "no return/refund policy link or statement on the page"}


CLAIM_RE = (r"\b(100\s*%\s*(safe|natural|effective|guaranteed)|cures?\b[^\n]{0,30}|guaranteed\s+results?|no\s+side[\s-]effects?|"
            r"clinically\s+proven|dermatologist[\s-]approved|miracle|permanent(ly)?\s+(removes?|cures?)|instant\s+results?|"
            r"doctor[\s-]recommended|chemical[\s-]free|best\s+in\s+india|number\s*1|no\.?\s*1|"
            r"(reduces?|cuts?|improves?|boosts?|increases?|lowers?)\b[^\n]{0,40}?\d+\s*%)")


@check("claim_language", "Claims that need substantiation")
def claim_language(text, links, ctx):
    m = _find(CLAIM_RE, text)
    return {"result": "review", "matches": m, "detail": "claims found; keep substantiation on file"} if m else \
        {"result": "found", "detail": "no high-risk claim wording found on the page"}


@check("dark_pattern_findings", "Open dark-pattern findings on this asset")
def dark_pattern_findings(text, links, ctx):
    n = ctx.get("open_dark_pattern_findings")
    if n is None:
        return {"result": "not_found", "detail": "link the review to a scanned asset to use dark-pattern scan results"}
    return {"result": "review", "detail": f"{n} open potential dark-pattern finding(s) on this asset"} if n else \
        {"result": "found", "detail": "no open potential dark-pattern findings on this asset"}


def run(check_ids: list[str], text: str, links: list[str], ctx: dict) -> dict:
    out = {}
    for cid in check_ids:
        spec = CHECKS.get(cid)
        if spec:
            r = spec["fn"](text, links, ctx)
            out[cid] = {"label": spec["label"], "result": r["result"], "detail": r.get("detail", ""),
                        "matches": r.get("matches", [])}
    return out


def summarize(results: dict) -> str | None:
    """Overall hint for an item: worst of its checks (not_found > review > found)."""
    if not results:
        return None
    order = {"not_found": 2, "review": 1, "found": 0}
    return max((r["result"] for r in results.values()), key=lambda x: order[x])
