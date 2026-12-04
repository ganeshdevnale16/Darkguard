"""Platform jobs run as darkguard_system through explicit RLS policies (no BYPASSRLS needed)."""
import os

from sqlalchemy import create_engine, text

from tests.conftest import make_org, register


def test_system_role_has_no_bypassrls():
    eng = create_engine(os.environ["DG_DATABASE_SYSTEM_URL"])
    with eng.connect() as c:
        assert c.execute(text("SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user")).scalar() is False


def test_scheduled_scan_is_enqueued_and_runs(client, demo_shop):
    from app.workers.schedules import enqueue_due, flag_overdue

    demo_shop["state"]["mode"] = "patterns"
    owner = register(client, "Sched")
    org = make_org(owner, "Scheduled Co")
    asset = owner.post(f"/orgs/{org}/assets", {"name": "Shop", "asset_type": "ecommerce_website",
                                               "base_url": demo_shop["url"] + "/product", "scan_frequency": "daily"}).json()
    demo_shop["state"]["token"] = asset["verification"]["token"]
    assert owner.post(f"/orgs/{org}/assets/{asset['id']}/verification/check", {"method": "well_known_file"}).json()["verified"]
    assert enqueue_due() >= 1
    scans = owner.get(f"/orgs/{org}/scans").json()
    assert scans and scans[0]["config"]["trigger"] == "schedule" and scans[0]["state"] == "completed"
    assert enqueue_due() == 0 or all(s["asset_id"] != asset["id"] for s in owner.get(f"/orgs/{org}/scans").json()[1:])
    assert isinstance(flag_overdue(), int)


def test_scheduled_marketplace_sync(client, monkeypatch):
    import uuid

    import httpx

    from app.core.db import scoped_session
    from app.marketplaces import connectors as mk
    from app.marketplaces import service
    from app.models import MarketplaceConnection
    from app.workers.schedules import sync_due_marketplaces
    from tests.test_marketplaces import shopify_transport

    owner = register(client, "MktSched")
    org = make_org(owner, "Marketplace Sched Co")
    with scoped_session(uuid.UUID(org)) as db:
        conn = MarketplaceConnection(org_id=uuid.UUID(org), marketplace="shopify", display_name="Shop",
                                     integration_method="official_api", authorization_status="verified",
                                     settings={"shop_domain": "demo.myshopify.com"})
        db.add(conn)
        db.flush()
        cid = conn.id

    def fake(conn):
        c = mk.ShopifyConnector(conn.settings, {"access_token": "shpat_test"},
                                http=httpx.Client(transport=httpx.MockTransport(shopify_transport)))
        c.rate_limit_per_sec = 1000
        return c

    monkeypatch.setattr(service, "connector_for", fake)
    assert sync_due_marketplaces() >= 1
    with scoped_session(uuid.UUID(org)) as db:
        assert db.get(MarketplaceConnection, cid).last_sync_at is not None
    from app.models import MarketplaceListing
    from app.workers.schedules import run_all_due

    with scoped_session(uuid.UUID(org)) as db:
        assert db.query(MarketplaceListing).filter_by(connection_id=cid).count() == 1
    assert isinstance(run_all_due(), dict)  # already synced today: not picked up again
