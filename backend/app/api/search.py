from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_embedding_provider, require_full_session
from app.core.db import get_db
from app.ml.embeddings import EmbeddingProvider
from app.schemas.entities import ClaimType, VantageKind
from app.schemas.signals import HybridSearchResponse
from app.services.intel import hybrid_search_signals

router = APIRouter(prefix="/api/v1/search", tags=["search"])


@router.get("", response_model=HybridSearchResponse)
async def search_signals(
    q: str = Query(min_length=1, max_length=500),
    company_id: UUID | None = None,
    theme_id: UUID | None = None,
    source_id: UUID | None = None,
    claim_type: ClaimType | None = None,
    vantage: VantageKind | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
    embed_provider: EmbeddingProvider = Depends(get_embedding_provider),
) -> HybridSearchResponse:
    hits = await hybrid_search_signals(
        db,
        owner_user_id=ctx.user.id,
        provider=embed_provider,
        query=q,
        company_id=company_id,
        theme_id=theme_id,
        source_id=source_id,
        claim_type=claim_type,
        vantage=vantage,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
    )
    return HybridSearchResponse(query=q, results=hits)
