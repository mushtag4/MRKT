"""REST API endpoints for Buy Rules, Simulated Wallets, and Dry-run Opportunities."""

from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.modules.auth.audit import AuditService
from app.modules.auth.dependencies import get_client_ip, require_roles
from app.modules.rules.engine import PermissionDeniedError, RuleEngineService
from app.modules.users.models import User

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
    min_roi_pct: Decimal = Field(default=Decimal("0.00"), ge=0)
    transaction_cost: Decimal = Field(default=Decimal("0"), ge=0)
    conversion_cost: Decimal = Field(default=Decimal("0"), ge=0)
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
    min_roi_pct: Decimal | None = Field(default=None, ge=0)
    transaction_cost: Decimal | None = Field(default=None, ge=0)
    conversion_cost: Decimal | None = Field(default=None, ge=0)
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
    min_roi_pct: Decimal = Decimal("0.00")
    transaction_cost: Decimal = Decimal("0")
    conversion_cost: Decimal = Decimal("0")
    require_known_fees: bool
    allow_mock: bool
    is_active: bool


class BuyRuleCloneSchema(BaseModel):
    name: str | None = Field(default=None, max_length=128)


class KillSwitchStateSchema(BaseModel):
    kill_switch_enabled: bool
    reason: str | None = None
    updated_by_user_id: int | None = None
    updated_at: datetime


class KillSwitchUpdateSchema(BaseModel):
    enabled: bool
    reason: str | None = Field(default=None, max_length=512)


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
def list_wallets(
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST")),
    db: Session = Depends(get_db),
) -> list[WalletSchema]:
    """List simulated buy wallets and treasury budgets scoped by ownership."""
    is_admin = "ADMIN" in current_user.role_codes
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
        for w in _service.list_wallets(db, owner_user_id=current_user.id, is_admin=is_admin)
    ]


@router.post("/wallets", response_model=WalletSchema, status_code=201)
def create_wallet(
    payload: WalletCreateSchema,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> WalletSchema:
    """Create a simulated buy wallet or treasury budget owned by current_user."""
    try:
        w = _service.create_wallet(
            db,
            code=payload.code,
            name=payload.name,
            role=payload.role,
            currency=payload.currency,
            max_budget=payload.max_budget,
            owner_user_id=current_user.id,
            commit=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="WALLET_CREATED",
        status="SUCCESS",
        target_type="wallet",
        target_id=str(w.id),
        ip_address=get_client_ip(request),
    )
    db.commit()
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
def list_rules(
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST")),
    db: Session = Depends(get_db),
) -> list[BuyRuleSchema]:
    """List configured buy rules scoped by ownership."""
    is_admin = "ADMIN" in current_user.role_codes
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
            min_roi_pct=r.min_roi_pct,
            transaction_cost=r.transaction_cost,
            conversion_cost=r.conversion_cost,
            require_known_fees=r.require_known_fees,
            allow_mock=r.allow_mock,
            is_active=r.is_active,
        )
        for r in _service.list_rules(db, owner_user_id=current_user.id, is_admin=is_admin)
    ]


@router.post("/rules", response_model=BuyRuleSchema, status_code=201)
def create_rule(
    payload: BuyRuleCreateSchema,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> BuyRuleSchema:
    """Create a new buy evaluation rule bound to an owned wallet."""
    is_admin = "ADMIN" in current_user.role_codes
    try:
        r = _service.create_rule(
            db,
            name=payload.name,
            wallet_id=payload.wallet_id,
            currency=payload.currency,
            max_buy_price=payload.max_buy_price,
            min_discount_pct=payload.min_discount_pct,
            min_expected_profit=payload.min_expected_profit,
            min_roi_pct=payload.min_roi_pct,
            transaction_cost=payload.transaction_cost,
            conversion_cost=payload.conversion_cost,
            collection=payload.collection,
            model=payload.model,
            backdrop=payload.backdrop,
            symbol=payload.symbol,
            require_known_fees=payload.require_known_fees,
            allow_mock=payload.allow_mock,
            owner_user_id=current_user.id,
            is_admin=is_admin,
            commit=True,
        )
    except PermissionDeniedError as exc:
        AuditService.log_event(
            db,
            actor_user_id=current_user.id,
            action="ACCESS_DENIED_CROSS_OWNER",
            status="FAILURE",
            target_type="wallet",
            target_id=str(payload.wallet_id),
            ip_address=get_client_ip(request),
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="RULE_CREATED",
        status="SUCCESS",
        target_type="rule",
        target_id=str(r.id),
        ip_address=get_client_ip(request),
    )
    db.commit()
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
        min_roi_pct=r.min_roi_pct,
        transaction_cost=r.transaction_cost,
        conversion_cost=r.conversion_cost,
        require_known_fees=r.require_known_fees,
        allow_mock=r.allow_mock,
        is_active=r.is_active,
    )


@router.patch("/rules/{rule_id}", response_model=BuyRuleSchema)
def update_rule(
    rule_id: int,
    payload: BuyRuleUpdateSchema,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> BuyRuleSchema:
    """Update an existing buy evaluation rule (owner or ADMIN)."""
    is_admin = "ADMIN" in current_user.role_codes
    try:
        r = _service.update_rule(
            db,
            rule_id,
            name=payload.name,
            max_buy_price=payload.max_buy_price,
            min_discount_pct=payload.min_discount_pct,
            min_expected_profit=payload.min_expected_profit,
            min_roi_pct=payload.min_roi_pct,
            transaction_cost=payload.transaction_cost,
            conversion_cost=payload.conversion_cost,
            require_known_fees=payload.require_known_fees,
            allow_mock=payload.allow_mock,
            is_active=payload.is_active,
            actor_user_id=current_user.id,
            is_admin=is_admin,
            commit=True,
        )
    except PermissionDeniedError as exc:
        AuditService.log_event(
            db,
            actor_user_id=current_user.id,
            action="ACCESS_DENIED_CROSS_OWNER",
            status="FAILURE",
            target_type="rule",
            target_id=str(rule_id),
            ip_address=get_client_ip(request),
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if r is None:
        raise HTTPException(status_code=404, detail="BuyRule not found.")
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="RULE_UPDATED",
        status="SUCCESS",
        target_type="rule",
        target_id=str(r.id),
        ip_address=get_client_ip(request),
    )
    db.commit()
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
        min_roi_pct=r.min_roi_pct,
        transaction_cost=r.transaction_cost,
        conversion_cost=r.conversion_cost,
        require_known_fees=r.require_known_fees,
        allow_mock=r.allow_mock,
        is_active=r.is_active,
    )


@router.post("/rules/{rule_id}/clone", response_model=BuyRuleSchema, status_code=201)
def clone_rule(
    rule_id: int,
    payload: BuyRuleCloneSchema,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> BuyRuleSchema:
    """Clone a BuyRule into a new inactive rule with zero history (FR-01)."""
    is_admin = "ADMIN" in current_user.role_codes
    try:
        r = _service.clone_rule(
            db,
            rule_id,
            new_name=payload.name,
            actor_user_id=current_user.id,
            is_admin=is_admin,
            commit=True,
        )
    except PermissionDeniedError as exc:
        AuditService.log_event(
            db,
            actor_user_id=current_user.id,
            action="ACCESS_DENIED_CROSS_OWNER",
            status="FAILURE",
            target_type="rule",
            target_id=str(rule_id),
            ip_address=get_client_ip(request),
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    if r is None:
        raise HTTPException(status_code=404, detail="BuyRule not found.")
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="RULE_CLONED",
        status="SUCCESS",
        target_type="rule",
        target_id=str(r.id),
        ip_address=get_client_ip(request),
        details={"source_rule_id": rule_id},
    )
    db.commit()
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
        min_roi_pct=r.min_roi_pct,
        transaction_cost=r.transaction_cost,
        conversion_cost=r.conversion_cost,
        require_known_fees=r.require_known_fees,
        allow_mock=r.allow_mock,
        is_active=r.is_active,
    )


@router.get("/kill-switch", response_model=KillSwitchStateSchema)
def get_kill_switch(
    _: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST")),
    db: Session = Depends(get_db),
) -> KillSwitchStateSchema:
    """Read the Global Kill Switch state (FR-29)."""
    state = _service.get_kill_switch_state(db)
    return KillSwitchStateSchema(
        kill_switch_enabled=state.kill_switch_enabled,
        reason=state.reason,
        updated_by_user_id=state.updated_by_user_id,
        updated_at=state.updated_at,
    )


@router.put("/kill-switch", response_model=KillSwitchStateSchema)
def update_kill_switch(
    payload: KillSwitchUpdateSchema,
    request: Request,
    admin_user: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
) -> KillSwitchStateSchema:
    """Enable or disable the Global Kill Switch (ADMIN only, audit logged)."""
    state = _service.set_kill_switch(
        db,
        enabled=payload.enabled,
        reason=payload.reason,
        actor_user_id=admin_user.id,
        commit=True,
    )
    AuditService.log_event(
        db,
        actor_user_id=admin_user.id,
        action="KILL_SWITCH_ENABLED" if payload.enabled else "KILL_SWITCH_DISABLED",
        status="SUCCESS",
        target_type="system_control_state",
        target_id="1",
        ip_address=get_client_ip(request),
        details={"enabled": payload.enabled, "reason": payload.reason},
    )
    db.commit()
    return KillSwitchStateSchema(
        kill_switch_enabled=state.kill_switch_enabled,
        reason=state.reason,
        updated_by_user_id=state.updated_by_user_id,
        updated_at=state.updated_at,
    )


@router.post("/evaluate", response_model=DryRunOpportunitySchema)
def evaluate_opportunity(
    payload: EvaluateRequestSchema,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> DryRunOpportunitySchema:
    """Evaluate a listing against a BuyRule in strict dry-run mode (owner or ADMIN)."""
    settings = get_settings()
    is_admin = "ADMIN" in current_user.role_codes
    try:
        view = _service.evaluate_opportunity(
            db,
            rule_id=payload.rule_id,
            listing_id=payload.listing_id,
            include_mock=payload.include_mock,
            app_env=settings.app_env,
            ttl_map=settings.source_freshness_ttl_seconds,
            clock_skew_tolerance_seconds=settings.clock_skew_tolerance_seconds,
            actor_user_id=current_user.id,
            is_admin=is_admin,
            persist=True,
            commit=True,
        )
    except PermissionDeniedError as exc:
        AuditService.log_event(
            db,
            actor_user_id=current_user.id,
            action="ACCESS_DENIED_CROSS_OWNER",
            status="FAILURE",
            target_type="rule",
            target_id=str(payload.rule_id),
            ip_address=get_client_ip(request),
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="OPPORTUNITY_EVALUATED",
        status="SUCCESS",
        target_type="opportunity",
        target_id=str(view.id),
        ip_address=get_client_ip(request),
        details={"decision": view.decision},
    )
    db.commit()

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
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST")),
    db: Session = Depends(get_db),
) -> PaginatedOpportunitiesSchema:
    """List dry-run opportunity evaluations scoped by ownership."""
    settings = get_settings()
    is_admin = "ADMIN" in current_user.role_codes
    try:
        items, total = _service.list_opportunities(
            db,
            rule_id=rule_id,
            decision=decision,
            include_mock=include_mock,
            app_env=settings.app_env,
            owner_user_id=current_user.id,
            is_admin=is_admin,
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
