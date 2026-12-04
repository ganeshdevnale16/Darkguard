"""Regulatory rule packs (versioned JSON). Detectors map to category codes, never to versions;
each finding pins the pack version it was assessed under."""
import json
from functools import lru_cache
from pathlib import Path

PACK_FILES = {"IN-CCPA-2023": "india_ccpa_2023.json"}


@lru_cache
def load_pack(framework: str) -> dict:
    if framework not in PACK_FILES:
        raise KeyError(f"unknown framework {framework}")
    return json.loads((Path(__file__).parent / PACK_FILES[framework]).read_text())


def category(framework: str, code: str) -> dict:
    for c in load_pack(framework)["categories"]:
        if c["code"] == code:
            return c
    raise KeyError(code)


def frameworks() -> list[dict]:
    out = []
    for fw in PACK_FILES:
        p = load_pack(fw)
        out.append({k: p[k] for k in ("framework", "jurisdiction", "title", "version", "status", "status_note")})
    return out


# Which check contexts a scan provides (see `works_on` of each check in the pack).
SCAN_CONTEXTS = {
    "single_url": {"web"}, "website": {"web"}, "product": {"web"}, "marketplace_page": {"web"},
    "checkout": {"web", "journey"}, "journey": {"web", "journey", "subscription"},
    "subscription": {"web", "journey", "subscription"}, "cancellation": {"web", "journey", "subscription"},
    "retest": {"web", "journey", "subscription"}, "full_organization": {"web", "journey", "subscription"},
    "listings": {"listing"},
}


def checks(framework: str, code: str) -> list[dict]:
    return category(framework, code).get("checks", [])


def resolve_rules(framework: str, categories: list[str] | None, rules: list[str] | None) -> list[str] | None:
    """Validates a selection of individual checks. None = every available check of the chosen categories.
    Raises ValueError naming the first unknown, unavailable or out-of-category check."""
    if rules is None:
        return None
    cats = categories or [c["code"] for c in load_pack(framework)["categories"] if c.get("detector_available")]
    allowed = {}
    for code in cats:
        for chk in checks(framework, code):
            allowed[chk["id"]] = chk
    out = []
    for r in rules:
        base = r.split(":")[0]
        chk = allowed.get(base)
        if not chk:
            raise ValueError(f"check {r} is not part of the selected categories")
        if not chk["available"]:
            raise ValueError(f"check {r} has no detector yet")
        if base not in out:
            out.append(base)
    if not out:
        raise ValueError("select at least one check")
    return out
