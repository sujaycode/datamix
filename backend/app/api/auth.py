from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_auth_context, require_full_session
from app.api.limiter import limiter
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.models.tables import Session, User
from app.schemas.auth import (
    AuthSessionResponse,
    ChangePasswordRequest,
    LoginRequest,
    RecoveryCodesRegenerateResponse,
    RecoveryResetRequest,
    RegisterRequest,
    RegisterResponse,
    SessionInfoResponse,
    UserProfileResponse,
)
from app.services import auth as auth_service

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _set_session_cookie(
    response: Response, raw_token: str, session_obj: Session, settings: Settings
) -> None:
    max_age = max(1, int((session_obj.expires_at - datetime.now(UTC)).total_seconds()))
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
        max_age=max_age,
    )


def _user_profile(user: User) -> UserProfileResponse:
    return UserProfileResponse(
        id=user.id,
        handle=user.handle,
        display_name=user.display_name,
        role=user.role,
        storage_quota_bytes=user.storage_quota_bytes,
        storage_used_bytes=user.storage_used_bytes,
        created_at=user.created_at,
    )


@router.post("/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
async def register(
    request: Request,
    response: Response,
    payload: RegisterRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RegisterResponse:
    user, session_obj, raw_token, recovery_codes = await auth_service.register_user(
        db,
        settings,
        handle=payload.handle,
        display_name=payload.display_name,
        password=payload.password,
        referral_code=payload.referral_code,
        user_agent=request.headers.get("User-Agent"),
    )
    _set_session_cookie(response, raw_token, session_obj, settings)
    return RegisterResponse(
        user=_user_profile(user),
        scope=session_obj.scope,
        csrf_token=session_obj.csrf_token,
        session_id=session_obj.id,
        expires_at=session_obj.expires_at,
        recovery_codes=recovery_codes,
    )


@router.post("/login", response_model=AuthSessionResponse)
@limiter.limit("10/minute")
async def login(
    request: Request,
    response: Response,
    payload: LoginRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthSessionResponse:
    user, session_obj, raw_token = await auth_service.login_user(
        db,
        settings,
        handle=payload.handle,
        password=payload.password,
        user_agent=request.headers.get("User-Agent"),
    )
    _set_session_cookie(response, raw_token, session_obj, settings)
    return AuthSessionResponse(
        user=_user_profile(user),
        scope=session_obj.scope,
        csrf_token=session_obj.csrf_token,
        session_id=session_obj.id,
        expires_at=session_obj.expires_at,
    )


@router.post("/recovery/reset", response_model=AuthSessionResponse)
@limiter.limit("5/minute")
async def recovery_reset(
    request: Request,
    response: Response,
    payload: RecoveryResetRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthSessionResponse:
    user, session_obj, raw_token = await auth_service.reset_password_with_recovery_code(
        db,
        settings,
        handle=payload.handle,
        raw_code=payload.recovery_code,
        new_password=payload.new_password,
        user_agent=request.headers.get("User-Agent"),
    )
    _set_session_cookie(response, raw_token, session_obj, settings)
    return AuthSessionResponse(
        user=_user_profile(user),
        scope=session_obj.scope,
        csrf_token=session_obj.csrf_token,
        session_id=session_obj.id,
        expires_at=session_obj.expires_at,
    )


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("10/minute")
async def change_password(
    request: Request,
    payload: ChangePasswordRequest,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    await auth_service.change_password(
        db,
        user=ctx.user,
        current_session_id=ctx.session.id,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )


@router.get("/me", response_model=AuthSessionResponse)
async def get_me(ctx: AuthContext = Depends(get_auth_context)) -> AuthSessionResponse:
    return AuthSessionResponse(
        user=_user_profile(ctx.user),
        scope=ctx.session.scope,
        csrf_token=ctx.session.csrf_token,
        session_id=ctx.session.id,
        expires_at=ctx.session.expires_at,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    response: Response,
    ctx: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> None:
    ctx.session.revoked_at = datetime.now(UTC)
    await db.commit()
    response.delete_cookie(key=settings.session_cookie_name, path="/")


@router.get("/sessions", response_model=list[SessionInfoResponse])
async def list_sessions(
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> list[SessionInfoResponse]:
    now = datetime.now(UTC)
    rows = await db.scalars(
        select(Session)
        .where(
            Session.user_id == ctx.user.id,
            Session.revoked_at.is_(None),
            Session.expires_at > now,
        )
        .order_by(Session.created_at.desc())
    )
    return [
        SessionInfoResponse(
            id=row.id,
            scope=row.scope,
            user_agent=row.user_agent,
            created_at=row.created_at,
            last_seen_at=row.last_seen_at,
            expires_at=row.expires_at,
            is_current=row.id == ctx.session.id,
        )
        for row in rows
    ]


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_session(
    session_id: UUID,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    target = await db.scalar(
        select(Session).where(Session.id == session_id, Session.user_id == ctx.user.id)
    )
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    target.revoked_at = datetime.now(UTC)
    await db.commit()


@router.post("/recovery/regenerate", response_model=RecoveryCodesRegenerateResponse)
async def regenerate_recovery(
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> RecoveryCodesRegenerateResponse:
    codes = await auth_service.regenerate_recovery_codes(db, user_id=ctx.user.id)
    return RecoveryCodesRegenerateResponse(recovery_codes=codes)
