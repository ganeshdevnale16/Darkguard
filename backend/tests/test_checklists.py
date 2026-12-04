"""Compliance checklist module: pack content, applicability, workflow rules, automatic checks, reports, isolation."""
from app.checklists import applicable, load_pack
from app.checklists.auto import run, summarize
from tests.conftest import add_member, make_org, register


def test_pack_has_every_submitted_row_with_references_kept():
    pack = load_pack()
    cps = pack["checkpoints"]
    assert len(cps) == 18 and pack["status"] == "DRAFT"
    assert all(c["reference_submitted"] and c["reference_suggested"] and c["reference_verified"] is False for c in cps)
    lm = next(c for c in cps if c["id"] == "LM-01")
    assert lm["reference_submitted"].startswith("Rule 24") and "Rule 6" in lm["reference_suggested"]


def test_applicability_by_product_type():
    ids = lambda types: {c["id"] for c in applicable("IN-PRODUCT-COMPLIANCE", types)}  # noqa: E731
    food = ids(["food", "packaged"])
    assert {"FS-01", "LM-01", "CP-01"} <= food and not any(i.startswith("COS") for i in food)
    cos = ids(["cosmetic"])
    assert {"COS-01", "CP-04"} <= cos and not any(i.startswith(("FS", "LM")) for i in cos)
    assert ids(["all"]) == {"CP-01", "CP-02", "CP-03", "CP-04", "CP-05"}


def test_auto_checks_positive_and_negative():
    page = ("Aurora Headphones MRP ₹1,499 (inclusive of all taxes) Net quantity: 1 unit Manufactured by: Demo Audio "
            "Pvt Ltd, Pune. Country of origin: India. FSSAI Lic. No. 12345678901234 Ingredients: sugar, salt")
    r = run(["mrp_shown", "incl_taxes", "net_quantity_shown", "manufacturer_details", "country_of_origin",
             "fssai_number_shown", "ingredients_shown"], page, [], {})
    assert all(v["result"] == "found" for v in r.values()), r
    empty = run(["mrp_shown", "incl_taxes", "return_policy", "fssai_number_shown"], "Buy now for ₹999", [], {})
    assert all(v["result"] == "not_found" for v in empty.values())
    assert run(["return_policy"], "", ["https://shop.in/returns"], {})["return_policy"]["result"] == "found"
    claims = run(["claim_language"], "100% safe and clinically proven. Cures acne overnight.", [], {})["claim_language"]
    assert claims["result"] == "review" and len(claims["matches"]) >= 2
    assert summarize(run(["mrp_shown", "incl_taxes"], "MRP ₹100", [], {})) == "not_found"
    assert run(["dark_pattern_findings"], "", [], {"open_dark_pattern_findings": 2})["dark_pattern_findings"]["result"] == "review"


def test_review_workflow_rules_report_and_isolation(client, demo_shop):
    owner = register(client, "Checklist Owner")
    org = make_org(owner, "Food Co")
    analyst = add_member(owner, org, client, ["compliance_analyst"], "Analyst")
    pm = add_member(owner, org, client, ["product_manager"], "PM")
    assert pm.post(f"/orgs/{org}/compliance-reviews", {"name": "x", "product_types": ["food"]}).status_code == 403
    assert analyst.post(f"/orgs/{org}/compliance-reviews", {"name": "x", "product_types": ["pets"]}).status_code == 422

    # link to the verified demo shop so automatic checks can read the product page
    demo_shop["state"]["mode"] = "patterns"
    asset = owner.post(f"/orgs/{org}/assets", {"name": "Shop", "asset_type": "ecommerce_website",
                                               "base_url": demo_shop["url"]}).json()
    demo_shop["state"]["token"] = asset["verification"]["token"]
    owner.post(f"/orgs/{org}/assets/{asset['id']}/verification/check", {"method": "well_known_file"})
    r = analyst.post(f"/orgs/{org}/compliance-reviews", {
        "name": "Aurora launch review", "product_name": "Aurora Headphones", "brand": "Demo Audio",
        "product_types": ["packaged"], "asset_id": asset["id"], "product_url": demo_shop["url"] + "/product"})
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    detail = analyst.get(f"/orgs/{org}/compliance-reviews/{rid}").json()
    ids = {i["checkpoint"]["id"] for i in detail["items"]}
    assert ids == {"LM-01", "LM-02", "LM-03", "CP-01", "CP-02", "CP-03", "CP-04", "CP-05"}
    item = {i["checkpoint"]["id"]: i for i in detail["items"]}

    # automatic checks against the real product page (via the browser scanner)
    res = analyst.post(f"/orgs/{org}/compliance-reviews/{rid}/auto-check")
    assert res.status_code == 200, res.text
    detail = analyst.get(f"/orgs/{org}/compliance-reviews/{rid}").json()
    item = {i["checkpoint"]["id"]: i for i in detail["items"]}
    assert item["LM-01"]["auto_summary"] == "found"
    assert item["CP-02"]["auto_summary"] == "found" and item["CP-05"]["auto_summary"] == "found"
    assert item["CP-03"]["auto_summary"] == "review"  # "100% safe", "clinically proven"
    assert item["LM-03"]["auto_result"] is None  # document-only checkpoint

    lm1 = item["LM-01"]["id"]
    base = f"/orgs/{org}/compliance-reviews/{rid}/items"
    # cannot mark compliant without evidence; gap needs a note
    assert analyst.patch(f"{base}/{lm1}", {"status": "compliant"}).status_code == 422
    assert analyst.patch(f"{base}/{item['LM-03']['id']}", {"status": "gap"}).status_code == 422
    # PM can contribute evidence but not decide; owner of the item cannot confirm their own item
    assert analyst.patch(f"{base}/{lm1}", {"owner_id": pm.user_id}).status_code == 200
    pdf = b"%PDF-1.4 label proof"
    up = pm.c.post(f"/api/v1{base}/{lm1}/evidence", headers=pm.h(), files={"file": ("label.pdf", pdf, "application/pdf")})
    assert up.status_code == 201 and up.json()["status"] == "in_review"
    assert pm.patch(f"{base}/{lm1}", {"status": "compliant"}).status_code == 403
    assert analyst.patch(f"{base}/{lm1}", {"status": "compliant"}).status_code == 200

    # sign-off needs every item decided
    assert analyst.post(f"/orgs/{org}/compliance-reviews/{rid}/sign-off").status_code == 409
    for cid, i in item.items():
        if cid != "LM-01":
            analyst.patch(f"{base}/{i['id']}", {"status": "gap", "notes": "evidence pending from brand team"})
    signed = analyst.post(f"/orgs/{org}/compliance-reviews/{rid}/sign-off").json()
    assert signed["status"] == "completed" and signed["counts"]["compliant"] == 1 and signed["counts"]["gap"] == 7
    assert analyst.patch(f"{base}/{lm1}", {"notes": "late"}).status_code == 409

    for fmt, magic in (("pdf", b"%PDF"), ("xlsx", b"PK")):
        rep = owner.c.get(f"/api/v1/orgs/{org}/compliance-reviews/{rid}/report?format={fmt}", headers=owner.h())
        assert rep.status_code == 200 and rep.content.startswith(magic), fmt

    actions = {a["action"] for a in owner.get(f"/orgs/{org}/audit-logs?action=checklist&limit=200").json()["items"]}
    assert {"checklist.review_created", "checklist.auto_checked", "checklist.evidence_added",
            "checklist.item_updated", "checklist.signed_off"} <= actions

    other = register(client, "Other Tenant")
    other_org = make_org(other, "Other Co")
    assert other.get(f"/orgs/{other_org}/compliance-reviews/{rid}").status_code == 404
    assert other.get(f"/orgs/{other_org}/compliance-reviews").json() == []
