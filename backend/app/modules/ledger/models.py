"""SQLAlchemy ORM model for Gift Ownership and Manual Selling (V1)."""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.modules.accounts.models import TelegramAccount
from app.modules.execution.models import PurchaseRecord
from app.modules.gifts.models import GiftIdentityModel


def utcnow() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


class GiftOwnership(Base):
    """Records ownership and acquisition cost of a purchased gift on the executing TelegramAccount."""

    __tablename__ = "gift_ownerships"
    __table_args__ = (
        CheckConstraint("acquisition_cost > 0", name="ck_gift_ownerships_cost_pos"),
        CheckConstraint("currency IN ('TON', 'STARS', 'GRAM')", name="ck_gift_ownerships_currency_valid"),
        CheckConstraint(
            "status IN ('OWNED', 'LISTED_MANUAL', 'SOLD_MANUAL', 'TRANSFERRED')",
            name="ck_gift_ownerships_status_valid",
        ),
        CheckConstraint(
            "manual_sale_price IS NULL OR manual_sale_price > 0",
            name="ck_gift_ownerships_sale_price_pos",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    owner_user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    account_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("telegram_accounts.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    purchase_record_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("purchase_records.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    gift_identity_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("gift_identities.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    acquisition_cost: Mapped[Decimal] = mapped_column(Numeric(18, 9), nullable=False)
    currency: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="OWNED")
    manual_sale_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 9), nullable=True)
    manual_sale_currency: Mapped[str | None] = mapped_column(String(16), nullable=True)
    sold_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acquired_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    account: Mapped[TelegramAccount] = relationship()
    purchase_record: Mapped[PurchaseRecord] = relationship()
    gift_identity: Mapped[GiftIdentityModel] = relationship()
