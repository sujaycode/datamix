from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.ml.credibility import CredibilityTier
from app.schemas.entities import EntityRef
from app.schemas.signals import SignalResponse

SignalVerdict = Literal["confirmed", "partially_true", "refuted", "inconclusive"]
ThesisAction = Literal["invest", "pass", "watch", "reduce", "exit", "other"]
ThesisStatus = Literal["open", "active", "closed"]
EvidenceStance = Literal["supports", "contradicts", "context"]
ThesisVerdict = Literal["correct", "partially_correct", "incorrect", "inconclusive"]


class SignalOutcomeUpsertRequest(BaseModel):
    verdict: SignalVerdict
    notes: str | None = Field(default=None, max_length=2000)
    resolved_at: datetime | None = None

    @field_validator("notes")
    @classmethod
    def _clean_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ThesisCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    summary: str | None = Field(default=None, max_length=5000)
    action: ThesisAction = "watch"
    status: ThesisStatus = "open"
    company_id: UUID | None = None
    theme_id: UUID | None = None
    initial_confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    review_at: datetime | None = None

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Title cannot be blank")
        return cleaned

    @field_validator("summary")
    @classmethod
    def _clean_summary(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ThesisUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    summary: str | None = Field(default=None, max_length=5000)
    action: ThesisAction | None = None
    status: ThesisStatus | None = None
    company_id: UUID | None = None
    theme_id: UUID | None = None
    initial_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    review_at: datetime | None = None

    @field_validator("title", "summary")
    @classmethod
    def _clean_opt(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class AttachThesisSignalRequest(BaseModel):
    signal_id: UUID
    stance: EvidenceStance = "supports"
    note: str | None = Field(default=None, max_length=500)


class ThesisOutcomeUpsertRequest(BaseModel):
    verdict: ThesisVerdict
    realized_return_pct: float | None = Field(default=None, ge=-100.0, le=100000.0)
    retrospective: str | None = Field(default=None, max_length=5000)
    resolved_at: datetime | None = None
    close_thesis: bool = True


class ThesisOutcomeResponse(BaseModel):
    verdict: str
    realized_return_pct: float | None
    retrospective: str | None
    resolved_at: datetime
    updated_at: datetime


class ThesisEvidenceItemResponse(BaseModel):
    signal: SignalResponse
    stance: str
    note: str | None
    source_credibility: float
    recency_factor: float
    vantage_factor: float
    echo_discount: float
    effective_weight: float
    attached_at: datetime


class EvidenceSummaryResponse(BaseModel):
    support_weight: float
    contradict_weight: float
    evidence_balance: float | None
    unique_sources_count: int
    max_source_share: float
    total_signals: int
    warnings: list[str]


class ThesisResponse(BaseModel):
    id: UUID
    title: str
    summary: str | None
    action: str
    status: str
    company: EntityRef | None = None
    theme: EntityRef | None = None
    initial_confidence: float
    review_at: datetime | None
    outcome: ThesisOutcomeResponse | None = None
    evidence_summary: EvidenceSummaryResponse
    created_at: datetime
    updated_at: datetime


class ThesisDetailResponse(ThesisResponse):
    evidence: list[ThesisEvidenceItemResponse]


class CredibilityCellResponse(BaseModel):
    source_id: UUID
    source_name: str
    domain_id: UUID | None
    domain_name: str
    mean: float
    ci_low: float
    ci_high: float
    tier: CredibilityTier
    effective_n: float
    resolved_count: int
    confirmed_count: int
    partially_true_count: int
    refuted_count: int


class SourceCredibilityRollupResponse(BaseModel):
    source_id: UUID
    source_name: str
    kind: str
    default_vantage: str
    mean: float
    ci_low: float
    ci_high: float
    tier: CredibilityTier
    effective_n: float
    resolved_count: int
    confirmed_count: int
    partially_true_count: int
    refuted_count: int


class CredibilityMatrixResponse(BaseModel):
    sources: list[SourceCredibilityRollupResponse]
    domains: list[str]
    cells: list[CredibilityCellResponse]


class CalibrationBucketResponse(BaseModel):
    label: str
    lower: float
    upper: float
    count: int
    avg_confidence: float | None
    actual_rate: float | None


class MonthlyVelocityResponse(BaseModel):
    month: str
    total: int
    confirmed: int
    refuted: int


class CalibrationAnalyticsResponse(BaseModel):
    scored_theses: int
    brier_score: float | None
    avg_confidence: float | None
    realized_accuracy: float | None
    buckets: list[CalibrationBucketResponse]
    monthly_velocity: list[MonthlyVelocityResponse]


class GraphNodeResponse(BaseModel):
    id: str
    entity_id: UUID
    label: str
    category: Literal["source", "company", "theme", "thesis"]
    weight: int


class GraphEdgeResponse(BaseModel):
    source: str
    target: str
    weight: int
    relation: str


class EntityGraphResponse(BaseModel):
    nodes: list[GraphNodeResponse]
    edges: list[GraphEdgeResponse]
