// Thin, typed fetch wrapper. Tokens live in sessionStorage (cleared with the tab), never localStorage.

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

const ADMIN_KEY = "pf-admin-token";
const sessionKey = (id: string) => `pf-session-${id}`;

export const auth = {
  admin: () => sessionStorage.getItem(ADMIN_KEY),
  setAdmin: (t: string) => sessionStorage.setItem(ADMIN_KEY, t),
  session: (id: string) => sessionStorage.getItem(sessionKey(id)),
  setSession: (id: string, t: string) => sessionStorage.setItem(sessionKey(id), t),
};

async function request<T>(method: string, path: string, body?: unknown, headers: Record<string, string> = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      method,
      headers: { ...(body !== undefined ? { "Content-Type": "application/json" } : {}), ...headers },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("Cannot reach the PromptForge server. Is the backend running on port 8000?", 0);
  }
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = (await res.json()) as { error?: string };
      if (data.error) message = data.error;
    } catch {
      /* non-JSON error body: keep the generic message */
    }
    throw new ApiError(message, res.status);
  }
  return (await res.json()) as T;
}

export const candidateApi = (sessionId: string) => {
  const h = () => ({ "X-Session-Token": auth.session(sessionId) ?? "" });
  return {
    state: () => request<import("./types").CandidateState>("GET", `/api/sessions/${sessionId}`, undefined, h()),
    save: (code: string) => request<{ saved_at: number }>("PUT", `/api/sessions/${sessionId}/code`, { code, source: "manual" }, h()),
    preview: (text: string, code: string) =>
      request<import("./types").HintPreview>("POST", `/api/sessions/${sessionId}/hint-preview`, { text, code }, h()),
    prompt: (text: string, code: string) =>
      request<{ prompt: import("./types").PromptView; meter: import("./types").Meter; hints: import("./types").Hint[] }>(
        "POST", `/api/sessions/${sessionId}/prompt`, { text, code }, h()),
    apply: (seq: number) => request<{ code: string }>("POST", `/api/sessions/${sessionId}/apply`, { prompt_seq: seq }, h()),
    run: (code: string) => request<{ run: import("./types").RunView }>("POST", `/api/sessions/${sessionId}/run`, { code, source: "manual" }, h()),
    submit: (code: string) =>
      request<{ run: import("./types").RunView; injected: boolean; fixed?: boolean; code?: string; message: string }>(
        "POST", `/api/sessions/${sessionId}/submit`, { code, source: "manual" }, h()),
    finish: () => request<{ total: number; components: { name: string; score: number; max: number }[] }>(
      "POST", `/api/sessions/${sessionId}/finish`, undefined, h()),
    integrity: (type: string, detail: string) =>
      request<{ ok: boolean }>("POST", `/api/sessions/${sessionId}/integrity`, { type, detail }, h()).catch(() => undefined),
  };
};

export const publicApi = {
  health: () => request<{ status: string; provider: string; model: string; sandbox: string }>("GET", "/api/health"),
  invite: (code: string) =>
    request<{ title: string; summary: string; languages: string[]; time_limit_s: number; token_budget: number; difficulty: string }>(
      "GET", `/api/invites/${encodeURIComponent(code)}`),
  join: (invite_code: string, candidate_name: string, lang: string) =>
    request<{ session_id: string; token: string }>("POST", "/api/sessions", { invite_code, candidate_name, lang }),
};

async function ensureAdmin(): Promise<string> {
  const existing = auth.admin();
  if (existing) return existing;
  const { admin_token } = await request<{ admin_token: string }>("POST", "/api/auth/demo");
  auth.setAdmin(admin_token);
  return admin_token;
}

async function adminRequest<T>(method: string, path: string, body?: unknown): Promise<T> {
  const token = await ensureAdmin();
  try {
    return await request<T>(method, path, body, { "X-Admin-Token": token });
  } catch (e) {
    // The backend issues a fresh admin token on restart: drop the stale one and retry once.
    if (e instanceof ApiError && e.status === 401) {
      sessionStorage.removeItem(ADMIN_KEY);
      return request<T>(method, path, body, { "X-Admin-Token": await ensureAdmin() });
    }
    throw e;
  }
}

export const adminApi = {
  challenges: () => adminRequest<import("./types").ChallengeSummary[]>("GET", "/api/admin/challenges"),
  challenge: (id: string) => adminRequest<import("./types").ChallengeDef>("GET", `/api/admin/challenges/${id}`),
  create: (c: import("./types").ChallengeDef) => adminRequest<import("./types").ChallengeDef>("POST", "/api/admin/challenges", c),
  update: (id: string, c: import("./types").ChallengeDef) =>
    adminRequest<import("./types").ChallengeDef>("PUT", `/api/admin/challenges/${id}`, c),
  sessions: (id: string) =>
    adminRequest<{ challenge: { id: string; title: string; token_budget: number; ref_solve_tokens: number; invite_code: string };
      sessions: import("./types").SessionRow[] }>("GET", `/api/admin/challenges/${id}/sessions`),
  synthetic: (id: string) => adminRequest<import("./types").SessionRow[]>("POST", `/api/admin/challenges/${id}/synthetic`),
  detail: (sid: string) => adminRequest<import("./types").SessionDetail>("GET", `/api/admin/sessions/${sid}`),
  override: (sid: string, total: number, note: string) =>
    adminRequest<unknown>("POST", `/api/admin/sessions/${sid}/override`, { total, note }),
  async exportXlsx(id: string): Promise<void> {
    const token = await ensureAdmin();
    const res = await fetch(`/api/admin/challenges/${id}/export.xlsx`, { headers: { "X-Admin-Token": token } });
    if (!res.ok) throw new ApiError(`Export failed (${res.status})`, res.status);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `promptforge-${id}-scorecards.xlsx`;
    a.click();
    URL.revokeObjectURL(url);
  },
};
