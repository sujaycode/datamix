import hmac
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Protocol
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.crypto import hash_token
from app.core.db import get_db
from app.core.storage import AttachmentStorage, LocalDiskStorage
from app.ml.embeddings import EmbeddingProvider, FastEmbedProvider
from app.ml.ocr import OcrProvider, RapidOcrProvider
from app.models.tables import Session, User
from app.services.deepseek import DeepSeekClient, HttpDeepSeekClient
from app.services.webauthn import PyWebAuthnVerifier, WebAuthnVerifier

_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass(frozen=True)
class AuthContext:
    user: User
    session: Session


class JobEnqueuer(Protocol):
    async def enqueue_ocr(self, attachment_id: UUID) -> None: ...


class ProcrastinateJobEnqueuer:
    def __init__(self, enabled: bool) -> None:
        self._enabled = enabled

    async def enqueue_ocr(self, attachment_id: UUID) -> None:
        if not self._enabled:
            return
        from app.worker import enqueue_attachment_ocr

        await enqueue_attachment_ocr(attachment_id)


def get_webauthn_verifier(
    settings: Settings = Depends(get_settings),
) -> WebAuthnVerifier:
    return PyWebAuthnVerifier(settings)


def get_storage(settings: Settings = Depends(get_settings)) -> AttachmentStorage:
    return LocalDiskStorage(settings.uploads_dir)


@lru_cache
def _cached_embedder(model_name: str, cache_dir: str) -> FastEmbedProvider:
    from pathlib import Path

    return FastEmbedProvider(model_name=model_name, cache_dir=Path(cache_dir))


def get_embedding_provider(
    settings: Settings = Depends(get_settings),
) -> EmbeddingProvider:
    return _cached_embedder(
        settings.embedding_model_name,
        str(settings.model_cache_dir / "fastembed"),
    )


@lru_cache
def _cached_ocr() -> RapidOcrProvider:
    return RapidOcrProvider()


def get_ocr_provider() -> OcrProvider:
    return _cached_ocr()


def get_job_enqueuer(settings: Settings = Depends(get_settings)) -> JobEnqueuer:
    return ProcrastinateJobEnqueuer(enabled=settings.worker_queue_enabled)


def get_deepseek_client(settings: Settings = Depends(get_settings)) -> DeepSeekClient:
    return HttpDeepSeekClient(base_url=settings.deepseek_base_url)


async def get_auth_context(
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthContext:
    raw_token = request.cookies.get(settings.session_cookie_name)
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    now = datetime.now(UTC)
    token_hash = hash_token(raw_token)
    stmt = (
        select(Session, User)
        .join(User, User.id == Session.user_id)
        .where(
            Session.token_hash == token_hash,
            Session.revoked_at.is_(None),
            Session.expires_at > now,
            User.is_active.is_(True),
        )
    )
    row = (await db.execute(stmt)).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid",
        )

    session_obj, user_obj = row[0], row[1]

    if request.method in _MUTATING_METHODS:
        provided_csrf = request.headers.get("X-CSRF-Token", "")
        if not provided_csrf or not hmac.compare_digest(provided_csrf, session_obj.csrf_token):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid or missing CSRF token",
            )

    if now - session_obj.last_seen_at > timedelta(seconds=60):
        session_obj.last_seen_at = now
        await db.commit()

    return AuthContext(user=user_obj, session=session_obj)


async def require_full_session(
    ctx: AuthContext = Depends(get_auth_context),
) -> AuthContext:
    if ctx.session.scope != "full":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Recovery session can only enroll a replacement passkey",
        )
    return ctx


async def require_admin(
    ctx: AuthContext = Depends(require_full_session),
) -> AuthContext:
    if ctx.user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required",
        )
    return ctx
