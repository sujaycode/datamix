"""Replace WebAuthn passkeys with Argon2id username+password authentication

Revision ID: 0004_password_auth
Revises: 0003_decisions_credibility
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_password_auth"
down_revision: str | Sequence[str] | None = "0003_decisions_credibility"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("password_hash", sa.Text(), nullable=False, server_default=""),
    )
    op.alter_column("users", "password_hash", server_default=None)

    op.execute("DELETE FROM sessions WHERE scope <> 'full'")
    op.drop_constraint("ck_sessions_scope", "sessions", type_="check")
    op.create_check_constraint("ck_sessions_scope", "sessions", "scope IN ('full')")

    op.drop_table("webauthn_challenges")
    op.drop_table("webauthn_credentials")


def downgrade() -> None:
    op.create_table(
        "webauthn_credentials",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("credential_id", sa.LargeBinary(), nullable=False, unique=True),
        sa.Column("public_key", sa.LargeBinary(), nullable=False),
        sa.Column("sign_count", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("transports", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("backup_eligible", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("backup_state", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("nickname", sa.String(120), nullable=False, server_default="Passkey"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_webauthn_credentials_user_id", "webauthn_credentials", ["user_id"])

    op.create_table(
        "webauthn_challenges",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("purpose", sa.String(32), nullable=False),
        sa.Column("challenge", sa.LargeBinary(), nullable=False, unique=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("pending_payload", postgresql.JSONB(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "purpose IN ('register', 'login', 'add_passkey', 'recovery_rebind')",
            name="ck_webauthn_challenges_purpose",
        ),
    )
    op.create_index("ix_webauthn_challenges_expires_at", "webauthn_challenges", ["expires_at"])

    op.drop_constraint("ck_sessions_scope", "sessions", type_="check")
    op.create_check_constraint(
        "ck_sessions_scope", "sessions", "scope IN ('full', 'recovery_rebind')"
    )
    op.drop_column("users", "password_hash")
