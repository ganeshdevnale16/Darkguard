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
  not_checked: "bg-slate-100 text-slate-600",
};
const RESULT_TEXT: Record<string, string> = {
  match: "matches", partial: "partly matches", mismatch: "different on page", not_found: "not on page",
  found: "found", review: "needs review", not_checked: "not checked",
};

function Result({ value }: { value: string }) {
  return <span className={`inline-block whitespace-nowrap rounded px-2 py-0.5 text-xs font-medium ${RESULT_STYLE[value] ?? "bg-slate-100"}`}>{RESULT_TEXT[value] ?? value}</span>;
}

const BLOCKING = /(^|\.)(amazon\.[a-z.]+|flipkart\.com|meesho\.com|myntra\.com|nykaa\.com|ajio\.com|jiomart\.com)$/i;
const hostOf = (u: string) => { try { return new URL(u).hostname; } catch { return ""; } };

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
  const marketplace = BLOCKING.test(hostOf(url));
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
              <Field label="Screenshot (PNG, JPEG, WebP or PDF; recommended as proof)">
                <input type="file" accept="image/png,image/jpeg,image/webp,application/pdf" onChange={(e) => setShot(e.target.files?.[0] ?? null)} />
              </Field>
            </div>
          )}
          <div>
            <div className="mb-2 text-sm font-medium text-navy">What the page should show <span className="font-normal text-slate-500">(fill what you know; empty fields are skipped)</span></div>
            <div className="grid gap-3 md:grid-cols-3">
              {FIELDS.map(([k, label, ph]) => (
                <Field key={k} label={label}>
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
                <td className="td max-w-xs truncate">{c.url}{c.mode === "pasted" && <span className="ml-1 text-xs text-slate-500">(pasted)</span>}</td>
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
  if (d.loading) return <Loading />;
  if (d.error || !d.data) return <ErrorBox error={d.error} onRetry={d.reload} />;
  const c = d.data;
  const r = c.report ?? {};
  const ai = r.ai;
  return (
    <Page title={`Quick Check ${short(c.id)}`} subtitle={<span className="break-all">{c.url}</span>}
      actions={<Link className="btn-ghost" to="/quick-check">New check</Link>}>
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <Badge value={c.state} /> <span>Checked {fmtDate(c.finished_at ?? c.created_at)}</span>
        <span className="rounded bg-slate-100 px-2 py-0.5 text-xs">{c.mode === "pasted" ? "page text and screenshot supplied by the user" : "page opened by DarkGuard"}</span>
        {r.title && <span className="text-slate-500">Page title: {r.title}</span>}
      </div>
      {c.failure_reason && (
        <div className="card space-y-2 border-amber-300 bg-amber-50 text-sm">
          <p>{c.failure_reason}</p>
          {c.mode !== "pasted" && <Link className="btn" to={`/quick-check?mode=pasted&url=${encodeURIComponent(c.url)}`}>Check this link by pasting the page</Link>}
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
          <Table head={["Finding", "Category", "Severity", "Status"]}>
            {c.findings.map((f: any) => (
              <tr key={f.id}>
                <td className="td"><Link className="font-mono text-navy hover:underline" to={`/findings/${f.id}`}>{short(f.id)}</Link></td>
                <td className="td">{f.category_name}</td>
                <td className="td"><Badge kind="severity" value={f.severity} /></td>
                <td className="td"><Badge value={f.status} /></td>
              </tr>
            ))}
          </Table>
        )}
      </div>
      <div className="card text-sm">
        <h2 className="mb-2 font-semibold text-navy">{c.mode === "pasted" ? "Screenshot (uploaded as evidence)" : "Screenshot (evidence)"}</h2>
        {shot ? <img src={shot} alt="Captured product page" className="max-h-[48rem] rounded border border-slate-200" /> : <p className="text-slate-500">{shotId ? "Loading…" : "No screenshot."}</p>}
        <p className="mt-2 text-xs text-slate-500">{c.mode === "pasted" ? "The pasted text, the screenshot and this report" : "Screenshot, page HTML and this report"} are stored as SHA-256 hashed evidence (see Evidence).</p>
        {!!c.notes?.length && <ul className="mt-2 list-disc pl-5 text-xs text-slate-500">{c.notes.map((n: string, i: number) => <li key={i}>{n}</li>)}</ul>}
      </div>
      </>)}
    </Page>
  );
}
