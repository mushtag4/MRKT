"""SQLAlchemy ORM models for Buy Rules and Dry-run Opportunity Evaluations."""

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
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.modules.wallets.models import SimulatedWallet


def utcnow() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


class BuyRule(Base):
    """Configurable buy-opportunity evaluation rule bound to a single buy wallet."""

    __tablename__ = "buy_rules"
    __table_args__ = (
        CheckConstraint("currency IN ('TON', 'STARS', 'GRAM')", name="ck_buy_rules_currency_valid"),
        CheckConstraint("max_buy_price > 0", name="ck_buy_rules_max_price_pos"),
        CheckConstraint("min_discount_pct >= 0", name="ck_buy_rules_min_discount_non_neg"),
        CheckConstraint("min_expected_profit >= 0", name="ck_buy_rules_min_profit_non_neg"),
        CheckConstraint("min_roi_pct >= 0", name="ck_buy_rules_min_roi_non_neg"),
        CheckConstraint("transaction_cost >= 0", name="ck_buy_rules_tx_cost_non_neg"),
        CheckConstraint("conversion_cost >= 0", name="ck_buy_rules_conv_cost_non_neg"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    owner_user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    wallet_id: Mapped[int] = mapped_column(
        ForeignKey("simulated_wallets.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    collection: Mapped[str | None] = mapped_column(String(128), nullable=True)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    backdrop: Mapped[str | None] = mapped_column(String(128), nullable=True)
    symbol: Mapped[str | None] = mapped_column(String(128), nullable=True)
    currency: Mapped[str] = mapped_column(String(16), nullable=False, default="TON")
    max_buy_price: Mapped[Decimal] = mapped_column(Numeric(18, 9), nullable=False)
    min_discount_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("0.00")
    )
    min_expected_profit: Mapped[Decimal] = mapped_column(
        Numeric(18, 9), nullable=False, default=Decimal("0")
    )
    min_roi_pct: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=Decimal("0.00")
    )
    transaction_cost: Mapped[Decimal] = mapped_column(
        Numeric(18, 9), nullable=False, default=Decimal("0")
    )
    conversion_cost: Mapped[Decimal] = mapped_column(
        Numeric(18, 9), nullable=False, default=Decimal("0")
    )
    require_known_fees: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    allow_mock: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    wallet: Mapped[SimulatedWallet] = relationship()


class DryRunOpportunity(Base):
    """Persisted dry-run opportunity evaluation record (never executes real purchases)."""

    __tablename__ = "dry_run_opportunities"
    __table_args__ = (
        CheckConstraint(
            "decision IN ("
            "'APPROVED_FOR_DRY_RUN', "
            "'REJECTED_PRICE_LIMIT', "
            "'REJECTED_DISCOUNT', "
            "'REJECTED_PROFIT', "
            "'REJECTED_ROI', "
            "'REJECTED_BUDGET', "
            "'REJECTED_CURRENCY', "
            "'REJECTED_STALE_DATA', "
            "'REJECTED_DUPLICATE', "
            "'REJECTED_KILL_SWITCH', "
            "'INSUFFICIENT_DATA'"
            ")",
            name="ck_dry_run_opps_decision_valid",
        ),
        CheckConstraint("currency IN ('TON', 'STARS', 'GRAM')", name="ck_dry_run_opps_currency_valid"),
        Index(
            "uq_dry_run_opps_approved_rule_listing",
            "rule_id",
            "listing_id",
            unique=True,
            postgresql_where=text("decision = 'APPROVED_FOR_DRY_RUN'"),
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
        index=True,
    )
    listing_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("market_listings.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    reference_listing_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("market_listings.id", ondelete="RESTRICT"),
        nullable=True,
    )
    wallet_id: Mapped[int] = mapped_column(
        ForeignKey("simulated_wallets.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    decision: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(16), nullable=False)
    candidate_price: Mapped[Decimal] = mapped_column(Numeric(18, 9), nullable=False)
    reference_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 9), nullable=True)
    price_diff: Mapped[Decimal | None] = mapped_column(Numeric(18, 9), nullable=True)
    discount_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    known_fees: Mapped[Decimal | None] = mapped_column(Numeric(18, 9), nullable=True)
    expected_net_profit: Mapped[Decimal | None] = mapped_column(Numeric(18, 9), nullable=True)
    expected_roi_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    reasons_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    is_test_mock: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    rule: Mapped[BuyRule] = relationship()
    wallet: Mapped[SimulatedWallet] = relationship()


class SystemControlState(Base):
    """Single-row persisted safety control state including Global Kill Switch (FR-29)."""

    __tablename__ = "system_control_state"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_system_control_state_singleton"),
    )

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    kill_switch_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
