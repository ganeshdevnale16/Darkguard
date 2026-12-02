import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { blobUrl, download, get, patch, post, qs } from "../api";
import { useAuth } from "../auth";
import { Badge, Empty, ErrorBox, Field, Loading, Page, Success, Table, fmtDate, short, useAction, useLoad } from "../components/ui";

const STATUSES = ["pending_review", "requires_legal_review", "verified", "assigned", "remediation_in_progress", "pending_validation", "resolved", "reopened", "false_positive", "rejected", "accepted_risk"];
const CATS = ["DRIP_PRICING", "BASKET_SNEAKING", "FALSE_URGENCY", "CONFIRM_SHAMING", "SUBSCRIPTION_TRAP"];

export function Findings() {
  const { org } = useAuth();
  const [sp, setSp] = useSearchParams();
  const [page, setPage] = useState(0);
  const f = Object.fromEntries(sp.entries());
  const list = useLoad(() => get(`/orgs/${org!.id}/findings${qs({ ...f, offset: page * 50, limit: 50 })}`), [org?.id, sp.toString(), page]);
  const set = (k: string, v: string) => { const n = new URLSearchParams(sp); v ? n.set(k, v) : n.delete(k); setSp(n); setPage(0); };
  return (
    <Page title="Findings" subtitle="Potential dark patterns. Each needs human review before it is treated as a verified technical fact.">
      <div className="card grid gap-2 md:grid-cols-5">
        <input className="input" placeholder="Search observation or URL" defaultValue={f.q} onKeyDown={(e) => e.key === "Enter" && set("q", (e.target as HTMLInputElement).value)} />
        <select className="input" value={f.category ?? ""} onChange={(e) => set("category", e.target.value)}><option value="">All categories</option>{CATS.map((c) => <option key={c} value={c}>{c.replace(/_/g, " ").toLowerCase()}</option>)}</select>
        <select className="input" value={f.severity ?? ""} onChange={(e) => set("severity", e.target.value)}><option value="">All severities</option>{["critical", "high", "medium", "low", "informational"].map((s) => <option key={s}>{s}</option>)}</select>
        <select className="input" value={f.status ?? ""} onChange={(e) => set("status", e.target.value)}><option value="">All statuses</option>{STATUSES.map((s) => <option key={s} value={s}>{s.replace(/_/g, " ")}</option>)}</select>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.assigned_to_me === "true"} onChange={(e) => set("assigned_to_me", e.target.checked ? "true" : "")} />Assigned to me</label>
      </div>
      <ErrorBox error={list.error} onRetry={list.reload} />
      {list.loading && !list.data ? <Loading /> : !list.data?.items.length ? <Empty title="No findings match">Run a scan or change the filters.</Empty> : (
        <>
          <Table head={["ID", "Category", "Severity", "Confidence", "Asset", "URL", "Status", "Due", "Found"]}>
            {list.data.items.map((x: any) => (
              <tr key={x.id} className="hover:bg-mist">
                <td className="td"><Link className="font-mono text-navy hover:underline" to={`/findings/${x.id}`}>{short(x.id)}</Link></td>
                <td className="td font-medium">{x.category_name}</td>
                <td className="td"><Badge kind="severity" value={x.severity} /> <span className="text-xs text-slate-400">{x.risk_score}</span></td>
                <td className="td">{Math.round(x.confidence * 100)}%</td>
                <td className="td">{x.asset_name}{x.marketplace && <span className="text-xs text-slate-500"> · {x.marketplace}</span>}</td>
                <td className="td max-w-xs truncate">{x.url}</td>
                <td className="td"><Badge value={x.status} /></td>
                <td className="td">{x.due_date ? x.due_date.slice(0, 10) : "—"}</td>
                <td className="td">{x.created_at.slice(0, 10)}</td>
              </tr>
            ))}
          </Table>
          <div className="flex items-center justify-between text-sm text-slate-500">
            <span>{list.data.total} findings</span>
            <div className="flex gap-2">
              <button className="btn-ghost" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
              <button className="btn-ghost" disabled={(page + 1) * 50 >= list.data.total} onClick={() => setPage(page + 1)}>Next</button>
            </div>
          </div>
        </>
      )}
    </Page>
  );
}

const NEXT: Record<string, string[]> = {
  pending_review: ["verified", "requires_legal_review", "false_positive", "rejected"],
  requires_legal_review: ["verified", "false_positive", "rejected", "accepted_risk"],
  verified: ["accepted_risk", "requires_legal_review"],
  assigned: ["accepted_risk"],
  pending_validation: ["resolved"],
  reopened: ["verified", "false_positive"],
  resolved: ["reopened"], accepted_risk: ["reopened"], false_positive: ["pending_review"], rejected: ["pending_review"],
};

export function FindingDetail() {
  const { id } = useParams();
  const { org, can } = useAuth();
  const d = useLoad(() => get(`/orgs/${org!.id}/findings/${id}`), [org?.id, id]);
  const members = useLoad(() => get(`/orgs/${org!.id}/members`), [org?.id]);
  const a = useAction();
  const [to, setTo] = useState("");
  const [reason, setReason] = useState("");
  const [fact, setFact] = useState("");
  const [legal, setLegal] = useState("");
  const [assignee, setAssignee] = useState("");
  const [comment, setComment] = useState("");
  if (d.loading && !d.data) return <Loading />;
  if (d.error) return <ErrorBox error={d.error} onRetry={d.reload} />;
  const f = d.data;
  const names = Object.fromEntries((members.data ?? []).map((m: any) => [m.user_id, m.full_name || m.email]));
  const act = (fn: () => Promise<unknown>, msg: string) => a.run(async () => { await fn(); d.reload(); }, msg);
  return (
    <Page title={f.category_name} subtitle={<>Finding {short(f.id)} · {f.asset_name} · <span className="break-all">{f.url}</span></>}
      actions={<>
        {can("evidence.access") && <button className="btn-ghost" onClick={() => a.run(() => download(`/orgs/${org!.id}/findings/${f.id}/evidence-export`, `finding-${short(f.id)}-evidence.zip`))}>Export evidence (ZIP)</button>}
      </>}>
      <div className="rounded-md border border-gold/50 bg-amber-50 px-3 py-2 text-sm text-charcoal">{f.disclaimer}</div>
      <ErrorBox error={a.error} />
      <Success message={a.ok} />
      <div className="card flex flex-wrap gap-4 text-sm">
        <div>Severity<br /><Badge kind="severity" value={f.severity} /></div>
        <div>Risk score<br /><b>{f.risk_score}</b>/100</div>
        <div>Detector confidence<br /><b>{Math.round(f.confidence * 100)}%</b></div>
        <div>Status<br /><Badge value={f.status} /></div>
        <div>Assigned<br />{names[f.assigned_to] ?? "—"}</div>
        <div>Due<br />{f.due_date ? f.due_date.slice(0, 10) : "—"}</div>
        <div>Seen in<br />{f.occurrences} scan(s)</div>
        <div>Mapping<br />{f.regulatory_reference.guideline_reference.replace(" (to verify)", "")} {f.regulatory_reference.verified ? "" : <span className="text-amber-700">(reference to verify)</span>}</div>
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Automated observation" tone="border-slate-300">
          <p>{f.observation}</p>
          <p className="mt-2 text-xs text-slate-500">{f.reasoning}</p>
          <p className="mt-2 text-xs text-slate-500">Rules: {f.detection_method.join(", ")}{f.ai_explanation_run_id ? " · wording by AI provider" : ""}</p>
        </Panel>
        <Panel title="Verified technical fact" tone="border-indigo-300">
          {f.verified_fact ? <><p>{f.verified_fact}</p><p className="mt-2 text-xs text-slate-500">By {names[f.verified_by] ?? short(f.verified_by)} · {fmtDate(f.verified_at)}</p></>
            : <p className="text-slate-500">Not yet verified by a reviewer.</p>}
        </Panel>
        <Panel title="Legal assessment" tone="border-purple-300">
          {f.legal_assessment ? <><p>{f.legal_assessment}</p><p className="mt-2 text-xs text-slate-500">By {names[f.legal_assessed_by] ?? short(f.legal_assessed_by)}</p></>
            : <p className="text-slate-500">{f.legal_review_required ? "Requires legal review." : "None recorded."}</p>}
        </Panel>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Potential consumer impact"><p>{f.potential_consumer_impact}</p></Panel>
        <Panel title="Recommended remediation"><p>{f.recommended_remediation}</p><p className="mt-2 text-xs text-slate-500">Limitations: {f.limitations}</p></Panel>
      </div>
      <div className="card">
        <h2 className="mb-2 font-semibold text-navy">Risk explanation</h2>
        <Table head={["Factor", "Value (1–5)", "Weight", "Why"]}>
          {Object.entries(f.risk_breakdown).filter(([k]) => k !== "manual_override").map(([k, v]: any) => (
            <tr key={k}><td className="td">{k.replace(/_/g, " ")}</td><td className="td">{v.value}</td><td className="td">{v.weight}</td><td className="td">{v.explanation}</td></tr>
          ))}
        </Table>
      </div>
      {can("evidence.access") && <EvidenceGallery evidence={f.evidence} />}
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="card space-y-2">
          <h2 className="font-semibold text-navy">Review workflow</h2>
          <Field label="Move to">
            <select className="input" value={to} onChange={(e) => setTo(e.target.value)}><option value="">Choose…</option>{(NEXT[f.status] ?? []).map((s) => <option key={s} value={s}>{s.replace(/_/g, " ")}</option>)}</select>
          </Field>
          {to === "verified" && <Field label="Verified technical fact (required)"><textarea className="input" value={fact} onChange={(e) => setFact(e.target.value)} /></Field>}
          {can("finding.legal_assess") && <Field label="Legal assessment (Legal Reviewer)"><textarea className="input" value={legal} onChange={(e) => setLegal(e.target.value)} /></Field>}
          <Field label="Reason / note"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
          <button className="btn" disabled={!to || a.busy} onClick={() => act(() => post(`/orgs/${org!.id}/findings/${f.id}/transitions`, { to, reason: reason || undefined, verified_fact: fact || undefined, legal_assessment: legal || undefined }), "Status updated.")}>Apply</button>
          {can("finding.verify") && (
            <div className="flex gap-2 border-t pt-2">
              <select className="input" defaultValue="" onChange={(e) => { const sev = e.target.value; const why = sev && prompt("Reason for changing severity?"); if (sev && why) act(() => patch(`/orgs/${org!.id}/findings/${f.id}/severity`, { severity: sev, reason: why }), "Severity changed."); }}>
                <option value="">Override severity…</option>{["critical", "high", "medium", "low", "informational"].map((s) => <option key={s}>{s}</option>)}
              </select>
            </div>
          )}
        </div>
        <div className="card space-y-2">
          <h2 className="font-semibold text-navy">Assignment</h2>
          {can("finding.assign") ? (
            <div className="flex gap-2">
              <select className="input" value={assignee} onChange={(e) => setAssignee(e.target.value)}><option value="">Choose owner…</option>{(members.data ?? []).filter((m: any) => m.status === "active").map((m: any) => <option key={m.user_id} value={m.user_id}>{m.full_name || m.email}</option>)}</select>
              <button className="btn" disabled={!assignee || a.busy} onClick={() => act(() => post(`/orgs/${org!.id}/findings/${f.id}/assignments`, { user_id: assignee }), "Assigned; SLA due date set.")}>Assign</button>
            </div>
          ) : <p className="text-sm text-slate-500">You cannot assign findings.</p>}
          {f.remediation.map((t: any) => (
            <p key={t.id} className="text-sm">Remediation task <Link className="text-navy underline" to="/remediation">{short(t.id)}</Link> · <Badge value={t.status} /> · retest {t.retest_result ?? "not run"}</p>
          ))}
        </div>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="card">
          <h2 className="mb-2 font-semibold text-navy">Comments</h2>
          {f.comments.map((c: any) => <div key={c.id} className="border-b border-slate-100 py-1.5 text-sm"><b>{c.author}</b> <span className="text-xs text-slate-400">{fmtDate(c.at)}</span><p>{c.body}</p></div>)}
          <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); act(() => post(`/orgs/${org!.id}/findings/${f.id}/comments`, { body: comment }), "Comment added.").then(() => setComment("")); }}>
            <input className="input" value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Add a comment" required /><button className="btn">Post</button>
          </form>
        </div>
        <div className="card">
          <h2 className="mb-2 font-semibold text-navy">History</h2>
          {f.history.map((h: any, i: number) => <div key={i} className="border-b border-slate-100 py-1 text-sm">{fmtDate(h.at)} · {h.from ?? "—"} → <b>{h.to}</b> {h.actor_id ? `by ${names[h.actor_id] ?? short(h.actor_id)}` : "(system)"}{h.reason ? ` — ${h.reason}` : ""}</div>)}
        </div>
      </div>
    </Page>
  );
}

function Panel({ title, children, tone = "border-slate-200" }: { title: string; children: React.ReactNode; tone?: string }) {
  return <div className={`card border-t-4 ${tone} text-sm`}><h2 className="mb-2 font-semibold text-navy">{title}</h2>{children}</div>;
}

export function EvidenceGallery({ evidence }: { evidence: any[] }) {
  const { org } = useAuth();
  const [open, setOpen] = useState<Record<string, string>>({});
  const err = useAction();
  return (
    <div className="card">
      <h2 className="mb-2 font-semibold text-navy">Evidence ({evidence.length})</h2>
      <ErrorBox error={err.error} />
      <div className="grid gap-3 md:grid-cols-2">
        {evidence.map((e) => (
          <div key={e.id} className="rounded border border-slate-200 p-2 text-xs">
            <div className="flex justify-between"><b>{e.type.replace(/_/g, " ")}</b><span className="text-slate-400">{fmtDate(e.captured_at)}</span></div>
            <div className="truncate text-slate-500">{e.meta?.step} · {e.url}</div>
            <div className="font-mono text-[10px] text-slate-400">sha256 {e.sha256}</div>
            {open[e.id] ? (e.type.startsWith("screenshot") || e.type === "manual_upload" ? <img className="mt-1 w-full" src={open[e.id]} alt={`Evidence ${e.type}`} /> : <a className="text-navy underline" href={open[e.id]} download>Download</a>)
              : <button className="btn-ghost mt-1" onClick={() => err.run(async () => { const u = await blobUrl(`/orgs/${org!.id}/evidence/${e.id}/content`); setOpen((o) => ({ ...o, [e.id]: u })); })}>{e.type.startsWith("screenshot") ? "View" : "Fetch"} (access is logged)</button>}
          </div>
        ))}
      </div>
    </div>
  );
}
