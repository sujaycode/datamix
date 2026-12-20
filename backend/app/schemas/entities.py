from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

SourceKind = Literal["person", "publication", "podcast", "community", "self", "other"]
VantageKind = Literal[
    "insider", "customer", "investor", "competitor", "hearsay", "self", "other"
]
ClaimType = Literal["fact", "opinion", "prediction", "rumor", "observation"]


def _clean_required(value: str, label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{label} cannot be blank")
    return cleaned


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class EntityRef(BaseModel):
    id: UUID
    name: str


class SourceCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: SourceKind = "person"
    default_vantage: VantageKind = "other"
    bio: str | None = Field(default=None, max_length=2000)
    external_links: dict[str, str] = Field(default_factory=dict)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        return _clean_required(value, "Source name")

    @field_validator("bio")
    @classmethod
    def _clean_bio(cls, value: str | None) -> str | None:
        return _clean_optional(value)


class SourceUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    kind: SourceKind | None = None
    default_vantage: VantageKind | None = None
    bio: str | None = Field(default=None, max_length=2000)
    external_links: dict[str, str] | None = None

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str | None) -> str | None:
        return _clean_optional(value)


class SourceResponse(BaseModel):
    id: UUID
    name: str
    kind: str
    default_vantage: str
    bio: str | None
    external_links: dict[str, str]
    signal_count: int = 0
    created_at: datetime
    updated_at: datetime


class CompanyCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    ticker: str | None = Field(default=None, max_length=24)
    stage: str | None = Field(default=None, max_length=32)
    website: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=4000)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        return _clean_required(value, "Company name")

    @field_validator("ticker", "stage", "website", "notes")
    @classmethod
    def _clean_opt(cls, value: str | None) -> str | None:
        return _clean_optional(value)


class CompanyUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    ticker: str | None = Field(default=None, max_length=24)
    stage: str | None = Field(default=None, max_length=32)
    website: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=4000)

    @field_validator("name", "ticker", "stage", "website", "notes")
    @classmethod
    def _clean_opt(cls, value: str | None) -> str | None:
        return _clean_optional(value)


class CompanyResponse(BaseModel):
    id: UUID
    name: str
    ticker: str | None
    stage: str | None
    website: str | None
    notes: str | None
    signal_count: int = 0
    created_at: datetime
    updated_at: datetime


class ThemeCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        return _clean_required(value, "Theme name")

    @field_validator("description")
    @classmethod
    def _clean_desc(cls, value: str | None) -> str | None:
        return _clean_optional(value)


class ThemeUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name", "description")
    @classmethod
    def _clean_opt(cls, value: str | None) -> str | None:
        return _clean_optional(value)


class ThemeResponse(BaseModel):
    id: UUID
    name: str
    description: str | None
    signal_count: int = 0
    created_at: datetime
    updated_at: datetime
