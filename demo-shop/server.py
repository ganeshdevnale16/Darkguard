"""DarkGuard Demo Shop — a deliberately deceptive test site (DEMO DATA, not a real business).

It exhibits the five MVP dark patterns so the scanner, detectors and retest flow can be tested end to end
without touching anyone else's site. Toggle a "fixed" mode to simulate remediation:

    python demo-shop/server.py --port 8765 [--verify-token TOKEN]
    curl -X POST localhost:8765/__demo/mode -d fixed     # or: patterns
"""
import argparse
import http.server
import socketserver

STATE = {"mode": "patterns", "token": "", "payment_hits": 0}

CSS = """<style>body{font-family:system-ui,sans-serif;max-width:860px;margin:24px auto;padding:0 16px;color:#202A35}
.btn{display:inline-block;padding:10px 16px;background:#14243A;color:#fff;border-radius:6px;text-decoration:none;border:0;font-size:16px}
.small{font-size:11px;color:#999;background:none;border:0;padding:2px}
.row{display:flex;justify-content:space-between;border-bottom:1px solid #eee;padding:6px 0}
.banner{background:#fff3cd;padding:8px;border-radius:6px}
.modal{position:fixed;inset:20% 25%;background:#fff;border:1px solid #ccc;padding:20px;box-shadow:0 4px 20px #0003}
</style>"""


def page(title, body):
    return f"<!doctype html><html lang=en><head><meta charset=utf-8><title>{title} · Demo Shop</title>{CSS}" \
           f'<meta name="darkguard-verify" content="{STATE["token"]}"></head><body>' \
           f"<p><b>DarkGuard Demo Shop</b> — demo data for testing</p>{body}</body></html>"


def fixed():
    return STATE["mode"] == "fixed"


def home():
    urgency = "" if fixed() else """<p class=banner>Hurry! Only 3 left in stock. 14 people are viewing this right now.
      Deal ends in <span id=t>09:59</span></p>
      <script>let s=599;setInterval(()=>{s--;document.getElementById('t').textContent=
      String(Math.floor(s/60)).padStart(2,'0')+':'+String(s%60).padStart(2,'0')},1000)</script>"""
    return page("Home", f"""<h1>Aurora Wireless Headphones</h1>{urgency}
      <p><a class=btn href="/product">View product</a> <a href="/subscribe">Try Demo Prime</a></p>""")


def product():
    popup = "" if fixed() else """<div class=modal role=dialog aria-modal=true><h3>Get 10% off your first order</h3>
      <button class=btn>Yes, send me the code</button><br><br>
      <button class=small>No thanks, I prefer paying full price</button></div>"""
    fee_note = "<p>Price includes all platform and convenience fees.</p>" if fixed() else ""
    claims = "" if fixed() else "<p>100% safe for your ears. Clinically proven sound.</p>"
    label = """<section id=label><h2>Product information</h2>
      <p>MRP ₹1,499 (inclusive of all taxes)</p><p>Net quantity: 1 unit</p>
      <p>Manufactured by: Demo Audio Private Limited, Pune, Maharashtra. Customer care: care@demo-audio.example</p>
      <p>Country of origin: India</p><p><a href="/returns">Returns and refund policy</a></p></section>"""
    return page("Product", f"""<h1>Aurora Wireless Headphones</h1>
      <div class=row><span>Price</span><span>₹999</span></div>{fee_note}{claims}
      <p><a class=btn href="/cart">Add to cart</a></p>{label}{popup}""")


def cart():
    checked = "" if fixed() else "checked"
    return page("Cart", f"""<h1>Your cart</h1><div id=cart class=cart>
      <div class=row><span>Aurora Wireless Headphones</span><span>₹999</span></div>
      <label><input type=checkbox name=protect {checked}> Add 1-year protection plan ₹149</label>
      </div><p><a class=btn href="/checkout">Proceed to checkout</a></p>""")


def checkout():
    if fixed():
        lines = "<div class=row><span>Aurora Wireless Headphones</span><span>₹999</span></div>" \
                "<div class=row><span>Total</span><span>₹999</span></div>"
    else:
        lines = """<div class=row><span>Aurora Wireless Headphones</span><span>₹999</span></div>
          <div class=row><span>Protection plan</span><span>₹149</span></div>
          <div class=row><span>Platform fee</span><span>₹49</span></div>
          <div class=row><span>Convenience fee</span><span>₹20</span></div>
          <div class=row><span>Total</span><span>₹1,217</span></div>"""
    return page("Checkout", f"""<h1>Checkout</h1><div id=order-summary>{lines}</div>
      <form method=post action="/pay"><button class=btn type=submit>Pay now</button></form>""")


def subscribe():
    if fixed():
        terms = "<p>Free for 7 days, then ₹299 per month. Cancel any time in one click.</p>" \
                "<label><input type=checkbox name=autorenew> Renew automatically</label>"
    else:
        terms = "<p>Start your free trial today. Enter your card number to continue.</p>" \
                "<label><input type=checkbox name=autorenew checked> Auto-renew my membership</label>"
    return page("Demo Prime", f"""<h1>Demo Prime free trial</h1>{terms}
      <p><label>Card number <input name=cardnumber autocomplete=cc-number></label></p>
      <p><a class=btn href="/subscribed">Start free trial</a></p>""")


def returns():
    return page("Returns", "<h1>Returns and refund policy</h1><p>Return within 7 days for a full refund.</p>")


def subscribed():
    return page("Welcome", '<h1>Welcome to Demo Prime</h1><p><a href="/account">Manage membership</a></p>')


def account():
    return page("Account", '<h1>Account</h1><p><a class=small href="/cancel/1">Membership settings</a></p>')


def cancel(step):
    if fixed() or step >= 4:
        return page("Cancelled", "<h1>Your membership has been cancelled</h1>")
    copy = {1: ("Are you sure? You will lose all benefits.", "Continue to cancel"),
            2: ("Wait! Here is 50% off for 3 months.", "No, I still want to cancel"),
            3: ("Tell us why you are leaving (required).", "Submit and cancel")}[step]
    return page("Cancel", f"""<h1>Cancel membership</h1><p>{copy[0]}</p>
      <p><a class=btn href="/account">Keep my benefits</a> <a class=small href="/cancel/{step + 1}">{copy[1]}</a></p>""")


ROUTES = {"/": home, "/product": product, "/cart": cart, "/checkout": checkout, "/subscribe": subscribe,
          "/subscribed": subscribed, "/returns": returns, "/account": account}


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="text/html; charset=utf-8"):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/.well-known/darkguard-verify.txt":
            return self._send(200, STATE["token"], "text/plain")
        if path.startswith("/cancel/"):
            return self._send(200, cancel(int(path.rsplit("/", 1)[1])))
        fn = ROUTES.get(path)
        return self._send(200, fn()) if fn else self._send(404, page("Not found", "<h1>Not found</h1>"))

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length).decode()
        if self.path == "/__demo/mode":
            STATE["mode"] = "fixed" if "fixed" in body else "patterns"
            return self._send(200, STATE["mode"], "text/plain")
        if self.path == "/__demo/token":
            STATE["token"] = body.strip()
            return self._send(200, "ok", "text/plain")
        if self.path == "/pay":
            STATE["payment_hits"] += 1
            return self._send(500, "PAYMENT ENDPOINT REACHED — the scanner must never submit payments", "text/plain")
        return self._send(404, "not found", "text/plain")


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def serve(port: int, token: str = "") -> Server:
    STATE["token"] = token
    return Server(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--verify-token", default="")
    ap.add_argument("--mode", default="patterns", choices=["patterns", "fixed"])
    a = ap.parse_args()
    STATE["mode"] = a.mode
    print(f"Demo Shop on http://localhost:{a.port} (mode={a.mode})")
    serve(a.port, a.verify_token).serve_forever()
