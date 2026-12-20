from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class AttachmentResponse(BaseModel):
    id: UUID
    signal_id: UUID
    media_type: str
    size_bytes: int
    width: int
    height: int
    ocr_status: str
    created_at: datetime


class SignalCreateRequest(BaseModel):
    body: str = Field(min_length=1, max_length=20000)
    source_label: str | None = Field(default=None, max_length=120)
    local_only: bool = False
    occurred_at: datetime | None = None

    @field_validator("body")
    @classmethod
    def _clean_body(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Signal body cannot be blank")
        return cleaned

    @field_validator("source_label")
    @classmethod
    def _clean_source(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class SignalResponse(BaseModel):
    id: UUID
    body: str
    source_label: str | None
    local_only: bool
    occurred_at: datetime
    created_at: datetime
    updated_at: datetime
    attachments: list[AttachmentResponse] = Field(default_factory=list)
