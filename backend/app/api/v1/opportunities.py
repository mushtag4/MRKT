"""REST API endpoints for Buy Rules, Simulated Wallets, and Dry-run Opportunities."""

from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.modules.rules.engine import RuleEngineService

router = APIRouter(prefix="/opportunities", tags=["opportunities"])
_service = RuleEngineService()


class WalletCreateSchema(BaseModel):
    code: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=128)
    role: str = Field(default="BUY_WALLET")
    currency: str = Field(default="TON")
    max_budget: Decimal = Field(..., ge=0)


class WalletSchema(BaseModel):
    id: int
    code: str
    name: str
    role: str
    currency: str
    max_budget: Decimal
    spent_dry_run: Decimal
    remaining_budget: Decimal
    is_active: bool


class BuyRuleCreateSchema(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    wallet_id: int = Field(..., ge=1)
    currency: str = Field(default="TON")
    max_buy_price: Decimal = Field(..., gt=0)
    min_discount_pct: Decimal = Field(default=Decimal("0.00"), ge=0)
    min_expected_profit: Decimal = Field(default=Decimal("0"), ge=0)
    collection: str | None = None
    model: str | None = None
    backdrop: str | None = None
    symbol: str | None = None
    require_known_fees: bool = True
    allow_mock: bool = False


class BuyRuleUpdateSchema(BaseModel):
    name: str | None = None
    max_buy_price: Decimal | None = Field(default=None, gt=0)
    min_discount_pct: Decimal | None = Field(default=None, ge=0)
    min_expected_profit: Decimal | None = Field(default=None, ge=0)
    require_known_fees: bool | None = None
    allow_mock: bool | None = None
    is_active: bool | None = None


class BuyRuleSchema(BaseModel):
    id: int
    name: str
    wallet_id: int
    wallet_code: str
    collection: str | None
    model: str | None
    backdrop: str | None
    symbol: str | None
    currency: str
    max_buy_price: Decimal
    min_discount_pct: Decimal
    min_expected_profit: Decimal
    require_known_fees: bool
    allow_mock: bool
    is_active: bool


class EvaluateRequestSchema(BaseModel):
    rule_id: int = Field(..., ge=1)
    listing_id: int = Field(..., ge=1)
    include_mock: bool = False


class DryRunOpportunitySchema(BaseModel):
    id: int | None
    rule_id: int
    rule_name: str
    listing_id: int
    reference_listing_id: int | None
    wallet_id: int
    wallet_code: str
    wallet_remaining_budget: Decimal
    decision: str
    currency: str
    candidate_price: Decimal
    reference_price: Decimal | None
    price_diff: Decimal | None
    discount_pct: Decimal | None
    known_fees: Decimal | None
    expected_net_profit: Decimal | None
    expected_roi_pct: Decimal | None
    reasons: list[str]
    is_test_mock: bool
    evaluated_at: datetime


class PaginatedOpportunitiesSchema(BaseModel):
    items: list[DryRunOpportunitySchema]
    total: int
    page: int
    page_size: int


@router.get("/wallets", response_model=list[WalletSchema])
def list_wallets(db: Session = Depends(get_db)) -> list[WalletSchema]:
    """List simulated buy wallets and treasury budgets (no keys/secrets)."""
    return [
        WalletSchema(
            id=w.id,
            code=w.code,
            name=w.name,
            role=w.role,
            currency=w.currency,
            max_budget=w.max_budget,
            spent_dry_run=w.spent_dry_run,
            remaining_budget=w.remaining_budget,
            is_active=w.is_active,
        )
        for w in _service.list_wallets(db)
    ]


@router.post("/wallets", response_model=WalletSchema, status_code=201)
def create_wallet(
    payload: WalletCreateSchema, db: Session = Depends(get_db)
) -> WalletSchema:
    """Create a simulated buy wallet or treasury budget."""
    try:
        w = _service.create_wallet(
            db,
            code=payload.code,
            name=payload.name,
            role=payload.role,
            currency=payload.currency,
            max_budget=payload.max_budget,
            commit=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return WalletSchema(
        id=w.id,
        code=w.code,
        name=w.name,
        role=w.role,
        currency=w.currency,
        max_budget=w.max_budget,
        spent_dry_run=w.spent_dry_run,
        remaining_budget=w.remaining_budget,
        is_active=w.is_active,
    )


@router.get("/rules", response_model=list[BuyRuleSchema])
def list_rules(db: Session = Depends(get_db)) -> list[BuyRuleSchema]:
    """List configured buy rules."""
    return [
        BuyRuleSchema(
            id=r.id,
            name=r.name,
            wallet_id=r.wallet_id,
            wallet_code=r.wallet.code,
            collection=r.collection,
            model=r.model,
            backdrop=r.backdrop,
            symbol=r.symbol,
            currency=r.currency,
            max_buy_price=r.max_buy_price,
            min_discount_pct=r.min_discount_pct,
            min_expected_profit=r.min_expected_profit,
            require_known_fees=r.require_known_fees,
            allow_mock=r.allow_mock,
            is_active=r.is_active,
        )
        for r in _service.list_rules(db)
    ]


@router.post("/rules", response_model=BuyRuleSchema, status_code=201)
def create_rule(
    payload: BuyRuleCreateSchema, db: Session = Depends(get_db)
) -> BuyRuleSchema:
    """Create a new buy evaluation rule."""
    try:
        r = _service.create_rule(
            db,
            name=payload.name,
            wallet_id=payload.wallet_id,
            currency=payload.currency,
            max_buy_price=payload.max_buy_price,
            min_discount_pct=payload.min_discount_pct,
            min_expected_profit=payload.min_expected_profit,
            collection=payload.collection,
            model=payload.model,
            backdrop=payload.backdrop,
            symbol=payload.symbol,
            require_known_fees=payload.require_known_fees,
            allow_mock=payload.allow_mock,
            commit=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return BuyRuleSchema(
        id=r.id,
        name=r.name,
        wallet_id=r.wallet_id,
        wallet_code=r.wallet.code,
        collection=r.collection,
        model=r.model,
        backdrop=r.backdrop,
        symbol=r.symbol,
        currency=r.currency,
        max_buy_price=r.max_buy_price,
        min_discount_pct=r.min_discount_pct,
        min_expected_profit=r.min_expected_profit,
        require_known_fees=r.require_known_fees,
        allow_mock=r.allow_mock,
        is_active=r.is_active,
    )


@router.patch("/rules/{rule_id}", response_model=BuyRuleSchema)
def update_rule(
    rule_id: int, payload: BuyRuleUpdateSchema, db: Session = Depends(get_db)
) -> BuyRuleSchema:
    """Update an existing buy evaluation rule."""
    try:
        r = _service.update_rule(
            db,
            rule_id,
            name=payload.name,
            max_buy_price=payload.max_buy_price,
            min_discount_pct=payload.min_discount_pct,
            min_expected_profit=payload.min_expected_profit,
            require_known_fees=payload.require_known_fees,
            allow_mock=payload.allow_mock,
            is_active=payload.is_active,
            commit=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if r is None:
        raise HTTPException(status_code=404, detail="BuyRule not found.")
    return BuyRuleSchema(
        id=r.id,
        name=r.name,
        wallet_id=r.wallet_id,
        wallet_code=r.wallet.code,
        collection=r.collection,
        model=r.model,
        backdrop=r.backdrop,
        symbol=r.symbol,
        currency=r.currency,
        max_buy_price=r.max_buy_price,
        min_discount_pct=r.min_discount_pct,
        min_expected_profit=r.min_expected_profit,
        require_known_fees=r.require_known_fees,
        allow_mock=r.allow_mock,
        is_active=r.is_active,
    )


@router.post("/evaluate", response_model=DryRunOpportunitySchema)
def evaluate_opportunity(
    payload: EvaluateRequestSchema, db: Session = Depends(get_db)
) -> DryRunOpportunitySchema:
    """Evaluate a listing against a BuyRule in strict dry-run mode (no real purchase)."""
    settings = get_settings()
    try:
        view = _service.evaluate_opportunity(
            db,
            rule_id=payload.rule_id,
            listing_id=payload.listing_id,
            include_mock=payload.include_mock,
            app_env=settings.app_env,
            ttl_map=settings.source_freshness_ttl_seconds,
            clock_skew_tolerance_seconds=settings.clock_skew_tolerance_seconds,
            persist=True,
            commit=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return DryRunOpportunitySchema(
        id=view.id,
        rule_id=view.rule_id,
        rule_name=view.rule_name,
        listing_id=view.listing_id,
        reference_listing_id=view.reference_listing_id,
        wallet_id=view.wallet_id,
        wallet_code=view.wallet_code,
        wallet_remaining_budget=view.wallet_remaining_budget,
        decision=view.decision,
        currency=view.currency,
        candidate_price=view.candidate_price,
        reference_price=view.reference_price,
        price_diff=view.price_diff,
        discount_pct=view.discount_pct,
        known_fees=view.known_fees,
        expected_net_profit=view.expected_net_profit,
        expected_roi_pct=view.expected_roi_pct,
        reasons=view.reasons,
        is_test_mock=view.is_test_mock,
        evaluated_at=view.evaluated_at,
    )


@router.get("", response_model=PaginatedOpportunitiesSchema)
def list_opportunities(
    rule_id: int | None = Query(default=None),
    decision: str | None = Query(default=None),
    include_mock: bool = Query(default=False),
    page: int = Query(default=1),
    page_size: int = Query(default=50),
    db: Session = Depends(get_db),
) -> PaginatedOpportunitiesSchema:
    """List dry-run opportunity evaluations and their decision reasons."""
    settings = get_settings()
    try:
        items, total = _service.list_opportunities(
            db,
            rule_id=rule_id,
            decision=decision,
            include_mock=include_mock,
            app_env=settings.app_env,
            page=page,
            page_size=page_size,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return PaginatedOpportunitiesSchema(
        items=[
            DryRunOpportunitySchema(
                id=v.id,
                rule_id=v.rule_id,
                rule_name=v.rule_name,
                listing_id=v.listing_id,
                reference_listing_id=v.reference_listing_id,
                wallet_id=v.wallet_id,
                wallet_code=v.wallet_code,
                wallet_remaining_budget=v.wallet_remaining_budget,
                decision=v.decision,
                currency=v.currency,
                candidate_price=v.candidate_price,
                reference_price=v.reference_price,
                price_diff=v.price_diff,
                discount_pct=v.discount_pct,
                known_fees=v.known_fees,
                expected_net_profit=v.expected_net_profit,
                expected_roi_pct=v.expected_roi_pct,
                reasons=v.reasons,
                is_test_mock=v.is_test_mock,
                evaluated_at=v.evaluated_at,
            )
            for v in items
        ],
        total=total,
        page=page,
        page_size=page_size,
    )
