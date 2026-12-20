import base64
import os
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from webauthn.helpers.exceptions import (
    InvalidAuthenticationResponse,
    InvalidRegistrationResponse,
)

from app.core.config import Settings
from app.core.crypto import (
    generate_opaque_token,
    generate_recovery_codes,
    generate_referral_code,
    hash_referral_code,
    hash_token,
    normalize_code,
    verify_recovery_code,
)
from app.models.tables import (
    RecoveryCode,
    ReferralCode,
    Session,
    User,
    WebAuthnChallenge,
    WebAuthnCredential,
)
from app.services.webauthn import WebAuthnVerifier


def _now() -> datetime:
    return datetime.now(UTC)


def _decode_credential_id(raw_id: str) -> bytes:
    padding = "=" * (-len(raw_id) % 4)
    return base64.urlsafe_b64decode(raw_id + padding)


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


async def _find_usable_referral(db: AsyncSession, raw_code: str, now: datetime) -> ReferralCode:
    code_hash = hash_referral_code(raw_code)
    stmt = select(ReferralCode).where(
        ReferralCode.code_hash == code_hash,
        ReferralCode.revoked_at.is_(None),
        ReferralCode.uses_count < ReferralCode.max_uses,
        or_(ReferralCode.expires_at.is_(None), ReferralCode.expires_at > now),
    )
    referral = await db.scalar(stmt)
    if referral is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid, expired, or exhausted referral code",
        )
    return referral


async def _consume_challenge(
    db: AsyncSession, challenge_id: UUID, expected_purpose: str, now: datetime
) -> WebAuthnChallenge:
    stmt = (
        update(WebAuthnChallenge)
        .where(
            WebAuthnChallenge.id == challenge_id,
            WebAuthnChallenge.purpose == expected_purpose,
            WebAuthnChallenge.consumed_at.is_(None),
            WebAuthnChallenge.expires_at > now,
        )
        .values(consumed_at=now)
        .returning(WebAuthnChallenge)
    )
    result = await db.execute(stmt)
    challenge = result.scalar_one_or_none()
    if challenge is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Challenge is invalid, expired, or already used",
        )
    return challenge


async def _issue_session(
    db: AsyncSession,
    *,
    user_id: UUID,
    scope: str,
    user_agent: str | None,
    settings: Settings,
    now: datetime,
) -> tuple[Session, str]:
    raw_token = generate_opaque_token()
    csrf_token = generate_opaque_token()
    ttl = (
        timedelta(days=settings.session_ttl_days)
        if scope == "full"
        else timedelta(minutes=settings.recovery_session_ttl_minutes)
    )
    session = Session(
        id=uuid4(),
        user_id=user_id,
        token_hash=hash_token(raw_token),
        scope=scope,
        csrf_token=csrf_token,
        user_agent=(user_agent or "")[:255] or None,
        created_at=now,
        last_seen_at=now,
        expires_at=now + ttl,
        revoked_at=None,
    )
    db.add(session)
    return session, raw_token


async def begin_registration(
    db: AsyncSession,
    verifier: WebAuthnVerifier,
    settings: Settings,
    *,
    handle: str,
    display_name: str,
    referral_code: str,
) -> tuple[UUID, dict[str, Any]]:
    now = _now()
    referral = await _find_usable_referral(db, referral_code, now)

    existing = await db.scalar(select(User.id).where(User.handle == handle))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Handle is already taken",
        )

    pending_user_id = uuid4()
    challenge_bytes = os.urandom(32)
    options = verifier.create_registration_options(
        user_id=pending_user_id,
        handle=handle,
        display_name=display_name,
        challenge=challenge_bytes,
        exclude_credential_ids=[],
    )

    row = WebAuthnChallenge(
        id=uuid4(),
        purpose="register",
        challenge=challenge_bytes,
        user_id=None,
        pending_payload={
            "user_id": str(pending_user_id),
            "handle": handle,
            "display_name": display_name,
            "referral_code_id": str(referral.id),
        },
        expires_at=now + timedelta(minutes=settings.challenge_ttl_minutes),
        consumed_at=None,
        created_at=now,
    )
    db.add(row)
    await db.commit()
    return row.id, options


async def complete_registration(
    db: AsyncSession,
    verifier: WebAuthnVerifier,
    settings: Settings,
    *,
    challenge_id: UUID,
    credential: dict[str, Any],
    nickname: str,
    user_agent: str | None,
) -> tuple[User, Session, str, list[str]]:
    now = _now()
    challenge = await _consume_challenge(db, challenge_id, "register", now)
    payload = challenge.pending_payload
    if payload is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed challenge")

    try:
        verified = verifier.verify_registration(
            credential=credential,
            expected_challenge=challenge.challenge,
        )
    except (InvalidRegistrationResponse, ValueError) as exc:
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Passkey registration failed: {exc}",
        ) from exc

    referral_id = UUID(payload["referral_code_id"])
    claim_stmt = (
        update(ReferralCode)
        .where(
            ReferralCode.id == referral_id,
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
            detail="Referral code is no longer valid or has reached its usage limit",
        )

    user = User(
        id=UUID(payload["user_id"]),
        handle=payload["handle"],
        display_name=payload["display_name"],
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

    cred = WebAuthnCredential(
        id=uuid4(),
        user_id=user.id,
        credential_id=verified.credential_id,
        public_key=verified.public_key,
        sign_count=verified.sign_count,
        transports=verified.transports,
        backup_eligible=verified.backup_eligible,
        backup_state=verified.backup_state,
        nickname=nickname.strip() or "Passkey",
        created_at=now,
        last_used_at=now,
    )
    db.add(cred)

    raw_codes: list[str] = []
    for raw_code, prefix, code_hash in generate_recovery_codes(10):
        raw_codes.append(raw_code)
        db.add(
            RecoveryCode(
                id=uuid4(),
                user_id=user.id,
                code_prefix=prefix,
                code_hash=code_hash,
                used_at=None,
                created_at=now,
            )
        )

    session, raw_token = await _issue_session(
        db,
        user_id=user.id,
        scope="full",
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
            detail="Handle or credential is already registered",
        ) from exc

    return user, session, raw_token, raw_codes


async def begin_login(
    db: AsyncSession,
    verifier: WebAuthnVerifier,
    settings: Settings,
    *,
    handle: str | None,
) -> tuple[UUID, dict[str, Any]]:
    now = _now()
    user_id: UUID | None = None
    allow_ids: list[bytes] = []

    if handle is not None:
        user = await db.scalar(select(User).where(User.handle == handle, User.is_active.is_(True)))
        if user is not None:
            user_id = user.id
            rows = await db.scalars(
                select(WebAuthnCredential.credential_id).where(
                    WebAuthnCredential.user_id == user.id
                )
            )
            allow_ids = list(rows)

    challenge_bytes = os.urandom(32)
    options = verifier.create_authentication_options(
        challenge=challenge_bytes,
        allow_credential_ids=allow_ids,
    )

    row = WebAuthnChallenge(
        id=uuid4(),
        purpose="login",
        challenge=challenge_bytes,
        user_id=user_id,
        pending_payload=None,
        expires_at=now + timedelta(minutes=settings.challenge_ttl_minutes),
        consumed_at=None,
        created_at=now,
    )
    db.add(row)
    await db.commit()
    return row.id, options


async def complete_login(
    db: AsyncSession,
    verifier: WebAuthnVerifier,
    settings: Settings,
    *,
    challenge_id: UUID,
    credential: dict[str, Any],
    user_agent: str | None,
) -> tuple[User, Session, str]:
    now = _now()
    challenge = await _consume_challenge(db, challenge_id, "login", now)

    raw_id = credential.get("rawId") or credential.get("id")
    if not isinstance(raw_id, str) or not raw_id:
        await db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing credential id")

    try:
        cred_id_bytes = _decode_credential_id(raw_id)
    except ValueError as exc:
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid credential id encoding"
        ) from exc

    cred = await db.scalar(
        select(WebAuthnCredential).where(WebAuthnCredential.credential_id == cred_id_bytes)
    )
    if cred is None or (challenge.user_id is not None and cred.user_id != challenge.user_id):
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unrecognized passkey",
        )

    user = await db.scalar(select(User).where(User.id == cred.user_id, User.is_active.is_(True)))
    if user is None:
        await db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account is inactive")

    try:
        verified = verifier.verify_authentication(
            credential=credential,
            expected_challenge=challenge.challenge,
            public_key=cred.public_key,
            current_sign_count=cred.sign_count,
        )
    except (InvalidAuthenticationResponse, ValueError) as exc:
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Passkey verification failed: {exc}",
        ) from exc

    cred.sign_count = verified.new_sign_count
    cred.backup_state = verified.backup_state
    cred.last_used_at = now

    session, raw_token = await _issue_session(
        db,
        user_id=user.id,
        scope="full",
        user_agent=user_agent,
        settings=settings,
        now=now,
    )
    await db.commit()
    return user, session, raw_token


async def redeem_recovery_code(
    db: AsyncSession,
    settings: Settings,
    *,
    handle: str,
    raw_code: str,
    user_agent: str | None,
) -> tuple[User, Session, str]:
    now = _now()
    user = await db.scalar(select(User).where(User.handle == handle, User.is_active.is_(True)))
    if user is None:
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

    session, raw_token = await _issue_session(
        db,
        user_id=user.id,
        scope="recovery_rebind",
        user_agent=user_agent,
        settings=settings,
        now=now,
    )
    await db.commit()
    return user, session, raw_token


async def begin_add_passkey(
    db: AsyncSession,
    verifier: WebAuthnVerifier,
    settings: Settings,
    *,
    user: User,
    session_scope: str,
) -> tuple[UUID, dict[str, Any]]:
    now = _now()
    existing_ids = list(
        await db.scalars(
            select(WebAuthnCredential.credential_id).where(WebAuthnCredential.user_id == user.id)
        )
    )
    challenge_bytes = os.urandom(32)
    options = verifier.create_registration_options(
        user_id=user.id,
        handle=user.handle,
        display_name=user.display_name,
        challenge=challenge_bytes,
        exclude_credential_ids=existing_ids,
    )
    purpose = "recovery_rebind" if session_scope == "recovery_rebind" else "add_passkey"
    row = WebAuthnChallenge(
        id=uuid4(),
        purpose=purpose,
        challenge=challenge_bytes,
        user_id=user.id,
        pending_payload=None,
        expires_at=now + timedelta(minutes=settings.challenge_ttl_minutes),
        consumed_at=None,
        created_at=now,
    )
    db.add(row)
    await db.commit()
    return row.id, options


async def complete_add_passkey(
    db: AsyncSession,
    verifier: WebAuthnVerifier,
    settings: Settings,
    *,
    user: User,
    current_session: Session,
    challenge_id: UUID,
    credential: dict[str, Any],
    nickname: str,
    user_agent: str | None,
) -> tuple[WebAuthnCredential, Session, str | None]:
    now = _now()
    expected_purpose = (
        "recovery_rebind" if current_session.scope == "recovery_rebind" else "add_passkey"
    )
    challenge = await _consume_challenge(db, challenge_id, expected_purpose, now)
    if challenge.user_id != user.id:
        await db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Challenge mismatch")

    try:
        verified = verifier.verify_registration(
            credential=credential,
            expected_challenge=challenge.challenge,
        )
    except (InvalidRegistrationResponse, ValueError) as exc:
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Passkey registration failed: {exc}",
        ) from exc

    cred = WebAuthnCredential(
        id=uuid4(),
        user_id=user.id,
        credential_id=verified.credential_id,
        public_key=verified.public_key,
        sign_count=verified.sign_count,
        transports=verified.transports,
        backup_eligible=verified.backup_eligible,
        backup_state=verified.backup_state,
        nickname=nickname.strip() or "Passkey",
        created_at=now,
        last_used_at=now,
    )
    db.add(cred)

    new_session = current_session
    new_raw_token: str | None = None
    if current_session.scope == "recovery_rebind":
        current_session.revoked_at = now
        new_session, new_raw_token = await _issue_session(
            db,
            user_id=user.id,
            scope="full",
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
            detail="Credential is already registered",
        ) from exc

    return cred, new_session, new_raw_token


async def delete_passkey(db: AsyncSession, *, user_id: UUID, passkey_id: UUID) -> None:
    count = await db.scalar(
        select(func.count()).select_from(WebAuthnCredential).where(
            WebAuthnCredential.user_id == user_id
        )
    )
    if count is None or count <= 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot delete your only passkey; enroll another passkey first",
        )
    deleted = (
        await db.execute(
            delete(WebAuthnCredential)
            .where(
                and_(
                    WebAuthnCredential.id == passkey_id,
                    WebAuthnCredential.user_id == user_id,
                )
            )
            .returning(WebAuthnCredential.id)
        )
    ).scalar_one_or_none()
    if deleted is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Passkey not found")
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
