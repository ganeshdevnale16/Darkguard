import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { blobUrl, download, get, patch, post, upload } from "../api";
import { useAuth } from "../auth";
import { Badge, Empty, ErrorBox, Field, Loading, Page, Success, Table, fmtDate, short, useAction, useLoad } from "../components/ui";

const STATUS_LABEL: Record<string, string> = {
  not_started: "Not started", in_review: "In review", compliant: "Compliant", gap: "Gap", not_applicable: "Not applicable",
};
const STATUS_STYLE: Record<string, string> = {
  not_started: "bg-slate-100 text-slate-700", in_review: "bg-amber-100 text-amber-800", compliant: "bg-green-100 text-green-800",
  gap: "bg-red-100 text-red-800", not_applicable: "bg-slate-200 text-slate-600",
};
const AUTO_STYLE: Record<string, string> = {
  found: "bg-green-50 text-green-800 border-green-200", review: "bg-amber-50 text-amber-800 border-amber-200",
  not_found: "bg-red-50 text-red-800 border-red-200",
};
const AUTO_LABEL: Record<string, string> = { found: "Looks OK", review: "Needs a look", not_found: "Missing on page" };

function StatusPill({ s }: { s: string }) {
  return <span className={`inline-block whitespace-nowrap rounded px-1.5 py-0.5 text-xs font-medium ${STATUS_STYLE[s]}`}>{STATUS_LABEL[s] ?? s}</span>;
}

function Progress({ c }: { c: any }) {
  const pct = (n: number) => (c.total ? (100 * n) / c.total : 0);
  return (
    <div>
      <div className="flex h-2 w-full overflow-hidden rounded bg-slate-100" role="img" aria-label={`${c.progress}% decided`}>
        <div className="bg-green-600" style={{ width: `${pct(c.compliant)}%` }} />
        <div className="bg-red-600" style={{ width: `${pct(c.gap)}%` }} />
        <div className="bg-slate-400" style={{ width: `${pct(c.not_applicable)}%` }} />
        <div className="bg-amber-400" style={{ width: `${pct(c.in_review)}%` }} />
      </div>
      <div className="mt-1 text-xs text-slate-500">{c.compliant} compliant · {c.gap} gaps · {c.not_applicable} N/A · {c.in_review} in review · {c.not_started} not started</div>
    </div>
  );
}

export function Checklists() {
  const { org, can } = useAuth();
  const list = useLoad(() => get(`/orgs/${org!.id}/compliance-reviews`), [org?.id]);
  const [open, setOpen] = useState(false);
  return (
    <Page title="Compliance Checklists"
      subtitle="Product compliance reviews: Legal Metrology, FSSAI, Consumer Protection & E-Commerce, Cosmetics. People decide each item on evidence; automatic page checks are hints."
      actions={can("checklist.manage") && <button className="btn" onClick={() => setOpen(!open)}>{open ? "Close" : "New review"}</button>}>
      {open && <NewReview />}
      <ErrorBox error={list.error} onRetry={list.reload} />
      {list.loading ? <Loading /> : !list.data?.length ? <Empty title="No compliance reviews yet">Create one per product or product line.</Empty> : (
        <Table head={["Review", "Product", "Types", "Progress", "Status", "Created"]}>
          {list.data.map((r: any) => (
            <tr key={r.id} className="hover:bg-mist">
              <td className="td"><Link className="font-medium text-navy hover:underline" to={`/checklists/${r.id}`}>{r.name}</Link></td>
              <td className="td">{r.product_name ?? "—"}{r.brand && <div className="text-xs text-slate-500">{r.brand}</div>}</td>
              <td className="td text-xs">{r.product_types.join(", ")}</td>
              <td className="td w-64"><Progress c={r.counts} /></td>
              <td className="td"><Badge value={r.status === "completed" ? "completed" : "pending"} /></td>
              <td className="td">{fmtDate(r.created_at)}</td>
            </tr>
          ))}
        </Table>
      )}
    </Page>
  );
}

function NewReview() {
  const { org } = useAuth();
  const nav = useNavigate();
  const pack = useLoad(() => get("/checklists/packs"), []);
  const assets = useLoad(() => get(`/orgs/${org!.id}/assets`), [org?.id]);
  const [f, setF] = useState<any>({ name: "", product_name: "", brand: "", sku: "", product_url: "", asset_id: "" });
  const [types, setTypes] = useState<string[]>(["packaged"]);
  const [fws, setFws] = useState<string[]>([]);
  const a = useAction();
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  if (pack.loading) return <Loading />;
  const p = pack.data;
  const count = p ? p.checkpoints.filter((c: any) => (!fws.length || fws.includes(c.framework)) && (c.applies_to.includes("all") || c.applies_to.some((t: string) => types.includes(t)))).length : 0;
  return (
    <form className="card space-y-3" onSubmit={(e) => { e.preventDefault(); a.run(async () => {
      const body: any = Object.fromEntries(Object.entries(f).filter(([, v]) => v !== ""));
      body.product_types = types;
      if (fws.length) body.frameworks = fws;
      const r = await post(`/orgs/${org!.id}/compliance-reviews`, body);
      nav(`/checklists/${r.id}`);
    }); }}>
      <div className="grid gap-3 md:grid-cols-4">
        <Field label="Review name"><input className="input" required value={f.name} onChange={set("name")} placeholder="e.g. Q1 label review — Aurora" /></Field>
        <Field label="Product name"><input className="input" value={f.product_name} onChange={set("product_name")} /></Field>
        <Field label="Brand"><input className="input" value={f.brand} onChange={set("brand")} /></Field>
        <Field label="SKU"><input className="input" value={f.sku} onChange={set("sku")} /></Field>
      </div>
      <fieldset>
        <legend className="label">Product type (decides which checks apply)</legend>
        <div className="flex flex-wrap gap-4 text-sm">{Object.entries(p.product_types).map(([k, v]: any) => (
          <label key={k} className="flex items-center gap-1"><input type="checkbox" checked={types.includes(k)} onChange={(e) => setTypes(e.target.checked ? [...types, k] : types.filter((t) => t !== k))} />{v}</label>
        ))}</div>
      </fieldset>
      <fieldset>
        <legend className="label">Frameworks (leave all unticked for every applicable one)</legend>
        <div className="flex flex-wrap gap-4 text-sm">{Object.entries(p.frameworks).map(([k, v]: any) => (
          <label key={k} className="flex items-center gap-1"><input type="checkbox" checked={fws.includes(k)} onChange={(e) => setFws(e.target.checked ? [...fws, k] : fws.filter((t) => t !== k))} />{v}</label>
        ))}</div>
      </fieldset>
      <div className="grid gap-3 md:grid-cols-2">
        <Field label="Linked website (optional)" hint="Needed for automatic product-page checks and dark-pattern results">
          <select className="input" value={f.asset_id} onChange={set("asset_id")}><option value="">None</option>
            {(assets.data ?? []).map((x: any) => <option key={x.id} value={x.id}>{x.name} ({x.identifier}){x.authorization_status !== "verified" ? " — not verified" : ""}</option>)}
          </select>
        </Field>
        <Field label="Product page URL (optional)" hint="Must be on the linked website's domain"><input className="input" type="url" value={f.product_url} onChange={set("product_url")} /></Field>
      </div>
      <p className="text-sm text-slate-600">{count} checklist items will be created.</p>
      <ErrorBox error={a.error} />
      <button className="btn" disabled={a.busy || !types.length || !count}>Create review</button>
    </form>
  );
}

export function ChecklistDetail() {
  const { id } = useParams();
  const { org, can } = useAuth();
  const d = useLoad(() => get(`/orgs/${org!.id}/compliance-reviews/${id}`), [org?.id, id]);
  const members = useLoad(() => get(`/orgs/${org!.id}/members`), [org?.id]);
  const a = useAction();
  const [filter, setFilter] = useState("");
  if (d.loading && !d.data) return <Loading />;
  if (d.error) return <ErrorBox error={d.error} onRetry={d.reload} />;
  const r = d.data;
  const done = r.status === "completed";
  const act = (fn: () => Promise<unknown>, msg?: string) => a.run(async () => { await fn(); d.reload(); }, msg);
  const items = r.items.filter((i: any) => !filter || i.status === filter);
  const groups: Record<string, any[]> = {};
  items.forEach((i: any) => { (groups[i.checkpoint.framework] ??= []).push(i); });
  return (
    <Page title={r.name} subtitle={<>{r.product_name ?? "—"}{r.brand ? ` · ${r.brand}` : ""}{r.sku ? ` · SKU ${r.sku}` : ""} · {r.product_types.join(", ")} · pack {r.pack_version}</>}
      actions={<>
        {can("checklist.manage") && !done && <button className="btn-ghost" disabled={a.busy} onClick={() => act(() => post(`/orgs/${org!.id}/compliance-reviews/${id}/auto-check`), "Automatic checks finished. See the hints on each item.")}>{a.busy ? "Checking…" : "Run automatic checks"}</button>}
        {can("report.export") && <>
          <button className="btn-ghost" onClick={() => a.run(() => download(`/orgs/${org!.id}/compliance-reviews/${id}/report?format=pdf`, `compliance-review-${short(id)}.pdf`))}>PDF report</button>
          <button className="btn-ghost" onClick={() => a.run(() => download(`/orgs/${org!.id}/compliance-reviews/${id}/report?format=xlsx`, `compliance-review-${short(id)}.xlsx`))}>Excel</button>
        </>}
        {can("checklist.manage") && (done
          ? <button className="btn-ghost" onClick={() => act(() => post(`/orgs/${org!.id}/compliance-reviews/${id}/reopen`), "Review reopened.")}>Reopen</button>
          : <button className="btn" disabled={a.busy} onClick={() => act(() => post(`/orgs/${org!.id}/compliance-reviews/${id}/sign-off`), "Review signed off.")}>Sign off</button>)}
      </>}>
      <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-xs text-charcoal"><b>{r.pack_status.status}</b>: {r.pack_status.note}</div>
      <ErrorBox error={a.error} />
      <Success message={a.ok} />
      <div className="card space-y-2">
        <Progress c={r.counts} />
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-slate-500">Show:</span>
          {["", "not_started", "in_review", "gap", "compliant", "not_applicable"].map((s) => (
            <button key={s} className={`rounded px-2 py-0.5 text-xs ${filter === s ? "bg-navy text-white" : "bg-mist"}`} onClick={() => setFilter(s)}>{s ? STATUS_LABEL[s] : "All"}</button>
          ))}
          {r.last_auto_check_at && <span className="ml-auto text-xs text-slate-500">Automatic checks: {fmtDate(r.last_auto_check_at)}</span>}
          {done && <span className="ml-auto text-xs text-green-700">Signed off {fmtDate(r.signed_off_at)}</span>}
        </div>
      </div>
      {Object.entries(groups).map(([fw, list]) => (
        <div key={fw} className="space-y-2">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-navy">{r.frameworks_catalog[fw] ?? fw}</h2>
          {list.map((i: any) => <ItemCard key={i.id} item={i} reviewId={id!} members={members.data ?? []} locked={done} onChange={d.reload} />)}
        </div>
      ))}
      {!items.length && <Empty title="No items with this status" />}
    </Page>
  );
}

function ItemCard({ item, reviewId, members, locked, onChange }: { item: any; reviewId: string; members: any[]; locked: boolean; onChange: () => void }) {
  const { org, can, user } = useAuth();
  const cp = item.checkpoint;
  const [notes, setNotes] = useState(item.notes ?? "");
  const [open, setOpen] = useState(false);
  const [preview, setPreview] = useState<Record<string, string>>({});
  const a = useAction();
  const base = `/orgs/${org!.id}/compliance-reviews/${reviewId}/items/${item.id}`;
  const act = (fn: () => Promise<unknown>, msg?: string) => a.run(async () => { await fn(); onChange(); }, msg);
  const setStatus = (status: string) => act(() => patch(base, { status, notes: notes || undefined }), `Marked ${STATUS_LABEL[status].toLowerCase()}.`);
  const auto = item.auto_result?.checks ? Object.values(item.auto_result.checks) as any[] : [];
  const ownItem = item.owner_id && item.owner_id === user?.id;
  return (
    <div className="card space-y-2 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2"><span className="font-mono text-xs text-slate-500">{cp.id}</span><span className="font-semibold text-navy">{cp.requirement}</span><StatusPill s={item.status} />
            {item.auto_summary && <span className={`rounded border px-1.5 py-0.5 text-xs ${AUTO_STYLE[item.auto_summary]}`}>Auto: {AUTO_LABEL[item.auto_summary]}</span>}</div>
          <div className="text-xs text-slate-500">{cp.pillar} · {cp.section}</div>
        </div>
        <div className="text-xs text-slate-500">Owner: {item.owner_name ?? "—"}{item.due_date ? ` · due ${item.due_date.slice(0, 10)}` : ""}{item.reviewer_name ? ` · decided by ${item.reviewer_name}` : ""}</div>
      </div>
      <p>{cp.details}</p>
      <p className="text-xs"><b>Evidence required:</b> {cp.evidence_required}</p>
      <button className="text-xs text-navy underline" onClick={() => setOpen(!open)}>{open ? "Hide" : "Show"} legal references and automatic check details</button>
      {open && (
        <div className="space-y-1 rounded bg-mist p-2 text-xs">
          <p><b>Reference (as submitted):</b> {cp.reference_submitted}</p>
          <p><b>Suggested reference</b> <span className="rounded bg-amber-100 px-1 text-amber-800">to verify</span>: {cp.reference_suggested}</p>
          <p className="text-slate-600">{cp.reference_note}</p>
          {auto.length > 0 ? auto.map((c: any) => (
            <p key={c.label}><span className={`rounded border px-1 ${AUTO_STYLE[c.result]}`}>{AUTO_LABEL[c.result]}</span> {c.label}{c.detail ? ` — ${c.detail}` : ""}{c.matches?.length ? `: “${c.matches.join("”, “")}”` : ""}</p>
          )) : <p className="text-slate-500">{cp.auto_checks.length ? "Automatic checks not run yet." : "Document-only check: no automatic check possible."}</p>}
          {item.auto_result?.source && <p className="text-slate-500">Checked on: {item.auto_result.source}</p>}
        </div>
      )}
      <div className="space-y-1">
        <div className="text-xs font-medium text-slate-600">Evidence ({item.evidence.length})</div>
        {item.evidence.map((e: any) => (
          <div key={e.id} className="flex flex-wrap items-center gap-2 text-xs">
            <span>{e.filename || e.type}</span><span className="font-mono text-slate-400">sha256 {e.sha256.slice(0, 16)}…</span>
            {preview[e.id] ? <a className="text-navy underline" href={preview[e.id]} target="_blank" rel="noreferrer">Open</a>
              : <button className="text-navy underline" onClick={() => a.run(async () => { const u = await blobUrl(`/orgs/${org!.id}/evidence/${e.id}/content`); setPreview((p) => ({ ...p, [e.id]: u })); })}>Fetch (logged)</button>}
          </div>
        ))}
        {!locked && can("checklist.contribute") && (
          <input type="file" accept="application/pdf,image/png,image/jpeg" className="text-xs" aria-label={`Upload evidence for ${cp.id}`} onChange={(e) => {
            const file = e.target.files?.[0]; if (!file) return;
            const fd = new FormData(); fd.append("file", file);
            act(() => upload(`${base}/evidence`, fd), "Evidence uploaded and hashed."); e.target.value = "";
          }} />
        )}
      </div>
      {!locked && (
        <div className="grid gap-2 border-t pt-2 md:grid-cols-3">
          <Field label="Notes (required for Gap or N/A)"><textarea className="input h-16" value={notes} onChange={(e) => setNotes(e.target.value)} onBlur={() => notes !== (item.notes ?? "") && can("checklist.contribute") && act(() => patch(base, { notes }))} /></Field>
          {can("checklist.manage") && (
            <Field label="Owner">
              <select className="input" value={item.owner_id ?? ""} onChange={(e) => act(() => patch(base, { owner_id: e.target.value || null }), "Owner set.")}>
                <option value="">Unassigned</option>{members.filter((m) => m.status === "active").map((m) => <option key={m.user_id} value={m.user_id}>{m.full_name || m.email}</option>)}
              </select>
            </Field>
          )}
          {can("checklist.review") && (
            <div className="space-y-1">
              <span className="label">Decision</span>
              <div className="flex flex-wrap gap-1">
                <button className="btn" disabled={a.busy || !item.evidence.length || ownItem} title={!item.evidence.length ? "Attach evidence first" : ownItem ? "Another reviewer must confirm your own item" : ""} onClick={() => setStatus("compliant")}>Compliant</button>
                <button className="btn-danger" disabled={a.busy} onClick={() => setStatus("gap")}>Gap</button>
                <button className="btn-ghost" disabled={a.busy} onClick={() => setStatus("not_applicable")}>N/A</button>
              </div>
            </div>
          )}
        </div>
      )}
      <ErrorBox error={a.error} />
      <Success message={a.ok} />
    </div>
  );
}
