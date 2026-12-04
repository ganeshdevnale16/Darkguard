"""Developer tool: record a real scan of the DeskNest store into app/demo/fixture (used to seed demo workspaces).

    python demo-store/build.py
    DG_ALLOW_PRIVATE_TARGETS=true PYTHONPATH=backend python -m app.demo.record
"""
import functools
import gzip
import http.server
import json
import os
import threading
from pathlib import Path

from app.scanner.browser import JourneyRunner

ROOT = Path(__file__).resolve().parents[3] / "demo-store" / "public"
OUT = Path(__file__).parent / "fixture"
DEMO_BASE = "https://desknest-demo.vercel.app"


def journeys(b: str) -> list[dict]:
    return [
        {"name": "checkout", "steps": [
            {"action": "goto", "url": b + "/", "label": "Home"},
            {"action": "goto", "url": b + "/product", "label": "Product page"},
            {"action": "click", "text": "No thanks, I prefer paying full price", "label": "Popup closed"},
            {"action": "click", "text": "Add to cart", "label": "Cart"},
            {"action": "click", "text": "Proceed to checkout", "label": "Checkout"},
            {"action": "click", "text": "Continue to payment", "label": "Payment page (test mode)"},
            {"action": "click", "text": "Pay now", "label": "Pay now (never pressed)"}]},
        {"name": "signup", "steps": [
            {"action": "goto", "url": b + "/club", "label": "Trial offer"},
            {"action": "click", "text": "Start free trial", "label": "Subscribed"}]},
        {"name": "cancel", "steps": [
            {"action": "goto", "url": b + "/account", "label": "Account"},
            {"action": "click", "text": "Manage membership", "label": "Cancel step 1"},
            {"action": "click", "text": "Continue to cancel", "label": "Cancel step 2"},
            {"action": "click", "text": "No, I still want to cancel", "label": "Cancel step 3"},
            {"action": "click", "text": "Confirm cancellation", "label": "Cancelled"}]},
    ]


class _Handler(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        p = super().translate_path(path)
        if os.path.isdir(p):
            return os.path.join(p, "index.html")
        return p + ".html" if not os.path.exists(p) and os.path.exists(p + ".html") else p

    def log_message(self, *a):
        pass


def main():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Handler, directory=str(ROOT)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    local = f"http://127.0.0.1:{srv.server_port}"
    result = JourneyRunner(["127.0.0.1"]).run(journeys(local))
    OUT.mkdir(exist_ok=True)
    rows = []
    for c in result.captures:
        name = f"{c.index:02d}"
        (OUT / f"{name}.png").write_bytes(c.screenshot)
        (OUT / f"{name}.html.gz").write_bytes(gzip.compress(c.dom.replace(local.encode(), DEMO_BASE.encode())))
        data = json.loads(json.dumps(c.data).replace(local, DEMO_BASE))
        rows.append({"index": c.index, "label": c.label, "journey": c.journey, "url": c.url.replace(local, DEMO_BASE), "data": data,
                     "action": json.loads(json.dumps(c.action).replace(local, DEMO_BASE)) if c.action else None})
    (OUT / "captures.json").write_text(json.dumps({"base": DEMO_BASE, "notes": result.notes, "captures": rows},
                                                  ensure_ascii=False, indent=1))
    print(f"recorded {len(rows)} captures into {OUT}; notes: {result.notes}")


if __name__ == "__main__":
    main()
