"""Subscription Trap detector. Uses journeys named 'signup' (or 'subscribe') and 'cancel'."""
import re

from app.detection.base import Detection, DetectorContext, norm

AUTO_RENEW_RE = re.compile(r"auto[- ]?renew|automatically renew|renews automatically|recurring|auto[- ]?debit|autopay|"
                           r"auto[- ]?pay", re.IGNORECASE)
TRIAL_RE = re.compile(r"free trial|try (it )?free|\d+[- ]day trial", re.IGNORECASE)
# A request for payment details, not just a mention ("Credit & debit cards" accepted-payments badges in a footer).
CARD_RE = re.compile(r"card number|card details|enter (your )?(card|upi)|upi id|(add|enter|save) (a |your )?payment (method|details)|"
                     r"(cvv|expiry date)", re.IGNORECASE)
RENEWAL_DISCLOSURE_RE = re.compile(r"(₹|rs\.?|inr)\s*[0-9][0-9,]*(\.\d+)?\s*(/|per|a|every)\s*(month|mo|year|yr|week)|"
                                   r"(month|year|annual)ly? (fee|charge|price)\s*(of)?\s*(₹|rs|inr)", re.IGNORECASE)
CANCEL_DONE_RE = re.compile(r"(subscription|membership|plan)? ?(has been |is )?(cancel+ed|cancellation (is )?confirmed)", re.IGNORECASE)


def _clicks(caps):
    return sum(1 for c in caps if (c.action or {}).get("action") == "click")


def detect_subscription_trap(ctx: DetectorContext) -> list[Detection]:
    out = []
    js = ctx.journeys()
    signup = js.get("signup") or js.get("subscribe")
    cancel = js.get("cancel")
    if signup and cancel:
        s_steps, c_steps = _clicks(signup), _clicks(cancel)
        done = any(CANCEL_DONE_RE.search(c.data.get("text", "")) for c in cancel[-2:])
        rule = "ST-001:v1" if c_steps > s_steps else "ST-004:v1"
        if (c_steps > s_steps or not done) and ctx.on(rule):
            out.append(Detection(
                category="SUBSCRIPTION_TRAP", url=cancel[-1].url, key="cancel_effort",
                facts={"signup_clicks": s_steps, "cancel_clicks": c_steps, "cancellation_confirmed": done,
                       "cancel_steps": [c.label for c in cancel]},
                rules=[rule],
                confidence=0.85 if c_steps > s_steps else 0.6,
                evidence_ids=sorted({e for c in cancel for e in c.evidence_ids}), journey="cancel",
                critical_journey=True, legal_review=not done and c_steps <= s_steps,
                limitations="Step counts reflect the scripted journeys; a shorter cancellation path may exist elsewhere."))
    elif signup or cancel:
        ctx.notes.append("INSUFFICIENT_EVIDENCE: subscription trap comparison needs both a 'signup' and a 'cancel' journey")
    for cap in ctx.captures:
        for cb in cap.data.get("checkboxes", []):
            if ctx.on("ST-002") and cb.get("checked") and cb.get("default_checked") and AUTO_RENEW_RE.search(cb.get("label", "")):
                out.append(Detection(
                    category="SUBSCRIPTION_TRAP", url=cap.url, key="autorenew|" + norm(cb["label"])[:60],
                    facts={"step": cap.label, "label": cb["label"], "state": "auto-renewal pre-selected"},
                    rules=["ST-002:v1"], confidence=0.85, evidence_ids=cap.evidence_ids, journey=cap.journey,
                    critical_journey=True,
                    limitations="Renewal terms shown on later pages were not reviewed unless captured."))
        text = cap.data.get("text", "")
        if ctx.on("ST-003") and TRIAL_RE.search(text) and CARD_RE.search(text) and not RENEWAL_DISCLOSURE_RE.search(text):
            out.append(Detection(
                category="SUBSCRIPTION_TRAP", url=cap.url, key="trial_without_renewal_price",
                facts={"step": cap.label, "observation": "free trial asks for payment details; no renewal price and "
                       "period found on the same page"},
                rules=["ST-003:v1"], confidence=0.6, evidence_ids=cap.evidence_ids, journey=cap.journey,
                critical_journey=True, legal_review=True,
                limitations="Disclosure may appear in a linked terms page or a later step not captured."))
    return out

