"""SQLAlchemy ORM model for Purchase Records & Transaction Reconciliation."""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.modules.accounts.models import TelegramAccount
from app.modules.listings.models import MarketListing
from app.modules.rules.models import BuyRule, DryRunOpportunity


def utcnow() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


class PurchaseRecord(Base):
    """Persisted purchase attempt/execution record with duplicate-listing protection."""

    __tablename__ = "purchase_records"
    __table_args__ = (
        CheckConstraint("purchase_price > 0", name="ck_purchase_records_price_pos"),
        CheckConstraint("fees_paid >= 0", name="ck_purchase_records_fees_non_neg"),
        CheckConstraint("total_cost > 0", name="ck_purchase_records_total_pos"),
        CheckConstraint("currency IN ('TON', 'STARS', 'GRAM')", name="ck_purchase_records_currency_valid"),
        CheckConstraint(
            "status IN ('PENDING', 'CONFIRMED', 'FAILED', 'RECONCILIATION_REQUIRED', 'CANCELLED')",
            name="ck_purchase_records_status_valid",
        ),
        Index(
            "uq_purchase_records_active_listing",
            "listing_id",
            unique=True,
            postgresql_where=text("status IN ('PENDING', 'CONFIRMED', 'RECONCILIATION_REQUIRED')"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    owner_user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    rule_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("buy_rules.id", ondelete="RESTRICT"),
        nullable=False,
    )
    opportunity_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("dry_run_opportunities.id", ondelete="SET NULL"),
        nullable=True,
    )
    account_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("telegram_accounts.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    listing_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("market_listings.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    source_code: Mapped[str] = mapped_column(String(32), nullable=False)
    external_listing_id: Mapped[str] = mapped_column(String(128), nullable=False)
    purchase_price: Mapped[Decimal] = mapped_column(Numeric(18, 9), nullable=False)
    fees_paid: Mapped[Decimal] = mapped_column(Numeric(18, 9), nullable=False, default=Decimal("0"))
    total_cost: Mapped[Decimal] = mapped_column(Numeric(18, 9), nullable=False)
    currency: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    executed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    rule: Mapped[BuyRule] = relationship()
    opportunity: Mapped[DryRunOpportunity | None] = relationship()
    account: Mapped[TelegramAccount] = relationship()
    listing: Mapped[MarketListing] = relationship()
