from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.schemas.entities import ClaimType, VantageKind


class DraftExtractRequest(BaseModel):
    raw_text: str = Field(min_length=5, max_length=10000)
    local_only: bool = False

    @field_validator("raw_text")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 5:
            raise ValueError("Text is too short to extract")
        return cleaned


class DraftExtractResponse(BaseModel):
    summary_claim: str
    suggested_source: str | None = None
    suggested_vantage: VantageKind = "other"
    suggested_claim_type: ClaimType = "observation"
    suggested_reference_period: str | None = None
    suggested_companies: list[str] = Field(default_factory=list)
    suggested_themes: list[str] = Field(default_factory=list)
    model_used: str


class SynthesizeRequest(BaseModel):
    question: str | None = Field(default=None, max_length=500)
    company_id: UUID | None = None
    theme_id: UUID | None = None
    source_id: UUID | None = None
    thesis_id: UUID | None = None
    days: int | None = Field(default=None, ge=1, le=3650)
    max_signals: int = Field(default=25, ge=1, le=40)

    @field_validator("question")
    @classmethod
    def _clean_question(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class CitedPointResponse(BaseModel):
    statement: str
    citation_refs: list[str]
    signal_ids: list[UUID]


class CitedSignalSummaryResponse(BaseModel):
    ref: str
    id: UUID
    body: str
    source_name: str | None
    vantage: str
    claim_type: str
    reference_period: str | None
    occurred_at: datetime


class SynthesizeResponse(BaseModel):
    overview: str
    key_points: list[CitedPointResponse]
    potential_contradictions: list[CitedPointResponse]
    open_questions: list[str]
    cited_signals: list[CitedSignalSummaryResponse]
    analyzed_signal_count: int
    excluded_local_only_count: int
    model_used: str
