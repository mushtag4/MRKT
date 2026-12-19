"""add telegram_monitor_states, telegram_poll_cycles, and telegram_poll_pages (Phase 1.3)

Revision ID: c7e4a9d2f105
Revises: b4d2e8f1c903
Create Date: 2026-12-20 01:15:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c7e4a9d2f105"
down_revision: str | None = "b4d2e8f1c903"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "telegram_monitor_states",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("source_code", sa.String(length=64), nullable=False, server_default=sa.text("'telegram_native'")),
        sa.Column("desired_state", sa.String(length=24), nullable=False, server_default=sa.text("'STOPPED'")),
        sa.Column("worker_status", sa.String(length=24), nullable=False, server_default=sa.text("'STOPPED'")),
        sa.Column("connection_state", sa.String(length=32), nullable=False, server_default=sa.text("'DISCONNECTED'")),
        sa.Column("account_label", sa.String(length=128), nullable=True),
        sa.Column("collection_target", sa.String(length=128), nullable=False, server_default=sa.text("'Plush Pepe'")),
        sa.Column("poll_interval_seconds", sa.Float(), nullable=False, server_default=sa.text("15.0")),
        sa.Column("page_limit", sa.Integer(), nullable=False, server_default=sa.text("20")),
        sa.Column("max_pages_per_poll", sa.Integer(), nullable=False, server_default=sa.text("10")),
        sa.Column("active_worker_token", sa.String(length=64), nullable=True),
        sa.Column("worker_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_connected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_poll_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_poll_finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_poll_duration_ms", sa.Float(), nullable=True),
        sa.Column("last_response_latency_ms", sa.Float(), nullable=True),
        sa.Column("last_listing_observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_pages_processed", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("last_total_available_count", sa.Integer(), nullable=True),
        sa.Column("last_error_code", sa.String(length=64), nullable=True),
        sa.Column("last_error_message", sa.Text(), nullable=True),
        sa.Column("retry_after_seconds", sa.Integer(), nullable=True),
        sa.Column("total_polls_completed", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("total_errors", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("updated_by_user_id", sa.BigInteger(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["updated_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_code"),
        sa.CheckConstraint("desired_state IN ('RUNNING', 'STOPPED')", name="ck_tg_monitor_desired_state_valid"),
        sa.CheckConstraint(
            "worker_status IN ('STOPPED', 'STARTING', 'RUNNING', 'STOPPING', 'ERROR', 'RATE_LIMITED')",
            name="ck_tg_monitor_worker_status_valid",
        ),
        sa.CheckConstraint("poll_interval_seconds >= 5", name="ck_tg_monitor_poll_interval_min"),
        sa.CheckConstraint("page_limit >= 1 AND page_limit <= 100", name="ck_tg_monitor_page_limit"),
        sa.CheckConstraint("max_pages_per_poll >= 1 AND max_pages_per_poll <= 50", name="ck_tg_monitor_max_pages"),
    )

    op.create_table(
        "telegram_poll_cycles",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("source_code", sa.String(length=64), nullable=False, server_default=sa.text("'telegram_native'")),
        sa.Column("collection_target", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default=sa.text("'RUNNING'")),
        sa.Column("connection_state", sa.String(length=32), nullable=False, server_default=sa.text("'DISCONNECTED'")),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Float(), nullable=True),
        sa.Column("avg_latency_ms", sa.Float(), nullable=True),
        sa.Column("pages_processed", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("total_available_count", sa.Integer(), nullable=True),
        sa.Column("exhausted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("truncated_by_safety_cap", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("records_received", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("records_accepted", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("records_rejected", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("records_created", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("records_updated", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("duplicates_skipped", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("observations_recorded", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "status IN ('RUNNING', 'SUCCEEDED', 'PARTIAL', 'FAILED', 'RATE_LIMITED', 'STOPPED')",
            name="ck_tg_poll_cycle_status_valid",
        ),
    )
    op.create_index("ix_telegram_poll_cycles_source_code", "telegram_poll_cycles", ["source_code"])
    op.create_index("ix_telegram_poll_cycles_status", "telegram_poll_cycles", ["status"])
    op.create_index("ix_telegram_poll_cycles_started_at", "telegram_poll_cycles", ["started_at"])

    op.create_table(
        "telegram_poll_pages",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("cycle_id", sa.BigInteger(), nullable=False),
        sa.Column("ingestion_run_id", sa.BigInteger(), nullable=True),
        sa.Column("page_index", sa.Integer(), nullable=False),
        sa.Column("offset_used", sa.String(length=255), nullable=False, server_default=sa.text("''")),
        sa.Column("next_offset_present", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("status", sa.String(length=24), nullable=False, server_default=sa.text("'SUCCEEDED'")),
        sa.Column("records_received", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("records_accepted", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("records_rejected", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("records_created", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("records_updated", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("duplicates_skipped", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("observations_recorded", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("latency_ms", sa.Float(), nullable=False, server_default=sa.text("0")),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["cycle_id"], ["telegram_poll_cycles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["ingestion_run_id"], ["ingestion_runs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_telegram_poll_pages_cycle_id", "telegram_poll_pages", ["cycle_id"])


def downgrade() -> None:
    op.drop_index("ix_telegram_poll_pages_cycle_id", table_name="telegram_poll_pages")
    op.drop_table("telegram_poll_pages")
    op.drop_index("ix_telegram_poll_cycles_started_at", table_name="telegram_poll_cycles")
    op.drop_index("ix_telegram_poll_cycles_status", table_name="telegram_poll_cycles")
    op.drop_index("ix_telegram_poll_cycles_source_code", table_name="telegram_poll_cycles")
    op.drop_table("telegram_poll_cycles")
    op.drop_table("telegram_monitor_states")
