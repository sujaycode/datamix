from datetime import UTC, datetime
from typing import cast
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_full_session
from app.core.db import get_db
from app.models.tables import Company, Signal, Theme, Thesis, ThesisOutcome, ThesisSignal
from app.schemas.theses import (
    AttachThesisSignalRequest,
    ThesisCreateRequest,
    ThesisDetailResponse,
    ThesisOutcomeResponse,
    ThesisOutcomeUpsertRequest,
    ThesisResponse,
    ThesisStatus,
    ThesisUpdateRequest,
)
from app.services.credibility_service import hydrate_theses

router = APIRouter(prefix="/api/v1/theses", tags=["theses"])


async def _validate_optional_links(
    db: AsyncSession,
    *,
    owner_user_id: UUID,
    company_id: UUID | None,
    theme_id: UUID | None,
) -> None:
    if company_id is not None:
        comp = await db.scalar(
            select(Company.id).where(
                Company.id == company_id, Company.owner_user_id == owner_user_id
            )
        )
        if comp is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")
    if theme_id is not None:
        theme = await db.scalar(
            select(Theme.id).where(Theme.id == theme_id, Theme.owner_user_id == owner_user_id)
        )
        if theme is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Theme not found")


@router.get("", response_model=list[ThesisResponse])
async def list_theses(
    thesis_status: ThesisStatus | None = None,
    company_id: UUID | None = None,
    theme_id: UUID | None = None,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> list[ThesisResponse]:
    stmt = select(Thesis).where(Thesis.owner_user_id == ctx.user.id)
    if thesis_status is not None:
        stmt = stmt.where(Thesis.status == thesis_status)
    if company_id is not None:
        stmt = stmt.where(Thesis.company_id == company_id)
    if theme_id is not None:
        stmt = stmt.where(Thesis.theme_id == theme_id)
    rows = list(await db.scalars(stmt.order_by(Thesis.updated_at.desc())))
    hydrated = await hydrate_theses(db, owner_user_id=ctx.user.id, theses=rows)
    return cast(list[ThesisResponse], hydrated)


@router.post("", response_model=ThesisDetailResponse, status_code=status.HTTP_201_CREATED)
async def create_thesis(
    payload: ThesisCreateRequest,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> ThesisDetailResponse:
    await _validate_optional_links(
        db,
        owner_user_id=ctx.user.id,
        company_id=payload.company_id,
        theme_id=payload.theme_id,
    )
    now = datetime.now(UTC)
    row = Thesis(
        id=uuid4(),
        owner_user_id=ctx.user.id,
        title=payload.title,
        summary=payload.summary,
        action=payload.action,
        status=payload.status,
        company_id=payload.company_id,
        theme_id=payload.theme_id,
        initial_confidence=payload.initial_confidence,
        review_at=payload.review_at,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    await db.commit()
    hydrated = await hydrate_theses(
        db, owner_user_id=ctx.user.id, theses=[row], include_evidence=True
    )
    return cast(ThesisDetailResponse, hydrated[0])


@router.get("/{thesis_id}", response_model=ThesisDetailResponse)
async def get_thesis(
    thesis_id: UUID,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> ThesisDetailResponse:
    row = await db.scalar(
        select(Thesis).where(Thesis.id == thesis_id, Thesis.owner_user_id == ctx.user.id)
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thesis not found")
    hydrated = await hydrate_theses(
        db, owner_user_id=ctx.user.id, theses=[row], include_evidence=True
    )
    return cast(ThesisDetailResponse, hydrated[0])


@router.patch("/{thesis_id}", response_model=ThesisDetailResponse)
async def update_thesis(
    thesis_id: UUID,
    payload: ThesisUpdateRequest,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> ThesisDetailResponse:
    row = await db.scalar(
        select(Thesis).where(Thesis.id == thesis_id, Thesis.owner_user_id == ctx.user.id)
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thesis not found")

    await _validate_optional_links(
        db,
        owner_user_id=ctx.user.id,
        company_id=payload.company_id,
        theme_id=payload.theme_id,
    )
    if payload.title is not None:
        row.title = payload.title
    if payload.summary is not None:
        row.summary = payload.summary
    if payload.action is not None:
        row.action = payload.action
    if payload.status is not None:
        row.status = payload.status
    if payload.company_id is not None:
        row.company_id = payload.company_id
    if payload.theme_id is not None:
        row.theme_id = payload.theme_id
    if payload.initial_confidence is not None:
        row.initial_confidence = payload.initial_confidence
    if payload.review_at is not None:
        row.review_at = payload.review_at
    row.updated_at = datetime.now(UTC)

    await db.commit()
    hydrated = await hydrate_theses(
        db, owner_user_id=ctx.user.id, theses=[row], include_evidence=True
    )
    return cast(ThesisDetailResponse, hydrated[0])


@router.delete("/{thesis_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_thesis(
    thesis_id: UUID,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    deleted = (
        await db.execute(
            delete(Thesis)
            .where(Thesis.id == thesis_id, Thesis.owner_user_id == ctx.user.id)
            .returning(Thesis.id)
        )
    ).scalar_one_or_none()
    if deleted is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thesis not found")
    await db.commit()


@router.post("/{thesis_id}/signals", response_model=ThesisDetailResponse)
async def attach_signal_to_thesis(
    thesis_id: UUID,
    payload: AttachThesisSignalRequest,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> ThesisDetailResponse:
    thesis = await db.scalar(
        select(Thesis).where(Thesis.id == thesis_id, Thesis.owner_user_id == ctx.user.id)
    )
    if thesis is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thesis not found")

    signal = await db.scalar(
        select(Signal.id).where(
            Signal.id == payload.signal_id, Signal.owner_user_id == ctx.user.id
        )
    )
    if signal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Signal not found")

    now = datetime.now(UTC)
    existing = await db.scalar(
        select(ThesisSignal).where(
            ThesisSignal.thesis_id == thesis.id,
            ThesisSignal.signal_id == payload.signal_id,
        )
    )
    if existing is None:
        db.add(
            ThesisSignal(
                thesis_id=thesis.id,
                signal_id=payload.signal_id,
                stance=payload.stance,
                note=payload.note.strip() if payload.note else None,
                created_at=now,
            )
        )
    else:
        existing.stance = payload.stance
        existing.note = payload.note.strip() if payload.note else None

    thesis.updated_at = now
    await db.commit()

    hydrated = await hydrate_theses(
        db, owner_user_id=ctx.user.id, theses=[thesis], include_evidence=True
    )
    return cast(ThesisDetailResponse, hydrated[0])


@router.delete("/{thesis_id}/signals/{signal_id}", status_code=status.HTTP_204_NO_CONTENT)
async def detach_signal_from_thesis(
    thesis_id: UUID,
    signal_id: UUID,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    thesis = await db.scalar(
        select(Thesis).where(Thesis.id == thesis_id, Thesis.owner_user_id == ctx.user.id)
    )
    if thesis is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thesis not found")

    deleted = (
        await db.execute(
            delete(ThesisSignal)
            .where(ThesisSignal.thesis_id == thesis.id, ThesisSignal.signal_id == signal_id)
            .returning(ThesisSignal.signal_id)
        )
    ).scalar_one_or_none()
    if deleted is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Signal link not found"
        )
    thesis.updated_at = datetime.now(UTC)
    await db.commit()


@router.put("/{thesis_id}/outcome", response_model=ThesisOutcomeResponse)
async def upsert_thesis_outcome(
    thesis_id: UUID,
    payload: ThesisOutcomeUpsertRequest,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> ThesisOutcomeResponse:
    thesis = await db.scalar(
        select(Thesis).where(Thesis.id == thesis_id, Thesis.owner_user_id == ctx.user.id)
    )
    if thesis is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thesis not found")

    now = datetime.now(UTC)
    resolved_at = payload.resolved_at or now
    outcome = await db.scalar(
        select(ThesisOutcome).where(
            ThesisOutcome.thesis_id == thesis.id,
            ThesisOutcome.owner_user_id == ctx.user.id,
        )
    )
    if outcome is None:
        outcome = ThesisOutcome(
            thesis_id=thesis.id,
            owner_user_id=ctx.user.id,
            verdict=payload.verdict,
            realized_return_pct=payload.realized_return_pct,
            retrospective=payload.retrospective.strip() if payload.retrospective else None,
            resolved_at=resolved_at,
            updated_at=now,
        )
        db.add(outcome)
    else:
        outcome.verdict = payload.verdict
        outcome.realized_return_pct = payload.realized_return_pct
        outcome.retrospective = payload.retrospective.strip() if payload.retrospective else None
        outcome.resolved_at = resolved_at
        outcome.updated_at = now

    if payload.close_thesis:
        thesis.status = "closed"
    thesis.updated_at = now
    await db.commit()

    return ThesisOutcomeResponse(
        verdict=outcome.verdict,
        realized_return_pct=outcome.realized_return_pct,
        retrospective=outcome.retrospective,
        resolved_at=outcome.resolved_at,
        updated_at=outcome.updated_at,
    )


@router.delete("/{thesis_id}/outcome", status_code=status.HTTP_204_NO_CONTENT)
async def delete_thesis_outcome(
    thesis_id: UUID,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    deleted = (
        await db.execute(
            delete(ThesisOutcome)
            .where(
                ThesisOutcome.thesis_id == thesis_id,
                ThesisOutcome.owner_user_id == ctx.user.id,
            )
            .returning(ThesisOutcome.thesis_id)
        )
    ).scalar_one_or_none()
    if deleted is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Outcome not found")
    await db.commit()
