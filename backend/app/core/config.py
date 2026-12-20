import base64
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+asyncpg://datamix:change_me_dev_password@127.0.0.1:5432/datamix"
    psycopg_database_url: str | None = None
    app_master_key: str

    webauthn_rp_id: str = "localhost"
    webauthn_rp_name: str = "datamix"
    webauthn_origin: str = "http://localhost:8080"

    session_cookie_name: str = "datamix_session"
    cookie_secure: bool = False
    session_ttl_days: int = 14
    recovery_session_ttl_minutes: int = 10
    challenge_ttl_minutes: int = 5

    uploads_dir: Path = Path("uploads")
    model_cache_dir: Path = Path("data/models")
    embedding_model_name: str = "BAAI/bge-small-en-v1.5"
    worker_queue_enabled: bool = True
    max_upload_bytes: int = 10 * 1024 * 1024
    default_user_quota_bytes: int = 500 * 1024 * 1024

    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"
    rate_limit_enabled: bool = True

    @field_validator("app_master_key")
    @classmethod
    def validate_master_key(cls, value: str) -> str:
        raw = base64.urlsafe_b64decode(value.encode("ascii"))
        if len(raw) != 32:
            raise ValueError("APP_MASTER_KEY must decode to exactly 32 bytes")
        return value

    @property
    def master_key_bytes(self) -> bytes:
        return base64.urlsafe_b64decode(self.app_master_key.encode("ascii"))

    @property
    def effective_psycopg_url(self) -> str:
        if self.psycopg_database_url:
            return self.psycopg_database_url
        return self.database_url.replace("postgresql+asyncpg://", "postgresql://", 1)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
