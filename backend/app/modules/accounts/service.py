"""Service layer for managing independent Telegram Accounts (V1 Scope)."""

from collections.abc import Mapping
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.modules.accounts.models import TelegramAccount, TelegramAccountBalance
from app.modules.accounts.telethon_auth import TelegramBalanceSnapshot
from app.modules.marketplaces.adapters.telegram_session import encrypt_session_string
from app.modules.marketplaces.policies import validate_supported_currency
from app.modules.users.models import User


class AccountPermissionDeniedError(PermissionError):
    """Raised when a user accesses another user's TelegramAccount without ADMIN role."""


class TelegramAccountService:
    """Manages independent Telegram accounts, encrypted sessions, and verified balances."""

    def _resolve_owner_user_id(self, db: Session, owner_user_id: int | None) -> int:
        if owner_user_id is not None:
            return owner_user_id
        fallback = db.scalar(select(User.id).order_by(User.id.asc()).limit(1))
        if fallback is None:
            raise ValueError("owner_user_id is required; no user exists in database.")
        return fallback

    def create_account(
        self,
        db: Session,
        *,
        account_code: str,
        display_name: str,
        account_label: str | None = None,
        telegram_user_id: int | None = None,
        masked_phone: str | None = None,
        phone_hash: str | None = None,
        raw_session_string: str | None = None,
        encryption_key: str | None = None,
        connection_state: str = "DISCONNECTED",
        last_balance_amount: Decimal | None = None,
        last_balance_currency: str | None = None,
        owner_user_id: int | None = None,
        commit: bool = True,
    ) -> TelegramAccount:
        code = account_code.strip()
        name = display_name.strip()
        if not code or not name:
            raise ValueError("account_code and display_name are required.")
        if db.scalar(select(TelegramAccount).where(TelegramAccount.account_code == code)) is not None:
            raise ValueError(f"Telegram account code '{code}' already exists.")
        if telegram_user_id is not None:
            if db.scalar(select(TelegramAccount).where(TelegramAccount.telegram_user_id == telegram_user_id)) is not None:
                raise ValueError("This Telegram account is already registered.")
        if phone_hash is not None:
            if db.scalar(select(TelegramAccount).where(TelegramAccount.phone_hash == phone_hash)) is not None:
                raise ValueError("This phone number is already registered.")

        encrypted: str | None = None
        if raw_session_string:
            if not encryption_key:
                raise ValueError("encryption_key is required when storing a Telegram session.")
            encrypted = encrypt_session_string(raw_session_string, encryption_key)

        norm_currency: str | None = None
        verified_at: datetime | None = None
        if last_balance_amount is not None:
            if last_balance_amount < Decimal("0"):
                raise ValueError("last_balance_amount cannot be negative.")
            if not last_balance_currency:
                raise ValueError("last_balance_currency is required when last_balance_amount is provided.")
            norm_currency = validate_supported_currency(last_balance_currency)
            verified_at = datetime.now(timezone.utc)
        elif last_balance_currency is not None:
            norm_currency = validate_supported_currency(last_balance_currency)

        resolved_owner = self._resolve_owner_user_id(db, owner_user_id)
        now_utc = datetime.now(timezone.utc)
        account = TelegramAccount(
            owner_user_id=resolved_owner,
            account_code=code,
            display_name=name,
            account_label=account_label.strip() if account_label else None,
            telegram_user_id=telegram_user_id,
            masked_phone=masked_phone,
            phone_hash=phone_hash,
            encrypted_session=encrypted,
            connection_state=connection_state,
            is_active=True,
            last_connected_at=now_utc if connection_state == "CONNECTED" else None,
            last_balance_amount=last_balance_amount,
            last_balance_currency=norm_currency,
            balance_verified_at=verified_at,
        )
        db.add(account)
        db.flush()
        if last_balance_amount is not None and norm_currency in {"STARS", "TON"}:
            db.add(
                TelegramAccountBalance(
                    account_id=account.id,
                    currency=norm_currency,
                    balance_amount=last_balance_amount,
                    verified_at=verified_at,
                    last_error=None,
                )
            )
            db.flush()
        if commit:
            db.commit()
            db.refresh(account)
        return account

    def list_accounts(
        self,
        db: Session,
        *,
        owner_user_id: int | None = None,
        is_admin: bool = True,
    ) -> list[TelegramAccount]:
        stmt = select(TelegramAccount).options(joinedload(TelegramAccount.balances))
        if not is_admin:
            if owner_user_id is None:
                return []
            stmt = stmt.where(TelegramAccount.owner_user_id == owner_user_id)
        return list(db.scalars(stmt.order_by(TelegramAccount.id.asc())).unique().all())

    def get_account(
        self,
        db: Session,
        account_id: int,
        *,
        actor_user_id: int | None = None,
        is_admin: bool = True,
    ) -> TelegramAccount | None:
        acc = db.scalar(
            select(TelegramAccount)
            .options(joinedload(TelegramAccount.balances))
            .where(TelegramAccount.id == account_id)
        )
        if acc is None:
            return None
        if not is_admin and actor_user_id is not None and acc.owner_user_id != actor_user_id:
            raise AccountPermissionDeniedError("Cannot access another user's Telegram account.")
        return acc

    def update_account(
        self,
        db: Session,
        account_id: int,
        *,
        display_name: str | None = None,
        account_label: str | None = None,
        connection_state: str | None = None,
        is_active: bool | None = None,
        last_balance_amount: Decimal | None = None,
        last_balance_currency: str | None = None,
        actor_user_id: int | None = None,
        is_admin: bool = True,
        commit: bool = True,
    ) -> TelegramAccount | None:
        acc = self.get_account(db, account_id, actor_user_id=actor_user_id, is_admin=is_admin)
        if acc is None:
            return None
        now_utc = datetime.now(timezone.utc)
        if display_name is not None:
            acc.display_name = display_name.strip()
        if account_label is not None:
            acc.account_label = account_label.strip() or None
        if connection_state is not None:
            acc.connection_state = connection_state
            if connection_state == "CONNECTED":
                acc.last_connected_at = now_utc
        if is_active is not None:
            acc.is_active = is_active
        if last_balance_amount is not None:
            if last_balance_amount < Decimal("0"):
                raise ValueError("last_balance_amount cannot be negative.")
            acc.last_balance_amount = last_balance_amount
            acc.balance_verified_at = now_utc
        if last_balance_currency is not None:
            acc.last_balance_currency = validate_supported_currency(last_balance_currency)
        if last_balance_amount is not None and acc.last_balance_currency in {"STARS", "TON"}:
            self.apply_balance_snapshots(
                db,
                acc,
                {
                    acc.last_balance_currency: TelegramBalanceSnapshot(
                        currency=acc.last_balance_currency,  # type: ignore[arg-type]
                        amount=last_balance_amount,
                        verified_at=now_utc,
                        error=None,
                    )
                },
                commit=False,
            )
        db.flush()
        if commit:
            db.commit()
            db.refresh(acc)
        return acc

    def apply_balance_snapshots(
        self,
        db: Session,
        account: TelegramAccount,
        snapshots: Mapping[str, TelegramBalanceSnapshot],
        *,
        commit: bool = True,
    ) -> TelegramAccount:
        """Persist per-currency balance snapshots without overwriting verified values on error."""
        existing_by_currency = {b.currency: b for b in account.balances}
        for cur in ("STARS", "TON"):
            snap = snapshots.get(cur)
            if snap is None:
                continue
            row = existing_by_currency.get(cur)
            if row is None:
                row = TelegramAccountBalance(account_id=account.id, currency=cur)
                db.add(row)
                account.balances.append(row)
                existing_by_currency[cur] = row
            if snap.amount is not None and snap.verified_at is not None:
                row.balance_amount = snap.amount
                row.verified_at = snap.verified_at
                row.last_error = None
            else:
                # Never overwrite balance_amount or verified_at when fetch fails
                row.last_error = snap.error or "BALANCE_FETCH_FAILED"

        # Keep legacy single-balance fields synced with TON if verified, else STARS if verified
        ton_row = existing_by_currency.get("TON")
        stars_row = existing_by_currency.get("STARS")
        primary = (
            ton_row
            if ton_row is not None and ton_row.balance_amount is not None
            else (stars_row if stars_row is not None and stars_row.balance_amount is not None else None)
        )
        if primary is not None:
            account.last_balance_amount = primary.balance_amount
            account.last_balance_currency = primary.currency
            account.balance_verified_at = primary.verified_at

        db.flush()
        if commit:
            db.commit()
            db.refresh(account)
        return account

    def delete_account(
        self,
        db: Session,
        account_id: int,
        *,
        actor_user_id: int | None = None,
        is_admin: bool = True,
        commit: bool = True,
    ) -> bool:
        from sqlalchemy import delete as sa_delete
        from app.modules.execution.models import PurchaseRecord
        from app.modules.ledger.models import GiftOwnership
        from app.modules.rules.models import BuyRuleAccount

        acc = self.get_account(db, account_id, actor_user_id=actor_user_id, is_admin=is_admin)
        if acc is None:
            return False
        if db.scalar(select(PurchaseRecord.id).where(PurchaseRecord.account_id == account_id).limit(1)) is not None:
            raise ValueError("Cannot remove Telegram account with existing purchase history.")
        if db.scalar(select(GiftOwnership.id).where(GiftOwnership.account_id == account_id).limit(1)) is not None:
            raise ValueError("Cannot remove Telegram account with existing gift ownership records.")
        db.execute(sa_delete(BuyRuleAccount).where(BuyRuleAccount.account_id == account_id))
        db.delete(acc)
        db.flush()
        if commit:
            db.commit()
        return True
