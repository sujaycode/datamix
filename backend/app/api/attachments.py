from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    AuthContext,
    JobEnqueuer,
    get_embedding_provider,
    get_job_enqueuer,
    get_storage,
    require_full_session,
)
from app.api.limiter import limiter
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.storage import AttachmentStorage
from app.ml.embeddings import EmbeddingProvider
from app.models.tables import Attachment, Signal, User
from app.schemas.signals import AttachmentResponse
from app.services.intel import refresh_signal_ocr_and_embedding, serialize_attachment
from app.services.uploads import read_upload_bounded, sanitize_image

router = APIRouter(prefix="/api/v1", tags=["attachments"])

_EXT_BY_MEDIA = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}


@router.post(
    "/signals/{signal_id}/attachments",
    response_model=AttachmentResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("30/minute")
async def upload_attachment(
    request: Request,
    signal_id: UUID,
    file: UploadFile = File(...),
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
    storage: AttachmentStorage = Depends(get_storage),
    enqueuer: JobEnqueuer = Depends(get_job_enqueuer),
    settings: Settings = Depends(get_settings),
) -> AttachmentResponse:
    signal = await db.scalar(
        select(Signal.id).where(Signal.id == signal_id, Signal.owner_user_id == ctx.user.id)
    )
    if signal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Signal not found")

    raw = await read_upload_bounded(file, settings.max_upload_bytes)
    sanitized = sanitize_image(raw)

    quota_row = (
        await db.execute(
            update(User)
            .where(
                User.id == ctx.user.id,
                User.storage_used_bytes + sanitized.size_bytes <= User.storage_quota_bytes,
            )
            .values(storage_used_bytes=User.storage_used_bytes + sanitized.size_bytes)
            .returning(User.storage_used_bytes)
        )
    ).scalar_one_or_none()
    if quota_row is None:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="User storage quota exceeded",
        )

    attachment_id = uuid4()
    storage_key = f"{ctx.user.id}/{attachment_id}.{sanitized.ext}"
    now = datetime.now(UTC)

    storage.write_bytes(storage_key, sanitized.data)
    try:
        row = Attachment(
            id=attachment_id,
            owner_user_id=ctx.user.id,
            signal_id=signal_id,
            storage_key=storage_key,
            media_type=sanitized.media_type,
            size_bytes=sanitized.size_bytes,
            sha256=sanitized.sha256,
            width=sanitized.width,
            height=sanitized.height,
            ocr_status="pending",
            ocr_text=None,
            ocr_error=None,
            created_at=now,
        )
        db.add(row)
        await db.commit()
    except Exception:
        await db.rollback()
        storage.delete(storage_key)
        raise

    await enqueuer.enqueue_ocr(row.id)
    return serialize_attachment(row)


@router.get("/attachments/{attachment_id}")
async def download_attachment(
    attachment_id: UUID,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
    storage: AttachmentStorage = Depends(get_storage),
) -> Response:
    row = await db.scalar(
        select(Attachment).where(
            Attachment.id == attachment_id,
            Attachment.owner_user_id == ctx.user.id,
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found")

    data = storage.read_bytes(row.storage_key)
    ext = _EXT_BY_MEDIA.get(row.media_type, "bin")
    return Response(
        content=data,
        media_type=row.media_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=3600",
            "Content-Disposition": f'inline; filename="{row.id}.{ext}"',
        },
    )


@router.delete("/attachments/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_attachment(
    attachment_id: UUID,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
    storage: AttachmentStorage = Depends(get_storage),
    embed_provider: EmbeddingProvider = Depends(get_embedding_provider),
) -> None:
    deleted = (
        await db.execute(
            delete(Attachment)
            .where(
                Attachment.id == attachment_id,
                Attachment.owner_user_id == ctx.user.id,
            )
            .returning(Attachment.size_bytes, Attachment.storage_key, Attachment.signal_id)
        )
    ).first()
    if deleted is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found")

    size_bytes, storage_key, signal_id = deleted[0], deleted[1], deleted[2]
    await db.execute(
        update(User)
        .where(User.id == ctx.user.id)
        .values(storage_used_bytes=func.greatest(0, User.storage_used_bytes - size_bytes))
    )
    await refresh_signal_ocr_and_embedding(
        db, owner_user_id=ctx.user.id, signal_id=signal_id, embed_provider=embed_provider
    )
    await db.commit()
    storage.delete(storage_key)
