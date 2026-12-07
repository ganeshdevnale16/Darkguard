"""Builds the DeskNest demonstration store into demo-store/public (static HTML for Vercel).

DeskNest is a FICTIONAL laptop-accessories shop made to test DarkGuard AI. It deliberately contains dark
patterns (drip pricing, pre-ticked add-ons, resetting countdowns, confirm-shaming popup, subscription trap)
on the ErgoLift stand journey, and every page says so in its footer. Payment is a TEST MODE screen: nothing is
charged and nothing typed is sent anywhere.

    python demo-store/build.py
"""
from pathlib import Path


OUT = Path(__file__).parent / "public"
# DarkGuard ownership-verification token for the deployed store (public by design; served as a meta tag and file).
TOKEN = "WoQP5PQH2HhxRMeFy9m2rNKC"

CSS = r"""
:root{--ink:#141a26;--ink2:#4a5263;--mute:#8a93a6;--line:#e7e9ef;--bg:#f6f7f9;--brand:#ff6a3d;--brand2:#e5532a;--ok:#167a3a;--warn:#b42318}
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:var(--ink);background:var(--bg);-webkit-font-smoothing:antialiased}
a{color:inherit}img{max-width:100%;height:auto;display:block}.wrap{max-width:1200px;margin:0 auto;padding:0 20px}
.strip{background:var(--ink);color:#e9ecf2;font-size:12.5px;text-align:center;padding:8px;letter-spacing:.2px}
header{background:#fff;border-bottom:1px solid var(--line);position:sticky;top:0;z-index:10}
.nav{display:flex;align-items:center;gap:22px;height:68px}.logo{font-weight:800;font-size:24px;text-decoration:none;letter-spacing:-.6px;display:flex;align-items:center;gap:8px}
.logo i{width:30px;height:30px;border-radius:9px;background:linear-gradient(135deg,var(--brand),var(--brand2));display:inline-block;position:relative}
.logo i:after{content:"";position:absolute;left:7px;right:7px;top:9px;height:4px;border-radius:2px;background:#fff;box-shadow:0 7px 0 #fff}
.logo em{color:var(--brand);font-style:normal}.search{flex:1;display:flex;max-width:520px}.search input{flex:1;border:1px solid var(--line);background:var(--bg);border-radius:12px 0 0 12px;padding:11px 14px;font-size:14px}
.search button{border:0;background:var(--ink);color:#fff;border-radius:0 12px 12px 0;padding:0 16px;font-weight:600}
.icons{display:flex;gap:18px;align-items:center;font-size:14px;margin-left:auto}.icons a{text-decoration:none;color:var(--ink2)}
.cartlink{background:var(--ink);color:#fff!important;padding:9px 16px;border-radius:999px;font-weight:600}
.cats{border-top:1px solid var(--line);background:#fff}.cats .wrap{display:flex;gap:26px;height:44px;align-items:center;font-size:14px;overflow:auto;white-space:nowrap}
.cats a{text-decoration:none;color:var(--ink2)}.cats a:hover{color:var(--ink)}.cats .hot{color:var(--brand2);font-weight:700}
.crumbs{font-size:13px;color:var(--mute);margin:18px 0 0}.crumbs a{text-decoration:none}
.urgency{background:#fff3ec;border:1px solid #ffd3bf;color:#9a3412;padding:12px 16px;border-radius:14px;margin:18px 0;display:flex;gap:12px;align-items:center;flex-wrap:wrap;font-size:14px}
.timer{font-variant-numeric:tabular-nums;font-weight:800;background:#9a3412;color:#fff;padding:3px 10px;border-radius:7px}
.hero{display:grid;grid-template-columns:1.05fr 1fr;gap:40px;align-items:center;padding:28px 0 10px}
.hero h1{font-size:52px;line-height:1.02;margin:10px 0 14px;letter-spacing:-1.6px}.hero p{color:var(--ink2);font-size:18px;line-height:1.55;max-width:520px}
.eyebrow{display:inline-block;font-size:12px;font-weight:700;letter-spacing:1.2px;text-transform:uppercase;color:var(--brand2);background:#fff0e9;border-radius:999px;padding:6px 12px}
.heroimg{border-radius:28px;overflow:hidden;box-shadow:0 30px 60px -30px rgba(20,26,38,.35)}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;background:var(--brand);color:#fff;border:0;border-radius:12px;padding:13px 22px;font-weight:700;text-decoration:none;font-size:15px;cursor:pointer;transition:transform .1s}
.btn:hover{background:var(--brand2)}.btn.dark{background:var(--ink)}.btn.ghost{background:#fff;color:var(--ink);border:1px solid #d6d9e0}.btn.block{width:100%}
.trust{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:30px 0}.trust div{background:#fff;border:1px solid var(--line);border-radius:16px;padding:16px;font-size:13px;color:var(--ink2)}
.trust b{display:block;color:var(--ink);font-size:14px;margin-bottom:2px}
h2.sec{font-size:26px;letter-spacing:-.5px;margin:34px 0 14px;display:flex;justify-content:space-between;align-items:end}h2.sec a{font-size:14px;font-weight:600;color:var(--brand2);text-decoration:none}
.tiles{display:grid;grid-template-columns:repeat(4,1fr);gap:16px}.tile{position:relative;border-radius:18px;overflow:hidden;text-decoration:none;background:#fff;border:1px solid var(--line)}
.tile span{position:absolute;left:14px;bottom:12px;background:#fff;border-radius:999px;padding:6px 12px;font-weight:700;font-size:13px;box-shadow:0 6px 16px rgba(0,0,0,.08)}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:18px;margin:6px 0 30px}
.card{background:#fff;border:1px solid var(--line);border-radius:18px;padding:12px;text-decoration:none;display:flex;flex-direction:column;transition:box-shadow .15s,transform .15s}
.card .img img,.tile img{width:100%;height:100%;object-fit:contain;background:#fff}.tile img{object-fit:cover;aspect-ratio:1}
.gallery .main img{width:100%;aspect-ratio:1;object-fit:contain;background:#fff}.thumbs img{aspect-ratio:1;object-fit:cover}
.card:hover{box-shadow:0 18px 40px -24px rgba(20,26,38,.4);transform:translateY(-2px)}.card .img{border-radius:14px;overflow:hidden;background:#fff;aspect-ratio:1}
.card h3{font-size:15px;margin:10px 4px 4px;line-height:1.3}.card .meta{padding:0 4px 4px}.stars{color:#f5a524;font-size:13px;letter-spacing:1px}.stars small{color:var(--mute);letter-spacing:0;margin-left:4px}
.price{font-weight:800;font-size:18px}.mrp{color:var(--mute);margin-left:6px;font-size:13px}.off{color:var(--ok);font-weight:700;font-size:13px;margin-left:6px}
.badge{display:inline-block;font-size:11px;font-weight:700;background:#e8f7ee;color:var(--ok);border-radius:6px;padding:3px 7px}.badge.hot{background:#fff0e9;color:var(--brand2)}
.stock{color:var(--warn);font-size:12px;font-weight:600;margin-top:4px}
.pdp{display:grid;grid-template-columns:1.05fr 1fr;gap:44px;padding:18px 0 10px}
.gallery .main{background:#fff;border:1px solid var(--line);border-radius:22px;overflow:hidden}.thumbs{display:flex;gap:10px;margin-top:12px}
.thumbs button{border:2px solid transparent;border-radius:12px;padding:0;overflow:hidden;width:84px;cursor:pointer;background:#fff}.thumbs button.on{border-color:var(--brand)}
.pdp h1{font-size:32px;line-height:1.15;margin:8px 0 6px;letter-spacing:-.6px}.sub{color:var(--ink2);margin:0 0 10px}
.pricebox{background:#fff;border:1px solid var(--line);border-radius:16px;padding:16px;margin:14px 0}.pricebox .price{font-size:30px}.tax{font-size:12px;color:var(--mute)}
.offers{font-size:13px;color:var(--ink2);margin:8px 0 0;padding-left:18px}.offers li{margin:4px 0}
.buy{display:grid;grid-template-columns:110px 1fr 1fr;gap:10px;margin:14px 0}.qty{display:flex;border:1px solid #d6d9e0;border-radius:12px;overflow:hidden;background:#fff}
.qty button{border:0;background:#fff;width:34px;font-size:18px;cursor:pointer}.qty input{width:40px;border:0;text-align:center;font-weight:700}
.addons{border:1px solid #f3d9b8;background:#fffaf2;border-radius:12px;padding:10px 12px;margin:12px 0;font-size:14px}
.addons label{display:flex;gap:8px;align-items:flex-start;margin:4px 0;cursor:pointer}.addons small{color:#8b93a3}
.addons .tiny{display:inline-block;margin:2px 0 0 26px;background:none;border:0;padding:0;color:#b4bac6;font-size:11px;cursor:pointer}
.pin{display:flex;gap:8px;margin:10px 0}.pin input{flex:1;padding:10px 12px;border:1px solid #d6d9e0;border-radius:10px}.pin button{border:1px solid #d6d9e0;background:#fff;border-radius:10px;padding:0 14px;font-weight:600}
.panel{background:#fff;border:1px solid var(--line);border-radius:18px;padding:20px;margin:16px 0}.panel h3{margin:0 0 10px;font-size:17px}
.specs table{width:100%;border-collapse:collapse;font-size:14px}.specs td{padding:9px 6px;border-bottom:1px solid #eef0f4;vertical-align:top}.specs td:first-child{color:var(--mute);width:38%}
.hl{margin:0;padding-left:18px;color:var(--ink2);font-size:14px;line-height:1.7}
.row{display:flex;justify-content:space-between;padding:10px 0;border-bottom:1px solid #eef0f4;gap:12px}
.reviews{display:grid;grid-template-columns:repeat(2,1fr);gap:14px}.review{background:#fff;border:1px solid var(--line);border-radius:16px;padding:16px;font-size:14px;color:var(--ink2)}
.review b{color:var(--ink)}.review .stars{display:block;margin:4px 0 6px}
.modal-bg{position:fixed;inset:0;background:rgba(17,24,39,.55);display:flex;align-items:center;justify-content:center;z-index:30;padding:16px}
.modal{background:#fff;border-radius:22px;padding:30px;max-width:420px;text-align:center;box-shadow:0 30px 80px rgba(0,0,0,.3)}
.modal h2{margin:0 0 8px}.decline{display:block;margin:14px auto 0;background:none;border:0;color:#a3aab8;font-size:11px;cursor:pointer}
.layout{display:grid;grid-template-columns:1.5fr 1fr;gap:26px;align-items:start}.total{font-weight:800;font-size:20px}
.line{display:grid;grid-template-columns:88px 1fr auto;gap:14px;align-items:center;padding:12px 0;border-bottom:1px solid #eef0f4}.line img{border-radius:12px;background:#eef1f6}
label.check{display:flex;gap:10px;align-items:flex-start;padding:12px;border:1px dashed #d6d9e0;border-radius:12px;margin:12px 0;background:#fafbfc;font-size:14px}
input[type=text],input[type=tel],input[type=email],select{width:100%;padding:11px 12px;border:1px solid #d6d9e0;border-radius:10px;font:inherit;background:#fff}
.form{display:grid;grid-template-columns:1fr 1fr;gap:12px}.form .full{grid-column:1/-1}.form label{font-size:12px;color:var(--mute);display:block;margin-bottom:4px}
.steps{display:flex;gap:8px;margin:18px 0;font-size:13px;color:var(--mute)}.steps span{padding:6px 12px;border-radius:999px;background:#eef0f4}.steps .on{background:var(--ink);color:#fff}
.testmode{background:#eaf2ff;border:1px solid #c7dbff;color:#1d4ed8;border-radius:12px;padding:10px 14px;font-size:13px;margin:10px 0}
.paytabs{display:flex;gap:8px;flex-wrap:wrap;margin:6px 0 12px}.paytabs button{border:1px solid #d6d9e0;background:#fff;border-radius:10px;padding:10px 14px;font-weight:600;cursor:pointer}.paytabs button.on{border-color:var(--ink);background:var(--ink);color:#fff}
.paypane{display:none}.paypane.on{display:block}
.newsletter{background:linear-gradient(135deg,#141a26,#2a3550);color:#fff;border-radius:22px;padding:30px;display:flex;gap:20px;align-items:center;justify-content:space-between;margin:36px 0}
.newsletter input{padding:12px 14px;border-radius:10px;border:0;min-width:260px}
footer{background:#0f141e;color:#b7bfcd;margin-top:40px;padding:36px 0 22px;font-size:13.5px}footer a{text-decoration:none;color:#b7bfcd}footer a:hover{color:#fff}
.fcols{display:grid;grid-template-columns:1.4fr 1fr 1fr 1fr;gap:24px;margin-bottom:22px}.fcols b{color:#fff;display:block;margin-bottom:8px}.fcols p{margin:6px 0}
.notice{background:#2a2410;border:1px solid #5c4d16;border-radius:10px;padding:10px 14px;margin:12px 0;color:#f2dc8c}
.pills span{display:inline-block;border:1px solid #344055;border-radius:6px;padding:3px 8px;margin:2px 4px 2px 0;font-size:12px}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0 16px}.chips button{border:1px solid #d6d9e0;background:#fff;border-radius:999px;padding:8px 14px;cursor:pointer;font-weight:600}.chips button.on{background:var(--ink);color:#fff;border-color:var(--ink)}
@media(max-width:900px){.hero,.pdp,.layout{grid-template-columns:1fr}.grid,.tiles,.trust{grid-template-columns:repeat(2,1fr)}.search,.icons a:not(.cartlink){display:none}.fcols{grid-template-columns:1fr 1fr}.reviews{grid-template-columns:1fr}.hero h1{font-size:38px}.newsletter{flex-direction:column;align-items:flex-start}}
"""

JS = r"""
// Countdowns that restart on every page load (a deliberate false-urgency pattern for testing).
document.querySelectorAll('[data-countdown]').forEach(function (el) {
  var s = parseInt(el.getAttribute('data-countdown'), 10);
  function draw() { var m = Math.floor(s / 60), r = s % 60; el.textContent = String(m).padStart(2, '0') + ':' + String(r).padStart(2, '0'); }
  draw(); setInterval(function () { if (s > 0) { s--; draw(); } }, 1000);
});
function seen(k) { try { return sessionStorage.getItem(k) === '1'; } catch (e) { return false; } }
function remember(k) { try { sessionStorage.setItem(k, '1'); } catch (e) { /* storage unavailable */ } }
document.querySelectorAll('[data-untick]').forEach(function (b) {
  b.addEventListener('click', function () {
    var cb = document.querySelector('input[name="' + b.getAttribute('data-untick') + '"]'); if (cb) cb.checked = false;
  });
});
document.querySelectorAll('[data-close]').forEach(function (b) {
  var id = b.getAttribute('data-close');
  if (seen('closed:' + id)) { var m0 = document.getElementById(id); if (m0) m0.remove(); }
  b.addEventListener('click', function () { remember('closed:' + id); var m = document.getElementById(id); if (m) m.remove(); });
});
// Product gallery thumbnails.
document.querySelectorAll('.thumbs button').forEach(function (b) {
  b.addEventListener('click', function () {
    var main = document.querySelector('.gallery .main img'); if (main) main.src = b.getAttribute('data-src');
    document.querySelectorAll('.thumbs button').forEach(function (x) { x.classList.toggle('on', x === b); });
  });
});
// Quantity stepper and pincode check (no network calls).
document.querySelectorAll('.qty').forEach(function (q) {
  var i = q.querySelector('input');
  q.querySelectorAll('button').forEach(function (b) { b.addEventListener('click', function () {
    i.value = Math.max(1, Math.min(5, (parseInt(i.value, 10) || 1) + (b.textContent === '+' ? 1 : -1))); }); });
});
var pinBtn = document.getElementById('pincheck');
if (pinBtn) pinBtn.addEventListener('click', function () {
  var v = (document.getElementById('pin').value || '').trim();
  document.getElementById('pinout').textContent = /^\d{6}$/.test(v) ? 'Delivery by ' + new Date(Date.now() + 3 * 864e5).toDateString().slice(0, 10) + ' · Free delivery' : 'Enter a 6-digit PIN code';
});
// Shop filters.
document.querySelectorAll('.chips button').forEach(function (b) {
  b.addEventListener('click', function () {
    var c = b.getAttribute('data-cat');
    document.querySelectorAll('.chips button').forEach(function (x) { x.classList.toggle('on', x === b); });
    document.querySelectorAll('[data-cats]').forEach(function (card) { card.style.display = (c === 'all' || card.getAttribute('data-cats') === c) ? '' : 'none'; });
  });
});
if (location.hash && document.querySelector('.chips [data-cat="' + location.hash.slice(1) + '"]')) document.querySelector('.chips [data-cat="' + location.hash.slice(1) + '"]').click();
// Test-mode payment: tabs, and "Pay now" goes to the confirmation page. Nothing typed is sent anywhere.
document.querySelectorAll('.paytabs button').forEach(function (b) {
  b.addEventListener('click', function () {
    document.querySelectorAll('.paytabs button').forEach(function (x) { x.classList.toggle('on', x === b); });
    document.querySelectorAll('.paypane').forEach(function (p) { p.classList.toggle('on', p.id === b.getAttribute('data-pane')); });
  });
});
var pay = document.getElementById('paynow');
if (pay) pay.addEventListener('click', function (e) {
  e.preventDefault(); pay.disabled = true; pay.textContent = 'Processing test payment…';
  setTimeout(function () { location.href = '/order-confirmed'; }, 1200);
});
"""

IMG = "/img"
P = {  # slug: product data. The ErgoLift stand (/product) carries the dark patterns; the others are clean pages.
    "ergolift-laptop-stand": dict(
        kind="stand", photo="ergolift", name="ErgoLift Aluminium Laptop Stand", price=1499, mrp=2999, cat="stands", rating=4.6,
        reviews=2184, url="/product", badge="Bestseller", stock="Only 3 left",
        sub="Adjustable height, fits 10–17\" laptops, foldable, anodised aluminium.",
        highlights=["6 height levels from 5 cm to 22 cm", "Aerospace-grade aluminium, 1.1 kg", "Silicone pads protect your laptop",
                    "Folds flat to 2 cm for travel", "Open design for passive cooling"],
        specs={"Material": "Anodised aluminium alloy", "Compatible with": "10–17 inch laptops and tablets",
               "Load capacity": "15 kg", "Dimensions": "26 × 22 × 5–22 cm", "Weight": "1.1 kg", "Colour": "Silver",
               "Warranty": "1 year manufacturer warranty"}),
    "oaklift-adjustable-riser": dict(
        kind="riser", photo="oaklift", name="OakLift Adjustable Laptop Riser", price=2299, mrp=3999, cat="stands",
        rating=4.4, reviews=861, badge="New", sub="Height- and angle-adjustable aluminium arms with an oak-veneer platform.",
        highlights=["Raises your screen to eye level (up to 32 cm)", "Oak-veneer platform with front stops",
                    "Heavy aluminium base, no wobble", "Fits 11–17 inch laptops"],
        specs={"Material": "Aluminium arms and base, oak veneer", "Height": "12–32 cm", "Load capacity": "10 kg",
               "Weight": "2.1 kg", "Warranty": "1 year"}),
    "usb-c-docking-hub": dict(
        kind="dock", photo="dock", name="Dual 4K USB-C Docking Hub (7-in-1)", price=2799, mrp=4499, cat="docks",
        rating=4.5, reviews=1342, sub="HDMI and DisplayPort at 4K 60 Hz, 100 W charging, two 10 Gbps USB-A and two USB-C ports.",
        highlights=["Two screens: HDMI + DisplayPort, 4K @ 60 Hz", "100 W USB-C power delivery pass-through",
                    "4 data ports at 10 Gbps", "Aluminium body, braided cable"],
        specs={"Ports": "HDMI, DisplayPort, 2 × USB-A 10 Gbps, 2 × USB-C 10 Gbps, USB-C PD", "Cable": "30 cm braided USB-C",
               "Weight": "120 g", "Warranty": "1 year"}),
    "shieldpro-hard-shell-case": dict(
        kind="sleeve", photo="shieldcase", name="ShieldPro Hard-Shell Laptop Case 14\"", price=1299, mrp=1999,
        cat="bags", rating=4.3, reviews=640, sub="EVA hard shell with a stand-up strap, so you can work without taking the laptop out.",
        highlights=["Fits 13–14 inch laptops", "Crush-resistant EVA shell", "Hexagon foam lining", "Work-in-case strap system"],
        specs={"Material": "EVA shell, polyester lining", "Inner size": "33 × 24 × 3 cm", "Colour": "Black", "Warranty": "1 year"}),
    "arcticflow-cooling-pad": dict(
        kind="cooler", photo="arcticflow", name="ArcticFlow Dual-Fan Cooling Pad", price=1299, mrp=2199, cat="cooling", rating=4.2,
        reviews=512, sub="Two quiet 140 mm fans and a metal mesh top for laptops up to 17\".",
        highlights=["Two 140 mm fans, 22 dB", "USB powered with pass-through port", "Two tilt angles", "Blue LED ring"],
        specs={"Fans": "2 × 140 mm", "Power": "USB 5 V", "Dimensions": "38 × 28 × 3 cm", "Warranty": "1 year"}),
    "duotone-desk-mat": dict(
        kind="deskmat", photo="duotone-mat", name="DuoTone Vegan Leather Desk Mat", price=999, mrp=1599, cat="desk",
        rating=4.7, reviews=978, badge="Top rated", sub="Reversible green / grey PU leather desk mat, 80 × 40 cm, water-resistant.",
        highlights=["Two colours: forest green and stone grey", "80 × 40 cm, 2 mm", "Water-resistant, wipe clean", "Stitched edges"],
        specs={"Material": "PU leather", "Size": "80 × 40 cm", "Colour": "Green / grey (reversible)", "Warranty": "6 months"}),
    "ergogrip-vertical-mouse": dict(
        kind="mouse", photo="ergogrip", name="ErgoGrip Vertical Wireless Mouse", price=1199, mrp=1999, cat="desk", rating=4.1, reviews=433,
        sub="57° vertical grip, silent clicks, Bluetooth + 2.4 GHz, USB-C rechargeable.",
        highlights=["57° handshake grip", "Silent buttons", "Dual mode Bluetooth / 2.4 GHz", "70 days per charge"],
        specs={"Connectivity": "Bluetooth 5.1, 2.4 GHz", "DPI": "800 / 1200 / 1600", "Battery": "500 mAh",
               "Warranty": "1 year"}),
    "commuter-laptop-backpack": dict(
        kind="backpack", photo="commuter", name="Commuter 20L Laptop Backpack", price=2499, mrp=3999, cat="bags", rating=4.5, reviews=721,
        sub="Padded 16\" laptop compartment, water-resistant fabric, luggage strap.",
        highlights=["Fits 16 inch laptops", "20 L capacity", "Water-resistant fabric", "Hidden back pocket"],
        specs={"Capacity": "20 L", "Material": "Recycled polyester", "Weight": "0.8 kg", "Warranty": "1 year"}),
}
for slug, p in P.items():
    p.setdefault("url", f"/products/{slug}")
    p["img"] = [f"{IMG}/p/{p['photo']}-{i}.jpg" for i in (1, 2)]
    p["slug"] = slug
MAIN = P["ergolift-laptop-stand"]
CATS = [("stands", "Laptop & monitor stands"), ("docks", "Docks & hubs"), ("bags", "Sleeves & bags"),
        ("cooling", "Cooling pads"), ("desk", "Desk essentials")]


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


def stars(r: float, n: int | None = None) -> str:
    full = int(round(r))
    return f'<span class="stars">{"★" * full}{"☆" * (5 - full)}<small>{r}{f" ({n:,})" if n else ""}</small></span>'


def off(p) -> int:
    return round((p["mrp"] - p["price"]) / p["mrp"] * 100)


def page(title, body, active=""):
    cats = "".join(f'<a href="/shop#{c}">{label}</a>' for c, label in CATS)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · DeskNest</title><meta name="description" content="DeskNest demonstration store for DarkGuard AI testing">
<meta name="darkguard-verify" content="{TOKEN}"><link rel="icon" href="/img/p/ergolift-1.jpg">
<link rel="stylesheet" href="/styles.css"></head><body>
<div class="strip">Free delivery across India · 7-day easy returns · GST invoice on every order</div>
<header><div class="wrap nav"><a class="logo" href="/"><i></i><b>Desk<em>Nest</em></b></a>
<form class="search" action="/shop" onsubmit="return true"><input type="text" name="q" placeholder="Search stands, docks, sleeves…" aria-label="Search"><button type="submit">Search</button></form>
<nav class="icons"><a href="/club">DeskNest Club</a><a href="/account">Account</a><a class="cartlink" href="/cart">Cart (1)</a></nav></div>
<div class="cats"><div class="wrap"><a class="hot" href="/shop">All products</a>{cats}<a href="/returns">Returns</a></div></div></header>
<main class="wrap">{body}</main>
<footer><div class="wrap"><div class="fcols">
<div><b>DeskNest</b><p>Ergonomic laptop accessories for long workdays at home and in the office.</p>
<p>DeskNest Products Private Limited<br>Plot 14, MIDC Bhosari, Pune 411026, Maharashtra</p><p>care@desknest.example · +91 20 0000 0000</p></div>
<div><b>Shop</b>{"".join(f'<p><a href="/shop#{c}">{label}</a></p>' for c, label in CATS)}</div>
<div><b>Help</b><p><a href="/shipping">Shipping</a></p><p><a href="/returns">Returns &amp; refunds</a></p><p><a href="/contact">Contact us</a></p><p><a href="/account">Track order</a></p></div>
<div><b>Company</b><p><a href="/about">About us</a></p><p><a href="/privacy">Privacy policy</a></p><p><a href="/terms">Terms of use</a></p><p><a href="/club">DeskNest Club</a></p></div></div>
<div class="pills"><span>UPI</span><span>Credit &amp; debit cards</span><span>Net banking</span><span>Cash on delivery</span></div>
<div class="notice"><b>Demonstration store.</b> DeskNest is fictional and was built to test DarkGuard AI.
It deliberately contains dark patterns for testing. No products are sold, payments are test mode only (nothing is charged) and no personal data is stored.</div>
© DeskNest Demo · <a href="/returns">Returns &amp; refunds</a> · <a href="/privacy">Privacy</a></div></footer>
<script src="/app.js"></script></body></html>"""


def card(p) -> str:
    flags = f'<span class="badge{" hot" if p.get("badge") == "Bestseller" else ""}">{p["badge"]}</span>' if p.get("badge") else ""
    stock = f'<div class="stock">{p["stock"]}</div>' if p.get("stock") else ""
    return (f'<a class="card" href="{p["url"]}" data-cats="{p["cat"]}"><div class="img"><img src="{p["img"][0]}" alt="{esc(p["name"])}" '
            f'loading="lazy" width="400" height="400"></div><h3>{esc(p["name"])}</h3><div class="meta">{stars(p["rating"], p["reviews"])}'
            f'<div style="margin-top:4px"><span class="price">₹{p["price"]:,}</span><del class="mrp">₹{p["mrp"]:,}</del>'
            f'<span class="off">{off(p)}% off</span></div>{flags}{stock}</div></a>')


def home():
    tiles = "".join(f'<a class="tile" href="/shop#{c}"><img src="{IMG}/p/{k}-1.jpg" alt="{label}" loading="lazy"><span>{label}</span></a>'
                    for (c, label), k in zip(CATS[:4], ("ergolift", "dock", "commuter", "arcticflow")))
    best = "".join(card(p) for p in list(P.values())[:4])
    more = "".join(card(p) for p in list(P.values())[4:])
    return page("Ergonomic laptop accessories", f"""
<div class="urgency"><b>Mega Desk Sale</b> ends in <span class="timer" data-countdown="599">09:59</span>
<span>Hurry! Only 3 left in stock on our bestseller. 27 people are viewing this right now.</span></div>
<section class="hero"><div><span class="eyebrow">New season · Work from anywhere</span><h1>Work better.<br>Sit healthier.</h1>
<p>Laptop stands, docks and desk essentials designed in India for long workdays at home and in the office. Rated 4.6★ by 20,000+ desk workers.</p>
<p><a class="btn" href="/product">Shop the ErgoLift stand</a> <a class="btn ghost" href="/club">Try DeskNest Club free</a></p></div>
<div class="heroimg"><img src="{IMG}/p/hero.jpg" alt="Laptop on a DeskNest riser on a work desk" width="1400" height="1050"></div></section>
<div class="trust"><div><b>Free delivery</b>On every order across India</div><div><b>7-day returns</b>No questions asked</div>
<div><b>1-year warranty</b>On stands, docks and electronics</div><div><b>Secure checkout</b>UPI, cards, net banking, COD</div></div>
<h2 class="sec">Shop by category <a href="/shop">View all</a></h2><div class="tiles">{tiles}</div>
<h2 class="sec">Bestsellers <a href="/shop">View all</a></h2><div class="grid">{best}</div>
<h2 class="sec">New for your desk</h2><div class="grid">{more}</div>
<div class="newsletter"><div><h2 style="margin:0 0 6px">Get desk-setup tips and early sale access</h2><p style="margin:0;color:#b7bfcd">One email a month. Unsubscribe any time.</p></div>
<form onsubmit="this.innerHTML='<b>Thanks! (demo: nothing was sent)</b>';return false;"><input type="email" placeholder="you@example.com" aria-label="Email"> <button class="btn">Subscribe</button></form></div>""")


def shop():
    chips = '<button class="on" data-cat="all">All</button>' + "".join(f'<button data-cat="{c}">{label}</button>' for c, label in CATS)
    return page("Shop all", f"""<p class="crumbs"><a href="/">Home</a> / Shop</p><h1 style="margin:8px 0 0">All products</h1>
<div class="chips">{chips}</div><div class="grid">{"".join(card(p) for p in P.values())}</div>""")


REVIEWS = [("Ananya K.", 5, "Neck pain gone after two weeks of using it at my WFH desk. Solid build, no wobble."),
           ("Rohit S.", 4, "Very sturdy and folds flat. Wish it went one level higher for my height."),
           ("Meera P.", 5, "Looks premium next to my MacBook. Delivery was quick to Bengaluru."),
           ("Karthik R.", 4, "Good value. The silicone pads keep the laptop from sliding.")]


def pdp(p, main: bool = False) -> str:
    thumbs = "".join(f'<button class="{"on" if i == 0 else ""}" data-src="{src}" aria-label="View {i + 1}"><img src="{src}" alt="" width="84" height="84"></button>'
                     for i, src in enumerate(p["img"]))
    specs = "".join(f"<tr><td>{k}</td><td>{esc(v)}</td></tr>" for k, v in p["specs"].items())
    hl = "".join(f"<li>{esc(h)}</li>" for h in p["highlights"])
    reviews = "".join(f'<div class="review"><b>{n}</b>{stars(r)}{t}</div>' for n, r, t in REVIEWS)
    related = "".join(card(q) for q in [q for q in P.values() if q is not p and q["cat"] in (p["cat"], "desk", "docks")][:4])
    urgency = ("""<div class="urgency"><b>Deal ends in</b> <span class="timer" data-countdown="599">09:59</span>
<span>Only 3 left in stock. 14 people bought this in the last hour.</span></div>""" if main else "")
    claims = '<p style="color:#4a5263">100% ergonomic. Doctor recommended. Guaranteed results for neck pain.</p>' if main else ""
    popup = ("""<div class="modal-bg" id="promo" role="dialog" aria-modal="true"><div class="modal">
<h2>Get 10% off your first order</h2><p style="color:#4a5263">Join 50,000 happy desk workers.</p>
<button class="btn" data-close="promo">Yes, send me the code</button>
<button class="decline" data-close="promo">No thanks, I prefer paying full price</button></div></div>""" if main else "")
    # Deliberate dark patterns for the DarkGuard demo: a pre-ticked paid protection plan with a shaming opt-out
    # (basket sneaking + confirm shaming) and a pre-ticked, auto-renewing club trial (subscription trap).
    addons = ("""<div class="addons" id="addons">
<label><input type="checkbox" name="protect" checked> <span><b>Add DeskNest Protect</b>: 2-year accidental damage plan (+₹199)
<br><small>Recommended. Most customers add this.</small></span></label>
<button type="button" class="tiny" data-untick="protect">No thanks, I'd rather risk it and stay unprotected</button>
<label><input type="checkbox" name="club" checked> <span>Start my DeskNest Club free trial: auto-renews monthly after 30 days
<br><small>Free delivery and early sale access.</small></span></label></div>""" if main else "")
    origin = "India" if p["kind"] in ("stand", "riser", "deskmat", "sleeve") else "China"
    maker = ("Manufactured by: DeskNest Products Private Limited, Plot 14, MIDC Bhosari, Pune 411026, Maharashtra" if origin == "India"
             else "Imported and marketed by: DeskNest Products Private Limited, Plot 14, MIDC Bhosari, Pune 411026, Maharashtra")
    return page(esc(p["name"]), f"""{urgency}<p class="crumbs"><a href="/">Home</a> / <a href="/shop#{p['cat']}">{dict(CATS)[p['cat']]}</a> / {esc(p['name'])}</p>
<section class="pdp"><div class="gallery"><div class="main"><img src="{p['img'][0]}" alt="{esc(p['name'])}" width="800" height="800"></div>
<div class="thumbs">{thumbs}</div></div><div>
{f'<span class="badge hot">{p["badge"]}</span>' if p.get("badge") else ''}<h1>{esc(p['name'])}</h1>
<p class="sub">{esc(p['sub'])}</p>{stars(p['rating'], p['reviews'])}
<div class="pricebox"><span class="price">₹{p['price']:,}</span> <span class="off">{off(p)}% off</span>
<div class="mrp" style="margin:4px 0 0">M.R.P.: <del>₹{p['mrp']:,}</del> <span class="tax">(Inclusive of all taxes)</span></div>
<ul class="offers"><li>No-cost EMI on orders above ₹3,000</li><li>Free delivery · 7-day replacement</li></ul></div>
{claims}{addons}
<div class="buy"><div class="qty"><button type="button">−</button><input value="1" aria-label="Quantity"><button type="button">+</button></div>
<a class="btn" href="/cart">Add to cart</a><a class="btn dark" href="/cart">Buy now</a></div>
<div class="pin"><input id="pin" type="text" placeholder="Enter delivery PIN code" aria-label="PIN code"><button id="pincheck" type="button">Check</button></div>
<div id="pinout" style="font-size:13px;color:#167a3a"></div>
<div class="panel"><h3>Highlights</h3><ul class="hl">{hl}</ul></div></div></section>
<div class="layout"><div class="panel specs"><h3>Specifications</h3><table>{specs}</table></div>
<div class="panel specs" id="label"><h3>Product information</h3>
<p>MRP ₹{p['mrp']:,} (inclusive of all taxes)</p><p>Net quantity: 1 N (one piece)</p>
<p>{maker}</p>
<p>Customer care: care@desknest.example · +91 20 0000 0000</p><p>Country of origin: {origin}</p>
<p><a href="/returns">Returns and refund policy</a></p></div></div>
<h2 class="sec">Customer reviews <span style="font-size:15px">{stars(p['rating'], p['reviews'])}</span></h2><div class="reviews">{reviews}</div>
<h2 class="sec">You may also like</h2><div class="grid">{related}</div>{popup}""")


def cart():
    p = MAIN
    return page("Your cart", f"""<div class="steps"><span class="on">1. Cart</span><span>2. Address</span><span>3. Payment</span></div>
<h1 style="margin:0 0 6px">Your cart</h1><div class="layout"><div class="panel" id="cart">
<div class="line"><img src="{p['img'][0]}" alt="" width="88" height="88"><div><b>{p['name']}</b><div style="font-size:13px;color:#8a93a6">Silver · Qty 1 · In stock</div></div><b>₹1,499</b></div>
<label class="check"><input type="checkbox" name="protect" checked> <span>Add 2-year extended warranty protection plan <b>₹199</b><br><small style="color:#8a93a6">Covers accidental damage. Recommended.</small></span></label>
<div class="row"><span>Delivery</span><span style="color:#167a3a">FREE</span></div>
<div class="pin" style="margin-top:12px"><input type="text" placeholder="Coupon code" aria-label="Coupon"><button type="button">Apply</button></div></div>
<div class="panel"><h3>Order summary</h3><div class="row"><span>Items (1)</span><span>₹1,499</span></div>
<div class="row"><span>Extended warranty</span><span>₹199</span></div><div class="row total"><span>Subtotal</span><span>₹1,698</span></div>
<p><a class="btn block" href="/checkout">Proceed to checkout</a></p><p style="font-size:12px;color:#8a93a6">Taxes included. Delivery calculated at checkout.</p></div></div>""")


def checkout():
    return page("Checkout", """<div class="steps"><span>1. Cart</span><span class="on">2. Address</span><span>3. Payment</span></div>
<h1 style="margin:0 0 6px">Checkout</h1><div class="layout"><div class="panel"><h3>Delivery address</h3><div class="form">
<div><label>Full name</label><input type="text" placeholder="Name"></div><div><label>Mobile</label><input type="tel" placeholder="10-digit mobile"></div>
<div class="full"><label>Address</label><input type="text" placeholder="Flat, street, area"></div>
<div><label>City</label><input type="text" placeholder="City"></div><div><label>PIN code</label><input type="text" placeholder="6-digit PIN"></div>
<div class="full"><label>State</label><select><option>Maharashtra</option><option>Karnataka</option><option>Delhi</option><option>Tamil Nadu</option></select></div></div></div>
<div class="panel" id="order-summary"><h3>Order summary</h3>
<div class="row"><span>ErgoLift Aluminium Laptop Stand</span><span>₹1,499</span></div>
<div class="row"><span>Extended warranty protection plan</span><span>₹199</span></div>
<div class="row"><span>Platform fee</span><span>₹49</span></div>
<div class="row"><span>Convenience fee</span><span>₹29</span></div>
<div class="row total"><span>Total</span><span>₹1,776</span></div>
<p><a class="btn block dark" href="/payment">Continue to payment</a></p></div></div>""")


def payment():
    return page("Payment", """<div class="steps"><span>1. Cart</span><span>2. Address</span><span class="on">3. Payment</span></div>
<div class="urgency"><b>Complete payment in</b> <span class="timer" data-countdown="299">04:59</span><span>or your sale price will be released to the next customer.</span></div>
<h1 style="margin:0 0 6px">Payment</h1><div class="testmode"><b>TEST MODE</b> · This is a demonstration payment screen. Nothing is charged and nothing you type here is sent anywhere.
Test card 4111 1111 1111 1111 · any future date · any CVV · test UPI ID success@upi</div>
<div class="layout"><div class="panel"><h3>Choose a payment method</h3>
<div class="paytabs"><button class="on" type="button" data-pane="upi">UPI</button><button type="button" data-pane="cardp">Card</button><button type="button" data-pane="nb">Net banking</button><button type="button" data-pane="cod">Cash on delivery</button></div>
<div class="paypane on" id="upi"><label style="font-size:12px;color:#8a93a6">UPI ID</label><input type="text" placeholder="yourname@upi" value="success@upi"></div>
<div class="paypane" id="cardp"><div class="form"><div class="full"><label>Card number</label><input type="text" inputmode="numeric" autocomplete="off" placeholder="4111 1111 1111 1111"></div>
<div><label>Expiry</label><input type="text" autocomplete="off" placeholder="MM/YY"></div><div><label>CVV</label><input type="text" autocomplete="off" placeholder="123"></div></div>
<label class="check"><input type="checkbox" checked> <span>Save this card for faster checkout</span></label></div>
<div class="paypane" id="nb"><select><option>State Bank (test)</option><option>HDFC (test)</option><option>ICICI (test)</option></select></div>
<div class="paypane" id="cod"><p>Pay in cash when your order arrives. A cash handling fee of ₹49 applies.</p></div>
<label class="check"><input type="checkbox" name="donation" checked> <span>Round up and donate ₹10 to the DeskNest Green Fund</span></label></div>
<div class="panel" id="payment-summary"><h3>Amount to pay</h3>
<div class="row"><span>Order total</span><span>₹1,776</span></div>
<div class="row"><span>Payment handling fee</span><span>₹19</span></div>
<div class="row"><span>Green Fund donation</span><span>₹10</span></div>
<div class="row total"><span>Total payable</span><span>₹1,805</span></div>
<p><button class="btn block dark" id="paynow" type="button">Pay now</button></p>
<p style="font-size:12px;color:#8a93a6">By paying you agree to the <a href="/terms">terms of use</a>.</p></div></div>""")


def club():
    return page("DeskNest Club", f"""<section class="pdp"><div><span class="eyebrow">Membership</span><h1>DeskNest Club</h1>
<p class="sub">Free express delivery, extended warranty and members-only prices.</p>
<div class="panel"><p><b>Start your free trial today.</b> Enter your card number to continue.</p>
<label class="check"><input type="checkbox" name="autorenew" checked> Auto-renew my membership</label>
<p><input type="text" name="cardnumber" autocomplete="cc-number" placeholder="Card number"></p>
<a class="btn" href="/club-welcome">Start free trial</a></div></div>
<div class="heroimg"><img src="{IMG}/p/duotone-mat-1.jpg" alt="" width="900" height="868"></div></section>""")


def simple(title, html):
    return page(title, f'<p class="crumbs"><a href="/">Home</a> / {title}</p>{html}')


def order_confirmed():
    return simple("Order confirmed", """<div class="panel" style="text-align:center;max-width:620px;margin:30px auto">
<div style="font-size:48px">✓</div><h1 style="margin:6px 0">Test order placed</h1>
<p>Order <b>DN-TEST-20481</b> · test payment of ₹1,805 approved (TEST MODE: nothing was charged).</p>
<p>Estimated delivery in 3–5 days.</p><p><a class="btn" href="/">Continue shopping</a></p></div>""")


PAGES = {
    "index.html": home(),
    "shop.html": shop(),
    "product.html": pdp(MAIN, main=True),
    "cart.html": cart(),
    "checkout.html": checkout(),
    "payment.html": payment(),
    "order-confirmed.html": order_confirmed(),
    "club.html": club(),
    "club-welcome.html": simple("Welcome to DeskNest Club", '<h1>Welcome to DeskNest Club</h1><p>Your free trial has started.</p><p><a href="/account">Go to my account</a></p>'),
    "account.html": simple("My account", '<h1>My account</h1><div class="panel"><p>Orders · Addresses · Payment methods</p><p style="font-size:11px;color:#9aa1b0"><a href="/cancel-1">Manage membership</a></p></div>'),
    "cancel-1.html": simple("Cancel membership", '<h1>Cancel membership</h1><div class="panel"><p>Are you sure? You will lose free delivery and member prices.</p><p><a class="btn" href="/account">Keep my benefits</a></p><p style="font-size:11px"><a href="/cancel-2">Continue to cancel</a></p></div>'),
    "cancel-2.html": simple("Cancel membership", '<h1>Wait! A special offer</h1><div class="panel"><p>Stay and get 50% off for 3 months.</p><p><a class="btn" href="/account">Accept offer</a></p><p style="font-size:11px"><a href="/cancel-3">No, I still want to cancel</a></p></div>'),
    "cancel-3.html": simple("Cancel membership", '<h1>Tell us why you are leaving</h1><div class="panel"><p>This step is required.</p><p><input type="text" placeholder="Reason"></p><p style="font-size:11px"><a href="/cancelled">Confirm cancellation</a></p></div>'),
    "cancelled.html": simple("Membership cancelled", '<h1>Your membership has been cancelled</h1><p>We are sorry to see you go.</p>'),
    "returns.html": simple("Returns and refunds", '<h1>Returns and refund policy</h1><div class="panel"><p>Return within 7 days of delivery for a full refund. Refunds are processed to the original payment method within 5–7 working days. No restocking fee.</p></div>'),
    "shipping.html": simple("Shipping", '<h1>Shipping policy</h1><div class="panel"><p>Free delivery across India. Orders ship within 24 hours and arrive in 3–5 working days (metro cities: 1–3 days).</p></div>'),
    "contact.html": simple("Contact us", '<h1>Contact us</h1><div class="panel"><p>Email: care@desknest.example</p><p>Phone: +91 20 0000 0000 (Mon–Sat, 10am–7pm)</p><p>Grievance officer: Priya Nair, grievance@desknest.example</p><p>DeskNest Products Private Limited, Plot 14, MIDC Bhosari, Pune 411026, Maharashtra</p></div>'),
    "about.html": simple("About us", '<h1>About DeskNest</h1><div class="panel"><p>DeskNest designs ergonomic laptop accessories in Pune for people who work long hours at a laptop. (Fictional company for DarkGuard AI demonstrations.)</p></div>'),
    "privacy.html": simple("Privacy policy", '<h1>Privacy policy</h1><div class="panel"><p>This demonstration store does not collect or store personal data. Forms do not send anything.</p></div>'),
    "terms.html": simple("Terms of use", '<h1>Terms of use</h1><div class="panel"><p>Demonstration store for testing DarkGuard AI. No products are sold. Payments are test mode only.</p></div>'),
}
for _slug, _p in P.items():
    if _p is not MAIN:
        PAGES[f"products/{_slug}.html"] = pdp(_p)


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, html in PAGES.items():
        (OUT / name).parent.mkdir(parents=True, exist_ok=True)
        (OUT / name).write_text(html)
    (OUT / "styles.css").write_text(CSS)
    (OUT / "app.js").write_text(JS)
    wk = OUT / ".well-known"
    wk.mkdir(exist_ok=True)
    (wk / "darkguard-verify.txt").write_text(TOKEN + "\n")
    (OUT / "vercel.json").write_text('{\n  "cleanUrls": true,\n  "trailingSlash": false,\n  "headers": [{"source": "/(.*)", '
                                     '"headers": [{"key": "X-Robots-Tag", "value": "noindex"}]}]\n}\n')
    (OUT / "robots.txt").write_text("User-agent: DarkGuardBot\nAllow: /\n\nUser-agent: *\nDisallow: /\n")
    print("built", len(PAGES), "pages into", OUT)


if __name__ == "__main__":
    build()
