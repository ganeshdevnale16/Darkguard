// DarkGuard browser extension: sends the page the user is viewing to their DarkGuard workspace (Quick Check).
const $ = (id) => document.getElementById(id);
const show = (id, on) => $(id).classList.toggle("hidden", !on);
const msg = (text, err = false) => { $("msg").textContent = text; $("msg").className = err ? "err" : "muted"; };

function parseCode(code) {
  const cfg = JSON.parse(decodeURIComponent(escape(atob(code.trim()))));
  if (!cfg.u || !cfg.o || !cfg.k) throw new Error("incomplete setup code");
  return { base: cfg.u.replace(/\/+$/, ""), org: cfg.o, key: cfg.k, name: cfg.n || cfg.u };
}

async function render() {
  const { cfg } = await chrome.storage.local.get("cfg");
  show("setup", !cfg);
  show("check", !!cfg);
  if (!cfg) return;
  $("ws").textContent = cfg.name;
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  $("page").textContent = tab?.url || "";
}

$("save").onclick = async () => {
  try {
    await chrome.storage.local.set({ cfg: parseCode($("code").value) });
    msg("Saved.");
    render();
  } catch (e) {
    msg("That setup code is not valid: " + e.message, true);
  }
};

$("reset").onclick = async () => { await chrome.storage.local.remove("cfg"); msg(""); render(); };

$("go").onclick = async () => {
  if (!$("attest").checked) return msg("Tick the confirmation first.", true);
  const { cfg } = await chrome.storage.local.get("cfg");
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !/^https?:/.test(tab.url || "")) return msg("Open a product page (http/https) first.", true);
  $("go").disabled = true;
  msg("Reading the page…");
  try {
    const [{ result: page }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: readPage,
    });
    const shot = await chrome.tabs.captureVisibleTab(tab.windowId, { format: "png" });
    const blob = await (await fetch(shot)).blob();
    const form = new FormData();
    form.append("url", page.url);
    form.append("page_text", page.text);
    form.append("title", page.title || "");
    form.append("product", "{}");
    form.append("attest", "true");
    form.append("use_ai", String($("ai").checked));
    form.append("via", "extension");
    form.append("screenshot", blob, "screenshot.png");
    msg("Checking in DarkGuard…");
    const r = await fetch(`${cfg.base}/api/v1/orgs/${cfg.org}/quick-checks/pasted`, {
      method: "POST", headers: { Authorization: `Bearer ${cfg.key}` }, body: form,
    });
    const body = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof body.detail === "string" ? body.detail : `DarkGuard answered ${r.status}`);
    chrome.tabs.create({ url: `${cfg.base}/quick-check/${body.id}` });
    msg("Done. The result opened in a new tab.");
  } catch (e) {
    msg("Could not check this page: " + e.message, true);
  } finally {
    $("go").disabled = false;
  }
};

render();


// Runs inside the product page: opens collapsed "Product details / Specifications" sections (only disclosure
// buttons, never links or form submits), then reads the visible text plus text still hidden in closed sections.
async function readPage() {
  const expand = async () => {
  // Open collapsed "Product details / Specifications / Additional information" sections so their text is read.
  // Only disclosure widgets are touched: <details>, and buttons with aria-expanded=false whose label is about
  // product information. Never links that navigate, form submits, or anything inside a form.
  const INFO = /(product|item|additional|more)\s*(details|info|information|description)|specification|description|manufactur|importer|packer|country of origin|legal|disclaimer|delivery|return|warranty|about (this|the) (item|product)|highlights|features/i;
  let opened = 0;
  document.querySelectorAll('details:not([open])').forEach(d => { d.open = true; opened++; });
  const cands = [...document.querySelectorAll('[aria-expanded="false"]')].filter(el => {
    if (el.closest('form, nav, header')) return false;
    if (el.tagName === 'A' && (el.getAttribute('href') || '').replace(/^#.*/, '')) return false;
    if (el.form) return false;  // never a button that would submit a form
    return INFO.test((el.innerText || el.getAttribute('aria-label') || '').slice(0, 80));
  }).slice(0, 12);
  for (const el of cands) { try { el.click(); opened++; } catch (e) {} }
  if (opened) await new Promise(r => setTimeout(r, 900));
  // Text that is still in the page but hidden (closed accordions that keep their content in the DOM).
  const KEY = /m\.?r\.?p|manufactur|packed by|marketed by|importer|country of origin|net\s*(qty|quantity|weight|wt|content)|customer care/i;
  const seen = new Set(), hidden = [];
  for (const el of document.querySelectorAll('body div, body section, body li, body p, body dl, body table')) {
    if (el.offsetParent !== null || el.closest('script,style,noscript,template')) continue;
    const t = (el.textContent || '').replace(/\s+/g, ' ').trim();
    if (t.length < 8 || t.length > 3000 || !KEY.test(t) || seen.has(t)) continue;
    if ([...seen].some(s => s.includes(t))) continue;
    seen.add(t); hidden.push(t);
    if (hidden.join(' ').length > 8000) break;
  }
  return {opened, hidden_text: hidden.join('\n').slice(0, 8000)};
};
  const ex = await expand();
  let text = document.body?.innerText || "";
  if (ex.hidden_text) text += "\n[collapsed section] " + ex.hidden_text;
  return { text: text.slice(0, 300000), title: document.title, url: location.href };
}
