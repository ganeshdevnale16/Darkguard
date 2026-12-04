"""Test setup: a dedicated Postgres database (with the real RLS migration), the demo shop on a free port,
and helpers to register users and organisations through the public API."""
import os
import socket
import subprocess
import sys
import tempfile
import threading
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PG = os.environ.get("DG_TEST_PG", "postgresql+psycopg://{user}:{pw}@localhost:5432/darkguard_test")
os.environ.update({
    "DG_ENV": "test",
    "DG_DATABASE_URL": PG.format(user="darkguard_app", pw="darkguard_app"),
    "DG_DATABASE_OWNER_URL": PG.format(user="darkguard_owner", pw="darkguard_owner"),
    "DG_DATABASE_SYSTEM_URL": PG.format(user="darkguard_system", pw="darkguard_system"),
    "DG_EVIDENCE_DIR": tempfile.mkdtemp(prefix="dg-evidence-"),
    "DG_ALLOW_PRIVATE_TARGETS": "true",
    "DG_REQUIRE_EMAIL_VERIFICATION": "true",
    "DG_CHROMIUM_PATH": os.environ.get("DG_CHROMIUM_PATH", "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"),
})
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "demo-shop"))


def _psql(sql: str, db="postgres"):
    subprocess.run(["psql", "-h", "localhost", "-U", "postgres", "-d", db, "-v", "ON_ERROR_STOP=1", "-qc", sql],
                   check=True, capture_output=True)


@pytest.fixture(scope="session", autouse=True)
def database():
    subprocess.run([str(ROOT / "scripts/bootstrap_db.sh"), "darkguard_test"], check=True, capture_output=True,
                   env={**os.environ, "PGHOST": "localhost", "PGUSER": "postgres"})
    _psql("DROP SCHEMA public CASCADE; CREATE SCHEMA public AUTHORIZATION darkguard_owner;", db="darkguard_test")
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, check=True, capture_output=True)
    yield


@pytest.fixture(scope="session")
def demo_shop():
    import server as shop

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = shop.serve(port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield {"url": f"http://localhost:{port}", "state": shop.STATE}
    srv.shutdown()


@pytest.fixture(scope="session")
def client(database):
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


class Api:
    """Thin helper around TestClient for one signed-in user."""

    def __init__(self, client, email, token, user_id, totp=None):
        self.c, self.email, self.token, self.user_id, self.totp = client, email, token, user_id, totp

    def h(self, extra=None):
        return {"Authorization": f"Bearer {self.token}", **(extra or {})}

    def get(self, url, **kw):
        return self.c.get("/api/v1" + url, headers=self.h(), **kw)

    def post(self, url, json=None, **kw):
        return self.c.post("/api/v1" + url, json=json, headers=self.h(), **kw)

    def patch(self, url, json=None):
        return self.c.patch("/api/v1" + url, json=json, headers=self.h())

    def put(self, url, json=None):
        return self.c.put("/api/v1" + url, json=json, headers=self.h())

    def delete(self, url):
        return self.c.delete("/api/v1" + url, headers=self.h())


def register(client, name="User", password="correct-horse-battery-1") -> Api:
    email = f"{name.lower().replace(' ', '.')}.{uuid.uuid4().hex[:8]}@example.com"
    r = client.post("/api/v1/auth/register", json={"email": email, "password": password, "full_name": name})
    assert r.status_code == 201, r.text
    client.post("/api/v1/auth/verify-email", json={"token": r.json()["dev_verification_token"]})
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return Api(client, email, r.json()["access_token"], r.json()["user"]["id"])


def make_org(api: Api, name="Acme Retail") -> str:
    r = api.post("/orgs", {"name": name, "legal_name": f"{name} Private Limited", "org_type": "ecommerce_seller",
                           "country": "IN", "gstin": "27AAPFU0939F1ZV"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def add_member(owner: Api, org_id: str, client, roles: list[str], name="Member") -> Api:
    member = register(client, name)
    r = owner.post(f"/orgs/{org_id}/invitations", {"email": member.email, "role_codes": roles})
    assert r.status_code == 201, r.text
    r = member.post("/invitations/accept", {"token": r.json()["dev_invitation_token"]})
    assert r.status_code == 200, r.text
    return member


@pytest.fixture
def owner(client):
    return register(client, "Owner")

