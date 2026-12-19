"""Rule Engine & V1 Opportunity Evaluator (bound to TelegramAccounts, zero virtual wallets)."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import json
from typing import Literal

from sqlalchemy import and_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.modules.accounts.models import TelegramAccount
from app.modules.execution.service import AccountAllocationService
from app.modules.gifts.models import GiftIdentityModel
from app.modules.listings.models import MarketListing
from app.modules.marketplaces.contracts import ListingStatus
from app.modules.marketplaces.models import SourceStatus
from app.modules.marketplaces.policies import (
    FreshnessStatus,
    build_mock_filter,
    classify_freshness,
    ensure_utc,
    is_complete_gift_identity,
    quantize_percent,
    validate_mock_inclusion,
    validate_supported_currency,
)
from app.modules.pricing.comparison_service import CrossMarketComparisonService
from app.modules.pricing.fx import FxRateQuote
from app.modules.rules.models import BuyRule, BuyRuleAccount, DryRunOpportunity, SystemControlState
from app.modules.users.models import User


class PermissionDeniedError(PermissionError):
    """Raised when a non-admin user attempts to access or modify another user's resource."""


OpportunityDecision = Literal[
    "APPROVED_FOR_DRY_RUN",
    "REJECTED_PRICE_LIMIT",
    "REJECTED_DISCOUNT",
    "REJECTED_PROFIT",
    "REJECTED_ROI",
    "REJECTED_NO_ELIGIBLE_ACCOUNT",
    "REJECTED_INSUFFICIENT_BALANCE",
    "REJECTED_ACCOUNT_CONFLICT",
    "REJECTED_ACCOUNT_DISCONNECTED",
    "REJECTED_CURRENCY",
    "REJECTED_STALE_DATA",
    "REJECTED_DUPLICATE",
    "REJECTED_KILL_SWITCH",
    "INSUFFICIENT_DATA",
]


@dataclass(frozen=True, slots=True)
class DryRunOpportunityView:
    """Serialized view of an opportunity evaluation and allocated Telegram account."""

    id: int | None
    rule_id: int
    rule_name: str
    listing_id: int
    reference_listing_id: int | None
    selected_account_id: int | None
    selected_account_code: str | None
    decision: OpportunityDecision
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


def _to_opportunity_view(
    row: DryRunOpportunity,
    rule_name: str,
    account: TelegramAccount | None,
) -> DryRunOpportunityView:
    return DryRunOpportunityView(
        id=row.id,
        rule_id=row.rule_id,
        rule_name=rule_name,
        listing_id=row.listing_id,
        reference_listing_id=row.reference_listing_id,
        selected_account_id=row.selected_account_id,
        selected_account_code=account.account_code if account is not None else None,
        decision=row.decision,  # type: ignore[arg-type]
        currency=row.currency,
        candidate_price=row.candidate_price,
        reference_price=row.reference_price,
        price_diff=row.price_diff,
        discount_pct=row.discount_pct,
        known_fees=row.known_fees,
        expected_net_profit=row.expected_net_profit,
        expected_roi_pct=row.expected_roi_pct,
        reasons=json.loads(row.reasons_json),
        is_test_mock=row.is_test_mock,
        evaluated_at=ensure_utc(row.evaluated_at),
    )


class RuleEngineService:
    """Evaluates buy opportunities against BuyRules and eligible TelegramAccounts."""

    def __init__(self) -> None:
        self._comparison = CrossMarketComparisonService()

    def _resolve_owner_user_id(self, db: Session, owner_user_id: int | None) -> int:
        if owner_user_id is not None:
            return owner_user_id
        fallback = db.scalar(select(User.id).order_by(User.id.asc()).limit(1))
        if fallback is None:
            raise ValueError("owner_user_id is required; no user exists in database.")
        return fallback

    def _sync_rule_accounts(
        self,
        db: Session,
        *,
        rule: BuyRule,
        allowed_account_ids: list[int],
        owner_user_id: int,
        is_admin: bool,
    ) -> None:
        # Clear existing links and bind validated eligible accounts
        rule.account_links.clear()
        db.flush()
        seen: set[int] = set()
        for priority, acc_id in enumerate(allowed_account_ids):
            if acc_id in seen:
                continue
            seen.add(acc_id)
            acc = db.get(TelegramAccount, acc_id)
            if acc is None:
                raise ValueError(f"TelegramAccount {acc_id} not found.")
            if not is_admin and acc.owner_user_id != owner_user_id:
                raise PermissionDeniedError("Cannot bind a BuyRule to another user's Telegram account.")
            rule.account_links.append(
                BuyRuleAccount(
                    rule_id=rule.id,
                    account_id=acc.id,
                    priority=priority,
                    is_allowed=True,
                )
            )
        db.flush()

    def create_rule(
        self,
        db: Session,
        *,
        name: str,
        currency: str,
        max_buy_price: Decimal,
        min_discount_pct: Decimal = Decimal("0.00"),
        min_expected_profit: Decimal = Decimal("0"),
        min_roi_pct: Decimal = Decimal("0.00"),
        transaction_cost: Decimal = Decimal("0"),
        conversion_cost: Decimal = Decimal("0"),
        collection: str | None = None,
        model: str | None = None,
        backdrop: str | None = None,
        symbol: str | None = None,
        gift_number: int | None = None,
        allowed_account_ids: list[int] | None = None,
        require_known_fees: bool = True,
        allow_mock: bool = False,
        owner_user_id: int | None = None,
        is_admin: bool = True,
        commit: bool = True,
    ) -> BuyRule:
        normalized_currency = validate_supported_currency(currency)
        resolved_owner = self._resolve_owner_user_id(db, owner_user_id)
        if max_buy_price <= Decimal("0"):
            raise ValueError("max_buy_price must be positive.")
        if min_discount_pct < Decimal("0") or min_expected_profit < Decimal("0"):
            raise ValueError("min_discount_pct and min_expected_profit must be non-negative.")
        if min_roi_pct < Decimal("0") or transaction_cost < Decimal("0") or conversion_cost < Decimal("0"):
            raise ValueError("min_roi_pct, transaction_cost, and conversion_cost must be non-negative.")
        if gift_number is not None and gift_number <= 0:
            raise ValueError("gift_number must be positive.")

        rule = BuyRule(
            owner_user_id=resolved_owner,
            name=name.strip(),
            collection=collection.strip() if collection else None,
            model=model.strip() if model else None,
            backdrop=backdrop.strip() if backdrop else None,
            symbol=symbol.strip() if symbol else None,
            gift_number=gift_number,
            currency=normalized_currency,
            max_buy_price=max_buy_price,
            min_discount_pct=min_discount_pct,
            min_expected_profit=min_expected_profit,
            min_roi_pct=min_roi_pct,
            transaction_cost=transaction_cost,
            conversion_cost=conversion_cost,
            require_known_fees=require_known_fees,
            allow_mock=allow_mock,
            is_active=True,
        )
        db.add(rule)
        db.flush()
        if allowed_account_ids is not None:
            self._sync_rule_accounts(
                db,
                rule=rule,
                allowed_account_ids=allowed_account_ids,
                owner_user_id=resolved_owner,
                is_admin=is_admin,
            )
        if commit:
            db.commit()
            db.refresh(rule)
        return rule

    def update_rule(
        self,
        db: Session,
        rule_id: int,
        *,
        name: str | None = None,
        gift_number: int | None = None,
        allowed_account_ids: list[int] | None = None,
        max_buy_price: Decimal | None = None,
        min_discount_pct: Decimal | None = None,
        min_expected_profit: Decimal | None = None,
        min_roi_pct: Decimal | None = None,
        transaction_cost: Decimal | None = None,
        conversion_cost: Decimal | None = None,
        require_known_fees: bool | None = None,
        allow_mock: bool | None = None,
        is_active: bool | None = None,
        actor_user_id: int | None = None,
        is_admin: bool = True,
        commit: bool = True,
    ) -> BuyRule | None:
        rule = db.scalar(
            select(BuyRule)
            .options(joinedload(BuyRule.account_links).joinedload(BuyRuleAccount.account))
            .where(BuyRule.id == rule_id)
        )
        if rule is None:
            return None
        if not is_admin and actor_user_id is not None and rule.owner_user_id != actor_user_id:
            raise PermissionDeniedError("Cannot modify another user's BuyRule.")
        if name is not None:
            rule.name = name.strip()
        if gift_number is not None:
            if gift_number <= 0:
                raise ValueError("gift_number must be positive.")
            rule.gift_number = gift_number
        if max_buy_price is not None:
            if max_buy_price <= Decimal("0"):
                raise ValueError("max_buy_price must be positive.")
            rule.max_buy_price = max_buy_price
        if min_discount_pct is not None:
            if min_discount_pct < Decimal("0"):
                raise ValueError("min_discount_pct must be non-negative.")
            rule.min_discount_pct = min_discount_pct
        if min_expected_profit is not None:
            if min_expected_profit < Decimal("0"):
                raise ValueError("min_expected_profit must be non-negative.")
            rule.min_expected_profit = min_expected_profit
        if min_roi_pct is not None:
            if min_roi_pct < Decimal("0"):
                raise ValueError("min_roi_pct must be non-negative.")
            rule.min_roi_pct = min_roi_pct
        if transaction_cost is not None:
            if transaction_cost < Decimal("0"):
                raise ValueError("transaction_cost must be non-negative.")
            rule.transaction_cost = transaction_cost
        if conversion_cost is not None:
            if conversion_cost < Decimal("0"):
                raise ValueError("conversion_cost must be non-negative.")
            rule.conversion_cost = conversion_cost
        if require_known_fees is not None:
            rule.require_known_fees = require_known_fees
        if allow_mock is not None:
            rule.allow_mock = allow_mock
        if is_active is not None:
            rule.is_active = is_active
        if allowed_account_ids is not None:
            self._sync_rule_accounts(
                db,
                rule=rule,
                allowed_account_ids=allowed_account_ids,
                owner_user_id=rule.owner_user_id,
                is_admin=is_admin,
            )
        db.flush()
        if commit:
            db.commit()
            db.refresh(rule)
        return rule

    def clone_rule(
        self,
        db: Session,
        rule_id: int,
        *,
        new_name: str | None = None,
        actor_user_id: int | None = None,
        is_admin: bool = True,
        commit: bool = True,
    ) -> BuyRule | None:
        """Clone an existing BuyRule safely with its allowed accounts, inactive state, and zero history."""
        source = db.scalar(
            select(BuyRule)
            .options(joinedload(BuyRule.account_links))
            .where(BuyRule.id == rule_id)
        )
        if source is None:
            return None
        if not is_admin and actor_user_id is not None and source.owner_user_id != actor_user_id:
            raise PermissionDeniedError("Cannot clone another user's BuyRule.")
        cloned_name = (new_name.strip() if new_name and new_name.strip() else f"{source.name} (Copy)")[:128]
        cloned = BuyRule(
            owner_user_id=source.owner_user_id,
            name=cloned_name,
            collection=source.collection,
            model=source.model,
            backdrop=source.backdrop,
            symbol=source.symbol,
            gift_number=source.gift_number,
            currency=source.currency,
            max_buy_price=source.max_buy_price,
            min_discount_pct=source.min_discount_pct,
            min_expected_profit=source.min_expected_profit,
            min_roi_pct=source.min_roi_pct,
            transaction_cost=source.transaction_cost,
            conversion_cost=source.conversion_cost,
            require_known_fees=source.require_known_fees,
            allow_mock=source.allow_mock,
            is_active=False,
        )
        db.add(cloned)
        db.flush()
        for lnk in source.account_links:
            if lnk.is_allowed:
                db.add(
                    BuyRuleAccount(
                        rule_id=cloned.id,
                        account_id=lnk.account_id,
                        priority=lnk.priority,
                        is_allowed=True,
                    )
                )
        db.flush()
        if commit:
            db.commit()
            db.refresh(cloned)
        return cloned

    def get_kill_switch_state(
        self,
        db: Session,
        *,
        for_update: bool = False,
    ) -> SystemControlState:
        """Return the singleton Global Kill Switch state row (creating default row if absent)."""
        stmt = select(SystemControlState).where(SystemControlState.id == 1)
        if for_update:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        row = db.scalar(stmt)
        if row is None:
            row = SystemControlState(id=1, kill_switch_enabled=False, reason=None)
            db.add(row)
            db.flush()
            if for_update:
                row = db.scalar(
                    select(SystemControlState)
                    .where(SystemControlState.id == 1)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
        return row  # type: ignore[return-value]

    def set_kill_switch(
        self,
        db: Session,
        *,
        enabled: bool,
        reason: str | None = None,
        actor_user_id: int,
        commit: bool = True,
    ) -> SystemControlState:
        """Atomically enable or disable the Global Kill Switch."""
        row = self.get_kill_switch_state(db, for_update=True)
        row.kill_switch_enabled = enabled
        row.reason = reason.strip() if reason and reason.strip() else None
        row.updated_by_user_id = actor_user_id
        row.updated_at = datetime.now(timezone.utc)
        db.flush()
        if commit:
            db.commit()
            db.refresh(row)
        return row

    def list_rules(
        self,
        db: Session,
        *,
        owner_user_id: int | None = None,
        is_admin: bool = True,
    ) -> list[BuyRule]:
        stmt = select(BuyRule).options(
            joinedload(BuyRule.account_links).joinedload(BuyRuleAccount.account)
        )
        if not is_admin:
            if owner_user_id is None:
                return []
            stmt = stmt.where(BuyRule.owner_user_id == owner_user_id)
        return list(db.scalars(stmt.order_by(BuyRule.id.asc())).unique().all())

    def evaluate_opportunity(
        self,
        db: Session,
        *,
        rule_id: int,
        listing_id: int,
        include_mock: bool = False,
        app_env: str = "development",
        ttl_map: Mapping[str, int] | None = None,
        clock_skew_tolerance_seconds: int = 0,
        now: datetime | None = None,
        fx_rate: FxRateQuote | None = None,
        actor_user_id: int | None = None,
        is_admin: bool = True,
        persist: bool = True,
        commit: bool = True,
    ) -> DryRunOpportunityView:
        """Evaluate a listing against a BuyRule and run Automatic Account Allocation."""
        validate_mock_inclusion(include_mock, app_env)
        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        effective_ttl = ttl_map or {}

        rule = db.scalar(
            select(BuyRule)
            .options(joinedload(BuyRule.account_links).joinedload(BuyRuleAccount.account))
            .where(BuyRule.id == rule_id)
        )
        if rule is None:
            raise ValueError(f"BuyRule {rule_id} not found.")
        if not is_admin and actor_user_id is not None and rule.owner_user_id != actor_user_id:
            raise PermissionDeniedError("Cannot evaluate another user's BuyRule.")
        if not rule.is_active:
            raise ValueError(f"BuyRule {rule_id} is inactive.")

        listing = db.scalar(
            select(MarketListing)
            .where(
                MarketListing.id == listing_id,
                build_mock_filter(MarketListing.is_test_mock, include_mock),
            )
            .options(
                joinedload(MarketListing.source),
                joinedload(MarketListing.gift_identity).joinedload(GiftIdentityModel.collection),
            )
        )
        if listing is None:
            raise ValueError(f"Listing {listing_id} not found or excluded by Mock policy.")

        if listing.is_test_mock and not rule.allow_mock:
            raise ValueError("Mock listing rejected because rule.allow_mock is False.")

        decision: OpportunityDecision
        reasons: list[str] = []
        ref_listing_id: int | None = None
        selected_account: TelegramAccount | None = None
        ref_price: Decimal | None = None
        price_diff: Decimal | None = None
        discount_pct: Decimal | None = None
        known_fees: Decimal | None = listing.fees
        expected_net_profit: Decimal | None = None
        expected_roi_pct: Decimal | None = None

        control_state = self.get_kill_switch_state(db, for_update=True)

        existing_approved = db.scalar(
            select(DryRunOpportunity.id).where(
                DryRunOpportunity.rule_id == rule.id,
                DryRunOpportunity.listing_id == listing.id,
                DryRunOpportunity.decision == "APPROVED_FOR_DRY_RUN",
            )
        )

        is_expired = (
            listing.expires_at is not None and ensure_utc(listing.expires_at) <= now_utc
        )
        freshness, _ = classify_freshness(
            observed_at=listing.observed_at,
            source_code=listing.source.code,
            ttl_map=effective_ttl,
            now=now_utc,
            clock_skew_tolerance_seconds=clock_skew_tolerance_seconds,
        )

        if control_state.kill_switch_enabled:
            decision = "REJECTED_KILL_SWITCH"
            reasons.append(
                f"Global Kill Switch is active; new opportunities are blocked ({control_state.reason or 'emergency stop'})."
            )
        elif existing_approved is not None:
            decision = "REJECTED_DUPLICATE"
            reasons.append("Opportunity already approved for this rule and listing.")
        elif (
            listing.status != ListingStatus.ACTIVE.value
            or is_expired
            or listing.source.status == SourceStatus.DISABLED.value
            or freshness != FreshnessStatus.FRESH
        ):
            decision = "REJECTED_STALE_DATA"
            reasons.append(
                f"Listing is not active/fresh (status={listing.status}, freshness={freshness.value}, source={listing.source.status})."
            )
        elif not is_complete_gift_identity(listing.gift_identity):
            decision = "INSUFFICIENT_DATA"
            reasons.append("Gift identity is missing one or more required attributes (Collection, Model, Backdrop, Symbol).")
        elif not self._matches_rule_attributes(rule, listing):
            decision = "INSUFFICIENT_DATA"
            reasons.append("Listing gift attributes do not match the rule's target filters.")
        elif listing.currency != rule.currency:
            decision = "REJECTED_CURRENCY"
            reasons.append(f"Currency mismatch: listing={listing.currency}, rule={rule.currency}.")
        else:
            cmp = self._comparison.compare_listing(
                db,
                listing_id=listing.id,
                include_mock=include_mock,
                app_env=app_env,
                ttl_map=effective_ttl,
                clock_skew_tolerance_seconds=clock_skew_tolerance_seconds,
                now=now_utc,
                fx_rate=fx_rate,
            )
            if cmp is None or cmp.status != "COMPARABLE" or cmp.reference_listing is None or cmp.reference_price is None:
                if cmp is not None and cmp.status == "CURRENCY_MISMATCH":
                    decision = "REJECTED_CURRENCY"
                    reasons.append("Cross-market reference exists only in a different currency without verified conversion.")
                else:
                    decision = "INSUFFICIENT_DATA"
                    reasons.append(
                        f"No comparable cross-market reference available (status={cmp.status if cmp else 'NONE'})."
                    )
            elif known_fees is None:
                decision = "INSUFFICIENT_DATA"
                reasons.append("Known fees are unavailable; profitability is incomplete.")
            else:
                ref_listing_id = cmp.reference_listing.id
                ref_price = cmp.reference_price
                price_diff = ref_price - listing.price
                discount_pct = quantize_percent((price_diff / ref_price) * Decimal("100"))
                total_cost = (
                    listing.price
                    + known_fees
                    + (rule.transaction_cost or Decimal("0"))
                    + (rule.conversion_cost or Decimal("0"))
                )
                expected_net_profit = ref_price - total_cost
                expected_roi_pct = quantize_percent((expected_net_profit / total_cost) * Decimal("100"))
                min_roi_required = rule.min_roi_pct or Decimal("0.00")

                if listing.price > rule.max_buy_price:
                    decision = "REJECTED_PRICE_LIMIT"
                    reasons.append(
                        f"Candidate price {listing.price} exceeds max_buy_price {rule.max_buy_price}."
                    )
                elif discount_pct < rule.min_discount_pct:
                    decision = "REJECTED_DISCOUNT"
                    reasons.append(
                        f"Discount {discount_pct}% is below min_discount_pct {rule.min_discount_pct}%."
                    )
                elif expected_net_profit < rule.min_expected_profit:
                    decision = "REJECTED_PROFIT"
                    reasons.append(
                        f"Expected net profit {expected_net_profit} is below min_expected_profit {rule.min_expected_profit}."
                    )
                elif expected_roi_pct < min_roi_required:
                    decision = "REJECTED_ROI"
                    reasons.append(
                        f"Expected ROI {expected_roi_pct}% is below min_roi_pct {min_roi_required}%."
                    )
                else:
                    alloc = AccountAllocationService.allocate_account(
                        db,
                        rule=rule,
                        required_currency=listing.currency,
                        required_total_cost=total_cost,
                        listing_id=listing.id,
                        lock_rows=False,
                    )
                    if alloc.account is None:
                        decision = alloc.rejection_decision  # type: ignore[assignment]
                        reasons.extend(alloc.reasons)
                    else:
                        selected_account = alloc.account
                        decision = "APPROVED_FOR_DRY_RUN"
                        reasons.append(
                            f"Approved for execution: price={listing.price}, ref={ref_price}, discount={discount_pct}%, net_profit={expected_net_profit}."
                        )
                        reasons.extend(alloc.reasons)

        if not persist:
            return DryRunOpportunityView(
                id=None,
                rule_id=rule.id,
                rule_name=rule.name,
                listing_id=listing.id,
                reference_listing_id=ref_listing_id,
                selected_account_id=selected_account.id if selected_account is not None else None,
                selected_account_code=selected_account.account_code if selected_account is not None else None,
                decision=decision,
                currency=listing.currency,
                candidate_price=listing.price,
                reference_price=ref_price,
                price_diff=price_diff,
                discount_pct=discount_pct,
                known_fees=known_fees,
                expected_net_profit=expected_net_profit,
                expected_roi_pct=expected_roi_pct,
                reasons=reasons,
                is_test_mock=listing.is_test_mock,
                evaluated_at=now_utc,
            )

        if decision == "APPROVED_FOR_DRY_RUN":
            try:
                with db.begin_nested():
                    record = DryRunOpportunity(
                        owner_user_id=rule.owner_user_id,
                        rule_id=rule.id,
                        listing_id=listing.id,
                        reference_listing_id=ref_listing_id,
                        selected_account_id=selected_account.id if selected_account is not None else None,
                        decision=decision,
                        currency=listing.currency,
                        candidate_price=listing.price,
                        reference_price=ref_price,
                        price_diff=price_diff,
                        discount_pct=discount_pct,
                        known_fees=known_fees,
                        expected_net_profit=expected_net_profit,
                        expected_roi_pct=expected_roi_pct,
                        reasons_json=json.dumps(reasons),
                        is_test_mock=listing.is_test_mock,
                        evaluated_at=now_utc,
                    )
                    db.add(record)
                    db.flush()
            except IntegrityError:
                selected_account = None
                decision = "REJECTED_DUPLICATE"
                reasons = ["Opportunity already approved for this rule and listing (DB unique constraint)."]
                record = DryRunOpportunity(
                    owner_user_id=rule.owner_user_id,
                    rule_id=rule.id,
                    listing_id=listing.id,
                    reference_listing_id=ref_listing_id,
                    selected_account_id=None,
                    decision=decision,
                    currency=listing.currency,
                    candidate_price=listing.price,
                    reference_price=ref_price,
                    price_diff=price_diff,
                    discount_pct=discount_pct,
                    known_fees=known_fees,
                    expected_net_profit=expected_net_profit,
                    expected_roi_pct=expected_roi_pct,
                    reasons_json=json.dumps(reasons),
                    is_test_mock=listing.is_test_mock,
                    evaluated_at=now_utc,
                )
                db.add(record)
                db.flush()
        else:
            record = DryRunOpportunity(
                owner_user_id=rule.owner_user_id,
                rule_id=rule.id,
                listing_id=listing.id,
                reference_listing_id=ref_listing_id,
                selected_account_id=None,
                decision=decision,
                currency=listing.currency,
                candidate_price=listing.price,
                reference_price=ref_price,
                price_diff=price_diff,
                discount_pct=discount_pct,
                known_fees=known_fees,
                expected_net_profit=expected_net_profit,
                expected_roi_pct=expected_roi_pct,
                reasons_json=json.dumps(reasons),
                is_test_mock=listing.is_test_mock,
                evaluated_at=now_utc,
            )
            db.add(record)
            db.flush()

        if commit:
            db.commit()
            db.refresh(record)
        return _to_opportunity_view(record, rule.name, selected_account)

    def list_opportunities(
        self,
        db: Session,
        *,
        rule_id: int | None = None,
        decision: str | None = None,
        include_mock: bool = False,
        app_env: str = "development",
        owner_user_id: int | None = None,
        is_admin: bool = True,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[DryRunOpportunityView], int]:
        validate_mock_inclusion(include_mock, app_env)
        if page < 1:
            raise ValueError("page must be >= 1.")
        if page_size < 1 or page_size > 100:
            raise ValueError("page_size must be between 1 and 100.")

        conditions = [build_mock_filter(DryRunOpportunity.is_test_mock, include_mock)]
        if not is_admin:
            if owner_user_id is None:
                return [], 0
            conditions.append(DryRunOpportunity.owner_user_id == owner_user_id)
        if rule_id is not None:
            conditions.append(DryRunOpportunity.rule_id == rule_id)
        if decision:
            conditions.append(DryRunOpportunity.decision == decision.strip().upper())

        stmt = (
            select(DryRunOpportunity)
            .options(
                joinedload(DryRunOpportunity.rule),
                joinedload(DryRunOpportunity.selected_account),
            )
            .where(and_(*conditions))
            .order_by(DryRunOpportunity.evaluated_at.desc(), DryRunOpportunity.id.desc())
        )
        rows = list(db.scalars(stmt).all())
        total = len(rows)
        start = (page - 1) * page_size
        page_rows = rows[start : start + page_size]
        return [
            _to_opportunity_view(r, r.rule.name, r.selected_account) for r in page_rows
        ], total

    @staticmethod
    def _matches_rule_attributes(rule: BuyRule, listing: MarketListing) -> bool:
        identity = listing.gift_identity
        if rule.collection and identity.collection.name != rule.collection:
            return False
        if rule.model and identity.model != rule.model:
            return False
        if rule.backdrop and identity.backdrop != rule.backdrop:
            return False
        if rule.symbol and identity.symbol != rule.symbol:
            return False
        if rule.gift_number is not None and listing.gift_number != rule.gift_number:
            return False
        return True
