import base64
import hashlib
import os
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.api.deps import (
    get_embedding_provider,
    get_job_enqueuer,
    get_storage,
    get_webauthn_verifier,
)
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.storage import LocalDiskStorage
from app.main import create_app
from app.ml.embeddings import EMBEDDING_DIM, l2_normalize
from app.models import Base
from app.services.webauthn import (
    VerifiedAuthenticationResult,
    VerifiedRegistrationResult,
)

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://datamix:change_me_dev_password@127.0.0.1:5432/datamix",
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


class DeterministicEmbeddingProvider:
    """Fast 384-dim hashed bag-of-tokens embedder for deterministic Postgres tests."""

    @property
    def model_name(self) -> str:
        return "test-hashed-384"

    def embed_text(self, text_value: str) -> list[float]:
        vec = [0.0] * EMBEDDING_DIM
        for tok in _TOKEN_RE.findall(text_value.lower()):
            digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % EMBEDDING_DIM
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign
        return l2_normalize(vec)


class RecordingJobEnqueuer:
    def __init__(self) -> None:
        self.ocr_attachment_ids: list[UUID] = []

    async def enqueue_ocr(self, attachment_id: UUID) -> None:
        self.ocr_attachment_ids.append(attachment_id)


class FakeWebAuthnVerifier:
    def create_registration_options(
        self,
        *,
        user_id: UUID,
        handle: str,
        display_name: str,
        challenge: bytes,
        exclude_credential_ids: list[bytes],
    ) -> dict[str, Any]:
        return {
            "challenge": _b64u(challenge),
            "rp": {"id": "localhost", "name": "datamix"},
            "user": {"id": _b64u(user_id.bytes), "name": handle, "displayName": display_name},
            "excludeCredentials": [_b64u(c) for c in exclude_credential_ids],
        }

    def verify_registration(
        self,
        *,
        credential: dict[str, Any],
        expected_challenge: bytes,
    ) -> VerifiedRegistrationResult:
        if credential.get("challenge") != _b64u(expected_challenge):
            raise ValueError("Challenge mismatch")
        raw_id = str(credential["id"])
        padding = "=" * (-len(raw_id) % 4)
        cred_id = base64.urlsafe_b64decode(raw_id + padding)
        return VerifiedRegistrationResult(
            credential_id=cred_id,
            public_key=b"fake-pubkey-" + cred_id,
            sign_count=int(credential.get("sign_count", 1)),
            backup_eligible=True,
            backup_state=True,
            transports=["internal"],
        )

    def create_authentication_options(
        self,
        *,
        challenge: bytes,
        allow_credential_ids: list[bytes],
    ) -> dict[str, Any]:
        return {
            "challenge": _b64u(challenge),
            "allowCredentials": [_b64u(c) for c in allow_credential_ids],
        }

    def verify_authentication(
        self,
        *,
        credential: dict[str, Any],
        expected_challenge: bytes,
        public_key: bytes,
        current_sign_count: int,
    ) -> VerifiedAuthenticationResult:
        _ = public_key
        if credential.get("challenge") != _b64u(expected_challenge):
            raise ValueError("Challenge mismatch")
        new_count = int(credential.get("sign_count", current_sign_count + 1))
        if (current_sign_count > 0 or new_count > 0) and new_count <= current_sign_count:
            raise ValueError("Sign count rollback detected")
        return VerifiedAuthenticationResult(new_sign_count=new_count, backup_state=True)


@pytest.fixture
async def db_engine() -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(TEST_DB_URL, pool_pre_ping=True)
    try:
        async with engine.begin() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
    except OSError as exc:
        await engine.dispose()
        pytest.skip(f"PostgreSQL unavailable at {TEST_DB_URL}: {exc}")
    yield engine
    await engine.dispose()


@pytest.fixture
def db_sessionmaker(db_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(db_engine, expire_on_commit=False)


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=TEST_DB_URL,
        app_master_key=base64.urlsafe_b64encode(os.urandom(32)).decode("ascii"),
        webauthn_rp_id="localhost",
        webauthn_origin="http://localhost:8080",
        cookie_secure=False,
        uploads_dir=tmp_path / "uploads",
        model_cache_dir=tmp_path / "models",
        worker_queue_enabled=False,
        max_upload_bytes=2 * 1024 * 1024,
        default_user_quota_bytes=50 * 1024 * 1024,
        rate_limit_enabled=False,
    )


@pytest.fixture
async def app_ctx(
    db_sessionmaker: async_sessionmaker[AsyncSession],
    test_settings: Settings,
) -> AsyncIterator[tuple[Any, async_sessionmaker[AsyncSession], Settings, LocalDiskStorage]]:
    app = create_app(enable_lifespan=False)
    storage = LocalDiskStorage(test_settings.uploads_dir)
    verifier = FakeWebAuthnVerifier()
    embedder = DeterministicEmbeddingProvider()
    enqueuer = RecordingJobEnqueuer()

    async def _override_db() -> AsyncIterator[AsyncSession]:
        async with db_sessionmaker() as session:
            yield session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_webauthn_verifier] = lambda: verifier
    app.dependency_overrides[get_embedding_provider] = lambda: embedder
    app.dependency_overrides[get_job_enqueuer] = lambda: enqueuer
    app.state.limiter.enabled = False
    app.state.test_enqueuer = enqueuer
    app.state.test_embedder = embedder

    yield app, db_sessionmaker, test_settings, storage


def make_client(app: Any) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost:8080")
