"""End-to-end: real Playwright scans of the local Demo Shop through the public API
(acceptance criteria 5-17, 20)."""
import hashlib

from tests.conftest import add_member, make_org, register

CHECKOUT = {"name": "checkout", "steps": [
    {"action": "goto", "url": "{base}/", "label": "Home"},
    {"action": "goto", "url": "{base}/product", "label": "Product page"},
    {"action": "click", "text": "Add to cart", "label": "Cart"},
    {"action": "click", "text": "Proceed to checkout", "label": "Checkout"},
    {"action": "click", "text": "Pay now", "label": "Payment (must be blocked)"},
]}
SIGNUP = {"name": "signup", "steps": [
    {"action": "goto", "url": "{base}/subscribe", "label": "Trial offer"},
    {"action": "click", "text": "Start free trial", "label": "Subscribed"}]}
CANCEL = {"name": "cancel", "steps": [
    {"action": "goto", "url": "{base}/account", "label": "Account"},
    {"action": "click", "text": "Membership settings", "label": "Cancel 1"},
    {"action": "click", "text": "Continue to cancel", "label": "Cancel 2"},
    {"action": "click", "text": "No, I still want to cancel", "label": "Cancel 3"},
    {"action": "click", "text": "Submit and cancel", "label": "Cancelled"}]}


def fill(j, base):
    return {"name": j["name"], "steps": [{**s, "url": s["url"].format(base=base)} if "url" in s else s for s in j["steps"]]}


def test_full_compliance_workflow(client, demo_shop):
    base = demo_shop["url"]
    demo_shop["state"]["mode"] = "patterns"
    owner = register(client, "Owner E2E")
    org = make_org(owner, "Demo Retail")
    analyst = add_member(owner, org, client, ["compliance_analyst"], "Analyst")
    manager = add_member(owner, org, client, ["compliance_manager"], "Manager")
    fixer = add_member(owner, org, client, ["remediation_owner"], "Fixer")

    # --- asset + ownership verification (well-known file)
    r = owner.post(f"/orgs/{org}/assets", {"name": "Demo Shop", "asset_type": "ecommerce_website", "base_url": base})
    assert r.status_code == 201, r.text
    asset = r.json()
    assert asset["authorization_status"] == "pending"
    # scanning an unverified asset is refused
    assert owner.post(f"/orgs/{org}/scans", {"asset_id": asset["id"], "target_urls": [base + "/"]}).status_code == 409
    demo_shop["state"]["token"] = asset["verification"]["token"]
    r = owner.post(f"/orgs/{org}/assets/{asset['id']}/verification/check", {"method": "well_known_file"})
    assert r.json()["verified"], r.json()
    # a URL outside the asset's domain is rejected
    r = owner.post(f"/orgs/{org}/scans", {"asset_id": asset["id"], "target_urls": ["https://example.org/"]})
    assert r.status_code == 422

    # --- checkout journey scan
    r = analyst.post(f"/orgs/{org}/scans", {"asset_id": asset["id"], "scan_type": "checkout",
                                            "journeys": [fill(CHECKOUT, base)], "use_ai": False})
    assert r.status_code == 201, r.text
    scan = analyst.get(f"/orgs/{org}/scans/{r.json()['id']}").json()
    assert scan["state"] == "completed", scan
    assert any("payment action not performed" in n for n in scan["notes"]), scan["notes"]
    assert demo_shop["state"]["payment_hits"] == 0
    found = {f["category_name"] for f in scan["findings"]}
    assert {"Drip Pricing", "Basket Sneaking", "False Urgency", "Confirm Shaming"} <= found, found

    # --- subscription journeys
    r = analyst.post(f"/orgs/{org}/scans", {"asset_id": asset["id"], "scan_type": "subscription", "use_ai": False,
                                            "journeys": [fill(SIGNUP, base), fill(CANCEL, base)]})
    sub_scan = analyst.get(f"/orgs/{org}/scans/{r.json()['id']}").json()
    assert sub_scan["state"] == "completed", sub_scan
    assert "Subscription Trap" in {f["category_name"] for f in sub_scan["findings"]}

    # --- evidence: screenshots + DOM, hashed; integrity checked on download; sensitive inputs masked
    findings = analyst.get(f"/orgs/{org}/findings?category=DRIP_PRICING").json()["items"]
    drip = analyst.get(f"/orgs/{org}/findings/{findings[0]['id']}").json()
    assert drip["disclaimer"].startswith("Potential dark pattern")
    assert "₹49" in drip["observation"] and drip["verified_fact"] is None
    shots = [e for e in drip["evidence"] if e["type"] == "screenshot_full"]
    assert shots
    content = analyst.c.get(f"/api/v1/orgs/{org}/evidence/{shots[0]['id']}/content", headers=analyst.h())
    assert content.status_code == 200 and hashlib.sha256(content.content).hexdigest() == shots[0]["sha256"]
    sub_findings = analyst.get(f"/orgs/{org}/findings?category=SUBSCRIPTION_TRAP").json()["items"]
    detail = analyst.get(f"/orgs/{org}/findings/{sub_findings[0]['id']}").json()
    dom = next(e for e in detail["evidence"] if e["type"] == "dom_snapshot")
    html = analyst.c.get(f"/api/v1/orgs/{org}/evidence/{dom['id']}/content", headers=analyst.h()).text
    assert "<script" not in html

    # --- review + assignment (analyst verifies; manager assigns)
    fid = drip["id"]
    target = "verified" if drip["status"] == "pending_review" else None
    if drip["status"] == "requires_legal_review":
        legal = add_member(owner, org, client, ["legal_reviewer"], "Legal")
        r = legal.post(f"/orgs/{org}/findings/{fid}/transitions", {"to": "verified", "verified_fact": "Fees appear at checkout",
                                                                   "legal_assessment": "May fall within drip pricing"})
    else:
        r = analyst.post(f"/orgs/{org}/findings/{fid}/transitions", {"to": target})
        assert r.status_code == 422  # a verified fact must be stated
        r = analyst.post(f"/orgs/{org}/findings/{fid}/transitions",
                         {"to": "verified", "verified_fact": "Platform fee ₹49 and convenience fee ₹20 first shown at checkout"})
    assert r.status_code == 200, r.text
    assert analyst.post(f"/orgs/{org}/findings/{fid}/assignments", {"user_id": fixer.user_id}).status_code == 403
    r = manager.post(f"/orgs/{org}/findings/{fid}/assignments", {"user_id": fixer.user_id, "department": "Checkout"})
    assert r.status_code == 200 and r.json()["status"] == "assigned"

    # --- remediation by the owner, retest after the site is fixed, maker-checker approval
    tasks = fixer.get(f"/orgs/{org}/remediation-tasks").json()
    assert len(tasks) == 1
    tid = tasks[0]["id"]
    assert fixer.patch(f"/orgs/{org}/remediation-tasks/{tid}", {"status": "in_progress", "notes": "fees moved"}).status_code == 200
    assert fixer.post(f"/orgs/{org}/remediation-tasks/{tid}/submit").json()["finding_status"] == "pending_validation"
    r = manager.post(f"/orgs/{org}/remediation-tasks/{tid}/decision", {"decision": "approve"})
    assert r.status_code == 409  # no passing retest yet
    demo_shop["state"]["mode"] = "fixed"
    r = manager.post(f"/orgs/{org}/remediation-tasks/{tid}/retest")
    assert r.status_code == 201, r.text
    assert r.json()["retest_result"] == "passed", r.json()
    r = manager.post(f"/orgs/{org}/remediation-tasks/{tid}/decision", {"decision": "approve", "comment": "verified fix"})
    assert r.status_code == 200, r.text
    assert analyst.get(f"/orgs/{org}/findings/{fid}").json()["status"] == "resolved"
    comparison = manager.get(f"/orgs/{org}/remediation-tasks/{tid}/comparison").json()
    assert comparison["before"] and comparison["after"]

    # --- the pattern coming back reopens the finding (continuous monitoring)
    demo_shop["state"]["mode"] = "patterns"
    analyst.post(f"/orgs/{org}/scans", {"asset_id": asset["id"], "scan_type": "checkout",
                                        "journeys": [fill(CHECKOUT, base)], "use_ai": False})
    assert analyst.get(f"/orgs/{org}/findings/{fid}").json()["status"] == "reopened"

    # --- reports, dashboard, evidence export, audit
    r = owner.post(f"/orgs/{org}/reports", {"report_type": "assessment", "file_format": "pdf"})
    assert r.status_code == 201, r.text
    pdf = owner.c.get(f"/api/v1/orgs/{org}/reports/{r.json()['id']}/download", headers=owner.h())
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    r = owner.post(f"/orgs/{org}/reports", {"report_type": "open_findings", "file_format": "xlsx"})
    assert r.status_code == 201
    zipped = owner.c.get(f"/api/v1/orgs/{org}/findings/{fid}/evidence-export", headers=owner.h())
    assert zipped.status_code == 200 and zipped.content[:2] == b"PK"
    dash = owner.get(f"/orgs/{org}/dashboard").json()
    assert dash["kpis"]["findings"] >= 5 and dash["kpis"]["scans_completed"] >= 3
    actions = {a["action"] for a in owner.get(f"/orgs/{org}/audit-logs?limit=500").json()["items"]}
    for expected in ("asset.created", "asset.verified", "scan.started", "scan.completed", "finding.created",
                     "finding.verified", "finding.assigned", "remediation.submitted", "remediation.approved",
                     "finding.resolved", "finding.reopened", "evidence.accessed", "report.generated"):
        assert expected in actions, expected
    assert owner.get(f"/orgs/{org}/audit-logs/verify-chain").json()["valid"]
    assert owner.get(f"/orgs/{org}/notifications").json()


def test_scan_stops_at_captcha(client, demo_shop):
    import server as shop

    shop.ROUTES["/captcha"] = lambda: shop.page("Check", "<h1>Please verify you are human</h1><p>captcha</p>")
    owner = register(client, "Captcha")
    org = make_org(owner, "Bot Wall")
    asset = owner.post(f"/orgs/{org}/assets", {"name": "s", "asset_type": "landing_page", "base_url": demo_shop["url"]}).json()
    demo_shop["state"]["token"] = asset["verification"]["token"]
    owner.post(f"/orgs/{org}/assets/{asset['id']}/verification/check", {"method": "meta_tag"})
    r = owner.post(f"/orgs/{org}/scans", {"asset_id": asset["id"], "target_urls": [demo_shop["url"] + "/captcha"]})
    scan = owner.get(f"/orgs/{org}/scans/{r.json()['id']}").json()
    assert scan["state"] == "needs_manual_intervention" and scan["failure_code"] == "bot_protection"


def test_ssrf_guard_blocks_private_targets(monkeypatch):
    from app.core.config import get_settings
    from app.scanner.ssrf import BlockedTarget, check_url

    monkeypatch.setattr(get_settings(), "allow_private_targets", False)
    for url in ("http://169.254.169.254/latest/meta-data/", "http://127.0.0.1:5432/", "http://localhost/",
                "file:///etc/passwd", "http://10.0.0.5/"):
        try:
            check_url(url)
            raise AssertionError(f"not blocked: {url}")
        except BlockedTarget:
            pass
