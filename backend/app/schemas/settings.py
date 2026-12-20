from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class LLMSettingsResponse(BaseModel):
    provider: str = "deepseek"
    configured: bool
    key_hint: str | None = None
    llm_enabled: bool = False
    updated_at: datetime | None = None


class LLMSettingsUpdateRequest(BaseModel):
    api_key: str | None = Field(default=None, max_length=256)
    llm_enabled: bool = False

    @field_validator("api_key")
    @classmethod
    def _clean_api_key(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 10:
            raise ValueError("API key looks too short")
        return cleaned


class LLMTestResponse(BaseModel):
    ok: bool
    detail: str
