"""Compliance checklist packs (document-based product compliance reviews)."""
import json
from functools import lru_cache
from pathlib import Path

PACKS = {"IN-PRODUCT-COMPLIANCE": "india_product_compliance.json"}


@lru_cache
def load_pack(pack: str = "IN-PRODUCT-COMPLIANCE") -> dict:
    if pack not in PACKS:
        raise KeyError(pack)
    return json.loads((Path(__file__).parent / PACKS[pack]).read_text())


def checkpoint(pack: str, cid: str) -> dict:
    for c in load_pack(pack)["checkpoints"]:
        if c["id"] == cid:
            return c
    raise KeyError(cid)


def applicable(pack: str, product_types: list[str], frameworks: list[str] | None = None) -> list[dict]:
    """Checkpoints that apply to a product of the given types (and, optionally, only some frameworks)."""
    types = set(product_types)
    out = []
    for c in load_pack(pack)["checkpoints"]:
        if frameworks and c["framework"] not in frameworks:
            continue
        if "all" in c["applies_to"] or types & set(c["applies_to"]):
            out.append(c)
    return out
