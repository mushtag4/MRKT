"""add wallet budget constraint and approved opportunity partial unique index

Revision ID: 31184038f5bf
Revises: 4d21768d21c4
Create Date: 2026-12-17 19:26:57.633477

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '31184038f5bf'
down_revision: Union[str, Sequence[str], None] = '4d21768d21c4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_check_constraint(
        "ck_sim_wallets_spent_lte_budget",
        "simulated_wallets",
        "spent_dry_run <= max_budget",
    )
    op.create_index('uq_dry_run_opps_approved_rule_listing', 'dry_run_opportunities', ['rule_id', 'listing_id'], unique=True, postgresql_where=sa.text("decision = 'APPROVED_FOR_DRY_RUN'"))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('uq_dry_run_opps_approved_rule_listing', table_name='dry_run_opportunities', postgresql_where=sa.text("decision = 'APPROVED_FOR_DRY_RUN'"))
    op.drop_constraint("ck_sim_wallets_spent_lte_budget", "simulated_wallets", type_="check")
