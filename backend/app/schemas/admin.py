from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class CreateReferralRequest(BaseModel):
    max_uses: int = Field(default=1, ge=1, le=100)
    ttl_hours: int | None = Field(default=168, ge=1, le=8760)
    grants_role: Literal["member", "admin"] = "member"
    note: str | None = Field(default=None, max_length=255)


class ReferralCodeResponse(BaseModel):
    id: UUID
    code_prefix: str
    grants_role: str
    max_uses: int
    uses_count: int
    expires_at: datetime | None
    revoked_at: datetime | None
    note: str | None
    created_at: datetime


class CreateReferralResponse(ReferralCodeResponse):
    raw_code: str
