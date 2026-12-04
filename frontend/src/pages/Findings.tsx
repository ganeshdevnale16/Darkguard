import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { blobUrl, download, get, patch, post, qs } from "../api";
import { useAuth } from "../auth";
import { Badge, Empty, ErrorBox, FINDING_LABEL, Field, Guide, Loading, Page, Steps, Success, Table, fmtDate, short, useAction, useLoad } from "../components/ui";

const CATS = ["DRIP_PRICING", "BASKET_SNEAKING", "FALSE_URGENCY", "CONFIRM_SHAMING", "SUBSCRIPTION_TRAP"];

/** The finding lifecycle in plain words: stage -> technical statuses it covers, and who acts next. */
export const STAGES: { key: string; label: string; statuses: string[]; who: string }[] = [
  { key: "review", label: "To review", statuses: ["pending_review", "detected", "reopened"], who: "Compliance analyst: open it, look at the evidence, then confirm or dismiss it." },
  { key: "legal", label: "With legal team", statuses: ["requires_legal_review"], who: "Legal reviewer: decide whether it is a real issue." },
  { key: "assign", label: "To assign", statuses: ["verified"], who: "Compliance manager: pick who will fix it." },
  { key: "fixing", label: "Being fixed", statuses: ["assigned", "remediation_in_progress"], who: "The assigned owner fixes the site, then clicks “I’ve fixed it” in Fix tracker." },
  { key: "checking", label: "Fix being checked", statuses: ["pending_validation"], who: "Run a re-check; a second person approves to close it." },
  { key: "closed", label: "Closed", statuses: ["resolved"], who: "Nothing to do. It reopens by itself if a later scan sees it again." },
  { key: "dismissed", label: "Dismissed", statuses: ["false_positive", "rejected", "accepted_risk"], who: "Nothing to do. Kept on record with the reason." },
];
export const stageOf = (status: string) => STAGES.find((s) => s.statuses.includes(status)) ?? STAGES[0];

export function Findings() {
  const { org } = useAuth();
  const [sp, setSp] = useSearchParams();
  const [page, setPage] = useState(0);
  const f = Object.fromEntries(sp.entries());
  const list = useLoad(() => get(`/orgs/${org!.id}/findings${qs({ ...f, offset: page * 50, limit: 50 })}`), [org?.id, sp.toString(), page]);
  const set = (k: string, v: string) => { const n = new URLSearchParams(sp); v ? n.set(k, v) : n.delete(k); setSp(n); setPage(0); };
  const counts: Record<string, number> = list.data?.status_counts ?? {};
  const stageCount = (st: { statuses: string[] }) => st.statuses.reduce((n, x) => n + (counts[x] ?? 0), 0);
  const allCount = Object.values(counts).reduce((n, x) => n + x, 0);
  const chip = (active: boolean) => `rounded-full px-3 py-1 text-sm ${active ? "bg-navy text-white" : "bg-white text-charcoal ring-1 ring-slate-200 hover:bg-mist"}`;
  return (
    <Page title="Findings" subtitle="Things the scanner thinks may be dark patterns. A person checks each one before it counts as a real issue.">
      <Guide id="findings" title="How findings work">
        <Steps current={-1} steps={[
          { label: "Review", hint: "Is it real? Look at the screenshot, then confirm or dismiss." },
          { label: "Assign", hint: "Pick the person who will fix it." },
          { label: "Fix", hint: "The owner changes the website and marks it fixed." },
          { label: "Check & close", hint: "A re-scan confirms the fix; a second person approves." },
        ]} />
        <p className="mt-2 text-xs text-slate-600">The tabs below show what is waiting at each step. The <b>Next step</b> column says who needs to act.</p>
      </Guide>
      <div className="flex flex-wrap gap-1">
        <button className={chip(!f.status)} onClick={() => set("status", "")}>All <span className="opacity-70">{allCount}</span></button>
        {STAGES.map((st) => {
          const active = f.status === st.statuses.join(",");
          return <button key={st.key} className={chip(active)} onClick={() => set("status", active ? "" : st.statuses.join(","))}>{st.label} <span className="opacity-70">{stageCount(st)}</span></button>;
        })}
      </div>
      <div className="card grid gap-2 md:grid-cols-4">
        <input className="input" placeholder="Search what was seen, or a URL" defaultValue={f.q} onKeyDown={(e) => e.key === "Enter" && set("q", (e.target as HTMLInputElement).value)} />
        <select className="input" value={f.category ?? ""} onChange={(e) => set("category", e.target.value)}><option value="">All types of pattern</option>{CATS.map((c) => <option key={c} value={c}>{c.replace(/_/g, " ").toLowerCase()}</option>)}</select>
        <select className="input" value={f.severity ?? ""} onChange={(e) => set("severity", e.target.value)}><option value="">Any severity</option>{["critical", "high", "medium", "low", "informational"].map((s) => <option key={s}>{s}</option>)}</select>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.assigned_to_me === "true"} onChange={(e) => set("assigned_to_me", e.target.checked ? "true" : "")} />Only ones assigned to me</label>
      </div>
      <ErrorBox error={list.error} onRetry={list.reload} />
      {list.loading && !list.data ? <Loading /> : !list.data?.items.length ? <Empty title="Nothing here">Run a scan, or pick another tab or filter.</Empty> : (
        <>
          <Table head={["What was found", "Severity", "Where", "Stage", "Next step", "Due"]}>
            {list.data.items.map((x: any) => (
              <tr key={x.id} className="hover:bg-mist">
                <td className="td"><Link className="font-medium text-navy hover:underline" to={`/findings/${x.id}`}>{x.category_name}</Link>
                  <div className="max-w-sm truncate text-xs text-slate-500" title={x.observation}>{x.observation}</div></td>
                <td className="td"><Badge kind="severity" value={x.severity} /><div className="text-xs text-slate-400">scanner {Math.round(x.confidence * 100)}% sure</div></td>
                <td className="td text-xs">{x.asset_name}{x.marketplace && <span className="text-slate-500"> · {x.marketplace}</span>}<div className="max-w-[14rem] truncate text-slate-400" title={x.url}>{x.url}</div></td>
                <td className="td"><Badge kind="finding" value={x.status} /></td>
                <td className="td max-w-xs text-xs text-slate-600">{stageOf(x.status).who}</td>
                <td className="td text-xs">{x.due_date ? x.due_date.slice(0, 10) : "—"}</td>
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

/** Plain-language button text for each move a person can make. */
const ACTION_LABEL: Record<string, string> = {
  verified: "Confirm: it’s a real issue", requires_legal_review: "Send to legal team", false_positive: "Not a real issue",
  rejected: "Dismiss", accepted_risk: "Accept the risk (no fix)", resolved: "Close as fixed", reopened: "Reopen",
  pending_review: "Review it again",
};
const ACTION_HELP: Record<string, string> = {
  verified: "Write one sentence on what you checked and confirmed, e.g. “Platform fee ₹49 appears only on the payment page.”",
  requires_legal_review: "Say what the legal team should decide.",
  false_positive: "Say why it is not a real issue (kept on record).", rejected: "Say why it is dismissed (kept on record).",
  accepted_risk: "Say why the business accepts this risk and who agreed.", resolved: "Optional note.", reopened: "Say why it is reopened.",
  pending_review: "Optional note.",
};
const STEP_INDEX: Record<string, number> = { review: 0, legal: 0, assign: 1, fixing: 2, checking: 3, closed: 4 };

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
  const stage = stageOf(f.status);
  const moves = (NEXT[f.status] ?? []).filter((m) => m !== "assigned");
  return (
    <Page title={f.category_name} subtitle={<>Finding {short(f.id)} · {f.asset_name} · <span className="break-all">{f.url}</span></>}
      actions={<>
        {can("evidence.access") && <button className="btn-ghost" onClick={() => a.run(() => download(`/orgs/${org!.id}/findings/${f.id}/evidence-export`, `finding-${short(f.id)}-evidence.zip`))}>Export evidence (ZIP)</button>}
      </>}>
      <div className="card space-y-3">
        {stage.key === "dismissed"
          ? <p className="text-sm"><Badge kind="finding" value={f.status} /> This finding was dismissed and needs no action. See History for the reason.</p>
          : <Steps current={STEP_INDEX[stage.key] ?? 0} done={stage.key === "closed"} steps={[
              { label: "Review", hint: stage.key === "legal" ? "With legal team" : "Is it real?" },
              { label: "Assign", hint: "Who will fix it" }, { label: "Fix", hint: "Owner changes the site" },
              { label: "Check & close", hint: "Re-scan + second approval" }]} />}
        <div className="rounded-md border border-gold/60 bg-amber-50 p-3">
          <div className="text-xs font-semibold uppercase tracking-wide text-amber-800">What to do now</div>
          <p className="mt-1 text-sm text-charcoal">{stage.who}</p>
          {(moves.length > 0 || ["assign", "fixing", "checking"].includes(stage.key)) && (
            <div className="mt-2 flex flex-wrap gap-2">
              {moves.map((m) => <button key={m} className={m === "verified" || m === "resolved" ? "btn" : "btn-ghost"} onClick={() => { setTo(m); setReason(""); }}>{ACTION_LABEL[m] ?? m}</button>)}
              {stage.key === "assign" && can("finding.assign") && <a className="btn-ghost" href="#assign">Assign someone to fix it ↓</a>}
              {stage.key === "fixing" && <Link className="btn-ghost" to="/remediation">Open Fix tracker</Link>}
              {stage.key === "checking" && <Link className="btn-ghost" to="/remediation">Run the re-check in Fix tracker</Link>}
            </div>
          )}
          {to && (
            <div className="mt-3 space-y-2 rounded border border-slate-200 bg-white p-3">
              <div className="text-sm font-medium">{ACTION_LABEL[to] ?? to}</div>
              {to === "verified"
                ? <Field label="What did you confirm? (required)" hint={ACTION_HELP.verified}><textarea className="input" value={fact} onChange={(e) => setFact(e.target.value)} /></Field>
                : <Field label="Note" hint={ACTION_HELP[to]}><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>}
              {can("finding.legal_assess") && ["verified", "false_positive", "rejected", "accepted_risk"].includes(to) && f.status === "requires_legal_review" &&
                <Field label="Legal opinion (Legal reviewer)"><textarea className="input" value={legal} onChange={(e) => setLegal(e.target.value)} /></Field>}
              <div className="flex gap-2">
                <button className="btn" disabled={a.busy || (to === "verified" && !fact.trim())} onClick={() => act(() => post(`/orgs/${org!.id}/findings/${f.id}/transitions`, { to, reason: reason || undefined, verified_fact: fact || undefined, legal_assessment: legal || undefined }), "Done.").then(() => setTo(""))}>Save</button>
                <button className="btn-ghost" onClick={() => setTo("")}>Cancel</button>
              </div>
            </div>
          )}
        </div>
      </div>
      <div className="rounded-md border border-slate-200 bg-mist px-3 py-2 text-xs text-slate-600">{f.disclaimer}</div>
      <ErrorBox error={a.error} />
      <Success message={a.ok} />
      <div className="card flex flex-wrap gap-4 text-sm">
        <div>Severity<br /><Badge kind="severity" value={f.severity} /></div>
        <div>Risk score<br /><b>{f.risk_score}</b>/100</div>
        <div>How sure the scanner is<br /><b>{Math.round(f.confidence * 100)}%</b></div>
        <div>Stage<br /><Badge kind="finding" value={f.status} /></div>
        <div>Who fixes it<br />{names[f.assigned_to] ?? "—"}</div>
        <div>Due<br />{f.due_date ? f.due_date.slice(0, 10) : "—"}</div>
        <div>Seen in<br />{f.occurrences} scan(s)</div>
        <div>Mapping<br />{f.regulatory_reference.guideline_reference.replace(" (to verify)", "")} {f.regulatory_reference.verified ? "" : <span className="text-amber-700">(reference to verify)</span>}</div>
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="What the scanner saw (not yet checked by a person)" tone="border-slate-300">
          <p>{f.observation}</p>
          <p className="mt-2 text-xs text-slate-500">{f.reasoning}</p>
          <p className="mt-2 text-xs text-slate-500">Rules: {f.detection_method.join(", ")}{f.ai_explanation_run_id ? " · wording by AI provider" : ""}</p>
        </Panel>
        <Panel title="What a reviewer confirmed" tone="border-indigo-300">
          {f.verified_fact ? <><p>{f.verified_fact}</p><p className="mt-2 text-xs text-slate-500">By {names[f.verified_by] ?? short(f.verified_by)} · {fmtDate(f.verified_at)}</p></>
            : <p className="text-slate-500">Nobody has confirmed it yet.</p>}
        </Panel>
        <Panel title="Legal opinion" tone="border-purple-300">
          {f.legal_assessment ? <><p>{f.legal_assessment}</p><p className="mt-2 text-xs text-slate-500">By {names[f.legal_assessed_by] ?? short(f.legal_assessed_by)}</p></>
            : <p className="text-slate-500">{f.legal_review_required ? "Requires legal review." : "None recorded."}</p>}
        </Panel>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Why it can hurt customers"><p>{f.potential_consumer_impact}</p></Panel>
        <Panel title="How to fix it"><p>{f.recommended_remediation}</p><p className="mt-2 text-xs text-slate-500">Limitations: {f.limitations}</p></Panel>
      </div>
      <details className="card">
        <summary className="cursor-pointer font-semibold text-navy">Why this severity? (risk score {f.risk_score}/100)</summary>
        <div className="mt-2"><Table head={["Factor", "Value (1–5)", "Weight", "Why"]}>
          {Object.entries(f.risk_breakdown).filter(([k]) => k !== "manual_override").map(([k, v]: any) => (
            <tr key={k}><td className="td">{k.replace(/_/g, " ")}</td><td className="td">{v.value}</td><td className="td">{v.weight}</td><td className="td">{v.explanation}</td></tr>
          ))}
        </Table></div>
      </details>
      {can("evidence.access") && <EvidenceGallery evidence={f.evidence} />}
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="card space-y-2">
          <h2 className="font-semibold text-navy">Change severity</h2>
          {can("finding.verify") ? (
            <select className="input" defaultValue="" onChange={(e) => { const sev = e.target.value; const why = sev && prompt("Why are you changing the severity?"); if (sev && why) act(() => patch(`/orgs/${org!.id}/findings/${f.id}/severity`, { severity: sev, reason: why }), "Severity changed."); }}>
              <option value="">Set a different severity…</option>{["critical", "high", "medium", "low", "informational"].map((s) => <option key={s}>{s}</option>)}
            </select>
          ) : <p className="text-sm text-slate-500">Only reviewers can change severity.</p>}
          <p className="text-xs text-slate-500">Use this if the automatic severity is too high or too low. The reason is kept in History.</p>
        </div>
        <div className="card space-y-2" id="assign">
          <h2 className="font-semibold text-navy">Who fixes it</h2>
          {f.status !== "verified" && f.status !== "reopened" && can("finding.assign") && <p className="text-xs text-slate-500">You can assign once the finding is confirmed.</p>}
          {can("finding.assign") ? (
            <div className="flex gap-2">
              <select className="input" value={assignee} onChange={(e) => setAssignee(e.target.value)}><option value="">Choose owner…</option>{(members.data ?? []).filter((m: any) => m.status === "active").map((m: any) => <option key={m.user_id} value={m.user_id}>{m.full_name || m.email}</option>)}</select>
              <button className="btn" disabled={!assignee || a.busy} onClick={() => act(() => post(`/orgs/${org!.id}/findings/${f.id}/assignments`, { user_id: assignee }), "Assigned; SLA due date set.")}>Assign</button>
            </div>
          ) : <p className="text-sm text-slate-500">You cannot assign findings.</p>}
          {f.remediation.map((t: any) => (
            <p key={t.id} className="text-sm">Fix task <Link className="text-navy underline" to="/remediation">{short(t.id)}</Link> · <Badge kind="task" value={t.status} /> · re-check {t.retest_result ?? "not run yet"}</p>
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
          {f.history.map((h: any, i: number) => <div key={i} className="border-b border-slate-100 py-1 text-sm">{fmtDate(h.at)} · {h.from ? FINDING_LABEL[h.from] ?? h.from : "—"} → <b>{FINDING_LABEL[h.to] ?? h.to}</b> {h.actor_id ? `by ${names[h.actor_id] ?? short(h.actor_id)}` : "(system)"}{h.reason ? ` — ${h.reason}` : ""}</div>)}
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
