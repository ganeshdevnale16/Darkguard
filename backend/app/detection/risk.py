"""Transparent risk scoring (blueprint section 11). Severity is kept separate from confidence;
no 'violation probability' is ever computed."""

DEFAULT_WEIGHTS = {"base_severity": 0.30, "consumer_harm": 0.20, "reach": 0.15, "critical_journey": 0.10,
                   "recurrence": 0.10, "evidence_strength": 0.15}
SEVERITY_SCALE = {"low": 2, "medium": 3, "high": 4, "critical": 5}
HARM = {"DRIP_PRICING": 4, "BASKET_SNEAKING": 5, "SUBSCRIPTION_TRAP": 5, "SAAS_BILLING": 5, "BAIT_AND_SWITCH": 4,
        "FALSE_URGENCY": 3, "CONFIRM_SHAMING": 2, "INTERFACE_INTERFERENCE": 3, "FORCED_ACTION": 3,
        "DISGUISED_ADVERTISEMENT": 3, "NAGGING": 2, "TRICK_QUESTION": 4, "ROGUE_MALWARE": 5}


def band(score: float) -> str:
    return ("critical" if score >= 80 else "high" if score >= 60 else "medium" if score >= 40
            else "low" if score >= 20 else "informational")


def score(*, category: dict, confidence: float, pages_affected: int, critical_journey: bool, prior_occurrences: int,
          evidence_count: int, weights: dict | None = None) -> tuple[float, str, dict]:
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    total_w = sum(w.values()) or 1
    factors = {
        "base_severity": (SEVERITY_SCALE.get(category.get("base_severity"), 3),
                          f"category base severity '{category.get('base_severity')}' from the rule pack"),
        "consumer_harm": (HARM.get(category["code"], 3), "typical consumer harm for this category (money, consent, data)"),
        "reach": (1 if pages_affected <= 1 else 3 if pages_affected <= 3 else 5, f"{pages_affected} page(s) affected"),
        "critical_journey": (5 if critical_journey else 1,
                             "on a checkout, payment or subscription journey" if critical_journey else "outside critical journeys"),
        "recurrence": (1 if prior_occurrences == 0 else 3 if prior_occurrences < 3 else 5,
                       f"seen in {prior_occurrences} earlier scan(s)"),
        "evidence_strength": (min(5, 1 + round(confidence * 3) + (1 if evidence_count >= 2 else 0)),
                              f"{evidence_count} evidence item(s), detector confidence {confidence:.2f}"),
    }
    value = sum(w[k] * v for k, (v, _) in factors.items()) / total_w  # 1..5
    s = round((value - 1) / 4 * 100, 1)
    breakdown = {k: {"value": v, "weight": round(w[k] / total_w, 3), "explanation": e} for k, (v, e) in factors.items()}
    return s, band(s), breakdown
