"""SQLAlchemy ORM model for append-only historical price observations (V1 Scope)."""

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
