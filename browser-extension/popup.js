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
      func: () => ({ text: (document.body?.innerText || "").slice(0, 300000), title: document.title, url: location.href }),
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
