"""SQLAlchemy ORM models for gift collections and exact gift identities."""

from datetime import datetime, timezone

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utcnow() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


class GiftCollection(Base):
    """Canonical gift collection (e.g. Plush Pepe)."""

    __tablename__ = "gift_collections"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    telegram_gift_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    telegram_emoji: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    identities: Mapped[list["GiftIdentityModel"]] = relationship(
        back_populates="collection",
        cascade="save-update, merge",
    )


class GiftIdentityModel(Base):
    """Exact collectible gift identity: Collection + Model + Backdrop + Symbol."""

    __tablename__ = "gift_identities"
    __table_args__ = (
        UniqueConstraint(
            "collection_id",
            "model",
            "backdrop",
            "symbol",
            name="uq_gift_identities_exact_attrs",
            postgresql_nulls_not_distinct=True,
        ),
        Index(
            "ix_gift_identities_lookup",
            "collection_id",
            "model",
            "backdrop",
            "symbol",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    collection_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("gift_collections.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    backdrop: Mapped[str | None] = mapped_column(String(128), nullable=True)
    symbol: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    collection: Mapped[GiftCollection] = relationship(back_populates="identities")
