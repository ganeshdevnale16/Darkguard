import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { blobUrl, get, post, qs } from "../api";
import { useAuth } from "../auth";
import { Badge, Empty, ErrorBox, Field, Loading, Page, Table, fmtDate, short, useAction, useLoad } from "../components/ui";

const SCAN_TYPES = [
  ["single_url", "Single URL(s)"], ["website", "Website crawl"], ["product", "Product pages"], ["checkout", "Checkout journey"],
  ["subscription", "Subscription + cancellation journeys"], ["marketplace_page", "Marketplace page"], ["journey", "Custom journey"],
];
// Journeys for the DeskNest demonstration store (demo-store/). Adjust the button texts for other sites.
const TEMPLATES: Record<string, (b: string) => object[]> = {
  checkout: (b) => [{ name: "checkout", steps: [
    { action: "goto", url: `${b}/`, label: "Home" }, { action: "goto", url: `${b}/product`, label: "Product" },
    { action: "click", text: "No thanks, I prefer paying full price", label: "Popup closed" },
    { action: "click", text: "Add to cart", label: "Cart" }, { action: "click", text: "Proceed to checkout", label: "Checkout" },
    { action: "click", text: "Continue to payment", label: "Payment page (test mode)" },
    { action: "click", text: "Pay now", label: "Pay now (never pressed)" }] }],
  subscription: (b) => [
    { name: "signup", steps: [{ action: "goto", url: `${b}/club`, label: "Trial offer" }, { action: "click", text: "Start free trial", label: "Subscribed" }] },
    { name: "cancel", steps: [{ action: "goto", url: `${b}/account`, label: "Account" },
      { action: "click", text: "Manage membership", label: "Cancel 1" }, { action: "click", text: "Continue to cancel", label: "Cancel 2" },
      { action: "click", text: "No, I still want to cancel", label: "Cancel 3" }, { action: "click", text: "Confirm cancellation", label: "Cancelled" }] }],
};

export function Scans() {
  const { org, can } = useAuth();
  const [sp] = useSearchParams();
  const list = useLoad(() => get(`/orgs/${org!.id}/scans${qs({ state: sp.get("state") })}`), [org?.id, sp.toString()]);
  const assets = useLoad(() => get(`/orgs/${org!.id}/assets`), [org?.id]);
  const names = Object.fromEntries((assets.data ?? []).map((a: any) => [a.id, a.name]));
  return (
    <Page title="Scan Engine" subtitle="Browser scans run in isolated workers. Payments are never submitted and CAPTCHAs are never bypassed."
      actions={can("scan.start") && <Link className="btn" to="/scans/new">New scan</Link>}>
      <ErrorBox error={list.error} onRetry={list.reload} />
      {list.loading ? <Loading /> : !list.data?.length ? <Empty title="No scans yet">Verify an asset, then start a scan.</Empty> : (
        <Table head={["Scan", "Asset", "Type", "State", "Pages", "Detections", "Started", "Finished"]}>
          {list.data.map((s: any) => (
            <tr key={s.id} className="hover:bg-mist">
              <td className="td"><Link className="font-mono text-navy hover:underline" to={`/scans/${s.id}`}>{short(s.id)}</Link></td>
              <td className="td">{names[s.asset_id] ?? short(s.asset_id)}</td>
              <td className="td">{s.scan_type}</td>
              <td className="td"><Badge value={s.state} /></td>
              <td className="td">{s.pages_captured}</td>
              <td className="td">{s.findings_count}</td>
              <td className="td">{fmtDate(s.started_at)}</td>
              <td className="td">{fmtDate(s.finished_at)}</td>
            </tr>
          ))}
        </Table>
      )}
    </Page>
  );
}

type Check = { id: string; name: string; description: string; available: boolean; applicable: boolean; reason: string | null; needs_ai: boolean };
type CheckCategory = { code: string; name: string; annexure_item: number; detector_available: boolean; checks: Check[] };
type Listing = { id: string; external_id: string; title: string; price: number | null; mrp: number | null; demo: boolean };
type Framework = { framework: string; title: string; version: string; status: string };
const inr = (v: number | null) => (v == null ? "—" : `₹${v.toLocaleString("en-IN")}`);

export function NewScan() {
  const { org } = useAuth();
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const assets = useLoad(() => get(`/orgs/${org!.id}/assets`), [org?.id]);
  const verified = (assets.data ?? []).filter((a: any) => a.authorization_status === "verified");
  const [assetId, setAssetId] = useState(sp.get("asset") ?? "");
  const [type, setType] = useState("single_url");
  const [urls, setUrls] = useState("");
  const [journeys, setJourneys] = useState("");
  const [rules, setRules] = useState<string[]>([]);
  const [skus, setSkus] = useState<string[]>([]);
  const [device, setDevice] = useState("desktop");
  const [maxPages, setMaxPages] = useState(10);
  const [useAi, setUseAi] = useState(true);
  const [framework, setFramework] = useState("IN-CCPA-2023");
  const fws = useLoad<Framework[]>(() => get("/frameworks"), []);
  const a = useAction();
  const asset = verified.find((x: any) => x.id === assetId);
  const connId: string | null = asset?.marketplace_connection_id ?? null;
  const base = asset?.base_url?.replace(/\/$/, "") ?? "https://example.com";
  const needsJourney = !connId && ["checkout", "subscription", "journey"].includes(type);
  const context = connId ? "listings" : type;
  const tree = useLoad<CheckCategory[]>(() => get(`/orgs/${org!.id}/frameworks/${framework}/checks${qs({ scan_type: context })}`), [org?.id, context, framework]);
  const applicable = (tree.data ?? []).flatMap((c) => c.checks.filter((k) => k.applicable).map((k) => k.id));

  useEffect(() => {
    if (!assetId && verified.length) setAssetId(verified[0].id);
  }, [verified, assetId]);
  // New scan context: select every check that can run there.
  useEffect(() => { setRules(applicable); }, [tree.data]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setSkus([]); }, [connId]);

  const chosenCats = (tree.data ?? []).filter((c) => c.checks.some((k) => rules.includes(k.id))).map((c) => c.code);
  const canStart = rules.length > 0 && (!connId || skus.length > 0);

  return (
    <Page title="New scan">
      {assets.loading ? <Loading /> : !verified.length ? <Empty title="No verified assets">Verify ownership of an asset first (Digital Assets).</Empty> : (
        <form className="card max-w-4xl space-y-4" onSubmit={(e) => {
          e.preventDefault();
          a.run(async () => {
            const body: any = { asset_id: assetId, framework, categories: chosenCats, rules, use_ai: useAi };
            if (connId) body.listing_ids = skus;
            else {
              Object.assign(body, { scan_type: type, device, max_pages: maxPages });
              if (needsJourney) body.journeys = JSON.parse(journeys || "[]");
              else body.target_urls = urls.split(/\s+/).filter(Boolean);
            }
            const s = await post(`/orgs/${org!.id}/scans`, body);
            nav(`/scans/${s.id}`);
          });
        }}>
          <div className="grid gap-3 md:grid-cols-3">
            <Field label="Asset"><select className="input" value={assetId} onChange={(e) => setAssetId(e.target.value)}>{verified.map((x: any) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></Field>
            {connId ? (
              <Field label="Scan type" hint="Reads the selected SKUs' listing content from the connected account. No browsing."><select className="input" disabled><option>Marketplace SKUs</option></select></Field>
            ) : (<>
              <Field label="Scan type"><select className="input" value={type} onChange={(e) => { setType(e.target.value); if (TEMPLATES[e.target.value]) setJourneys(JSON.stringify(TEMPLATES[e.target.value](base), null, 2)); }}>{SCAN_TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
              <Field label="Device profile"><select className="input" value={device} onChange={(e) => setDevice(e.target.value)}><option value="desktop">Desktop</option><option value="mobile">Mobile browser</option></select></Field>
            </>)}
          </div>

          {connId ? <SkuPicker orgId={org!.id} connId={connId} selected={skus} onChange={setSkus} />
            : needsJourney ? (
              <Field label="Journeys (JSON)" hint="Each journey has a name and steps: goto, click (by text or selector), fill, check, select, wait, capture. Name journeys 'signup' and 'cancel' for subscription checks. Payment buttons are never clicked.">
                <textarea className="input h-64 font-mono text-xs" value={journeys} onChange={(e) => setJourneys(e.target.value)} required />
              </Field>
            ) : (
              <Field label={type === "website" ? "Start URL" : "Target URLs (one per line)"} hint={`Must be on ${asset?.base_url ?? asset?.identifier}`}>
                <textarea className="input h-24 font-mono text-xs" value={urls} onChange={(e) => setUrls(e.target.value)} placeholder={`${base}/`} required />
              </Field>
            )}

          <div className="grid gap-3 md:grid-cols-3">
            {!connId && type === "website" && <Field label="Max pages"><input className="input" type="number" min={1} max={100} value={maxPages} onChange={(e) => setMaxPages(Number(e.target.value))} /></Field>}
            <Field label="Framework" hint={(fws.data ?? []).length === 1 ? "More frameworks (EU, US) will appear here as their rule packs are added." : undefined}>
              <select className="input" value={framework} onChange={(e) => setFramework(e.target.value)}>
                {(fws.data ?? [{ framework: "IN-CCPA-2023", title: "India — CCPA Dark Patterns Guidelines 2023", version: "", status: "DRAFT" }]).map((f) => (
                  <option key={f.framework} value={f.framework}>{f.title}{f.status === "DRAFT" ? " (draft pack)" : ""}</option>
                ))}
              </select>
            </Field>
            <label className="flex items-center gap-2 pt-5 text-sm"><input type="checkbox" checked={useAi} onChange={(e) => setUseAi(e.target.checked)} /> Use configured AI provider for signals and explanations</label>
          </div>

          <ErrorBox error={tree.error} onRetry={tree.reload} />
          {tree.loading ? <Loading label="Loading checks…" /> : tree.data && (
            <>
              {connId && (
                <p className="rounded-md bg-mist px-3 py-2 text-xs text-slate-600">
                  SKU scans read each listing's text (title, description, price) from the connected account. Checks that need a browser
                  on cart, checkout or sign-up pages, or a page reload, are greyed out here. Run those on your website asset with a
                  Checkout or Subscription scan.
                </p>
              )}
              <CheckTree tree={tree.data} selected={rules} onChange={setRules} useAi={useAi} title={(fws.data ?? []).find((f) => f.framework === framework)?.title ?? framework} />
            </>
          )}

          <ErrorBox error={a.error} />
          <div className="flex items-center gap-3">
            <button className="btn" disabled={a.busy || !canStart}>{a.busy ? "Starting…" : "Start scan"}</button>
            <span className="text-xs text-slate-500">
              {rules.length} check(s) in {chosenCats.length} categor{chosenCats.length === 1 ? "y" : "ies"}{connId ? ` · ${skus.length} SKU(s)` : ""}
              {!rules.length && " · select at least one check"}{connId && !skus.length && " · select at least one SKU"}
            </span>
          </div>
        </form>
      )}
    </Page>
  );
}

function TriCheckbox({ checked, indeterminate, disabled, onChange }: { checked: boolean; indeterminate: boolean; disabled?: boolean; onChange: (v: boolean) => void }) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => { if (ref.current) ref.current.indeterminate = indeterminate; }, [indeterminate]);
  return <input ref={ref} type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />;
}

/** Framework → category → individual checks. Checks that cannot run in this scan type are shown greyed with the reason. */
function CheckTree({ tree, selected, onChange, useAi, title }: { tree: CheckCategory[]; selected: string[]; onChange: (v: string[]) => void; useAi: boolean; title: string }) {
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [showPlanned, setShowPlanned] = useState(false);
  const sel = new Set(selected);
  const set = (ids: string[], on: boolean) => {
    const next = new Set(sel);
    ids.forEach((id) => (on ? next.add(id) : next.delete(id)));
    onChange([...next]);
  };
  const allIds = tree.flatMap((c) => c.checks.filter((k) => k.applicable).map((k) => k.id));
  const cats = tree.filter((c) => showPlanned || c.detector_available);
  return (
    <fieldset className="rounded-md border border-slate-200">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-mist px-3 py-2">
        <legend className="text-xs font-semibold text-slate-600">Checks · {title}</legend>
        <div className="flex items-center gap-3 text-xs">
          <button type="button" className="text-navy hover:underline" onClick={() => onChange(allIds)}>Select all</button>
          <button type="button" className="text-navy hover:underline" onClick={() => onChange([])}>Clear</button>
          <label className="flex items-center gap-1 text-slate-500"><input type="checkbox" checked={showPlanned} onChange={(e) => setShowPlanned(e.target.checked)} />Show planned categories</label>
        </div>
      </div>
      <ul className="divide-y divide-slate-100">
        {cats.map((c) => {
          const ids = c.checks.filter((k) => k.applicable).map((k) => k.id);
          const n = ids.filter((id) => sel.has(id)).length;
          const expanded = open[c.code] ?? c.detector_available;
          return (
            <li key={c.code} className="px-3 py-2">
              <div className="flex items-center gap-2 text-sm">
                <TriCheckbox checked={ids.length > 0 && n === ids.length} indeterminate={n > 0 && n < ids.length} disabled={!ids.length} onChange={(v) => set(ids, v)} />
                <button type="button" className="flex flex-1 items-center gap-2 text-left" onClick={() => setOpen({ ...open, [c.code]: !expanded })}>
                  <span className={ids.length ? "font-medium text-charcoal" : "text-slate-400"}>{c.name}</span>
                  <span className="text-xs text-slate-400">Annexure item {c.annexure_item}</span>
                  <span className="ml-auto text-xs text-slate-500">{c.detector_available ? `${n} of ${ids.length} selected` : "detector planned"} {expanded ? "▾" : "▸"}</span>
                </button>
              </div>
              {expanded && (
                <ul className="ml-6 mt-1 space-y-1">
                  {c.checks.map((k) => (
                    <li key={k.id} className="flex items-start gap-2 text-sm">
                      <input type="checkbox" className="mt-1" disabled={!k.applicable} checked={sel.has(k.id)} onChange={(e) => set([k.id], e.target.checked)} />
                      <div className={k.applicable ? "" : "text-slate-400"}>
                        <span>{k.name}</span> <span className="font-mono text-[11px] text-slate-400">{k.available ? k.id : ""}</span>
                        {k.needs_ai && !useAi && k.applicable && <span className="ml-1 text-xs text-amber-700">(needs the AI provider option)</span>}
                        <div className="text-xs text-slate-500">{k.applicable ? k.description : k.reason}</div>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
    </fieldset>
  );
}

/** SKUs of a connected marketplace account: search, tick individual SKUs or all matching ones. */
function SkuPicker({ orgId, connId, selected, onChange }: { orgId: string; connId: string; selected: string[]; onChange: (v: string[]) => void }) {
  const [q, setQ] = useState("");
  const list = useLoad<Listing[]>(() => get(`/orgs/${orgId}/marketplace-connections/${connId}/listings`), [orgId, connId]);
  const term = q.trim().toLowerCase();
  // Filters as you type (SKU, title or price).
  const rows = (list.data ?? []).filter((r) => !term || `${r.external_id} ${r.title} ${r.price ?? ""}`.toLowerCase().includes(term));
  const sel = new Set(selected);
  const shown = rows.map((r) => r.id);
  const nShown = shown.filter((id) => sel.has(id)).length;
  const toggle = (ids: string[], on: boolean) => {
    const next = new Set(sel);
    ids.forEach((id) => (on ? next.add(id) : next.delete(id)));
    onChange([...next]);
  };
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-end gap-2">
        <Field label="SKUs from the connected account"><input className="input w-72" placeholder="Search SKU or title" value={q} onChange={(e) => setQ(e.target.value)} /></Field>
        <span className="pb-2 text-xs text-slate-500">{selected.length} selected · {rows.length} of {(list.data ?? []).length} shown{rows.some((r) => r.demo) && " · demo data"}</span>
        {selected.length > 0 && <button type="button" className="pb-2 text-xs text-navy hover:underline" onClick={() => onChange([])}>Clear selection</button>}
        <Link className="ml-auto pb-2 text-xs text-navy hover:underline" to="/marketplaces">Sync listings</Link>
      </div>
      <ErrorBox error={list.error} onRetry={list.reload} />
      {list.loading ? <Loading label="Loading SKUs…" /> : !rows.length ? (
        <Empty title={term ? "No SKUs match" : "No SKUs yet"}>{term ? "Try another search." : "Sync this marketplace account to pull its listings."}</Empty>
      ) : (
        <div className="max-h-72 overflow-auto rounded-md border border-slate-200">
          <table className="w-full">
            <thead className="sticky top-0 bg-mist"><tr>
              <th className="th w-8"><TriCheckbox checked={nShown === shown.length} indeterminate={nShown > 0 && nShown < shown.length} onChange={(v) => toggle(shown, v)} /></th>
              <th className="th">SKU</th><th className="th">Title</th><th className="th text-right">Price</th><th className="th text-right">MRP</th>
            </tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="cursor-pointer border-t border-slate-100 hover:bg-mist" onClick={() => toggle([r.id], !sel.has(r.id))}>
                  <td className="td"><input type="checkbox" checked={sel.has(r.id)} onChange={(e) => toggle([r.id], e.target.checked)} onClick={(e) => e.stopPropagation()} /></td>
                  <td className="td font-mono text-xs">{r.external_id}</td>
                  <td className="td">{r.title}</td>
                  <td className="td text-right">{inr(r.price)}</td>
                  <td className="td text-right text-slate-500">{inr(r.mrp)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export function ScanDetail() {
  const { id } = useParams();
  const { org, can } = useAuth();
  const d = useLoad(() => get(`/orgs/${org!.id}/scans/${id}`), [org?.id, id]);
  const logs = useLoad(() => get(`/orgs/${org!.id}/scans/${id}/logs`), [org?.id, id]);
  const caps = useLoad(() => (can("evidence.access") ? get(`/orgs/${org!.id}/scans/${id}/captures`) : Promise.resolve([])), [org?.id, id]);
  const a = useAction();
  const nav = useNavigate();
  const active = d.data && ["queued", "running", "pending"].includes(d.data.state);
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => { d.reload(); logs.reload(); caps.reload(); }, 3000);
    return () => clearInterval(t);
  }, [active]); // eslint-disable-line react-hooks/exhaustive-deps

  if (d.loading && !d.data) return <Loading />;
  if (d.error) return <ErrorBox error={d.error} onRetry={d.reload} />;
  const s = d.data;
  return (
    <Page title={`Scan ${short(s.id)}`} subtitle={`${s.scan_type} · ${s.framework} ${s.framework_version}`}
      actions={<>
        {active && can("scan.cancel") && <button className="btn-danger" disabled={a.busy} onClick={() => a.run(async () => { await post(`/orgs/${org!.id}/scans/${id}/cancel`); d.reload(); })}>Cancel</button>}
        {["failed", "cancelled", "needs_manual_intervention"].includes(s.state) && can("scan.start") && <button className="btn" disabled={a.busy} onClick={() => a.run(async () => { const n = await post(`/orgs/${org!.id}/scans/${id}/retry`); nav(`/scans/${n.id}`); })}>Retry</button>}
      </>}>
      <ErrorBox error={a.error} />
      <div className="card grid gap-2 text-sm sm:grid-cols-4">
        <div>State<br /><Badge value={s.state} /></div>
        <div>Progress<br /><b>{s.progress}%</b></div>
        <div>Pages captured<br /><b>{s.pages_captured}</b></div>
        <div>Detections<br /><b>{s.findings_count}</b></div>
        {s.failure_reason && <div className="sm:col-span-4 text-red-700">{s.failure_code}: {s.failure_reason}</div>}
      </div>
      {s.diff && (
        <div className="card text-sm">
          <b>Change since previous scans:</b> {s.diff.new.length} new · {s.diff.recurring.length} recurring · {s.diff.reappeared.length} reappeared · {s.diff.not_observed.length} open findings not observed this time
        </div>
      )}
      {!!s.config?.label_checks?.length && <LabelChecks rows={s.config.label_checks} />}
      {!!s.notes?.length && <div className="card text-sm"><b>Scan notes</b><ul className="mt-1 list-disc pl-5 text-slate-600">{s.notes.map((n: string, i: number) => <li key={i}>{n}</li>)}</ul></div>}
      <div className="card">
        <h2 className="mb-2 font-semibold text-navy">Findings from this scan</h2>
        {s.findings.length ? s.findings.map((f: any) => (
          <Link key={f.id} to={`/findings/${f.id}`} className="flex items-center gap-3 border-b border-slate-100 py-1.5 text-sm hover:bg-mist">
            <Badge kind="severity" value={f.severity} /><span className="font-medium">{f.category_name}</span><Badge value={f.status} /><span className="truncate text-slate-500">{f.url}</span>
          </Link>
        )) : <p className="text-sm text-slate-500">{active ? "Scan in progress…" : "No potential dark patterns detected in the captured pages."}</p>}
      </div>
      {!!caps.data?.length && (
        <div className="card">
          <h2 className="mb-2 font-semibold text-navy">Captured steps</h2>
          <div className="grid gap-3 md:grid-cols-3">{caps.data.map((c: any) => <CaptureCard key={c.id} c={c} />)}</div>
        </div>
      )}
      <div className="card">
        <h2 className="mb-2 font-semibold text-navy">Execution log</h2>
        <div className="max-h-72 overflow-auto font-mono text-xs">
          {(logs.data ?? []).map((l: any) => <div key={l.id} className={l.level === "error" ? "text-red-700" : l.level === "warn" ? "text-amber-700" : ""}>{fmtDate(l.at)} [{l.level}] {l.message}</div>)}
        </div>
      </div>
    </Page>
  );
}

function CaptureCard({ c }: { c: any }) {
  const { org } = useAuth();
  const [src, setSrc] = useState<string | null>(null);
  return (
    <div className="rounded border border-slate-200 p-2 text-xs">
      <div className="font-medium">{c.label} <span className="text-slate-400">({c.journey})</span></div>
      <div className="truncate text-slate-500">{c.url}</div>
      {src ? <img src={src} alt={`Screenshot of ${c.label}`} className="mt-1 max-h-64 w-full object-cover object-top" />
        : <button className="btn-ghost mt-1" onClick={() => blobUrl(`/orgs/${org!.id}/evidence/${c.screenshot_evidence_id}/content`).then(setSrc)}>Show screenshot</button>}
      {!!c.prices.length && <div className="mt-1 text-slate-600">Prices: {c.prices.slice(0, 6).map((p: any) => `${p.label || "?"} ${p.text}`).join(" · ")}</div>}
    </div>
  );
}

const LABEL_COLS: [string, string][] = [["mrp_shown", "MRP"], ["net_quantity_shown", "Net quantity"],
  ["manufacturer_details", "Manufacturer / importer"], ["country_of_origin", "Country of origin"], ["mrp_matches_website", "MRP vs your website"]];

/** Labelling disclosures per marketplace SKU (Legal Metrology / E-Commerce Rules) and MRP against the brand website. */
function LabelChecks({ rows }: { rows: any[] }) {
  const [onlyIssues, setOnlyIssues] = useState(true);
  const shown = rows.filter((r) => !onlyIssues || r.issues);
  const nIssues = rows.filter((r) => r.issues).length;
  const cell = (c: any) => !c ? <span className="text-slate-300">—</span>
    : c.result === "found" ? <span className="text-green-700" title={c.detail || (c.matches ?? []).join(", ")}>✓</span>
    : <span className={c.result === "review" ? "font-medium text-amber-700" : "font-medium text-red-700"} title={c.detail}>{c.result === "review" ? "Check" : "Missing"}</span>;
  return (
    <div className="card">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold text-navy">Labelling checks per SKU <span className="font-normal text-slate-500">({nIssues} of {rows.length} SKUs need attention)</span></h2>
        <label className="flex items-center gap-1 text-xs"><input type="checkbox" checked={onlyIssues} onChange={(e) => setOnlyIssues(e.target.checked)} />Only SKUs with issues</label>
      </div>
      <p className="mb-2 text-xs text-slate-500">Legal Metrology and Consumer Protection (E-Commerce) Rules disclosures read from each listing. Hover a cell for the detail. Observations for a reviewer, not a legal conclusion.</p>
      {!shown.length ? <p className="text-sm text-green-700">All listed SKUs show MRP, net quantity, manufacturer/importer and country of origin.</p> : (
        <Table head={["SKU", "Title", ...LABEL_COLS.map(([, l]) => l), "What to fix"]}>
          {shown.map((r) => {
            const problems = LABEL_COLS.map(([k]) => r.checks[k]).filter((c) => c && c.result !== "found");
            return (
              <tr key={r.sku} className="align-top">
                <td className="td font-mono text-xs">{r.sku}</td>
                <td className="td max-w-[16rem] text-xs">{r.title}</td>
                {LABEL_COLS.map(([k]) => <td key={k} className="td text-center text-sm">{cell(r.checks[k])}</td>)}
                <td className="td max-w-xs text-xs text-slate-600">{problems.map((c: any) => c.detail).join("; ") || "—"}</td>
              </tr>
            );
          })}
        </Table>
      )}
    </div>
  );
}
