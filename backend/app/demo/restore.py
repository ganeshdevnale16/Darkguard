"""Rebuilds demo evidence files from the copies shipped with the app, when the server lost its stored files
(hosts without permanent disk wipe them on every restart). Files are matched by SHA-256, so a restored file is
byte-for-byte the one that was hashed at capture."""
import gzip
import hashlib
import json
from functools import lru_cache


@lru_cache(maxsize=1)
def _index() -> dict[str, tuple]:
    from app.demo import fixture, listings

    idx: dict[str, tuple] = {}

    def add(kind, ref, data: bytes):
        idx[hashlib.sha256(data).hexdigest()] = (kind, ref)

    for c in fixture._meta()["captures"]:
        name = f"{c['index']:02d}"
        add("file", f"{name}.png", (fixture.DIR / f"{name}.png").read_bytes())
        add("html", f"{name}.html.gz", gzip.decompress((fixture.DIR / f"{name}.html.gz").read_bytes()))
        add("capture", c["index"], _capture_json(c))
    for it in listings.ITEMS:
        img = listings.image_path(it[1])
        if img.exists():
            add("listing_image", it[1], img.read_bytes())
        add("listing_json", it[1], _listing_json(it))
    return idx


def _capture_json(c: dict) -> bytes:
    return json.dumps(c["data"], ensure_ascii=False).encode()


def _listing_json(it) -> bytes:
    market, ext, title, price, mrp, desc, _details, _art = it
    return json.dumps({"external_id": ext, "title": title, "description": desc, "price": float(price),
                       "mrp": float(mrp), "url": f"{market}://listing/{ext}"}, ensure_ascii=False).encode()


def blob_for(sha256: str) -> bytes | None:
    hit = _index().get(sha256)
    if not hit:
        return None
    from app.demo import fixture, listings

    kind, ref = hit
    if kind == "file":
        return (fixture.DIR / ref).read_bytes()
    if kind == "html":
        return gzip.decompress((fixture.DIR / ref).read_bytes())
    if kind == "capture":
        return _capture_json(next(c for c in fixture._meta()["captures"] if c["index"] == ref))
    if kind == "listing_image":
        return listings.image_path(ref).read_bytes()
    if kind == "listing_json":
        return _listing_json(next(it for it in listings.ITEMS if it[1] == ref))
    return None
