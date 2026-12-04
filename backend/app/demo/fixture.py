"""Recorded scan of the DeskNest demonstration store (see app/demo/record.py), replayed in demo workspaces
so demos need no browser and give the same result every time. Detection still runs live on the replayed data."""
import gzip
import json
from functools import lru_cache
from pathlib import Path

from app.scanner.browser import RunResult, StepCapture

DIR = Path(__file__).parent / "fixture"


@lru_cache
def _meta() -> dict:
    return json.loads((DIR / "captures.json").read_text())


def base_url() -> str:
    return _meta()["base"]


def journeys() -> list[str]:
    return sorted({c["journey"] for c in _meta()["captures"]})


def replay(journey_names: list[str] | None = None) -> RunResult:
    """RunResult with the recorded captures (optionally only some journeys), re-indexed from 0."""
    res = RunResult(notes=list(_meta()["notes"]) + ["demo workspace: recorded DeskNest pages replayed (no live browsing)"])
    for c in _meta()["captures"]:
        if journey_names and c["journey"] not in journey_names:
            continue
        name = f"{c['index']:02d}"
        res.captures.append(StepCapture(len(res.captures), c["label"], c["journey"], c["url"], c["data"],
                                        (DIR / f"{name}.png").read_bytes(),
                                        gzip.decompress((DIR / f"{name}.html.gz").read_bytes()), c["action"]))
    return res


def product_page() -> dict:
    return next(c for c in _meta()["captures"] if c["url"].endswith("/product"))
