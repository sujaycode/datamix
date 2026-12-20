export interface UserProfile {
  id: string;
  handle: string;
  display_name: string;
  role: "admin" | "member";
  storage_quota_bytes: number;
  storage_used_bytes: number;
  created_at: string;
}

export interface AuthSession {
  user: UserProfile;
  scope: "full" | "recovery_rebind";
  csrf_token: string;
  session_id: string;
  expires_at: string;
}

export interface RegisterVerifyResponse extends AuthSession {
  recovery_codes: string[];
}

export interface ChallengeOptionsResponse {
  challenge_id: string;
  options: Record<string, unknown>;
}

export interface PasskeyItem {
  id: string;
  nickname: string;
  transports: string[];
  backup_eligible: boolean;
  backup_state: boolean;
  created_at: string;
  last_used_at: string | null;
}

export interface SessionItem {
  id: string;
  scope: string;
  user_agent: string | null;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  is_current: boolean;
}

export interface LLMSettings {
  provider: string;
  configured: boolean;
  key_hint: string | null;
  llm_enabled: boolean;
  updated_at: string | null;
}

export interface LLMTestResult {
  ok: boolean;
  detail: string;
}

export interface AttachmentItem {
  id: string;
  signal_id: string;
  media_type: string;
  size_bytes: number;
  width: number;
  height: number;
  ocr_status: string;
  created_at: string;
}

export interface SignalItem {
  id: string;
  body: string;
  source_label: string | null;
  local_only: boolean;
  occurred_at: string;
  created_at: string;
  updated_at: string;
  attachments: AttachmentItem[];
}

export interface ReferralCodeItem {
  id: string;
  code_prefix: string;
  grants_role: "admin" | "member";
  max_uses: number;
  uses_count: number;
  expires_at: string | null;
  revoked_at: string | null;
  note: string | null;
  created_at: string;
}

export interface CreateReferralResponse extends ReferralCodeItem {
  raw_code: string;
}
