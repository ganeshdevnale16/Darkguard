"""Generates india_ccpa_2023.json. Edit the data here, then run this file."""
import json
import pathlib

CATS = [
 ("FALSE_URGENCY","False Urgency",1,"Falsely stating or implying urgency or scarcity to push a purchase or action.",
  ["timer_reset_on_reload","scarcity_claim","urgency_language","contradictory_stock"],
  ["screenshots_two_loads","timer_dom","extracted_text"],
  ["Genuine sale end dates matching published terms","Live inventory that stays consistent across loads"],
  "high","analyst","Remove resetting timers and unverifiable scarcity claims; show real stock or end dates only."),
 ("BASKET_SNEAKING","Basket Sneaking",2,"Adding items, services or charges to the cart or checkout without the consumer's explicit choice.",
  ["prechecked_paid_addon","unrequested_cart_line"],["cart_lines_per_step","checkbox_state","price_breakdown"],
  ["Items the user selected","Free add-ons","Mandatory statutory charges shown as such"],
  "high","analyst","Do not pre-select paid add-ons; add items only after an explicit user action."),
 ("CONFIRM_SHAMING","Confirm Shaming",3,"Using guilt, fear, ridicule or shame to steer the consumer away from declining.",
  ["shaming_decline_label","asymmetric_choice_wording"],["paired_controls_screenshot","both_labels"],
  ["Neutral 'No thanks'","Safety warnings"],"medium","analyst+legal_if_borderline",
  "Use neutral wording for decline options with equal visual weight."),
 ("FORCED_ACTION","Forced Action",4,"Requiring an unrelated action (sign-up, download, sharing data) to complete the intended transaction.",
  ["blocking_unrelated_step","excess_required_fields"],["step_trace","form_schema"],
  ["Legally required KYC","Delivery address for physical goods"],"medium","legal","Make unrelated actions optional."),
 ("SUBSCRIPTION_TRAP","Subscription Trap",5,"Making cancellation hard, hiding it, or enrolling into paid renewals without clear disclosure.",
  ["cancel_steps_exceed_signup","cancel_link_missing","auto_renew_prechecked","trial_requires_payment_without_disclosure"],
  ["journey_traces","step_screenshots","terms_text"],["One retention offer with a one-click decline"],
  "high","analyst+legal","Offer cancellation in no more steps than sign-up; disclose renewal price and date upfront."),
 ("INTERFACE_INTERFERENCE","Interface Interference",6,"Manipulating the interface to highlight some information and obscure other relevant information.",
  ["unequal_option_salience","hidden_reject_option"],["element_boxes","computed_styles"],
  ["Ordinary primary/secondary styling where both are readable"],"medium","analyst+legal","Give accept and reject options comparable prominence."),
 ("BAIT_AND_SWITCH","Bait and Switch",7,"Advertising one outcome and delivering another.",
  ["advertised_vs_checkout_mismatch"],["advertised_capture","checkout_capture"],["Genuine stock-out with clear notice"],
  "high","legal","Honour advertised price, product and terms at checkout."),
 ("DRIP_PRICING","Drip Pricing",8,"Revealing mandatory price elements late in the journey or raising the price without a new consumer choice.",
  ["late_mandatory_fee","total_increase_without_choice"],["price_per_step","fee_first_seen_step","screenshots"],
  ["Shipping estimate shown earlier","Taxes disclosed upfront","Optional tips"],"high","analyst+legal_if_disclosed_elsewhere",
  "Show all mandatory charges on the product and cart pages."),
 ("DISGUISED_ADVERTISEMENT","Disguised Advertisement",9,"Presenting advertisements as organic content without clear disclosure.",
  ["unlabelled_sponsored_listing"],["label_region_screenshot","dom"],["Clearly labelled ads"],"medium","analyst+legal",
  "Label sponsored content clearly and close to the content."),
 ("NAGGING","Nagging",10,"Repeated, persistent interruptions or requests the consumer has already declined.",
  ["repeat_prompt_after_decline"],["session_trace"],["One reminder after a reasonable interval"],"low","analyst",
  "Respect a decline for the session; cap repeat prompts."),
 ("TRICK_QUESTION","Trick Question",11,"Confusing or ambiguous wording (e.g. double negatives) that misleads the consumer's choice. The brief calls this 'Trick Wording'.",
  ["double_negative","inverted_checkbox_meaning"],["label_text","checkbox_state"],["Plain-language consent"],"medium","legal",
  "Use clear, affirmative consent wording."),
 ("SAAS_BILLING","SaaS Billing",12,"Generating recurring charges in SaaS subscriptions without adequate disclosure or through covert means.",
  ["billing_frequency_mismatch","silent_upgrade","unclear_recurring_charge"],["pricing_capture","terms","plan_change_trace"],
  ["Annual billing with total shown"],"high","analyst+legal","Disclose billing frequency, amount and renewal clearly before payment."),
 ("ROGUE_MALWARE","Rogue Malware",13,"Misleading consumers into installing or downloading malicious or unwanted software.",
  ["unexpected_download","deceptive_download_button"],["download_metadata","prompt_screenshot"],["User-initiated, labelled downloads"],
  "critical","security+legal","Remove deceptive download prompts; never trigger downloads without explicit user action."),
]
# Individual checks (sub-points) per category. `id` is the rule ID the detector emits (without ":vN").
# works_on: where a check can run. web = any browser page; journey = multi-step checkout/custom journey;
# subscription = 'signup' + 'cancel' journeys; listing = marketplace listing content (SKU scans).
CHECKS = {
 "FALSE_URGENCY": [
  ("FU-001", "Countdown timer resets on reload", "Timer shows the same or more time after the page is reloaded.", ["web"], False),
  ("FU-002", "Several urgency or scarcity claims on one page", "Two or more claims such as 'only 2 left', 'selling fast', 'deal ends tonight'.", ["web", "listing"], False),
  ("FU-003", "Stock count changes on reload", "'Only N left' changes between two loads without any purchase.", ["web"], False),
 ],
 "BASKET_SNEAKING": [
  ("BS-001", "Paid add-on pre-selected", "A paid add-on (protection, donation, insurance) is ticked before the user acts.", ["web"], False),
  ("BS-002", "Add-on appears in cart without an add action", "A new paid line item shows up between steps without the user adding it.", ["journey"], False),
 ],
 "CONFIRM_SHAMING": [
  ("CS-001", "Decline option uses shaming wording", "Decline text matches the guilt/shame lexicon (English and Hindi), on buttons or in listing text.", ["web", "listing"], False),
  ("CS-002", "AI flags decline wording as manipulative", "The configured AI provider scores the decline text as manipulative.", ["web"], True),
 ],
 "DRIP_PRICING": [
  ("DP-001", "Mandatory fee first shown at a later step", "A fee appears for the first time after the starting step of the journey.", ["journey"], False),
  ("DP-002", "Final total higher than starting price", "Total at the end of the journey exceeds the first price shown.", ["journey"], False),
  ("DP-003", "Extra charge mentioned outside the displayed price", "Page or listing text mentions an added fee or charge (e.g. '+₹49 fee') on top of the price.", ["web", "listing"], False),
 ],
 "SUBSCRIPTION_TRAP": [
  ("ST-001", "Cancelling takes more clicks than signing up", "Compares clicks in the 'cancel' journey with the 'signup' journey.", ["subscription"], False),
  ("ST-004", "Cancellation not confirmed", "The cancel journey ends without a cancellation confirmation.", ["subscription"], False),
  ("ST-002", "Auto-renewal pre-selected", "An auto-renew / auto-debit option is ticked by default.", ["web"], False),
  ("ST-003", "Free trial asks for payment without renewal price", "Trial page asks for card/UPI details but shows no renewal price and period.", ["web"], False),
 ],
}


def checks_for(code: str, indicators: list[str]) -> list[dict]:
    if code in CHECKS:
        return [{"id": i, "name": n, "description": d, "works_on": w, "needs_ai": ai, "available": True}
                for i, n, d, w, ai in CHECKS[code]]
    # Categories without a detector yet: list the planned indicators, not selectable.
    return [{"id": f"{code}.{ind}", "name": ind.replace("_", " ").capitalize(), "description": "Detector planned",
             "works_on": [], "needs_ai": False, "available": False} for ind in indicators]


pack = {
  "framework": "IN-CCPA-2023", "jurisdiction": "IN",
  "title": "India - Consumer Protection Act, 2019 and CCPA Guidelines for Prevention and Regulation of Dark Patterns, 2023",
  "version": "2023.1-draft", "status": "DRAFT",
  "status_note": "Draft engineering pack. Category names, definitions and Annexure references must be verified against the official Gazette text by qualified Indian counsel before publication. Summaries here are plain-language working descriptions, not legal text.",
  "regulatory_source": "Central Consumer Protection Authority, Guidelines for Prevention and Regulation of Dark Patterns, 2023 (official Gazette notification; verify reference)",
  "effective_date": None, "last_reviewed": None,
  "categories": [
    {"code": c, "official_name": n, "annexure_item": i, "annexure_item_verified": False,
     "description": d, "legal_definition": None,
     "guideline_reference": f"Annexure 1, item {i} (to verify)",
     "applicability_conditions": "Platforms, advertisers and sellers offering goods or services to consumers in India.",
     "detection_indicators": ind, "required_evidence": ev, "false_positive_scenarios": fp,
     "exceptions_and_context": fp, "base_severity": sev, "human_review_requirements": hr,
     "legal_review_required": "legal" in hr.split("+")[0] or hr.startswith("legal") or hr.startswith("security"),
     "recommended_remediation": rem, "checks": checks_for(c, ind), "detector_available": c in {"FALSE_URGENCY","BASKET_SNEAKING","CONFIRM_SHAMING","SUBSCRIPTION_TRAP","DRIP_PRICING"}}
    for c, n, i, d, ind, ev, fp, sev, hr, rem in CATS],
}
pathlib.Path(__file__).with_name("india_ccpa_2023.json").write_text(json.dumps(pack, indent=2))
print("wrote", len(CATS), "categories")
