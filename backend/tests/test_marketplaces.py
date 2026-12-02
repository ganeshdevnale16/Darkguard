"""Marketplace connectors against mocked HTTP APIs (no real credentials or network)."""
import json

import httpx

from app.marketplaces import connectors as mk
from tests.conftest import make_org, register


def shopify_transport(request: httpx.Request) -> httpx.Response:
    assert request.headers["X-Shopify-Access-Token"] == "shpat_test"
    assert request.url.path == "/admin/api/2025-01/graphql.json"
    q = json.loads(request.content)["query"]
    if "shop" in q and "products" not in q:
        return httpx.Response(200, json={"data": {"shop": {"name": "Demo Store"}}})
    node = {"id": "gid://shopify/Product/1", "title": "Running Shoes - Hurry, only 2 left! Selling fast",
            "description": "Limited stock. 30 people are viewing this.", "onlineStoreUrl": "https://demo.myshopify.com/p/1",
            "variants": {"edges": [{"node": {"price": "2499.00", "compareAtPrice": "3999.00"}}]}}
    return httpx.Response(200, json={"data": {"products": {"edges": [{"node": node}]}}})


def test_shopify_connector_parses_listings():
    c = mk.ShopifyConnector({"shop_domain": "demo.myshopify.com"}, {"access_token": "shpat_test"},
                            http=httpx.Client(transport=httpx.MockTransport(shopify_transport)))
    c.rate_limit_per_sec = 1000
    assert c.test() == "connected to Demo Store"
    items = c.listings()
    assert items[0].price == 2499.0 and items[0].mrp == 3999.0 and items[0].controlled_by == "seller"


def test_woocommerce_requires_https_and_parses():
    def t(req):
        assert req.headers["authorization"].startswith("Basic ")
        return httpx.Response(200, json=[{"id": 7, "name": "Mug", "description": "<p>Nice</p>", "price": "299",
                                          "regular_price": "399", "permalink": "https://shop.example/mug"}])

    c = mk.WooCommerceConnector({"site_url": "http://shop.example"}, {"consumer_key": "ck", "consumer_secret": "cs"},
                                http=httpx.Client(transport=httpx.MockTransport(t)))
    try:
        c.listings()
        raise AssertionError("http must be refused")
    except mk.ConnectorError as e:
        assert e.code == "insecure"
    c.settings["site_url"] = "https://shop.example"
    c.rate_limit_per_sec = 1000
    item = c.listings()[0]
    assert item.title == "Mug" and item.description == "Nice" and item.price == 299.0


def test_amazon_sp_api_token_exchange_and_listings():
    seen = []

    def t(req):
        seen.append(str(req.url))
        if req.url.host == "api.amazon.com":
            assert b"grant_type=refresh_token" in req.content
            return httpx.Response(200, json={"access_token": "Atza|x"})
        assert req.headers["x-amz-access-token"] == "Atza|x"
        return httpx.Response(200, json={"items": [{"sku": "SKU1", "summaries": [{"itemName": "Kettle"}],
                                                    "offers": [{"price": {"amount": "1299.0"}}]}]})

    c = mk.AmazonSPAPIConnector({"seller_id": "A1"}, {"lwa_client_id": "id", "lwa_client_secret": "s", "refresh_token": "r"},
                                http=httpx.Client(transport=httpx.MockTransport(t)))
    c.rate_limit_per_sec = 1000
    item = c.listings()[0]
    assert item.external_id == "SKU1" and item.price == 1299.0
    assert any("marketplaceIds=A21TJRUUN4KGV" in u for u in seen)


def test_auth_failure_is_reported():
    c = mk.FlipkartConnector({}, {"app_id": "a", "app_secret": "b"},
                             http=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(401))))
    c.rate_limit_per_sec = 1000
    try:
        c.test()
        raise AssertionError
    except mk.ConnectorError as e:
        assert e.code == "auth_failed"


def test_manual_only_marketplaces_have_no_api():
    assert mk.MyntraConnector.methods == ("manual_evidence", "authorised_public_inspection")
    assert mk.MeeshoConnector({}, {}).listings() == []


def test_connection_api_sync_creates_listings_and_findings(client, monkeypatch):
    owner = register(client, "Seller")
    org = make_org(owner, "Seller Co")
    real = mk.ShopifyConnector.__init__

    def patched(self, settings, credentials, http=None):
        real(self, settings, credentials, http=httpx.Client(transport=httpx.MockTransport(shopify_transport)))
        self.rate_limit_per_sec = 1000

    monkeypatch.setattr(mk.ShopifyConnector, "__init__", patched)
    cat = owner.get("/marketplaces").json()
    assert {c["marketplace"] for c in cat} >= {"amazon_in", "flipkart", "shopify", "woocommerce", "myntra", "meesho"}
    assert owner.post(f"/orgs/{org}/marketplace-connections", {"marketplace": "myntra", "display_name": "M",
                                                               "integration_method": "official_api"}).status_code == 422
    r = owner.post(f"/orgs/{org}/marketplace-connections", {
        "marketplace": "shopify", "display_name": "Demo Store", "settings": {"shop_domain": "demo.myshopify.com"},
        "credentials": {"access_token": "shpat_test"}})
    assert r.status_code == 201 and "shpat" not in r.text
    cid = r.json()["id"]
    assert owner.post(f"/orgs/{org}/marketplace-connections/{cid}/sync").status_code == 409  # test first
    assert owner.post(f"/orgs/{org}/marketplace-connections/{cid}/test").json()["ok"]
    res = owner.post(f"/orgs/{org}/marketplace-connections/{cid}/sync").json()
    assert res["synced"] == 1 and res["detections"] == 1
    listings = owner.get(f"/orgs/{org}/marketplace-connections/{cid}/listings").json()
    assert listings[0]["mrp"] == 3999.0
    f = owner.get(f"/orgs/{org}/findings?category=FALSE_URGENCY").json()["items"][0]
    assert f["marketplace"] == "shopify" and f["controlled_by"] == "seller"
