import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { del, get, patch, post, put, upload } from "../api";
import { useAuth } from "../auth";
import { Badge, Empty, ErrorBox, Field, Loading, Page, Success, Table, fmtDate, useAction, useLoad } from "../components/ui";

// Marketplace storefronts are created and managed from Marketplace Monitor, so they are not offered or listed here.
const TYPES = ["ecommerce_website", "corporate_website", "landing_page", "web_application", "subscription_platform", "checkout_page", "customer_portal", "android_app", "ios_app"];

export function Assets() {
  const { org, can } = useAuth();
  const list = useLoad(() => get(`/orgs/${org!.id}/assets`), [org?.id]);
  const [open, setOpen] = useState(false);
  const own = (list.data ?? []).filter((a: any) => a.asset_type !== "marketplace_storefront");
  const marketplaceCount = (list.data ?? []).length - own.length;
  return (
    <Page title="Digital Assets" subtitle="Your own websites and apps (on your domain) that DarkGuard scans for dark patterns. Ownership must be verified before scanning."
      actions={can("asset.create") && <button className="btn" onClick={() => setOpen(!open)}>{open ? "Close" : "Add asset"}</button>}>
      {open && <NewAsset onDone={() => { setOpen(false); list.reload(); }} />}
      <p className="rounded-md bg-mist p-3 text-sm text-charcoal">
        Selling on Amazon, Flipkart, Meesho or Myntra? Those product listings are checked in{" "}
        <Link className="font-medium text-deepgreen hover:underline" to="/marketplaces">Marketplace Monitor</Link>
        {marketplaceCount > 0 && <> ({marketplaceCount} connected)</>}, not here.
      </p>
      <ErrorBox error={list.error} onRetry={list.reload} />
      {list.loading ? <Loading /> : !own.length ? <Empty title="No websites or apps registered">Add your first website to start monitoring.</Empty> : (
        <Table head={["Name", "Type", "Domain / app", "Authorisation", "Frequency", "Last scanned", "Brand / unit"]}>
          {own.map((a: any) => (
            <tr key={a.id} className="hover:bg-mist">
              <td className="td"><Link className="font-medium text-navy hover:underline" to={`/assets/${a.id}`}>{a.name}</Link></td>
              <td className="td">{a.asset_type.replace(/_/g, " ")}</td>
              <td className="td">{a.identifier}</td>
              <td className="td"><Badge value={a.authorization_status === "verified" ? "verified_asset" : a.authorization_status} /></td>
              <td className="td">{a.scan_frequency}</td>
              <td className="td">{fmtDate(a.last_scanned_at)}</td>
              <td className="td">{[a.brand, a.business_unit].filter(Boolean).join(" / ") || "—"}</td>
            </tr>
          ))}
        </Table>
      )}
    </Page>
  );
}

function NewAsset({ onDone }: { onDone: () => void }) {
  const { org } = useAuth();
  const [f, setF] = useState<any>({ name: "", asset_type: "ecommerce_website", base_url: "", identifier: "", business_owner: "", technical_owner: "", brand: "", business_unit: "", primary_market: "India", language: "en", scan_frequency: "manual", allowed_third_party_domains: "" });
  const a = useAction();
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  const isApp = f.asset_type.endsWith("_app");
  return (
    <form className="card space-y-3" onSubmit={(e) => {
      e.preventDefault();
      a.run(async () => {
        const body: any = Object.fromEntries(Object.entries(f).filter(([, v]) => v !== ""));
        body.allowed_third_party_domains = f.allowed_third_party_domains ? f.allowed_third_party_domains.split(",").map((s: string) => s.trim()).filter(Boolean) : [];
        await post(`/orgs/${org!.id}/assets`, body);
        onDone();
      });
    }}>
      <div className="grid gap-3 md:grid-cols-3">
        <Field label="Asset name"><input className="input" required value={f.name} onChange={set("name")} /></Field>
        <Field label="Type"><select className="input" value={f.asset_type} onChange={set("asset_type")}>{TYPES.map((t) => <option key={t} value={t}>{t.replace(/_/g, " ")}</option>)}</select></Field>
        {isApp ? <Field label="App identifier" hint="Package name or bundle id"><input className="input" required value={f.identifier} onChange={set("identifier")} /></Field>
          : <Field label="Base URL"><input className="input" type="url" required placeholder="https://shop.example.in" value={f.base_url} onChange={set("base_url")} /></Field>}
        <Field label="Business owner"><input className="input" value={f.business_owner} onChange={set("business_owner")} /></Field>
        <Field label="Technical owner"><input className="input" value={f.technical_owner} onChange={set("technical_owner")} /></Field>
        <Field label="Scan frequency"><select className="input" value={f.scan_frequency} onChange={set("scan_frequency")}>{["manual", "daily", "weekly", "monthly"].map((t) => <option key={t}>{t}</option>)}</select></Field>
        <Field label="Brand"><input className="input" value={f.brand} onChange={set("brand")} /></Field>
        <Field label="Business unit"><input className="input" value={f.business_unit} onChange={set("business_unit")} /></Field>
        <Field label="Third-party domains allowed in journeys" hint="Comma-separated, e.g. cdn.example.net"><input className="input" value={f.allowed_third_party_domains} onChange={set("allowed_third_party_domains")} /></Field>
      </div>
      {isApp && <p className="text-xs text-amber-700">Mobile app scanning (Appium) is not available in this release; app assets can hold manual evidence.</p>}
      <ErrorBox error={a.error} />
      <button className="btn" disabled={a.busy}>Register asset</button>
    </form>
  );
}

export function AssetDetail() {
  const { id } = useParams();
  const { org, can } = useAuth();
  const nav = useNavigate();
  const d = useLoad(() => get(`/orgs/${org!.id}/assets/${id}`), [org?.id, id]);
  const a = useAction();
  const [creds, setCreds] = useState({ username: "", password: "", login_url: "" });
  if (d.loading && !d.data) return <Loading />;
  if (d.error) return <ErrorBox error={d.error} onRetry={d.reload} />;
  const asset = d.data;
  const v = asset.verification;
  const check = (method: string) => a.run(async () => {
    const r = await post(`/orgs/${org!.id}/assets/${id}/verification/check`, { method });
    d.reload();
    if (!r.verified) throw new Error(`Not verified: ${r.detail}`);
  }, "Ownership verified.");
  return (
    <Page title={asset.name} subtitle={`${asset.asset_type.replace(/_/g, " ")} · ${asset.identifier}`}
      actions={<>
        {asset.authorization_status === "verified" && can("scan.start") && <Link className="btn" to={`/scans/new?asset=${asset.id}`}>Start scan</Link>}
        {can("asset.delete") && <button className="btn-danger" disabled={a.busy} onClick={() => confirm("Delete this asset? Scheduled scans stop.") && a.run(async () => { await del(`/orgs/${org!.id}/assets/${id}`); nav("/assets"); })}>Delete</button>}
      </>}>
      <ErrorBox error={a.error} />
      <Success message={a.ok} />
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="card space-y-2 text-sm">
          <div className="flex items-center gap-2"><span className="font-semibold text-navy">Authorisation</span><Badge value={asset.authorization_status === "verified" ? "verified_asset" : asset.authorization_status} /></div>
          <p>Method: {asset.verification_method ?? "—"} · verified {fmtDate(asset.verified_at)} · expires {fmtDate(asset.authorization_expires_at)}</p>
          {v && asset.authorization_status !== "verified" && !asset.asset_type.endsWith("_app") && (
            <div className="space-y-2 rounded-md bg-mist p-3">
              <p className="font-medium">Prove you control {asset.identifier} with one of:</p>
              <p><b>DNS TXT</b> at <code>{v.dns_txt.host}</code>: <code className="break-all">{v.dns_txt.value}</code></p>
              <p><b>Meta tag</b> on the home page: <code className="break-all">{v.meta_tag}</code></p>
              <p><b>File</b> at <code>{v.well_known_file.path}</code> containing <code className="break-all">{v.well_known_file.content}</code></p>
              <div className="flex flex-wrap gap-2">
                <button className="btn-ghost" disabled={a.busy} onClick={() => check("dns_txt")}>Check DNS</button>
                <button className="btn-ghost" disabled={a.busy} onClick={() => check("meta_tag")}>Check meta tag</button>
                <button className="btn-ghost" disabled={a.busy} onClick={() => check("well_known_file")}>Check file</button>
              </div>
            </div>
          )}
          {can("asset.create") && (
            <div className="space-y-2 border-t pt-2">
              <p className="font-medium">Authorisation letter</p>
              <p className="text-xs text-slate-500">Required for authenticated journeys and app assets; reviewed by the platform team.</p>
              <input type="file" accept="application/pdf,image/png,image/jpeg" onChange={(e) => {
                const file = e.target.files?.[0]; if (!file) return;
                const fd = new FormData(); fd.append("file", file);
                a.run(async () => { await upload(`/orgs/${org!.id}/assets/${id}/authorizations`, fd); d.reload(); }, "Letter uploaded for review.");
              }} />
            </div>
          )}
        </div>
        <div className="card space-y-2 text-sm">
          <p className="font-semibold text-navy">Monitoring</p>
          <Field label="Scan frequency">
            <select className="input max-w-xs" disabled={!can("asset.create")} value={asset.scan_frequency}
              onChange={(e) => a.run(async () => { await patch(`/orgs/${org!.id}/assets/${id}`, { scan_frequency: e.target.value }); d.reload(); }, "Schedule updated.")}>
              {["manual", "daily", "weekly", "monthly"].map((t) => <option key={t}>{t}</option>)}
            </select>
          </Field>
          <p>Last scanned: {fmtDate(asset.last_scanned_at)}</p>
          <p>Allowed third-party domains: {asset.allowed_third_party_domains.join(", ") || "none"}</p>
          <p>Test account: {asset.has_test_credentials ? "configured (stored encrypted, never shown)" : "not set"}</p>
          {can("asset.create") && (
            <form className="grid gap-2 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); a.run(async () => { await put(`/orgs/${org!.id}/assets/${id}/test-account`, creds); setCreds({ username: "", password: "", login_url: "" }); d.reload(); }, "Test account saved."); }}>
              <input className="input" placeholder="Test username" value={creds.username} onChange={(e) => setCreds({ ...creds, username: e.target.value })} required />
              <input className="input" type="password" placeholder="Test password" value={creds.password} onChange={(e) => setCreds({ ...creds, password: e.target.value })} required />
              <button className="btn-ghost">Save test account</button>
            </form>
          )}
        </div>
      </div>
      <div className="card">
        <p className="mb-2 font-semibold text-navy">Authorisation history</p>
        {asset.authorizations.length ? asset.authorizations.map((x: any) => (
          <div key={x.id} className="flex flex-wrap gap-3 border-b border-slate-100 py-1.5 text-sm"><span className="w-40">{fmtDate(x.created_at)}</span><span className="w-40">{x.method}</span><Badge value={x.result} /><span className="text-slate-500">{x.detail}</span></div>
        )) : <p className="text-sm text-slate-500">No verification attempts yet.</p>}
      </div>
    </Page>
  );
}
