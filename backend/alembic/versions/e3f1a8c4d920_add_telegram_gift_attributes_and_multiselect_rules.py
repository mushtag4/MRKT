"""Add Telegram native gift attributes, emoji/ID metadata, and multi-select rule criteria.

Revision ID: e3f1a8c4d920
Revises: d9a4c3e2b810
Create Date: 2026-12-20 03:35:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "e3f1a8c4d920"
down_revision: str | None = "d9a4c3e2b810"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("gift_collections", sa.Column("telegram_gift_id", sa.BigInteger(), nullable=True))
    op.add_column("gift_collections", sa.Column("telegram_emoji", sa.String(length=32), nullable=True))
    op.create_index("ix_gift_collections_telegram_gift_id", "gift_collections", ["telegram_gift_id"])

    op.add_column("market_listings", sa.Column("telegram_attributes_json", sa.Text(), nullable=True))
    op.add_column("buy_rules", sa.Column("criteria_json", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("buy_rules", "criteria_json")
    op.drop_column("market_listings", "telegram_attributes_json")
    op.drop_index("ix_gift_collections_telegram_gift_id", table_name="gift_collections")
    op.drop_column("gift_collections", "telegram_emoji")
    op.drop_column("gift_collections", "telegram_gift_id")
