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
)
from sqlalchemy.orm import Mapped, mapped_column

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
