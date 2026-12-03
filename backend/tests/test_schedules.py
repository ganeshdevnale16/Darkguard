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
