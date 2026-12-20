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

export type SignalVerdict = "confirmed" | "partially_true" | "refuted" | "inconclusive";
export type ThesisAction = "invest" | "pass" | "watch" | "reduce" | "exit" | "other";
export type ThesisStatus = "open" | "active" | "closed";
export type EvidenceStance = "supports" | "contradicts" | "context";
export type ThesisVerdict = "correct" | "partially_correct" | "incorrect" | "inconclusive";
export type CredibilityTier = "unverified" | "low" | "medium" | "high";

export interface SignalOutcome {
  verdict: SignalVerdict;
  notes: string | null;
  resolved_at: string;
  updated_at: string;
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
  outcome: SignalOutcome | null;
  local_only: boolean;
  occurred_at: string;
  created_at: string;
  updated_at: string;
  attachments: AttachmentItem[];
  related_signals: RelatedSignalItem[];
}

export interface ThesisOutcome {
  verdict: ThesisVerdict;
  realized_return_pct: number | null;
  retrospective: string | null;
  resolved_at: string;
  updated_at: string;
}

export interface EvidenceSummary {
  support_weight: number;
  contradict_weight: number;
  evidence_balance: number | null;
  unique_sources_count: number;
  max_source_share: number;
  total_signals: number;
  warnings: string[];
}

export interface ThesisItem {
  id: string;
  title: string;
  summary: string | null;
  action: ThesisAction;
  status: ThesisStatus;
  company: EntityRef | null;
  theme: EntityRef | null;
  initial_confidence: number;
  review_at: string | null;
  outcome: ThesisOutcome | null;
  evidence_summary: EvidenceSummary;
  created_at: string;
  updated_at: string;
}

export interface ThesisEvidenceItem {
  signal: SignalItem;
  stance: EvidenceStance;
  note: string | null;
  source_credibility: number;
  recency_factor: number;
  vantage_factor: number;
  echo_discount: number;
  effective_weight: number;
  attached_at: string;
}

export interface ThesisDetail extends ThesisItem {
  evidence: ThesisEvidenceItem[];
}

export interface CredibilityCell {
  source_id: string;
  source_name: string;
  domain_id: string | null;
  domain_name: string;
  mean: number;
  ci_low: number;
  ci_high: number;
  tier: CredibilityTier;
  effective_n: number;
  resolved_count: number;
  confirmed_count: number;
  partially_true_count: number;
  refuted_count: number;
}

export interface SourceCredibilityRollup {
  source_id: string;
  source_name: string;
  kind: string;
  default_vantage: string;
  mean: number;
  ci_low: number;
  ci_high: number;
  tier: CredibilityTier;
  effective_n: number;
  resolved_count: number;
  confirmed_count: number;
  partially_true_count: number;
  refuted_count: number;
}

export interface CredibilityMatrix {
  sources: SourceCredibilityRollup[];
  domains: string[];
  cells: CredibilityCell[];
}

export interface CalibrationBucket {
  label: string;
  lower: number;
  upper: number;
  count: number;
  avg_confidence: number | null;
  actual_rate: number | null;
}

export interface MonthlyVelocity {
  month: string;
  total: number;
  confirmed: number;
  refuted: number;
}

export interface CalibrationAnalytics {
  scored_theses: number;
  brier_score: number | null;
  avg_confidence: number | null;
  realized_accuracy: number | null;
  buckets: CalibrationBucket[];
  monthly_velocity: MonthlyVelocity[];
}

export interface GraphNode {
  id: string;
  entity_id: string;
  label: string;
  category: "source" | "company" | "theme" | "thesis";
  weight: number;
}

export interface GraphEdge {
  source: string;
  target: string;
  weight: number;
  relation: string;
}

export interface EntityGraph {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface DraftExtractResponse {
  summary_claim: string;
  suggested_source: string | null;
  suggested_vantage: VantageKind;
  suggested_claim_type: ClaimType;
  suggested_reference_period: string | null;
  suggested_companies: string[];
  suggested_themes: string[];
  model_used: string;
}

export interface CitedPoint {
  statement: string;
  citation_refs: string[];
  signal_ids: string[];
}

export interface CitedSignalSummary {
  ref: string;
  id: string;
  body: string;
  source_name: string | null;
  vantage: string;
  claim_type: string;
  reference_period: string | null;
  occurred_at: string;
}

export interface SynthesizeResponse {
  overview: string;
  key_points: CitedPoint[];
  potential_contradictions: CitedPoint[];
  open_questions: string[];
  cited_signals: CitedSignalSummary[];
  analyzed_signal_count: number;
  excluded_local_only_count: number;
  model_used: string;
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
