import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { get, post, refresh, setAccessToken, setSignedOutHandler } from "./api";

export type User = { id: string; email: string; full_name: string; mfa_enabled: boolean; is_platform_admin: boolean };
export type Org = { id: string; name: string; org_type: string; roles: string[]; plan: string; status: string; is_demo?: boolean; hidden_nav?: string[] };
type Role = { code: string; name: string; permissions: string[] };

type AuthState = {
  ready: boolean;
  user: User | null;
  orgs: Org[];
  org: Org | null;
  perms: Set<string>;
  accessError: string | null;
  can: (p: string) => boolean;
  signIn: (token: string, user: User) => Promise<void>;
  signOut: () => Promise<void>;
  selectOrg: (id: string) => void;
  reloadOrgs: () => Promise<Org[]>;
};

const Ctx = createContext<AuthState>(null as unknown as AuthState);
export const useAuth = () => useContext(Ctx);
const ORG_KEY = "dg.org";

function savedOrg(): string | null {
  try {
    return localStorage.getItem(ORG_KEY);
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [user, setUser] = useState<User | null>(null);
  const [orgs, setOrgs] = useState<Org[]>([]);
  const [orgId, setOrgId] = useState<string | null>(savedOrg());
  const [roles, setRoles] = useState<Role[]>([]);
  const [accessError, setAccessError] = useState<string | null>(null);

  const reloadOrgs = useCallback(async () => {
    const list = await get<Org[]>("/me/orgs");
    setOrgs(list);
    if (list.length && !list.find((o) => o.id === orgId)) setOrgId(list[0].id);
    return list;
  }, [orgId]);

  const signIn = useCallback(async (token: string, u: User) => {
    setAccessToken(token);
    setUser(u);
    await reloadOrgs();
  }, [reloadOrgs]);

  const signOut = useCallback(async () => {
    try {
      await post("/auth/logout");
    } catch {
      /* already signed out */
    }
    setAccessToken(null);
    setUser(null);
    setOrgs([]);
  }, []);

  useEffect(() => {
    setSignedOutHandler(() => {
      setAccessToken(null);
      setUser(null);
    });
    refresh()
      .then(async (r) => {
        if (r) await signIn(r.access_token, r.user);
      })
      .finally(() => setReady(true));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!orgId || !user) return;
    try {
      localStorage.setItem(ORG_KEY, orgId);
    } catch {
      /* storage unavailable */
    }
    get<Role[]>(`/orgs/${orgId}/roles`)
      .then((r) => { setRoles(r); setAccessError(null); })
      .catch((e) => { setRoles([]); setAccessError(e instanceof Error ? e.message : "cannot open this organization"); });
  }, [orgId, user]);

  const org = orgs.find((o) => o.id === orgId) ?? null;
  // UI hint only: every permission is enforced again by the API.
  const perms = useMemo(() => {
    const s = new Set<string>();
    if (!org) return s;
    roles.filter((r) => org.roles.includes(r.code)).forEach((r) => r.permissions.forEach((p) => s.add(p)));
    return s;
  }, [org, roles]);

  const value: AuthState = {
    ready, user, orgs, org, perms, accessError, can: (p) => perms.has(p), signIn, signOut, selectOrg: setOrgId, reloadOrgs,
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
