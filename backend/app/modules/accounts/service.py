"""Service layer for managing independent Telegram Accounts (V1 Scope)."""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.accounts.models import TelegramAccount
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
        stmt = select(TelegramAccount)
        if not is_admin:
            if owner_user_id is None:
                return []
            stmt = stmt.where(TelegramAccount.owner_user_id == owner_user_id)
        return list(db.scalars(stmt.order_by(TelegramAccount.id.asc())).all())

    def get_account(
        self,
        db: Session,
        account_id: int,
        *,
        actor_user_id: int | None = None,
        is_admin: bool = True,
    ) -> TelegramAccount | None:
        acc = db.get(TelegramAccount, account_id)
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
        db.flush()
        if commit:
            db.commit()
            db.refresh(acc)
        return acc
