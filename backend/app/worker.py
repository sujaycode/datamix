import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import procrastinate
from psycopg.errors import DuplicateTable
from sqlalchemy import delete, or_

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.storage import LocalDiskStorage
from app.ml.embeddings import FastEmbedProvider
from app.ml.ocr import RapidOcrProvider
from app.models.tables import Session, WebAuthnChallenge
from app.services.intel import process_attachment_ocr


def create_worker_app() -> procrastinate.App:
    settings = get_settings()
    return procrastinate.App(
        connector=procrastinate.PsycopgConnector(conninfo=settings.effective_psycopg_url)
    )


worker_app = create_worker_app()


@worker_app.periodic(cron="0 * * * *")
@worker_app.task(name="maintenance.cleanup_expired_auth")
async def cleanup_expired_auth(timestamp: int) -> int:
    _ = timestamp
    now = datetime.now(UTC)
    cutoff = now - timedelta(hours=24)
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as db:
        res_challenges = await db.execute(
            delete(WebAuthnChallenge)
            .where(WebAuthnChallenge.expires_at < now)
            .returning(WebAuthnChallenge.id)
        )
        res_sessions = await db.execute(
            delete(Session)
            .where(or_(Session.expires_at < cutoff, Session.revoked_at < cutoff))
            .returning(Session.id)
        )
        await db.commit()
    return len(res_challenges.all()) + len(res_sessions.all())


_ocr_provider: RapidOcrProvider | None = None
_embed_provider: FastEmbedProvider | None = None


def _get_worker_providers() -> tuple[RapidOcrProvider, FastEmbedProvider]:
    global _ocr_provider, _embed_provider
    if _ocr_provider is None:
        _ocr_provider = RapidOcrProvider()
    if _embed_provider is None:
        settings = get_settings()
        _embed_provider = FastEmbedProvider(
            model_name=settings.embedding_model_name,
            cache_dir=settings.model_cache_dir / "fastembed",
        )
    return _ocr_provider, _embed_provider


@worker_app.task(name="ocr.process_attachment", retry=procrastinate.RetryStrategy(max_attempts=3))
async def process_attachment_ocr_task(attachment_id: str) -> str:
    settings = get_settings()
    storage = LocalDiskStorage(settings.uploads_dir)
    ocr_provider, embed_provider = _get_worker_providers()
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as db:
        return await process_attachment_ocr(
            db,
            storage=storage,
            ocr_provider=ocr_provider,
            embed_provider=embed_provider,
            attachment_id=UUID(attachment_id),
        )


async def enqueue_attachment_ocr(attachment_id: UUID) -> None:
    await process_attachment_ocr_task.defer_async(attachment_id=str(attachment_id))


async def _run() -> None:
    async with worker_app.open_async():
        try:
            await worker_app.schema_manager.apply_schema_async()
        except DuplicateTable:
            pass
        await worker_app.run_worker_async()


if __name__ == "__main__":
    asyncio.run(_run())
