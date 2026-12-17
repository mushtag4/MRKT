"""add source status and ingestion run metrics

Revision ID: abff4efed587
Revises: 7c11ea219f83
Create Date: 2026-12-17 16:30:13.080251

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'abff4efed587'
down_revision: Union[str, Sequence[str], None] = '7c11ea219f83'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('ingestion_runs', sa.Column('records_accepted', sa.Integer(), server_default='0', nullable=False))
    op.add_column('ingestion_runs', sa.Column('records_rejected', sa.Integer(), server_default='0', nullable=False))
    op.add_column('ingestion_runs', sa.Column('records_created', sa.Integer(), server_default='0', nullable=False))
    op.add_column('ingestion_runs', sa.Column('records_updated', sa.Integer(), server_default='0', nullable=False))
    op.add_column('ingestion_runs', sa.Column('observations_recorded', sa.Integer(), server_default='0', nullable=False))
    op.add_column('market_data_sources', sa.Column('status', sa.String(length=32), server_default='MOCK_ONLY', nullable=False))

    op.create_check_constraint('ck_ingestion_runs_accepted_non_neg', 'ingestion_runs', 'records_accepted >= 0')
    op.create_check_constraint('ck_ingestion_runs_rejected_non_neg', 'ingestion_runs', 'records_rejected >= 0')
    op.create_check_constraint('ck_ingestion_runs_created_non_neg', 'ingestion_runs', 'records_created >= 0')
    op.create_check_constraint('ck_ingestion_runs_updated_non_neg', 'ingestion_runs', 'records_updated >= 0')
    op.create_check_constraint('ck_ingestion_runs_obs_non_neg', 'ingestion_runs', 'observations_recorded >= 0')
    op.create_check_constraint(
        'ck_market_data_sources_status_valid',
        'market_data_sources',
        "status IN ('ENABLED', 'DISABLED', 'NEEDS_APPROVAL', 'MOCK_ONLY')",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('ck_market_data_sources_status_valid', 'market_data_sources', type_='check')
    op.drop_constraint('ck_ingestion_runs_obs_non_neg', 'ingestion_runs', type_='check')
    op.drop_constraint('ck_ingestion_runs_updated_non_neg', 'ingestion_runs', type_='check')
    op.drop_constraint('ck_ingestion_runs_created_non_neg', 'ingestion_runs', type_='check')
    op.drop_constraint('ck_ingestion_runs_rejected_non_neg', 'ingestion_runs', type_='check')
    op.drop_constraint('ck_ingestion_runs_accepted_non_neg', 'ingestion_runs', type_='check')

    op.drop_column('market_data_sources', 'status')
    op.drop_column('ingestion_runs', 'observations_recorded')
    op.drop_column('ingestion_runs', 'records_updated')
    op.drop_column('ingestion_runs', 'records_created')
    op.drop_column('ingestion_runs', 'records_rejected')
    op.drop_column('ingestion_runs', 'records_accepted')
