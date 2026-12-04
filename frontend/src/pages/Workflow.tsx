import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { blobUrl, download, get, patch, post, qs, upload } from "../api";
import { useAuth } from "../auth";
import { Badge, Empty, ErrorBox, Field, Guide, Loading, Page, Steps, Success, Table, fmtDate, short, useAction, useLoad } from "../components/ui";

/** Task status -> which column it sits in, and what happens next (plain words). */
const FIX_COLUMNS: { key: string; title: string; statuses: string[]; next: string }[] = [
  { key: "todo", title: "To fix", statuses: ["open", "rejected", "in_progress"], next: "Owner: change the website as described, then click “I’ve fixed it”." },
  { key: "check", title: "Waiting for check", statuses: ["submitted"], next: "Run the re-check. If it passes, a second person (not the owner) approves." },
  { key: "done", title: "Done", statuses: ["approved"], next: "Closed. The finding reopens by itself if a later scan sees the problem again." },
];

export function Remediation() {
  const { org, user, can } = useAuth();
  const [mine, setMine] = useState(false);
  const list = useLoad(() => get(`/orgs/${org!.id}/remediation-tasks${mine ? "?mine=true" : ""}`), [org?.id, mine]);
  const a = useAction();
  const act = (fn: () => Promise<unknown>, msg: string) => a.run(async () => { await fn(); list.reload(); }, msg);
  const tasks: any[] = list.data ?? [];
  return (
    <Page title="Fix tracker" subtitle="Every confirmed finding that someone has to fix, from “to fix” to “done”."
      actions={<>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} />Only my tasks</label>
        <button className="btn-ghost" onClick={list.reload}>Refresh</button>
      </>}>
      <Guide id="fix-tracker" title="How fixing works">
        <Steps current={-1} steps={[
          { label: "Fix", hint: "The owner changes the website and clicks “I’ve fixed it”." },
          { label: "Re-check", hint: "DarkGuard scans the same page again." },
          { label: "Approve", hint: "A different person approves (two-person rule). The finding closes." },
        ]} />
        <p className="mt-2 text-xs text-slate-600">If the re-check still finds the problem, or the approver is not satisfied, the task goes back to “To fix” with a comment.</p>
      </Guide>
      <ErrorBox error={a.error || list.error} />
      <Success message={a.ok} />
      {list.loading && !list.data ? <Loading /> : !tasks.length ? <Empty title="Nothing to fix yet">A task appears here when a confirmed finding is assigned to someone on the Findings page.</Empty> : (
        <div className="grid gap-4 lg:grid-cols-3">
          {FIX_COLUMNS.map((col) => {
            const items = tasks.filter((t) => col.statuses.includes(t.status));
            return (
              <section key={col.key} className="space-y-2 rounded-lg bg-mist p-2">
                <h2 className="px-1 text-sm font-semibold text-navy">{col.title} <span className="font-normal text-slate-500">({items.length})</span></h2>
                <p className="px-1 text-xs text-slate-500">{col.next}</p>
                {!items.length && <p className="rounded border border-dashed border-slate-300 p-3 text-center text-xs text-slate-400">Nothing here</p>}
                {items.map((t) => {
                  const overdue = t.due_date && new Date(t.due_date) < new Date() && t.status !== "approved";
                  const canApprove = t.status === "submitted" && can("remediation.approve") && t.submitted_by !== user?.id && t.owner_id !== user?.id;
                  return (
                    <div key={t.id} className="card space-y-2 text-sm">
                      <div className="flex items-start justify-between gap-2">
                        <Link className="font-medium text-navy hover:underline" to={`/findings/${t.finding_id}`}>{t.category_name}</Link>
                        <Badge kind="severity" value={t.severity} />
                      </div>
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        <Badge kind="task" value={t.status} />
                        <span className={overdue ? "font-semibold text-red-700" : "text-slate-500"}>Due {t.due_date?.slice(0, 10) ?? "—"}{overdue && " · overdue"}</span>
                        {t.owner_name && <span className="text-slate-500">· {t.owner_name}</span>}
                      </div>
                      <p className="text-xs"><b>What to change:</b> {t.recommended_fix}</p>
                      {t.notes && <p className="text-xs text-slate-600"><b>Owner’s notes:</b> {t.notes}</p>}
                      {t.status === "rejected" && t.decision_comment && <p className="rounded bg-red-50 p-1.5 text-xs text-red-800"><b>Sent back:</b> {t.decision_comment}</p>}
                      {t.retest_result && <p className="text-xs">Re-check: {t.retest_result === "passed" ? <span className="font-medium text-green-700">passed, problem no longer seen</span> : <span className="font-medium text-red-700">failed, problem still there</span>}</p>}
                      <div className="flex flex-wrap gap-1 border-t pt-2">
                        {can("remediation.update") && ["open", "rejected"].includes(t.status) && <button className="btn-ghost" onClick={() => act(() => patch(`/orgs/${org!.id}/remediation-tasks/${t.id}`, { status: "in_progress" }), "Marked as being worked on.")}>Start working</button>}
                        {can("remediation.update") && ["open", "in_progress", "rejected"].includes(t.status) && <>
                          <button className="btn-ghost" onClick={() => { const n = prompt("What did you change? (visible to the approver)"); if (n) act(() => patch(`/orgs/${org!.id}/remediation-tasks/${t.id}`, { notes: n }), "Notes saved."); }}>Add notes</button>
                          <button className="btn" onClick={() => act(() => post(`/orgs/${org!.id}/remediation-tasks/${t.id}/submit`), "Sent for checking.")}>I’ve fixed it</button>
                        </>}
                        {t.status === "submitted" && can("scan.start") && <button className={t.retest_result ? "btn-ghost" : "btn"} disabled={a.busy} onClick={() => act(() => post(`/orgs/${org!.id}/remediation-tasks/${t.id}/retest`), "Re-check started. Press Refresh in a moment to see the result.")}>{t.retest_result ? "Re-check again" : "Run re-check"}</button>}
                        {canApprove && <>
                          <button className="btn" disabled={t.retest_result !== "passed"} title={t.retest_result !== "passed" ? "Run a re-check that passes first" : ""} onClick={() => act(() => post(`/orgs/${org!.id}/remediation-tasks/${t.id}/decision`, { decision: "approve" }), "Approved. The finding is closed.")}>Approve & close</button>
                          <button className="btn-danger" onClick={() => { const c = prompt("Why does the fix need more work?"); if (c) act(() => post(`/orgs/${org!.id}/remediation-tasks/${t.id}/decision`, { decision: "reject", comment: c }), "Sent back to the owner."); }}>Send back</button>
                        </>}
                        {t.status === "submitted" && !canApprove && can("remediation.approve") && <span className="text-xs text-slate-500">Someone other than the owner must approve.</span>}
                      </div>
                    </div>
                  );
                })}
              </section>
            );
          })}
        </div>
      )}
    </Page>
  );
}

const REPORT_TYPES: Record<string, string> = { executive_summary: "Executive Summary", assessment: "Dark Pattern Assessment", open_findings: "Open Findings", remediation: "Remediation", audit_trail: "Audit Trail" };

export function Reports() {
  const { org } = useAuth();
  const list = useLoad(() => get(`/orgs/${org!.id}/reports`), [org?.id]);
  const assets = useLoad(() => get(`/orgs/${org!.id}/assets`), [org?.id]);
  const [f, setF] = useState({ report_type: "assessment", file_format: "pdf", asset_ids: [] as string[], date_from: "", date_to: "" });
  const a = useAction();
  return (
    <Page title="Reports" subtitle="Reports separate automated observations from human-verified facts and state the rule-pack version and limitations.">
      <form className="card grid gap-3 md:grid-cols-5" onSubmit={(e) => { e.preventDefault(); a.run(async () => {
        const body: any = { ...f }; if (!body.date_from) delete body.date_from; if (!body.date_to) delete body.date_to;
        await post(`/orgs/${org!.id}/reports`, body); list.reload(); }, "Report generated."); }}>
        <Field label="Type"><select className="input" value={f.report_type} onChange={(e) => setF({ ...f, report_type: e.target.value })}>{Object.entries(REPORT_TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
        <Field label="Format"><select className="input" value={f.file_format} onChange={(e) => setF({ ...f, file_format: e.target.value })}><option value="pdf">PDF</option><option value="xlsx">Excel</option></select></Field>
        <Field label="Assets"><select className="input" multiple value={f.asset_ids} onChange={(e) => setF({ ...f, asset_ids: [...e.target.selectedOptions].map((o) => o.value) })}>{(assets.data ?? []).map((x: any) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></Field>
        <Field label="From"><input className="input" type="date" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} /></Field>
        <Field label="To"><input className="input" type="date" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} /></Field>
        <div className="md:col-span-5"><button className="btn" disabled={a.busy}>{a.busy ? "Generating…" : "Generate report"}</button></div>
      </form>
      <ErrorBox error={a.error || list.error} />
      <Success message={a.ok} />
      {list.loading ? <Loading /> : !list.data?.length ? <Empty title="No reports yet" /> : (
        <Table head={["Title", "Format", "Generated", ""]}>
          {list.data.map((r: any) => (
            <tr key={r.id}><td className="td">{r.title}</td><td className="td uppercase">{r.file_format}</td><td className="td">{fmtDate(r.created_at)}</td>
              <td className="td"><button className="btn-ghost" onClick={() => a.run(() => download(`/orgs/${org!.id}/reports/${r.id}/download`, `darkguard-${r.report_type}.${r.file_format}`))}>Download</button></td></tr>
          ))}
        </Table>
      )}
    </Page>
  );
}

const EV_TYPE_LABEL: Record<string, string> = {
  screenshot_full: "Screenshot", screenshot_element: "Element screenshot", dom_snapshot: "Page HTML (DOM)",
  extracted_text: "Extracted text / data", manual_upload: "Uploaded file", checklist_evidence: "Checklist evidence",
  network_meta: "Network metadata", report_file: "Report",
};
const EV_SOURCE_LABEL: Record<string, string> = { scanner: "Browser scan", marketplace_api: "Marketplace account", manual_upload: "Manual upload", report: "Report" };
const kb = (n: number) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

export function Evidence() {
  const { org } = useAuth();
  const findings = useLoad(() => get(`/orgs/${org!.id}/findings?limit=200`), [org?.id]);
  const [file, setFile] = useState<File | null>(null);
  const [fid, setFid] = useState("");
  const [desc, setDesc] = useState("");
  const [url, setUrl] = useState("");
  const [showUpload, setShowUpload] = useState(false);
  const [f, setF] = useState({ evidence_type: "", source: "", linked: "", q: "" });
  const [term, setTerm] = useState("");
  const [page, setPage] = useState(0);
  const [preview, setPreview] = useState<{ id: string; url: string; type: string } | null>(null);
  useEffect(() => { const t = setTimeout(() => { setTerm(f.q.trim()); setPage(0); }, 300); return () => clearTimeout(t); }, [f.q]);
  const limit = 25;
  const list = useLoad(() => get(`/orgs/${org!.id}/evidence${qs({ evidence_type: f.evidence_type || undefined, source: f.source || undefined, linked: f.linked || undefined, q: term || undefined, offset: page * limit, limit })}`),
    [org?.id, f.evidence_type, f.source, f.linked, term, page]);
  const a = useAction();
  const setFilter = (k: string) => (e: any) => { setF({ ...f, [k]: e.target.value }); setPage(0); };
  const open = (ev: any) => a.run(async () => {
    const u = await blobUrl(`/orgs/${org!.id}/evidence/${ev.id}/content`);
    if (ev.content_type.startsWith("image/")) setPreview({ id: ev.id, url: u, type: ev.content_type });
    else window.open(u, "_blank", "noopener");
  });
  const d = list.data;
  return (
    <Page title="Evidence" subtitle="Every screenshot, page capture, listing capture and upload, hashed (SHA-256) at capture. Opening a file verifies its hash and is logged."
      actions={<button className="btn-ghost" onClick={() => setShowUpload(!showUpload)}>{showUpload ? "Close upload" : "Upload evidence"}</button>}>
      {showUpload && (
        <form className="card grid gap-3 md:grid-cols-2" onSubmit={(e) => { e.preventDefault(); if (!file) return; const fd = new FormData(); fd.append("file", file); if (fid) fd.append("finding_id", fid); fd.append("description", desc); if (url) fd.append("url", url);
          a.run(async () => { await upload(`/orgs/${org!.id}/evidence`, fd); list.reload(); }, "Evidence uploaded and hashed."); }}>
          <h2 className="font-semibold text-navy md:col-span-2">Upload manual evidence</h2>
          <p className="text-xs text-slate-500 md:col-span-2">For pages that cannot be scanned automatically (e.g. marketplace pages without an API). PDF, PNG or JPEG, up to 15 MB.</p>
          <Field label="File"><input type="file" accept="application/pdf,image/png,image/jpeg" onChange={(e) => setFile(e.target.files?.[0] ?? null)} required /></Field>
          <Field label="Attach to finding (optional)"><select className="input" value={fid} onChange={(e) => setFid(e.target.value)}><option value="">None</option>{(findings.data?.items ?? []).map((x: any) => <option key={x.id} value={x.id}>{short(x.id)} · {x.category_name}</option>)}</select></Field>
          <Field label="Source URL"><input className="input" value={url} onChange={(e) => setUrl(e.target.value)} /></Field>
          <Field label="Description"><input className="input" value={desc} onChange={(e) => setDesc(e.target.value)} /></Field>
          <div><button className="btn" disabled={a.busy}>Upload</button></div>
        </form>
      )}
      <ErrorBox error={a.error} />
      <Success message={a.ok} />
      <div className="card grid gap-3 md:grid-cols-4">
        <Field label="Type"><select className="input" value={f.evidence_type} onChange={setFilter("evidence_type")}><option value="">All types</option>
          {Object.entries(d?.types ?? {}).map(([k, n]: any) => <option key={k} value={k}>{EV_TYPE_LABEL[k] ?? k} ({n})</option>)}</select></Field>
        <Field label="Source"><select className="input" value={f.source} onChange={setFilter("source")}><option value="">All sources</option>
          {Object.entries(d?.sources ?? {}).map(([k, n]: any) => <option key={k} value={k}>{EV_SOURCE_LABEL[k] ?? k} ({n})</option>)}</select></Field>
        <Field label="Linked to a finding"><select className="input" value={f.linked} onChange={setFilter("linked")}><option value="">Any</option><option value="yes">Yes</option><option value="no">No</option></select></Field>
        <Field label="Search"><input className="input" placeholder="URL, SKU, step, file name or SHA-256" value={f.q} onChange={setFilter("q")} /></Field>
      </div>
      <ErrorBox error={list.error} onRetry={list.reload} />
      {list.loading && !d ? <Loading /> : !d?.items.length ? <Empty title="No evidence matches">Run a scan, sync a marketplace account or upload a file.</Empty> : (
        <>
          <Table head={["Captured", "Type", "Source", "Page / item", "Findings", "SHA-256", ""]}>
            {d.items.map((ev: any) => (
              <tr key={ev.id} className="hover:bg-mist">
                <td className="td whitespace-nowrap text-xs">{fmtDate(ev.captured_at)}</td>
                <td className="td text-xs">{EV_TYPE_LABEL[ev.evidence_type] ?? ev.evidence_type}{ev.demo && <span className="ml-1 rounded bg-amber-50 px-1 text-amber-800">demo</span>}{ev.masked && <div className="text-slate-400">PII masked</div>}</td>
                <td className="td text-xs">{EV_SOURCE_LABEL[ev.source] ?? ev.source}</td>
                <td className="td max-w-xs text-xs"><div className="truncate">{ev.label ?? "—"}</div><div className="truncate text-slate-400">{ev.url}</div></td>
                <td className="td text-xs">{ev.findings.length ? ev.findings.map((x: any) => <Link key={x.id} className="block text-navy hover:underline" to={`/findings/${x.id}`}>{x.category_name} · {x.severity}</Link>) : <span className="text-slate-400">—</span>}</td>
                <td className="td font-mono text-[11px] text-slate-500" title={ev.sha256}>{ev.sha256.slice(0, 12)}…<div className="font-sans">{kb(ev.size_bytes)}</div></td>
                <td className="td whitespace-nowrap text-xs">{ev.deleted ? <span className="text-slate-400">Deleted (retention)</span>
                  : <button className="text-navy hover:underline" disabled={a.busy} onClick={() => open(ev)}>{ev.content_type.startsWith("image/") ? "View" : ev.content_type === "text/html" ? "Download" : "Open"}</button>}</td>
              </tr>
            ))}
          </Table>
          <div className="flex items-center gap-3 text-sm">
            <span className="text-slate-500">{page * limit + 1}–{page * limit + d.items.length} of {d.total}</span>
            <button className="btn-ghost" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
            <button className="btn-ghost" disabled={(page + 1) * limit >= d.total} onClick={() => setPage(page + 1)}>Next</button>
          </div>
        </>
      )}
      {preview && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-6" onClick={() => setPreview(null)}>
          <div className="max-h-full max-w-5xl overflow-auto rounded-lg bg-white p-3" onClick={(e) => e.stopPropagation()}>
            <div className="mb-2 flex items-center justify-between text-xs text-slate-500"><span>Hash verified on open · access logged</span><button className="btn-ghost" onClick={() => setPreview(null)}>Close</button></div>
            <img src={preview.url} alt="Evidence" className="max-w-full" />
          </div>
        </div>
      )}
    </Page>
  );
}
