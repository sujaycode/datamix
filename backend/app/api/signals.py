from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    AuthContext,
    get_embedding_provider,
    get_storage,
    require_full_session,
)
from app.core.db import get_db
from app.core.storage import AttachmentStorage
from app.ml.embeddings import EmbeddingProvider
from app.models.tables import Attachment, Signal, SignalCompany, SignalOutcome, SignalTheme, User
from app.schemas.entities import ClaimType, VantageKind
from app.schemas.signals import SignalCreateRequest, SignalOutcomeResponse, SignalResponse
from app.schemas.theses import SignalOutcomeUpsertRequest
from app.services.intel import (
    compute_and_set_signal_embedding,
    find_related_signals,
    hydrate_signals,
    resolve_companies_for_signal,
    resolve_source_for_signal,
    resolve_themes_for_signal,
)

router = APIRouter(prefix="/api/v1/signals", tags=["signals"])


@router.post("", response_model=SignalResponse, status_code=status.HTTP_201_CREATED)
async def create_signal(
    payload: SignalCreateRequest,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
    embed_provider: EmbeddingProvider = Depends(get_embedding_provider),
) -> SignalResponse:
    now = datetime.now(UTC)

    source, effective_label, effective_vantage = await resolve_source_for_signal(
        db,
        owner_user_id=ctx.user.id,
        source_id=payload.source_id,
        source_label=payload.source_label,
        vantage=payload.vantage,
        now=now,
    )
    companies = await resolve_companies_for_signal(
        db,
        owner_user_id=ctx.user.id,
        company_ids=payload.company_ids,
        company_names=payload.company_names,
        now=now,
    )
    themes = await resolve_themes_for_signal(
        db,
        owner_user_id=ctx.user.id,
        theme_ids=payload.theme_ids,
        theme_names=payload.theme_names,
        now=now,
    )

    row = Signal(
        id=uuid4(),
        owner_user_id=ctx.user.id,
        source_id=source.id if source else None,
        body=payload.body,
        source_label=effective_label,
        vantage=effective_vantage,
        claim_type=payload.claim_type,
        reference_period=payload.reference_period,
        ocr_combined_text="",
        local_only=payload.local_only,
        occurred_at=payload.occurred_at or now,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    await db.flush()

    for comp in companies:
        db.add(SignalCompany(signal_id=row.id, company_id=comp.id))
    for theme in themes:
        db.add(SignalTheme(signal_id=row.id, theme_id=theme.id))
    await db.flush()

    await compute_and_set_signal_embedding(
        db, owner_user_id=ctx.user.id, signal=row, provider=embed_provider
    )
    await db.commit()

    related = await find_related_signals(db, owner_user_id=ctx.user.id, signal=row, limit=5)
    hydrated = await hydrate_signals(
        db, owner_user_id=ctx.user.id, signals=[row], related_by_id={row.id: related}
    )
    return hydrated[0]


@router.get("", response_model=list[SignalResponse])
async def list_signals(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    company_id: UUID | None = None,
    theme_id: UUID | None = None,
    source_id: UUID | None = None,
    claim_type: ClaimType | None = None,
    vantage: VantageKind | None = None,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> list[SignalResponse]:
    stmt = select(Signal).where(Signal.owner_user_id == ctx.user.id)
    if source_id is not None:
        stmt = stmt.where(Signal.source_id == source_id)
    if claim_type is not None:
        stmt = stmt.where(Signal.claim_type == claim_type)
    if vantage is not None:
        stmt = stmt.where(Signal.vantage == vantage)
    if company_id is not None:
        stmt = stmt.join(SignalCompany, SignalCompany.signal_id == Signal.id).where(
            SignalCompany.company_id == company_id
        )
    if theme_id is not None:
        stmt = stmt.join(SignalTheme, SignalTheme.signal_id == Signal.id).where(
            SignalTheme.theme_id == theme_id
        )
    signals = list(
        await db.scalars(
            stmt.order_by(Signal.occurred_at.desc(), Signal.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return await hydrate_signals(db, owner_user_id=ctx.user.id, signals=signals)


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
    related = await find_related_signals(db, owner_user_id=ctx.user.id, signal=signal, limit=5)
    hydrated = await hydrate_signals(
        db, owner_user_id=ctx.user.id, signals=[signal], related_by_id={signal.id: related}
    )
    return hydrated[0]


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


@router.put("/{signal_id}/outcome", response_model=SignalOutcomeResponse)
async def upsert_signal_outcome(
    signal_id: UUID,
    payload: SignalOutcomeUpsertRequest,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> SignalOutcomeResponse:
    signal = await db.scalar(
        select(Signal.id).where(Signal.id == signal_id, Signal.owner_user_id == ctx.user.id)
    )
    if signal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Signal not found")

    now = datetime.now(UTC)
    resolved_at = payload.resolved_at or now
    outcome = await db.scalar(
        select(SignalOutcome).where(
            SignalOutcome.signal_id == signal_id,
            SignalOutcome.owner_user_id == ctx.user.id,
        )
    )
    if outcome is None:
        outcome = SignalOutcome(
            signal_id=signal_id,
            owner_user_id=ctx.user.id,
            verdict=payload.verdict,
            notes=payload.notes,
            resolved_at=resolved_at,
            updated_at=now,
        )
        db.add(outcome)
    else:
        outcome.verdict = payload.verdict
        outcome.notes = payload.notes
        outcome.resolved_at = resolved_at
        outcome.updated_at = now

    await db.commit()
    return SignalOutcomeResponse(
        verdict=outcome.verdict,
        notes=outcome.notes,
        resolved_at=outcome.resolved_at,
        updated_at=outcome.updated_at,
    )


@router.delete("/{signal_id}/outcome", status_code=status.HTTP_204_NO_CONTENT)
async def delete_signal_outcome(
    signal_id: UUID,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    deleted = (
        await db.execute(
            delete(SignalOutcome)
            .where(
                SignalOutcome.signal_id == signal_id,
                SignalOutcome.owner_user_id == ctx.user.id,
            )
            .returning(SignalOutcome.signal_id)
        )
    ).scalar_one_or_none()
    if deleted is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Outcome not found")
    await db.commit()
