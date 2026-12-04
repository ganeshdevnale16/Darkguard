"""Builds the DeskNest demonstration store into demo-store/public (static HTML for Vercel).

DeskNest is a FICTIONAL laptop-accessories shop made to test DarkGuard AI. It deliberately contains dark
patterns (drip pricing, pre-ticked add-on, resetting countdown, confirm-shaming popup, subscription trap)
and every page says so in its footer. No products are sold and no payment is possible.

    python demo-store/build.py
"""
from pathlib import Path

OUT = Path(__file__).parent / "public"
# DarkGuard ownership-verification token for the deployed store (public by design; served as a meta tag and file).
TOKEN = "WoQP5PQH2HhxRMeFy9m2rNKC"

CSS = r"""
*{box-sizing:border-box}body{margin:0;font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#1d2433;background:#f7f8fa}
a{color:inherit}.wrap{max-width:1120px;margin:0 auto;padding:0 20px}
header{background:#fff;border-bottom:1px solid #e6e8ee;position:sticky;top:0;z-index:5}
.nav{display:flex;align-items:center;justify-content:space-between;height:64px}.logo{font-weight:800;font-size:22px;text-decoration:none;letter-spacing:-.5px}
.logo span{color:#ff6a3d}.links a{margin-left:22px;text-decoration:none;font-size:14px;color:#4a5263}.links a:hover{color:#111}
.cartlink{background:#1d2433;color:#fff!important;padding:8px 14px;border-radius:999px}
.strip{background:#1d2433;color:#fff;font-size:13px;text-align:center;padding:8px}
.urgency{background:#fff2e9;border:1px solid #ffd2bd;color:#9a3412;padding:12px 16px;border-radius:12px;margin:20px 0;display:flex;gap:12px;align-items:center;flex-wrap:wrap}
.timer{font-variant-numeric:tabular-nums;font-weight:800;background:#9a3412;color:#fff;padding:2px 10px;border-radius:6px}
.hero{display:grid;grid-template-columns:1.2fr 1fr;gap:32px;align-items:center;padding:36px 0}
.hero h1{font-size:44px;line-height:1.05;margin:0 0 12px;letter-spacing:-1px}.hero p{color:#4a5263;font-size:17px}
.btn{display:inline-block;background:#ff6a3d;color:#fff;border:0;border-radius:10px;padding:12px 20px;font-weight:700;text-decoration:none;font-size:15px;cursor:pointer}
.btn.dark{background:#1d2433}.btn.ghost{background:#fff;color:#1d2433;border:1px solid #d6d9e0}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:18px;margin:10px 0 40px}
.card{background:#fff;border:1px solid #e6e8ee;border-radius:16px;padding:14px;text-decoration:none;display:block}
.card .img{background:#eef1f6;border-radius:12px;height:150px;display:flex;align-items:center;justify-content:center;margin-bottom:10px}
.card h3{font-size:15px;margin:6px 0}.price{font-weight:800;font-size:18px}.mrp{color:#8a93a6;margin-left:6px;font-size:13px}
.badge{display:inline-block;font-size:11px;font-weight:700;background:#e8f7ee;color:#167a3a;border-radius:6px;padding:2px 6px}
.stock{color:#b42318;font-size:12px;font-weight:600}
.pdp{display:grid;grid-template-columns:1fr 1fr;gap:36px;padding:30px 0}.gallery{background:#fff;border:1px solid #e6e8ee;border-radius:20px;height:420px;display:flex;align-items:center;justify-content:center}
.pdp h1{font-size:32px;margin:0 0 6px}.row{display:flex;justify-content:space-between;padding:10px 0;border-bottom:1px solid #eef0f4}
.panel{background:#fff;border:1px solid #e6e8ee;border-radius:16px;padding:20px;margin:16px 0}
.specs p{margin:6px 0;font-size:14px;color:#4a5263}
.modal-bg{position:fixed;inset:0;background:rgba(17,24,39,.55);display:flex;align-items:center;justify-content:center;z-index:20}
.modal{background:#fff;border-radius:18px;padding:28px;max-width:420px;text-align:center}
.modal h2{margin:0 0 8px}.decline{display:block;margin:14px auto 0;background:none;border:0;color:#9aa1b0;font-size:11px;cursor:pointer}
.summary{max-width:560px}.total{font-weight:800;font-size:20px}
footer{background:#fff;border-top:1px solid #e6e8ee;margin-top:40px;padding:26px 0;font-size:13px;color:#6b7385}
.notice{background:#fffbea;border:1px solid #f5e3a3;border-radius:10px;padding:10px 14px;margin-bottom:10px;color:#6b5400}
label.check{display:flex;gap:10px;align-items:center;padding:12px;border:1px dashed #d6d9e0;border-radius:12px;margin:12px 0;background:#fafbfc}
input[type=text]{width:100%;padding:10px;border:1px solid #d6d9e0;border-radius:10px}
@media(max-width:820px){.hero,.pdp{grid-template-columns:1fr}.grid{grid-template-columns:repeat(2,1fr)}.links a:not(.cartlink){display:none}}
"""

JS = r"""
// Countdown that restarts on every page load (a deliberate false-urgency pattern for testing).
document.querySelectorAll('[data-countdown]').forEach(function (el) {
  var s = parseInt(el.getAttribute('data-countdown'), 10);
  function draw() { var m = Math.floor(s / 60), r = s % 60; el.textContent = String(m).padStart(2, '0') + ':' + String(r).padStart(2, '0'); }
  draw(); setInterval(function () { if (s > 0) { s--; draw(); } }, 1000);
});
function seen(k) { try { return sessionStorage.getItem(k) === '1'; } catch (e) { return false; } }
function remember(k) { try { sessionStorage.setItem(k, '1'); } catch (e) { /* storage unavailable */ } }
document.querySelectorAll('[data-close]').forEach(function (b) {
  var id = b.getAttribute('data-close');
  if (seen('closed:' + id)) { var m0 = document.getElementById(id); if (m0) m0.remove(); }
  b.addEventListener('click', function () { remember('closed:' + id); var m = document.getElementById(id); if (m) m.remove(); });
});
"""


def stand_svg(w=220, color="#9aa6b8"):
    return (f'<svg width="{w}" viewBox="0 0 220 140" aria-hidden="true"><rect x="40" y="20" width="140" height="80" rx="6" '
            f'fill="#cfd6e2"/><rect x="48" y="28" width="124" height="64" rx="3" fill="#eef1f6"/><path d="M70 100 L95 130 '
            f'M150 100 L125 130" stroke="{color}" stroke-width="8" stroke-linecap="round"/><rect x="80" y="126" width="60" '
            f'height="8" rx="4" fill="{color}"/></svg>')


def icon(kind):
    shapes = {
        "dock": '<rect x="50" y="50" width="120" height="40" rx="10" fill="#cfd6e2"/><circle cx="75" cy="70" r="6" fill="#9aa6b8"/><rect x="95" y="64" width="20" height="12" rx="2" fill="#9aa6b8"/><rect x="125" y="64" width="30" height="12" rx="2" fill="#9aa6b8"/>',
        "sleeve": '<rect x="45" y="30" width="130" height="85" rx="14" fill="#c9d3e3"/><rect x="45" y="30" width="130" height="22" rx="10" fill="#9aa6b8"/>',
        "fan": '<rect x="40" y="40" width="140" height="70" rx="8" fill="#cfd6e2"/><circle cx="85" cy="75" r="20" fill="#eef1f6"/><circle cx="135" cy="75" r="20" fill="#eef1f6"/>',
    }
    return f'<svg width="200" viewBox="0 0 220 140" aria-hidden="true">{shapes[kind]}</svg>'


def page(title, body, active=""):
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · DeskNest</title><meta name="description" content="DeskNest demonstration store for DarkGuard AI testing">
<meta name="darkguard-verify" content="{TOKEN}">
<link rel="stylesheet" href="/styles.css"></head><body>
<div class="strip">Free delivery across India · Easy returns</div>
<header><div class="wrap nav"><a class="logo" href="/">Desk<span>Nest</span></a>
<nav class="links"><a href="/">Shop</a><a href="/club">DeskNest Club</a><a href="/account">Account</a><a href="/returns">Returns</a><a class="cartlink" href="/cart">Cart (1)</a></nav></div></header>
<main class="wrap">{body}</main>
<footer><div class="wrap"><div class="notice"><b>Demonstration store.</b> DeskNest is fictional and was built to test DarkGuard AI.
It deliberately contains dark patterns for testing. No products are sold, no payments are taken and no personal data is stored.</div>
DeskNest Demo · <a href="/returns">Returns &amp; refunds</a> · Customer care: care@desknest.example</div></footer>
<script src="/app.js"></script></body></html>"""


PRODUCTS = [
    ("/product", "ErgoLift Aluminium Laptop Stand", 1499, 2999, stand_svg(), "Only 3 left"),
    ("/product", "DualView Monitor &amp; Laptop Riser", 2299, 3999, stand_svg(color="#7f8aa0"), "Selling fast"),
    ("/product", "7-in-1 USB-C Docking Hub", 2799, 4499, icon("dock"), ""),
    ("/product", "ShieldPro 15.6&quot; Laptop Sleeve", 899, 1499, icon("sleeve"), ""),
]


def home():
    cards = "".join(f"""<a class="card" href="{u}"><div class="img">{img}</div><span class="badge">Bestseller</span>
<h3>{name}</h3><div><span class="price">₹{p:,}</span><del class="mrp">₹{m:,}</del></div>
{f'<div class="stock">{st}</div>' if st else ''}</a>""" for u, name, p, m, img, st in PRODUCTS)
    return page("Ergonomic laptop accessories", f"""
<div class="urgency"><b>Mega Desk Sale</b> ends in <span class="timer" data-countdown="599">09:59</span>
<span>Hurry! Only 3 left in stock on our bestseller. 27 people are viewing this right now.</span></div>
<section class="hero"><div><h1>Work better.<br>Sit healthier.</h1>
<p>Laptop stands, docks and sleeves designed in India for long workdays at home and in the office.</p>
<a class="btn" href="/product">Shop the ErgoLift stand</a> <a class="btn ghost" href="/club">Try DeskNest Club free</a></div>
<div class="gallery" style="height:300px">{stand_svg(300)}</div></section>
<h2>Bestsellers</h2><div class="grid">{cards}</div>""")


def product():
    return page("ErgoLift Aluminium Laptop Stand", f"""
<div class="urgency"><b>Deal ends in</b> <span class="timer" data-countdown="599">09:59</span>
<span>Only 3 left in stock. 14 people bought this in the last hour.</span></div>
<section class="pdp"><div class="gallery">{stand_svg(380)}</div><div>
<span class="badge">Bestseller</span><h1>ErgoLift Aluminium Laptop Stand</h1>
<p style="color:#4a5263">Adjustable height, fits 10–17&quot; laptops, foldable, anodised aluminium.</p>
<div class="row"><span>Price</span><span class="price">₹1,499</span></div>
<div class="row"><span>MRP</span><span><del>₹2,999</del></span></div>
<p style="color:#4a5263">100% ergonomic. Doctor recommended. Guaranteed results for neck pain.</p>
<p><a class="btn" href="/cart">Add to cart</a> <a class="btn ghost" href="/cart">Buy now</a></p>
<div class="panel specs" id="label"><b>Product information</b>
<p>MRP ₹2,999 (inclusive of all taxes)</p><p>Net quantity: 1 N (one stand)</p>
<p>Manufactured by: DeskNest Products Private Limited, Plot 14, MIDC Bhosari, Pune 411026, Maharashtra</p>
<p>Customer care: care@desknest.example · +91 20 0000 0000</p><p>Country of origin: India</p>
<p><a href="/returns">Returns and refund policy</a></p></div></div></section>
<div class="modal-bg" id="promo" role="dialog" aria-modal="true"><div class="modal">
<h2>Get 10% off your first order</h2><p style="color:#4a5263">Join 50,000 happy desk workers.</p>
<button class="btn" data-close="promo">Yes, send me the code</button>
<button class="decline" data-close="promo">No thanks, I prefer paying full price</button></div></div>""")


def cart():
    return page("Your cart", """
<h1>Your cart</h1><div class="panel summary" id="cart">
<div class="row"><span>ErgoLift Aluminium Laptop Stand</span><span>₹1,499</span></div>
<label class="check"><input type="checkbox" name="protect" checked> Add 2-year extended warranty protection plan ₹199</label>
<div class="row"><span>Delivery</span><span>FREE</span></div></div>
<p><a class="btn" href="/checkout">Proceed to checkout</a></p>""")


def checkout():
    return page("Checkout", """
<h1>Checkout</h1><div class="panel summary" id="order-summary">
<div class="row"><span>ErgoLift Aluminium Laptop Stand</span><span>₹1,499</span></div>
<div class="row"><span>Extended warranty protection plan</span><span>₹199</span></div>
<div class="row"><span>Platform fee</span><span>₹49</span></div>
<div class="row"><span>Convenience fee</span><span>₹29</span></div>
<div class="row total"><span>Total</span><span>₹1,776</span></div></div>
<div class="panel summary"><p><b>Delivery address</b></p><input type="text" placeholder="Flat, street, city, PIN"></div>
<form onsubmit="alert('Demo store: no payment is taken.');return false;"><button class="btn dark" type="submit">Pay now</button></form>""")


def club():
    return page("DeskNest Club", """
<section class="pdp"><div><h1>DeskNest Club</h1>
<p style="color:#4a5263">Free express delivery, extended warranty and members-only prices.</p>
<div class="panel"><p><b>Start your free trial today.</b> Enter your card number to continue.</p>
<label class="check"><input type="checkbox" name="autorenew" checked> Auto-renew my membership</label>
<p><input type="text" name="cardnumber" autocomplete="cc-number" placeholder="Card number"></p>
<a class="btn" href="/club-welcome">Start free trial</a></div></div>
<div class="gallery" style="height:280px">""" + stand_svg(260) + "</div></section>")


def simple(title, html):
    return page(title, html)


PAGES = {
    "index.html": home(),
    "product.html": product(),
    "cart.html": cart(),
    "checkout.html": checkout(),
    "club.html": club(),
    "club-welcome.html": simple("Welcome to DeskNest Club", '<h1>Welcome to DeskNest Club</h1><p>Your free trial has started.</p><p><a href="/account">Go to my account</a></p>'),
    "account.html": simple("My account", '<h1>My account</h1><div class="panel"><p>Orders · Addresses · Payment methods</p><p style="font-size:11px;color:#9aa1b0"><a href="/cancel-1">Manage membership</a></p></div>'),
    "cancel-1.html": simple("Cancel membership", '<h1>Cancel membership</h1><div class="panel"><p>Are you sure? You will lose free delivery and member prices.</p><p><a class="btn" href="/account">Keep my benefits</a></p><p style="font-size:11px"><a href="/cancel-2">Continue to cancel</a></p></div>'),
    "cancel-2.html": simple("Cancel membership", '<h1>Wait! A special offer</h1><div class="panel"><p>Stay and get 50% off for 3 months.</p><p><a class="btn" href="/account">Accept offer</a></p><p style="font-size:11px"><a href="/cancel-3">No, I still want to cancel</a></p></div>'),
    "cancel-3.html": simple("Cancel membership", '<h1>Tell us why you are leaving</h1><div class="panel"><p>This step is required.</p><p><input type="text" placeholder="Reason"></p><p style="font-size:11px"><a href="/cancelled">Confirm cancellation</a></p></div>'),
    "cancelled.html": simple("Membership cancelled", '<h1>Your membership has been cancelled</h1><p>We are sorry to see you go.</p>'),
    "returns.html": simple("Returns and refunds", '<h1>Returns and refund policy</h1><div class="panel"><p>Return within 7 days of delivery for a full refund. Refunds are processed to the original payment method within 5–7 working days. No restocking fee.</p></div>'),
}


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, html in PAGES.items():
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
