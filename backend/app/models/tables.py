from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'member')", name="ck_users_role"),
        CheckConstraint(
            "storage_used_bytes >= 0 AND storage_used_bytes <= storage_quota_bytes",
            name="ck_users_storage_quota",
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    handle: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="member")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    referred_by_code_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey(
            "referral_codes.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_users_referred_by_code_id",
        ),
        nullable=True,
    )
    storage_quota_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    storage_used_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ReferralCode(Base):
    __tablename__ = "referral_codes"
    __table_args__ = (
        CheckConstraint("grants_role IN ('admin', 'member')", name="ck_referral_grants_role"),
        CheckConstraint("max_uses >= 1", name="ck_referral_max_uses"),
        CheckConstraint(
            "uses_count >= 0 AND uses_count <= max_uses", name="ck_referral_uses_bounds"
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    code_hash: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False, unique=True)
    code_prefix: Mapped[str] = mapped_column(String(12), nullable=False)
    grants_role: Mapped[str] = mapped_column(String(16), nullable=False, default="member")
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    max_uses: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    uses_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class WebAuthnCredential(Base):
    __tablename__ = "webauthn_credentials"
    __table_args__ = (Index("ix_webauthn_credentials_user_id", "user_id"),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    credential_id: Mapped[bytes] = mapped_column(LargeBinary, nullable=False, unique=True)
    public_key: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    sign_count: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    transports: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    backup_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    backup_state: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    nickname: Mapped[str] = mapped_column(String(120), nullable=False, default="Passkey")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WebAuthnChallenge(Base):
    __tablename__ = "webauthn_challenges"
    __table_args__ = (
        CheckConstraint(
            "purpose IN ('register', 'login', 'add_passkey', 'recovery_rebind')",
            name="ck_webauthn_challenges_purpose",
        ),
        Index("ix_webauthn_challenges_expires_at", "expires_at"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)
    challenge: Mapped[bytes] = mapped_column(LargeBinary, nullable=False, unique=True)
    user_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    pending_payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RecoveryCode(Base):
    __tablename__ = "recovery_codes"
    __table_args__ = (Index("ix_recovery_codes_user_prefix", "user_id", "code_prefix"),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    code_prefix: Mapped[str] = mapped_column(String(8), nullable=False)
    code_hash: Mapped[str] = mapped_column(Text, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Session(Base):
    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint("scope IN ('full', 'recovery_rebind')", name="ck_sessions_scope"),
        Index("ix_sessions_user_id", "user_id"),
        Index("ix_sessions_expires_at", "expires_at"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False, unique=True)
    scope: Mapped[str] = mapped_column(String(32), nullable=False, default="full")
    csrf_token: Mapped[str] = mapped_column(String(64), nullable=False)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UserLLMKey(Base):
    __tablename__ = "user_llm_keys"

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    provider: Mapped[str] = mapped_column(String(32), primary_key=True)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    nonce: Mapped[bytes] = mapped_column(LargeBinary(12), nullable=False)
    key_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    key_hint: Mapped[str] = mapped_column(String(32), nullable=False)
    llm_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Source(Base):
    __tablename__ = "sources"
    __table_args__ = (
        UniqueConstraint("owner_user_id", "normalized_name", name="uq_sources_owner_name"),
        CheckConstraint(
            "kind IN ('person', 'publication', 'podcast', 'community', 'self', 'other')",
            name="ck_sources_kind",
        ),
        CheckConstraint(
            "default_vantage IN ("
            "'insider', 'customer', 'investor', 'competitor', 'hearsay', 'self', 'other'"
            ")",
            name="ck_sources_default_vantage",
        ),
        Index("ix_sources_owner_user_id", "owner_user_id"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    owner_user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False, default="person")
    default_vantage: Mapped[str] = mapped_column(String(24), nullable=False, default="other")
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    external_links: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Company(Base):
    __tablename__ = "companies"
    __table_args__ = (
        UniqueConstraint("owner_user_id", "normalized_name", name="uq_companies_owner_name"),
        Index("ix_companies_owner_user_id", "owner_user_id"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    owner_user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(120), nullable=False)
    ticker: Mapped[str | None] = mapped_column(String(24), nullable=True)
    stage: Mapped[str | None] = mapped_column(String(32), nullable=True)
    website: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Theme(Base):
    __tablename__ = "themes"
    __table_args__ = (
        UniqueConstraint("owner_user_id", "normalized_name", name="uq_themes_owner_name"),
        Index("ix_themes_owner_user_id", "owner_user_id"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    owner_user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SignalCompany(Base):
    __tablename__ = "signal_companies"
    __table_args__ = (Index("ix_signal_companies_company_id", "company_id"),)

    signal_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("signals.id", ondelete="CASCADE"), primary_key=True
    )
    company_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True
    )


class SignalTheme(Base):
    __tablename__ = "signal_themes"
    __table_args__ = (Index("ix_signal_themes_theme_id", "theme_id"),)

    signal_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("signals.id", ondelete="CASCADE"), primary_key=True
    )
    theme_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("themes.id", ondelete="CASCADE"), primary_key=True
    )


class Signal(Base):
    __tablename__ = "signals"
    __table_args__ = (
        CheckConstraint(
            "vantage IN ("
            "'insider', 'customer', 'investor', 'competitor', 'hearsay', 'self', 'other'"
            ")",
            name="ck_signals_vantage",
        ),
        CheckConstraint(
            "claim_type IN ('fact', 'opinion', 'prediction', 'rumor', 'observation')",
            name="ck_signals_claim_type",
        ),
        Index("ix_signals_owner_occurred", "owner_user_id", "occurred_at", "created_at"),
        Index("ix_signals_source_id", "source_id"),
        Index("ix_signals_search_tsv", "search_tsv", postgresql_using="gin"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    owner_user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    source_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("sources.id", ondelete="SET NULL"), nullable=True
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    source_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    vantage: Mapped[str] = mapped_column(String(24), nullable=False, default="other")
    claim_type: Mapped[str] = mapped_column(String(24), nullable=False, default="observation")
    reference_period: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ocr_combined_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    search_tsv: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed(
            "to_tsvector('english', coalesce(body, '') || ' ' || "
            "coalesce(source_label, '') || ' ' || coalesce(reference_period, '') || ' ' || "
            "coalesce(ocr_combined_text, ''))",
            persisted=True,
        ),
        nullable=True,
    )
    embedding: Mapped[list[float] | None] = mapped_column(Vector(384), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    local_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Attachment(Base):
    __tablename__ = "attachments"
    __table_args__ = (
        CheckConstraint("size_bytes > 0", name="ck_attachments_size_positive"),
        CheckConstraint(
            "ocr_status IN ('pending', 'done', 'failed', 'skipped')",
            name="ck_attachments_ocr_status",
        ),
        Index("ix_attachments_owner_signal", "owner_user_id", "signal_id"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    owner_user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    signal_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("signals.id", ondelete="CASCADE"), nullable=False
    )
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    media_type: Mapped[str] = mapped_column(String(32), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    ocr_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    ocr_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    ocr_error: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SignalOutcome(Base):
    __tablename__ = "signal_outcomes"
    __table_args__ = (
        CheckConstraint(
            "verdict IN ('confirmed', 'partially_true', 'refuted', 'inconclusive')",
            name="ck_signal_outcomes_verdict",
        ),
        Index("ix_signal_outcomes_owner", "owner_user_id"),
    )

    signal_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("signals.id", ondelete="CASCADE"), primary_key=True
    )
    owner_user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    verdict: Mapped[str] = mapped_column(String(24), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Thesis(Base):
    __tablename__ = "theses"
    __table_args__ = (
        CheckConstraint(
            "action IN ('invest', 'pass', 'watch', 'reduce', 'exit', 'other')",
            name="ck_theses_action",
        ),
        CheckConstraint("status IN ('open', 'active', 'closed')", name="ck_theses_status"),
        CheckConstraint(
            "initial_confidence >= 0.0 AND initial_confidence <= 1.0",
            name="ck_theses_initial_confidence",
        ),
        Index("ix_theses_owner_status", "owner_user_id", "status"),
        Index("ix_theses_company_id", "company_id"),
        Index("ix_theses_theme_id", "theme_id"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    owner_user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    action: Mapped[str] = mapped_column(String(24), nullable=False, default="watch")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open")
    company_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True
    )
    theme_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("themes.id", ondelete="SET NULL"), nullable=True
    )
    initial_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    review_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ThesisSignal(Base):
    __tablename__ = "thesis_signals"
    __table_args__ = (
        CheckConstraint(
            "stance IN ('supports', 'contradicts', 'context')",
            name="ck_thesis_signals_stance",
        ),
        Index("ix_thesis_signals_signal_id", "signal_id"),
    )

    thesis_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("theses.id", ondelete="CASCADE"), primary_key=True
    )
    signal_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("signals.id", ondelete="CASCADE"), primary_key=True
    )
    stance: Mapped[str] = mapped_column(String(16), nullable=False, default="supports")
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ThesisOutcome(Base):
    __tablename__ = "thesis_outcomes"
    __table_args__ = (
        CheckConstraint(
            "verdict IN ('correct', 'partially_correct', 'incorrect', 'inconclusive')",
            name="ck_thesis_outcomes_verdict",
        ),
        Index("ix_thesis_outcomes_owner", "owner_user_id"),
    )

    thesis_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("theses.id", ondelete="CASCADE"), primary_key=True
    )
    owner_user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    verdict: Mapped[str] = mapped_column(String(24), nullable=False)
    realized_return_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    retrospective: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
