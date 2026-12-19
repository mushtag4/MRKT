"""add fx_rate_snapshots and fx_transaction_links tables (Phase 12)

Revision ID: b4d2e8f1c903
Revises: a91c2e4b7d01
Create Date: 2026-12-19 17:42:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b4d2e8f1c903"
down_revision: str | None = "a91c2e4b7d01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "fx_rate_snapshots",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("rate_type", sa.String(length=32), nullable=False),
        sa.Column("rate_value", sa.Numeric(precision=18, scale=9), nullable=False),
        sa.Column("base_currency", sa.String(length=16), nullable=False),
        sa.Column("quote_currency", sa.String(length=16), nullable=False),
        sa.Column("region", sa.String(length=32), nullable=True),
        sa.Column("currency_variant", sa.String(length=32), nullable=True),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("source_reference", sa.Text(), nullable=True),
        sa.Column("quoted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "status",
            sa.String(length=24),
            nullable=False,
            server_default=sa.text("'PENDING'"),
        ),
        sa.Column("supersedes_snapshot_id", sa.BigInteger(), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("approved_by", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.CheckConstraint(
            "rate_type IN ('OFFICIAL_RATE', 'MARKET_RATE')",
            name="ck_fx_snapshots_rate_type",
        ),
        sa.CheckConstraint("rate_value > 0", name="ck_fx_snapshots_rate_positive"),
        sa.CheckConstraint(
            "base_currency <> quote_currency",
            name="ck_fx_snapshots_pair_distinct",
        ),
        sa.CheckConstraint(
            "region IS NULL OR region IN ('SANA_A', 'ADEN')",
            name="ck_fx_snapshots_region_valid",
        ),
        sa.CheckConstraint(
            "NOT (rate_type = 'MARKET_RATE' AND (base_currency = 'YER' OR quote_currency = 'YER') AND region IS NULL)",
            name="ck_fx_snapshots_yer_market_region_required",
        ),
        sa.CheckConstraint(
            "currency_variant IS NULL OR currency_variant IN ('OLD_NOTES', 'NEW_NOTES')",
            name="ck_fx_snapshots_variant_valid",
        ),
        sa.CheckConstraint(
            "expires_at IS NULL OR expires_at > effective_from",
            name="ck_fx_snapshots_window_valid",
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'APPROVED', 'ACTIVE', 'REJECTED', 'EXPIRED', 'SUPERSEDED')",
            name="ck_fx_snapshots_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["supersedes_snapshot_id"],
            ["fx_rate_snapshots.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["approved_by"],
            ["users.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_fx_snapshots_lookup",
        "fx_rate_snapshots",
        [
            "rate_type",
            "base_currency",
            "quote_currency",
            "region",
            "currency_variant",
            "status",
            "effective_from",
        ],
    )
    op.create_index(
        "ix_fx_snapshots_supersedes",
        "fx_rate_snapshots",
        ["supersedes_snapshot_id"],
    )

    op.create_table(
        "fx_transaction_links",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("snapshot_id", sa.BigInteger(), nullable=False),
        sa.Column("transaction_id", sa.BigInteger(), nullable=False),
        sa.Column("transaction_type", sa.String(length=32), nullable=False),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column(
            "linked_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.CheckConstraint(
            "transaction_type IN ('DRY_RUN', 'PURCHASE', 'TRANSFER', 'LEDGER')",
            name="ck_fx_tx_links_type_valid",
        ),
        sa.CheckConstraint(
            "purpose IN ('COMPARISON', 'COST', 'ROI', 'SETTLEMENT')",
            name="ck_fx_tx_links_purpose_valid",
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["fx_rate_snapshots.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "transaction_type",
            "transaction_id",
            "purpose",
            name="uq_fx_tx_links_tx_purpose",
        ),
    )
    op.create_index(
        "ix_fx_tx_links_snapshot_id",
        "fx_transaction_links",
        ["snapshot_id"],
    )
    op.create_index(
        "ix_fx_tx_links_tx_ref",
        "fx_transaction_links",
        ["transaction_type", "transaction_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_fx_tx_links_tx_ref", table_name="fx_transaction_links")
    op.drop_index("ix_fx_tx_links_snapshot_id", table_name="fx_transaction_links")
    op.drop_table("fx_transaction_links")
    op.drop_index("ix_fx_snapshots_supersedes", table_name="fx_rate_snapshots")
    op.drop_index("ix_fx_snapshots_lookup", table_name="fx_rate_snapshots")
    op.drop_table("fx_rate_snapshots")
