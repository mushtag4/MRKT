"""SQLAlchemy ORM models for marketplace data sources and ingestion runs."""

from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class SourceStatus(str, Enum):
    """Operational state of a registered market data source."""

    ENABLED = "ENABLED"
    DISABLED = "DISABLED"
    NEEDS_APPROVAL = "NEEDS_APPROVAL"
    MOCK_ONLY = "MOCK_ONLY"


def utcnow() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


class MarketDataSource(Base):
    """Registered external market or aggregator data source."""

    __tablename__ = "market_data_sources"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ENABLED', 'DISABLED', 'NEEDS_APPROVAL', 'MOCK_ONLY')",
            name="ck_market_data_sources_status_valid",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SourceStatus.MOCK_ONLY.value
    )
    is_read_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    ingestion_runs: Mapped[list["IngestionRun"]] = relationship(
        back_populates="source",
        cascade="save-update, merge",
    )


class IngestionRun(Base):
    """Audit log of a single data ingestion execution from a market source."""

    __tablename__ = "ingestion_runs"
    __table_args__ = (
        CheckConstraint("records_received >= 0", name="ck_ingestion_runs_received_non_neg"),
        CheckConstraint("records_accepted >= 0", name="ck_ingestion_runs_accepted_non_neg"),
        CheckConstraint("records_rejected >= 0", name="ck_ingestion_runs_rejected_non_neg"),
        CheckConstraint("records_created >= 0", name="ck_ingestion_runs_created_non_neg"),
        CheckConstraint("records_updated >= 0", name="ck_ingestion_runs_updated_non_neg"),
        CheckConstraint("records_upserted >= 0", name="ck_ingestion_runs_upserted_non_neg"),
        CheckConstraint("observations_recorded >= 0", name="ck_ingestion_runs_obs_non_neg"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    source_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("market_data_sources.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="RUNNING")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    records_received: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_accepted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_rejected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_upserted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    observations_recorded: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_test_mock: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    source: Mapped[MarketDataSource] = relationship(back_populates="ingestion_runs")


class TelegramMonitorState(Base):
    """Persistent state and single-worker lock metadata for Telegram Native live monitoring."""

    __tablename__ = "telegram_monitor_states"
    __table_args__ = (
        CheckConstraint(
            "desired_state IN ('RUNNING', 'STOPPED')",
            name="ck_tg_monitor_desired_state_valid",
        ),
        CheckConstraint(
            "worker_status IN ('STOPPED', 'STARTING', 'RUNNING', 'STOPPING', 'ERROR', 'RATE_LIMITED')",
            name="ck_tg_monitor_worker_status_valid",
        ),
        CheckConstraint("poll_interval_seconds >= 5", name="ck_tg_monitor_poll_interval_min"),
        CheckConstraint("page_limit >= 1 AND page_limit <= 100", name="ck_tg_monitor_page_limit"),
        CheckConstraint("max_pages_per_poll >= 1 AND max_pages_per_poll <= 50", name="ck_tg_monitor_max_pages"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    source_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, default="telegram_native")
    desired_state: Mapped[str] = mapped_column(String(24), nullable=False, default="STOPPED")
    worker_status: Mapped[str] = mapped_column(String(24), nullable=False, default="STOPPED")
    connection_state: Mapped[str] = mapped_column(String(32), nullable=False, default="DISCONNECTED")
    account_label: Mapped[str | None] = mapped_column(String(128), nullable=True)
    collection_target: Mapped[str] = mapped_column(String(128), nullable=False, default="Plush Pepe")
    poll_interval_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=15.0)
    page_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    max_pages_per_poll: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    active_worker_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    worker_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_poll_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_poll_finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_poll_duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_response_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_listing_observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_pages_processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_total_available_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_after_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_polls_completed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_errors: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class TelegramPollCycle(Base):
    """Audit record of a multi-page Telegram Native monitoring poll cycle."""

    __tablename__ = "telegram_poll_cycles"
    __table_args__ = (
        CheckConstraint(
            "status IN ('RUNNING', 'SUCCEEDED', 'PARTIAL', 'FAILED', 'RATE_LIMITED', 'STOPPED')",
            name="ck_tg_poll_cycle_status_valid",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    source_code: Mapped[str] = mapped_column(String(64), nullable=False, default="telegram_native", index=True)
    collection_target: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="RUNNING", index=True)
    connection_state: Mapped[str] = mapped_column(String(32), nullable=False, default="DISCONNECTED")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    pages_processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_available_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    exhausted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    truncated_by_safety_cap: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    records_received: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_accepted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_rejected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicates_skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    observations_recorded: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    pages: Mapped[list["TelegramPollPage"]] = relationship(
        back_populates="cycle",
        cascade="all, delete-orphan",
        order_by="TelegramPollPage.page_index.asc()",
    )


class TelegramPollPage(Base):
    """Per-page execution record within a Telegram poll cycle."""

    __tablename__ = "telegram_poll_pages"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    cycle_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("telegram_poll_cycles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    ingestion_run_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("ingestion_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    page_index: Mapped[int] = mapped_column(Integer, nullable=False)
    offset_used: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    next_offset_present: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="SUCCEEDED")
    records_received: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_accepted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_rejected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicates_skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    observations_recorded: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    cycle: Mapped[TelegramPollCycle] = relationship(back_populates="pages")
