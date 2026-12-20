from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    AuthContext,
    get_auth_context,
    get_webauthn_verifier,
    require_full_session,
)
from app.api.limiter import limiter
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.models.tables import Session, User, WebAuthnCredential
from app.schemas.auth import (
    AddPasskeyVerifyRequest,
    AuthSessionResponse,
    ChallengeOptionsResponse,
    LoginOptionsRequest,
    LoginVerifyRequest,
    PasskeyResponse,
    RecoveryCodesRegenerateResponse,
    RecoveryRedeemRequest,
    RegisterOptionsRequest,
    RegisterVerifyRequest,
    RegisterVerifyResponse,
    SessionInfoResponse,
    UserProfileResponse,
)
from app.services import auth as auth_service
from app.services.webauthn import WebAuthnVerifier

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


@router.post("/register/options", response_model=ChallengeOptionsResponse)
@limiter.limit("10/minute")
async def register_options(
    request: Request,
    payload: RegisterOptionsRequest,
    db: AsyncSession = Depends(get_db),
    verifier: WebAuthnVerifier = Depends(get_webauthn_verifier),
    settings: Settings = Depends(get_settings),
) -> ChallengeOptionsResponse:
    challenge_id, options = await auth_service.begin_registration(
        db,
        verifier,
        settings,
        handle=payload.handle,
        display_name=payload.display_name,
        referral_code=payload.referral_code,
    )
    return ChallengeOptionsResponse(challenge_id=challenge_id, options=options)


@router.post("/register/verify", response_model=RegisterVerifyResponse)
@limiter.limit("10/minute")
async def register_verify(
    request: Request,
    response: Response,
    payload: RegisterVerifyRequest,
    db: AsyncSession = Depends(get_db),
    verifier: WebAuthnVerifier = Depends(get_webauthn_verifier),
    settings: Settings = Depends(get_settings),
) -> RegisterVerifyResponse:
    user, session_obj, raw_token, recovery_codes = await auth_service.complete_registration(
        db,
        verifier,
        settings,
        challenge_id=payload.challenge_id,
        credential=payload.credential,
        nickname=payload.nickname,
        user_agent=request.headers.get("User-Agent"),
    )
    _set_session_cookie(response, raw_token, session_obj, settings)
    return RegisterVerifyResponse(
        user=_user_profile(user),
        scope=session_obj.scope,
        csrf_token=session_obj.csrf_token,
        session_id=session_obj.id,
        expires_at=session_obj.expires_at,
        recovery_codes=recovery_codes,
    )


@router.post("/login/options", response_model=ChallengeOptionsResponse)
@limiter.limit("20/minute")
async def login_options(
    request: Request,
    payload: LoginOptionsRequest,
    db: AsyncSession = Depends(get_db),
    verifier: WebAuthnVerifier = Depends(get_webauthn_verifier),
    settings: Settings = Depends(get_settings),
) -> ChallengeOptionsResponse:
    challenge_id, options = await auth_service.begin_login(
        db, verifier, settings, handle=payload.handle
    )
    return ChallengeOptionsResponse(challenge_id=challenge_id, options=options)


@router.post("/login/verify", response_model=AuthSessionResponse)
@limiter.limit("20/minute")
async def login_verify(
    request: Request,
    response: Response,
    payload: LoginVerifyRequest,
    db: AsyncSession = Depends(get_db),
    verifier: WebAuthnVerifier = Depends(get_webauthn_verifier),
    settings: Settings = Depends(get_settings),
) -> AuthSessionResponse:
    user, session_obj, raw_token = await auth_service.complete_login(
        db,
        verifier,
        settings,
        challenge_id=payload.challenge_id,
        credential=payload.credential,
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


@router.post("/recovery/redeem", response_model=AuthSessionResponse)
@limiter.limit("5/minute")
async def recovery_redeem(
    request: Request,
    response: Response,
    payload: RecoveryRedeemRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthSessionResponse:
    user, session_obj, raw_token = await auth_service.redeem_recovery_code(
        db,
        settings,
        handle=payload.handle,
        raw_code=payload.recovery_code,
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


@router.get("/passkeys", response_model=list[PasskeyResponse])
async def list_passkeys(
    ctx: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
) -> list[PasskeyResponse]:
    rows = await db.scalars(
        select(WebAuthnCredential)
        .where(WebAuthnCredential.user_id == ctx.user.id)
        .order_by(WebAuthnCredential.created_at.desc())
    )
    return [
        PasskeyResponse(
            id=row.id,
            nickname=row.nickname,
            transports=row.transports,
            backup_eligible=row.backup_eligible,
            backup_state=row.backup_state,
            created_at=row.created_at,
            last_used_at=row.last_used_at,
        )
        for row in rows
    ]


@router.post("/passkeys/options", response_model=ChallengeOptionsResponse)
async def add_passkey_options(
    ctx: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
    verifier: WebAuthnVerifier = Depends(get_webauthn_verifier),
    settings: Settings = Depends(get_settings),
) -> ChallengeOptionsResponse:
    challenge_id, options = await auth_service.begin_add_passkey(
        db, verifier, settings, user=ctx.user, session_scope=ctx.session.scope
    )
    return ChallengeOptionsResponse(challenge_id=challenge_id, options=options)


@router.post("/passkeys/verify", response_model=AuthSessionResponse)
async def add_passkey_verify(
    request: Request,
    response: Response,
    payload: AddPasskeyVerifyRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
    verifier: WebAuthnVerifier = Depends(get_webauthn_verifier),
    settings: Settings = Depends(get_settings),
) -> AuthSessionResponse:
    _, new_session, new_raw_token = await auth_service.complete_add_passkey(
        db,
        verifier,
        settings,
        user=ctx.user,
        current_session=ctx.session,
        challenge_id=payload.challenge_id,
        credential=payload.credential,
        nickname=payload.nickname,
        user_agent=request.headers.get("User-Agent"),
    )
    if new_raw_token is not None:
        _set_session_cookie(response, new_raw_token, new_session, settings)
    return AuthSessionResponse(
        user=_user_profile(ctx.user),
        scope=new_session.scope,
        csrf_token=new_session.csrf_token,
        session_id=new_session.id,
        expires_at=new_session.expires_at,
    )


@router.delete("/passkeys/{passkey_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_passkey(
    passkey_id: UUID,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    await auth_service.delete_passkey(db, user_id=ctx.user.id, passkey_id=passkey_id)


@router.post("/recovery/regenerate", response_model=RecoveryCodesRegenerateResponse)
async def regenerate_recovery(
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
) -> RecoveryCodesRegenerateResponse:
    codes = await auth_service.regenerate_recovery_codes(db, user_id=ctx.user.id)
    return RecoveryCodesRegenerateResponse(recovery_codes=codes)
