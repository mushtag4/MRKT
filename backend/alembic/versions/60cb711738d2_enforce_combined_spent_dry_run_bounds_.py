"""enforce combined spent_dry_run bounds constraint

Revision ID: 60cb711738d2
Revises: 31184038f5bf
Create Date: 2026-12-17 19:48:30.608708

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '60cb711738d2'
down_revision: Union[str, Sequence[str], None] = '31184038f5bf'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint("ck_sim_wallets_spent_lte_budget", "simulated_wallets", type_="check")
    op.create_check_constraint(
        "ck_sim_wallets_spent_bounds",
        "simulated_wallets",
        "spent_dry_run >= 0 AND spent_dry_run <= max_budget",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("ck_sim_wallets_spent_bounds", "simulated_wallets", type_="check")
    op.create_check_constraint(
        "ck_sim_wallets_spent_lte_budget",
        "simulated_wallets",
        "spent_dry_run <= max_budget",
    )
