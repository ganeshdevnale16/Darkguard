import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { get, qs } from "../api";
import { useAuth } from "../auth";
import { useLoad } from "./ui";

const NAV: { to: string; label: string; perm?: string }[] = [
  { to: "/", label: "Overview", perm: "dashboard.view" },
  { to: "/organization", label: "Organization", perm: "dashboard.view" },
  { to: "/assets", label: "Digital Assets", perm: "dashboard.view" },
  { to: "/marketplaces", label: "Marketplace Monitor", perm: "dashboard.view" },
  { to: "/quick-check", label: "Quick Check", perm: "finding.view" },
  { to: "/scans", label: "Scan Engine", perm: "finding.view" },
  { to: "/findings", label: "Findings", perm: "finding.view" },
  { to: "/checklists", label: "Compliance Checklists", perm: "finding.view" },
  { to: "/evidence", label: "Evidence", perm: "evidence.access" },
  { to: "/remediation", label: "Remediation", perm: "finding.view" },
  { to: "/reports", label: "Reports", perm: "report.export" },
  { to: "/regulatory", label: "Regulatory Framework" },
  { to: "/users", label: "Users & Access", perm: "dashboard.view" },
  { to: "/audit", label: "Audit Logs", perm: "audit.view" },
  { to: "/integrations", label: "Integrations & AI", perm: "ai.configure" },
  { to: "/notifications", label: "Notifications" },
  { to: "/subscription", label: "Subscription" },
  { to: "/settings", label: "Settings" },
];

export default function Layout() {
  const { user, org, orgs, selectOrg, can, signOut, accessError } = useAuth();
  const nav = useNavigate();
  const unread = useLoad(async () => (org ? (await get(`/orgs/${org.id}/notifications${qs({ unread: true })}`)).length : 0), [org?.id]);

  return (
    <div className="flex min-h-screen">
      <aside className="hidden w-60 shrink-0 flex-col bg-navy text-slate-200 md:flex">
        <div className="px-5 py-4">
          <div className="text-xs font-semibold uppercase tracking-widest text-gold">DarkGuard AI</div>
          <div className="text-[11px] text-slate-400">Dark pattern compliance</div>
        </div>
        <nav className="flex-1 space-y-0.5 px-2">
          {NAV.filter((n) => !n.perm || can(n.perm)).map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === "/"}
              className={({ isActive }) => `block rounded px-3 py-1.5 text-sm ${isActive ? "bg-white/10 text-white" : "hover:bg-white/5"}`}>
              {n.label}
              {n.to === "/notifications" && !!unread.data && <span className="ml-2 rounded bg-gold px-1.5 text-xs text-navy">{unread.data}</span>}
            </NavLink>
          ))}
          {user?.is_platform_admin && (
            <NavLink to="/admin" className={({ isActive }) => `mt-3 block rounded px-3 py-1.5 text-sm ${isActive ? "bg-gold text-navy" : "text-gold hover:bg-white/5"}`}>Super Admin</NavLink>
          )}
        </nav>
        <div className="border-t border-white/10 p-3 text-xs text-slate-400">
          <div className="truncate">{user?.email}</div>
          <button className="mt-1 text-slate-300 hover:text-white" onClick={() => signOut().then(() => nav("/login"))}>Sign out</button>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-2">
          <select className="input max-w-xs" value={org?.id ?? ""} onChange={(e) => (e.target.value === "__new" ? nav("/organization/new") : selectOrg(e.target.value))} aria-label="Organization">
            {orgs.map((o) => <option key={o.id} value={o.id}>{o.is_demo ? `★ ${o.name}` : o.name}</option>)}
            <option value="__new">+ New organization…</option>
          </select>
          <div className="text-xs text-slate-500">{org ? `Roles: ${org.roles.join(", ").replace(/_/g, " ")} · plan ${org.plan}` : ""}</div>
          <select className="input max-w-[10rem] md:hidden" onChange={(e) => nav(e.target.value)} aria-label="Navigate">
            {NAV.filter((n) => !n.perm || can(n.perm)).map((n) => <option key={n.to} value={n.to}>{n.label}</option>)}
          </select>
        </header>
        {org?.is_demo && (
          <div className="flex flex-wrap items-center justify-between gap-2 bg-gold px-4 py-1.5 text-sm text-navy" role="status">
            <span><b>Demo workspace</b> · sample data for DeskNest, a fictional store. Scans replay recorded pages; nothing here is a real company.</span>
            <NavLink className="font-medium underline" to="/settings">Demo settings</NavLink>
          </div>
        )}
        <main className="min-w-0 flex-1 p-4 md:p-6">
          {accessError && (
            <div role="alert" className="mb-4 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-charcoal">
              {accessError.startsWith("mfa_required")
                ? <>This organization requires multi-factor authentication. <NavLink className="font-medium text-navy underline" to="/settings">Set it up in Settings</NavLink>, then sign out and sign in again.</>
                : <>Could not open this organization: {accessError}</>}
            </div>
          )}
          <Outlet />
        </main>
      </div>
    </div>
  );
}
