import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { get, qs } from "../api";
import { useAuth } from "../auth";
import { Empty, ErrorBox, Kpi, Loading, Page, useLoad } from "../components/ui";

export default function Overview() {
  const { org } = useAuth();
  const [range, setRange] = useState("90");
  const [severity, setSeverity] = useState("");
  const from = new Date(Date.now() - Number(range) * 86400000).toISOString();
  const d = useLoad(() => get(`/orgs/${org!.id}/dashboard${qs({ date_from: from, severity })}`), [org?.id, range, severity]);

  const k = d.data?.kpis;
  return (
    <Page title="Overview" subtitle="Live figures from your scans and findings. Findings are potential issues pending human review, not legal determinations."
      actions={<>
        <select className="input w-36" value={range} onChange={(e) => setRange(e.target.value)} aria-label="Date range">
          <option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="90">Last 90 days</option><option value="365">Last 12 months</option>
        </select>
        <select className="input w-36" value={severity} onChange={(e) => setSeverity(e.target.value)} aria-label="Severity">
          <option value="">All severities</option>{["critical", "high", "medium", "low"].map((s) => <option key={s}>{s}</option>)}
        </select>
      </>}>
      <ErrorBox error={d.error} onRetry={d.reload} />
      {d.loading && !d.data ? <Loading /> : k && (
        <>
          {k.assets === 0 && <Empty title="No digital assets yet">Add a website under Digital Assets, verify ownership, then run your first scan.</Empty>}
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-6">
            <Kpi label="Monitored assets" value={k.assets} to="/assets" />
            <Kpi label="Marketplaces" value={k.marketplaces} to="/marketplaces" />
            <Kpi label="Scans (completed)" value={`${k.scans} (${k.scans_completed})`} to="/scans" />
            <Kpi label="Scan success rate" value={k.scan_success_rate != null ? `${k.scan_success_rate}%` : "—"} to="/scans?state=failed" />
            <Kpi label="Active findings" value={k.active_findings} to="/findings" />
            <Kpi label="High / critical open" value={k.high_risk} tone="text-red-700" to="/findings?severity=critical,high" />
            <Kpi label="Medium open" value={k.medium_risk} tone="text-amber-700" to="/findings?severity=medium" />
            <Kpi label="Low open" value={k.low_risk} to="/findings?severity=low,informational" />
            <Kpi label="Human-verified" value={k.verified} to="/findings?status=verified" />
            <Kpi label="False positives" value={k.false_positives} to="/findings?status=false_positive" />
            <Kpi label="Resolved" value={k.resolved} tone="text-green-700" to="/findings?status=resolved" />
            <Kpi label="Overdue remediation" value={k.overdue_remediation} tone="text-red-700" to="/remediation" />
            <Kpi label="Avg. fix turnaround" value={k.remediation_turnaround_days != null ? `${k.remediation_turnaround_days} d` : "—"} />
            <Kpi label="Posture (share not open high-risk)" value={k.posture_score != null ? `${k.posture_score}%` : "—"} />
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="card">
              <h2 className="mb-2 text-sm font-semibold text-navy">Findings by category</h2>
              {d.data.by_category.length ? (
                <ResponsiveContainer width="100%" height={240}>
                  <BarChart data={d.data.by_category} layout="vertical" margin={{ left: 40 }}>
                    <CartesianGrid strokeDasharray="3 3" horizontal={false} />
                    <XAxis type="number" allowDecimals={false} />
                    <YAxis type="category" dataKey="label" width={140} tick={{ fontSize: 12 }} />
                    <Tooltip />
                    <Bar isAnimationActive={false} dataKey="count" fill="#14243A" radius={[0, 4, 4, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              ) : <p className="py-8 text-center text-sm text-slate-500">No findings in this period.</p>}
            </div>
            <div className="card">
              <h2 className="mb-2 text-sm font-semibold text-navy">Weekly findings and average risk</h2>
              {d.data.trend.length ? (
                <ResponsiveContainer width="100%" height={240}>
                  <LineChart data={d.data.trend.map((t: any) => ({ ...t, week: t.week.slice(0, 10) }))}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="week" tick={{ fontSize: 11 }} />
                    <YAxis yAxisId="l" allowDecimals={false} />
                    <YAxis yAxisId="r" orientation="right" domain={[0, 100]} />
                    <Tooltip />
                    <Line isAnimationActive={false} yAxisId="l" dataKey="findings" stroke="#14243A" strokeWidth={2} />
                    <Line isAnimationActive={false} yAxisId="r" dataKey="avg_risk" stroke="#C6A45C" strokeWidth={2} />
                  </LineChart>
                </ResponsiveContainer>
              ) : <p className="py-8 text-center text-sm text-slate-500">Not enough data yet.</p>}
            </div>
            <Breakdown title="By asset" rows={d.data.by_asset} />
            <Breakdown title="By marketplace" rows={d.data.by_marketplace} />
          </div>
        </>
      )}
    </Page>
  );
}

function Breakdown({ title, rows }: { title: string; rows: { label: string; count: number }[] }) {
  return (
    <div className="card">
      <h2 className="mb-2 text-sm font-semibold text-navy">{title}</h2>
      {rows.length ? rows.map((r) => (
        <div key={r.label} className="flex justify-between border-b border-slate-100 py-1.5 text-sm"><span>{r.label}</span><span className="font-medium">{r.count}</span></div>
      )) : <p className="text-sm text-slate-500">Nothing to show.</p>}
    </div>
  );
}
