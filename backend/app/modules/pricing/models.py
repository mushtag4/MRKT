"""SQLAlchemy ORM model for append-only historical price observations."""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utcnow() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


class PriceObservation(Base):
    """Append-only price history entry; never overwritten when listings update."""

    __tablename__ = "price_observations"
    __table_args__ = (
        CheckConstraint("price > 0", name="ck_price_observations_price_positive"),
        CheckConstraint(
            "currency IN ('TON', 'STARS', 'GRAM')",
            name="ck_price_observations_currency_supported",
        ),
        Index(
            "ix_price_observations_gift_observed",
            "gift_identity_id",
            "observed_at",
        ),
        Index(
            "ix_price_observations_listing_observed",
            "listing_id",
            "observed_at",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    source_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("market_data_sources.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    gift_identity_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("gift_identities.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    listing_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("market_listings.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    ingestion_run_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("ingestion_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    price: Mapped[Decimal] = mapped_column(Numeric(24, 9), nullable=False)
    currency: Mapped[str] = mapped_column(String(16), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    is_test_mock: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    source = relationship("MarketDataSource")
    gift_identity = relationship("GiftIdentityModel")
    listing = relationship("MarketListing")


class FxRateSnapshot(Base):
    """Immutable-after-use FX rate snapshot (DEC-10-06, DEC-11-01..03, DEC-12-01..03)."""

    __tablename__ = "fx_rate_snapshots"
    __table_args__ = (
        CheckConstraint(
            "rate_type IN ('OFFICIAL_RATE', 'MARKET_RATE')",
            name="ck_fx_snapshots_rate_type",
        ),
        CheckConstraint("rate_value > 0", name="ck_fx_snapshots_rate_positive"),
        CheckConstraint(
            "base_currency <> quote_currency",
            name="ck_fx_snapshots_pair_distinct",
        ),
        CheckConstraint(
            "region IS NULL OR region IN ('SANA_A', 'ADEN')",
            name="ck_fx_snapshots_region_valid",
        ),
        CheckConstraint(
            "NOT (rate_type = 'MARKET_RATE' AND (base_currency = 'YER' OR quote_currency = 'YER') AND region IS NULL)",
            name="ck_fx_snapshots_yer_market_region_required",
        ),
        CheckConstraint(
            "currency_variant IS NULL OR currency_variant IN ('OLD_NOTES', 'NEW_NOTES')",
            name="ck_fx_snapshots_variant_valid",
        ),
        CheckConstraint(
            "expires_at IS NULL OR expires_at > effective_from",
            name="ck_fx_snapshots_window_valid",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'APPROVED', 'ACTIVE', 'REJECTED', 'EXPIRED', 'SUPERSEDED')",
            name="ck_fx_snapshots_status_valid",
        ),
        Index(
            "ix_fx_snapshots_lookup",
            "rate_type",
            "base_currency",
            "quote_currency",
            "region",
            "currency_variant",
            "status",
            "effective_from",
        ),
        Index("ix_fx_snapshots_supersedes", "supersedes_snapshot_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    rate_type: Mapped[str] = mapped_column(String(32), nullable=False)
    rate_value: Mapped[Decimal] = mapped_column(Numeric(18, 9), nullable=False)
    base_currency: Mapped[str] = mapped_column(String(16), nullable=False)
    quote_currency: Mapped[str] = mapped_column(String(16), nullable=False)
    region: Mapped[str | None] = mapped_column(String(32), nullable=True)
    currency_variant: Mapped[str | None] = mapped_column(String(32), nullable=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    source_reference: Mapped[str | None] = mapped_column(Text, nullable=True)
    quoted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING")
    supersedes_snapshot_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("fx_rate_snapshots.id", ondelete="RESTRICT"),
        nullable=True,
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    approved_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    links = relationship("FxTransactionLink", back_populates="snapshot")


class FxTransactionLink(Base):
    """Links an exact FX rate snapshot to a business transaction (DEC-11-02)."""

    __tablename__ = "fx_transaction_links"
    __table_args__ = (
        CheckConstraint(
            "transaction_type IN ('DRY_RUN', 'PURCHASE', 'TRANSFER', 'LEDGER')",
            name="ck_fx_tx_links_type_valid",
        ),
        CheckConstraint(
            "purpose IN ('COMPARISON', 'COST', 'ROI', 'SETTLEMENT')",
            name="ck_fx_tx_links_purpose_valid",
        ),
        UniqueConstraint(
            "transaction_type",
            "transaction_id",
            "purpose",
            name="uq_fx_tx_links_tx_purpose",
        ),
        Index("ix_fx_tx_links_snapshot_id", "snapshot_id"),
        Index("ix_fx_tx_links_tx_ref", "transaction_type", "transaction_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    snapshot_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("fx_rate_snapshots.id", ondelete="RESTRICT"),
        nullable=False,
    )
    transaction_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    transaction_type: Mapped[str] = mapped_column(String(32), nullable=False)
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)
    linked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    snapshot = relationship("FxRateSnapshot", back_populates="links")
