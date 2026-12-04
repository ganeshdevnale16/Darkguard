"""Quick Check: one public page compared with entered product details, with quoted proof."""
import functools
import http.server
import os
import threading
from pathlib import Path

import pytest

from tests.conftest import make_org, register

STORE = Path(__file__).resolve().parents[2] / "demo-store" / "public"


class _H(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        p = super().translate_path(path)
        if os.path.isdir(p):
            return os.path.join(p, "index.html")
        return p + ".html" if not os.path.exists(p) and os.path.exists(p + ".html") else p

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def desknest():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_H, directory=str(STORE)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_quick_check_with_proof(client, desknest):
    u = register(client, "Checker")
    org = make_org(u, "Checker Org")
    body = {"url": desknest + "/product", "use_ai": False, "product": {
        "name": "ErgoLift Aluminium Laptop Stand", "mrp": "3499", "selling_price": "1499", "net_quantity": "1 N",
        "manufacturer": "DeskNest Products Private Limited", "country_of_origin": "China"}}
    assert u.post(f"/orgs/{org}/quick-checks", body).status_code == 422  # attestation required

    r = u.post(f"/orgs/{org}/quick-checks", {**body, "attest": True})
    assert r.status_code == 201, r.text
    qc = r.json()
    assert qc["state"] == "completed", qc
    res = {f["field"]: f for f in qc["report"]["fields"]}
    assert res["name"]["result"] == "match" and "ErgoLift" in res["name"]["quote"]
    assert res["selling_price"]["result"] == "match"
    assert res["mrp"]["result"] == "mismatch" and "2,999" in res["mrp"]["found"]
    assert res["country_of_origin"]["result"] == "mismatch" and res["country_of_origin"]["found"] == "India"
    assert res["manufacturer"]["result"] == "match"
    assert qc["report"]["label_checks"]
    assert qc["report"]["screenshot_evidence_id"]
    cats = {f["category_code"] for f in qc["findings"]}
    assert {"FALSE_URGENCY", "CONFIRM_SHAMING"} <= cats, cats

    listed = u.get(f"/orgs/{org}/quick-checks").json()
    assert listed[0]["id"] == qc["id"] and listed[0]["summary"]["mismatch"] == 2
    # the third-party host is a public-inspection asset; full journey scans still need verification
    asset = next(a for a in u.get(f"/orgs/{org}/assets").json() if a["asset_type"] == "third_party_public")
    r = u.post(f"/orgs/{org}/scans", {"asset_id": asset["id"], "target_urls": [desknest + "/"]})
    assert r.status_code == 409
