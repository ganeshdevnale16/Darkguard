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


def test_clean_amazon_link():
    from app.quickcheck import clean_url, is_marketplace

    u = ("https://www.amazon.in/FORIDA-Foldable-Laptop-Stand-Dissipation/dp/B0G93D3WYN/ref=asc_df_B0G93D3WYN"
         "?mcid=f81&tag=googleshopdes-21&linkCode=df0&hvadid=7477&psc=1&gad_source=1")
    assert clean_url(u) == "https://www.amazon.in/dp/B0G93D3WYN"
    assert is_marketplace(u)
    assert clean_url("https://shop.example.com/p/1?utm_source=x&variant=blue") == "https://shop.example.com/p/1?variant=blue"


PASTED = """FORIDA Foldable Laptop Stand, Aluminium, Heat Dissipation. Visit the FORIDA Store.
Limited time deal -52% ₹949 M.R.P.: ₹1,999 Inclusive of all taxes. Only 2 left in stock - order soon.
Product information: Manufacturer FORIDA Enterprises, New Delhi; Country of Origin India; Item Weight 450 g;
Net Quantity 1.0 Count. 7 days Replacement. Sold by RetailHub India."""


def test_pasted_page_check(client):
    u = register(client, "Paster")
    org = make_org(u, "Paste Org")
    data = {"url": "https://www.amazon.in/FORIDA-Foldable/dp/B0G93D3WYN/ref=x?tag=abc", "page_text": PASTED,
            "attest": "true", "use_ai": "false",
            "product": '{"name": "FORIDA Foldable Laptop Stand", "mrp": "1999", "selling_price": "999", '
                       '"country_of_origin": "India", "seller": "RetailHub India"}'}
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
    r = u.c.post(f"/api/v1/orgs/{org}/quick-checks/pasted", data=data, files={"screenshot": ("shot.png", png, "image/png")},
                 headers=u.h())
    assert r.status_code == 201, r.text
    qc = r.json()
    assert qc["mode"] == "pasted" and qc["url"] == "https://www.amazon.in/dp/B0G93D3WYN"
    res = {f["field"]: f for f in qc["report"]["fields"]}
    assert res["mrp"]["result"] == "match" and res["name"]["result"] == "match"
    assert res["selling_price"]["result"] == "not_found" and "₹949" in res["selling_price"]["note"]
    assert res["country_of_origin"]["result"] == "match" and res["seller"]["result"] == "match"
    assert qc["report"]["screenshot_evidence_id"]
    assert "FALSE_URGENCY" in {f["category_code"] for f in qc["findings"]}
    # a non-image file is refused
    r = u.c.post(f"/api/v1/orgs/{org}/quick-checks/pasted", data=data,
                 files={"screenshot": ("x.exe", b"MZ" + b"0" * 20, "application/octet-stream")}, headers=u.h())
    assert r.status_code == 422


AMAZON_TEXT = """Skip to main content Delivering to Pune 411001 Update location All Search Amazon.in
FORIDA Foldable Laptop Stand, Aluminium, Heat Dissipation Visit the FORIDA Store 4.1 out of 5 stars
Limited time deal -53% ₹949 M.R.P.: ₹1,999 Inclusive of all taxes Only 2 left in stock.
Sold by RetailHub India and Fulfilled by Amazon.
Product information Brand ‎FORIDA Colour ‎Silver Manufacturer ‎: ‎FORIDA Enterprises, New Delhi 110020
Country of Origin ‎: ‎India Item Weight 450 g Net Quantity ‎1.0 Count ASIN B0G93D3WYN"""


def test_auto_extract(client):
    from app.quickcheck import extract_rules

    f = extract_rules(AMAZON_TEXT, "Amazon.in: FORIDA Foldable Laptop Stand, Aluminium, Heat Dissipation : Computers")
    assert f["mrp"]["value"] == "1,999" and f["selling_price"]["value"] == "949"
    assert f["country_of_origin"]["value"] == "India"
    assert f["manufacturer"]["value"].startswith("FORIDA Enterprises")
    assert f["brand"]["value"] == "FORIDA" and f["seller"]["value"] == "RetailHub India"
    assert f["net_quantity"]["value"].startswith("1.0 Count")
    assert f["name"]["value"].startswith("FORIDA Foldable Laptop Stand")

    u = register(client, "Extractor")
    org = make_org(u, "Extract Org")
    r = u.post(f"/orgs/{org}/quick-checks/extract", {"page_text": AMAZON_TEXT, "use_ai": False})
    assert r.status_code == 200 and r.json()["mrp"]["value"] == "1,999", r.text
    # a check with no details entered still reports what the page declares (and what is missing)
    r = u.c.post(f"/api/v1/orgs/{org}/quick-checks/pasted", headers=u.h(), data={
        "url": "https://www.amazon.in/dp/B0G93D3WYN", "page_text": "Super Stand ₹499 only today. Grab it now!",
        "attest": "true", "use_ai": "false", "via": "extension", "title": "Super Stand"})
    assert r.status_code == 201, r.text
    rep = r.json()["report"]
    assert r.json()["mode"] == "extension"
    missing = {x["field"] for x in rep["extracted"] if x["status"] == "missing"}
    assert {"mrp", "net_quantity", "manufacturer", "country_of_origin"} <= missing


def test_block_page_and_review_signals(client, tmp_path, monkeypatch):
    from app import quickcheck
    from app.quickcheck import review_signals

    monkeypatch.setattr(quickcheck, "BUSY_WAIT_S", 0)

    sig = review_signals("Sale starts in 11 Hrs : 35 Min : 49 Sec Hot Deal 87% 1,999 ₹268 +₹9 Protect Promise Fee")
    assert sig["extra_fees"]["result"] == "review" and sig["countdown"]["result"] == "review", sig
    assert review_signals("Plain product ₹499")["extra_fees"]["result"] == "none_seen"
    cod = review_signals("A charge of ₹79 is applied to all orders of ₹1199 and below. ₹99 extra charges for all COD orders.")
    assert len(cod["extra_fees"]["matches"]) == 2, cod

    (tmp_path / "index.html").write_text("<html><head><title>Online Shopping India</title></head><body>"
                                         "<h1>Wow, looks like all of India is here!</h1><p>Hang in there.</p>"
                                         "<button>Retry in 2s</button></body></html>")
    (tmp_path / "quiet.html").write_text("<html><body><p>Loading…</p></body></html>")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_H, directory=str(tmp_path)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    u = register(client, "Blocked")
    org = make_org(u, "Blocked Org")
    for path in ("/", "/quiet"):
        r = u.post(f"/orgs/{org}/quick-checks", {"url": base + path, "attest": True, "use_ai": False})
        assert r.status_code == 201, r.text
        assert r.json()["state"] == "needs_manual_intervention", r.json()
        assert "extension" in r.json()["failure_reason"]
    srv.shutdown()


ACCORDION_PAGE = """<html><head><meta charset="utf-8"><title>Morph Foldable Deskmat with Laptop Stand</title></head><body>
<h1>Morph Foldable Deskmat with Laptop Stand</h1>
<p>₹2299 <s>₹2999</s> MRP Inclusive of all taxes 4.7/5 (58 reviews)</p>
<button aria-expanded="false" id="pd" onclick="document.getElementById('pdbody').innerHTML='Net Quantity: 1 N | Manufactured by: Deskline Products Pvt Ltd, Pune | Country of Origin: China'; this.setAttribute('aria-expanded','true')">Product Details</button><div id="pdbody"></div>
<button aria-expanded="false">Specifications</button>
<div style="display:none">Marketed by: DailyDesk Retail LLP, Delhi. Customer care: 1800 000 000</div>
<a href="/returns">Returns policy</a>
""" + ("<p>Comfortable posture, compact design, easy to carry, thin and lightweight.</p>" * 6) + "</body></html>"


def test_collapsed_sections_and_mrp_before_label(client, tmp_path):
    from app.quickcheck import extract_rules

    got = extract_rules("Deskmat ₹2299 ₹2999 MRP Inclusive of all taxes 4.7/5 (58 reviews)", None)
    assert got["mrp"]["value"] == "2,999" and got["selling_price"]["value"] == "2,299", got

    (tmp_path / "index.html").write_text(ACCORDION_PAGE)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_H, directory=str(tmp_path)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    u = register(client, "Accordion")
    org = make_org(u, "Accordion Org")
    r = u.post(f"/orgs/{org}/quick-checks", {"url": f"http://127.0.0.1:{srv.server_port}/", "attest": True,
                                              "use_ai": False})
    srv.shutdown()
    assert r.status_code == 201 and r.json()["state"] == "completed", r.text
    ex = {row["field"]: row for row in r.json()["report"]["extracted"]}
    assert ex["mrp"]["value"] == "2,999", ex["mrp"]
    assert "China" in ex["country_of_origin"]["value"], ex
    assert "Deskline" in ex["manufacturer"]["value"], ex
    assert r.json()["report"]["label_checks"]["country_of_origin"]["result"] != "not_found"


def test_stuck_check_is_expired(client):
    import uuid as _uuid
    from datetime import UTC, datetime, timedelta

    from app.core.db import scoped_session
    from app.models import ScanJob

    u = register(client, "Stuck")
    org = make_org(u, "Stuck Org")
    r = u.post(f"/orgs/{org}/quick-checks/pasted", None, data={"url": "https://shop.example/p", "page_text": "Mug ₹299 " * 20,
                                                          "attest": "true", "use_ai": "false"})
    sid = r.json()["id"]
    with scoped_session(_uuid.UUID(org)) as db:
        s = db.get(ScanJob, _uuid.UUID(sid))
        s.state, s.started_at = "running", datetime.now(UTC) - timedelta(minutes=10)
    got = u.get(f"/orgs/{org}/quick-checks/{sid}").json()
    assert got["state"] == "failed" and "interrupted" in got["failure_reason"]


def test_extract_net_quantity_when_page_text_is_one_line():
    """Product information blocks often reach us as one line; 'Manufactured by' must end the net quantity."""
    from app.quickcheck import extract_rules, extracted_rows

    text = ("ErgoLift Aluminium Laptop Stand ₹1,499 M.R.P.: ₹2,999 (Inclusive of all taxes) Product information "
            "MRP ₹2,999 (inclusive of all taxes) Net quantity: 1 N (one piece) Manufactured by: DeskNest Products "
            "Private Limited, Plot 14, MIDC Bhosari, Pune 411026, Maharashtra Customer care: care@desknest.example "
            "Country of origin: India Returns and refund policy")
    f = extract_rules(text, "ErgoLift Aluminium Laptop Stand | DeskNest")
    assert f["net_quantity"]["value"] == "1 N (one piece)"
    assert f["manufacturer"]["value"].endswith("Maharashtra")
    assert not [r for r in extracted_rows(f) if r["status"] == "missing"]
