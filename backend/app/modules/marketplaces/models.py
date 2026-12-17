"""SQLAlchemy ORM models for marketplace data sources and ingestion runs."""

from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text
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
