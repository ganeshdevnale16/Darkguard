import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { blobUrl, get, post, qs } from "../api";
import { useAuth } from "../auth";
import { Badge, Empty, ErrorBox, Field, Loading, Page, Table, fmtDate, short, useAction, useLoad } from "../components/ui";

const SCAN_TYPES = [
  ["single_url", "Single URL(s)"], ["website", "Website crawl"], ["product", "Product pages"], ["checkout", "Checkout journey"],
  ["subscription", "Subscription + cancellation journeys"], ["marketplace_page", "Marketplace page"], ["journey", "Custom journey"],
];
const CATEGORIES = ["DRIP_PRICING", "BASKET_SNEAKING", "FALSE_URGENCY", "CONFIRM_SHAMING", "SUBSCRIPTION_TRAP"];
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
  const [cats, setCats] = useState<string[]>(CATEGORIES);
  const [device, setDevice] = useState("desktop");
  const [maxPages, setMaxPages] = useState(10);
  const [useAi, setUseAi] = useState(true);
  const a = useAction();
  const asset = verified.find((x: any) => x.id === assetId);
  const base = asset?.base_url?.replace(/\/$/, "") ?? "https://example.com";
  const needsJourney = ["checkout", "subscription", "journey"].includes(type);

  useEffect(() => {
    if (!assetId && verified.length) setAssetId(verified[0].id);
  }, [verified, assetId]);

  return (
    <Page title="New scan">
      {assets.loading ? <Loading /> : !verified.length ? <Empty title="No verified assets">Verify ownership of an asset first (Digital Assets).</Empty> : (
        <form className="card max-w-3xl space-y-3" onSubmit={(e) => {
          e.preventDefault();
          a.run(async () => {
            const body: any = { asset_id: assetId, scan_type: type, categories: cats, device, max_pages: maxPages, use_ai: useAi };
            if (needsJourney) body.journeys = JSON.parse(journeys || "[]");
            else body.target_urls = urls.split(/\s+/).filter(Boolean);
            const s = await post(`/orgs/${org!.id}/scans`, body);
            nav(`/scans/${s.id}`);
          });
        }}>
          <div className="grid gap-3 md:grid-cols-3">
            <Field label="Asset"><select className="input" value={assetId} onChange={(e) => setAssetId(e.target.value)}>{verified.map((x: any) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></Field>
            <Field label="Scan type"><select className="input" value={type} onChange={(e) => { setType(e.target.value); if (TEMPLATES[e.target.value]) setJourneys(JSON.stringify(TEMPLATES[e.target.value](base), null, 2)); }}>{SCAN_TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
            <Field label="Device profile"><select className="input" value={device} onChange={(e) => setDevice(e.target.value)}><option value="desktop">Desktop</option><option value="mobile">Mobile browser</option></select></Field>
          </div>
          {needsJourney ? (
            <Field label="Journeys (JSON)" hint="Each journey has a name and steps: goto, click (by text or selector), fill, check, select, wait, capture. Name journeys 'signup' and 'cancel' for subscription checks. Payment buttons are never clicked.">
              <textarea className="input h-64 font-mono text-xs" value={journeys} onChange={(e) => setJourneys(e.target.value)} required />
            </Field>
          ) : (
            <Field label={type === "website" ? "Start URL" : "Target URLs (one per line)"} hint={`Must be on ${asset?.identifier}`}>
              <textarea className="input h-24 font-mono text-xs" value={urls} onChange={(e) => setUrls(e.target.value)} placeholder={`${base}/`} required />
            </Field>
          )}
          <div className="grid gap-3 md:grid-cols-3">
            {type === "website" && <Field label="Max pages"><input className="input" type="number" min={1} max={100} value={maxPages} onChange={(e) => setMaxPages(Number(e.target.value))} /></Field>}
            <Field label="Framework"><select className="input" disabled><option>India — CCPA Dark Patterns Guidelines 2023 (draft pack)</option></select></Field>
            <label className="flex items-center gap-2 pt-5 text-sm"><input type="checkbox" checked={useAi} onChange={(e) => setUseAi(e.target.checked)} /> Use configured AI provider for signals and explanations</label>
          </div>
          <fieldset>
            <legend className="label">Categories</legend>
            <div className="flex flex-wrap gap-3 text-sm">{CATEGORIES.map((c) => (
              <label key={c} className="flex items-center gap-1"><input type="checkbox" checked={cats.includes(c)} onChange={(e) => setCats(e.target.checked ? [...cats, c] : cats.filter((x) => x !== c))} />{c.replace(/_/g, " ").toLowerCase()}</label>
            ))}</div>
          </fieldset>
          <ErrorBox error={a.error} />
          <button className="btn" disabled={a.busy}>{a.busy ? "Starting…" : "Start scan"}</button>
        </form>
      )}
    </Page>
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
