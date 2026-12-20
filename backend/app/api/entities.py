from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_full_session
from app.core.db import get_db
from app.models.tables import Company, Signal, SignalCompany, SignalTheme, Source, Theme
from app.schemas.entities import (
    CompanyCreateRequest,
    CompanyResponse,
    CompanyUpdateRequest,
    SourceCreateRequest,
    SourceResponse,
    SourceUpdateRequest,
    ThemeCreateRequest,
    ThemeResponse,
    ThemeUpdateRequest,
)
from app.schemas.signals import TimelineResponse
from app.services.intel import hydrate_signals, normalize_entity_name

router = APIRouter(prefix="/api/v1", tags=["entities"])


def _serialize_source(row: Source, signal_count: int = 0) -> SourceResponse:
    return SourceResponse(
        id=row.id,
        name=row.name,
        kind=row.kind,
        default_vantage=row.default_vantage,
        bio=row.bio,
        external_links=row.external_links,
        signal_count=signal_count,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _serialize_company(row: Company, signal_count: int = 0) -> CompanyResponse:
    return CompanyResponse(
        id=row.id,
        name=row.name,
        ticker=row.ticker,
        stage=row.stage,
        website=row.website,
        notes=row.notes,
        signal_count=signal_count,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _serialize_theme(row: Theme, signal_count: int = 0) -> ThemeResponse:
    return ThemeResponse(
        id=row.id,
        name=row.name,
        description=row.description,
        signal_count=signal_count,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("/sources", response_model=list[SourceResponse])
async def list_sources(
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> list[SourceResponse]:
    stmt = (
        select(Source, func.count(Signal.id))
        .outerjoin(
            Signal,
            (Signal.source_id == Source.id) & (Signal.owner_user_id == ctx.user.id),
        )
        .where(Source.owner_user_id == ctx.user.id)
        .group_by(Source.id)
        .order_by(Source.name.asc())
    )
    rows = (await db.execute(stmt)).all()
    return [_serialize_source(r[0], int(r[1])) for r in rows]


@router.post("/sources", response_model=SourceResponse, status_code=status.HTTP_201_CREATED)
async def create_source(
    payload: SourceCreateRequest,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> SourceResponse:
    now = datetime.now(UTC)
    row = Source(
        id=uuid4(),
        owner_user_id=ctx.user.id,
        name=payload.name,
        normalized_name=normalize_entity_name(payload.name),
        kind=payload.kind,
        default_vantage=payload.default_vantage,
        bio=payload.bio,
        external_links=payload.external_links,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Source with this name already exists"
        ) from exc
    return _serialize_source(row, 0)


@router.patch("/sources/{source_id}", response_model=SourceResponse)
async def update_source(
    source_id: UUID,
    payload: SourceUpdateRequest,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> SourceResponse:
    row = await db.scalar(
        select(Source).where(Source.id == source_id, Source.owner_user_id == ctx.user.id)
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found")
    if payload.name is not None:
        row.name = payload.name
        row.normalized_name = normalize_entity_name(payload.name)
    if payload.kind is not None:
        row.kind = payload.kind
    if payload.default_vantage is not None:
        row.default_vantage = payload.default_vantage
    if payload.bio is not None:
        row.bio = payload.bio
    if payload.external_links is not None:
        row.external_links = payload.external_links
    row.updated_at = datetime.now(UTC)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Source with this name already exists"
        ) from exc
    count = await db.scalar(
        select(func.count()).select_from(Signal).where(
            Signal.owner_user_id == ctx.user.id, Signal.source_id == row.id
        )
    )
    return _serialize_source(row, int(count or 0))


@router.delete("/sources/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_source(
    source_id: UUID,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    deleted = (
        await db.execute(
            delete(Source)
            .where(Source.id == source_id, Source.owner_user_id == ctx.user.id)
            .returning(Source.id)
        )
    ).scalar_one_or_none()
    if deleted is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found")
    await db.commit()


@router.get("/companies", response_model=list[CompanyResponse])
async def list_companies(
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> list[CompanyResponse]:
    stmt = (
        select(Company, func.count(SignalCompany.signal_id))
        .outerjoin(SignalCompany, SignalCompany.company_id == Company.id)
        .where(Company.owner_user_id == ctx.user.id)
        .group_by(Company.id)
        .order_by(Company.name.asc())
    )
    rows = (await db.execute(stmt)).all()
    return [_serialize_company(r[0], int(r[1])) for r in rows]


@router.post("/companies", response_model=CompanyResponse, status_code=status.HTTP_201_CREATED)
async def create_company(
    payload: CompanyCreateRequest,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> CompanyResponse:
    now = datetime.now(UTC)
    row = Company(
        id=uuid4(),
        owner_user_id=ctx.user.id,
        name=payload.name,
        normalized_name=normalize_entity_name(payload.name),
        ticker=payload.ticker,
        stage=payload.stage,
        website=payload.website,
        notes=payload.notes,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Company with this name already exists"
        ) from exc
    return _serialize_company(row, 0)


@router.patch("/companies/{company_id}", response_model=CompanyResponse)
async def update_company(
    company_id: UUID,
    payload: CompanyUpdateRequest,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> CompanyResponse:
    row = await db.scalar(
        select(Company).where(Company.id == company_id, Company.owner_user_id == ctx.user.id)
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")
    if payload.name is not None:
        row.name = payload.name
        row.normalized_name = normalize_entity_name(payload.name)
    if payload.ticker is not None:
        row.ticker = payload.ticker
    if payload.stage is not None:
        row.stage = payload.stage
    if payload.website is not None:
        row.website = payload.website
    if payload.notes is not None:
        row.notes = payload.notes
    row.updated_at = datetime.now(UTC)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Company with this name already exists"
        ) from exc
    count = await db.scalar(
        select(func.count()).select_from(SignalCompany).where(SignalCompany.company_id == row.id)
    )
    return _serialize_company(row, int(count or 0))


@router.delete("/companies/{company_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_company(
    company_id: UUID,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    deleted = (
        await db.execute(
            delete(Company)
            .where(Company.id == company_id, Company.owner_user_id == ctx.user.id)
            .returning(Company.id)
        )
    ).scalar_one_or_none()
    if deleted is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")
    await db.commit()


@router.get("/themes", response_model=list[ThemeResponse])
async def list_themes(
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> list[ThemeResponse]:
    stmt = (
        select(Theme, func.count(SignalTheme.signal_id))
        .outerjoin(SignalTheme, SignalTheme.theme_id == Theme.id)
        .where(Theme.owner_user_id == ctx.user.id)
        .group_by(Theme.id)
        .order_by(Theme.name.asc())
    )
    rows = (await db.execute(stmt)).all()
    return [_serialize_theme(r[0], int(r[1])) for r in rows]


@router.post("/themes", response_model=ThemeResponse, status_code=status.HTTP_201_CREATED)
async def create_theme(
    payload: ThemeCreateRequest,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> ThemeResponse:
    now = datetime.now(UTC)
    row = Theme(
        id=uuid4(),
        owner_user_id=ctx.user.id,
        name=payload.name,
        normalized_name=normalize_entity_name(payload.name),
        description=payload.description,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Theme with this name already exists"
        ) from exc
    return _serialize_theme(row, 0)


@router.patch("/themes/{theme_id}", response_model=ThemeResponse)
async def update_theme(
    theme_id: UUID,
    payload: ThemeUpdateRequest,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> ThemeResponse:
    row = await db.scalar(
        select(Theme).where(Theme.id == theme_id, Theme.owner_user_id == ctx.user.id)
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Theme not found")
    if payload.name is not None:
        row.name = payload.name
        row.normalized_name = normalize_entity_name(payload.name)
    if payload.description is not None:
        row.description = payload.description
    row.updated_at = datetime.now(UTC)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Theme with this name already exists"
        ) from exc
    count = await db.scalar(
        select(func.count()).select_from(SignalTheme).where(SignalTheme.theme_id == row.id)
    )
    return _serialize_theme(row, int(count or 0))


@router.delete("/themes/{theme_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_theme(
    theme_id: UUID,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    deleted = (
        await db.execute(
            delete(Theme)
            .where(Theme.id == theme_id, Theme.owner_user_id == ctx.user.id)
            .returning(Theme.id)
        )
    ).scalar_one_or_none()
    if deleted is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Theme not found")
    await db.commit()


@router.get("/timelines/companies/{company_id}", response_model=TimelineResponse)
async def company_timeline(
    company_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> TimelineResponse:
    company = await db.scalar(
        select(Company).where(Company.id == company_id, Company.owner_user_id == ctx.user.id)
    )
    if company is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")

    signals = list(
        await db.scalars(
            select(Signal)
            .join(SignalCompany, SignalCompany.signal_id == Signal.id)
            .where(
                Signal.owner_user_id == ctx.user.id,
                SignalCompany.company_id == company.id,
            )
            .order_by(Signal.occurred_at.desc(), Signal.created_at.desc())
            .limit(limit)
        )
    )
    hydrated = await hydrate_signals(db, owner_user_id=ctx.user.id, signals=signals)
    return TimelineResponse(
        entity_type="company",
        entity=_serialize_company(company, len(hydrated)).model_dump(mode="json"),
        signals=hydrated,
    )


@router.get("/timelines/themes/{theme_id}", response_model=TimelineResponse)
async def theme_timeline(
    theme_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> TimelineResponse:
    theme = await db.scalar(
        select(Theme).where(Theme.id == theme_id, Theme.owner_user_id == ctx.user.id)
    )
    if theme is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Theme not found")

    signals = list(
        await db.scalars(
            select(Signal)
            .join(SignalTheme, SignalTheme.signal_id == Signal.id)
            .where(
                Signal.owner_user_id == ctx.user.id,
                SignalTheme.theme_id == theme.id,
            )
            .order_by(Signal.occurred_at.desc(), Signal.created_at.desc())
            .limit(limit)
        )
    )
    hydrated = await hydrate_signals(db, owner_user_id=ctx.user.id, signals=signals)
    return TimelineResponse(
        entity_type="theme",
        entity=_serialize_theme(theme, len(hydrated)).model_dump(mode="json"),
        signals=hydrated,
    )


@router.get("/timelines/sources/{source_id}", response_model=TimelineResponse)
async def source_timeline(
    source_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> TimelineResponse:
    source = await db.scalar(
        select(Source).where(Source.id == source_id, Source.owner_user_id == ctx.user.id)
    )
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found")

    signals = list(
        await db.scalars(
            select(Signal)
            .where(
                Signal.owner_user_id == ctx.user.id,
                Signal.source_id == source.id,
            )
            .order_by(Signal.occurred_at.desc(), Signal.created_at.desc())
            .limit(limit)
        )
    )
    hydrated = await hydrate_signals(db, owner_user_id=ctx.user.id, signals=signals)
    return TimelineResponse(
        entity_type="source",
        entity=_serialize_source(source, len(hydrated)).model_dump(mode="json"),
        signals=hydrated,
    )
