"""Sample marketplace listings of the demo workspace (DeskNest products), with a preview image per listing.

Images are generated once by `python -m app.demo.listings` (needs Playwright) and stored under fixture/listings.
They are neutral listing previews labelled as demo data: no marketplace logos or branding."""
from pathlib import Path

DIR = Path(__file__).parent / "fixture" / "listings"

MARKETS = {
    "amazon_in": ("Amazon India seller account (demo data)", "Amazon.in", "official_api"),
    "flipkart": ("Flipkart seller account (demo data)", "Flipkart", "official_api"),
    "meesho": ("Meesho supplier account (demo data)", "Meesho", "manual_evidence"),
}

# market, external_id, title, price, mrp, description, details, illustration
ITEMS = [
    ("amazon_in", "B0DESK0001", "DeskNest ErgoLift Aluminium Laptop Stand, Adjustable Height, 10-17 inch", 1499, 2999,
     "Hurry! Only 2 left in stock. Deal ends tonight, order now before it's gone. Anodised aluminium, foldable.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "China"}, "stand"),
    ("amazon_in", "B0DESK0002", "DeskNest 7-in-1 USB-C Docking Hub with 4K HDMI and 100W PD", 2799, 4499,
     "Seven ports: 4K HDMI, 3 x USB-A, SD, microSD, 100 W power delivery. 1-year warranty.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "China"}, "hub"),
    ("flipkart", "DNSTAND02", "DeskNest DualView Monitor and Laptop Riser", 2299, 3999,
     "Selling fast! 48 people bought this in the last hour. Offer ends in 00:09:59. +₹49 Protect Promise Fee.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "riser"),
    ("flipkart", "DNSLEEVE1", "DeskNest ShieldPro 15.6 inch Laptop Sleeve", 899, 1499,
     "Water-resistant neoprene sleeve with accessory pocket.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "sleeve"),
    ("meesho", "MSH-77812", "DeskNest Foldable Laptop Stand (Supplier pack)", 749, 1299,
     "Limited stock! Only 3 left. Price going up tomorrow. ₹49 extra charges for Cash on Delivery.",
     {"Net quantity": "1 N"}, "stand"),
]

ART = {
    "stand": '<rect x="40" y="20" width="140" height="80" rx="6" fill="#cfd6e2"/><rect x="48" y="28" width="124" '
             'height="64" rx="3" fill="#eef1f6"/><path d="M70 100 L95 130 M150 100 L125 130" stroke="#8a97ab" '
             'stroke-width="8" stroke-linecap="round"/><rect x="80" y="126" width="60" height="8" rx="4" fill="#8a97ab"/>',
    "hub": '<rect x="40" y="50" width="140" height="44" rx="12" fill="#5b6576"/><g fill="#d7dce5"><rect x="56" y="66" '
           'width="16" height="10" rx="2"/><rect x="80" y="66" width="16" height="10" rx="2"/><rect x="104" y="66" '
           'width="16" height="10" rx="2"/><rect x="128" y="66" width="20" height="10" rx="2"/></g><path d="M180 72 '
           'C205 72 205 110 215 110" stroke="#5b6576" stroke-width="6" fill="none"/>',
    "riser": '<rect x="30" y="30" width="160" height="70" rx="6" fill="#cfd6e2"/><rect x="38" y="38" width="144" '
             'height="54" rx="3" fill="#eef1f6"/><rect x="20" y="104" width="180" height="12" rx="4" fill="#8a97ab"/>'
             '<rect x="34" y="116" width="10" height="16" fill="#8a97ab"/><rect x="176" y="116" width="10" height="16" '
             'fill="#8a97ab"/>',
    "sleeve": '<rect x="35" y="30" width="150" height="96" rx="14" fill="#2f4f6f"/><rect x="55" y="44" width="110" '
              'height="6" rx="3" fill="#6f8fb0"/><rect x="70" y="80" width="80" height="34" rx="6" fill="#3e6489"/>',
}


def as_listings(market: str) -> list:
    from app.marketplaces.connectors import Listing

    out = []
    for it in ITEMS:
        market_, ext, title, price, mrp, desc, details, _art = it
        if market_ == market:
            out.append(Listing(ext, title, desc, float(price), float(mrp), f"{market}://listing/{ext}", "seller",
                               {"demo": True, "brand": "DeskNest", "details": details, "page_text": page_text(it)}))
    return out


def for_url(url: str):
    """Demo listing that stands in for a marketplace link in Quick Check (None for other sites)."""
    host = url.lower()
    for key, market in (("amazon.", "amazon_in"), ("flipkart.", "flipkart"), ("meesho.", "meesho")):
        if key in host:
            return next(it for it in ITEMS if it[0] == market)
    return None


def image_path(external_id: str) -> Path:
    return DIR / f"{external_id}.png"


def page_text(item) -> str:
    market, ext, title, price, mrp, desc, details, _ = item
    rows = " ".join(f"{k}: {v}." for k, v in details.items())
    return (f"{title} Sold by DeskNest Retail ₹{price:,} M.R.P.: ₹{mrp:,} (Inclusive of all taxes) {desc} "
            f"Product details {rows} Listing ID {ext}. 7-day replacement policy.")


def _html(item) -> str:
    market, ext, title, price, mrp, desc, details, art = item
    rows = "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in details.items())
    return f"""<html><head><meta charset="utf-8"><style>
body{{margin:0;font-family:Arial,Helvetica,sans-serif;background:#fff;color:#1f2937;width:900px}}
.top{{background:#eef2f7;padding:10px 18px;font-size:13px;color:#475569}} .wrap{{display:flex;gap:28px;padding:22px}}
.img{{width:330px;height:300px;background:#f6f7f9;border:1px solid #e5e7eb;display:flex;align-items:center;justify-content:center}}
h1{{font-size:22px;margin:0 0 6px}} .price{{font-size:28px;font-weight:bold;margin:10px 0 2px}}
.mrp{{color:#6b7280;font-size:14px}} .mrp s{{margin-left:4px}} .badge{{display:inline-block;background:#fee2e2;color:#991b1b;
padding:6px 10px;border-radius:4px;font-size:14px;margin:12px 0}} table{{border-collapse:collapse;font-size:13px;margin-top:6px}}
td{{border:1px solid #e5e7eb;padding:5px 10px}} .desc{{font-size:14px;line-height:1.45}}</style></head><body>
<div class="top">{MARKETS[market][1]} listing preview · DEMO DATA · listing {ext}</div>
<div class="wrap"><div class="img"><svg width="290" viewBox="0 0 220 140">{ART[art]}</svg></div><div style="flex:1">
<h1>{title}</h1><div style="font-size:13px;color:#2563eb">Sold by DeskNest Retail</div>
<div class="price">₹{price:,}</div><div class="mrp">M.R.P.:<s>₹{mrp:,}</s> (Inclusive of all taxes)</div>
<div class="badge">{desc.split('.')[0]}.</div><p class="desc">{desc}</p>
<b style="font-size:14px">Product details</b><table>{rows}</table></div></div></body></html>"""


def render_all() -> None:
    from playwright.sync_api import sync_playwright

    DIR.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 900, "height": 420})
        for item in ITEMS:
            pg.set_content(_html(item))
            pg.screenshot(path=str(image_path(item[1])), full_page=True)
        b.close()


if __name__ == "__main__":
    render_all()
