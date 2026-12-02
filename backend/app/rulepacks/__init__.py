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
