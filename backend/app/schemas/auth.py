import re
from datetime import datetime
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


def validate_password_strength(value: str) -> str:
    if len(value) < 12 or len(value) > 128:
        raise ValueError("Password must be between 12 and 128 characters")
    if value.strip() == "":
        raise ValueError("Password cannot be only whitespace")
    return value


class RegisterRequest(BaseModel):
    handle: str = Field(min_length=3, max_length=32)
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=12, max_length=128)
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

    @field_validator("password")
    @classmethod
    def _check_password(cls, value: str) -> str:
        return validate_password_strength(value)


class LoginRequest(BaseModel):
    handle: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("handle")
    @classmethod
    def _clean_handle(cls, value: str) -> str:
        return normalize_handle(value)


class RecoveryResetRequest(BaseModel):
    handle: str = Field(min_length=3, max_length=32)
    recovery_code: str = Field(min_length=8, max_length=64)
    new_password: str = Field(min_length=12, max_length=128)

    @field_validator("handle")
    @classmethod
    def _clean_handle(cls, value: str) -> str:
        return normalize_handle(value)

    @field_validator("new_password")
    @classmethod
    def _check_new_password(cls, value: str) -> str:
        return validate_password_strength(value)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _check_new_password(cls, value: str) -> str:
        return validate_password_strength(value)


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


class RegisterResponse(AuthSessionResponse):
    recovery_codes: list[str]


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
