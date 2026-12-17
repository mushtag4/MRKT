"""Rule Engine & Dry-run Buy Opportunity Simulator (Phase 06).

Evaluates market listings against configurable BuyRule criteria and isolated
SimulatedWallet budgets using Decimal arithmetic only.
Never executes real purchases, transfers, or external wallet calls.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import json
from typing import Literal

from sqlalchemy import and_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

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
from app.modules.rules.models import BuyRule, DryRunOpportunity
from app.modules.users.models import User
from app.modules.wallets.models import SimulatedWallet


class PermissionDeniedError(PermissionError):
    """Raised when a non-admin user attempts to access or modify another user's resource."""

OpportunityDecision = Literal[
    "APPROVED_FOR_DRY_RUN",
    "REJECTED_PRICE_LIMIT",
    "REJECTED_DISCOUNT",
    "REJECTED_PROFIT",
    "REJECTED_BUDGET",
    "REJECTED_CURRENCY",
    "REJECTED_STALE_DATA",
    "REJECTED_DUPLICATE",
    "INSUFFICIENT_DATA",
]


@dataclass(frozen=True, slots=True)
class DryRunOpportunityView:
    """Serialized view of a dry-run opportunity evaluation."""

    id: int | None
    rule_id: int
    rule_name: str
    listing_id: int
    reference_listing_id: int | None
    wallet_id: int
    wallet_code: str
    wallet_remaining_budget: Decimal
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
    wallet: SimulatedWallet,
) -> DryRunOpportunityView:
    return DryRunOpportunityView(
        id=row.id,
        rule_id=row.rule_id,
        rule_name=rule_name,
        listing_id=row.listing_id,
        reference_listing_id=row.reference_listing_id,
        wallet_id=row.wallet_id,
        wallet_code=wallet.code,
        wallet_remaining_budget=wallet.remaining_budget,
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
    """Evaluates buy opportunities in strict dry-run mode."""

    def __init__(self) -> None:
        self._comparison = CrossMarketComparisonService()

    def _resolve_owner_user_id(self, db: Session, owner_user_id: int | None) -> int:
        if owner_user_id is not None:
            return owner_user_id
        fallback = db.scalar(select(User.id).order_by(User.id.asc()).limit(1))
        if fallback is None:
            raise ValueError("owner_user_id is required; no user exists in database.")
        return fallback

    def create_wallet(
        self,
        db: Session,
        *,
        code: str,
        name: str,
        role: str = "BUY_WALLET",
        currency: str = "TON",
        max_budget: Decimal,
        owner_user_id: int | None = None,
        commit: bool = True,
    ) -> SimulatedWallet:
        if role not in {"BUY_WALLET", "TREASURY"}:
            raise ValueError("role must be BUY_WALLET or TREASURY.")
        normalized_currency = validate_supported_currency(currency)
        if max_budget < Decimal("0"):
            raise ValueError("max_budget cannot be negative.")
        resolved_owner = self._resolve_owner_user_id(db, owner_user_id)
        wallet = SimulatedWallet(
            owner_user_id=resolved_owner,
            code=code.strip(),
            name=name.strip(),
            role=role,
            currency=normalized_currency,
            max_budget=max_budget,
            spent_dry_run=Decimal("0"),
            is_active=True,
        )
        db.add(wallet)
        db.flush()
        if commit:
            db.commit()
            db.refresh(wallet)
        return wallet

    def list_wallets(
        self,
        db: Session,
        *,
        owner_user_id: int | None = None,
        is_admin: bool = True,
    ) -> list[SimulatedWallet]:
        stmt = select(SimulatedWallet)
        if not is_admin:
            if owner_user_id is None:
                return []
            stmt = stmt.where(SimulatedWallet.owner_user_id == owner_user_id)
        return list(db.scalars(stmt.order_by(SimulatedWallet.id.asc())).all())

    def create_rule(
        self,
        db: Session,
        *,
        name: str,
        wallet_id: int,
        currency: str,
        max_buy_price: Decimal,
        min_discount_pct: Decimal = Decimal("0.00"),
        min_expected_profit: Decimal = Decimal("0"),
        collection: str | None = None,
        model: str | None = None,
        backdrop: str | None = None,
        symbol: str | None = None,
        require_known_fees: bool = True,
        allow_mock: bool = False,
        owner_user_id: int | None = None,
        is_admin: bool = True,
        commit: bool = True,
    ) -> BuyRule:
        wallet = db.get(SimulatedWallet, wallet_id)
        if wallet is None:
            raise ValueError(f"Simulated wallet {wallet_id} not found.")
        if not is_admin and owner_user_id is not None and wallet.owner_user_id != owner_user_id:
            raise PermissionDeniedError("Cannot bind a BuyRule to another user's wallet.")
        normalized_currency = validate_supported_currency(currency)
        if max_buy_price <= Decimal("0"):
            raise ValueError("max_buy_price must be positive.")
        if min_discount_pct < Decimal("0") or min_expected_profit < Decimal("0"):
            raise ValueError("min_discount_pct and min_expected_profit must be non-negative.")

        resolved_owner = owner_user_id if owner_user_id is not None else wallet.owner_user_id
        rule = BuyRule(
            owner_user_id=resolved_owner,
            name=name.strip(),
            wallet_id=wallet_id,
            collection=collection.strip() if collection else None,
            model=model.strip() if model else None,
            backdrop=backdrop.strip() if backdrop else None,
            symbol=symbol.strip() if symbol else None,
            currency=normalized_currency,
            max_buy_price=max_buy_price,
            min_discount_pct=min_discount_pct,
            min_expected_profit=min_expected_profit,
            require_known_fees=require_known_fees,
            allow_mock=allow_mock,
            is_active=True,
        )
        db.add(rule)
        db.flush()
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
        max_buy_price: Decimal | None = None,
        min_discount_pct: Decimal | None = None,
        min_expected_profit: Decimal | None = None,
        require_known_fees: bool | None = None,
        allow_mock: bool | None = None,
        is_active: bool | None = None,
        actor_user_id: int | None = None,
        is_admin: bool = True,
        commit: bool = True,
    ) -> BuyRule | None:
        rule = db.get(BuyRule, rule_id)
        if rule is None:
            return None
        if not is_admin and actor_user_id is not None and rule.owner_user_id != actor_user_id:
            raise PermissionDeniedError("Cannot modify another user's BuyRule.")
        if name is not None:
            rule.name = name.strip()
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
        if require_known_fees is not None:
            rule.require_known_fees = require_known_fees
        if allow_mock is not None:
            rule.allow_mock = allow_mock
        if is_active is not None:
            rule.is_active = is_active
        db.flush()
        if commit:
            db.commit()
            db.refresh(rule)
        return rule

    def list_rules(
        self,
        db: Session,
        *,
        owner_user_id: int | None = None,
        is_admin: bool = True,
    ) -> list[BuyRule]:
        stmt = select(BuyRule).options(joinedload(BuyRule.wallet))
        if not is_admin:
            if owner_user_id is None:
                return []
            stmt = stmt.where(BuyRule.owner_user_id == owner_user_id)
        return list(db.scalars(stmt.order_by(BuyRule.id.asc())).all())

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
        actor_user_id: int | None = None,
        is_admin: bool = True,
        persist: bool = True,
        commit: bool = True,
    ) -> DryRunOpportunityView:
        """Evaluate a single listing against a BuyRule in strict dry-run mode."""
        validate_mock_inclusion(include_mock, app_env)
        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        effective_ttl = ttl_map or {}

        rule = db.scalar(select(BuyRule).where(BuyRule.id == rule_id))
        if rule is None:
            raise ValueError(f"BuyRule {rule_id} not found.")
        if not is_admin and actor_user_id is not None and rule.owner_user_id != actor_user_id:
            raise PermissionDeniedError("Cannot evaluate another user's BuyRule.")
        if not rule.is_active:
            raise ValueError(f"BuyRule {rule_id} is inactive.")

        # Lock the assigned wallet row FOR UPDATE inside the active transaction
        wallet = db.scalar(
            select(SimulatedWallet)
            .where(SimulatedWallet.id == rule.wallet_id)
            .with_for_update()
        )
        if wallet is None:
            raise ValueError(f"Simulated wallet {rule.wallet_id} not found.")
        if not is_admin and actor_user_id is not None and wallet.owner_user_id != actor_user_id:
            raise PermissionDeniedError("Cannot use another user's wallet.")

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
        ref_price: Decimal | None = None
        price_diff: Decimal | None = None
        discount_pct: Decimal | None = None
        known_fees: Decimal | None = listing.fees
        expected_net_profit: Decimal | None = None
        expected_roi_pct: Decimal | None = None

        # 1. Duplicate check (previous APPROVED_FOR_DRY_RUN for same rule + listing)
        existing_approved = db.scalar(
            select(DryRunOpportunity.id).where(
                DryRunOpportunity.rule_id == rule.id,
                DryRunOpportunity.listing_id == listing.id,
                DryRunOpportunity.decision == "APPROVED_FOR_DRY_RUN",
            )
        )

        # 2. Availability & Freshness check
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

        if existing_approved is not None:
            decision = "REJECTED_DUPLICATE"
            reasons.append("Opportunity already approved in dry-run for this rule and listing.")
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
        elif listing.currency != rule.currency or wallet.currency != rule.currency:
            decision = "REJECTED_CURRENCY"
            reasons.append(
                f"Currency mismatch: listing={listing.currency}, rule={rule.currency}, wallet={wallet.currency}."
            )
        else:
            # 3. Cross-market reference check
            cmp = self._comparison.compare_listing(
                db,
                listing_id=listing.id,
                include_mock=include_mock,
                app_env=app_env,
                ttl_map=effective_ttl,
                clock_skew_tolerance_seconds=clock_skew_tolerance_seconds,
                now=now_utc,
            )
            if cmp is None or cmp.status != "COMPARABLE" or cmp.reference_listing is None or cmp.reference_price is None:
                if cmp is not None and cmp.status == "CURRENCY_MISMATCH":
                    decision = "REJECTED_CURRENCY"
                    reasons.append("Cross-market reference exists only in a different currency; FX conversion is disabled.")
                else:
                    decision = "INSUFFICIENT_DATA"
                    reasons.append(
                        f"No comparable cross-market reference available (status={cmp.status if cmp else 'NONE'})."
                    )
            elif known_fees is None:
                decision = "INSUFFICIENT_DATA"
                reasons.append("Known fees are unavailable; profitability is incomplete and cannot be estimated.")
            else:
                ref_listing_id = cmp.reference_listing.id
                ref_price = cmp.reference_price
                price_diff = ref_price - listing.price
                discount_pct = quantize_percent((price_diff / ref_price) * Decimal("100"))
                total_cost = listing.price + known_fees
                expected_net_profit = ref_price - total_cost
                expected_roi_pct = quantize_percent((expected_net_profit / total_cost) * Decimal("100"))

                # 4. Evaluate Rule thresholds & isolated wallet budget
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
                elif wallet.role != "BUY_WALLET" or not wallet.is_active:
                    decision = "REJECTED_BUDGET"
                    reasons.append(
                        f"Assigned wallet '{wallet.code}' is not an active BUY_WALLET; fallback to other wallets is forbidden."
                    )
                elif wallet.remaining_budget < total_cost:
                    decision = "REJECTED_BUDGET"
                    reasons.append(
                        f"Insufficient remaining budget in wallet '{wallet.code}': remaining={wallet.remaining_budget}, required={total_cost}."
                    )
                else:
                    decision = "APPROVED_FOR_DRY_RUN"
                    reasons.append(
                        f"Dry-run approved: price={listing.price}, ref={ref_price}, discount={discount_pct}%, net_profit={expected_net_profit}, wallet={wallet.code}."
                    )
                    approved_total_cost = total_cost

        if not persist:
            return DryRunOpportunityView(
                id=None,
                rule_id=rule.id,
                rule_name=rule.name,
                listing_id=listing.id,
                reference_listing_id=ref_listing_id,
                wallet_id=wallet.id,
                wallet_code=wallet.code,
                wallet_remaining_budget=wallet.remaining_budget,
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
            prior_spent = wallet.spent_dry_run
            try:
                with db.begin_nested():
                    wallet.spent_dry_run = prior_spent + approved_total_cost
                    record = DryRunOpportunity(
                        owner_user_id=rule.owner_user_id,
                        rule_id=rule.id,
                        listing_id=listing.id,
                        reference_listing_id=ref_listing_id,
                        wallet_id=wallet.id,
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
                db.refresh(wallet)
                decision = "REJECTED_DUPLICATE"
                reasons = ["Opportunity already approved in dry-run for this rule and listing (DB unique constraint)."]
                record = DryRunOpportunity(
                    owner_user_id=rule.owner_user_id,
                    rule_id=rule.id,
                    listing_id=listing.id,
                    reference_listing_id=ref_listing_id,
                    wallet_id=wallet.id,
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
                wallet_id=wallet.id,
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
            db.refresh(wallet)
        return _to_opportunity_view(record, rule.name, wallet)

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
                joinedload(DryRunOpportunity.wallet),
            )
            .where(and_(*conditions))
            .order_by(DryRunOpportunity.evaluated_at.desc(), DryRunOpportunity.id.desc())
        )
        rows = list(db.scalars(stmt).all())
        total = len(rows)
        start = (page - 1) * page_size
        page_rows = rows[start : start + page_size]
        return [
            _to_opportunity_view(r, r.rule.name, r.wallet) for r in page_rows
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
        return True
