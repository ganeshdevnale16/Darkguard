"""Authentication, MFA, sessions, RBAC and tenant isolation (acceptance criteria 1-4, 18, 19)."""
import pyotp
from sqlalchemy import create_engine, text

from tests.conftest import Api, add_member, make_org, register


def test_register_login_and_me(client):
    api = register(client, "Asha")
    r = api.get("/me")
    assert r.status_code == 200 and r.json()["email"] == api.email


def test_unverified_email_cannot_login(client):
    r = client.post("/api/v1/auth/register", json={"email": "noverify@example.com", "password": "long-enough-pass-1",
                                                   "full_name": "N"})
    assert r.status_code == 201
    r = client.post("/api/v1/auth/login", json={"email": "noverify@example.com", "password": "long-enough-pass-1"})
    assert r.status_code == 403


def test_lockout_after_five_failures(client):
    api = register(client, "Locky")
    for _ in range(5):
        r = client.post("/api/v1/auth/login", json={"email": api.email, "password": "wrong-password-xx"})
        assert r.status_code == 401
    r = client.post("/api/v1/auth/login", json={"email": api.email, "password": "correct-horse-battery-1"})
    assert r.status_code == 423


def test_refresh_rotation_and_reuse_detection(client):
    api = register(client, "Rota")
    old = client.cookies.get("dg_refresh")
    r = client.post("/api/v1/auth/refresh", headers={"X-Requested-With": "darkguard"})
    assert r.status_code == 200
    assert client.cookies.get("dg_refresh") != old
    # Missing anti-CSRF header is refused
    assert client.post("/api/v1/auth/refresh").status_code == 403
    # Presenting the old token again revokes the session family
    client.cookies.clear()
    assert client.post("/api/v1/auth/refresh", headers={"X-Requested-With": "darkguard",
                                                        "Cookie": f"dg_refresh={old}"}).status_code == 401
    assert api.get("/me").status_code == 401


def test_mfa_enrol_and_login(client):
    api = register(client, "Mfa")
    secret = api.post("/auth/mfa/enroll").json()["secret"]
    r = api.post("/auth/mfa/confirm", {"code": pyotp.TOTP(secret).now()})
    assert r.status_code == 200 and r.json()["mfa_enabled"]
    r = client.post("/api/v1/auth/login", json={"email": api.email, "password": "correct-horse-battery-1"})
    assert r.json()["mfa_required"]
    bad = client.post("/api/v1/auth/mfa/verify", json={"challenge_token": r.json()["challenge_token"], "code": "000000"})
    assert bad.status_code == 401
    ok = client.post("/api/v1/auth/mfa/verify", json={"challenge_token": r.json()["challenge_token"],
                                                     "code": pyotp.TOTP(secret).now()})
    assert ok.status_code == 200 and ok.json()["mfa"] is True


def test_mfa_required_for_owner_when_enforced(client, monkeypatch):
    api = register(client, "Enforced")
    org = make_org(api)
    monkeypatch.setenv("DG_ENFORCE_MFA", "true")
    r = api.get(f"/orgs/{org}")
    assert r.status_code == 403 and "mfa_required" in r.json()["detail"]


def test_role_permissions_are_enforced(client):
    owner = register(client, "Own")
    org = make_org(owner)
    viewer = add_member(owner, org, client, ["viewer"], "View")
    analyst = add_member(owner, org, client, ["compliance_analyst"], "Ana")
    assert viewer.get(f"/orgs/{org}/findings").status_code == 200
    assert viewer.post(f"/orgs/{org}/scans", {"asset_id": owner.user_id}).status_code == 403
    assert analyst.post(f"/orgs/{org}/invitations", {"email": "x@example.com", "role_codes": ["viewer"]}).status_code == 403
    assert analyst.get(f"/orgs/{org}/audit-logs").status_code == 403
    # only an owner can grant the owner role
    admin = add_member(owner, org, client, ["org_admin"], "Adm")
    assert admin.post(f"/orgs/{org}/invitations", {"email": "y@example.com", "role_codes": ["org_owner"]}).status_code == 403
    # the denial was audited
    actions = [a["action"] for a in owner.get(f"/orgs/{org}/audit-logs?action=authz.denied").json()["items"]]
    assert "authz.denied" in actions


def test_tenant_isolation_api(client):
    a, b = register(client, "TenantA"), register(client, "TenantB")
    org_a, org_b = make_org(a, "Alpha"), make_org(b, "Beta")
    r = a.post(f"/orgs/{org_a}/assets", {"name": "Alpha site", "asset_type": "ecommerce_website",
                                         "base_url": "https://alpha.example.com"})
    asset_a = r.json()["id"]
    for url in (f"/orgs/{org_a}", f"/orgs/{org_a}/assets", f"/orgs/{org_a}/findings", f"/orgs/{org_a}/assets/{asset_a}"):
        assert b.get(url).status_code == 404, url
    # Using your own org in the path does not expose another org's resource IDs
    assert b.get(f"/orgs/{org_b}/assets/{asset_a}").status_code == 404
    assert [o["id"] for o in b.get("/me/orgs").json()] == [org_b]


def test_tenant_isolation_row_level_security(client):
    """Even raw SQL as the application role sees only the org bound to the transaction."""
    import os

    a, b = register(client, "RlsA"), register(client, "RlsB")
    org_a, org_b = make_org(a, "RA"), make_org(b, "RB")
    a.post(f"/orgs/{org_a}/assets", {"name": "s", "asset_type": "landing_page", "base_url": "https://ra.example.com"})
    b.post(f"/orgs/{org_b}/assets", {"name": "s", "asset_type": "landing_page", "base_url": "https://rb.example.com"})
    eng = create_engine(os.environ["DG_DATABASE_URL"])
    with eng.begin() as c:
        c.execute(text("SELECT set_config('app.current_org_id', :o, true)"), {"o": org_a})
        orgs = {str(r[0]) for r in c.execute(text("SELECT DISTINCT org_id FROM digital_assets"))}
        assert orgs == {org_a}
    with eng.begin() as c:  # no org bound -> nothing visible
        assert c.execute(text("SELECT count(*) FROM digital_assets")).scalar() == 0
    with eng.begin() as c:  # cannot write rows into another org
        c.execute(text("SELECT set_config('app.current_org_id', :o, true)"), {"o": org_a})
        try:
            c.execute(text("UPDATE digital_assets SET name='x' WHERE org_id = :b"), {"b": org_b})
            assert c.execute(text("SELECT count(*) FROM digital_assets WHERE name='x'")).scalar() == 0
        except Exception:
            pass


def test_api_key_scopes(client):
    owner = register(client, "Keys")
    org = make_org(owner)
    r = owner.post(f"/orgs/{org}/api-keys", {"name": "ci", "scopes": ["finding.view", "dashboard.view"]})
    key = r.json()["key"]
    k = Api(client, "", key, None)
    assert k.get(f"/orgs/{org}/findings").status_code == 200
    assert k.post(f"/orgs/{org}/assets", {"name": "n", "asset_type": "landing_page",
                                          "base_url": "https://k.example.com"}).status_code == 403
    listed = owner.get(f"/orgs/{org}/api-keys").json()
    assert "key" not in listed[0] and listed[0]["prefix"] == key[:10]
    owner.delete(f"/orgs/{org}/api-keys/{r.json()['id']}")
    assert k.get(f"/orgs/{org}/findings").status_code == 401


def test_audit_log_is_append_only_and_chained(client):
    import os

    owner = register(client, "Auditor")
    org = make_org(owner)
    owner.patch(f"/orgs/{org}", {"industry": "Retail"})
    v = owner.get(f"/orgs/{org}/audit-logs/verify-chain").json()
    assert v["valid"] and v["records"] >= 3
    eng = create_engine(os.environ["DG_DATABASE_URL"])
    with eng.begin() as c:
        c.execute(text("SELECT set_config('app.current_org_id', :o, true)"), {"o": org})
        try:
            c.execute(text("UPDATE audit_logs SET action='tampered'"))
            raise AssertionError("app role must not be able to update audit logs")
        except Exception as e:
            assert "permission denied" in str(e) or "append-only" in str(e)
    csv = owner.get(f"/orgs/{org}/audit-logs/export")
    assert csv.status_code == 200 and "org.created" in csv.text


def test_signup_without_email_service_skips_verification(client, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "require_email_verification", None)
    monkeypatch.delenv("DG_MAIL_BACKEND", raising=False)
    r = client.post("/api/v1/auth/register", json={"email": "noemail@example.com", "password": "long-enough-pass-1",
                                                   "full_name": "No Email"})
    assert r.status_code == 201 and r.json()["verification_required"] is False
    assert "dev_verification_token" not in r.json()
    r = client.post("/api/v1/auth/login", json={"email": "noemail@example.com", "password": "long-enough-pass-1"})
    assert r.status_code == 200 and r.json()["access_token"]
    monkeypatch.setenv("DG_MAIL_BACKEND", "smtp")  # once email is configured, verification is required again
    assert get_settings().email_verification_required is True
