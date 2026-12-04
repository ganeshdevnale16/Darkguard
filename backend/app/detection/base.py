"""Detection primitives. Detectors are pure functions of captured pages (+ optional AI signals),
so any past scan can be re-analysed with a new rule version."""
import hashlib
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit


@dataclass
class Capture:
    index: int
    label: str
    journey: str
    url: str
    data: dict
    evidence_ids: list[str] = field(default_factory=list)
    action: dict | None = None


@dataclass
class Detection:
    category: str
    url: str
    key: str  # stable detail used for de-duplication across scans
    facts: dict
    rules: list[str]  # "RULE-ID:vN"
    confidence: float
    evidence_ids: list[str]
    journey: str = "main"
    limitations: str = ""
    legal_review: bool = False
    critical_journey: bool = False
    signals: dict = field(default_factory=dict)

    @property
    def fingerprint(self) -> str:
        path = urlsplit(self.url).path.rstrip("/") or "/"
        return hashlib.sha256(f"{self.category}|{path}|{self.key}".encode()).hexdigest()


@dataclass
class DetectorContext:
    captures: list[Capture]
    ai_classify: callable = None  # (category, {id: text}) -> {id: {"label","score","rationale"}}
    notes: list[str] = field(default_factory=list)
    rules: set[str] | None = None  # selected check IDs ("DP-001"); None = all checks

    def on(self, rule: str) -> bool:
        """True when the check is selected for this scan (rule IDs may carry a ':vN' suffix)."""
        return self.rules is None or rule.split(":")[0] in self.rules

    def journeys(self) -> dict[str, list[Capture]]:
        out: dict[str, list[Capture]] = {}
        for c in self.captures:
            out.setdefault(c.journey, []).append(c)
        return out


CRITICAL_URL_RE = re.compile(r"cart|basket|bag|checkout|payment|pay|subscribe|subscription|cancel|billing|plan", re.IGNORECASE)


def is_critical(url: str, journey: str) -> bool:
    return bool(CRITICAL_URL_RE.search(url)) or journey in ("checkout", "signup", "subscribe", "cancel")


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def money(v: float | None) -> str:
    return "n/a" if v is None else f"₹{v:,.2f}".replace(".00", "")
