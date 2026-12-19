"""V1 Scope Alignment & Database Architecture Cleanup.

Revision ID: d9a4c3e2b810
Revises: c7e4a9d2f105
Create Date: 2026-12-20 02:35:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d9a4c3e2b810"
down_revision: str | None = "c7e4a9d2f105"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _drop_fk_on_column(table_name: str, column_name: str) -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    for fk in insp.get_foreign_keys(table_name):
        if fk.get("constrained_columns") == [column_name] and fk.get("name"):
            op.drop_constraint(fk["name"], table_name, type_="foreignkey")


def _drop_index_if_exists(table_name: str, index_name: str) -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    for idx in insp.get_indexes(table_name):
        if idx.get("name") == index_name:
            op.drop_index(index_name, table_name=table_name)
            break


def upgrade() -> None:
    # 1. Create telegram_accounts (replaces virtual wallets with real Telegram accounts)
    op.create_table(
        "telegram_accounts",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("owner_user_id", sa.BigInteger(), nullable=False),
        sa.Column("account_code", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=128), nullable=False),
        sa.Column("account_label", sa.String(length=128), nullable=True),
        sa.Column("encrypted_session", sa.Text(), nullable=True),
        sa.Column(
            "connection_state",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'DISCONNECTED'"),
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("last_connected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_balance_amount", sa.Numeric(18, 9), nullable=True),
        sa.Column("last_balance_currency", sa.String(length=16), nullable=True),
        sa.Column("balance_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("active_operation_lock", sa.String(length=64), nullable=True),
        sa.Column("lock_acquired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_code"),
        sa.CheckConstraint(
            "connection_state IN ('DISCONNECTED', 'CONNECTED', 'SESSION_EXPIRED', 'AUTH_ERROR', 'RATE_LIMITED')",
            name="ck_tg_accounts_conn_state_valid",
        ),
        sa.CheckConstraint(
            "last_balance_currency IS NULL OR last_balance_currency IN ('TON', 'STARS', 'GRAM')",
            name="ck_tg_accounts_balance_currency_valid",
        ),
        sa.CheckConstraint(
            "last_balance_amount IS NULL OR last_balance_amount >= 0",
            name="ck_tg_accounts_balance_non_neg",
        ),
    )
    op.create_index("ix_telegram_accounts_owner_user_id", "telegram_accounts", ["owner_user_id"])
    op.create_index("ix_telegram_accounts_account_code", "telegram_accounts", ["account_code"])

    # 2. Modify buy_rules: add gift_number, remove wallet_id & FK to simulated_wallets
    op.add_column("buy_rules", sa.Column("gift_number", sa.Integer(), nullable=True))
    _drop_fk_on_column("buy_rules", "wallet_id")
    _drop_index_if_exists("buy_rules", "ix_buy_rules_wallet_id")
    op.drop_column("buy_rules", "wallet_id")

    # 3. Create buy_rule_accounts (rule -> eligible Telegram accounts)
    op.create_table(
        "buy_rule_accounts",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("rule_id", sa.BigInteger(), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("priority", sa.SmallInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("is_allowed", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["rule_id"], ["buy_rules.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["account_id"], ["telegram_accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("rule_id", "account_id", name="uq_buy_rule_accounts_rule_account"),
    )
    op.create_index("ix_buy_rule_accounts_rule_id", "buy_rule_accounts", ["rule_id"])
    op.create_index("ix_buy_rule_accounts_account_id", "buy_rule_accounts", ["account_id"])

    # 4. Modify dry_run_opportunities: drop wallet_id, add selected_account_id, align decision check constraint
    _drop_fk_on_column("dry_run_opportunities", "wallet_id")
    _drop_index_if_exists("dry_run_opportunities", "ix_dry_run_opportunities_wallet_id")
    op.drop_column("dry_run_opportunities", "wallet_id")
    op.add_column("dry_run_opportunities", sa.Column("selected_account_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        "fk_dry_run_opps_selected_account_id",
        "dry_run_opportunities",
        "telegram_accounts",
        ["selected_account_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_dry_run_opportunities_selected_account_id",
        "dry_run_opportunities",
        ["selected_account_id"],
    )
    op.drop_constraint("ck_dry_run_opps_decision_valid", "dry_run_opportunities", type_="check")
    op.create_check_constraint(
        "ck_dry_run_opps_decision_valid",
        "dry_run_opportunities",
        "decision IN ("
        "'APPROVED_FOR_DRY_RUN', "
        "'REJECTED_PRICE_LIMIT', "
        "'REJECTED_DISCOUNT', "
        "'REJECTED_PROFIT', "
        "'REJECTED_ROI', "
        "'REJECTED_NO_ELIGIBLE_ACCOUNT', "
        "'REJECTED_INSUFFICIENT_BALANCE', "
        "'REJECTED_ACCOUNT_CONFLICT', "
        "'REJECTED_ACCOUNT_DISCONNECTED', "
        "'REJECTED_CURRENCY', "
        "'REJECTED_STALE_DATA', "
        "'REJECTED_DUPLICATE', "
        "'REJECTED_KILL_SWITCH', "
        "'INSUFFICIENT_DATA'"
        ")",
    )

    # 5. Create purchase_records (execution & reconciliation log)
    op.create_table(
        "purchase_records",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("owner_user_id", sa.BigInteger(), nullable=False),
        sa.Column("rule_id", sa.BigInteger(), nullable=False),
        sa.Column("opportunity_id", sa.BigInteger(), nullable=True),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("listing_id", sa.BigInteger(), nullable=False),
        sa.Column("source_code", sa.String(length=32), nullable=False),
        sa.Column("external_listing_id", sa.String(length=128), nullable=False),
        sa.Column("purchase_price", sa.Numeric(18, 9), nullable=False),
        sa.Column("fees_paid", sa.Numeric(18, 9), nullable=False, server_default=sa.text("0")),
        sa.Column("total_cost", sa.Numeric(18, 9), nullable=False),
        sa.Column("currency", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("reconciled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["rule_id"], ["buy_rules.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["opportunity_id"], ["dry_run_opportunities.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["account_id"], ["telegram_accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["listing_id"], ["market_listings.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("purchase_price > 0", name="ck_purchase_records_price_pos"),
        sa.CheckConstraint("fees_paid >= 0", name="ck_purchase_records_fees_non_neg"),
        sa.CheckConstraint("total_cost > 0", name="ck_purchase_records_total_pos"),
        sa.CheckConstraint("currency IN ('TON', 'STARS', 'GRAM')", name="ck_purchase_records_currency_valid"),
        sa.CheckConstraint(
            "status IN ('PENDING', 'CONFIRMED', 'FAILED', 'RECONCILIATION_REQUIRED', 'CANCELLED')",
            name="ck_purchase_records_status_valid",
        ),
    )
    op.create_index("ix_purchase_records_owner_user_id", "purchase_records", ["owner_user_id"])
    op.create_index("ix_purchase_records_account_id", "purchase_records", ["account_id"])
    op.create_index("ix_purchase_records_listing_id", "purchase_records", ["listing_id"])
    op.create_index(
        "uq_purchase_records_active_listing",
        "purchase_records",
        ["listing_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('PENDING', 'CONFIRMED', 'RECONCILIATION_REQUIRED')"),
    )

    # 6. Create gift_ownerships (gift ownership & manual selling in V1)
    op.create_table(
        "gift_ownerships",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("owner_user_id", sa.BigInteger(), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("purchase_record_id", sa.BigInteger(), nullable=False),
        sa.Column("gift_identity_id", sa.BigInteger(), nullable=False),
        sa.Column("acquisition_cost", sa.Numeric(18, 9), nullable=False),
        sa.Column("currency", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default=sa.text("'OWNED'")),
        sa.Column("manual_sale_price", sa.Numeric(18, 9), nullable=True),
        sa.Column("manual_sale_currency", sa.String(length=16), nullable=True),
        sa.Column("sold_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["account_id"], ["telegram_accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["purchase_record_id"], ["purchase_records.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["gift_identity_id"], ["gift_identities.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("purchase_record_id", name="uq_gift_ownerships_purchase_record_id"),
        sa.CheckConstraint("acquisition_cost > 0", name="ck_gift_ownerships_cost_pos"),
        sa.CheckConstraint("currency IN ('TON', 'STARS', 'GRAM')", name="ck_gift_ownerships_currency_valid"),
        sa.CheckConstraint(
            "status IN ('OWNED', 'LISTED_MANUAL', 'SOLD_MANUAL', 'TRANSFERRED')",
            name="ck_gift_ownerships_status_valid",
        ),
        sa.CheckConstraint(
            "manual_sale_price IS NULL OR manual_sale_price > 0",
            name="ck_gift_ownerships_sale_price_pos",
        ),
    )
    op.create_index("ix_gift_ownerships_owner_user_id", "gift_ownerships", ["owner_user_id"])
    op.create_index("ix_gift_ownerships_account_id", "gift_ownerships", ["account_id"])
    op.create_index("ix_gift_ownerships_gift_identity_id", "gift_ownerships", ["gift_identity_id"])

    # 7. Drop out-of-scope financial/wallet tables in strict FK order (no CASCADE)
    op.drop_table("fx_transaction_links")
    op.drop_table("fx_rate_snapshots")
    op.drop_table("linked_ton_wallets")
    op.drop_table("simulated_wallets")


def downgrade() -> None:
    # Recreate out-of-scope tables for clean rollback testing
    op.create_table(
        "simulated_wallets",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("owner_user_id", sa.BigInteger(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("role", sa.String(length=24), nullable=False, server_default=sa.text("'BUY_WALLET'")),
        sa.Column("currency", sa.String(length=16), nullable=False, server_default=sa.text("'TON'")),
        sa.Column("max_budget", sa.Numeric(18, 9), nullable=False),
        sa.Column("spent_dry_run", sa.Numeric(18, 9), nullable=False, server_default=sa.text("0")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_table(
        "linked_ton_wallets",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("public_address", sa.String(length=128), nullable=False),
        sa.Column("workchain", sa.SmallInteger(), nullable=False),
        sa.Column("chain_id", sa.SmallInteger(), nullable=False),
        sa.Column("wallet_version", sa.String(length=32), nullable=False),
        sa.Column("wallet_app", sa.String(length=64), nullable=True),
        sa.Column("ton_proof_verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("unlinked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "fx_rate_snapshots",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("rate_type", sa.String(length=32), nullable=False),
        sa.Column("base_currency", sa.String(length=16), nullable=False),
        sa.Column("quote_currency", sa.String(length=16), nullable=False),
        sa.Column("rate_value", sa.Numeric(24, 9), nullable=False),
        sa.Column("region", sa.String(length=16), nullable=True),
        sa.Column("currency_variant", sa.String(length=16), nullable=True),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("source_reference", sa.Text(), nullable=True),
        sa.Column("quoted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("supersedes_snapshot_id", sa.BigInteger(), nullable=True),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("approved_by", sa.BigInteger(), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["supersedes_snapshot_id"], ["fx_rate_snapshots.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "fx_transaction_links",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("snapshot_id", sa.BigInteger(), nullable=False),
        sa.Column("transaction_type", sa.String(length=24), nullable=False),
        sa.Column("transaction_id", sa.BigInteger(), nullable=False),
        sa.Column("purpose", sa.String(length=24), nullable=False),
        sa.Column("linked_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["snapshot_id"], ["fx_rate_snapshots.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.drop_table("gift_ownerships")
    op.drop_table("purchase_records")

    op.drop_constraint("ck_dry_run_opps_decision_valid", "dry_run_opportunities", type_="check")
    op.drop_index("ix_dry_run_opportunities_selected_account_id", table_name="dry_run_opportunities")
    op.drop_constraint("fk_dry_run_opps_selected_account_id", "dry_run_opportunities", type_="foreignkey")
    op.drop_column("dry_run_opportunities", "selected_account_id")
    op.add_column("dry_run_opportunities", sa.Column("wallet_id", sa.Integer(), nullable=False))
    op.create_foreign_key(
        "dry_run_opportunities_wallet_id_fkey",
        "dry_run_opportunities",
        "simulated_wallets",
        ["wallet_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_dry_run_opps_decision_valid",
        "dry_run_opportunities",
        "decision IN ('APPROVED_FOR_DRY_RUN','REJECTED_PRICE_LIMIT','REJECTED_DISCOUNT','REJECTED_PROFIT','REJECTED_ROI','REJECTED_BUDGET','REJECTED_CURRENCY','REJECTED_STALE_DATA','REJECTED_DUPLICATE','REJECTED_KILL_SWITCH','INSUFFICIENT_DATA')",
    )

    op.drop_table("buy_rule_accounts")
    op.add_column("buy_rules", sa.Column("wallet_id", sa.Integer(), nullable=False))
    op.create_foreign_key(
        "buy_rules_wallet_id_fkey",
        "buy_rules",
        "simulated_wallets",
        ["wallet_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_column("buy_rules", "gift_number")
    op.drop_table("telegram_accounts")
