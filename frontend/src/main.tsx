import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth";
import Layout from "./components/Layout";
import { post } from "./api";
import { ErrorBox, Loading, Page, useAction } from "./components/ui";
import "./index.css";
import {
  Audit, Integrations, Marketplaces, NewOrganization, Notifications, OrganizationPage, Regulatory, Settings,
  SuperAdmin, Users,
} from "./pages/Admin";
import { AssetDetail, Assets } from "./pages/Assets";
import { CreateOrg, Forgot, Login, Register } from "./pages/AuthPages";
import { ChecklistDetail, Checklists } from "./pages/Checklists";
import { FindingDetail, Findings } from "./pages/Findings";
import Overview from "./pages/Overview";
import { QuickCheckDetail, QuickChecks } from "./pages/QuickCheck";
import { NewScan, ScanDetail, Scans } from "./pages/Scans";
import { Evidence, Remediation, Reports } from "./pages/Workflow";

function TryDemo() {
  const { reloadOrgs, selectOrg } = useAuth();
  const a = useAction();
  return (
    <div className="card mb-4 flex flex-wrap items-center justify-between gap-3 text-sm">
      <div><b className="text-navy">Just looking?</b> Open a pre-filled demo workspace for DeskNest, a fictional laptop-accessories store. You can turn it off later in Settings.</div>
      <button className="btn" disabled={a.busy} onClick={() => a.run(async () => {
        const r = await post<{ org_id: string }>("/me/demo-workspace", { reset: false });
        await reloadOrgs();
        selectOrg(r.org_id);
      })}>{a.busy ? "Preparing sample data…" : "Try the demo workspace"}</button>
      <ErrorBox error={a.error} />
    </div>
  );
}

function Protected() {
  const { ready, user, orgs } = useAuth();
  if (!ready) return <Loading label="Starting…" />;
  if (!user) return <Navigate to="/login" replace />;
  if (!orgs.length)
    return (
      <div className="mx-auto max-w-3xl p-6">
        <Page title="Welcome to DarkGuard AI" subtitle="Create your organization to begin. Consultants can create one per client.">
          <TryDemo />
          <CreateOrg />
        </Page>
      </div>
    );
  return <Layout />;
}

function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />
      <Route path="/forgot" element={<Forgot />} />
      <Route element={<Protected />}>
        <Route path="/" element={<Overview />} />
        <Route path="/organization" element={<OrganizationPage />} />
        <Route path="/organization/new" element={<NewOrganization />} />
        <Route path="/assets" element={<Assets />} />
        <Route path="/assets/:id" element={<AssetDetail />} />
        <Route path="/marketplaces" element={<Marketplaces />} />
        <Route path="/quick-check" element={<QuickChecks />} />
        <Route path="/quick-check/:id" element={<QuickCheckDetail />} />
        <Route path="/scans" element={<Scans />} />
        <Route path="/scans/new" element={<NewScan />} />
        <Route path="/scans/:id" element={<ScanDetail />} />
        <Route path="/findings" element={<Findings />} />
        <Route path="/findings/:id" element={<FindingDetail />} />
        <Route path="/checklists" element={<Checklists />} />
        <Route path="/checklists/:id" element={<ChecklistDetail />} />
        <Route path="/evidence" element={<Evidence />} />
        <Route path="/remediation" element={<Remediation />} />
        <Route path="/reports" element={<Reports />} />
        <Route path="/regulatory" element={<Regulatory />} />
        <Route path="/users" element={<Users />} />
        <Route path="/audit" element={<Audit />} />
        <Route path="/integrations" element={<Integrations />} />
        <Route path="/notifications" element={<Notifications />} />
        {/* Subscription is hidden for now; the page stays in Admin.tsx for later. */}
        <Route path="/subscription" element={<Navigate to="/settings" replace />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="/admin" element={<SuperAdmin />} />
        <Route path="*" element={<Page title="Not found"><p>This page does not exist.</p></Page>} />
      </Route>
    </Routes>
  );
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <App />
      </AuthProvider>
    </BrowserRouter>
  </React.StrictMode>,
);
