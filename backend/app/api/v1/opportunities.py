"""REST API endpoints for Buy Rules, Kill Switch, and Opportunity Evaluations (V1)."""

from datetime import datetime
from decimal import Decimal
import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.modules.auth.audit import AuditService
from app.modules.auth.dependencies import get_client_ip, require_roles
from app.modules.listings.catalog_service import GiftCatalogService
from app.modules.rules.engine import (
    DryRunOpportunityView,
    MatchRunSummary,
    PermissionDeniedError,
    RuleEngineService,
)
from app.modules.rules.models import BuyRule
from app.modules.users.models import User

router = APIRouter(prefix="/opportunities", tags=["opportunities"])
_service = RuleEngineService()
_catalog = GiftCatalogService()


class BuyRuleCreateSchema(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    currency: str = Field(default="TON")
    max_buy_price: Decimal = Field(..., gt=0)
    min_discount_pct: Decimal = Field(default=Decimal("0.00"), ge=0)
    min_expected_profit: Decimal = Field(default=Decimal("0"), ge=0)
    min_roi_pct: Decimal = Field(default=Decimal("0.00"), ge=0)
    transaction_cost: Decimal = Field(default=Decimal("0"), ge=0)
    conversion_cost: Decimal = Field(default=Decimal("0"), ge=0)
    collection: str | None = None
    collection_id: int | None = Field(default=None, ge=1)
    collection_ids: list[int] = Field(default_factory=list)
    model: str | None = None
    backdrop: str | None = None
    symbol: str | None = None
    gift_number: int | None = Field(default=None, ge=1)
    attribute_filters: dict[str, list[str]] = Field(default_factory=dict)
    allowed_account_ids: list[int] = Field(default_factory=list)
    require_known_fees: bool = True
    allow_mock: bool = False


class BuyRuleAccountInfoSchema(BaseModel):
    id: int
    account_code: str
    display_name: str
    connection_state: str
    is_active: bool
    last_balance_amount: Decimal | None = None
    last_balance_currency: str | None = None
    is_operation_locked: bool = False
    is_eligible_now: bool = False
    ineligibility_reason: str | None = None


class BuyRuleUpdateSchema(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    currency: str | None = None
    collection: str | None = None
    collection_id: int | None = Field(default=None, ge=1)
    collection_ids: list[int] | None = None
    model: str | None = None
    backdrop: str | None = None
    symbol: str | None = None
    gift_number: int | None = Field(default=None, ge=1)
    attribute_filters: dict[str, list[str]] | None = None
    allowed_account_ids: list[int] | None = None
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
    collection: str | None
    collection_ids: list[int] = Field(default_factory=list)
    model: str | None
    backdrop: str | None
    symbol: str | None
    gift_number: int | None
    attribute_filters: dict[str, list[str]] = Field(default_factory=dict)
    allowed_account_ids: list[int]
    allowed_account_codes: list[str]
    allowed_accounts: list[BuyRuleAccountInfoSchema] = Field(default_factory=list)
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
    selected_account_id: int | None
    selected_account_code: str | None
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
    collection: str | None = None
    model: str | None = None
    backdrop: str | None = None
    symbol: str | None = None
    gift_number: int | None = None
    source_code: str | None = None
    observed_at: datetime | None = None
    telegram_emoji: str | None = None


class MatchRequestSchema(BaseModel):
    rule_id: int | None = Field(default=None, ge=1)
    source_code: str | None = None
    include_mock: bool = False


class MatchRunSummarySchema(BaseModel):
    checked: int
    created: int
    updated: int
    approved: int
    rejected: int
    insufficient_data: int
    errors: int
    error_details: list[str] = Field(default_factory=list)


class CatalogCollectionOptionSchema(BaseModel):
    id: int
    slug: str
    name: str
    listing_count: int
    fresh_count: int = 0
    floor_price: Decimal | None = None
    floor_currency: str | None = None
    last_observed_at: datetime | None = None
    freshness_status: str | None = None
    telegram_gift_id: int | None = None
    telegram_emoji: str | None = None


class CatalogAttributeOptionSchema(BaseModel):
    value: str
    listing_count: int
    floor_price: Decimal | None = None
    floor_currency: str | None = None
    telegram_id: int | None = None
    emoji: str | None = None
    center_color: str | None = None
    edge_color: str | None = None
    pattern_color: str | None = None
    text_color: str | None = None
    rarity_permille: int | None = None


class CatalogAttributeGroupSchema(BaseModel):
    key: str
    tl_type: str
    display_label: str
    supports_multi_select: bool = True
    options: list[CatalogAttributeOptionSchema] = Field(default_factory=list)


class CatalogTraitOptionSchema(BaseModel):
    value: str
    listing_count: int
    floor_price: Decimal | None = None
    floor_currency: str | None = None


class CatalogGiftNumberOptionSchema(BaseModel):
    gift_number: int
    listing_id: int
    price: Decimal
    currency: str
    observed_at: datetime


class CatalogSummarySchema(BaseModel):
    matching_count: int
    fresh_count: int
    floor_price: Decimal | None
    floor_currency: str | None
    price_source: str | None
    last_observed_at: datetime | None
    freshness_status: str | None
    missing_fields: list[str]


class GiftCatalogResponseSchema(BaseModel):
    source_code: str
    resolved_collection_id: int | None
    resolved_collection_name: str | None
    collections: list[CatalogCollectionOptionSchema]
    attributes: list[CatalogAttributeGroupSchema] = Field(default_factory=list)
    models: list[CatalogTraitOptionSchema]
    backdrops: list[CatalogTraitOptionSchema]
    symbols: list[CatalogTraitOptionSchema]
    gift_numbers: list[CatalogGiftNumberOptionSchema]
    summary: CatalogSummarySchema


class PaginatedOpportunitiesSchema(BaseModel):
    items: list[DryRunOpportunitySchema]
    total: int
    page: int
    page_size: int


def _account_eligibility_for_rule(
    acc, rule: BuyRule
) -> tuple[bool, str | None]:
    if not acc.is_active:
        return False, "Account is inactive"
    if acc.connection_state != "CONNECTED":
        return False, f"connection_state={acc.connection_state}"
    if acc.active_operation_lock is not None:
        return False, "Operation in progress"
    bal_amount, _ = acc.get_verified_balance_for_currency(rule.currency)
    if bal_amount is None:
        return False, f"{rule.currency} balance unavailable"
    if bal_amount < rule.max_buy_price:
        return False, f"Insufficient {rule.currency} balance ({bal_amount} < {rule.max_buy_price})"
    return True, None


def _rule_to_schema(r: BuyRule) -> BuyRuleSchema:
    allowed_links = [lnk for lnk in r.account_links if lnk.is_allowed]
    c_ids: list[int] = []
    attr_filters: dict[str, list[str]] = {}
    if r.criteria_json:
        try:
            parsed = json.loads(r.criteria_json)
            c_ids = [int(x) for x in parsed.get("collection_ids") or []]
            attr_filters = {
                str(k): [str(v) for v in vals]
                for k, vals in (parsed.get("attribute_filters") or {}).items()
            }
        except ValueError:
            pass
    account_infos: list[BuyRuleAccountInfoSchema] = []
    for lnk in allowed_links:
        acc = lnk.account
        if acc is None:
            continue
        eligible, reason = _account_eligibility_for_rule(acc, r)
        account_infos.append(
            BuyRuleAccountInfoSchema(
                id=acc.id,
                account_code=acc.account_code,
                display_name=acc.display_name,
                connection_state=acc.connection_state,
                is_active=acc.is_active,
                last_balance_amount=acc.last_balance_amount,
                last_balance_currency=acc.last_balance_currency,
                is_operation_locked=acc.active_operation_lock is not None,
                is_eligible_now=eligible,
                ineligibility_reason=reason,
            )
        )
    return BuyRuleSchema(
        id=r.id,
        name=r.name,
        collection=r.collection,
        collection_ids=c_ids,
        model=r.model,
        backdrop=r.backdrop,
        symbol=r.symbol,
        gift_number=r.gift_number,
        attribute_filters=attr_filters,
        allowed_account_ids=[lnk.account_id for lnk in allowed_links],
        allowed_account_codes=[lnk.account.account_code for lnk in allowed_links if lnk.account is not None],
        allowed_accounts=account_infos,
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


@router.get("/rules", response_model=list[BuyRuleSchema])
def list_rules(
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST")),
    db: Session = Depends(get_db),
) -> list[BuyRuleSchema]:
    is_admin = "ADMIN" in current_user.role_codes
    return [
        _rule_to_schema(r)
        for r in _service.list_rules(db, owner_user_id=current_user.id, is_admin=is_admin)
    ]


@router.post("/rules", response_model=BuyRuleSchema, status_code=201)
def create_rule(
    payload: BuyRuleCreateSchema,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> BuyRuleSchema:
    is_admin = "ADMIN" in current_user.role_codes
    try:
        r = _service.create_rule(
            db,
            name=payload.name,
            currency=payload.currency,
            max_buy_price=payload.max_buy_price,
            min_discount_pct=payload.min_discount_pct,
            min_expected_profit=payload.min_expected_profit,
            min_roi_pct=payload.min_roi_pct,
            transaction_cost=payload.transaction_cost,
            conversion_cost=payload.conversion_cost,
            collection=payload.collection,
            collection_id=payload.collection_id,
            collection_ids=payload.collection_ids,
            model=payload.model,
            backdrop=payload.backdrop,
            symbol=payload.symbol,
            gift_number=payload.gift_number,
            attribute_filters=payload.attribute_filters,
            allowed_account_ids=payload.allowed_account_ids,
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
            target_type="rule",
            target_id="new",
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
    return _rule_to_schema(r)


@router.patch("/rules/{rule_id}", response_model=BuyRuleSchema)
def update_rule(
    rule_id: int,
    payload: BuyRuleUpdateSchema,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> BuyRuleSchema:
    is_admin = "ADMIN" in current_user.role_codes
    try:
        r = _service.update_rule(
            db,
            rule_id,
            name=payload.name,
            currency=payload.currency,
            collection=payload.collection,
            collection_id=payload.collection_id,
            collection_ids=payload.collection_ids,
            model=payload.model,
            backdrop=payload.backdrop,
            symbol=payload.symbol,
            gift_number=payload.gift_number,
            attribute_filters=payload.attribute_filters,
            allowed_account_ids=payload.allowed_account_ids,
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
    return _rule_to_schema(r)


@router.post("/rules/{rule_id}/clone", response_model=BuyRuleSchema, status_code=201)
def clone_rule(
    rule_id: int,
    payload: BuyRuleCloneSchema,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> BuyRuleSchema:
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
    return _rule_to_schema(r)


@router.get("/kill-switch", response_model=KillSwitchStateSchema)
def get_kill_switch(
    _: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST")),
    db: Session = Depends(get_db),
) -> KillSwitchStateSchema:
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


def _opp_view_to_schema(v: DryRunOpportunityView) -> DryRunOpportunitySchema:
    return DryRunOpportunitySchema(
        id=v.id,
        rule_id=v.rule_id,
        rule_name=v.rule_name,
        listing_id=v.listing_id,
        reference_listing_id=v.reference_listing_id,
        selected_account_id=v.selected_account_id,
        selected_account_code=v.selected_account_code,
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
        collection=v.collection,
        model=v.model,
        backdrop=v.backdrop,
        symbol=v.symbol,
        gift_number=v.gift_number,
        source_code=v.source_code,
        observed_at=v.observed_at,
        telegram_emoji=v.telegram_emoji,
    )


@router.get("/gift-catalog", response_model=GiftCatalogResponseSchema)
def get_gift_catalog(
    collection_id: int | None = Query(default=None, ge=1),
    collection_ids: str | None = Query(default=None),
    collection: str | None = Query(default=None),
    model: str | None = Query(default=None),
    backdrop: str | None = Query(default=None),
    symbol: str | None = Query(default=None),
    gift_number: int | None = Query(default=None, ge=1),
    attribute_filters_json: str | None = Query(default=None),
    currency: str | None = Query(default=None),
    source_code: str = Query(default="telegram_native"),
    _: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST")),
    db: Session = Depends(get_db),
) -> GiftCatalogResponseSchema:
    settings = get_settings()
    parsed_col_ids: list[int] = []
    if collection_ids:
        for part in collection_ids.split(","):
            part = part.strip()
            if part.isdigit():
                parsed_col_ids.append(int(part))
    parsed_attr_filters: dict[str, list[str]] = {}
    if attribute_filters_json:
        try:
            raw_obj = json.loads(attribute_filters_json)
            if isinstance(raw_obj, dict):
                for k, vals in raw_obj.items():
                    if isinstance(vals, list):
                        clean_vals = [str(v).strip() for v in vals if str(v).strip()]
                        if clean_vals:
                            parsed_attr_filters[str(k)] = clean_vals
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Invalid attribute_filters_json") from exc

    res = _catalog.get_catalog(
        db,
        collection_id=collection_id,
        collection_ids=parsed_col_ids or None,
        collection=collection,
        model=model,
        backdrop=backdrop,
        symbol=symbol,
        gift_number=gift_number,
        attribute_filters=parsed_attr_filters or None,
        currency=currency,
        source_code=source_code,
        ttl_map=settings.source_freshness_ttl_seconds,
        clock_skew_tolerance_seconds=settings.clock_skew_tolerance_seconds,
    )
    return GiftCatalogResponseSchema(
        source_code=res.source_code,
        resolved_collection_id=res.resolved_collection_id,
        resolved_collection_name=res.resolved_collection_name,
        collections=[
            CatalogCollectionOptionSchema(
                id=c.id,
                slug=c.slug,
                name=c.name,
                listing_count=c.listing_count,
                fresh_count=c.fresh_count,
                floor_price=c.floor_price,
                floor_currency=c.floor_currency,
                last_observed_at=c.last_observed_at,
                freshness_status=c.freshness_status,
                telegram_gift_id=c.telegram_gift_id,
                telegram_emoji=c.telegram_emoji,
            )
            for c in res.collections
        ],
        attributes=[
            CatalogAttributeGroupSchema(
                key=grp.key,
                tl_type=grp.tl_type,
                display_label=grp.display_label,
                supports_multi_select=grp.supports_multi_select,
                options=[
                    CatalogAttributeOptionSchema(
                        value=o.value,
                        listing_count=o.listing_count,
                        floor_price=o.floor_price,
                        floor_currency=o.floor_currency,
                        telegram_id=o.telegram_id,
                        emoji=o.emoji,
                        center_color=o.center_color,
                        edge_color=o.edge_color,
                        pattern_color=o.pattern_color,
                        text_color=o.text_color,
                        rarity_permille=o.rarity_permille,
                    )
                    for o in grp.options
                ],
            )
            for grp in res.attributes
        ],
        models=[
            CatalogTraitOptionSchema(
                value=m.value,
                listing_count=m.listing_count,
                floor_price=m.floor_price,
                floor_currency=m.floor_currency,
            )
            for m in res.models
        ],
        backdrops=[
            CatalogTraitOptionSchema(value=b.value, listing_count=b.listing_count) for b in res.backdrops
        ],
        symbols=[CatalogTraitOptionSchema(value=s.value, listing_count=s.listing_count) for s in res.symbols],
        gift_numbers=[
            CatalogGiftNumberOptionSchema(
                gift_number=g.gift_number,
                listing_id=g.listing_id,
                price=g.price,
                currency=g.currency,
                observed_at=g.observed_at,
            )
            for g in res.gift_numbers
        ],
        summary=CatalogSummarySchema(
            matching_count=res.summary.matching_count,
            fresh_count=res.summary.fresh_count,
            floor_price=res.summary.floor_price,
            floor_currency=res.summary.floor_currency,
            price_source=res.summary.price_source,
            last_observed_at=res.summary.last_observed_at,
            freshness_status=res.summary.freshness_status,
            missing_fields=res.summary.missing_fields,
        ),
    )


@router.post("/evaluate", response_model=DryRunOpportunitySchema)
def evaluate_opportunity(
    payload: EvaluateRequestSchema,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> DryRunOpportunitySchema:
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
        details={"decision": view.decision, "selected_account_id": view.selected_account_id},
    )
    db.commit()

    return _opp_view_to_schema(view)


@router.post("/match", response_model=MatchRunSummarySchema)
def run_matching(
    payload: MatchRequestSchema,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> MatchRunSummarySchema:
    settings = get_settings()
    is_admin = "ADMIN" in current_user.role_codes
    try:
        summary: MatchRunSummary = _service.match_active_listings(
            db,
            rule_id=payload.rule_id,
            source_code=payload.source_code,
            include_mock=payload.include_mock,
            app_env=settings.app_env,
            ttl_map=settings.source_freshness_ttl_seconds,
            clock_skew_tolerance_seconds=settings.clock_skew_tolerance_seconds,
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
            target_id=str(payload.rule_id or "all"),
            ip_address=get_client_ip(request),
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="OPPORTUNITIES_MATCH_RUN",
        status="SUCCESS",
        target_type="opportunity_batch",
        target_id=str(payload.rule_id or "all"),
        ip_address=get_client_ip(request),
        details={
            "checked": summary.checked,
            "created": summary.created,
            "updated": summary.updated,
            "approved": summary.approved,
            "rejected": summary.rejected,
            "insufficient_data": summary.insufficient_data,
            "errors": summary.errors,
        },
    )
    db.commit()
    return MatchRunSummarySchema(
        checked=summary.checked,
        created=summary.created,
        updated=summary.updated,
        approved=summary.approved,
        rejected=summary.rejected,
        insufficient_data=summary.insufficient_data,
        errors=summary.errors,
        error_details=summary.error_details,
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
        items=[_opp_view_to_schema(v) for v in items],
        total=total,
        page=page,
        page_size=page_size,
    )
