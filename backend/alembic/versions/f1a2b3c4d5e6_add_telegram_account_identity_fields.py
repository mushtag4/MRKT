"""Add telegram_user_id, masked_phone, and phone_hash to telegram_accounts.

Revision ID: f1a2b3c4d5e6
Revises: e3f1a8c4d920
Create Date: 2026-12-20 03:50:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "f1a2b3c4d5e6"
down_revision: str | None = "e3f1a8c4d920"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("telegram_accounts", sa.Column("telegram_user_id", sa.BigInteger(), nullable=True))
    op.add_column("telegram_accounts", sa.Column("masked_phone", sa.String(length=32), nullable=True))
    op.add_column("telegram_accounts", sa.Column("phone_hash", sa.String(length=64), nullable=True))
    op.create_index("ix_telegram_accounts_telegram_user_id", "telegram_accounts", ["telegram_user_id"], unique=True)
    op.create_unique_constraint("uq_telegram_accounts_phone_hash", "telegram_accounts", ["phone_hash"])


def downgrade() -> None:
    op.drop_constraint("uq_telegram_accounts_phone_hash", "telegram_accounts", type_="unique")
    op.drop_index("ix_telegram_accounts_telegram_user_id", table_name="telegram_accounts")
    op.drop_column("telegram_accounts", "phone_hash")
    op.drop_column("telegram_accounts", "masked_phone")
    op.drop_column("telegram_accounts", "telegram_user_id")
