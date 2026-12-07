"""Sample marketplace listings of the demo workspace (DeskNest products), with a preview image per listing.

Images are generated once by `python -m app.demo.listings` (needs Playwright) and stored under fixture/listings.
They are neutral listing previews labelled as demo data: no marketplace logos or branding."""
from pathlib import Path

DIR = Path(__file__).parent / "fixture" / "listings"

MARKETS = {
    "amazon_in": ("Amazon India seller account (demo data)", "Amazon.in", "official_api"),
    "flipkart": ("Flipkart seller account (demo data)", "Flipkart", "official_api"),
    "meesho": ("Meesho supplier account (demo data)", "Meesho", "manual_evidence"),
    "myntra": ("Myntra seller account (demo data)", "Myntra", "manual_evidence"),
}

# market, external_id, title, price, mrp, description, details, illustration
ITEMS = [
    ("amazon_in", "B0DESK0001", "DeskNest ErgoLift Aluminium Laptop Stand, Adjustable Height, 10-17 inch", 1499, 3499,
     "Hurry! Only 2 left in stock. Deal ends tonight, order now before it's gone. Anodised aluminium, foldable.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "stand"),
    ("amazon_in", "B0DESK0002", "DeskNest 7-in-1 USB-C Docking Hub with 4K HDMI and 100W PD", 2799, 4499,
     "Seven ports: 4K HDMI, 3 x USB-A, SD, microSD, 100 W power delivery. 1-year warranty.",
     {"Net quantity": "1 N", "Country of origin": "China"}, "hub"),
    ("flipkart", "DNSTAND02", "DeskNest DualView Monitor and Laptop Riser", 2299, 3999,
     "Selling fast! 48 people bought this in the last hour. Offer ends in 00:09:59. +₹49 Protect Promise Fee.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "riser"),
    ("flipkart", "DNSLEEVE1", "DeskNest ShieldPro 15.6 inch Laptop Sleeve", 899, 1499,
     "Water-resistant neoprene sleeve with accessory pocket.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "sleeve"),
    ("meesho", "MSH-77812", "DeskNest Foldable Laptop Stand (Supplier pack)", 749, 1299,
     "Limited stock! Only 3 left. Price going up tomorrow. ₹49 extra charges for Cash on Delivery.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "stand"),
    # --- more demo SKUs per marketplace: a mix of clean listings and potential dark patterns (demo data only)
    ("amazon_in", "B0DESK0003", "DeskNest Wireless Vertical Ergonomic Mouse, 2.4 GHz + Bluetooth", 1199, 1999,
     "Rechargeable vertical mouse with three DPI levels and silent clicks. 1-year warranty.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "China"}, "mouse"),
    ("amazon_in", "B0DESK0004", "DeskNest LED Desk Lamp with 15W Wireless Charger", 1899, 3499,
     "Lightning deal ends in 02:14:09! Only 4 left in stock. Five colour modes, USB-C powered.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "China"}, "lamp"),
    ("amazon_in", "B0DESK0005", "DeskNest Cable Management Kit, 120 Pieces", 499, 899,
     "Clips, sleeves and ties for a tidy desk. +₹79 installation fee applies on every order.",
     {"Net quantity": "120 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "kit"),
    ("amazon_in", "B0DESK0006", "DeskNest Memory-Foam Keyboard and Mouse Wrist Rest Set", 649, 999,
     "Breathable cover, non-slip base. Add 2-year protection? No thanks, I prefer paying full price for repairs.",
     {"Net quantity": "2 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "mat"),
    ("amazon_in", "B0DESK0007", "DeskNest Single Monitor Arm, Gas Spring, 17-32 inch", 3299, 5999,
     "Hurry, deal ends tonight! VESA 75/100, holds 2-9 kg, cable channel included.",
     {"Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "China"}, "riser"),
    ("flipkart", "DNMOUSE03", "DeskNest SilentClick Wireless Mouse", 549, 999,
     "Only 1 left! 112 people are viewing this right now. 18-month battery life.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "mouse"),
    ("flipkart", "DNHUB04", "DeskNest 4-Port USB 3.0 Hub", 699, 1199,
     "Four USB 3.0 ports, 5 Gbps, aluminium body. 1-year warranty.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune"}, "hub"),
    ("flipkart", "DNLAMP05", "DeskNest Clamp-On Architect Desk Lamp", 1299, 2199,
     "Adjustable arm, warm and cool light. ₹99 handling charges and ₹40 packaging fee apply at checkout.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "lamp"),
    ("flipkart", "DNMAT06", "DeskNest XL Desk Mat, Vegan Leather, 90 x 40 cm", 799, 1299,
     "Spill-resistant surface, stitched edges. Add a cleaning kit at 40% off? No thanks, I don't want to save money.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "mat"),
    ("flipkart", "DNFOOT07", "DeskNest Adjustable Tilt Footrest", 1499, 2499,
     "Deal ends in 00:04:59. Hurry, last chance! Textured surface, three height levels.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "riser"),
    ("meesho", "MSH-77813", "DeskNest Foldable Mobile Stand (Pack of 2)", 199, 499,
     "Adjustable angle, fits phones and small tablets.", {"Net quantity": "2 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "stand"),
    ("meesho", "MSH-77814", "DeskNest Laptop Cooling Pad, 5 Fans", 649, 1199,
     "Selling fast! Only 5 left. ₹30 platform fee extra on prepaid orders.", {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "hub"),
    ("meesho", "MSH-77815", "DeskNest 3-Tier Desk Organiser", 349, 699,
     "Mesh metal organiser with drawer. Get it insured? No, I'd rather risk it and stay unprotected.", {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "kit"),
    ("meesho", "MSH-77816", "DeskNest Wooden Monitor Riser", 549, 999,
     "Solid wood, holds up to 20 kg. ₹59 delivery charges extra.", {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune"}, "riser"),
    ("meesho", "MSH-77817", "DeskNest Keyboard Wrist Pad", 249, 499,
     "Hurry! Price going up tomorrow. 23 people bought this in the last hour.", {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "mat"),
    ("myntra", "MYN-DN-101", "DeskNest Commuter Laptop Backpack, 15.6 inch", 1799, 3999,
     "Hurry! Only 3 left. Offer ends today. Water-resistant, USB charging port.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "bag"),
    ("myntra", "MYN-DN-102", "DeskNest Slim Laptop Messenger Bag", 1499, 2999,
     "Padded laptop compartment, adjustable strap.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "bag"),
    ("myntra", "MYN-DN-103", "DeskNest Canvas Tote with Laptop Sleeve", 999, 1999,
     "Cotton canvas, fits 14 inch laptops. ₹99 convenience fee applies on this order.",
     {"Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "bag"),
    ("myntra", "MYN-DN-104", "DeskNest Tech Pouch Organiser", 599, 1099,
     "Elastic loops for cables and chargers. Add gift wrap? No thanks, I'm not interested in saving.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "sleeve"),
    ("myntra", "MYN-DN-105", "DeskNest Rolling Laptop Trolley Bag", 3499, 6999,
     "Selling fast! 52 people bought this today. ₹149 platform fee + ₹50 packaging charges.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "China"}, "bag"),
    ("myntra", "MYN-DN-106", "DeskNest Neoprene Laptop Sleeve, 14 inch", 699, 1199,
     "Shock-absorbing neoprene with zip pocket.",
     {"Net quantity": "1 N", "Manufacturer": "DeskNest Retail Pvt Ltd, Pune", "Country of origin": "India"}, "sleeve"),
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
    "mouse": '<path d="M110 20 C150 20 160 60 160 85 C160 115 140 130 110 130 C80 130 60 115 60 85 C60 60 70 20 110 20 Z" '
             'fill="#5b6576"/><line x1="110" y1="22" x2="110" y2="65" stroke="#d7dce5" stroke-width="3"/>',
    "lamp": '<rect x="70" y="120" width="80" height="12" rx="4" fill="#5b6576"/><path d="M110 120 L95 60 L140 30" '
            'stroke="#8a97ab" stroke-width="6" fill="none"/><path d="M130 22 L175 40 L160 60 Z" fill="#c6a45c"/>',
    "kit": '<g fill="#8a97ab"><rect x="40" y="40" width="40" height="40" rx="8"/><rect x="90" y="40" width="40" '
           'height="40" rx="8"/><rect x="140" y="40" width="40" height="40" rx="8"/></g><path d="M40 105 C80 90 140 120 '
           '180 100" stroke="#5b6576" stroke-width="6" fill="none"/>',
    "mat": '<rect x="25" y="45" width="170" height="60" rx="10" fill="#2f4f6f"/><rect x="150" y="60" width="30" '
           'height="30" rx="6" fill="#6f8fb0"/>',
    "bag": '<rect x="55" y="40" width="110" height="90" rx="16" fill="#3e6489"/><path d="M85 40 C85 15 135 15 135 40" '
           'stroke="#2f4f6f" stroke-width="8" fill="none"/><rect x="75" y="80" width="70" height="30" rx="6" fill="#6f8fb0"/>',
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
