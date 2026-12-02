"""Marketplace connectors. Only permitted methods are implemented:

- official_api: the seller's own credentials for the marketplace's documented seller/admin API
- manual_evidence: customer-uploaded screenshots/PDFs (Module 8 upload endpoint)
- authorised_public_inspection: browser scans of public pages, only after a platform admin has approved
  a signed authorisation; scans stop at CAPTCHAs and bot protection.

Endpoints below follow each provider's public documentation as understood at build time; each connector
marks `docs_verified=False` where the contract must be re-checked against the partner portal before
production use. DarkGuard never scrapes behind logins, bypasses CAPTCHAs or exceeds published rate limits.
"""
import time
from dataclasses import dataclass, field

import httpx


class ConnectorError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class Listing:
    external_id: str
    title: str
    description: str | None = None
    price: float | None = None
    mrp: float | None = None
    url: str | None = None
    controlled_by: str = "seller"
    raw: dict = field(default_factory=dict)


class Connector:
    marketplace = "base"
    label = "Base"
    methods = ("official_api",)
    settings_fields: tuple[str, ...] = ()
    secret_fields: tuple[str, ...] = ()
    docs_verified = False
    rate_limit_per_sec = 1.0

    def __init__(self, settings: dict, credentials: dict, http: httpx.Client | None = None):
        self.settings, self.credentials = settings, credentials
        self.http = http or httpx.Client(timeout=30)
        self.calls = 0
        self._last = 0.0

    def _throttle(self):
        wait = 1.0 / self.rate_limit_per_sec - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        self.calls += 1

    def _req(self, method: str, url: str, **kw) -> httpx.Response:
        self._throttle()
        try:
            r = self.http.request(method, url, **kw)
        except httpx.HTTPError as e:
            raise ConnectorError("connection_error", f"{type(e).__name__} calling {url.split('?')[0]}") from e
        if r.status_code in (401, 403):
            raise ConnectorError("auth_failed", f"{self.label} rejected the credentials (HTTP {r.status_code})")
        if r.status_code == 429:
            raise ConnectorError("rate_limited", f"{self.label} rate limit reached; retry later")
        if r.status_code >= 400:
            raise ConnectorError("api_error", f"{self.label} returned HTTP {r.status_code}: {r.text[:200]}")
        return r

    def require(self, *names, secrets=False):
        src = self.credentials if secrets else self.settings
        missing = [n for n in names if not src.get(n)]
        if missing:
            raise ConnectorError("missing_settings", f"missing {'credentials' if secrets else 'settings'}: {missing}")

    def test(self) -> str:
        raise NotImplementedError

    def listings(self, limit: int = 100) -> list[Listing]:
        raise NotImplementedError


class ShopifyConnector(Connector):
    marketplace, label = "shopify", "Shopify"
    settings_fields, secret_fields = ("shop_domain", "api_version"), ("access_token",)
    docs_verified = True
    rate_limit_per_sec = 2.0

    def _gql(self, query: str, variables: dict | None = None) -> dict:
        self.require("shop_domain")
        self.require("access_token", secrets=True)
        version = self.settings.get("api_version") or "2025-01"
        url = f"https://{self.settings['shop_domain']}/admin/api/{version}/graphql.json"
        r = self._req("POST", url, json={"query": query, "variables": variables or {}},
                      headers={"X-Shopify-Access-Token": self.credentials["access_token"]})
        body = r.json()
        if body.get("errors"):
            raise ConnectorError("api_error", f"Shopify GraphQL error: {str(body['errors'])[:200]}")
        return body["data"]

    def test(self) -> str:
        return "connected to " + self._gql("{ shop { name } }")["shop"]["name"]

    def listings(self, limit=100) -> list[Listing]:
        q = """query($n:Int!){ products(first:$n){ edges{ node{ id title description onlineStoreUrl
               variants(first:1){ edges{ node{ price compareAtPrice } } } } } } }"""
        data = self._gql(q, {"n": min(limit, 250)})
        out = []
        for e in data["products"]["edges"]:
            n = e["node"]
            v = (n["variants"]["edges"] or [{}])[0].get("node", {})
            out.append(Listing(n["id"], n["title"], n.get("description"), _f(v.get("price")), _f(v.get("compareAtPrice")),
                               n.get("onlineStoreUrl"), "seller", n))
        return out


class WooCommerceConnector(Connector):
    marketplace, label = "woocommerce", "WooCommerce"
    settings_fields, secret_fields = ("site_url",), ("consumer_key", "consumer_secret")
    docs_verified = True

    def _get(self, path: str, **params):
        self.require("site_url")
        self.require("consumer_key", "consumer_secret", secrets=True)
        base = self.settings["site_url"].rstrip("/")
        if not base.startswith("https://"):
            raise ConnectorError("insecure", "WooCommerce site must use HTTPS for API keys")
        return self._req("GET", f"{base}/wp-json/wc/v3/{path}", params=params,
                         auth=(self.credentials["consumer_key"], self.credentials["consumer_secret"])).json()

    def test(self) -> str:
        self._get("products", per_page=1)
        return "connected"

    def listings(self, limit=100):
        return [Listing(str(p["id"]), p["name"], _strip_html(p.get("description")), _f(p.get("price")),
                        _f(p.get("regular_price")), p.get("permalink"), "seller", p)
                for p in self._get("products", per_page=min(limit, 100))]


class AmazonSPAPIConnector(Connector):
    """Amazon Selling Partner API (Amazon.in: EU endpoint, marketplace A21TJRUUN4KGV)."""

    marketplace, label = "amazon_in", "Amazon India (SP-API)"
    settings_fields = ("seller_id", "marketplace_id", "region_endpoint")
    secret_fields = ("lwa_client_id", "lwa_client_secret", "refresh_token")
    rate_limit_per_sec = 0.5

    def _token(self) -> str:
        self.require("lwa_client_id", "lwa_client_secret", "refresh_token", secrets=True)
        r = self._req("POST", "https://api.amazon.com/auth/o2/token", data={
            "grant_type": "refresh_token", "refresh_token": self.credentials["refresh_token"],
            "client_id": self.credentials["lwa_client_id"], "client_secret": self.credentials["lwa_client_secret"]})
        return r.json()["access_token"]

    def _base(self):
        return self.settings.get("region_endpoint") or "https://sellingpartnerapi-eu.amazon.com"

    def test(self) -> str:
        r = self._req("GET", f"{self._base()}/sellers/v1/marketplaceParticipations",
                      headers={"x-amz-access-token": self._token()})
        return f"connected ({len(r.json().get('payload', []))} marketplace participations)"

    def listings(self, limit=100):
        self.require("seller_id")
        mp = self.settings.get("marketplace_id") or "A21TJRUUN4KGV"
        r = self._req("GET", f"{self._base()}/listings/2021-08-01/items/{self.settings['seller_id']}",
                      params={"marketplaceIds": mp, "includedData": "summaries,offers", "pageSize": min(limit, 20)},
                      headers={"x-amz-access-token": self._token()})
        out = []
        for it in r.json().get("items", []):
            summ = (it.get("summaries") or [{}])[0]
            offer = (it.get("offers") or [{}])[0]
            price = _f((offer.get("price") or {}).get("amount"))
            out.append(Listing(it.get("sku", ""), summ.get("itemName", ""), None, price, None, None, "seller", it))
        return out


class FlipkartConnector(Connector):
    """Flipkart Marketplace Seller API (OAuth client credentials; listings by SKU)."""

    marketplace, label = "flipkart", "Flipkart (Seller API)"
    settings_fields = ("sku_ids", "api_base")
    secret_fields = ("app_id", "app_secret")
    rate_limit_per_sec = 0.5

    def _token(self) -> str:
        self.require("app_id", "app_secret", secrets=True)
        base = self.settings.get("api_base") or "https://api.flipkart.net"
        r = self._req("GET", f"{base}/oauth-service/oauth/token",
                      params={"grant_type": "client_credentials", "scope": "Seller_Api"},
                      auth=(self.credentials["app_id"], self.credentials["app_secret"]))
        return r.json()["access_token"]

    def test(self) -> str:
        self._token()
        return "token issued"

    def listings(self, limit=100):
        skus = self.settings.get("sku_ids") or []
        if not skus:
            raise ConnectorError("missing_settings", "add the SKU ids to monitor (Flipkart listings are fetched by SKU)")
        base = self.settings.get("api_base") or "https://api.flipkart.net"
        token = self._token()
        out = []
        for i in range(0, min(len(skus), limit), 10):
            batch = ",".join(skus[i:i + 10])
            r = self._req("GET", f"{base}/sellers/listings/v3/{batch}", headers={"Authorization": f"Bearer {token}"})
            for sku, item in (r.json().get("available") or {}).items():
                price = item.get("price") or {}
                out.append(Listing(sku, item.get("product_title") or sku, None, _f(price.get("selling_price")),
                                   _f(price.get("mrp")), None, "seller", item))
        return out


class ManualOnlyConnector(Connector):
    """Marketplaces without a public seller API we can rely on (e.g. Myntra, Meesho): evidence comes from
    customer uploads, or from authorised public-page scans once a platform admin approves the authorisation."""

    methods = ("manual_evidence", "authorised_public_inspection")
    settings_fields = ("storefront_url",)

    def test(self) -> str:
        return "no API: use manual evidence upload or authorised public inspection"

    def listings(self, limit=100):
        return []


class MyntraConnector(ManualOnlyConnector):
    marketplace, label = "myntra", "Myntra"


class MeeshoConnector(ManualOnlyConnector):
    marketplace, label = "meesho", "Meesho"


CONNECTORS: dict[str, type[Connector]] = {c.marketplace: c for c in (
    ShopifyConnector, WooCommerceConnector, AmazonSPAPIConnector, FlipkartConnector, MyntraConnector, MeeshoConnector)}


def _f(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _strip_html(html: str | None) -> str | None:
    if not html:
        return html
    from bs4 import BeautifulSoup

    return BeautifulSoup(html, "lxml").get_text(" ", strip=True)[:5000]
