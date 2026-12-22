"""SQLAlchemy ORM model for normalized market listings."""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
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


class MarketListing(Base):
    """Deduplicated listing keyed by (source_id, external_listing_id)."""

    __tablename__ = "market_listings"
    __table_args__ = (
        UniqueConstraint(
            "source_id",
            "external_listing_id",
            name="uq_market_listings_source_external_id",
        ),
        CheckConstraint("price > 0", name="ck_market_listings_price_positive"),
        CheckConstraint("fees IS NULL OR fees >= 0", name="ck_market_listings_fees_non_negative"),
        CheckConstraint(
            "currency IN ('TON', 'STARS', 'GRAM')",
            name="ck_market_listings_currency_supported",
        ),
        CheckConstraint(
            "status IN ('ACTIVE', 'SOLD', 'EXPIRED', 'UNAVAILABLE')",
            name="ck_market_listings_status_valid",
        ),
        Index(
            "ix_market_listings_gift_status_observed",
            "gift_identity_id",
            "status",
            "observed_at",
        ),
        Index("ix_market_listings_source_status", "source_id", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    source_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("market_data_sources.id", ondelete="RESTRICT"),
        nullable=False,
    )
    external_listing_id: Mapped[str] = mapped_column(String(255), nullable=False)
    gift_identity_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("gift_identities.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    gift_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    price: Mapped[Decimal] = mapped_column(Numeric(24, 9), nullable=False)
    currency: Mapped[str] = mapped_column(String(16), nullable=False)
    fees: Mapped[Decimal | None] = mapped_column(Numeric(24, 9), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE")
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_ingestion_run_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("ingestion_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_test_mock: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    telegram_attributes_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    source = relationship("MarketDataSource")
    gift_identity = relationship("GiftIdentityModel")
