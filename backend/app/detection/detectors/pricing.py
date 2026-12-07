"""Drip Pricing and Basket Sneaking detectors."""
import re

from app.detection.base import Detection, DetectorContext, is_critical, money, norm

FEE_RE = re.compile(r"\b(fee|fees|charge|charges|convenience|platform|handling|service|surcharge|packaging|processing|"
                    r"delivery|shipping|cod)\b", re.IGNORECASE)
OPTIONAL_RE = re.compile(r"\b(optional|tip|donat\w*|gift wrap)\b", re.IGNORECASE)
TOTAL_RE = re.compile(r"\b(grand total|order total|total amount|amount payable|to pay|total)\b", re.IGNORECASE)
ADDON_RE = re.compile(r"\b(protect\w*|insurance|warranty|donat\w*|gift wrap\w*|priority|express|membership|"
                      r"subscription|plan|cover|care|extended|assurance|add[- ]on)\b", re.IGNORECASE)
ADD_ACTION_RE = re.compile(r"\b(add|buy|select|choose|upgrade)\b", re.IGNORECASE)


# Rows that mention delivery/charges but are not a charge ("Free delivery · 7-day replacement", "Cash on delivery",
# "No-cost EMI", MRP lines), and long rows that are page text rather than a price-breakdown label.
NOT_A_FEE_RE = re.compile(r"\bfree\b|cash on delivery|\bemi\b|m\.?r\.?p|% off|inclusive of|\bno[- ]cost\b", re.IGNORECASE)


def _fee_rows(cap):
    return [p for p in cap.data.get("prices", [])
            if p.get("value") and FEE_RE.search(p.get("label", "")) and not OPTIONAL_RE.search(p.get("label", ""))
            and not TOTAL_RE.search(p.get("label", "")) and not NOT_A_FEE_RE.search(p.get("label", ""))
            and len(p.get("label", "")) <= 60]


def _total(cap):
    totals = [p["value"] for p in cap.data.get("prices", []) if p.get("value") and TOTAL_RE.search(p.get("label", ""))
              and not p.get("struck")]
    return totals[-1] if totals else None


def _first_price(cap):
    for p in cap.data.get("prices", []):
        if p.get("value") and not p.get("struck") and not FEE_RE.search(p.get("label", "")):
            return p["value"]
    return None


def detect_drip_pricing(ctx: DetectorContext) -> list[Detection]:
    out = []
    for jname, caps in ctx.journeys().items():
        if jname in ("crawl", "listings"):
            continue
        if not (ctx.on("DP-001") or ctx.on("DP-002")):
            continue
        priced = [c for c in caps if c.data.get("prices")]
        if len(priced) < 2:
            ctx.notes.append(f"INSUFFICIENT_EVIDENCE: drip pricing check needs prices on 2+ steps of journey '{jname}'")
            continue
        seen_text = ""
        first_seen: dict[str, tuple] = {}
        for i, cap in enumerate(priced):
            for fee in _fee_rows(cap):
                key = norm(fee["label"])[:60]
                if key not in first_seen:
                    first_seen[key] = (i, cap, fee, seen_text)
            seen_text += " " + norm(cap.data.get("text", ""))
        start_price = _first_price(priced[0])
        end_total = _total(priced[-1])
        late = [(i, cap, fee, earlier) for (i, cap, fee, earlier) in first_seen.values() if i > 0]
        if not late:
            continue
        disclosed_earlier = []
        for i, cap, fee, earlier in late:
            words = [w for w in re.findall(r"[a-z]{4,}", norm(fee["label"])) if FEE_RE.search(w)]
            if any(w in earlier for w in words):
                disclosed_earlier.append(fee["label"])
        fee_total = sum(f["value"] for _, _, f, _ in late)
        last = late[-1][1]
        rules = ["DP-001:v1"] if ctx.on("DP-001") else []
        facts = {
            "journey": jname,
            "starting_price": money(start_price),
            "final_total": money(end_total),
            "late_fees": [{"label": f["label"], "amount": money(f["value"]), "first_seen_step": c.label,
                           "first_seen_url": c.url} for _, c, f, _ in late],
            "steps_compared": [c.label for c in priced],
        }
        if start_price and end_total and end_total > start_price:
            facts["increase"] = money(end_total - start_price)
            if ctx.on("DP-002"):
                rules.append("DP-002:v1")
        if not rules:
            continue
        conf = 0.9 if not disclosed_earlier else 0.6
        ev = sorted({e for _, c, _, _ in late for e in c.evidence_ids} | set(priced[0].evidence_ids))
        out.append(Detection(
            category="DRIP_PRICING", url=last.url, key="|".join(sorted(norm(f["label"])[:40] for _, _, f, _ in late)),
            facts=facts, rules=rules, confidence=conf, evidence_ids=ev, journey=jname,
            legal_review=bool(disclosed_earlier), critical_journey=True,
            limitations=("Fee wording also appears earlier in the journey (" + ", ".join(disclosed_earlier)
                         + "); it may have been disclosed. Requires legal review.") if disclosed_earlier else
                        "Only the captured journey steps were compared; disclosures in terms pages not visited are not covered.",
            signals={"late_fee_total": fee_total}))
    return out


def detect_basket_sneaking(ctx: DetectorContext) -> list[Detection]:
    out = []
    for jname, caps in ctx.journeys().items():
        for cap in caps if ctx.on("BS-001") else []:
            acted = (cap.action or {}).get("selector")
            for cb in cap.data.get("checkboxes", []):
                if cb.get("type") != "checkbox" or not cb.get("checked") or not cb.get("default_checked"):
                    continue
                if acted and acted == cb.get("selector"):
                    continue  # the journey itself ticked it
                if not (cb.get("price") and cb["price"] > 0):
                    continue
                if not (ADDON_RE.search(cb.get("label", "")) or cb.get("in_cart")):
                    continue
                out.append(Detection(
                    category="BASKET_SNEAKING", url=cap.url, key="precheck|" + norm(cb["label"])[:60],
                    facts={"journey": jname, "step": cap.label, "addon_label": cb["label"], "addon_price": money(cb["price"]),
                           "state": "pre-selected by default (checked before any user action)"},
                    rules=["BS-001:v1"], confidence=0.9, evidence_ids=cap.evidence_ids, journey=jname,
                    critical_journey=is_critical(cap.url, jname),
                    limitations="Whether the add-on is mandatory by law or was chosen in an earlier session is not visible."))
        # BS-002: an add-on line item appears in the cart between steps without an add action
        prev_lines: set[str] | None = None
        for cap in caps if ctx.on("BS-002") else []:
            lines = {norm(p["label"])[:80]: p for p in cap.data.get("prices", []) if p.get("in_cart") and p.get("value")
                     and p.get("label") and not FEE_RE.search(p["label"]) and not TOTAL_RE.search(p["label"])}
            action_text = norm(str((cap.action or {}).get("text") or (cap.action or {}).get("selector") or ""))
            if prev_lines is not None and not ADD_ACTION_RE.search(action_text):
                for name, p in lines.items():
                    if name not in prev_lines and ADDON_RE.search(name):
                        out.append(Detection(
                            category="BASKET_SNEAKING", url=cap.url, key="newline|" + name[:60],
                            facts={"journey": jname, "step": cap.label, "new_line_item": p["label"],
                                   "amount": money(p["value"]), "preceding_action": action_text or "navigation"},
                            rules=["BS-002:v1"], confidence=0.75, evidence_ids=cap.evidence_ids, journey=jname,
                            critical_journey=True,
                            limitations="The line may come from a choice made outside the scripted journey."))
            if lines:
                prev_lines = set(lines)
    return out


# DP-003: a charge stated in the page/listing text on top of the shown price ("+₹49 Protect Promise Fee",
# "₹49 extra charges for Cash on Delivery"). Runs on listings and on single pages (journeys without clicks).
STATED_CHARGE_RE = re.compile(r"(\+\s*)?(?:₹|rs\.?|inr)\s?([0-9][0-9,]*(?:\.\d+)?)\s+((?:[a-z]+\s+){0,4}?(?:fee|fees|charge|charges))"
                              r"(?:\s+(?:for|on)\s+((?:[a-z]+\s*){1,4}))?", re.IGNORECASE)
NOT_A_CHARGE_RE = re.compile(r"\b(no|free|zero|waived|off|discount|save|cashback)\b", re.IGNORECASE)


def detect_stated_charges(ctx: DetectorContext) -> list[Detection]:
    if not ctx.on("DP-003"):
        return []
    out = []
    for jname, caps in ctx.journeys().items():
        if jname != "listings" and any((c.action or {}).get("action") == "click" for c in caps):
            continue  # multi-step journeys are covered by DP-001/DP-002
        for cap in caps:
            charges = []
            for m in STATED_CHARGE_RE.finditer(cap.data.get("text", "")):
                label = " ".join(x for x in (m.group(3), m.group(4)) if x).strip()
                amount = float(m.group(2).replace(",", ""))
                if amount <= 0 or NOT_A_CHARGE_RE.search(m.group(0)):
                    continue
                charges.append({"text": m.group(0).strip(), "label": label, "amount": money(amount)})
            if not charges:
                continue
            listed = "; ".join(f"'{c['text']}'" for c in charges[:4])
            out.append(Detection(
                category="DRIP_PRICING", url=cap.url, key="stated|" + "|".join(sorted(norm(c["label"])[:40] for c in charges)),
                facts={"step": cap.label, "charges": charges,
                       "observation": f"The page states extra charge(s) on top of the displayed price: {listed}."},
                rules=["DP-003:v1"], confidence=0.6, evidence_ids=cap.evidence_ids, journey=jname, legal_review=True,
                critical_journey=is_critical(cap.url, jname),
                limitations="Only the listing/page text was read; whether the charge is optional or shown in the "
                            "headline price elsewhere was not checked."))
    return out
