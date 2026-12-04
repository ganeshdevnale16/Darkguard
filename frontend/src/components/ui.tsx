import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ApiError } from "../api";

export const SEVERITY_STYLE: Record<string, string> = {
  critical: "bg-red-900 text-white",
  high: "bg-red-100 text-red-800",
  medium: "bg-amber-100 text-amber-800",
  low: "bg-sky-100 text-sky-800",
  informational: "bg-slate-100 text-slate-700",
};
const STATUS_STYLE: Record<string, string> = {
  resolved: "bg-green-100 text-green-800",
  verified: "bg-indigo-100 text-indigo-800",
  false_positive: "bg-slate-100 text-slate-600",
  rejected: "bg-slate-100 text-slate-600",
  requires_legal_review: "bg-purple-100 text-purple-800",
  reopened: "bg-red-100 text-red-800",
  completed: "bg-green-100 text-green-800",
  failed: "bg-red-100 text-red-800",
  needs_manual_intervention: "bg-amber-100 text-amber-800",
  running: "bg-sky-100 text-sky-800",
  queued: "bg-slate-100 text-slate-700",
  verified_asset: "bg-green-100 text-green-800",
  pending: "bg-amber-100 text-amber-800",
  ok: "bg-green-100 text-green-800",
  error: "bg-red-100 text-red-800",
};

/** Plain-language names for finding statuses (the API keeps the technical codes). */
export const FINDING_LABEL: Record<string, string> = {
  detected: "New", pending_review: "To review", requires_legal_review: "With legal team", verified: "Confirmed",
  assigned: "Assigned to fix", remediation_in_progress: "Being fixed", pending_validation: "Fixed, being checked",
  resolved: "Closed (fixed)", reopened: "Came back", false_positive: "Not a real issue", rejected: "Dismissed",
  accepted_risk: "Risk accepted",
};
/** Plain-language names for fix (remediation) task statuses. */
export const TASK_LABEL: Record<string, string> = {
  open: "Not started", in_progress: "Working on it", submitted: "Waiting for check", approved: "Approved, closed",
  rejected: "Sent back",
};
const TASK_STYLE: Record<string, string> = {
  open: "bg-slate-100 text-slate-700", in_progress: "bg-sky-100 text-sky-800", submitted: "bg-amber-100 text-amber-800",
  approved: "bg-green-100 text-green-800", rejected: "bg-red-100 text-red-800",
};
const FINDING_STYLE: Record<string, string> = {
  pending_review: "bg-amber-100 text-amber-800", assigned: "bg-sky-100 text-sky-800",
  remediation_in_progress: "bg-sky-100 text-sky-800", pending_validation: "bg-teal-100 text-teal-800",
  accepted_risk: "bg-slate-200 text-slate-700",
};

export function Badge({ value, kind = "status" }: { value?: string | null; kind?: "status" | "severity" | "finding" | "task" }) {
  if (!value) return <span className="text-slate-400">—</span>;
  const style = kind === "severity" ? SEVERITY_STYLE[value] : kind === "task" ? TASK_STYLE[value]
    : kind === "finding" ? FINDING_STYLE[value] ?? STATUS_STYLE[value] : STATUS_STYLE[value];
  const label = kind === "finding" ? FINDING_LABEL[value] : kind === "task" ? TASK_LABEL[value] : undefined;
  return (
    <span className={`inline-block whitespace-nowrap rounded px-1.5 py-0.5 text-xs font-medium ${style ?? "bg-slate-100 text-slate-700"}`}>
      {label ?? value.replace(/_/g, " ")}
    </span>
  );
}

/** Horizontal step tracker: where an item is in its process. `current` = index of the active step. */
export function Steps({ steps, current, done = false }: { steps: { label: string; hint?: string }[]; current: number; done?: boolean }) {
  return (
    <ol className="flex flex-wrap items-start gap-y-2">
      {steps.map((s, i) => {
        const state = done || i < current ? "done" : i === current ? "now" : "next";
        return (
          <li key={s.label} className="flex min-w-[8rem] flex-1 items-start gap-2">
            <span className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${state === "done" ? "bg-green-600 text-white" : state === "now" ? "bg-navy text-white ring-4 ring-gold/40" : "bg-slate-200 text-slate-500"}`}>
              {state === "done" ? "✓" : i + 1}
            </span>
            <span className="pr-2">
              <span className={`block text-sm ${state === "now" ? "font-semibold text-navy" : state === "done" ? "text-charcoal" : "text-slate-500"}`}>{s.label}</span>
              {s.hint && <span className="block text-xs text-slate-500">{s.hint}</span>}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

/** "How this page works" box. Collapsed once the user hides it (remembered in this browser). */
export function Guide({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  const key = `dg-guide-hidden:${id}`;
  const [hidden, setHidden] = useState(() => { try { return localStorage.getItem(key) === "1"; } catch { return false; } });
  const toggle = (v: boolean) => { setHidden(v); try { localStorage.setItem(key, v ? "1" : "0"); } catch { /* storage unavailable */ } };
  if (hidden) return <button className="text-xs text-navy underline" onClick={() => toggle(false)}>How does this page work?</button>;
  return (
    <div className="rounded-lg border border-sky-200 bg-sky-50 p-3 text-sm text-charcoal">
      <div className="mb-2 flex items-center justify-between"><b className="text-navy">{title}</b><button className="text-xs text-slate-500 hover:underline" onClick={() => toggle(true)}>Hide</button></div>
      {children}
    </div>
  );
}

export function Page({ title, actions, children, subtitle }: { title: string; actions?: ReactNode; children: ReactNode; subtitle?: ReactNode }) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h1 className="h1">{title}</h1>
          {subtitle && <p className="mt-0.5 text-sm text-slate-500">{subtitle}</p>}
        </div>
        <div className="flex flex-wrap gap-2">{actions}</div>
      </div>
      {children}
    </div>
  );
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  if (!error) return null;
  const msg = error instanceof ApiError || error instanceof Error ? error.message : String(error);
  return (
    <div role="alert" className="flex items-center justify-between gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
      <span>{msg}</span>
      {onRetry && <button className="btn-ghost" onClick={onRetry}>Retry</button>}
    </div>
  );
}

export function Success({ message }: { message: string | null }) {
  if (!message) return null;
  return <div role="status" className="rounded-md border border-green-200 bg-green-50 px-3 py-2 text-sm text-green-800">{message}</div>;
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return <div className="animate-pulse py-6 text-center text-sm text-slate-500">{label}</div>;
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="card py-10 text-center">
      <p className="font-medium text-charcoal">{title}</p>
      {children && <div className="mt-2 text-sm text-slate-500">{children}</div>}
    </div>
  );
}

/** Loads data with loading / error / reload handling. */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const load = useCallback(fn, deps);
  const reload = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await load());
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  }, [load]);
  useEffect(() => {
    reload();
  }, [reload]);
  return { data, error, loading, reload, setData };
}

/** Wraps an async action with busy / error / success state. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [ok, setOk] = useState<string | null>(null);
  const run = useCallback(async <T,>(fn: () => Promise<T>, success?: string): Promise<T | undefined> => {
    setBusy(true);
    setError(null);
    setOk(null);
    try {
      const r = await fn();
      if (success) setOk(success);
      return r;
    } catch (e) {
      setError(e);
      return undefined;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, ok, run, setError, setOk };
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      {children}
      {hint && <span className="mt-0.5 block text-xs text-slate-400">{hint}</span>}
    </label>
  );
}

export function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="min-w-full divide-y divide-slate-200">
        <thead className="bg-mist">
          <tr>{head.map((h) => <th key={h} className="th">{h}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-slate-100">{children}</tbody>
      </table>
    </div>
  );
}

export function Kpi({ label, value, to, tone }: { label: string; value: ReactNode; to?: string; tone?: string }) {
  const body = (
    <div className={`card h-full ${to ? "hover:border-gold" : ""}`}>
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
      <div className={`mt-1 text-2xl font-semibold ${tone ?? "text-navy"}`}>{value ?? "—"}</div>
    </div>
  );
  return to ? <Link to={to}>{body}</Link> : body;
}

export const fmtDate = (v?: string | null) => (v ? new Date(v).toLocaleString() : "—");
export const short = (id?: string | null) => (id ? id.slice(0, 8) : "—");
