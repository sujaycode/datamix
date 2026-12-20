from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_storage, require_full_session
from app.core.db import get_db
from app.core.storage import AttachmentStorage
from app.models.tables import Attachment, Signal, User
from app.schemas.signals import AttachmentResponse, SignalCreateRequest, SignalResponse

router = APIRouter(prefix="/api/v1/signals", tags=["signals"])


def _serialize_attachment(row: Attachment) -> AttachmentResponse:
    return AttachmentResponse(
        id=row.id,
        signal_id=row.signal_id,
        media_type=row.media_type,
        size_bytes=row.size_bytes,
        width=row.width,
        height=row.height,
        ocr_status=row.ocr_status,
        created_at=row.created_at,
    )


def _serialize_signal(row: Signal, attachments: list[Attachment]) -> SignalResponse:
    return SignalResponse(
        id=row.id,
        body=row.body,
        source_label=row.source_label,
        local_only=row.local_only,
        occurred_at=row.occurred_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
        attachments=[_serialize_attachment(a) for a in attachments],
    )


@router.post("", response_model=SignalResponse, status_code=status.HTTP_201_CREATED)
async def create_signal(
    payload: SignalCreateRequest,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> SignalResponse:
    now = datetime.now(UTC)
    row = Signal(
        id=uuid4(),
        owner_user_id=ctx.user.id,
        body=payload.body,
        source_label=payload.source_label,
        local_only=payload.local_only,
        occurred_at=payload.occurred_at or now,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    await db.commit()
    return _serialize_signal(row, [])


@router.get("", response_model=list[SignalResponse])
async def list_signals(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> list[SignalResponse]:
    signals = list(
        await db.scalars(
            select(Signal)
            .where(Signal.owner_user_id == ctx.user.id)
            .order_by(Signal.occurred_at.desc(), Signal.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    if not signals:
        return []

    signal_ids = [s.id for s in signals]
    attachments = list(
        await db.scalars(
            select(Attachment)
            .where(
                Attachment.owner_user_id == ctx.user.id,
                Attachment.signal_id.in_(signal_ids),
            )
            .order_by(Attachment.created_at.asc())
        )
    )
    by_signal: dict[UUID, list[Attachment]] = {sid: [] for sid in signal_ids}
    for att in attachments:
        by_signal[att.signal_id].append(att)

    return [_serialize_signal(s, by_signal[s.id]) for s in signals]


@router.get("/{signal_id}", response_model=SignalResponse)
async def get_signal(
    signal_id: UUID,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> SignalResponse:
    signal = await db.scalar(
        select(Signal).where(Signal.id == signal_id, Signal.owner_user_id == ctx.user.id)
    )
    if signal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Signal not found")
    attachments = list(
        await db.scalars(
            select(Attachment)
            .where(
                Attachment.signal_id == signal.id,
                Attachment.owner_user_id == ctx.user.id,
            )
            .order_by(Attachment.created_at.asc())
        )
    )
    return _serialize_signal(signal, attachments)


@router.delete("/{signal_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_signal(
    signal_id: UUID,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
    storage: AttachmentStorage = Depends(get_storage),
) -> None:
    signal = await db.scalar(
        select(Signal).where(Signal.id == signal_id, Signal.owner_user_id == ctx.user.id)
    )
    if signal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Signal not found")

    attachments = list(
        await db.scalars(
            select(Attachment).where(
                Attachment.signal_id == signal.id,
                Attachment.owner_user_id == ctx.user.id,
            )
        )
    )
    reclaimed_bytes = sum(a.size_bytes for a in attachments)
    keys_to_delete = [a.storage_key for a in attachments]

    await db.execute(
        delete(Signal).where(Signal.id == signal.id, Signal.owner_user_id == ctx.user.id)
    )
    if reclaimed_bytes > 0:
        await db.execute(
            update(User)
            .where(User.id == ctx.user.id)
            .values(storage_used_bytes=func.greatest(0, User.storage_used_bytes - reclaimed_bytes))
        )
    await db.commit()

    for key in keys_to_delete:
        storage.delete(key)
