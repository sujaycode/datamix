"""Milestone 2: entities (sources, companies, themes), provenance, pgvector & tsvector search

Revision ID: 0002_intel_graph
Revises: 0001_initial
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0002_intel_graph"
down_revision: str | Sequence[str] | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sources",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("normalized_name", sa.String(120), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False, server_default="person"),
        sa.Column("default_vantage", sa.String(24), nullable=False, server_default="other"),
        sa.Column("bio", sa.Text(), nullable=True),
        sa.Column("external_links", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_user_id", "normalized_name", name="uq_sources_owner_name"),
        sa.CheckConstraint(
            "kind IN ('person', 'publication', 'podcast', 'community', 'self', 'other')",
            name="ck_sources_kind",
        ),
        sa.CheckConstraint(
            "default_vantage IN ("
            "'insider', 'customer', 'investor', 'competitor', 'hearsay', 'self', 'other'"
            ")",
            name="ck_sources_default_vantage",
        ),
    )
    op.create_index("ix_sources_owner_user_id", "sources", ["owner_user_id"])

    op.create_table(
        "companies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("normalized_name", sa.String(120), nullable=False),
        sa.Column("ticker", sa.String(24), nullable=True),
        sa.Column("stage", sa.String(32), nullable=True),
        sa.Column("website", sa.String(255), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_user_id", "normalized_name", name="uq_companies_owner_name"),
    )
    op.create_index("ix_companies_owner_user_id", "companies", ["owner_user_id"])

    op.create_table(
        "themes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("normalized_name", sa.String(120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_user_id", "normalized_name", name="uq_themes_owner_name"),
    )
    op.create_index("ix_themes_owner_user_id", "themes", ["owner_user_id"])

    op.create_table(
        "signal_companies",
        sa.Column(
            "signal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("signals.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )
    op.create_index("ix_signal_companies_company_id", "signal_companies", ["company_id"])

    op.create_table(
        "signal_themes",
        sa.Column(
            "signal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("signals.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "theme_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("themes.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )
    op.create_index("ix_signal_themes_theme_id", "signal_themes", ["theme_id"])

    op.add_column(
        "signals",
        sa.Column(
            "source_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("sources.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "signals",
        sa.Column("vantage", sa.String(24), nullable=False, server_default="other"),
    )
    op.add_column(
        "signals",
        sa.Column("claim_type", sa.String(24), nullable=False, server_default="observation"),
    )
    op.add_column(
        "signals",
        sa.Column("reference_period", sa.String(64), nullable=True),
    )
    op.add_column(
        "signals",
        sa.Column("ocr_combined_text", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "signals",
        sa.Column(
            "search_tsv",
            postgresql.TSVECTOR(),
            sa.Computed(
                "to_tsvector('english', coalesce(body, '') || ' ' || "
                "coalesce(source_label, '') || ' ' || coalesce(reference_period, '') || ' ' || "
                "coalesce(ocr_combined_text, ''))",
                persisted=True,
            ),
            nullable=True,
        ),
    )
    op.add_column("signals", sa.Column("embedding", Vector(384), nullable=True))
    op.add_column("signals", sa.Column("embedding_model", sa.String(64), nullable=True))

    op.create_check_constraint(
        "ck_signals_vantage",
        "signals",
        "vantage IN ('insider', 'customer', 'investor', 'competitor', 'hearsay', 'self', 'other')",
    )
    op.create_check_constraint(
        "ck_signals_claim_type",
        "signals",
        "claim_type IN ('fact', 'opinion', 'prediction', 'rumor', 'observation')",
    )
    op.create_index("ix_signals_source_id", "signals", ["source_id"])
    op.create_index("ix_signals_search_tsv", "signals", ["search_tsv"], postgresql_using="gin")
    op.execute(
        "CREATE INDEX ix_signals_embedding_hnsw ON signals "
        "USING hnsw (embedding vector_cosine_ops)"
    )

    op.add_column("attachments", sa.Column("ocr_text", sa.Text(), nullable=True))
    op.add_column("attachments", sa.Column("ocr_error", sa.String(255), nullable=True))


def downgrade() -> None:
    op.drop_column("attachments", "ocr_error")
    op.drop_column("attachments", "ocr_text")

    op.drop_index("ix_signals_embedding_hnsw", table_name="signals")
    op.drop_index("ix_signals_search_tsv", table_name="signals")
    op.drop_index("ix_signals_source_id", table_name="signals")
    op.drop_constraint("ck_signals_claim_type", "signals", type_="check")
    op.drop_constraint("ck_signals_vantage", "signals", type_="check")
    op.drop_column("signals", "embedding_model")
    op.drop_column("signals", "embedding")
    op.drop_column("signals", "search_tsv")
    op.drop_column("signals", "ocr_combined_text")
    op.drop_column("signals", "reference_period")
    op.drop_column("signals", "claim_type")
    op.drop_column("signals", "vantage")
    op.drop_column("signals", "source_id")

    op.drop_table("signal_themes")
    op.drop_table("signal_companies")
    op.drop_table("themes")
    op.drop_table("companies")
    op.drop_table("sources")
