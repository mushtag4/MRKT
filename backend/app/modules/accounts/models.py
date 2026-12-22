"""SQLAlchemy ORM model for independent Telegram Accounts (V1 Scope)."""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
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


class TelegramAccount(Base):
    """Independent Telegram account with encrypted session and actual verified balance."""

    __tablename__ = "telegram_accounts"
    __table_args__ = (
        CheckConstraint(
            "connection_state IN ('DISCONNECTED', 'CONNECTED', 'SESSION_EXPIRED', 'AUTH_ERROR', 'RATE_LIMITED')",
            name="ck_tg_accounts_conn_state_valid",
        ),
        CheckConstraint(
            "last_balance_currency IS NULL OR last_balance_currency IN ('TON', 'STARS', 'GRAM')",
            name="ck_tg_accounts_balance_currency_valid",
        ),
        CheckConstraint(
            "last_balance_amount IS NULL OR last_balance_amount >= 0",
            name="ck_tg_accounts_balance_non_neg",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    owner_user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    account_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    account_label: Mapped[str | None] = mapped_column(String(128), nullable=True)
    telegram_user_id: Mapped[int | None] = mapped_column(BigInteger, unique=True, nullable=True, index=True)
    masked_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    phone_hash: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    encrypted_session: Mapped[str | None] = mapped_column(Text, nullable=True)
    connection_state: Mapped[str] = mapped_column(
        String(32), nullable=False, default="DISCONNECTED"
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_connected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_balance_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 9), nullable=True)
    last_balance_currency: Mapped[str | None] = mapped_column(String(16), nullable=True)
    balance_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    active_operation_lock: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lock_acquired_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    balances: Mapped[list["TelegramAccountBalance"]] = relationship(
        back_populates="account",
        cascade="all, delete-orphan",
        order_by="TelegramAccountBalance.currency.asc()",
    )

    def get_balance_record(self, currency: str) -> "TelegramAccountBalance | None":
        norm = currency.strip().upper()
        for row in self.balances:
            if row.currency == norm:
                return row
        return None

    def get_verified_balance_for_currency(self, currency: str) -> tuple[Decimal | None, datetime | None]:
        """Return (amount, verified_at) for the exact currency without mixing STARS and TON."""
        norm = currency.strip().upper()
        row = self.get_balance_record(norm)
        if row is not None:
            return row.balance_amount, row.verified_at
        if self.last_balance_currency == norm:
            return self.last_balance_amount, self.balance_verified_at
        return None, None


class TelegramAccountBalance(Base):
    """Per-currency verified actual balance for an operational Telegram account (STARS / TON)."""

    __tablename__ = "telegram_account_balances"
    __table_args__ = (
        UniqueConstraint("account_id", "currency", name="uq_tg_account_balances_account_currency"),
        CheckConstraint("currency IN ('STARS', 'TON')", name="ck_tg_account_balances_currency_valid"),
        CheckConstraint(
            "balance_amount IS NULL OR balance_amount >= 0",
            name="ck_tg_account_balances_amount_non_neg",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("telegram_accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    currency: Mapped[str] = mapped_column(String(16), nullable=False)
    balance_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 9), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    account: Mapped[TelegramAccount] = relationship(back_populates="balances")
