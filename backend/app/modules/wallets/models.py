"""SQLAlchemy ORM models for simulated buy-wallet budgets and treasury isolation.

No private keys, seed phrases, or wallet credentials are ever stored.
"""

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
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def utcnow() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


class SimulatedWallet(Base):
    """Simulated wallet budget (BUY_WALLET or TREASURY) for dry-run evaluation."""

    __tablename__ = "simulated_wallets"
    __table_args__ = (
        CheckConstraint("role IN ('BUY_WALLET', 'TREASURY')", name="ck_sim_wallets_role_valid"),
        CheckConstraint("currency IN ('TON', 'STARS', 'GRAM')", name="ck_sim_wallets_currency_valid"),
        CheckConstraint("max_budget >= 0", name="ck_sim_wallets_max_budget_non_neg"),
        CheckConstraint("spent_dry_run >= 0", name="ck_sim_wallets_spent_non_neg"),
        CheckConstraint(
            "spent_dry_run >= 0 AND spent_dry_run <= max_budget",
            name="ck_sim_wallets_spent_bounds",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    owner_user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    role: Mapped[str] = mapped_column(String(24), nullable=False, default="BUY_WALLET")
    currency: Mapped[str] = mapped_column(String(16), nullable=False, default="TON")
    max_budget: Mapped[Decimal] = mapped_column(Numeric(18, 9), nullable=False)
    spent_dry_run: Mapped[Decimal] = mapped_column(
        Numeric(18, 9), nullable=False, default=Decimal("0")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    @property
    def remaining_budget(self) -> Decimal:
        """Return remaining simulated budget for this wallet."""
        return self.max_budget - self.spent_dry_run


class LinkedTonWallet(Base):
    """Non-custodial TON wallet linked to an MRKT user via TON Proof (no keys/seeds)."""

    __tablename__ = "linked_ton_wallets"
    __table_args__ = (
        CheckConstraint("chain_id IN (-239, -3)", name="ck_linked_ton_wallets_chain_id_valid"),
        CheckConstraint("workchain IN (0, -1)", name="ck_linked_ton_wallets_workchain_valid"),
        CheckConstraint(
            "wallet_version IN ('wallet_v3r2', 'wallet_v4r2', 'wallet_v5r1')",
            name="ck_linked_ton_wallets_version_valid",
        ),
        CheckConstraint(
            "(is_active IS TRUE AND unlinked_at IS NULL) "
            "OR (is_active IS FALSE AND unlinked_at IS NOT NULL)",
            name="ck_linked_ton_wallets_active_unlinked_consistency",
        ),
        Index(
            "uq_linked_ton_wallets_active_address",
            "public_address",
            "chain_id",
            unique=True,
            postgresql_where=text("is_active IS TRUE"),
        ),
        Index("ix_linked_ton_wallets_user_active", "user_id", "is_active"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    public_address: Mapped[str] = mapped_column(String(128), nullable=False)
    workchain: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    chain_id: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    wallet_version: Mapped[str] = mapped_column(String(32), nullable=False)
    wallet_app: Mapped[str | None] = mapped_column(String(64), nullable=True)
    public_key: Mapped[str] = mapped_column(String(64), nullable=False)
    state_init_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ton_proof_verified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    unlinked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
