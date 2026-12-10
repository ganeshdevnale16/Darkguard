"""Demo workspace switch: pre-filled DeskNest organization built from the recorded store pages."""
from tests.conftest import register


def test_demo_workspace_lifecycle(client):
    u = register(client, "Presenter")
    assert u.get("/me/demo-workspace").json()["enabled"] is False

    r = u.post("/me/demo-workspace", {})
    assert r.status_code == 200, r.text
    demo = r.json()
    assert demo["enabled"] and demo["created"]
    org = demo["org_id"]
    listed = {o["id"]: o for o in u.get("/me/orgs").json()}
    assert listed[org]["is_demo"] is True and listed[org]["plan"] == "enterprise"

    # findings from all five detectors, at several workflow stages
    items = u.get(f"/orgs/{org}/findings?limit=200").json()["items"]
    cats = {f["category_code"] for f in items}
    assert {"DRIP_PRICING", "BASKET_SNEAKING", "FALSE_URGENCY", "CONFIRM_SHAMING", "SUBSCRIPTION_TRAP"} <= cats, cats
    statuses = {f["status"] for f in items}
    assert {"resolved", "remediation_in_progress", "false_positive", "verified"} <= statuses, statuses
    # marketplace listings were checked too
    assert any(f.get("marketplace") for f in items), "no marketplace findings"
    conns = u.get(f"/orgs/{org}/marketplace-connections").json()
    assert {c["marketplace"] for c in conns} == {"amazon_in", "flipkart", "meesho", "myntra"}
    # dashboard has a trend over several weeks
    dash = u.get(f"/orgs/{org}/dashboard").json()
    assert len(dash["trend"]) >= 2
    # checklist review with automatic results
    reviews = u.get(f"/orgs/{org}/compliance-reviews").json()
    assert reviews and reviews[0]["counts"]["gap"] >= 1

    # a new scan in the demo workspace replays the recorded pages through the real detectors
    assets = u.get(f"/orgs/{org}/assets").json()
    web = next(a for a in assets if a["asset_type"] == "ecommerce_website")
    r = u.post(f"/orgs/{org}/scans", {"asset_id": web["id"], "scan_type": "checkout", "use_ai": False,
                                      "journeys": [{"name": "checkout", "steps": [
                                          {"action": "goto", "url": web["base_url"] + "/", "label": "Home"}]}]})
    assert r.status_code == 201, r.text
    scan = u.get(f"/orgs/{org}/scans/{r.json()['id']}").json()
    assert scan["state"] == "completed" and scan["findings_count"] > 0, scan

    # demo marketplace sync re-checks the stored listings
    for c in conns:  # all three accounts: connected, test + sync never fail, listings have images
        assert c["demo"] and c["authorization_status"] == "verified" and c["health"] == "ok", c
        assert u.post(f"/orgs/{org}/marketplace-connections/{c['id']}/test").json()["ok"]
        r = u.post(f"/orgs/{org}/marketplace-connections/{c['id']}/sync")
        assert r.status_code == 200 and r.json()["synced"] >= 1, r.text
        rows = u.get(f"/orgs/{org}/marketplace-connections/{c['id']}/listings").json()
        assert rows and all(x["image_evidence_id"] for x in rows), rows
        img = u.c.get(f"/api/v1/orgs/{org}/evidence/{rows[0]['image_evidence_id']}/content", headers=u.h())
        assert img.status_code == 200 and img.content[:4] == b"\x89PNG"

    # every demo marketplace account has 5-10 sample SKUs
    for c in conns:
        n = len(u.get(f"/orgs/{org}/marketplace-connections/{c['id']}/listings").json())
        assert 5 <= n <= 10, (c["marketplace"], n)

    # SKU scan from the Scan Engine: pick SKUs and individual checks instead of typing URLs
    meesho = next(c for c in conns if c["marketplace"] == "meesho")
    mk_asset = next(a for a in u.get(f"/orgs/{org}/assets").json() if a["marketplace_connection_id"] == meesho["id"])
    tree = u.get(f"/orgs/{org}/frameworks/IN-CCPA-2023/checks?scan_type=listings").json()
    dp = next(c for c in tree if c["code"] == "DRIP_PRICING")
    assert [x["id"] for x in dp["checks"] if x["applicable"]] == ["DP-003"], dp
    assert not any(x["applicable"] for c in tree if c["code"] == "NAGGING" for x in c["checks"])
    cs = next(c for c in tree if c["code"] == "CONFIRM_SHAMING")
    assert [x["id"] for x in cs["checks"] if x["applicable"]] == ["CS-001"], cs
    assert all(x["reason"] for c in tree for x in c["checks"] if not x["applicable"])
    assert len(u.get("/frameworks").json()) >= 1
    found = u.get(f"/orgs/{org}/marketplace-connections/{meesho['id']}/listings?q=MSH-7781").json()
    pick = [x["id"] for x in found if x["external_id"] in ("MSH-77814", "MSH-77816")]
    assert len(pick) == 2
    r = u.post(f"/orgs/{org}/scans", {"asset_id": mk_asset["id"], "listing_ids": pick, "use_ai": False,
                                      "categories": ["DRIP_PRICING"], "rules": ["DP-003"]})
    assert r.status_code == 201, r.text
    sku_scan = u.get(f"/orgs/{org}/scans/{r.json()['id']}").json()
    assert sku_scan["state"] == "completed" and sku_scan["pages_captured"] == 2, sku_scan
    assert sku_scan["findings_count"] == 2 and set(sku_scan["config"]["skus"]) == {"MSH-77814", "MSH-77816"}, sku_scan
    assert {f["category_name"] for f in sku_scan["findings"]} == {"Drip Pricing"}, sku_scan["findings"]
    labels = {r["sku"]: r for r in sku_scan["config"]["label_checks"]}
    assert labels["MSH-77816"]["checks"]["country_of_origin"]["result"] == "not_found"
    assert labels["MSH-77814"]["issues"] == 0

    # Amazon listing of the ErgoLift stand: MRP differs from the DeskNest website
    amazon = next(c for c in conns if c["marketplace"] == "amazon_in")
    am_asset = next(a for a in u.get(f"/orgs/{org}/assets").json() if a["marketplace_connection_id"] == amazon["id"])
    am_rows = u.get(f"/orgs/{org}/marketplace-connections/{amazon['id']}/listings").json()
    ergo = [x["id"] for x in am_rows if x["external_id"] in ("B0DESK0001", "B0DESK0002")]
    r = u.post(f"/orgs/{org}/scans", {"asset_id": am_asset["id"], "listing_ids": ergo, "use_ai": False})
    assert r.status_code == 201, r.text
    am = {x["sku"]: x for x in u.get(f"/orgs/{org}/scans/{r.json()['id']}").json()["config"]["label_checks"]}
    mrp = am["B0DESK0001"]["checks"]["mrp_matches_website"]
    assert mrp["result"] == "review" and "3,499" in mrp["detail"] and "2,999" in mrp["detail"], mrp
    assert am["B0DESK0002"]["checks"]["manufacturer_details"]["result"] == "not_found"

    bad = u.post(f"/orgs/{org}/scans", {"asset_id": mk_asset["id"], "listing_ids": pick, "categories": ["DRIP_PRICING"],
                                        "rules": ["FU-002"]})
    assert bad.status_code == 422, bad.text
    assert u.post(f"/orgs/{org}/scans", {"asset_id": mk_asset["id"], "use_ai": False}).status_code == 422  # no SKUs

    # a workspace made before a demo-data update gets the newer SKUs on the next page load
    import uuid

    from sqlalchemy import delete, select

    from app.core.db import scoped_session
    from app.models import MarketplaceListing

    with scoped_session(org) as db:
        db.execute(delete(MarketplaceListing).where(MarketplaceListing.connection_id == uuid.UUID(meesho["id"]),
                                                    MarketplaceListing.external_id == "MSH-77817"))
        row = db.scalar(select(MarketplaceListing).where(MarketplaceListing.connection_id == uuid.UUID(meesho["id"]),
                                                         MarketplaceListing.external_id == "MSH-77815"))
        row.description = "old text"
    assert u.get(f"/orgs/{org}/assets").status_code == 200
    rows = {x["external_id"]: x for x in u.get(f"/orgs/{org}/marketplace-connections/{meesho['id']}/listings").json()}
    assert "MSH-77817" in rows and rows["MSH-77815"]["description"] != "old text"

    # evidence register lists screenshots, listing captures and uploads with their linked findings
    ev = u.get(f"/orgs/{org}/evidence?limit=20").json()
    assert ev["total"] > 0 and ev["items"] and "screenshot_full" in ev["types"], ev.get("types")
    shots = u.get(f"/orgs/{org}/evidence?evidence_type=screenshot_full&linked=yes").json()
    assert shots["items"] and all(i["evidence_type"] == "screenshot_full" and i["findings"] for i in shots["items"])
    assert u.get(f"/orgs/{org}/evidence?q=MSH-77812").json()["total"] >= 1

    # files lost by a restart: demo files are rebuilt from the shipped copies; other files answer 410, not 500
    import os
    from pathlib import Path

    from app.models import Evidence

    shot = shots["items"][0]
    with scoped_session(org) as db:
        key = db.get(Evidence, uuid.UUID(shot["id"])).storage_key
    (Path(os.environ["DG_EVIDENCE_DIR"]) / key).unlink()
    r = u.c.get(f"/api/v1/orgs/{org}/evidence/{shot['id']}/content", headers=u.h())
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG" and r.headers["X-Evidence-SHA256"] == shot["sha256"]
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
    up = u.c.post(f"/api/v1/orgs/{org}/evidence", headers=u.h(), files={"file": ("x.png", png, "image/png")})
    assert up.status_code == 201, up.text
    eid = up.json()["id"]
    with scoped_session(org) as db:
        key = db.get(Evidence, uuid.UUID(eid)).storage_key
    (Path(os.environ["DG_EVIDENCE_DIR"]) / key).unlink()
    r = u.c.get(f"/api/v1/orgs/{org}/evidence/{eid}/content", headers=u.h())
    assert r.status_code == 410 and "no longer stored" in r.text

    # demo scans accept any URL (recorded pages are replayed)
    web = next(a for a in u.get(f"/orgs/{org}/assets").json() if a["identifier"] == "desknest-demo.vercel.app")
    r = u.post(f"/orgs/{org}/scans", {"asset_id": web["id"], "scan_type": "single_url", "use_ai": False,
                                      "target_urls": ["https://www.example-shop.in/any/product"]})
    assert r.status_code == 201, r.text
    assert u.get(f"/orgs/{org}/scans/{r.json()['id']}").json()["state"] == "completed"

    # organization setting: hide menu items for everyone
    r = u.patch(f"/orgs/{org}", {"hidden_nav": ["/quick-check", "/quick-check"]})
    assert r.status_code == 200 and r.json()["hidden_nav"] == ["/quick-check"], r.text
    assert next(o for o in u.get("/me/orgs").json() if o["id"] == org)["hidden_nav"] == ["/quick-check"]
    assert u.patch(f"/orgs/{org}", {"hidden_nav": ["/audit"]}).status_code == 422
    assert u.patch(f"/orgs/{org}", {"hidden_nav": []}).json()["hidden_nav"] == []

    # Quick Check in the demo workspace never opens live sites and never fails
    for link in ("https://www.flipkart.com/some-product/p/itm123", "https://www.amazon.in/dp/B0G93D3WYN",
                 "https://www.meesho.com/x/p/1", "https://www.dailyobjects.com/anything"):
        r = u.post(f"/orgs/{org}/quick-checks", {"url": link, "attest": True, "use_ai": False})
        assert r.status_code == 201 and r.json()["state"] == "completed", r.text
        assert r.json()["mode"] == "demo" and r.json()["report"]["screenshot_evidence_id"], r.json()
    flip = u.post(f"/orgs/{org}/quick-checks", {"url": "https://www.flipkart.com/p/itm1", "attest": True,
                                                "use_ai": False}).json()
    assert flip["report"]["label_checks"]["extra_fees"]["result"] == "review"
    assert flip["report"]["label_checks"]["countdown"]["result"] == "review"
    ex = {e["field"]: e for e in flip["report"]["extracted"]}
    assert ex["mrp"]["value"] == "3,999" and ex["country_of_origin"]["value"] == "India", ex

    # a new asset in the demo workspace verifies without DNS
    a = u.post(f"/orgs/{org}/assets", {"name": "X", "asset_type": "ecommerce_website",
                                       "base_url": "https://example-demo-shop.test"}).json()
    v = u.post(f"/orgs/{org}/assets/{a['id']}/verification/check", {"method": "dns_txt"}).json()
    assert v["verified"], v

    # enabling again keeps the same workspace; reset builds a fresh one
    assert u.post("/me/demo-workspace", {}).json()["org_id"] == org
    fresh = u.post("/me/demo-workspace", {"reset": True}).json()
    assert fresh["org_id"] != org
    ids = {o["id"] for o in u.get("/me/orgs").json()}
    assert org not in ids and fresh["org_id"] in ids

    # turning demo mode off archives it
    assert u.delete("/me/demo-workspace").json()["enabled"] is False
    assert fresh["org_id"] not in {o["id"] for o in u.get("/me/orgs").json()}
