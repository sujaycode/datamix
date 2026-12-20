from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.crypto import (
    generate_opaque_token,
    generate_recovery_codes,
    generate_referral_code,
    hash_password,
    hash_referral_code,
    hash_token,
    normalize_code,
    password_needs_rehash,
    verify_dummy_password,
    verify_password,
    verify_recovery_code,
)
from app.models.tables import RecoveryCode, ReferralCode, Session, User


def _now() -> datetime:
    return datetime.now(UTC)


async def create_referral_code(
    db: AsyncSession,
    *,
    created_by_user_id: UUID | None,
    max_uses: int = 1,
    ttl_hours: int | None = 168,
    grants_role: str = "member",
    note: str | None = None,
) -> tuple[ReferralCode, str]:
    now = _now()
    raw_code, prefix, code_hash = generate_referral_code()
    expires_at = now + timedelta(hours=ttl_hours) if ttl_hours is not None else None
    row = ReferralCode(
        id=uuid4(),
        code_hash=code_hash,
        code_prefix=prefix,
        grants_role=grants_role,
        created_by_user_id=created_by_user_id,
        max_uses=max_uses,
        uses_count=0,
        expires_at=expires_at,
        revoked_at=None,
        note=note,
        created_at=now,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row, raw_code


async def _issue_session(
    db: AsyncSession,
    *,
    user_id: UUID,
    user_agent: str | None,
    settings: Settings,
    now: datetime,
) -> tuple[Session, str]:
    raw_token = generate_opaque_token()
    csrf_token = generate_opaque_token()
    session = Session(
        id=uuid4(),
        user_id=user_id,
        token_hash=hash_token(raw_token),
        scope="full",
        csrf_token=csrf_token,
        user_agent=(user_agent or "")[:255] or None,
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(days=settings.session_ttl_days),
        revoked_at=None,
    )
    db.add(session)
    return session, raw_token


async def register_user(
    db: AsyncSession,
    settings: Settings,
    *,
    handle: str,
    display_name: str,
    password: str,
    referral_code: str,
    user_agent: str | None,
) -> tuple[User, Session, str, list[str]]:
    now = _now()
    existing = await db.scalar(select(User.id).where(User.handle == handle))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Handle is already taken",
        )

    code_hash = hash_referral_code(referral_code)
    claim_stmt = (
        update(ReferralCode)
        .where(
            ReferralCode.code_hash == code_hash,
            ReferralCode.revoked_at.is_(None),
            ReferralCode.uses_count < ReferralCode.max_uses,
            or_(ReferralCode.expires_at.is_(None), ReferralCode.expires_at > now),
        )
        .values(uses_count=ReferralCode.uses_count + 1)
        .returning(ReferralCode)
    )
    claimed_referral = (await db.execute(claim_stmt)).scalar_one_or_none()
    if claimed_referral is None:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid, expired, or exhausted referral code",
        )

    user = User(
        id=uuid4(),
        handle=handle,
        display_name=display_name,
        password_hash=hash_password(password),
        role=claimed_referral.grants_role,
        is_active=True,
        referred_by_code_id=claimed_referral.id,
        storage_quota_bytes=settings.default_user_quota_bytes,
        storage_used_bytes=0,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    await db.flush()

    raw_codes: list[str] = []
    for raw_code, prefix, rc_hash in generate_recovery_codes(10):
        raw_codes.append(raw_code)
        db.add(
            RecoveryCode(
                id=uuid4(),
                user_id=user.id,
                code_prefix=prefix,
                code_hash=rc_hash,
                used_at=None,
                created_at=now,
            )
        )

    session, raw_token = await _issue_session(
        db,
        user_id=user.id,
        user_agent=user_agent,
        settings=settings,
        now=now,
    )

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Handle is already taken",
        ) from exc

    return user, session, raw_token, raw_codes


async def login_user(
    db: AsyncSession,
    settings: Settings,
    *,
    handle: str,
    password: str,
    user_agent: str | None,
) -> tuple[User, Session, str]:
    now = _now()
    user = await db.scalar(select(User).where(User.handle == handle, User.is_active.is_(True)))
    if user is None:
        verify_dummy_password(password)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid handle or password",
        )

    if not verify_password(password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid handle or password",
        )

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
        user.updated_at = now

    session, raw_token = await _issue_session(
        db,
        user_id=user.id,
        user_agent=user_agent,
        settings=settings,
        now=now,
    )
    await db.commit()
    return user, session, raw_token


async def reset_password_with_recovery_code(
    db: AsyncSession,
    settings: Settings,
    *,
    handle: str,
    raw_code: str,
    new_password: str,
    user_agent: str | None,
) -> tuple[User, Session, str]:
    now = _now()
    user = await db.scalar(select(User).where(User.handle == handle, User.is_active.is_(True)))
    if user is None:
        verify_dummy_password(raw_code)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid handle or recovery code",
        )

    normalized = normalize_code(raw_code)
    if len(normalized) < 8:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid handle or recovery code",
        )

    prefix = normalized[:4]
    candidates = list(
        await db.scalars(
            select(RecoveryCode).where(
                RecoveryCode.user_id == user.id,
                RecoveryCode.code_prefix == prefix,
                RecoveryCode.used_at.is_(None),
            )
        )
    )

    matched_id: UUID | None = None
    for candidate in candidates:
        if verify_recovery_code(raw_code, candidate.code_hash):
            matched_id = candidate.id
            break

    if matched_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid handle or recovery code",
        )

    claimed = (
        await db.execute(
            update(RecoveryCode)
            .where(RecoveryCode.id == matched_id, RecoveryCode.used_at.is_(None))
            .values(used_at=now)
            .returning(RecoveryCode.id)
        )
    ).scalar_one_or_none()
    if claimed is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Recovery code already used",
        )

    user.password_hash = hash_password(new_password)
    user.updated_at = now

    # Revoke all pre-existing sessions upon recovery password reset.
    await db.execute(
        update(Session)
        .where(Session.user_id == user.id, Session.revoked_at.is_(None))
        .values(revoked_at=now)
    )

    session, raw_token = await _issue_session(
        db,
        user_id=user.id,
        user_agent=user_agent,
        settings=settings,
        now=now,
    )
    await db.commit()
    return user, session, raw_token


async def change_password(
    db: AsyncSession,
    *,
    user: User,
    current_session_id: UUID,
    current_password: str,
    new_password: str,
) -> None:
    if not verify_password(current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect",
        )

    now = _now()
    user.password_hash = hash_password(new_password)
    user.updated_at = now

    await db.execute(
        update(Session)
        .where(
            Session.user_id == user.id,
            Session.id != current_session_id,
            Session.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    await db.commit()


async def regenerate_recovery_codes(db: AsyncSession, *, user_id: UUID) -> list[str]:
    now = _now()
    await db.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user_id))
    raw_codes: list[str] = []
    for raw_code, prefix, code_hash in generate_recovery_codes(10):
        raw_codes.append(raw_code)
        db.add(
            RecoveryCode(
                id=uuid4(),
                user_id=user_id,
                code_prefix=prefix,
                code_hash=code_hash,
                used_at=None,
                created_at=now,
            )
        )
    await db.commit()
    return raw_codes
