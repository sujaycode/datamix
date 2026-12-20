import re
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

_HANDLE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{2,31}$")


def normalize_handle(value: str) -> str:
    cleaned = value.strip().lower()
    if not _HANDLE_RE.match(cleaned):
        raise ValueError(
            "Handle must be 3-32 characters of lowercase letters, digits, '-' or '_'"
        )
    return cleaned


class RegisterOptionsRequest(BaseModel):
    handle: str = Field(min_length=3, max_length=32)
    display_name: str = Field(min_length=1, max_length=120)
    referral_code: str = Field(min_length=6, max_length=64)

    @field_validator("handle")
    @classmethod
    def _clean_handle(cls, value: str) -> str:
        return normalize_handle(value)

    @field_validator("display_name")
    @classmethod
    def _clean_display_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Display name cannot be blank")
        return cleaned


class ChallengeOptionsResponse(BaseModel):
    challenge_id: UUID
    options: dict[str, Any]


class RegisterVerifyRequest(BaseModel):
    challenge_id: UUID
    credential: dict[str, Any]
    nickname: str = Field(default="Passkey", min_length=1, max_length=120)


class UserProfileResponse(BaseModel):
    id: UUID
    handle: str
    display_name: str
    role: str
    storage_quota_bytes: int
    storage_used_bytes: int
    created_at: datetime


class AuthSessionResponse(BaseModel):
    user: UserProfileResponse
    scope: str
    csrf_token: str
    session_id: UUID
    expires_at: datetime


class RegisterVerifyResponse(AuthSessionResponse):
    recovery_codes: list[str]


class LoginOptionsRequest(BaseModel):
    handle: str | None = Field(default=None, max_length=32)

    @field_validator("handle")
    @classmethod
    def _clean_optional_handle(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return normalize_handle(value)


class LoginVerifyRequest(BaseModel):
    challenge_id: UUID
    credential: dict[str, Any]


class RecoveryRedeemRequest(BaseModel):
    handle: str = Field(min_length=3, max_length=32)
    recovery_code: str = Field(min_length=8, max_length=64)

    @field_validator("handle")
    @classmethod
    def _clean_handle(cls, value: str) -> str:
        return normalize_handle(value)


class AddPasskeyVerifyRequest(BaseModel):
    challenge_id: UUID
    credential: dict[str, Any]
    nickname: str = Field(default="Passkey", min_length=1, max_length=120)


class PasskeyResponse(BaseModel):
    id: UUID
    nickname: str
    transports: list[str]
    backup_eligible: bool
    backup_state: bool
    created_at: datetime
    last_used_at: datetime | None


class SessionInfoResponse(BaseModel):
    id: UUID
    scope: str
    user_agent: str | None
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    is_current: bool


class RecoveryCodesRegenerateResponse(BaseModel):
    recovery_codes: list[str]
