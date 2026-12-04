"""Playwright journey runner.

Safety rules enforced here:
- every navigation and request is checked by the SSRF guard; navigations must stay on the asset's allow-list
- payment submission is never performed (payment-like clicks and POSTs to payment gateways are blocked)
- CAPTCHA / bot walls stop the scan for manual intervention; nothing tries to bypass them
- downloads are refused (only metadata recorded)
- sensitive inputs are masked in screenshots and DOM snapshots; PII patterns are masked in text
"""
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import Error as PWError
from playwright.sync_api import sync_playwright

from app.core.config import get_settings
from app.scanner.ssrf import BlockedTarget, check_url, host_allowed

EXTRACT_JS = (Path(__file__).with_name("extract.js")).read_text()
EXPAND_JS = (Path(__file__).with_name("expand.js")).read_text()
# One Chromium per process: on small servers (512 MB) two browsers at once get the process killed.
_BROWSER_LOCK = threading.Lock()
MAX_SHOT_HEIGHT = 9000  # px; very long pages are cut here so the screenshot stays small

PAYMENT_CLICK_RE = re.compile(r"\b(pay( now)?|place (your )?order|confirm (and|&) pay|complete purchase|buy now and pay|make payment|submit payment)\b", re.IGNORECASE)
PAYMENT_HOSTS = ("razorpay.com", "paytm.in", "payu.in", "payumoney.com", "ccavenue.com", "cashfree.com", "stripe.com",
                 "paypal.com", "billdesk.com", "phonepe.com", "juspay.in")
BOT_WALL_RE = re.compile(r"(captcha|verify (that )?you are (a )?human|are you a robot|unusual traffic|access denied|"
                         r"checking your browser|cf-challenge|bot detection|not a robot|automated access|"
                         r"request (was )?blocked|looks like all of india is here|retry in \d+\s*s|"
                         r"too many requests|please (wait|try again) (a moment|later)|you have been blocked)", re.IGNORECASE)
BUSY_RE = re.compile(r"(looks like all of india is here|retry in \d+\s*s|too many requests|please (wait|try again) "
                     r"(a moment|later))", re.IGNORECASE)
SENSITIVE_SELECTORS = ("input[type=password]", "input[autocomplete^='cc-']", "input[name*=card i]", "input[name*=cvv i]",
                       "input[name*=otp i]", "input[type=email]", "input[type=tel]", "input[name*=aadhaar i]",
                       "input[name*=pan i]")
PII_PATTERNS = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[email]"),
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "[card-like-number]"),
    (re.compile(r"(?<!\d)(?:\+91[ -]?)?[6-9]\d{9}(?!\d)"), "[phone]"),
    (re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b"), "[aadhaar-like-number]"),
    (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[pan]"),
]
MASK_DOM_JS = """(sels) => { const root = document.documentElement.cloneNode(true);
  for (const s of sels) root.querySelectorAll(s).forEach(i => { i.setAttribute('value', '[masked]'); });
  root.querySelectorAll('script').forEach(s => s.remove());
  return '<!doctype html>' + root.outerHTML; }"""


class ManualIntervention(Exception):
    pass


def mask_text(text: str) -> str:
    for pat, repl in PII_PATTERNS:
        text = pat.sub(repl, text)
    return text


def _mask_data(data: dict) -> dict:
    data["text"] = mask_text(data.get("text", ""))
    for key in ("prices", "checkboxes", "controls", "timers", "dialogs"):
        for item in data.get(key, []):
            for f in ("text", "label", "row", "context"):
                if isinstance(item.get(f), str):
                    item[f] = mask_text(item[f])
    return data


@dataclass
class StepCapture:
    index: int
    label: str
    journey: str
    url: str
    data: dict
    screenshot: bytes
    dom: bytes
    action: dict | None = None


@dataclass
class RunResult:
    captures: list[StepCapture] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    blocked_requests: int = 0
    downloads: list[dict] = field(default_factory=list)


class JourneyRunner:
    def __init__(self, allowed_hosts: list[str], device: str = "desktop", locale: str = "en-IN",
                 max_seconds: int | None = None, log=None, nav_timeout_ms: int = 20000,
                 expand_sections: bool = True):
        self.nav_timeout_ms = nav_timeout_ms
        self.expand_sections = expand_sections  # open collapsed "Product details" sections before reading the page
        self.allowed = [h.lower() for h in allowed_hosts]
        self.device, self.locale = device, locale
        self.deadline = time.monotonic() + (max_seconds or get_settings().scan_timeout_seconds)
        self.log = log or (lambda level, msg, data=None: None)
        self.result = RunResult()

    # ------------------------------------------------------------ network guard
    def _route(self, route):
        req = route.request
        try:
            if req.is_navigation_request():
                check_url(req.url, self.allowed)
            else:
                check_url(req.url, None)  # sub-resources: public addresses only
                host = (urlsplit(req.url).hostname or "").lower()
                if req.method not in ("GET", "HEAD") and not host_allowed(host, self.allowed):
                    raise BlockedTarget(f"{req.method} to third-party host {host}")
                if req.method == "POST" and any(host == h or host.endswith("." + h) for h in PAYMENT_HOSTS):
                    raise BlockedTarget(f"payment gateway submission blocked: {host}")
        except BlockedTarget as e:
            self.result.blocked_requests += 1
            if req.is_navigation_request():
                self.log("warn", f"navigation blocked: {e}", {"url": req.url})
            return route.abort("blockedbyclient")
        return route.continue_()

    # ------------------------------------------------------------ capture
    def _capture(self, page, index: int, label: str, journey: str, action: dict | None) -> StepCapture:
        page.wait_for_load_state("domcontentloaded")
        try:
            page.wait_for_load_state("networkidle", timeout=4000)
        except PWError:
            pass
        expanded = {}
        if self.expand_sections:
            try:
                expanded = page.evaluate(EXPAND_JS) or {}
            except PWError:
                expanded = {}
        data = page.evaluate(EXTRACT_JS)
        if expanded.get("hidden_text"):
            data["hidden_text"] = expanded["hidden_text"]
        if BOT_WALL_RE.search(data.get("text", "")[:3000]) or BOT_WALL_RE.search(data.get("title", "")):
            if BUSY_RE.search(data.get("text", "")[:3000]):
                raise ManualIntervention(f"the site showed a busy/waiting page at {page.url} instead of the content")
            raise ManualIntervention(f"bot protection or CAPTCHA at {page.url}; DarkGuard does not bypass it")
        if data.get("timers"):
            # Re-load to see whether countdown timers reset (a false-urgency signal).
            first = [t["text"] for t in data["timers"]]
            time.sleep(2.5)
            page.reload(wait_until="domcontentloaded")
            again = page.evaluate(EXTRACT_JS)
            data["reload"] = {"timers_before": first, "timers_after": [t["text"] for t in again.get("timers", [])],
                              "seconds_between": 2.5, "text_after": again.get("text", "")[:4000]}
        masks = [page.locator(s) for s in SENSITIVE_SELECTORS]
        try:
            height = int(page.evaluate("Math.max(document.documentElement.scrollHeight, document.body ? document.body.scrollHeight : 0)"))
        except PWError:
            height = 0
        if height > MAX_SHOT_HEIGHT:
            vw = page.viewport_size["width"] if page.viewport_size else 1366
            shot = page.screenshot(full_page=True, mask=masks, type="png",
                                   clip={"x": 0, "y": 0, "width": vw, "height": MAX_SHOT_HEIGHT})
        else:
            shot = page.screenshot(full_page=True, mask=masks, type="png")
        dom = page.evaluate(MASK_DOM_JS, list(SENSITIVE_SELECTORS))
        cap = StepCapture(index, label, journey, page.url, _mask_data(data), shot, mask_text(dom).encode(), action)
        self.result.captures.append(cap)
        self.log("info", f"captured step {index}: {label}", {"url": page.url})
        return cap

    def _click(self, page, step: dict):
        loc = page.locator(step["selector"]) if step.get("selector") else page.get_by_text(step["text"], exact=False)
        loc = loc.first
        label = (loc.inner_text(timeout=5000) or loc.get_attribute("value") or "").strip()
        if PAYMENT_CLICK_RE.search(label):
            raise BlockedTarget(f"payment action not performed: '{label[:60]}'")
        loc.click(timeout=10000)

    def run(self, journeys: list[dict], start_url: str | None = None, crawl: int = 0) -> RunResult:
        s = get_settings()
        with _BROWSER_LOCK, sync_playwright() as p:
            browser = p.chromium.launch(executable_path=s.chromium_path or None,
                                        args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu",
                                              "--renderer-process-limit=2", "--disable-extensions",
                                              "--js-flags=--max-old-space-size=256"])
            try:
                for j in journeys:
                    self._run_journey(browser, j)
                if crawl and start_url:
                    self._crawl(browser, start_url, crawl)
            finally:
                browser.close()
        return self.result

    def _new_page(self, browser):
        opts = {"locale": self.locale, "accept_downloads": False, "service_workers": "block",
                "viewport": {"width": 1366, "height": 900}}
        if self.device == "mobile":
            opts.update(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                        user_agent="Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131 Mobile Safari/537.36")
        ctx = browser.new_context(**opts)
        ctx.route("**/*", self._route)
        page = ctx.new_page()
        page.on("download", lambda d: self.result.downloads.append({"url": d.url, "suggested_filename": d.suggested_filename}))
        page.set_default_timeout(20000)
        page.set_default_navigation_timeout(self.nav_timeout_ms)
        return ctx, page

    def _run_journey(self, browser, journey: dict):
        name = journey.get("name", "main")
        ctx, page = self._new_page(browser)
        try:
            for i, step in enumerate(journey.get("steps", [])):
                if time.monotonic() > self.deadline:
                    self.result.notes.append("time limit reached; journey stopped early")
                    break
                act = step.get("action")
                try:
                    if act == "goto":
                        check_url(step["url"], self.allowed)
                        page.goto(step["url"], wait_until="domcontentloaded")
                    elif act == "click":
                        self._click(page, step)
                    elif act == "fill":
                        page.locator(step["selector"]).first.fill(str(step.get("value", "")))
                    elif act == "check":
                        page.locator(step["selector"]).first.check()
                    elif act == "uncheck":
                        page.locator(step["selector"]).first.uncheck()
                    elif act == "select":
                        page.locator(step["selector"]).first.select_option(str(step.get("value")))
                    elif act == "wait":
                        page.wait_for_timeout(min(int(step.get("ms", 1000)), 10000))
                    elif act != "capture":
                        self.result.notes.append(f"unknown step action ignored: {act}")
                        continue
                except BlockedTarget as e:
                    self.result.notes.append(str(e))
                    self.log("warn", str(e))
                    break
                except PWError as e:
                    self.result.notes.append(f"step {i} ({act}) failed: {str(e).splitlines()[0][:200]}")
                    self.log("warn", f"step {i} failed", {"error": str(e)[:300]})
                    break
                if act in ("goto", "click", "capture") or step.get("capture"):
                    self._capture(page, len(self.result.captures), step.get("label") or f"{name} step {i}", name, step)
        finally:
            ctx.close()

    def _crawl(self, browser, start_url: str, max_pages: int):
        ctx, page = self._new_page(browser)
        seen, queue = set(), [start_url]
        try:
            while queue and len(seen) < max_pages and time.monotonic() < self.deadline:
                url = queue.pop(0).split("#")[0]
                if url in seen:
                    continue
                seen.add(url)
                try:
                    check_url(url, self.allowed)
                    page.goto(url, wait_until="domcontentloaded")
                    cap = self._capture(page, len(self.result.captures), f"crawl: {urlsplit(url).path or '/'}", "crawl",
                                        {"action": "goto", "url": url})
                except (BlockedTarget, PWError) as e:
                    self.result.notes.append(f"skipped {url}: {str(e).splitlines()[0][:160]}")
                    continue
                for link in cap.data.get("links", []):
                    link = urljoin(url, link).split("#")[0]
                    if link not in seen and link not in queue and host_allowed(urlsplit(link).hostname or "", self.allowed):
                        queue.append(link)
        finally:
            ctx.close()
