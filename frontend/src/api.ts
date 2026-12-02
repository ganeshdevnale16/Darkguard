// API client. The access token lives in memory only; the refresh token is an HttpOnly cookie
// that only /api/v1/auth/refresh can read. A 401 triggers one silent refresh, then a retry.
let accessToken: string | null = null;
let onSignedOut: () => void = () => {};

export function setAccessToken(t: string | null) {
  accessToken = t;
}
export function setSignedOutHandler(fn: () => void) {
  onSignedOut = fn;
}

export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, detail: unknown) {
    super(typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map((d: any) => d.msg).join("; ") : `HTTP ${status}`);
    this.status = status;
    this.detail = detail;
  }
}

export async function refresh(): Promise<any | null> {
  const r = await fetch("/api/v1/auth/refresh", { method: "POST", credentials: "include", headers: { "X-Requested-With": "darkguard" } });
  if (!r.ok) return null;
  const body = await r.json();
  accessToken = body.access_token;
  return body;
}

async function raw(path: string, init: RequestInit = {}, retry = true): Promise<Response> {
  const headers = new Headers(init.headers);
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const r = await fetch(`/api/v1${path}`, { ...init, headers, credentials: "include" });
  if (r.status === 401 && retry && !path.startsWith("/auth/")) {
    if (await refresh()) return raw(path, init, false);
    onSignedOut();
  }
  return r;
}

export async function api<T = any>(path: string, init: RequestInit = {}): Promise<T> {
  const r = await raw(path, init);
  const text = await r.text();
  const body = text ? JSON.parse(text) : null;
  if (!r.ok) throw new ApiError(r.status, body?.detail ?? body);
  return body as T;
}

export const get = <T = any>(p: string) => api<T>(p);
export const post = <T = any>(p: string, b?: unknown) => api<T>(p, { method: "POST", body: b === undefined ? undefined : JSON.stringify(b) });
export const patch = <T = any>(p: string, b: unknown) => api<T>(p, { method: "PATCH", body: JSON.stringify(b) });
export const put = <T = any>(p: string, b: unknown) => api<T>(p, { method: "PUT", body: JSON.stringify(b) });
export const del = <T = any>(p: string) => api<T>(p, { method: "DELETE" });
export const upload = <T = any>(p: string, form: FormData) => api<T>(p, { method: "POST", body: form });

/** Fetches a protected file (evidence, report) and returns an object URL or triggers a download. */
export async function blobUrl(path: string): Promise<string> {
  const r = await raw(path);
  if (!r.ok) throw new ApiError(r.status, (await r.json().catch(() => ({})))?.detail ?? "download failed");
  return URL.createObjectURL(await r.blob());
}

export async function download(path: string, filename: string) {
  const url = await blobUrl(path);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

export function qs(params: Record<string, unknown>) {
  const s = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") s.set(k, String(v));
  });
  const out = s.toString();
  return out ? `?${out}` : "";
}
