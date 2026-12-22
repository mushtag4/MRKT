"""Add telegram_account_balances table for independent STARS and TON balances.

Revision ID: g2b3c4d5e6f7
Revises: f1a2b3c4d5e6
Create Date: 2026-12-22 22:05:00.000000
"""

from alembic import op
import sqlalchemy as sa

revision = "g2b3c4d5e6f7"
down_revision = "f1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "telegram_account_balances",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(length=16), nullable=False),
        sa.Column("balance_amount", sa.Numeric(precision=18, scale=9), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("currency IN ('STARS', 'TON')", name="ck_tg_account_balances_currency_valid"),
        sa.CheckConstraint(
            "balance_amount IS NULL OR balance_amount >= 0",
            name="ck_tg_account_balances_amount_non_neg",
        ),
        sa.ForeignKeyConstraint(["account_id"], ["telegram_accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "currency", name="uq_tg_account_balances_account_currency"),
    )
    op.create_index(
        "ix_telegram_account_balances_account_id",
        "telegram_account_balances",
        ["account_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_telegram_account_balances_account_id", table_name="telegram_account_balances")
    op.drop_table("telegram_account_balances")
