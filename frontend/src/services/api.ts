import type { User } from "../types";

let token: string | null = localStorage.getItem("token");
export const getToken = () => token;
export function setToken(t: string | null) {
  token = t;
  if (t) localStorage.setItem("token", t); else localStorage.removeItem("token");
}

export class ApiError extends Error {
  constructor(public code: string, message: string, public status: number, public data?: any) { super(message); }
}

function uuid() {
  return (crypto as any).randomUUID ? crypto.randomUUID() : Math.random().toString(36).slice(2) + Date.now();
}

export async function api<T = any>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (token) headers["X-Token"] = token;
  if (method !== "GET") headers["Idempotency-Key"] = uuid(); // 재시도 시 중복 실행 방지
  const res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  if (!res.ok) {
    let j: any = {};
    try { j = await res.json(); } catch { /* ignore */ }
    if (res.status === 401 && token) setToken(null);
    throw new ApiError(j.code ?? "error", j.message ?? j.detail ?? `요청 실패 (${res.status})`, res.status, j.data);
  }
  return res.json();
}

export const get = <T = any>(p: string) => api<T>("GET", p);
export const post = <T = any>(p: string, b: unknown = {}) => api<T>("POST", p, b);

export async function login(user_id: number, pin?: string): Promise<User> {
  const r = await post<{ token: string; user: User }>("/api/auth/login", { user_id, pin });
  setToken(r.token);
  return r.user;
}
