"""Service layer for Gift Ownership & Manual Selling in V1."""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.modules.execution.models import PurchaseRecord
from app.modules.gifts.models import GiftIdentityModel
from app.modules.ledger.models import GiftOwnership
from app.modules.marketplaces.policies import validate_supported_currency


class LedgerPermissionDeniedError(PermissionError):
    """Raised when a non-admin user attempts to modify another user's ownership record."""


class GiftOwnershipService:
    """Manages purchase records, gift ownership per TelegramAccount, and manual V1 selling."""

    def list_purchases(
        self,
        db: Session,
        *,
        owner_user_id: int | None = None,
        is_admin: bool = True,
        account_id: int | None = None,
    ) -> list[PurchaseRecord]:
        stmt = select(PurchaseRecord).options(joinedload(PurchaseRecord.account), joinedload(PurchaseRecord.rule))
        if not is_admin:
            if owner_user_id is None:
                return []
            stmt = stmt.where(PurchaseRecord.owner_user_id == owner_user_id)
        if account_id is not None:
            stmt = stmt.where(PurchaseRecord.account_id == account_id)
        return list(db.scalars(stmt.order_by(PurchaseRecord.executed_at.desc(), PurchaseRecord.id.desc())).all())

    def list_ownerships(
        self,
        db: Session,
        *,
        owner_user_id: int | None = None,
        is_admin: bool = True,
        account_id: int | None = None,
        status: str | None = None,
    ) -> list[GiftOwnership]:
        stmt = select(GiftOwnership).options(
            joinedload(GiftOwnership.account),
            joinedload(GiftOwnership.gift_identity).joinedload(GiftIdentityModel.collection),
            joinedload(GiftOwnership.purchase_record).joinedload(PurchaseRecord.listing),
        )
        if not is_admin:
            if owner_user_id is None:
                return []
            stmt = stmt.where(GiftOwnership.owner_user_id == owner_user_id)
        if account_id is not None:
            stmt = stmt.where(GiftOwnership.account_id == account_id)
        if status is not None:
            stmt = stmt.where(GiftOwnership.status == status.strip().upper())
        return list(db.scalars(stmt.order_by(GiftOwnership.acquired_at.desc(), GiftOwnership.id.desc())).all())

    def record_manual_sale(
        self,
        db: Session,
        ownership_id: int,
        *,
        status: str,
        manual_sale_price: Decimal | None = None,
        manual_sale_currency: str | None = None,
        notes: str | None = None,
        actor_user_id: int | None = None,
        is_admin: bool = True,
        commit: bool = True,
    ) -> GiftOwnership | None:
        """Update manual listing/sale status in V1 (never triggers automated selling)."""
        item = db.scalar(
            select(GiftOwnership)
            .options(
                joinedload(GiftOwnership.account),
                joinedload(GiftOwnership.gift_identity).joinedload(GiftIdentityModel.collection),
                joinedload(GiftOwnership.purchase_record).joinedload(PurchaseRecord.listing),
            )
            .where(GiftOwnership.id == ownership_id)
        )
        if item is None:
            return None
        if not is_admin and actor_user_id is not None and item.owner_user_id != actor_user_id:
            raise LedgerPermissionDeniedError("Cannot modify another user's gift ownership.")

        target_status = status.strip().upper()
        if target_status not in {"OWNED", "LISTED_MANUAL", "SOLD_MANUAL", "TRANSFERRED"}:
            raise ValueError(f"Invalid ownership status: {status!r}")

        if target_status == "SOLD_MANUAL":
            if manual_sale_price is None or manual_sale_price <= Decimal("0"):
                raise ValueError("manual_sale_price > 0 is required for SOLD_MANUAL.")
            item.manual_sale_price = manual_sale_price
            item.manual_sale_currency = validate_supported_currency(
                manual_sale_currency or item.currency
            )
            item.sold_at = datetime.now(timezone.utc)
        elif manual_sale_price is not None:
            if manual_sale_price <= Decimal("0"):
                raise ValueError("manual_sale_price must be positive.")
            item.manual_sale_price = manual_sale_price
            if manual_sale_currency is not None:
                item.manual_sale_currency = validate_supported_currency(manual_sale_currency)

        item.status = target_status
        if notes is not None:
            item.notes = notes.strip() or None
        db.flush()
        if commit:
            db.commit()
            db.refresh(item)
        return item
