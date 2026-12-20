import type {
  AttachmentItem,
  AuthSession,
  ChallengeOptionsResponse,
  ClaimType,
  CompanyItem,
  CreateReferralResponse,
  HybridSearchResponse,
  LLMSettings,
  LLMTestResult,
  PasskeyItem,
  ReferralCodeItem,
  RegisterVerifyResponse,
  SessionItem,
  SignalItem,
  SourceItem,
  SourceKind,
  ThemeItem,
  TimelineResponse,
  VantageKind,
} from "./types";

let csrfToken: string | null = null;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

export class ApiError extends Error {
  status: number;
  isSessionExpired: boolean;

  constructor(message: string, status: number, isSessionExpired = false) {
    super(message);
    this.status = status;
    this.isSessionExpired = isSessionExpired;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);

  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method) && csrfToken) {
    headers.set("X-CSRF-Token", csrfToken);
  }

  const resp = await fetch(path, {
    ...init,
    method,
    headers,
    credentials: "include",
  });

  // Cloudflare Access redirects expired edge sessions to HTML login pages.
  const contentType = resp.headers.get("content-type") ?? "";
  if (resp.redirected || (resp.ok && contentType.includes("text/html"))) {
    throw new ApiError("Session expired — please re-authenticate", 401, true);
  }

  if (!resp.ok) {
    let detail = `Request failed (${resp.status})`;
    if (contentType.includes("application/json")) {
      const data = (await resp.json()) as { detail?: unknown };
      if (typeof data.detail === "string") {
        detail = data.detail;
      } else if (Array.isArray(data.detail) && data.detail.length > 0) {
        const first = data.detail[0] as { msg?: string };
        if (first.msg) detail = first.msg;
      }
    }
    throw new ApiError(detail, resp.status, resp.status === 401);
  }

  if (resp.status === 204) {
    return undefined as T;
  }
  return (await resp.json()) as T;
}

export const api = {
  getMe: () => request<AuthSession>("/api/v1/auth/me"),
  logout: () => request<void>("/api/v1/auth/logout", { method: "POST" }),

  registerOptions: (body: { handle: string; display_name: string; referral_code: string }) =>
    request<ChallengeOptionsResponse>("/api/v1/auth/register/options", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  registerVerify: (body: {
    challenge_id: string;
    credential: unknown;
    nickname: string;
  }) =>
    request<RegisterVerifyResponse>("/api/v1/auth/register/verify", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  loginOptions: (handle: string | null) =>
    request<ChallengeOptionsResponse>("/api/v1/auth/login/options", {
      method: "POST",
      body: JSON.stringify({ handle }),
    }),
  loginVerify: (body: { challenge_id: string; credential: unknown }) =>
    request<AuthSession>("/api/v1/auth/login/verify", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  redeemRecovery: (body: { handle: string; recovery_code: string }) =>
    request<AuthSession>("/api/v1/auth/recovery/redeem", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  listPasskeys: () => request<PasskeyItem[]>("/api/v1/auth/passkeys"),
  addPasskeyOptions: () =>
    request<ChallengeOptionsResponse>("/api/v1/auth/passkeys/options", { method: "POST" }),
  addPasskeyVerify: (body: {
    challenge_id: string;
    credential: unknown;
    nickname: string;
  }) =>
    request<AuthSession>("/api/v1/auth/passkeys/verify", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  deletePasskey: (id: string) =>
    request<void>(`/api/v1/auth/passkeys/${id}`, { method: "DELETE" }),
  regenerateRecoveryCodes: () =>
    request<{ recovery_codes: string[] }>("/api/v1/auth/recovery/regenerate", {
      method: "POST",
    }),

  listSessions: () => request<SessionItem[]>("/api/v1/auth/sessions"),
  revokeSession: (id: string) =>
    request<void>(`/api/v1/auth/sessions/${id}`, { method: "DELETE" }),

  getLLMSettings: () => request<LLMSettings>("/api/v1/settings/llm"),
  updateLLMSettings: (body: { api_key?: string | null; llm_enabled: boolean }) =>
    request<LLMSettings>("/api/v1/settings/llm", {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  deleteLLMSettings: () => request<void>("/api/v1/settings/llm", { method: "DELETE" }),
  testLLMKey: () => request<LLMTestResult>("/api/v1/settings/llm/test", { method: "POST" }),

  listSignals: () => request<SignalItem[]>("/api/v1/signals"),
  getSignal: (id: string) => request<SignalItem>(`/api/v1/signals/${id}`),
  createSignal: (body: {
    body: string;
    source_id?: string | null;
    source_label?: string | null;
    vantage?: VantageKind;
    claim_type?: ClaimType;
    reference_period?: string | null;
    company_ids?: string[];
    company_names?: string[];
    theme_ids?: string[];
    theme_names?: string[];
    local_only: boolean;
    occurred_at?: string | null;
  }) =>
    request<SignalItem>("/api/v1/signals", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  deleteSignal: (id: string) => request<void>(`/api/v1/signals/${id}`, { method: "DELETE" }),

  uploadAttachment: (signalId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<AttachmentItem>(`/api/v1/signals/${signalId}/attachments`, {
      method: "POST",
      body: form,
    });
  },
  deleteAttachment: (id: string) =>
    request<void>(`/api/v1/attachments/${id}`, { method: "DELETE" }),

  listSources: () => request<SourceItem[]>("/api/v1/sources"),
  createSource: (body: {
    name: string;
    kind: SourceKind;
    default_vantage: VantageKind;
    bio?: string | null;
    external_links?: Record<string, string>;
  }) =>
    request<SourceItem>("/api/v1/sources", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  deleteSource: (id: string) => request<void>(`/api/v1/sources/${id}`, { method: "DELETE" }),

  listCompanies: () => request<CompanyItem[]>("/api/v1/companies"),
  createCompany: (body: {
    name: string;
    ticker?: string | null;
    stage?: string | null;
    website?: string | null;
    notes?: string | null;
  }) =>
    request<CompanyItem>("/api/v1/companies", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  deleteCompany: (id: string) => request<void>(`/api/v1/companies/${id}`, { method: "DELETE" }),

  listThemes: () => request<ThemeItem[]>("/api/v1/themes"),
  createTheme: (body: { name: string; description?: string | null }) =>
    request<ThemeItem>("/api/v1/themes", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  deleteTheme: (id: string) => request<void>(`/api/v1/themes/${id}`, { method: "DELETE" }),

  searchSignals: (params: {
    q: string;
    company_id?: string;
    theme_id?: string;
    source_id?: string;
    claim_type?: string;
    vantage?: string;
    limit?: number;
  }) => {
    const search = new URLSearchParams({ q: params.q });
    if (params.company_id) search.set("company_id", params.company_id);
    if (params.theme_id) search.set("theme_id", params.theme_id);
    if (params.source_id) search.set("source_id", params.source_id);
    if (params.claim_type) search.set("claim_type", params.claim_type);
    if (params.vantage) search.set("vantage", params.vantage);
    if (params.limit) search.set("limit", String(params.limit));
    return request<HybridSearchResponse>(`/api/v1/search?${search.toString()}`);
  },

  getTimeline: (entityType: "companies" | "themes" | "sources", entityId: string) =>
    request<TimelineResponse>(`/api/v1/timelines/${entityType}/${entityId}`),

  listReferrals: () => request<ReferralCodeItem[]>("/api/v1/admin/referrals"),
  createReferral: (body: {
    max_uses: number;
    ttl_hours: number | null;
    grants_role: "member" | "admin";
    note: string | null;
  }) =>
    request<CreateReferralResponse>("/api/v1/admin/referrals", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  revokeReferral: (id: string) =>
    request<void>(`/api/v1/admin/referrals/${id}`, { method: "DELETE" }),
};
