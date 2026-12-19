"""add min_roi_pct, tx/conv costs, kill switch state, and new decisions

Revision ID: a91c2e4b7d01
Revises: 5bc4e4648437
Create Date: 2026-12-18 22:58:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a91c2e4b7d01"
down_revision: str | None = "5bc4e4648437"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "buy_rules",
        sa.Column(
            "min_roi_pct",
            sa.Numeric(precision=8, scale=2),
            nullable=False,
            server_default="0.00",
        ),
    )
    op.add_column(
        "buy_rules",
        sa.Column(
            "transaction_cost",
            sa.Numeric(precision=18, scale=9),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "buy_rules",
        sa.Column(
            "conversion_cost",
            sa.Numeric(precision=18, scale=9),
            nullable=False,
            server_default="0",
        ),
    )
    op.create_check_constraint(
        "ck_buy_rules_min_roi_non_neg",
        "buy_rules",
        "min_roi_pct >= 0",
    )
    op.create_check_constraint(
        "ck_buy_rules_tx_cost_non_neg",
        "buy_rules",
        "transaction_cost >= 0",
    )
    op.create_check_constraint(
        "ck_buy_rules_conv_cost_non_neg",
        "buy_rules",
        "conversion_cost >= 0",
    )

    op.drop_constraint(
        "ck_dry_run_opps_decision_valid",
        "dry_run_opportunities",
        type_="check",
    )
    op.create_check_constraint(
        "ck_dry_run_opps_decision_valid",
        "dry_run_opportunities",
        "decision IN ("
        "'APPROVED_FOR_DRY_RUN', "
        "'REJECTED_PRICE_LIMIT', "
        "'REJECTED_DISCOUNT', "
        "'REJECTED_PROFIT', "
        "'REJECTED_ROI', "
        "'REJECTED_BUDGET', "
        "'REJECTED_CURRENCY', "
        "'REJECTED_STALE_DATA', "
        "'REJECTED_DUPLICATE', "
        "'REJECTED_KILL_SWITCH', "
        "'INSUFFICIENT_DATA'"
        ")",
    )

    op.create_table(
        "system_control_state",
        sa.Column("id", sa.SmallInteger(), nullable=False),
        sa.Column(
            "kill_switch_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("updated_by_user_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.CheckConstraint("id = 1", name="ck_system_control_state_singleton"),
        sa.ForeignKeyConstraint(
            ["updated_by_user_id"],
            ["users.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.execute(
        sa.text(
            "INSERT INTO system_control_state (id, kill_switch_enabled) VALUES (1, false) "
            "ON CONFLICT (id) DO NOTHING"
        )
    )


def downgrade() -> None:
    op.drop_table("system_control_state")
    op.drop_constraint(
        "ck_dry_run_opps_decision_valid",
        "dry_run_opportunities",
        type_="check",
    )
    op.create_check_constraint(
        "ck_dry_run_opps_decision_valid",
        "dry_run_opportunities",
        "decision IN ("
        "'APPROVED_FOR_DRY_RUN', "
        "'REJECTED_PRICE_LIMIT', "
        "'REJECTED_DISCOUNT', "
        "'REJECTED_PROFIT', "
        "'REJECTED_BUDGET', "
        "'REJECTED_CURRENCY', "
        "'REJECTED_STALE_DATA', "
        "'REJECTED_DUPLICATE', "
        "'INSUFFICIENT_DATA'"
        ")",
    )
    op.drop_constraint("ck_buy_rules_conv_cost_non_neg", "buy_rules", type_="check")
    op.drop_constraint("ck_buy_rules_tx_cost_non_neg", "buy_rules", type_="check")
    op.drop_constraint("ck_buy_rules_min_roi_non_neg", "buy_rules", type_="check")
    op.drop_column("buy_rules", "conversion_cost")
    op.drop_column("buy_rules", "transaction_cost")
    op.drop_column("buy_rules", "min_roi_pct")
