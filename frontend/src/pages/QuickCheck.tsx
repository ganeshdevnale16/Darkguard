import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { blobUrl, get, post, upload } from "../api";
import { useAuth } from "../auth";
import { Badge, Empty, ErrorBox, Field, Loading, Page, Table, fmtDate, short, useAction, useLoad } from "../components/ui";

const FIELDS: [string, string, string][] = [
  ["name", "Product name", "ErgoLift Aluminium Laptop Stand"],
  ["brand", "Brand", "DeskNest"],
  ["mrp", "MRP (₹)", "2999"],
  ["selling_price", "Selling price (₹)", "1499"],
  ["net_quantity", "Net quantity", "1 N / 500 g / 200 ml"],
  ["manufacturer", "Manufacturer / packer / importer", "DeskNest Products Private Limited"],
  ["country_of_origin", "Country of origin", "India"],
  ["fssai_licence", "FSSAI licence no. (food only)", "14-digit number"],
  ["seller", "Seller name", ""],
];

const RESULT_STYLE: Record<string, string> = {
  match: "bg-green-100 text-green-800",
  partial: "bg-amber-100 text-amber-800",
  mismatch: "bg-red-100 text-red-800",
  not_found: "bg-slate-200 text-slate-700",
  found: "bg-green-100 text-green-800",
  review: "bg-amber-100 text-amber-800",
  none_seen: "bg-emerald-100 text-emerald-800",
  not_checked: "bg-slate-100 text-slate-600",
};
const RESULT_TEXT: Record<string, string> = {
  match: "matches", partial: "partly matches", mismatch: "different on page", not_found: "not on page",
  found: "found", review: "needs review", not_checked: "not checked", none_seen: "none seen",
};

function Result({ value }: { value: string }) {
  return <span className={`inline-block whitespace-nowrap rounded px-2 py-0.5 text-xs font-medium ${RESULT_STYLE[value] ?? "bg-slate-100"}`}>{RESULT_TEXT[value] ?? value}</span>;
}

const BLOCKING = /(^|\.)(amazon\.[a-z.]+|flipkart\.com|meesho\.com|myntra\.com|nykaa\.com|ajio\.com|jiomart\.com)$/i;
const hostOf = (u: string) => { try { return new URL(u).hostname; } catch { return ""; } };

function ExtensionSetup() {
  const { org, user, can } = useAuth();
  const [code, setCode] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const a = useAction();
  const create = () => a.run(async () => {
    const r = await post<{ key: string }>(`/orgs/${org!.id}/api-keys`, {
      name: `Browser extension (${user?.email ?? "user"})`.slice(0, 100), scopes: ["scan.start", "finding.view"], expires_in_days: 365,
    });
    const json = JSON.stringify({ u: window.location.origin, o: org!.id, k: r.key, n: org!.name });
    setCode(btoa(unescape(encodeURIComponent(json))));
  });
  return (
    <div className="card space-y-2 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><b className="text-navy">Browser extension: check any page in one click</b> <span className="text-slate-500">(Amazon, Flipkart, Meesho and any other site you can open)</span></div>
        <button type="button" className="btn-ghost" onClick={() => setOpen(!open)}>{open ? "Hide" : "Set up"}</button>
      </div>
      {open && (
        <ol className="list-decimal space-y-2 pl-5">
          <li><a className="font-medium text-navy underline" href="/darkguard-extension.zip" download>Download the extension</a> and unzip it.</li>
          <li>In Chrome open <code>chrome://extensions</code> (Edge: <code>edge://extensions</code>), switch on <b>Developer mode</b>, click <b>Load unpacked</b> and choose the <code>darkguard-extension</code> folder. Pin it to the toolbar.</li>
          <li>
            {can("apikey.manage") ? <button type="button" className="btn" disabled={a.busy} onClick={create}>Create setup code</button>
              : <span>Ask an organization owner or admin to create a setup code for you (it needs an API key).</span>}
            {code && (
              <div className="mt-2 space-y-1">
                <textarea className="input h-20 font-mono text-xs" readOnly value={code} onFocus={(e) => e.target.select()} />
                <button type="button" className="btn-ghost" onClick={() => navigator.clipboard?.writeText(code)}>Copy</button>
                <p className="text-xs text-slate-500">Shown once. It holds an API key for this organization (valid 1 year; revoke it in Users &amp; Access). Do not share it.</p>
              </div>
            )}
            <ErrorBox error={a.error} />
          </li>
          <li>Click the DarkGuard icon in Chrome and paste the setup code. Then open any product page, click the icon, tick the box and press <b>Check with DarkGuard</b>. The result opens here.</li>
        </ol>
      )}
    </div>
  );
}

export function QuickChecks() {
  const { org, can } = useAuth();
  const nav = useNavigate();
  const list = useLoad(() => get<any[]>(`/orgs/${org!.id}/quick-checks`), [org?.id]);
  const [sp] = useSearchParams();
  const [url, setUrl] = useState(sp.get("url") ?? "");
  const [product, setProduct] = useState<Record<string, string>>({});
  const [attest, setAttest] = useState(false);
  const [useAi, setUseAi] = useState(true);
  const [mode, setMode] = useState<"browser" | "pasted">(sp.get("mode") === "pasted" ? "pasted" : "browser");
  const [touchedMode, setTouchedMode] = useState(sp.has("mode"));
  const [pageText, setPageText] = useState("");
  const [shot, setShot] = useState<File | null>(null);
  const a = useAction();
  const fill = useAction();
  const [filled, setFilled] = useState<Record<string, string>>({});
  const autofill = () => fill.run(async () => {
    const r = await post<Record<string, { value: string; source: string }>>(`/orgs/${org!.id}/quick-checks/extract`, { page_text: pageText, use_ai: useAi });
    const vals = Object.fromEntries(Object.entries(r).map(([k, v]) => [k, v.value.replace(/,/g, k === "mrp" || k === "selling_price" ? "" : ",")]));
    setProduct((p) => ({ ...p, ...vals }));
    setFilled(Object.fromEntries(Object.entries(r).map(([k, v]) => [k, v.source])));
  }, "Details filled in from the page text. Check them and change anything that is wrong.");
  const marketplace = BLOCKING.test(hostOf(url)) && !org?.is_demo;  // demo workspace: sample pages, any link works
  useEffect(() => { if (marketplace && !touchedMode) setMode("pasted"); }, [marketplace, touchedMode]);
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    a.run(async () => {
      let r: { id: string };
      if (mode === "pasted") {
        const f = new FormData();
        f.append("url", url);
        f.append("page_text", pageText);
        f.append("product", JSON.stringify(product));
        f.append("attest", String(attest));
        f.append("use_ai", String(useAi));
        if (shot) f.append("screenshot", shot);
        r = await upload<{ id: string }>(`/orgs/${org!.id}/quick-checks/pasted`, f);
      } else {
        r = await post<{ id: string }>(`/orgs/${org!.id}/quick-checks`, { url, product, attest, use_ai: useAi });
      }
      nav(`/quick-check/${r.id}`);
    });
  };
  return (
    <Page title="Quick Check" subtitle="Paste any product page link and the details the product should show. DarkGuard opens that one page, compares it with your details and looks for dark patterns. Every result comes with proof: the quoted page text and a hashed screenshot.">
      {can("scan.start") && <ExtensionSetup />}
      {can("scan.start") && (
        <form className="card space-y-4" onSubmit={submit}>
          <Field label="Product page link" hint="One public page, e.g. https://store.example.com/product/laptop-stand. Only this page is opened: no clicks, logins or forms.">
            <input className="input" type="url" required placeholder="https://" value={url} onChange={(e) => setUrl(e.target.value)} />
          </Field>
          <div className="flex flex-wrap gap-2 text-sm" role="radiogroup" aria-label="How to read the page">
            {([["browser", "Open the link for me"], ["pasted", "I'll paste the page (Amazon, Flipkart, Meesho…)"]] as const).map(([v, l]) => (
              <button type="button" key={v} role="radio" aria-checked={mode === v} onClick={() => { setMode(v); setTouchedMode(true); }}
                className={`rounded-md border px-3 py-1.5 ${mode === v ? "border-navy bg-navy text-white" : "border-slate-300 bg-white"}`}>{l}</button>
            ))}
          </div>
          {mode === "browser" && marketplace && <p className="rounded-md bg-amber-50 p-2 text-xs text-charcoal">Marketplaces usually block automated visits, and DarkGuard does not get around that. Use "I'll paste the page" for this link.</p>}
          {mode === "pasted" && (
            <div className="space-y-3 rounded-md border border-slate-200 bg-mist p-3">
              <ol className="list-decimal space-y-0.5 pl-5 text-xs text-slate-600">
                <li>Open the product link in your own browser (signed out is fine).</li>
                <li>Click on the page, press <b>Ctrl+A</b> then <b>Ctrl+C</b> (Mac: Cmd+A, Cmd+C) and paste below. Scroll down first so "Product information" is loaded.</li>
                <li>Take a screenshot of the page as proof (Windows: Win+Shift+S; Mac: Cmd+Shift+4) and attach it.</li>
              </ol>
              <Field label="Page text">
                <textarea className="input h-40 text-xs" required value={pageText} onChange={(e) => setPageText(e.target.value)} placeholder="Paste the whole page text here" />
              </Field>
              <div className="flex flex-wrap items-center gap-2">
                <button type="button" className="btn-ghost" disabled={fill.busy || pageText.length < 40} onClick={autofill}>{fill.busy ? "Reading…" : "Auto-fill details from page text"}</button>
                <span className="text-xs text-slate-500">Optional: leave details empty and DarkGuard lists what the page declares and what is missing.</span>
              </div>
              <ErrorBox error={fill.error} />
              {fill.ok && <p className="text-xs text-green-700">{fill.ok}</p>}
              <Field label="Screenshot (PNG, JPEG, WebP or PDF; recommended as proof)">
                <input type="file" accept="image/png,image/jpeg,image/webp,application/pdf" onChange={(e) => setShot(e.target.files?.[0] ?? null)} />
              </Field>
            </div>
          )}
          <div>
            <div className="mb-2 text-sm font-medium text-navy">What the page should show <span className="font-normal text-slate-500">(fill what you know; empty fields are skipped)</span></div>
            <div className="grid gap-3 md:grid-cols-3">
              {FIELDS.map(([k, label, ph]) => (
                <Field key={k} label={filled[k] ? `${label} · from page (${filled[k] === "ai" ? "AI" : "rules"})` : label}>
                  <input className="input" placeholder={ph} value={product[k] ?? ""} onChange={(e) => setProduct((p) => ({ ...p, [k]: e.target.value }))} />
                </Field>
              ))}
            </div>
          </div>
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-1" checked={attest} onChange={(e) => setAttest(e.target.checked)} required />
            <span>This page is publicly available and I am allowed to check it (our own store, a client who asked us, or a seller listing we are responsible for). DarkGuard respects the site's robots.txt and stops at CAPTCHAs.</span>
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={useAi} onChange={(e) => setUseAi(e.target.checked)} />
            Also ask the AI provider (Integrations &amp; AI) for a second opinion. Its quotes are only accepted if they are really on the page.
          </label>
          <ErrorBox error={a.error} />
          <button className="btn" disabled={a.busy}>{a.busy ? (mode === "pasted" ? "Checking…" : "Opening the page and checking… (up to a minute)") : "Run check"}</button>
        </form>
      )}
      <div className="card">
        <h2 className="mb-2 font-semibold text-navy">Previous checks</h2>
        <ErrorBox error={list.error} onRetry={list.reload} />
        {list.loading ? <Loading /> : !list.data?.length ? <Empty title="No checks yet">Run your first check above.</Empty> : (
          <Table head={["Check", "Page", "Product", "State", "Matches", "Different", "Not on page", "Dark patterns", "When"]}>
            {list.data.map((c) => (
              <tr key={c.id} className="hover:bg-mist">
                <td className="td"><Link className="font-mono text-navy hover:underline" to={`/quick-check/${c.id}`}>{short(c.id)}</Link></td>
                <td className="td max-w-xs truncate">{c.url}{c.mode !== "browser" && <span className="ml-1 text-xs text-slate-500">({c.mode})</span>}</td>
                <td className="td">{c.product_name ?? "—"}</td>
                <td className="td"><Badge value={c.state} /></td>
                <td className="td">{c.summary.match + c.summary.partial}</td>
                <td className="td">{c.summary.mismatch ? <b className="text-red-700">{c.summary.mismatch}</b> : 0}</td>
                <td className="td">{c.summary.not_found}</td>
                <td className="td">{c.findings_count}</td>
                <td className="td">{fmtDate(c.created_at)}</td>
              </tr>
            ))}
          </Table>
        )}
      </div>
    </Page>
  );
}

export function QuickCheckDetail() {
  const { org } = useAuth();
  const { id } = useParams();
  const d = useLoad(() => get<any>(`/orgs/${org!.id}/quick-checks/${id}`), [org?.id, id]);
  const [shot, setShot] = useState<string | null>(null);
  const shotId = d.data?.report?.screenshot_evidence_id;
  useEffect(() => {
    if (shotId) blobUrl(`/orgs/${org!.id}/evidence/${shotId}/content`).then(setShot).catch(() => setShot(null));
  }, [shotId, org]);
  const running = d.data && ["queued", "running"].includes(d.data.state);
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => d.reload(), 5000);
    return () => clearInterval(t);
  }, [running]); // eslint-disable-line react-hooks/exhaustive-deps
  if (d.loading && !d.data) return <Loading />;
  if (d.error || !d.data) return <ErrorBox error={d.error} onRetry={d.reload} />;
  const c = d.data;
  const r = c.report ?? {};
  const ai = r.ai;
  return (
    <Page title={`Quick Check ${short(c.id)}`} subtitle={<span className="break-all">{c.url}</span>}
      actions={<Link className="btn-ghost" to="/quick-check">New check</Link>}>
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <Badge value={c.state} /> <span>Checked {fmtDate(c.finished_at ?? c.created_at)}</span>
        <span className="rounded bg-slate-100 px-2 py-0.5 text-xs">{c.mode === "pasted" ? "page text and screenshot supplied by the user" : c.mode === "extension" ? "sent from the user's browser (extension)" : c.mode === "demo" ? "demo workspace: sample page (DEMO DATA), live site not opened" : "page opened by DarkGuard"}</span>
        {r.title && <span className="text-slate-500">Page title: {r.title}</span>}
      </div>
      {running && (
        <div className="card p-4 text-sm text-slate-700">
          Opening the page and reading it… this usually takes 20–60 seconds. This page refreshes by itself.
        </div>
      )}
      {c.failure_reason && (
        <div className="card space-y-2 border-amber-300 bg-amber-50 text-sm">
          <p>{c.failure_reason}</p>
          {c.mode === "browser" && <Link className="btn" to={`/quick-check?mode=pasted&url=${encodeURIComponent(c.url)}`}>Check this link by pasting the page</Link>}
        </div>
      )}
      {!!r.extracted?.length && (
        <div className="card">
          <h2 className="mb-2 font-semibold text-navy">Details found on the page</h2>
          <Table head={["Detail", "On the page", "Proof", "Read by"]}>
            {r.extracted.map((f: any) => (
              <tr key={f.field} className="align-top">
                <td className="td font-medium">{f.label}</td>
                <td className="td">{f.status === "missing" ? <span className="inline-block rounded bg-red-100 px-2 py-0.5 text-xs font-medium text-red-800">missing</span> : f.value}</td>
                <td className="td text-xs">{f.quote ? <q>{f.quote}</q> : <span className="text-slate-500">{f.note}</span>}</td>
                <td className="td text-xs">{f.source === "ai" ? "AI (quote checked on page)" : f.source === "rules" ? "rules" : "—"}</td>
              </tr>
            ))}
          </Table>
          <p className="mt-2 text-xs text-slate-500">"Missing" means the declaration was not found in the captured page text. It may be shown elsewhere (e.g. in an image or on the pack); a reviewer confirms.</p>
        </div>
      )}
      {!!r.fields?.length && (
        <div className="card">
          <h2 className="mb-2 font-semibold text-navy">Product details: your data vs the page</h2>
          <Table head={["Detail", "You entered", "Result", "Proof from the page"]}>
            {r.fields.map((f: any) => (
              <tr key={f.field} className="align-top">
                <td className="td font-medium">{f.label}</td>
                <td className="td">{f.expected}</td>
                <td className="td"><Result value={f.result} />{f.found && <div className="mt-1 text-xs text-slate-600">page: {f.found}</div>}</td>
                <td className="td text-xs">{f.quote ? <q className="text-charcoal">{f.quote}</q> : <span className="text-slate-500">{f.note}</span>}{f.quote && f.note && <div className="mt-1 text-slate-500">{f.note}</div>}</td>
              </tr>
            ))}
          </Table>
        </div>
      )}
      {ai && (
        <div className="card text-sm">
          <h2 className="mb-1 font-semibold text-navy">AI second opinion</h2>
          <p className="mb-2 text-slate-600">{ai.summary}</p>
          <Table head={["Detail", "AI verdict", "Quoted proof", "Proof checked"]}>
            {ai.fields.map((f: any, i: number) => (
              <tr key={i} className="align-top">
                <td className="td">{f.field}</td>
                <td className="td"><Result value={f.verdict} /></td>
                <td className="td text-xs">{f.page_quote ? <q>{f.page_quote}</q> : "—"}<div className="text-slate-500">{f.note}</div></td>
                <td className="td">{f.verdict === "not_found" ? "—" : f.quote_verified ? <span className="text-green-700">on the page</span> : <span className="text-red-700">not on the page: ignored</span>}</td>
              </tr>
            ))}
          </Table>
        </div>
      )}
      {c.state === "completed" && !ai && <p className="text-xs text-slate-500">No AI second opinion: AI was switched off or no provider is set up in Integrations &amp; AI. The rule-based comparison above does not need AI.</p>}
      {r.label_checks && (
        <div className="card">
          <h2 className="mb-2 font-semibold text-navy">Label and disclosure checks</h2>
          <Table head={["Check", "Result", "What was found"]}>
            {Object.entries(r.label_checks).map(([k, v]: [string, any]) => (
              <tr key={k} className="align-top">
                <td className="td">{v.label}</td>
                <td className="td"><Result value={v.result} /></td>
                <td className="td text-xs">{v.matches?.length ? v.matches.join(" · ") : v.detail || "—"}</td>
              </tr>
            ))}
          </Table>
        </div>
      )}
      {c.state === "completed" && (<>
      <div className="card">
        <h2 className="mb-2 font-semibold text-navy">Potential dark patterns on this page</h2>
        {!c.findings?.length ? <p className="text-sm text-slate-600">None detected on this page. Checkout and subscription patterns need a journey scan of a verified asset.</p> : (
          <><Table head={["Category", "Why it was flagged", "Severity", "Stage", ""]}>
            {c.findings.map((f: any) => (
              <tr key={f.id} className="align-top">
                <td className="td whitespace-nowrap font-medium">{f.category_name}
                  {f.guideline_reference && <div className="text-xs font-normal text-slate-400">{f.guideline_reference}</div>}</td>
                <td className="td max-w-xl">
                  <div>{f.observation}</div>
                  <div className="mt-1 text-xs text-slate-500">
                    Check matched: {(f.rules ?? []).map((r: any) => `${r.name} (${r.id})`).join(", ") || "—"} · scanner {Math.round(f.confidence * 100)}% sure
                  </div>
                </td>
                <td className="td"><Badge kind="severity" value={f.severity} /></td>
                <td className="td"><Badge kind="finding" value={f.status} /></td>
                <td className="td whitespace-nowrap"><Link className="text-navy hover:underline" to={`/findings/${f.id}`}>Evidence & details →</Link></td>
              </tr>
            ))}
          </Table>
          <p className="mt-2 text-xs text-slate-500">These are automated observations, not legal conclusions. A reviewer confirms or dismisses each one on the Findings page.</p></>
        )}
      </div>
      <div className="card text-sm">
        <h2 className="mb-2 font-semibold text-navy">{c.mode === "demo" ? "Screenshot (sample page, DEMO DATA)" : c.mode !== "browser" ? "Screenshot (uploaded as evidence)" : "Screenshot (evidence)"}</h2>
        {shot ? <img src={shot} alt="Captured product page" className="max-h-[48rem] rounded border border-slate-200" /> : <p className="text-slate-500">{shotId ? "Loading…" : "No screenshot."}</p>}
        <p className="mt-2 text-xs text-slate-500">{c.mode !== "browser" ? "The page text, the screenshot and this report" : "Screenshot, page HTML and this report"} are stored as SHA-256 hashed evidence (see Evidence).</p>
        {!!c.notes?.length && <ul className="mt-2 list-disc pl-5 text-xs text-slate-500">{c.notes.map((n: string, i: number) => <li key={i}>{n}</li>)}</ul>}
      </div>
      </>)}
    </Page>
  );
}
