"""SQLAlchemy ORM models for simulated buy-wallet budgets and treasury isolation.

No private keys, seed phrases, or wallet credentials are ever stored.
"""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Numeric, String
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
