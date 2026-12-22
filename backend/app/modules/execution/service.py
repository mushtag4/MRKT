"""Automatic Account Allocation & Authorized Purchase Execution Coordinator (V1)."""

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Protocol
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.modules.accounts.models import TelegramAccount
from app.modules.execution.models import PurchaseRecord
from app.modules.gifts.models import GiftIdentityModel
from app.modules.ledger.models import GiftOwnership
from app.modules.listings.models import MarketListing
from app.modules.marketplaces.contracts import IntegrationNotApprovedError, ListingStatus
from app.modules.rules.models import BuyRule, BuyRuleAccount, DryRunOpportunity, SystemControlState


@dataclass(frozen=True, slots=True)
class AllocationResult:
    """Outcome of Automatic Account Allocation for a BuyRule and cost."""

    account: TelegramAccount | None
    rejection_decision: str | None
    reasons: list[str]


@dataclass(frozen=True, slots=True)
class ExecutionReceipt:
    """Result returned by an explicitly authorized market purchase executor."""

    confirmed: bool
    actual_price: Decimal
    fees_paid: Decimal = Decimal("0")
    reconciliation_required: bool = False
    failure_reason: str | None = None


class PurchaseExecutorProtocol(Protocol):
    """Protocol implemented only by verified, authorized real purchase executors."""

    def execute_purchase(
        self,
        *,
        account: TelegramAccount,
        listing: MarketListing,
        max_total_cost: Decimal,
    ) -> ExecutionReceipt: ...


class AccountAllocationService:
    """Selects an eligible Telegram account for a rule without mixing or pooling balances."""

    @staticmethod
    def allocate_account(
        db: Session,
        *,
        rule: BuyRule,
        required_currency: str,
        required_total_cost: Decimal,
        listing_id: int | None = None,
        lock_rows: bool = False,
    ) -> AllocationResult:
        # 1. Prevent duplicate purchase of the same listing across accounts
        if listing_id is not None:
            existing_purchase = db.scalar(
                select(PurchaseRecord.id).where(
                    PurchaseRecord.listing_id == listing_id,
                    PurchaseRecord.status.in_(("PENDING", "CONFIRMED", "RECONCILIATION_REQUIRED")),
                )
            )
            if existing_purchase is not None:
                return AllocationResult(
                    account=None,
                    rejection_decision="REJECTED_DUPLICATE",
                    reasons=["Listing already has an active or confirmed purchase record."],
                )

        # 2. Fetch explicit allowed accounts for this rule
        stmt = (
            select(BuyRuleAccount)
            .options(joinedload(BuyRuleAccount.account))
            .where(
                BuyRuleAccount.rule_id == rule.id,
                BuyRuleAccount.is_allowed.is_(True),
            )
            .order_by(BuyRuleAccount.priority.asc(), BuyRuleAccount.id.asc())
        )
        links = list(db.scalars(stmt).all())
        if not links:
            return AllocationResult(
                account=None,
                rejection_decision="REJECTED_NO_ELIGIBLE_ACCOUNT",
                reasons=["No Telegram accounts are linked and allowed for this BuyRule."],
            )

        candidate_ids = [lnk.account_id for lnk in links]
        acc_stmt = (
            select(TelegramAccount)
            .options(selectinload(TelegramAccount.balances))
            .where(TelegramAccount.id.in_(candidate_ids))
        )
        if lock_rows:
            acc_stmt = acc_stmt.with_for_update()
        accounts_by_id = {acc.id: acc for acc in db.scalars(acc_stmt).all()}

        # Track most specific rejection reason if no account qualifies
        saw_disconnected = False
        saw_conflict = False
        saw_currency_mismatch = False
        saw_insufficient_balance = False
        rejection_notes: list[str] = []

        for lnk in links:
            acc = accounts_by_id.get(lnk.account_id)
            if acc is None or not acc.is_active:
                rejection_notes.append(f"Account #{lnk.account_id}: inactive or missing.")
                continue
            if acc.connection_state != "CONNECTED":
                saw_disconnected = True
                rejection_notes.append(
                    f"Account '{acc.account_code}': connection_state={acc.connection_state}."
                )
                continue
            if acc.active_operation_lock is not None:
                saw_conflict = True
                rejection_notes.append(
                    f"Account '{acc.account_code}': conflicting operation in progress."
                )
                continue

            bal_amount, _ = acc.get_verified_balance_for_currency(required_currency)
            if bal_amount is None:
                has_other_verified = any(
                    b.currency != required_currency and b.balance_amount is not None
                    for b in acc.balances
                ) or (
                    acc.last_balance_currency is not None
                    and acc.last_balance_currency != required_currency
                    and acc.last_balance_amount is not None
                )
                if has_other_verified:
                    saw_currency_mismatch = True
                    rejection_notes.append(
                        f"Account '{acc.account_code}': no verified {required_currency} balance (other currency only)."
                    )
                else:
                    saw_insufficient_balance = True
                    rejection_notes.append(
                        f"Account '{acc.account_code}': {required_currency} balance unverified (NULL)."
                    )
                continue
            if bal_amount < required_total_cost:
                saw_insufficient_balance = True
                rejection_notes.append(
                    f"Account '{acc.account_code}': {required_currency} balance={bal_amount} < required={required_total_cost}."
                )
                continue

            return AllocationResult(
                account=acc,
                rejection_decision=None,
                reasons=[
                    f"Allocated Telegram account '{acc.account_code}' (balance={bal_amount} {required_currency})."
                ],
            )

        if saw_insufficient_balance:
            dec = "REJECTED_INSUFFICIENT_BALANCE"
        elif saw_conflict:
            dec = "REJECTED_ACCOUNT_CONFLICT"
        elif saw_disconnected:
            dec = "REJECTED_ACCOUNT_DISCONNECTED"
        elif saw_currency_mismatch:
            dec = "REJECTED_CURRENCY"
        else:
            dec = "REJECTED_NO_ELIGIBLE_ACCOUNT"

        return AllocationResult(
            account=None,
            rejection_decision=dec,
            reasons=rejection_notes or ["No eligible Telegram account available."],
        )


class PurchaseExecutionService:
    """Executes purchases ONLY when an authorized executor is provided and records ownership."""

    def execute_for_listing(
        self,
        db: Session,
        *,
        rule: BuyRule,
        listing: MarketListing,
        opportunity: DryRunOpportunity | None = None,
        executor: PurchaseExecutorProtocol | None = None,
        commit: bool = True,
    ) -> PurchaseRecord:
        """Attempt an authorized purchase using Automatic Account Allocation.

        Never fabricates a real purchase: if `executor` is None, raises
        `IntegrationNotApprovedError` so live execution stays fail-closed until
        an official purchase path is verified.
        """
        if executor is None:
            raise IntegrationNotApprovedError(
                "No verified, authorized purchase executor is enabled for live market buying in V1."
            )

        kill_state = db.scalar(
            select(SystemControlState)
            .where(SystemControlState.id == 1)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if kill_state is not None and kill_state.kill_switch_enabled:
            raise ValueError("Global Kill Switch is active; purchase execution blocked.")

        if listing.status != ListingStatus.ACTIVE.value:
            raise ValueError(f"Listing {listing.id} is not ACTIVE.")

        fees = listing.fees if listing.fees is not None else Decimal("0")
        total_cost = listing.price + fees + (rule.transaction_cost or Decimal("0"))

        alloc = AccountAllocationService.allocate_account(
            db,
            rule=rule,
            required_currency=listing.currency,
            required_total_cost=total_cost,
            listing_id=listing.id,
            lock_rows=True,
        )
        if alloc.account is None:
            raise ValueError(f"Allocation failed ({alloc.rejection_decision}): {'; '.join(alloc.reasons)}")

        account = alloc.account
        lock_token = uuid4().hex
        now_utc = datetime.now(timezone.utc)
        account.active_operation_lock = lock_token
        account.lock_acquired_at = now_utc

        record = PurchaseRecord(
            owner_user_id=rule.owner_user_id,
            rule_id=rule.id,
            opportunity_id=opportunity.id if opportunity is not None else None,
            account_id=account.id,
            listing_id=listing.id,
            source_code=listing.source.code,
            external_listing_id=listing.external_listing_id,
            purchase_price=listing.price,
            fees_paid=fees,
            total_cost=total_cost,
            currency=listing.currency,
            status="PENDING",
            executed_at=now_utc,
        )
        db.add(record)
        try:
            db.flush()
        except IntegrityError as exc:
            account.active_operation_lock = None
            account.lock_acquired_at = None
            raise ValueError("Duplicate purchase blocked by listing uniqueness constraint.") from exc

        try:
            receipt = executor.execute_purchase(
                account=account,
                listing=listing,
                max_total_cost=total_cost,
            )
            if receipt.confirmed:
                actual_total = receipt.actual_price + receipt.fees_paid
                record.purchase_price = receipt.actual_price
                record.fees_paid = receipt.fees_paid
                record.total_cost = actual_total
                record.status = "CONFIRMED"
                record.reconciled_at = datetime.now(timezone.utc)
                if account.last_balance_amount is not None:
                    account.last_balance_amount = max(
                        Decimal("0"), account.last_balance_amount - actual_total
                    )
                bal_row = account.get_balance_record(listing.currency)
                if bal_row is not None and bal_row.balance_amount is not None:
                    bal_row.balance_amount = max(
                        Decimal("0"), bal_row.balance_amount - actual_total
                    )
                ownership = GiftOwnership(
                    owner_user_id=rule.owner_user_id,
                    account_id=account.id,
                    purchase_record_id=record.id,
                    gift_identity_id=listing.gift_identity_id,
                    acquisition_cost=actual_total,
                    currency=listing.currency,
                    status="OWNED",
                    acquired_at=record.reconciled_at,
                )
                db.add(ownership)
            elif receipt.reconciliation_required:
                record.status = "RECONCILIATION_REQUIRED"
                record.failure_reason = receipt.failure_reason
            else:
                record.status = "FAILED"
                record.failure_reason = receipt.failure_reason or "Purchase rejected by market."
        except Exception as exc:
            record.status = "RECONCILIATION_REQUIRED"
            record.failure_reason = f"{type(exc).__name__}: {exc}"
        finally:
            account.active_operation_lock = None
            account.lock_acquired_at = None
            db.flush()

        if commit:
            db.commit()
            db.refresh(record)
        return record
