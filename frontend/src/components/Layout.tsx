import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { get, qs } from "../api";
import { useAuth } from "../auth";
import { useLoad } from "./ui";

type Item = { to: string; label: string; perm?: string };

// Sidebar follows the user's flow: set up what to monitor, check it, review the results, act on them.
const GROUPS: { title?: string; items: Item[] }[] = [
  { items: [{ to: "/", label: "Overview", perm: "dashboard.view" }] },
  { title: "Monitor", items: [
    { to: "/assets", label: "Digital Assets", perm: "dashboard.view" },
    { to: "/marketplaces", label: "Marketplace Monitor", perm: "dashboard.view" },
  ] },
  { title: "Check", items: [
    { to: "/quick-check", label: "Quick Check", perm: "finding.view" },
    { to: "/scans", label: "Scan Engine", perm: "finding.view" },
  ] },
  { title: "Review", items: [
    { to: "/findings", label: "Findings", perm: "finding.view" },
    { to: "/checklists", label: "Product Checklists", perm: "finding.view" },
    { to: "/evidence", label: "Evidence", perm: "evidence.access" },
  ] },
  { title: "Act", items: [
    { to: "/remediation", label: "Fix tracker", perm: "finding.view" },
    { to: "/reports", label: "Reports", perm: "report.export" },
  ] },
];

// Everything administrative lives under Settings as tabs. Subscription is hidden for now.
export const SETTINGS_TABS: Item[] = [
  { to: "/organization", label: "Organization", perm: "dashboard.view" },
  { to: "/users", label: "Users & Access", perm: "dashboard.view" },
  { to: "/integrations", label: "Integrations & AI", perm: "ai.configure" },
  { to: "/regulatory", label: "Regulatory Framework" },
  { to: "/audit", label: "Audit Logs", perm: "audit.view" },
  { to: "/settings", label: "Account & Demo" },
];

function Bell({ count }: { count: number }) {
  return (
    <NavLink to="/notifications" aria-label={count ? `Notifications, ${count} unread` : "Notifications"} title="Notifications"
      className={({ isActive }) => `relative inline-flex h-9 w-9 items-center justify-center rounded-full ${isActive ? "bg-slate-100 text-navy" : "text-slate-500 hover:bg-slate-100 hover:text-navy"}`}>
      <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" /><path d="M13.73 21a2 2 0 0 1-3.46 0" />
      </svg>
      {count > 0 && <span className="absolute -right-0.5 -top-0.5 min-w-[1.1rem] rounded-full bg-red-600 px-1 text-center text-[10px] font-semibold leading-[1.1rem] text-white">{count > 99 ? "99+" : count}</span>}
    </NavLink>
  );
}

export default function Layout() {
  const { user, org, orgs, selectOrg, can, signOut, accessError } = useAuth();
  const nav = useNavigate();
  const { pathname } = useLocation();
  const hidden = new Set(org?.hidden_nav ?? []); // menu items the organization chose to hide
  const allowed = (n: Item) => (!n.perm || can(n.perm)) && !hidden.has(n.to);
  const tabs = SETTINGS_TABS.filter(allowed);
  const inSettings = tabs.some((t) => pathname === t.to);
  const link = (active: boolean) => `block rounded border-l-4 px-3 py-1.5 text-sm ${active ? "border-gold bg-white/10 font-medium text-white" : "border-transparent hover:bg-white/5"}`;
  const unread = useLoad(async () => (org ? (await get(`/orgs/${org.id}/notifications${qs({ unread: true })}`)).length : 0), [org?.id, pathname === "/notifications"]);

  return (
    <div className="flex min-h-screen">
      <aside className="hidden w-60 shrink-0 flex-col bg-navy text-slate-200 md:flex">
        <div className="border-b border-white/10 px-5 py-4">
          <img src="/deloitte-logo-white.png" alt="Deloitte" className="h-6 w-auto" />
          <div className="mt-2 text-xs font-semibold uppercase tracking-widest text-gold">DarkGuard AI</div>
          <div className="text-[11px] text-slate-400">Dark pattern compliance</div>
        </div>
        <nav className="flex-1 space-y-3 px-2">
          {GROUPS.map((g, i) => {
            const items = g.items.filter(allowed);
            if (!items.length) return null;
            return (
              <div key={i} className="space-y-0.5">
                {g.title && <div className="px-3 pb-0.5 text-[10px] font-semibold uppercase tracking-widest text-slate-500">{g.title}</div>}
                {items.map((n) => <NavLink key={n.to} to={n.to} end={n.to === "/"} className={({ isActive }) => link(isActive)}>{n.label}</NavLink>)}
              </div>
            );
          })}
          <div className="border-t border-white/10 pt-3">
            <NavLink to={tabs[0]?.to ?? "/settings"} className={() => link(inSettings)}>Settings</NavLink>
            {user?.is_platform_admin && (
              <NavLink to="/admin" className={({ isActive }) => `mt-1 block rounded px-3 py-1.5 text-sm ${isActive ? "bg-gold text-navy" : "text-gold hover:bg-white/5"}`}>Super Admin</NavLink>
            )}
          </div>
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
          <div className="flex items-center gap-2">
            <div className="hidden text-xs text-slate-500 lg:block">{org ? `Roles: ${org.roles.join(", ").replace(/_/g, " ")}` : ""}</div>
            <select className="input max-w-[10rem] md:hidden" value={inSettings ? "/settings" : pathname} onChange={(e) => nav(e.target.value)} aria-label="Navigate">
              {GROUPS.map((g, i) => {
                const items = g.items.filter(allowed).map((n) => <option key={n.to} value={n.to}>{n.label}</option>);
                return g.title ? <optgroup key={i} label={g.title}>{items}</optgroup> : items;
              })}
              <option value="/settings">Settings</option>
              {user?.is_platform_admin && <option value="/admin">Super Admin</option>}
            </select>
            <Bell count={unread.data ?? 0} />
          </div>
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
          {inSettings && (
            <div className="mb-4">
              <div className="mb-2 text-xs font-semibold uppercase tracking-widest text-slate-400">Settings</div>
              <div className="flex gap-1 overflow-x-auto border-b border-slate-200" role="tablist">
                {tabs.map((t) => (
                  <NavLink key={t.to} to={t.to} role="tab" className={({ isActive }) => `whitespace-nowrap border-b-2 px-3 py-2 text-sm ${isActive ? "border-navy font-medium text-navy" : "border-transparent text-slate-500 hover:text-navy"}`}>{t.label}</NavLink>
                ))}
              </div>
            </div>
          )}
          <Outlet />
        </main>
      </div>
    </div>
  );
}
