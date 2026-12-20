from datetime import UTC, datetime

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_full_session
from app.core.config import Settings, get_settings
from app.core.crypto import decrypt_secret, encrypt_secret, llm_key_aad, mask_api_key
from app.core.db import get_db
from app.models.tables import UserLLMKey
from app.schemas.settings import (
    LLMSettingsResponse,
    LLMSettingsUpdateRequest,
    LLMTestResponse,
)

router = APIRouter(prefix="/api/v1/settings", tags=["settings"])

_PROVIDER = "deepseek"


@router.get("/llm", response_model=LLMSettingsResponse)
async def get_llm_settings(
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> LLMSettingsResponse:
    row = await db.scalar(
        select(UserLLMKey).where(
            UserLLMKey.user_id == ctx.user.id,
            UserLLMKey.provider == _PROVIDER,
        )
    )
    if row is None:
        return LLMSettingsResponse(provider=_PROVIDER, configured=False)
    return LLMSettingsResponse(
        provider=row.provider,
        configured=True,
        key_hint=row.key_hint,
        llm_enabled=row.llm_enabled,
        updated_at=row.updated_at,
    )


@router.put("/llm", response_model=LLMSettingsResponse)
async def update_llm_settings(
    payload: LLMSettingsUpdateRequest,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LLMSettingsResponse:
    now = datetime.now(UTC)
    row = await db.scalar(
        select(UserLLMKey).where(
            UserLLMKey.user_id == ctx.user.id,
            UserLLMKey.provider == _PROVIDER,
        )
    )

    if payload.api_key is not None:
        aad = llm_key_aad(ctx.user.id, _PROVIDER)
        ciphertext, nonce = encrypt_secret(payload.api_key, aad, settings.master_key_bytes)
        hint = mask_api_key(payload.api_key)
        if row is None:
            row = UserLLMKey(
                user_id=ctx.user.id,
                provider=_PROVIDER,
                ciphertext=ciphertext,
                nonce=nonce,
                key_version=1,
                key_hint=hint,
                llm_enabled=payload.llm_enabled,
                updated_at=now,
            )
            db.add(row)
        else:
            row.ciphertext = ciphertext
            row.nonce = nonce
            row.key_hint = hint
            row.llm_enabled = payload.llm_enabled
            row.updated_at = now
    else:
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide an API key before enabling DeepSeek",
            )
        row.llm_enabled = payload.llm_enabled
        row.updated_at = now

    await db.commit()
    return LLMSettingsResponse(
        provider=row.provider,
        configured=True,
        key_hint=row.key_hint,
        llm_enabled=row.llm_enabled,
        updated_at=row.updated_at,
    )


@router.delete("/llm", status_code=status.HTTP_204_NO_CONTENT)
async def delete_llm_settings(
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    await db.execute(
        delete(UserLLMKey).where(
            UserLLMKey.user_id == ctx.user.id,
            UserLLMKey.provider == _PROVIDER,
        )
    )
    await db.commit()


@router.post("/llm/test", response_model=LLMTestResponse)
async def test_llm_key(
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LLMTestResponse:
    row = await db.scalar(
        select(UserLLMKey).where(
            UserLLMKey.user_id == ctx.user.id,
            UserLLMKey.provider == _PROVIDER,
        )
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No DeepSeek API key configured",
        )

    aad = llm_key_aad(ctx.user.id, _PROVIDER)
    api_key = decrypt_secret(row.ciphertext, row.nonce, aad, settings.master_key_bytes)

    url = f"{settings.deepseek_base_url.rstrip('/')}/models"
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(url, headers={"Authorization": f"Bearer {api_key}"})
    except httpx.HTTPError:
        return LLMTestResponse(ok=False, detail="Could not reach DeepSeek API")

    if resp.status_code == 200:
        return LLMTestResponse(ok=True, detail="DeepSeek API key verified")
    if resp.status_code in (401, 403):
        return LLMTestResponse(ok=False, detail="DeepSeek rejected the API key")
    return LLMTestResponse(ok=False, detail=f"DeepSeek returned HTTP {resp.status_code}")
