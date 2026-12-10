import { useEffect, useState } from "react";
import { blobUrl, del, download, get, patch, post, qs } from "../api";
import { useAuth } from "../auth";
import { Badge, Empty, ErrorBox, Field, Loading, Page, Success, Table, fmtDate, short, useAction, useLoad } from "../components/ui";
import { CreateOrg } from "./AuthPages";

export function Users() {
  const { org, can } = useAuth();
  const members = useLoad(() => get(`/orgs/${org!.id}/members`), [org?.id]);
  const roles = useLoad(() => get(`/orgs/${org!.id}/roles`), [org?.id]);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("compliance_analyst");
  const [expires, setExpires] = useState("");
  const [token, setToken] = useState<string | null>(null);
  const a = useAction();
  return (
    <Page title="Users & Access" subtitle="Permissions are enforced by the API on every request; this screen only manages them.">
      {can("user.manage") && (
        <form className="card grid gap-3 md:grid-cols-4" onSubmit={(e) => { e.preventDefault(); a.run(async () => { const r = await post(`/orgs/${org!.id}/invitations`, { email, role_codes: [role], access_expires_at: expires || undefined }); setToken(r.dev_invitation_token ?? null); setEmail(""); }, "Invitation sent."); }}>
          <Field label="Email"><input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
          <Field label="Role"><select className="input" value={role} onChange={(e) => setRole(e.target.value)}>{(roles.data ?? []).map((r: any) => <option key={r.code} value={r.code}>{r.name}</option>)}</select></Field>
          <Field label="Access expires (optional)" hint="For temporary grants, e.g. external consultants"><input className="input" type="date" value={expires} onChange={(e) => setExpires(e.target.value)} /></Field>
          <div className="pt-5"><button className="btn" disabled={a.busy}>Invite</button></div>
          {token && <p className="text-xs text-amber-700 md:col-span-4">Development mode (no email server): invitation token <code className="break-all">{token}</code></p>}
        </form>
      )}
      <ErrorBox error={a.error || members.error} />
      <Success message={a.ok} />
      {members.loading ? <Loading /> : (
        <Table head={["Name", "Email", "Roles", "MFA", "Status", "Access expires", ""]}>
          {(members.data ?? []).map((m: any) => (
            <tr key={m.id}>
              <td className="td">{m.full_name}</td><td className="td">{m.email}</td>
              <td className="td">{can("user.manage") ? (
                <select className="input" value={m.role_codes[0]} onChange={(e) => a.run(async () => { await patch(`/orgs/${org!.id}/members/${m.id}`, { role_codes: [e.target.value] }); members.reload(); }, "Role changed.")}>
                  {(roles.data ?? []).map((r: any) => <option key={r.code} value={r.code}>{r.name}</option>)}
                </select>) : m.role_codes.join(", ")}</td>
              <td className="td">{m.mfa_enabled ? "on" : "off"}</td>
              <td className="td"><Badge value={m.status} /></td>
              <td className="td">{m.access_expires_at?.slice(0, 10) ?? "—"}</td>
              <td className="td">{can("user.manage") && m.status === "active" && <button className="btn-ghost" onClick={() => confirm(`Revoke ${m.email}?`) && a.run(async () => { await patch(`/orgs/${org!.id}/members/${m.id}`, { status: "revoked" }); members.reload(); }, "Access revoked.")}>Revoke</button>}</td>
            </tr>
          ))}
        </Table>
      )}
      <details className="card text-sm">
        <summary className="cursor-pointer font-semibold text-navy">Role permission matrix</summary>
        <div className="mt-2 space-y-1">{(roles.data ?? []).map((r: any) => <p key={r.code}><b>{r.name}</b>{r.assigned_only ? " (assigned resources only)" : ""}: {r.permissions.join(", ")}</p>)}</div>
      </details>
    </Page>
  );
}

export function Audit() {
  const { org } = useAuth();
  const [f, setF] = useState({ action: "", result: "", date_from: "", date_to: "" });
  const [page, setPage] = useState(0);
  const list = useLoad(() => get(`/orgs/${org!.id}/audit-logs${qs({ ...f, offset: page * 100 })}`), [org?.id, JSON.stringify(f), page]);
  const a = useAction();
  const [chain, setChain] = useState<any>(null);
  return (
    <Page title="Audit Logs" subtitle="Append-only and hash-chained. Passwords, tokens and secrets are never recorded."
      actions={<>
        <button className="btn-ghost" onClick={() => a.run(async () => setChain(await get(`/orgs/${org!.id}/audit-logs/verify-chain`)))}>Verify chain</button>
        <button className="btn" onClick={() => a.run(() => download(`/orgs/${org!.id}/audit-logs/export${qs({ action: f.action, date_from: f.date_from, date_to: f.date_to })}`, "audit-log.csv"))}>Export CSV</button>
      </>}>
      {chain && <div className={`card text-sm ${chain.valid ? "text-green-800" : "text-red-800"}`}>{chain.valid ? `Chain intact: ${chain.records} records verified.` : `Chain broken at record ${chain.broken_at_seq}.`}</div>}
      <div className="card grid gap-2 md:grid-cols-4">
        <input className="input" placeholder="Action prefix, e.g. finding." value={f.action} onChange={(e) => { setF({ ...f, action: e.target.value }); setPage(0); }} />
        <select className="input" value={f.result} onChange={(e) => setF({ ...f, result: e.target.value })}><option value="">All results</option><option>success</option><option>failed</option><option>denied</option></select>
        <input className="input" type="date" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} aria-label="From" />
        <input className="input" type="date" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} aria-label="To" />
      </div>
      <ErrorBox error={a.error || list.error} />
      {list.loading && !list.data ? <Loading /> : !list.data?.items.length ? <Empty title="No events match" /> : (
        <>
          <Table head={["#", "Time", "Action", "Actor", "Resource", "Result", "IP", "Hash"]}>
            {list.data.items.map((x: any) => (
              <tr key={x.id}>
                <td className="td">{x.seq}</td><td className="td whitespace-nowrap">{fmtDate(x.occurred_at)}</td><td className="td font-mono text-xs">{x.action}</td>
                <td className="td text-xs">{x.actor_type}:{short(x.actor_id)}</td><td className="td text-xs">{x.resource_type}:{short(x.resource_id)}</td>
                <td className="td"><Badge value={x.result === "success" ? "ok" : "error"} /> {x.failure_reason && <span className="text-xs">{x.failure_reason}</span>}</td>
                <td className="td text-xs">{x.ip ?? "—"}</td><td className="td font-mono text-[10px]">{x.hash.slice(0, 12)}…</td>
              </tr>
            ))}
          </Table>
          <div className="flex justify-between text-sm text-slate-500"><span>{list.data.total} events</span><div className="flex gap-2"><button className="btn-ghost" disabled={!page} onClick={() => setPage(page - 1)}>Previous</button><button className="btn-ghost" disabled={(page + 1) * 100 >= list.data.total} onClick={() => setPage(page + 1)}>Next</button></div></div>
        </>
      )}
    </Page>
  );
}

const PROVIDER_FIELDS: Record<string, { key: string; label: string; secret?: boolean; hint?: string; options?: string[] }[]> = {
  anthropic: [{ key: "api_key", label: "Anthropic API key", secret: true }],
  openai: [{ key: "api_key", label: "OpenAI API key", secret: true }, { key: "organization", label: "Organization (optional)" }],
  gemini: [{ key: "api_key", label: "Gemini API key", secret: true }],
  azure_openai: [{ key: "endpoint", label: "Endpoint", hint: "https://<resource>.openai.azure.com" }, { key: "api_version", label: "API version" },
    { key: "auth", label: "Authentication", options: ["api_key", "entra"] }, { key: "api_key", label: "API key (if not Entra ID)", secret: true }],
  foundry_claude: [{ key: "resource", label: "Foundry resource name" }, { key: "auth", label: "Authentication", options: ["api_key", "entra"] },
    { key: "api_key", label: "API key (if not Entra ID)", secret: true }],
  foundry_models: [{ key: "endpoint", label: "Inference endpoint", hint: "https://<resource>.services.ai.azure.com/models" },
    { key: "auth", label: "Authentication", options: ["api_key", "entra"] }, { key: "api_key", label: "API key (if not Entra ID)", secret: true }],
};

export function Integrations() {
  const { org, can } = useAuth();
  const catalog = useLoad(() => get("/ai/providers"), []);
  const list = useLoad(() => get(`/orgs/${org!.id}/ai-providers`), [org?.id]);
  const usage = useLoad(() => get(`/orgs/${org!.id}/ai-usage`), [org?.id]);
  const [p, setP] = useState("anthropic");
  const [name, setName] = useState("");
  const [model, setModel] = useState("");
  const [vals, setVals] = useState<Record<string, string>>({});
  const a = useAction();
  const spec = catalog.data?.[p];
  return (
    <Page title="Integrations & AI" subtitle="Rules decide detections; AI providers add text signals and explanation wording. Keys are encrypted and never shown again.">
      <form className="card grid gap-3 md:grid-cols-3" onSubmit={(e) => { e.preventDefault(); a.run(async () => {
        const fields = PROVIDER_FIELDS[p]; const settings: any = {}; const credentials: any = {};
        fields.forEach((f) => { if (vals[f.key]) (f.secret ? credentials : settings)[f.key] = vals[f.key]; });
        await post(`/orgs/${org!.id}/ai-providers`, { name: name || spec?.label, provider: p, model, settings, credentials: Object.keys(credentials).length ? credentials : undefined });
        setVals({}); setName(""); setModel(""); list.reload(); }, "Provider saved. Use Test to check connectivity."); }}>
        <h2 className="font-semibold text-navy md:col-span-3">Add AI provider</h2>
        <Field label="Provider"><select className="input" value={p} onChange={(e) => { setP(e.target.value); setVals({}); }}>{Object.entries(catalog.data ?? {}).map(([k, v]: any) => <option key={k} value={k}>{v.label}</option>)}</select></Field>
        <Field label="Display name"><input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder={spec?.label} /></Field>
        <Field label="Model / deployment" hint={spec?.default_model ? `Default: ${spec.default_model}` : spec?.model_hint}><input className="input" value={model} onChange={(e) => setModel(e.target.value)} required={!spec?.default_model} /></Field>
        {PROVIDER_FIELDS[p]?.map((f) => (
          <Field key={f.key} label={f.label} hint={f.hint}>
            {f.options ? <select className="input" value={vals[f.key] ?? f.options[0]} onChange={(e) => setVals({ ...vals, [f.key]: e.target.value })}>{f.options.map((o) => <option key={o}>{o}</option>)}</select>
              : <input className="input" type={f.secret ? "password" : "text"} autoComplete="off" value={vals[f.key] ?? ""} onChange={(e) => setVals({ ...vals, [f.key]: e.target.value })} />}
          </Field>
        ))}
        <div className="md:col-span-3"><button className="btn" disabled={a.busy || !can("ai.configure")}>Save provider</button></div>
      </form>
      <ErrorBox error={a.error || list.error} />
      <Success message={a.ok} />
      {list.loading ? <Loading /> : !list.data?.length ? <Empty title="No AI provider configured">Scans still run with deterministic rules and template explanations.</Empty> : (
        <Table head={["Name", "Provider", "Model", "Default", "Credentials", "Last test", ""]}>
          {list.data.map((c: any) => (
            <tr key={c.id}>
              <td className="td">{c.name}</td><td className="td">{c.provider_label}</td><td className="td font-mono text-xs">{c.model}</td>
              <td className="td">{c.is_default ? "yes" : <button className="btn-ghost" onClick={() => a.run(async () => { await patch(`/orgs/${org!.id}/ai-providers/${c.id}`, { is_default: true }); list.reload(); })}>Make default</button>}</td>
              <td className="td">{c.has_credentials ? "stored" : c.settings.auth === "entra" ? "Entra ID" : "missing"}</td>
              <td className="td text-xs">{c.last_test_at ? <><Badge value={c.last_test_ok ? "ok" : "error"} /> {c.last_test_message}</> : "never"}</td>
              <td className="td space-x-1 whitespace-nowrap">
                <button className="btn-ghost" disabled={a.busy} onClick={() => a.run(async () => { await post(`/orgs/${org!.id}/ai-providers/${c.id}/test`); list.reload(); })}>Test</button>
                <button className="btn-ghost" onClick={() => confirm("Remove this provider?") && a.run(async () => { await del(`/orgs/${org!.id}/ai-providers/${c.id}`); list.reload(); })}>Remove</button>
              </td>
            </tr>
          ))}
        </Table>
      )}
      {!!usage.data?.length && (
        <div className="card text-sm"><h2 className="mb-2 font-semibold text-navy">AI usage</h2>
          {usage.data.map((u: any, i: number) => <p key={i}>{u.provider} · {u.model} · {u.purpose}: {u.calls} calls ({u.failed} failed), {u.input_tokens}+{u.output_tokens} tokens, ${u.cost_usd}</p>)}
        </div>
      )}
      <ApiKeys />
    </Page>
  );
}

function ApiKeys() {
  const { org, can } = useAuth();
  const keys = useLoad(() => (can("apikey.manage") ? get(`/orgs/${org!.id}/api-keys`) : Promise.resolve([])), [org?.id]);
  const [name, setName] = useState("");
  const [scopes, setScopes] = useState("finding.view,dashboard.view");
  const [created, setCreated] = useState<string | null>(null);
  const a = useAction();
  if (!can("apikey.manage")) return null;
  return (
    <div className="card space-y-3">
      <h2 className="font-semibold text-navy">API keys</h2>
      <form className="grid gap-2 md:grid-cols-3" onSubmit={(e) => { e.preventDefault(); a.run(async () => { const r = await post(`/orgs/${org!.id}/api-keys`, { name, scopes: scopes.split(",").map((s) => s.trim()) }); setCreated(r.key); setName(""); keys.reload(); }); }}>
        <input className="input" placeholder="Key name" value={name} onChange={(e) => setName(e.target.value)} required />
        <input className="input" placeholder="Scopes (comma-separated permissions)" value={scopes} onChange={(e) => setScopes(e.target.value)} />
        <button className="btn">Create key</button>
      </form>
      {created && <p className="rounded bg-amber-50 p-2 text-xs">Copy this key now; it will not be shown again: <code className="break-all">{created}</code></p>}
      <ErrorBox error={a.error} />
      {(keys.data ?? []).map((k: any) => (
        <div key={k.id} className="flex flex-wrap items-center gap-3 border-b border-slate-100 py-1 text-sm">
          <b>{k.name}</b><code>{k.prefix}…</code><span className="text-xs text-slate-500">{k.scopes.join(", ")}</span><span className="text-xs">last used {fmtDate(k.last_used_at)}</span>
          {k.revoked_at ? <Badge value="revoked" /> : <button className="btn-ghost" onClick={() => a.run(async () => { await del(`/orgs/${org!.id}/api-keys/${k.id}`); keys.reload(); })}>Revoke</button>}
        </div>
      ))}
    </div>
  );
}

function ListingRow({ l, orgId }: { l: any; orgId: string }) {
  const [img, setImg] = useState<string | null>(null);
  const [big, setBig] = useState(false);
  useEffect(() => {
    if (l.image_evidence_id) blobUrl(`/orgs/${orgId}/evidence/${l.image_evidence_id}/content`).then(setImg).catch(() => setImg(null));
  }, [l.image_evidence_id, orgId]);
  return (
    <div className="flex gap-3 border-b border-slate-100 py-2">
      {img ? <img src={img} alt={`Listing ${l.external_id}`} onClick={() => setBig(!big)}
        className={`${big ? "w-full max-w-3xl" : "h-20 w-32"} cursor-zoom-in rounded border border-slate-200 object-cover object-left-top`} /> : null}
      <div className={big ? "hidden" : ""}>
        <p className="font-medium">{l.title}</p>
        <p>₹{l.price ?? "—"} {l.mrp ? <span className="text-slate-500">(MRP ₹{l.mrp})</span> : null} · <span className="text-xs text-slate-500">{l.controlled_by}-controlled · {l.external_id}</span></p>
        {l.description && <p className="text-xs text-slate-600">{l.description}</p>}
        {l.details && <p className="text-xs text-slate-500">{Object.entries(l.details).map(([k, v]) => `${k}: ${v}`).join(" · ")}</p>}
      </div>
    </div>
  );
}

export function Marketplaces() {
  const { org, can } = useAuth();
  const catalog = useLoad(() => get("/marketplaces"), []);
  const list = useLoad(() => get(`/orgs/${org!.id}/marketplace-connections`), [org?.id]);
  const [m, setM] = useState("shopify");
  const [name, setName] = useState("");
  const [vals, setVals] = useState<Record<string, string>>({});
  const [listings, setListings] = useState<{ id: string; rows: any[] } | null>(null);
  const a = useAction();
  const spec = (catalog.data ?? []).find((c: any) => c.marketplace === m);
  const act = (fn: () => Promise<unknown>, msg?: string) => a.run(async () => { await fn(); list.reload(); }, msg);
  return (
    <Page title="Marketplace Monitor" subtitle="Your product listings (SKUs) on Amazon, Flipkart, Meesho, Myntra and other marketplaces. Connect a seller account here; its listings are checked in Product Checklists and Scan Engine. Your own website goes in Digital Assets.">
      <form className="card grid gap-3 md:grid-cols-3" onSubmit={(e) => { e.preventDefault(); act(async () => {
        const settings: any = {}; const credentials: any = {};
        spec.settings.forEach((k: string) => { if (vals[k]) settings[k] = k === "sku_ids" ? vals[k].split(",").map((s) => s.trim()) : vals[k]; });
        spec.secrets.forEach((k: string) => { if (vals[k]) credentials[k] = vals[k]; });
        await post(`/orgs/${org!.id}/marketplace-connections`, { marketplace: m, display_name: name || spec.label, integration_method: spec.methods[0], settings, credentials: Object.keys(credentials).length ? credentials : undefined });
        setVals({}); setName(""); }, "Connection saved. Test it before syncing."); }}>
        <h2 className="font-semibold text-navy md:col-span-3">Connect a marketplace</h2>
        <Field label="Marketplace"><select className="input" value={m} onChange={(e) => { setM(e.target.value); setVals({}); }}>{(catalog.data ?? []).map((c: any) => <option key={c.marketplace} value={c.marketplace}>{c.label}</option>)}</select></Field>
        <Field label="Display name"><input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder={spec?.label} /></Field>
        <div className="text-xs text-slate-500 md:pt-5">Method: {spec?.methods.join(" / ").replace(/_/g, " ")}{spec && !spec.docs_verified && spec.methods[0] === "official_api" ? " · endpoint contract to be confirmed in the partner portal before production" : ""}</div>
        {spec?.settings.map((k: string) => <Field key={k} label={k.replace(/_/g, " ")}><input className="input" value={vals[k] ?? ""} onChange={(e) => setVals({ ...vals, [k]: e.target.value })} /></Field>)}
        {spec?.secrets.map((k: string) => <Field key={k} label={k.replace(/_/g, " ")}><input className="input" type="password" autoComplete="off" value={vals[k] ?? ""} onChange={(e) => setVals({ ...vals, [k]: e.target.value })} /></Field>)}
        <div className="md:col-span-3"><button className="btn" disabled={a.busy || !can("marketplace.connect")}>Save connection</button></div>
      </form>
      <ErrorBox error={a.error || list.error} />
      <Success message={a.ok} />
      {list.loading ? <Loading /> : !list.data?.length ? <Empty title="No marketplace connections" /> : (
        <Table head={["Name", "Marketplace", "Method", "Authorisation", "Health", "Last sync", "API calls", ""]}>
          {list.data.map((c: any) => (
            <tr key={c.id}>
              <td className="td">{c.display_name}{c.demo && <span className="ml-1 rounded bg-amber-100 px-1.5 text-[10px] font-semibold text-amber-800">DEMO</span>}</td><td className="td">{c.label}</td><td className="td text-xs">{c.integration_method.replace(/_/g, " ")}</td>
              <td className="td"><Badge value={c.authorization_status} /></td><td className="td"><Badge value={c.health} /> <span className="text-xs text-red-700">{c.last_error}</span></td>
              <td className="td">{fmtDate(c.last_sync_at)}</td><td className="td">{c.api_calls}</td>
              <td className="td space-x-1 whitespace-nowrap">
                <button className="btn-ghost" onClick={() => act(() => post(`/orgs/${org!.id}/marketplace-connections/${c.id}/test`), "Connection tested.")}>Test</button>
                {(c.integration_method === "official_api" || c.demo) && <button className="btn" disabled={c.authorization_status !== "verified"} onClick={() => act(async () => { const r = await post(`/orgs/${org!.id}/marketplace-connections/${c.id}/sync`); if (r.error) throw new Error(r.error); }, "Synced listings and checked them.")}>Sync</button>}
                <button className="btn-ghost" onClick={() => a.run(async () => setListings({ id: c.id, rows: await get(`/orgs/${org!.id}/marketplace-connections/${c.id}/listings`) }))}>Listings</button>
              </td>
            </tr>
          ))}
        </Table>
      )}
      {listings && (
        <div className="card text-sm"><h2 className="mb-2 font-semibold text-navy">Listings ({listings.rows.length})</h2>
          {listings.rows.map((l) => <ListingRow key={l.id} l={l} orgId={org!.id} />)}
        </div>
      )}
    </Page>
  );
}

export function Notifications() {
  const { org } = useAuth();
  const list = useLoad(() => get(`/orgs/${org!.id}/notifications`), [org?.id]);
  const a = useAction();
  return (
    <Page title="Notifications" actions={<button className="btn-ghost" onClick={() => a.run(async () => { await post(`/orgs/${org!.id}/notifications/read`, {}); list.reload(); })}>Mark all read</button>}>
      <ErrorBox error={a.error || list.error} />
      {list.loading ? <Loading /> : !list.data?.length ? <Empty title="You're all caught up" /> : list.data.map((n: any) => (
        <a key={n.id} href={n.link ?? "#"} className={`card block ${n.read_at ? "opacity-60" : ""}`}>
          <div className="flex justify-between text-sm"><b>{n.title}</b><span className="text-xs text-slate-400">{fmtDate(n.created_at)}</span></div>
          <p className="text-sm text-slate-600">{n.body}</p>
        </a>
      ))}
    </Page>
  );
}

export function Regulatory() {
  const fw = useLoad(() => get("/frameworks/IN-CCPA-2023"), []);
  if (fw.loading) return <Loading />;
  if (fw.error) return <ErrorBox error={fw.error} onRetry={fw.reload} />;
  const p = fw.data;
  return (
    <Page title="Regulatory Framework" subtitle={p.title}>
      <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm"><b>{p.status}</b> · version {p.version}. {p.status_note}</div>
      <Table head={["#", "Category", "Plain-language summary", "Base severity", "Review", "Detector"]}>
        {p.categories.map((c: any) => (
          <tr key={c.code}><td className="td">{c.annexure_item}</td><td className="td font-medium">{c.official_name}</td><td className="td text-xs">{c.description}<div className="mt-1 text-slate-500">Remediation: {c.recommended_remediation}</div></td>
            <td className="td"><Badge kind="severity" value={c.base_severity} /></td><td className="td text-xs">{c.human_review_requirements}</td><td className="td">{c.detector_available ? "available" : "planned"}</td></tr>
        ))}
      </Table>
    </Page>
  );
}

export function Subscription() {
  const { org, can } = useAuth();
  const s = useLoad(() => get(`/orgs/${org!.id}/subscription`), [org?.id]);
  const plans = useLoad(() => get("/plans"), []);
  const a = useAction();
  if (s.loading) return <Loading />;
  return (
    <Page title="Subscription" subtitle={s.data?.payments}>
      <ErrorBox error={a.error || s.error} />
      <Success message={a.ok} />
      <div className="card text-sm"><b>Current plan: {s.data?.plan}</b>{s.data?.subscription && <> · {s.data.subscription.status} · trial ends {fmtDate(s.data.subscription.trial_ends_at)}</>}
        <div className="mt-2 grid gap-2 md:grid-cols-4">{Object.entries(s.data?.usage ?? {}).map(([k, v]: any) => <div key={k}>{k.replace(/_/g, " ")}: <b>{v}</b> / {s.data.limits[k]}</div>)}</div>
      </div>
      <div className="grid gap-3 md:grid-cols-4">
        {Object.entries(plans.data ?? {}).filter(([k]) => k !== "trial").map(([k, v]: any) => (
          <div key={k} className="card space-y-1 text-sm">
            <div className="font-semibold capitalize text-navy">{k}</div>
            <div className="text-lg">{v.price_inr ? `₹${v.price_inr.toLocaleString("en-IN")}/month` : "Custom"}</div>
            <div>{v.assets} assets · {v.scans_per_month} scans/month · {v.users} users</div>
            {can("subscription.manage") && k !== s.data?.plan && <button className="btn-ghost" onClick={() => a.run(() => post(`/orgs/${org!.id}/subscription/change-plan`, { plan: k }), "Plan change requested; it activates after payment.")}>Choose</button>}
          </div>
        ))}
      </div>
    </Page>
  );
}

/** Menu items an organization can hide (must match HIDEABLE_NAV in the API). */
const HIDEABLE_NAV: [string, string][] = [
  ["/assets", "Digital Assets"], ["/marketplaces", "Marketplace Monitor"], ["/quick-check", "Quick Check"],
  ["/scans", "Scan Engine"], ["/findings", "Findings"], ["/checklists", "Product Checklists"], ["/evidence", "Evidence"],
  ["/remediation", "Fix tracker"], ["/reports", "Reports"], ["/notifications", "Notifications"],
];

function MenuVisibility() {
  const { org, can, reloadOrgs } = useAuth();
  const [hidden, setHidden] = useState<string[]>(org?.hidden_nav ?? []);
  useEffect(() => { setHidden(org?.hidden_nav ?? []); }, [org?.id, (org?.hidden_nav ?? []).join()]);
  const a = useAction();
  const manage = can("org.edit");
  const changed = hidden.slice().sort().join() !== (org?.hidden_nav ?? []).slice().sort().join();
  return (
    <div className="card space-y-3 text-sm">
      <div>
        <h2 className="font-semibold text-navy">Menu items</h2>
        <p className="text-xs text-slate-500">Choose which sections appear in the left menu for everyone in this organization. Hiding only removes the menu item; no data is deleted, and you can show it again any time.</p>
      </div>
      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {HIDEABLE_NAV.map(([to, label]) => (
          <label key={to} className="flex items-center gap-2">
            <input type="checkbox" disabled={!manage} checked={!hidden.includes(to)}
              onChange={(e) => setHidden(e.target.checked ? hidden.filter((x) => x !== to) : [...hidden, to])} />
            <span className={hidden.includes(to) ? "text-slate-400 line-through" : ""}>{label}</span>
            {hidden.includes(to) && <span className="text-xs text-slate-400">hidden</span>}
          </label>
        ))}
      </div>
      <ErrorBox error={a.error} />
      <Success message={a.ok} />
      {manage ? (
        <div className="flex gap-2">
          <button className="btn" disabled={!changed || a.busy} onClick={() => a.run(async () => { await patch(`/orgs/${org!.id}`, { hidden_nav: hidden }); await reloadOrgs(); }, "Menu updated.")}>Save menu</button>
          {changed && <button className="btn-ghost" onClick={() => setHidden(org?.hidden_nav ?? [])}>Undo</button>}
        </div>
      ) : <p className="text-xs text-slate-500">Only organization owners and admins can change the menu.</p>}
    </div>
  );
}

export function OrganizationPage() {
  const { org, can } = useAuth();
  const d = useLoad(() => get(`/orgs/${org!.id}`), [org?.id]);
  const a = useAction();
  const [edit, setEdit] = useState<any>(null);
  if (d.loading) return <Loading />;
  const o = d.data;
  return (
    <Page title="Organization" actions={can("org.edit") && !edit && <button className="btn-ghost" onClick={() => setEdit({ name: o.name, industry: o.industry ?? "", address: o.address ?? "", compliance_contact: o.compliance_contact ?? "", retention_months: o.retention_months })}>Edit</button>}>
      <ErrorBox error={a.error || d.error} />
      <Success message={a.ok} />
      {edit ? (
        <form className="card grid gap-3 md:grid-cols-2" onSubmit={(e) => { e.preventDefault(); a.run(async () => { await patch(`/orgs/${org!.id}`, { ...edit, retention_months: Number(edit.retention_months) }); setEdit(null); d.reload(); }, "Saved."); }}>
          {["name", "industry", "address", "compliance_contact"].map((k) => <Field key={k} label={k.replace(/_/g, " ")}><input className="input" value={edit[k]} onChange={(e) => setEdit({ ...edit, [k]: e.target.value })} /></Field>)}
          <Field label="Evidence retention (months)" hint="12–84"><input className="input" type="number" min={12} max={84} value={edit.retention_months} onChange={(e) => setEdit({ ...edit, retention_months: e.target.value })} /></Field>
          <div className="flex gap-2 md:col-span-2"><button className="btn">Save</button><button type="button" className="btn-ghost" onClick={() => setEdit(null)}>Cancel</button></div>
        </form>
      ) : (
        <div className="card grid gap-2 text-sm md:grid-cols-2">
          {["name", "legal_name", "org_type", "industry", "country", "gstin", "address", "email", "compliance_contact", "plan", "status", "verification_status", "retention_months"].map((k) => <div key={k}><span className="text-slate-500">{k.replace(/_/g, " ")}:</span> {String(o[k] ?? "—")}</div>)}
        </div>
      )}
      <MenuVisibility />
    </Page>
  );
}

export function NewOrganization() {
  return <Page title="New organization"><CreateOrg /></Page>;
}

export function SuperAdmin() {
  const orgs = useLoad(() => get("/admin/orgs"), []);
  const jobs = useLoad(() => get("/admin/jobs"), []);
  const health = useLoad(() => get("/admin/health"), []);
  const ai = useLoad(() => get("/admin/ai-usage"), []);
  const a = useAction();
  return (
    <Page title="Super Admin" subtitle="Platform operations. Customer evidence and findings are not visible here.">
      <ErrorBox error={a.error || orgs.error} />
      <div className="card text-sm">Database: {health.data?.database ?? "…"} · Redis: {health.data?.redis ?? "…"}</div>
      <Table head={["Organization", "Type", "Plan", "Status", "Verification", "Created", ""]}>
        {(orgs.data ?? []).map((o: any) => (
          <tr key={o.id}><td className="td">{o.name}<div className="text-xs text-slate-500">{o.legal_name}</div></td><td className="td">{o.org_type}</td>
            <td className="td"><select className="input" value={o.plan} onChange={(e) => a.run(async () => { await patch(`/admin/orgs/${o.id}`, { plan: e.target.value }); orgs.reload(); })}>{["trial", "starter", "growth", "professional", "enterprise"].map((p) => <option key={p}>{p}</option>)}</select></td>
            <td className="td"><Badge value={o.status} /></td><td className="td">{o.verification_status}</td><td className="td">{o.created_at.slice(0, 10)}</td>
            <td className="td space-x-1 whitespace-nowrap">
              {o.verification_status !== "verified" && <button className="btn-ghost" onClick={() => a.run(async () => { await patch(`/admin/orgs/${o.id}`, { verification_status: "verified" }); orgs.reload(); })}>Verify</button>}
              <button className="btn-ghost" onClick={() => a.run(async () => { await patch(`/admin/orgs/${o.id}`, { status: o.status === "active" ? "deactivated" : "active" }); orgs.reload(); })}>{o.status === "active" ? "Deactivate" : "Activate"}</button>
            </td></tr>
        ))}
      </Table>
      <div className="card text-sm"><h2 className="mb-2 font-semibold text-navy">Recent scan jobs</h2>
        {(jobs.data ?? []).slice(0, 30).map((j: any) => <p key={j.id}>{fmtDate(j.created_at)} · org {short(j.org_id)} · {j.scan_type} · <Badge value={j.state} /> {j.failure_code}</p>)}
      </div>
      <div className="card text-sm"><h2 className="mb-2 font-semibold text-navy">AI usage by organization</h2>
        {(ai.data ?? []).map((r: any, i: number) => <p key={i}>org {short(r.org_id)} · {r.provider}: {r.calls} calls, ${r.cost_usd}</p>)}
      </div>
    </Page>
  );
}

function DemoMode() {
  const { orgs, selectOrg, reloadOrgs } = useAuth();
  const demo = useLoad(() => get<{ enabled: boolean; org_id: string | null; name: string | null; created_at: string | null }>("/me/demo-workspace"), []);
  const a = useAction();
  const busy = a.busy;
  const on = !!demo.data?.enabled;
  const run = (fn: () => Promise<void>, msg: string) => a.run(fn, msg);
  const enable = (reset: boolean) => run(async () => {
    const r = await post<{ org_id: string }>("/me/demo-workspace", { reset });
    await reloadOrgs();
    selectOrg(r.org_id);
    demo.reload();
  }, reset ? "Demo workspace rebuilt with fresh sample data." : "Demo workspace is on. You are now in DeskNest Retail (Demo).");
  const disable = () => run(async () => {
    await del("/me/demo-workspace");
    const list = await reloadOrgs();
    const real = list.find((o) => !o.is_demo);
    if (real) selectOrg(real.id);
    demo.reload();
  }, "Demo workspace turned off and archived.");
  return (
    <div className="card space-y-3 text-sm">
      <ErrorBox error={a.error || demo.error} />
      <Success message={a.ok} />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-semibold text-navy">Demo mode</h2>
          <p className="text-slate-600">A separate sample organization, <b>DeskNest Retail (Demo)</b>, pre-filled with scans of the DeskNest demonstration store, findings at every stage, remediation work, a team, Amazon India, Flipkart and Meesho seller accounts with sample listings, and a product compliance checklist. Your real organizations are not changed.</p>
        </div>
        <label className="flex cursor-pointer items-center gap-2 font-medium">
          <input type="checkbox" className="h-5 w-5" checked={on} disabled={busy || demo.loading} onChange={(e) => (e.target.checked ? enable(false) : disable())} aria-label="Demo mode" />
          {busy ? "Preparing sample data…" : on ? "On" : "Off"}
        </label>
      </div>
      {on && (
        <div className="flex flex-wrap items-center gap-2">
          <button className="btn" disabled={busy} onClick={() => selectOrg(demo.data!.org_id!)}>Open demo workspace</button>
          <button className="btn-ghost" disabled={busy} onClick={() => enable(true)}>Reset sample data</button>
          {orgs.some((o) => !o.is_demo) && <button className="btn-ghost" disabled={busy} onClick={() => selectOrg(orgs.find((o) => !o.is_demo)!.id)}>Back to my organization</button>}
          <span className="text-xs text-slate-500">Created {fmtDate(demo.data?.created_at)}</span>
        </div>
      )}
      <p className="text-xs text-slate-500">In the demo workspace, new scans replay the recorded DeskNest pages through the real detectors, and marketplace syncs re-check the sample listings. Nothing is fetched from Amazon, Flipkart or Meesho. Use a normal organization to scan a live site.</p>
    </div>
  );
}

export function Settings() {
  const { user } = useAuth();
  const sessions = useLoad(() => get("/me/sessions"), []);
  const history = useLoad(() => get("/me/login-history"), []);
  const [enroll, setEnroll] = useState<{ otpauth_uri: string; secret: string } | null>(null);
  const [code, setCode] = useState("");
  const a = useAction();
  return (
    <Page title="Account & Demo">
      <ErrorBox error={a.error} />
      <Success message={a.ok} />
      <DemoMode />
      <div className="card space-y-2 text-sm">
        <h2 className="font-semibold text-navy">Multi-factor authentication</h2>
        <p>Status: <b>{user?.mfa_enabled ? "enabled" : "not enabled"}</b>. Optional, and recommended for owners and admins.</p>
        {!user?.mfa_enabled && !enroll && <button className="btn" onClick={() => a.run(async () => setEnroll(await post("/auth/mfa/enroll")))}>Set up authenticator app</button>}
        {enroll && (
          <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); a.run(async () => { await post("/auth/mfa/confirm", { code }); setEnroll(null); }, "MFA enabled. Sign in again to apply it to this session."); }}>
            <p>Add this key to your authenticator app: <code className="break-all">{enroll.secret}</code></p>
            <p className="text-xs text-slate-500 break-all">{enroll.otpauth_uri}</p>
            <div className="flex gap-2"><input className="input max-w-[10rem]" inputMode="numeric" placeholder="6-digit code" value={code} onChange={(e) => setCode(e.target.value)} /><button className="btn">Confirm</button></div>
          </form>
        )}
      </div>
      <div className="card text-sm">
        <h2 className="mb-2 font-semibold text-navy">Active sessions</h2>
        {(sessions.data ?? []).map((s: any) => (
          <div key={s.id} className="flex flex-wrap items-center gap-3 border-b border-slate-100 py-1"><span>{s.ip}</span><span className="max-w-md truncate text-xs text-slate-500">{s.user_agent}</span><span className="text-xs">last seen {fmtDate(s.last_seen_at)}</span>
            {s.current ? <Badge value="current" /> : <button className="btn-ghost" onClick={() => a.run(async () => { await del(`/me/sessions/${s.id}`); sessions.reload(); }, "Session ended.")}>Sign out</button>}</div>
        ))}
      </div>
      <div className="card text-sm">
        <h2 className="mb-2 font-semibold text-navy">Login history</h2>
        {(history.data ?? []).slice(0, 20).map((h: any, i: number) => <p key={i}>{fmtDate(h.at)} · {h.event} · {h.success ? "success" : "failed"} · {h.ip}</p>)}
      </div>
    </Page>
  );
}
