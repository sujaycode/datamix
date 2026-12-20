export type SourceKind = "person" | "publication" | "podcast" | "community" | "self" | "other";
export type VantageKind =
  | "insider"
  | "customer"
  | "investor"
  | "competitor"
  | "hearsay"
  | "self"
  | "other";
export type ClaimType = "fact" | "opinion" | "prediction" | "rumor" | "observation";

export interface EntityRef {
  id: string;
  name: string;
}

export interface SourceItem {
  id: string;
  name: string;
  kind: SourceKind;
  default_vantage: VantageKind;
  bio: string | null;
  external_links: Record<string, string>;
  signal_count: number;
  created_at: string;
  updated_at: string;
}

export interface CompanyItem {
  id: string;
  name: string;
  ticker: string | null;
  stage: string | null;
  website: string | null;
  notes: string | null;
  signal_count: number;
  created_at: string;
  updated_at: string;
}

export interface ThemeItem {
  id: string;
  name: string;
  description: string | null;
  signal_count: number;
  created_at: string;
  updated_at: string;
}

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
  ocr_text: string | null;
  ocr_error: string | null;
  created_at: string;
}

export interface RelatedSignalItem {
  id: string;
  body: string;
  source_label: string | null;
  source_name: string | null;
  vantage: string;
  claim_type: string;
  reference_period: string | null;
  occurred_at: string;
  score: number;
  cosine_similarity: number | null;
  shared_companies: string[];
  shared_themes: string[];
}

export interface SignalItem {
  id: string;
  body: string;
  source_label: string | null;
  source: EntityRef | null;
  vantage: VantageKind;
  claim_type: ClaimType;
  reference_period: string | null;
  companies: EntityRef[];
  themes: EntityRef[];
  local_only: boolean;
  occurred_at: string;
  created_at: string;
  updated_at: string;
  attachments: AttachmentItem[];
  related_signals: RelatedSignalItem[];
}

export interface SearchHitItem {
  signal: SignalItem;
  score: number;
  vector_rank: number | null;
  lexical_rank: number | null;
  cosine_similarity: number | null;
}

export interface HybridSearchResponse {
  query: string;
  results: SearchHitItem[];
}

export interface TimelineResponse {
  entity_type: "company" | "theme" | "source";
  entity: Record<string, unknown>;
  signals: SignalItem[];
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
