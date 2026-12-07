import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { post } from "../api";
import { useAuth } from "../auth";
import { ErrorBox, Field, Success, useAction } from "../components/ui";

function Shell({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-navy p-4">
      <div className="w-full max-w-sm rounded-xl bg-white p-6 shadow-xl">
        <img src="/deloitte-logo.png" alt="Deloitte" className="mb-3 h-7 w-auto" />
        <div className="mb-1 text-xs font-semibold uppercase tracking-widest text-deepgreen">DarkGuard AI</div>
        <h1 className="mb-4 text-lg font-semibold text-navy">{title}</h1>
        {children}
      </div>
    </div>
  );
}

export function Login() {
  const { signIn } = useAuth();
  const nav = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [challenge, setChallenge] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const a = useAction();

  const submit = (e: FormEvent) => {
    e.preventDefault();
    a.run(async () => {
      const r = challenge
        ? await post("/auth/mfa/verify", { challenge_token: challenge, code })
        : await post("/auth/login", { email, password });
      if (r.mfa_required) return setChallenge(r.challenge_token);
      await signIn(r.access_token, r.user);
      nav("/");
    });
  };
  return (
    <Shell title={challenge ? "Enter your authentication code" : "Sign in"}>
      <form onSubmit={submit} className="space-y-3">
        {!challenge ? (
          <>
            <Field label="Work email"><input className="input" type="email" required autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
            <Field label="Password"><input className="input" type="password" required autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
          </>
        ) : (
          <Field label="6-digit code from your authenticator app"><input className="input" inputMode="numeric" autoFocus value={code} onChange={(e) => setCode(e.target.value)} /></Field>
        )}
        <ErrorBox error={a.error} />
        <button className="btn w-full justify-center" disabled={a.busy}>{a.busy ? "Signing in…" : challenge ? "Verify" : "Sign in"}</button>
      </form>
      <div className="mt-4 flex justify-between text-xs text-slate-500">
        <Link to="/register" className="hover:text-navy">Create an account</Link>
        <Link to="/forgot" className="hover:text-navy">Forgot password?</Link>
      </div>
    </Shell>
  );
}

export function Register() {
  const { signIn } = useAuth();
  const [form, setForm] = useState({ full_name: "", email: "", password: "" });
  const [token, setToken] = useState("");
  const [registered, setRegistered] = useState(false);
  const [devToken, setDevToken] = useState<string | null>(null);
  const a = useAction();
  const nav = useNavigate();

  const submit = (e: FormEvent) => {
    e.preventDefault();
    a.run(async () => {
      const r = await post("/auth/register", form);
      if (r.verification_required === false) {
        // No email service configured: sign straight in.
        const t = await post("/auth/login", { email: form.email, password: form.password });
        if (t.access_token) { await signIn(t.access_token, t.user); nav("/"); return; }
        nav("/login");
        return;
      }
      setRegistered(true);
      if (r.dev_verification_token) {
        setDevToken(r.dev_verification_token);
        setToken(r.dev_verification_token);
      }
    });
  };
  const verify = (e: FormEvent) => {
    e.preventDefault();
    a.run(async () => {
      await post("/auth/verify-email", { token });
      nav("/login");
    });
  };
  if (registered)
    return (
      <Shell title="Verify your email">
        <form onSubmit={verify} className="space-y-3">
          <p className="text-sm text-slate-600">We sent a verification token to {form.email}. Paste it below.</p>
          {devToken && <p className="rounded bg-amber-50 p-2 text-xs text-amber-800">Development mode: no email server is configured, so the token was filled in for you.</p>}
          <Field label="Verification token"><input className="input" required value={token} onChange={(e) => setToken(e.target.value)} /></Field>
          <ErrorBox error={a.error} />
          <button className="btn w-full justify-center" disabled={a.busy}>Verify email</button>
        </form>
      </Shell>
    );
  return (
    <Shell title="Create your account">
      <form onSubmit={submit} className="space-y-3">
        <Field label="Full name"><input className="input" required value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></Field>
        <Field label="Work email"><input className="input" type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
        <Field label="Password" hint="At least 12 characters"><input className="input" type="password" minLength={12} required autoComplete="new-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></Field>
        <ErrorBox error={a.error} />
        <button className="btn w-full justify-center" disabled={a.busy}>Create account</button>
      </form>
      <div className="mt-4 text-xs text-slate-500"><Link to="/login" className="hover:text-navy">Already have an account? Sign in</Link></div>
    </Shell>
  );
}

export function Forgot() {
  const [email, setEmail] = useState("");
  const [token, setToken] = useState("");
  const [password, setPassword] = useState("");
  const [sent, setSent] = useState(false);
  const a = useAction();
  return (
    <Shell title="Reset your password">
      {!sent ? (
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); a.run(async () => { const r = await post("/auth/password/forgot", { email }); if (r.dev_reset_token) setToken(r.dev_reset_token); setSent(true); }); }}>
          <Field label="Work email"><input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
          <ErrorBox error={a.error} />
          <button className="btn w-full justify-center" disabled={a.busy}>Send reset token</button>
        </form>
      ) : (
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); a.run(() => post("/auth/password/reset", { token, password }), "Password updated. You can sign in now."); }}>
          <p className="text-sm text-slate-600">If an account exists, a reset token was emailed.</p>
          <Field label="Reset token"><input className="input" required value={token} onChange={(e) => setToken(e.target.value)} /></Field>
          <Field label="New password"><input className="input" type="password" minLength={12} required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
          <ErrorBox error={a.error} />
          <Success message={a.ok} />
          <button className="btn w-full justify-center" disabled={a.busy}>Set new password</button>
        </form>
      )}
      <div className="mt-4 text-xs text-slate-500"><Link to="/login" className="hover:text-navy">Back to sign in</Link></div>
    </Shell>
  );
}

const ORG_TYPES = ["enterprise", "marketplace", "ecommerce_seller", "saas", "consulting_firm", "agency", "legal_firm", "other"];

export function CreateOrg({ onCreated }: { onCreated?: () => void }) {
  const { reloadOrgs, selectOrg } = useAuth();
  const nav = useNavigate();
  const [f, setF] = useState({ name: "", legal_name: "", org_type: "ecommerce_seller", industry: "", country: "IN", gstin: "", address: "", email: "", compliance_contact: "" });
  const a = useAction();
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <form
      className="card max-w-2xl space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        a.run(async () => {
          const body = Object.fromEntries(Object.entries(f).filter(([, v]) => v !== ""));
          const org = await post("/orgs", body);
          await reloadOrgs();
          selectOrg(org.id);
          onCreated?.();
          nav("/");
        });
      }}
    >
      <h2 className="font-semibold text-navy">Register your organization</h2>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Organization name"><input className="input" required value={f.name} onChange={set("name")} /></Field>
        <Field label="Legal entity name"><input className="input" required value={f.legal_name} onChange={set("legal_name")} /></Field>
        <Field label="Organization type">
          <select className="input" value={f.org_type} onChange={set("org_type")}>{ORG_TYPES.map((t) => <option key={t} value={t}>{t.replace(/_/g, " ")}</option>)}</select>
        </Field>
        <Field label="Industry"><input className="input" value={f.industry} onChange={set("industry")} /></Field>
        <Field label="Country (ISO code)"><input className="input" maxLength={2} value={f.country} onChange={set("country")} /></Field>
        <Field label="GSTIN" hint="Optional; validated for format"><input className="input" value={f.gstin} onChange={set("gstin")} /></Field>
        <Field label="Organization email"><input className="input" type="email" value={f.email} onChange={set("email")} /></Field>
        <Field label="Compliance contact"><input className="input" value={f.compliance_contact} onChange={set("compliance_contact")} /></Field>
      </div>
      <Field label="Registered address"><input className="input" value={f.address} onChange={set("address")} /></Field>
      <ErrorBox error={a.error} />
      <button className="btn" disabled={a.busy}>Create organization</button>
    </form>
  );
}
