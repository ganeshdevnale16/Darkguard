import { Fragment, useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { blobUrl, del, download, get, patch, post, upload } from "../api";
import { useAuth } from "../auth";
import { Badge, Empty, ErrorBox, Field, Guide, Loading, Page, Steps, Success, Table, fmtDate, short, useAction, useLoad } from "../components/ui";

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
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("tab") === "library" ? "library" : "reviews";
  const list = useLoad(() => get(`/orgs/${org!.id}/compliance-reviews`), [org?.id]);
  const [open, setOpen] = useState(false);
  const tabs = (
    <div className="flex gap-1 border-b border-slate-200">
      {[["reviews", "Product reviews"], ["library", "Checkpoint library"]].map(([k, l]) => (
        <button key={k} className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === k ? "border-gold font-semibold text-navy" : "border-transparent text-slate-500 hover:text-navy"}`}
          onClick={() => setSp(k === "library" ? { tab: "library" } : {})}>{l}</button>
      ))}
    </div>
  );
  if (tab === "library") {
    return (
      <Page title="Product Checklists" subtitle="Your master list of checkpoints. Every new product review is built from it. Add your own, edit the wording, or switch checkpoints off.">
        {tabs}
        <CheckpointLibrary />
      </Page>
    );
  }
  return (
    <Page title="Product Checklists"
      subtitle="Check a product against labelling and consumer-law rules (Legal Metrology, FSSAI, Consumer Protection, Cosmetics, and any you add)."
      actions={can("checklist.manage") && <button className="btn" onClick={() => setOpen(!open)}>{open ? "Close" : "New product review"}</button>}>
      {tabs}
      <Guide id="checklists" title="What is a product review?">
        <p className="mb-2">A <b>product review</b> is one filled-in checklist for one product, for example “ErgoLift stand, launch check”. The questions come from your <Link className="text-navy underline" to="/checklists?tab=library">Checkpoint library</Link>.</p>
        <Steps current={-1} steps={[
          { label: "Create", hint: "Pick the product and its type; the matching checkpoints are added." },
          { label: "Add proof", hint: "Upload a label photo, licence PDF, etc. for each checkpoint." },
          { label: "Decide", hint: "A reviewer marks each one Compliant, Gap or Not applicable." },
          { label: "Sign off", hint: "When all are decided, sign off and download the PDF/Excel report." },
        ]} />
      </Guide>
      {open && <NewReview />}
      <ErrorBox error={list.error} onRetry={list.reload} />
      {list.loading ? <Loading /> : !list.data?.length ? <Empty title="No product reviews yet">Click “New product review” and create one per product or product line.</Empty> : (
        <Table head={["Product review", "Product", "Types", "Progress", "Status", "Created"]}>
          {list.data.map((r: any) => (
            <tr key={r.id} className="hover:bg-mist">
              <td className="td"><Link className="font-medium text-navy hover:underline" to={`/checklists/${r.id}`}>{r.name}</Link></td>
              <td className="td">{r.product_name ?? "—"}{r.brand && <div className="text-xs text-slate-500">{r.brand}</div>}</td>
              <td className="td text-xs">{r.product_types.join(", ")}</td>
              <td className="td w-64"><Progress c={r.counts} /></td>
              <td className="td">{r.status === "completed" ? <Badge value="completed" /> : <span className="text-xs text-slate-600">{r.counts.decided}/{r.counts.total} decided</span>}</td>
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
  const pack = useLoad(() => get(`/orgs/${org!.id}/checkpoints`), [org?.id]);
  const assets = useLoad(() => get(`/orgs/${org!.id}/assets`), [org?.id]);
  const [f, setF] = useState<any>({ name: "", product_name: "", brand: "", sku: "", product_url: "", asset_id: "" });
  const [types, setTypes] = useState<string[]>(["packaged"]);
  const [fws, setFws] = useState<string[]>([]);
  const a = useAction();
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  if (pack.loading) return <Loading />;
  const p = pack.data;
  const count = p ? p.checkpoints.filter((c: any) => c.active && (!fws.length || fws.includes(c.framework)) && (c.applies_to.includes("all") || c.applies_to.some((t: string) => types.includes(t)))).length : 0;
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
      <p className="text-sm text-slate-600">{count} checklist items will be created from your checkpoint library. <Link className="text-navy underline" to="/checklists?tab=library">Manage checkpoints</Link></p>
      <ErrorBox error={a.error} />
      <button className="btn" disabled={a.busy || !types.length || !count}>Create review</button>
    </form>
  );
}

export function ChecklistDetail() {
  const { id } = useParams();
  const { org, can } = useAuth();
  const nav = useNavigate();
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
  const inReview = new Set<string>(r.items.map((i: any) => i.checkpoint.id));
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
        {can("checklist.manage") && !done && <button className="btn-danger" disabled={a.busy} onClick={() => {
          if (confirm(`Delete the review "${r.name}" and its ${r.counts.total} checklist items? This cannot be undone.`))
            a.run(async () => { await del(`/orgs/${org!.id}/compliance-reviews/${id}`); nav("/checklists"); });
        }}>Delete</button>}
        {can("checklist.manage") && (done
          ? <button className="btn-ghost" onClick={() => act(() => post(`/orgs/${org!.id}/compliance-reviews/${id}/reopen`), "Review reopened.")}>Reopen</button>
          : <button className="btn" disabled={a.busy} onClick={() => act(() => post(`/orgs/${org!.id}/compliance-reviews/${id}/sign-off`), "Review signed off.")}>Sign off</button>)}
      </>}>
      <div className="card space-y-3">
        <Steps current={done ? 3 : r.counts.decided === r.counts.total ? 2 : 1} done={done} steps={[
          { label: "Created", hint: `${r.counts.total} checkpoints` },
          { label: "Add proof & decide", hint: `${r.counts.decided} of ${r.counts.total} decided` },
          { label: "Sign off", hint: "Then download the report" },
        ]} />
        <div className="rounded-md border border-gold/60 bg-amber-50 p-3 text-sm">
          <div className="text-xs font-semibold uppercase tracking-wide text-amber-800">What to do now</div>
          {done ? <p className="mt-1">Signed off. Download the PDF or Excel report above. To change anything, click Reopen.</p>
            : r.counts.decided === r.counts.total ? <p className="mt-1">Every checkpoint is decided. Click <b>Sign off</b> (top right) to finish the review.</p>
            : <p className="mt-1">Go through the checkpoints below. For each one: upload proof, then a reviewer clicks <b>Compliant</b>, <b>Gap</b> or <b>N/A</b>. {r.counts.not_started + r.counts.in_review} still open. Tip: <b>Run automatic checks</b> reads the product page and gives hints.</p>}
        </div>
      </div>
      <details className="rounded-md border border-amber-300 bg-amber-50 p-3 text-xs text-charcoal"><summary className="cursor-pointer"><b>{r.pack_status.status}</b> rule references: please verify</summary><p className="mt-1">{r.pack_status.note}</p></details>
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
      {can("checklist.manage") && !done && <AddItem reviewId={id!} exclude={inReview} onAdded={d.reload} />}
      {!items.length && <Empty title="No items with this status" />}
    </Page>
  );
}

function ItemCard({ item, reviewId, members, locked, onChange }: { item: any; reviewId: string; members: any[]; locked: boolean; onChange: () => void }) {
  const { org, can, user } = useAuth();
  const cp = item.checkpoint;
  const [notes, setNotes] = useState(item.notes ?? "");
  useEffect(() => { setNotes(item.notes ?? ""); }, [item.notes]); // e.g. after automatic checks wrote a note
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
        <div className="flex items-center gap-3 text-xs text-slate-500">
          <span>Owner: {item.owner_name ?? "—"}{item.due_date ? ` · due ${item.due_date.slice(0, 10)}` : ""}{item.reviewer_name ? ` · decided by ${item.reviewer_name}` : ""}</span>
          {!locked && can("checklist.manage") && !item.evidence.length && ["not_started", "in_review"].includes(item.status) && (
            <button className="text-red-700 hover:underline" disabled={a.busy} onClick={() => confirm(`Remove ${cp.id} from this review?`) && act(() => del(base), "Removed from this review.")}>Remove</button>
          )}
        </div>
      </div>
      <p>{cp.details}</p>
      <p className="text-xs"><b>Proof to upload:</b> {cp.evidence_required || "any document that shows this is met"}</p>
      {!locked && ["not_started", "in_review"].includes(item.status) && (
        <p className="rounded bg-mist px-2 py-1 text-xs text-slate-600">To do: {item.evidence.length ? "proof uploaded. A reviewer now marks it Compliant, Gap or N/A." : "upload the proof below, then a reviewer decides."}</p>
      )}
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
          <Field label="Notes (required for Gap or N/A)"><textarea className="input h-28 text-xs" value={notes} onChange={(e) => setNotes(e.target.value)} onBlur={() => notes !== (item.notes ?? "") && can("checklist.contribute") && act(() => patch(base, { notes }))} /></Field>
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

/** Adds a checkpoint from the library to one review. */
function AddItem({ reviewId, exclude, onAdded }: { reviewId: string; exclude: Set<string>; onAdded: () => void }) {
  const { org } = useAuth();
  const libr = useLoad(() => get(`/orgs/${org!.id}/checkpoints`), [org?.id]);
  const [code, setCode] = useState("");
  const a = useAction();
  const options = (libr.data?.checkpoints ?? []).filter((c: any) => c.active && !exclude.has(c.id));
  return (
    <div className="card flex flex-wrap items-end gap-2 text-sm">
      <Field label="Add a checkpoint to this review">
        <select className="input w-96" value={code} onChange={(e) => setCode(e.target.value)}>
          <option value="">Choose from the library…</option>
          {options.map((c: any) => <option key={c.id} value={c.id}>{c.id} · {c.requirement} ({libr.data.frameworks[c.framework] ?? c.framework})</option>)}
        </select>
      </Field>
      <button className="btn" disabled={!code || a.busy} onClick={() => a.run(async () => { await post(`/orgs/${org!.id}/compliance-reviews/${reviewId}/items`, { code }); setCode(""); onAdded(); }, "Checkpoint added.")}>Add</button>
      <Link className="pb-2 text-xs text-navy underline" to="/checklists?tab=library">New checkpoint in the library</Link>
      <ErrorBox error={a.error} />
      <Success message={a.ok} />
    </div>
  );
}

const EMPTY_CP = { code: "", framework: "", framework_label: "", pillar: "", section: "", requirement: "", details: "", evidence_required: "",
  reference_submitted: "", reference_suggested: "", reference_note: "", applies_to: ["all"] as string[], auto_checks: [] as string[] };

/** The organization's checkpoints: built-in ones from the customer's review table plus custom ones. */
function CheckpointLibrary() {
  const { org, can } = useAuth();
  const d = useLoad(() => get(`/orgs/${org!.id}/checkpoints`), [org?.id]);
  const [editing, setEditing] = useState<string | null>(null); // checkpoint id, "new", or null
  const [q, setQ] = useState("");
  const [showOff, setShowOff] = useState(true);
  const a = useAction();
  const manage = can("checklist.manage");
  if (d.loading && !d.data) return <Loading />;
  if (d.error) return <ErrorBox error={d.error} onRetry={d.reload} />;
  const L = d.data;
  const act = (fn: () => Promise<unknown>, msg: string) => a.run(async () => { await fn(); d.reload(); }, msg);
  const term = q.trim().toLowerCase();
  const rows = L.checkpoints.filter((c: any) => (showOff || c.active) && (!term || `${c.id} ${c.requirement} ${c.details} ${c.section}`.toLowerCase().includes(term)));
  const groups: Record<string, any[]> = {};
  rows.forEach((c: any) => { (groups[c.framework] ??= []).push(c); });
  const active = L.checkpoints.filter((c: any) => c.active).length;
  return (
    <div className="space-y-3">
      <div className="card flex flex-wrap items-center gap-3 text-sm">
        <span><b>{active}</b> active of {L.checkpoints.length} checkpoints · {Object.keys(L.frameworks).length} frameworks</span>
        <input className="input w-64" placeholder="Search checkpoints" value={q} onChange={(e) => setQ(e.target.value)} />
        <label className="flex items-center gap-1 text-xs text-slate-600"><input type="checkbox" checked={showOff} onChange={(e) => setShowOff(e.target.checked)} />Show switched-off</label>
        {manage && <button className="btn ml-auto" onClick={() => setEditing(editing === "new" ? null : "new")}>{editing === "new" ? "Close" : "Add checkpoint"}</button>}
      </div>
      <p className="text-xs text-slate-500">Built-in checkpoints come from your compliance review table (references marked "to verify" until counsel confirms them). Changes here apply to new reviews; existing reviews keep the wording they were created with. Use "Add a checkpoint" inside a review to add one there.</p>
      {editing === "new" && <CheckpointForm lib={L} initial={EMPTY_CP} onDone={() => { setEditing(null); d.reload(); }} />}
      <ErrorBox error={a.error} />
      <Success message={a.ok} />
      {Object.entries(groups).map(([fw, list]) => (
        <div key={fw} className="space-y-1">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-navy">{L.frameworks[fw] ?? fw} <span className="font-normal normal-case text-slate-400">({list.length})</span></h2>
          <div className="overflow-x-auto rounded-md border border-slate-200 bg-white">
            <table className="w-full">
              <thead className="bg-mist"><tr>{["Code", "Checkpoint", "Applies to", "Auto", "Source", ""].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
              <tbody>
                {list.map((c: any) => (<Fragment key={c.id}>
                  <tr className={`border-t border-slate-100 ${c.active ? "" : "opacity-50"}`}>
                    <td className="td font-mono text-xs">{c.id}</td>
                    <td className="td"><div className="font-medium">{c.requirement}</div><div className="text-xs text-slate-500">{c.section}{c.details ? ` · ${c.details}` : ""}</div></td>
                    <td className="td text-xs">{c.applies_to.map((t: string) => L.product_types[t] ?? t).join(", ")}</td>
                    <td className="td text-xs">{c.auto_checks.length || "—"}</td>
                    <td className="td text-xs">{c.source === "custom" ? <span className="rounded bg-blue-50 px-1.5 py-0.5 text-blue-800">Custom</span> : c.edited ? <span className="rounded bg-amber-50 px-1.5 py-0.5 text-amber-800">Built-in, edited</span> : "Built-in"}{!c.active && <div className="text-slate-500">Switched off</div>}</td>
                    <td className="td whitespace-nowrap text-xs">
                      {manage && <div className="flex gap-2">
                        <button className="text-navy hover:underline" onClick={() => setEditing(editing === c.id ? null : c.id)}>{editing === c.id ? "Close" : "Edit"}</button>
                        {c.active
                          ? <button className="text-red-700 hover:underline" disabled={a.busy} onClick={() => confirm(c.source === "custom" ? `Delete ${c.id}? Existing reviews keep their copy.` : `Switch off ${c.id}? New reviews will leave it out.`) && act(() => del(`/orgs/${org!.id}/checkpoints/${c.id}`), c.source === "custom" ? `${c.id} deleted.` : `${c.id} switched off.`)}>{c.source === "custom" ? "Delete" : "Switch off"}</button>
                          : <button className="text-navy hover:underline" disabled={a.busy} onClick={() => act(() => patch(`/orgs/${org!.id}/checkpoints/${c.id}`, { active: true }), `${c.id} switched on.`)}>Switch on</button>}
                        {c.source === "system" && c.edited && <button className="text-slate-600 hover:underline" disabled={a.busy} onClick={() => act(() => post(`/orgs/${org!.id}/checkpoints/${c.id}/restore`), `${c.id} restored to the original wording.`)}>Restore original</button>}
                      </div>}
                    </td>
                  </tr>
                  {editing === c.id && <tr><td colSpan={6} className="bg-mist p-3"><CheckpointForm lib={L} initial={{ ...EMPTY_CP, ...c, code: c.id, framework_label: "" }} existing onDone={() => { setEditing(null); d.reload(); }} /></td></tr>}
                </Fragment>))}
              </tbody>
            </table>
          </div>
        </div>
      ))}
      {!rows.length && <Empty title="No checkpoints match" />}
    </div>
  );
}

function CheckpointForm({ lib, initial, existing, onDone }: { lib: any; initial: typeof EMPTY_CP; existing?: boolean; onDone: () => void }) {
  const { org } = useAuth();
  const [f, setF] = useState<typeof EMPTY_CP>(initial);
  const [newFw, setNewFw] = useState(false);
  const a = useAction();
  const set = (k: keyof typeof EMPTY_CP) => (e: any) => setF({ ...f, [k]: e.target.value });
  const toggle = (k: "applies_to" | "auto_checks", v: string, on: boolean) => setF({ ...f, [k]: on ? [...f[k], v] : f[k].filter((x) => x !== v) });
  return (
    <form className="card space-y-3 text-sm" onSubmit={(e) => { e.preventDefault(); a.run(async () => {
      const { code, framework, framework_label, ...rest } = f;
      const body: any = { ...rest, ...(newFw ? { framework_label } : { framework }) };
      if (existing) await patch(`/orgs/${org!.id}/checkpoints/${code}`, body);
      else await post(`/orgs/${org!.id}/checkpoints`, { ...body, code: code || undefined });
      onDone();
    }); }}>
      <div className="grid gap-3 md:grid-cols-4">
        <Field label="Code" hint={existing ? undefined : "Optional; e.g. LM-04. Left empty: CUS-01, CUS-02…"}><input className="input font-mono" value={f.code} onChange={set("code")} disabled={existing} /></Field>
        <Field label="Framework">
          {newFw ? <input className="input" placeholder="New framework name, e.g. BIS Certification" value={f.framework_label} onChange={set("framework_label")} required />
            : <select className="input" value={f.framework} onChange={(e) => e.target.value === "__new" ? setNewFw(true) : setF({ ...f, framework: e.target.value })} required>
                <option value="">Choose…</option>
                {Object.entries(lib.frameworks).map(([k, v]: any) => <option key={k} value={k}>{v}</option>)}
                <option value="__new">+ New framework…</option>
              </select>}
        </Field>
        <Field label="Law / rules (pillar)"><input className="input" value={f.pillar} onChange={set("pillar")} placeholder="e.g. BIS Act 2016" /></Field>
        <Field label="Section"><input className="input" value={f.section} onChange={set("section")} placeholder="e.g. Packaging & Labelling" /></Field>
      </div>
      <Field label="Requirement (checkpoint)"><input className="input" value={f.requirement} onChange={set("requirement")} required minLength={2} /></Field>
      <div className="grid gap-3 md:grid-cols-2">
        <Field label="Details / what to check"><textarea className="input h-20" value={f.details} onChange={set("details")} /></Field>
        <Field label="Evidence required"><textarea className="input h-20" value={f.evidence_required} onChange={set("evidence_required")} /></Field>
        <Field label="Legal reference"><textarea className="input h-16" value={f.reference_submitted} onChange={set("reference_submitted")} /></Field>
        <Field label="Suggested reference / note (optional)"><textarea className="input h-16" value={f.reference_suggested} onChange={set("reference_suggested")} /></Field>
      </div>
      <fieldset>
        <legend className="label">Applies to product types</legend>
        <div className="flex flex-wrap gap-4">{Object.entries(lib.product_types).map(([k, v]: any) => (
          <label key={k} className="flex items-center gap-1"><input type="checkbox" checked={f.applies_to.includes(k)} onChange={(e) => toggle("applies_to", k, e.target.checked)} />{v}</label>
        ))}</div>
      </fieldset>
      <fieldset>
        <legend className="label">Automatic product-page checks (optional hints)</legend>
        <div className="flex flex-wrap gap-4">{Object.entries(lib.auto_checks).map(([k, v]: any) => (
          <label key={k} className="flex items-center gap-1"><input type="checkbox" checked={f.auto_checks.includes(k)} onChange={(e) => toggle("auto_checks", k, e.target.checked)} />{v}</label>
        ))}</div>
      </fieldset>
      <ErrorBox error={a.error} />
      <div className="flex gap-2">
        <button className="btn" disabled={a.busy || !f.applies_to.length}>{existing ? "Save changes" : "Add checkpoint"}</button>
        <button type="button" className="btn-ghost" onClick={onDone}>Cancel</button>
      </div>
    </form>
  );
}
