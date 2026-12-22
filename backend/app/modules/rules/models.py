"""SQLAlchemy ORM models for Buy Rules, Rule Account Eligibility, and Opportunity Evaluations."""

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
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.modules.accounts.models import TelegramAccount


def utcnow() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


class BuyRule(Base):
    """Configurable gift sniping rule bound to eligible Telegram accounts (no virtual wallets)."""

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
    collection: Mapped[str | None] = mapped_column(String(128), nullable=True)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    backdrop: Mapped[str | None] = mapped_column(String(128), nullable=True)
    symbol: Mapped[str | None] = mapped_column(String(128), nullable=True)
    gift_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    criteria_json: Mapped[str | None] = mapped_column(Text, nullable=True)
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

    account_links: Mapped[list["BuyRuleAccount"]] = relationship(
        back_populates="rule",
        cascade="all, delete-orphan",
        order_by="BuyRuleAccount.priority.asc(), BuyRuleAccount.id.asc()",
    )


class BuyRuleAccount(Base):
    """Explicit eligibility mapping between a BuyRule and allowed TelegramAccounts."""

    __tablename__ = "buy_rule_accounts"
    __table_args__ = (
        UniqueConstraint("rule_id", "account_id", name="uq_buy_rule_accounts_rule_account"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    rule_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("buy_rules.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    account_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("telegram_accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    priority: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    is_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    rule: Mapped[BuyRule] = relationship(back_populates="account_links")
    account: Mapped[TelegramAccount] = relationship()


class DryRunOpportunity(Base):
    """Persisted opportunity evaluation record with Automatic Account Allocation decision."""

    __tablename__ = "dry_run_opportunities"
    __table_args__ = (
        CheckConstraint(
            "decision IN ("
            "'APPROVED_FOR_DRY_RUN', "
            "'REJECTED_PRICE_LIMIT', "
            "'REJECTED_DISCOUNT', "
            "'REJECTED_PROFIT', "
            "'REJECTED_ROI', "
            "'REJECTED_NO_ELIGIBLE_ACCOUNT', "
            "'REJECTED_INSUFFICIENT_BALANCE', "
            "'REJECTED_ACCOUNT_CONFLICT', "
            "'REJECTED_ACCOUNT_DISCONNECTED', "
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
    selected_account_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("telegram_accounts.id", ondelete="SET NULL"),
        nullable=True,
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
    selected_account: Mapped[TelegramAccount | None] = relationship()
    listing: Mapped["MarketListing"] = relationship(foreign_keys=[listing_id])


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
