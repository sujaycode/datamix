from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_admin
from app.core.db import get_db
from app.models.tables import ReferralCode
from app.schemas.admin import (
    CreateReferralRequest,
    CreateReferralResponse,
    ReferralCodeResponse,
)
from app.services import auth as auth_service

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


def _serialize_referral(row: ReferralCode) -> ReferralCodeResponse:
    return ReferralCodeResponse(
        id=row.id,
        code_prefix=row.code_prefix,
        grants_role=row.grants_role,
        max_uses=row.max_uses,
        uses_count=row.uses_count,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
        note=row.note,
        created_at=row.created_at,
    )


@router.post(
    "/referrals",
    response_model=CreateReferralResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_referral(
    payload: CreateReferralRequest,
    ctx: AuthContext = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> CreateReferralResponse:
    row, raw_code = await auth_service.create_referral_code(
        db,
        created_by_user_id=ctx.user.id,
        max_uses=payload.max_uses,
        ttl_hours=payload.ttl_hours,
        grants_role=payload.grants_role,
        note=payload.note,
    )
    base = _serialize_referral(row)
    return CreateReferralResponse(**base.model_dump(), raw_code=raw_code)


@router.get("/referrals", response_model=list[ReferralCodeResponse])
async def list_referrals(
    _ctx: AuthContext = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[ReferralCodeResponse]:
    rows = await db.scalars(select(ReferralCode).order_by(ReferralCode.created_at.desc()))
    return [_serialize_referral(row) for row in rows]


@router.delete("/referrals/{referral_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_referral(
    referral_id: UUID,
    _ctx: AuthContext = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> None:
    row = await db.scalar(select(ReferralCode).where(ReferralCode.id == referral_id))
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Referral code not found"
        )
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        await db.commit()
