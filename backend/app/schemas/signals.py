from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.schemas.entities import ClaimType, EntityRef, VantageKind


class AttachmentResponse(BaseModel):
    id: UUID
    signal_id: UUID
    media_type: str
    size_bytes: int
    width: int
    height: int
    ocr_status: str
    ocr_text: str | None = None
    ocr_error: str | None = None
    created_at: datetime


class RelatedSignalResponse(BaseModel):
    id: UUID
    body: str
    source_label: str | None
    source_name: str | None
    vantage: str
    claim_type: str
    reference_period: str | None
    occurred_at: datetime
    score: float
    cosine_similarity: float | None = None
    shared_companies: list[str] = Field(default_factory=list)
    shared_themes: list[str] = Field(default_factory=list)


class SignalCreateRequest(BaseModel):
    body: str = Field(min_length=1, max_length=20000)
    source_id: UUID | None = None
    source_label: str | None = Field(default=None, max_length=120)
    vantage: VantageKind = "other"
    claim_type: ClaimType = "observation"
    reference_period: str | None = Field(default=None, max_length=64)
    company_ids: list[UUID] = Field(default_factory=list)
    company_names: list[str] = Field(default_factory=list)
    theme_ids: list[UUID] = Field(default_factory=list)
    theme_names: list[str] = Field(default_factory=list)
    local_only: bool = False
    occurred_at: datetime | None = None

    @field_validator("body")
    @classmethod
    def _clean_body(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Signal body cannot be blank")
        return cleaned

    @field_validator("source_label", "reference_period")
    @classmethod
    def _clean_optional_str(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class SignalOutcomeResponse(BaseModel):
    verdict: str
    notes: str | None = None
    resolved_at: datetime
    updated_at: datetime


class SignalResponse(BaseModel):
    id: UUID
    body: str
    source_label: str | None
    source: EntityRef | None = None
    vantage: str = "other"
    claim_type: str = "observation"
    reference_period: str | None = None
    companies: list[EntityRef] = Field(default_factory=list)
    themes: list[EntityRef] = Field(default_factory=list)
    outcome: SignalOutcomeResponse | None = None
    local_only: bool
    occurred_at: datetime
    created_at: datetime
    updated_at: datetime
    attachments: list[AttachmentResponse] = Field(default_factory=list)
    related_signals: list[RelatedSignalResponse] = Field(default_factory=list)


class SearchHitResponse(BaseModel):
    signal: SignalResponse
    score: float
    vector_rank: int | None = None
    lexical_rank: int | None = None
    cosine_similarity: float | None = None


class HybridSearchResponse(BaseModel):
    query: str
    results: list[SearchHitResponse]


class TimelineResponse(BaseModel):
    entity_type: Literal["company", "theme", "source"]
    entity: dict[str, Any]
    signals: list[SignalResponse]
