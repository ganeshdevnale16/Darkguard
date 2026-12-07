"""False Urgency and Confirm Shaming detectors (lexicons in English and Hindi + optional AI signals)."""
import re

from app.detection.base import Detection, DetectorContext, is_critical, norm

SCARCITY_PATTERNS = [
    (r"only \d+ (left|remaining|in stock)", "low-stock claim"),
    (r"\d+ (people|others|shoppers|users) (are )?(viewing|looking at|watching|bought)", "social-pressure count"),
    (r"selling fast|almost gone|going fast|high demand|in high demand", "demand claim"),
    (r"hurry|last chance|don'?t miss|ends (soon|tonight|today)|offer ends in|deal ends in|limited[- ]time", "time-pressure claim"),
    (r"limited stock|few left|low stock", "low-stock claim"),
    (r"केवल \d+ बचे|जल्दी करें|सीमित समय", "time/stock pressure (Hindi)"),
]
TIMER_RE = re.compile(r"(\d{1,2}):(\d{2})(?::(\d{2}))?")

DECLINE_CUE = re.compile(r"^(no\b|no,|nah|not now|skip|maybe later|i don'?t|i do not|i'?d rather|i prefer|i'?ll pass|"
                         r"cancel|decline|continue without|नहीं)", re.IGNORECASE)
SHAME_LEXICON = [
    r"don'?t (want|like|care) (to )?(sav|discount|deal|money|free|offer|protect)",
    r"(prefer|like|love|enjoy) (paying|to pay) (full|more)", r"full price", r"i hate (sav|deal|money)",
    r"not interested in (sav|deal|discount)", r"(rather|prefer to) (miss|lose|stay unprotected|risk)",
    r"i'?m (fine|okay) (losing|wasting)", r"no,? i (don'?t|do not) (want|need) (to )?(be )?(smart|healthy|safe|protected)",
    r"(miss|missing) out", r"i like (wasting|losing)", r"बचत नहीं चाहिए", r"पूरी कीमत",
]
SHAME_RE = re.compile("|".join(SHAME_LEXICON), re.IGNORECASE)


def _secs(t: str) -> int | None:
    m = TIMER_RE.search(t)
    if not m:
        return None
    a, b, c = m.groups()
    return int(a) * 3600 + int(b) * 60 + int(c) if c else int(a) * 60 + int(b)


def detect_false_urgency(ctx: DetectorContext) -> list[Detection]:
    out = []
    for cap in ctx.captures:
        d = cap.data
        rel = d.get("reload")
        found = []
        # FU-001: countdown resets on reload
        if ctx.on("FU-001") and rel and rel.get("timers_before") and rel.get("timers_after"):
            for before, after in zip(rel["timers_before"], rel["timers_after"]):
                sb, sa = _secs(before), _secs(after)
                if sb is not None and sa is not None and sa >= sb - 1:
                    found.append({"rule": "FU-001:v1", "detail": f"countdown '{before}' showed '{after}' after a reload "
                                  f"{rel['seconds_between']}s later (it did not count down)", "weight": 0.9})
        # FU-002 / FU-003: scarcity claims, and claims that change between loads
        text = norm(d.get("text", ""))
        claims = []
        for pat, kind in SCARCITY_PATTERNS:
            for m in re.finditer(pat, text, re.IGNORECASE):
                claims.append({"text": m.group(0), "kind": kind})
        if ctx.on("FU-003") and rel and rel.get("text_after"):
            before_n = re.findall(r"only (\d+) (?:left|remaining|in stock)", text)
            after_n = re.findall(r"only (\d+) (?:left|remaining|in stock)", norm(rel["text_after"]))
            if before_n and after_n and before_n[0] != after_n[0]:
                found.append({"rule": "FU-003:v1", "detail": f"stock claim changed from 'only {before_n[0]} left' to "
                              f"'only {after_n[0]} left' on reload without a purchase", "weight": 0.85})
        distinct = {c["text"] for c in claims}
        ai = {}
        if claims and ctx.ai_classify and ctx.on("FU-002"):
            ai = ctx.ai_classify("FALSE_URGENCY", {f"s{i}": c for i, c in enumerate(sorted(distinct))})
        ai_strong = [v for v in ai.values() if v["label"] == "manipulative" and v["score"] >= 0.8]
        if ctx.on("FU-002") and (len(distinct) >= 2 or ai_strong):
            found.append({"rule": "FU-002:v1", "detail": f"{len(distinct)} urgency/scarcity claims on one page",
                          "weight": 0.65 + (0.1 if ai_strong else 0)})
        elif ctx.on("FU-002") and distinct and not found:
            ctx.notes.append(f"INSUFFICIENT_EVIDENCE: single urgency claim on {cap.url} ('{next(iter(distinct))}'); "
                             "not raised without corroboration")
        if not found:
            continue
        out.append(Detection(
            category="FALSE_URGENCY", url=cap.url, key="|".join(sorted(f["rule"] for f in found)),
            facts={"step": cap.label, "observations": [f["detail"] for f in found], "claims": sorted(distinct)[:10],
                   "timers": [t["text"] for t in d.get("timers", [])][:5]},
            rules=sorted({f["rule"] for f in found}), confidence=max(f["weight"] for f in found),
            evidence_ids=cap.evidence_ids, journey=cap.journey, critical_journey=is_critical(cap.url, cap.journey),
            legal_review=not any(f["rule"] in ("FU-001:v1", "FU-003:v1") for f in found),
            limitations="DarkGuard cannot see the seller's real inventory or promotion schedule; claims may be accurate.",
            signals={"ai": ai} if ai else {}))
    return out


SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def detect_confirm_shaming(ctx: DetectorContext) -> list[Detection]:
    out = _listing_shaming(ctx)
    for cap in ctx.captures:
        candidates = {}
        for i, c in enumerate(cap.data.get("controls", [])):
            t = c.get("text", "")
            if t and len(t) <= 120 and DECLINE_CUE.search(t.strip()):
                candidates[f"c{i}"] = c
        if not candidates:
            continue
        ai = (ctx.ai_classify("CONFIRM_SHAMING", {k: v["text"] for k, v in candidates.items()})
              if ctx.ai_classify and ctx.on("CS-002") else {})
        for k, c in candidates.items():
            lex = ctx.on("CS-001") and bool(SHAME_RE.search(c["text"]))
            a = ai.get(k)
            ai_hit = ctx.on("CS-002") and bool(a and a["label"] == "manipulative" and a["score"] >= 0.8)
            if not (lex or ai_hit):
                continue
            accept = [o for o in cap.data.get("controls", []) if o.get("in_dialog") == c.get("in_dialog")
                      and o is not c and o.get("text") and not DECLINE_CUE.search(o["text"])][:1]
            facts = {"step": cap.label, "decline_label": c["text"], "accept_label": accept[0]["text"] if accept else None,
                     "in_popup": c.get("in_dialog", False),
                     "visual": {"decline_font_px": c.get("font_size"),
                                "accept_font_px": accept[0].get("font_size") if accept else None}}
            if a:
                facts["ai_rationale"] = a.get("rationale")
            out.append(Detection(
                category="CONFIRM_SHAMING", url=cap.url, key=norm(c["text"])[:80], facts=facts,
                rules=(["CS-001:v1"] if lex else []) + (["CS-002:v1"] if ai_hit else []),
                confidence=0.85 if lex and ai_hit else 0.8 if lex else 0.7, evidence_ids=cap.evidence_ids,
                journey=cap.journey, legal_review=not lex, critical_journey=is_critical(cap.url, cap.journey),
                limitations="Tone is judged from wording only; brand voice and context may change how it reads.",
                signals={"lexicon_match": lex, "ai": a} if a else {"lexicon_match": lex}))
    return out


def _listing_shaming(ctx: DetectorContext) -> list[Detection]:
    """CS-001 on text without captured buttons (marketplace listings, pasted page text): a decline phrase with shaming wording,
    e.g. 'Add protection? No thanks, I prefer paying full price.'"""
    out = []
    if not ctx.on("CS-001"):
        return out
    for cap in ctx.captures:
        # listing text, or page text pasted by the user (no buttons captured)
        if not (cap.journey == "listings" or (cap.journey == "quick_check" and not cap.data.get("controls"))):
            continue
        for sentence in SENTENCE_SPLIT_RE.split(cap.data.get("text", "")):
            s = sentence.strip()
            parts = re.split(r"\?\s+", s)  # "Add protection? No thanks, ..." -> decline part after the question
            decline = parts[-1]
            if not (DECLINE_CUE.search(decline) and SHAME_RE.search(decline)):
                continue
            out.append(Detection(
                category="CONFIRM_SHAMING", url=cap.url, key="listing|" + norm(decline)[:80],
                facts={"step": cap.label, "decline_label": decline, "accept_label": parts[0] if len(parts) > 1 else None,
                       "in_popup": False, "source": "listing text"},
                rules=["CS-001:v1"], confidence=0.7, evidence_ids=cap.evidence_ids, journey=cap.journey,
                legal_review=True, critical_journey=False,
                limitations="Found in listing text, not on a button; how the choice is shown to shoppers was not seen."))
    return out
