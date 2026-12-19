"""REST API endpoints for Purchase Records, Gift Ownership, and Manual Selling (V1)."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.auth.audit import AuditService
from app.modules.auth.dependencies import get_client_ip, require_roles
from app.modules.ledger.service import GiftOwnershipService, LedgerPermissionDeniedError
from app.modules.users.models import User

router = APIRouter(tags=["purchases-and-ownership"])
_service = GiftOwnershipService()


class PurchaseRecordSchema(BaseModel):
    id: int
    rule_id: int
    rule_name: str
    opportunity_id: int | None
    account_id: int
    account_code: str
    listing_id: int
    source_code: str
    external_listing_id: str
    purchase_price: Decimal
    fees_paid: Decimal
    total_cost: Decimal
    currency: str
    status: str
    failure_reason: str | None
    reconciled_at: datetime | None
    executed_at: datetime


class GiftOwnershipSchema(BaseModel):
    id: int
    account_id: int
    account_code: str
    purchase_record_id: int
    gift_identity_id: int
    collection: str
    model: str | None
    backdrop: str | None
    symbol: str | None
    gift_number: int | None
    acquisition_cost: Decimal
    currency: str
    status: str
    manual_sale_price: Decimal | None
    manual_sale_currency: str | None
    sold_at: datetime | None
    acquired_at: datetime
    notes: str | None


class ManualSaleUpdateSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["OWNED", "LISTED_MANUAL", "SOLD_MANUAL", "TRANSFERRED"]
    manual_sale_price: Decimal | None = Field(default=None, gt=0)
    manual_sale_currency: str | None = Field(default=None, max_length=16)
    notes: str | None = Field(default=None, max_length=1000)


@router.get("/purchases", response_model=list[PurchaseRecordSchema])
def list_purchases(
    account_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST")),
    db: Session = Depends(get_db),
) -> list[PurchaseRecordSchema]:
    is_admin = "ADMIN" in current_user.role_codes
    rows = _service.list_purchases(
        db, owner_user_id=current_user.id, is_admin=is_admin, account_id=account_id
    )
    return [
        PurchaseRecordSchema(
            id=r.id,
            rule_id=r.rule_id,
            rule_name=r.rule.name,
            opportunity_id=r.opportunity_id,
            account_id=r.account_id,
            account_code=r.account.account_code,
            listing_id=r.listing_id,
            source_code=r.source_code,
            external_listing_id=r.external_listing_id,
            purchase_price=r.purchase_price,
            fees_paid=r.fees_paid,
            total_cost=r.total_cost,
            currency=r.currency,
            status=r.status,
            failure_reason=r.failure_reason,
            reconciled_at=r.reconciled_at,
            executed_at=r.executed_at,
        )
        for r in rows
    ]


@router.get("/ownerships", response_model=list[GiftOwnershipSchema])
def list_ownerships(
    account_id: int | None = Query(default=None, ge=1),
    ownership_status: str | None = Query(default=None, alias="status"),
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST")),
    db: Session = Depends(get_db),
) -> list[GiftOwnershipSchema]:
    is_admin = "ADMIN" in current_user.role_codes
    rows = _service.list_ownerships(
        db,
        owner_user_id=current_user.id,
        is_admin=is_admin,
        account_id=account_id,
        status=ownership_status,
    )
    return [
        GiftOwnershipSchema(
            id=o.id,
            account_id=o.account_id,
            account_code=o.account.account_code,
            purchase_record_id=o.purchase_record_id,
            gift_identity_id=o.gift_identity_id,
            collection=o.gift_identity.collection.name,
            model=o.gift_identity.model,
            backdrop=o.gift_identity.backdrop,
            symbol=o.gift_identity.symbol,
            gift_number=(
                o.purchase_record.listing.gift_number
                if o.purchase_record is not None and o.purchase_record.listing is not None
                else None
            ),
            acquisition_cost=o.acquisition_cost,
            currency=o.currency,
            status=o.status,
            manual_sale_price=o.manual_sale_price,
            manual_sale_currency=o.manual_sale_currency,
            sold_at=o.sold_at,
            acquired_at=o.acquired_at,
            notes=o.notes,
        )
        for o in rows
    ]


@router.patch("/ownerships/{ownership_id}", response_model=GiftOwnershipSchema)
def update_manual_sale(
    ownership_id: int,
    payload: ManualSaleUpdateSchema,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> GiftOwnershipSchema:
    is_admin = "ADMIN" in current_user.role_codes
    try:
        o = _service.record_manual_sale(
            db,
            ownership_id,
            status=payload.status,
            manual_sale_price=payload.manual_sale_price,
            manual_sale_currency=payload.manual_sale_currency,
            notes=payload.notes,
            actor_user_id=current_user.id,
            is_admin=is_admin,
            commit=True,
        )
    except LedgerPermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if o is None:
        raise HTTPException(status_code=404, detail="GiftOwnership not found.")
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="GIFT_OWNERSHIP_MANUAL_UPDATE",
        status="SUCCESS",
        target_type="gift_ownership",
        target_id=str(o.id),
        ip_address=get_client_ip(request),
        details={"status": o.status},
    )
    db.commit()
    return GiftOwnershipSchema(
        id=o.id,
        account_id=o.account_id,
        account_code=o.account.account_code,
        purchase_record_id=o.purchase_record_id,
        gift_identity_id=o.gift_identity_id,
        collection=o.gift_identity.collection.name,
        model=o.gift_identity.model,
        backdrop=o.gift_identity.backdrop,
        symbol=o.gift_identity.symbol,
        gift_number=(
            o.purchase_record.listing.gift_number
            if o.purchase_record is not None and o.purchase_record.listing is not None
            else None
        ),
        acquisition_cost=o.acquisition_cost,
        currency=o.currency,
        status=o.status,
        manual_sale_price=o.manual_sale_price,
        manual_sale_currency=o.manual_sale_currency,
        sold_at=o.sold_at,
        acquired_at=o.acquired_at,
        notes=o.notes,
    )
