"""An organization's checkpoint library: the built-in pack's checkpoints (copied on first use, editable,
can be switched off) plus checkpoints the organization adds itself. Reviews are built from active entries
and keep a copy of each checkpoint, so later library edits never change a review that already exists."""
import re

from sqlalchemy import select

from app.checklists import load_pack
from app.models import ChecklistCheckpoint

PACK = "IN-PRODUCT-COMPLIANCE"
CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,19}$")
TEXT_FIELDS = ("pillar", "section", "requirement", "details", "evidence_required", "reference_submitted",
               "reference_suggested", "reference_note")


def ensure_library(db, org_id) -> list[ChecklistCheckpoint]:
    """Returns the organization's library, adding any built-in checkpoint it does not have yet."""
    rows = list(db.scalars(select(ChecklistCheckpoint).where(ChecklistCheckpoint.org_id == org_id)))
    have = {r.code for r in rows}
    for i, cp in enumerate(load_pack(PACK)["checkpoints"]):
        if cp["id"] not in have:
            row = ChecklistCheckpoint(org_id=org_id, code=cp["id"], data=dict(cp), source="system", active=True,
                                      sort=i * 10)
            db.add(row)
            rows.append(row)
    db.flush()
    return sorted(rows, key=lambda r: (r.sort, r.code))


def as_checkpoint(row: ChecklistCheckpoint) -> dict:
    return {**row.data, "id": row.code}


def frameworks(rows: list[ChecklistCheckpoint]) -> dict[str, str]:
    """Framework key -> label: the built-in ones plus any the organization added."""
    out = dict(load_pack(PACK)["frameworks"])
    for r in rows:
        fw = r.data.get("framework")
        if fw and fw not in out:
            out[fw] = r.data.get("framework_label") or fw.replace("_", " ").title()
    return out


def framework_key(label: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", label.strip().upper()).strip("_")[:40] or "OTHER"


def applicable(rows: list[ChecklistCheckpoint], product_types: list[str], fws: list[str] | None = None) -> list[dict]:
    types = set(product_types)
    out = []
    for r in rows:
        cp = as_checkpoint(r)
        if not r.active or (fws and cp["framework"] not in fws):
            continue
        if "all" in cp["applies_to"] or types & set(cp["applies_to"]):
            out.append(cp)
    return out


def next_code(rows: list[ChecklistCheckpoint], prefix: str = "CUS") -> str:
    n = 1
    codes = {r.code for r in rows}
    while f"{prefix}-{n:02d}" in codes:
        n += 1
    return f"{prefix}-{n:02d}"
