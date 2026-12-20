from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_full_session
from app.core.db import get_db
from app.schemas.theses import (
    CalibrationAnalyticsResponse,
    CredibilityMatrixResponse,
    EntityGraphResponse,
)
from app.services.credibility_service import (
    build_calibration_analytics,
    build_credibility_matrix,
    build_entity_graph,
)

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


@router.get("/credibility-matrix", response_model=CredibilityMatrixResponse)
async def credibility_matrix(
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> CredibilityMatrixResponse:
    return await build_credibility_matrix(db, owner_user_id=ctx.user.id)


@router.get("/calibration", response_model=CalibrationAnalyticsResponse)
async def calibration_analytics(
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> CalibrationAnalyticsResponse:
    return await build_calibration_analytics(db, owner_user_id=ctx.user.id)


@router.get("/graph", response_model=EntityGraphResponse)
async def entity_graph(
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> EntityGraphResponse:
    return await build_entity_graph(db, owner_user_id=ctx.user.id)
