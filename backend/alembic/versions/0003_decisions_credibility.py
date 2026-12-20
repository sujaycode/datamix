"""Milestone 3: signal outcomes, theses/decisions ledger, and thesis outcomes

Revision ID: 0003_decisions_credibility
Revises: 0002_intel_graph
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_decisions_credibility"
down_revision: str | Sequence[str] | None = "0002_intel_graph"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "signal_outcomes",
        sa.Column(
            "signal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("signals.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("verdict", sa.String(24), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "verdict IN ('confirmed', 'partially_true', 'refuted', 'inconclusive')",
            name="ck_signal_outcomes_verdict",
        ),
    )
    op.create_index("ix_signal_outcomes_owner", "signal_outcomes", ["owner_user_id"])

    op.create_table(
        "theses",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("action", sa.String(24), nullable=False, server_default="watch"),
        sa.Column("status", sa.String(24), nullable=False, server_default="open"),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "theme_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("themes.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("initial_confidence", sa.Float(), nullable=False, server_default="0.5"),
        sa.Column("review_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "action IN ('invest', 'pass', 'watch', 'reduce', 'exit', 'other')",
            name="ck_theses_action",
        ),
        sa.CheckConstraint("status IN ('open', 'active', 'closed')", name="ck_theses_status"),
        sa.CheckConstraint(
            "initial_confidence >= 0.0 AND initial_confidence <= 1.0",
            name="ck_theses_initial_confidence",
        ),
    )
    op.create_index("ix_theses_owner_status", "theses", ["owner_user_id", "status"])
    op.create_index("ix_theses_company_id", "theses", ["company_id"])
    op.create_index("ix_theses_theme_id", "theses", ["theme_id"])

    op.create_table(
        "thesis_signals",
        sa.Column(
            "thesis_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("theses.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "signal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("signals.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("stance", sa.String(16), nullable=False, server_default="supports"),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "stance IN ('supports', 'contradicts', 'context')",
            name="ck_thesis_signals_stance",
        ),
    )
    op.create_index("ix_thesis_signals_signal_id", "thesis_signals", ["signal_id"])

    op.create_table(
        "thesis_outcomes",
        sa.Column(
            "thesis_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("theses.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("verdict", sa.String(24), nullable=False),
        sa.Column("realized_return_pct", sa.Float(), nullable=True),
        sa.Column("retrospective", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "verdict IN ('correct', 'partially_correct', 'incorrect', 'inconclusive')",
            name="ck_thesis_outcomes_verdict",
        ),
    )
    op.create_index("ix_thesis_outcomes_owner", "thesis_outcomes", ["owner_user_id"])


def downgrade() -> None:
    op.drop_table("thesis_outcomes")
    op.drop_table("thesis_signals")
    op.drop_table("theses")
    op.drop_table("signal_outcomes")
