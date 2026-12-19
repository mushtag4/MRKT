"""REST API endpoints for managing independent Telegram Accounts (V1 Scope)."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.modules.auth.audit import AuditService
from app.modules.auth.dependencies import get_client_ip, require_roles
from app.modules.accounts.models import TelegramAccount
from app.modules.accounts.service import AccountPermissionDeniedError, TelegramAccountService
from app.modules.users.models import User

router = APIRouter(prefix="/telegram-accounts", tags=["telegram-accounts"])
_service = TelegramAccountService()


class TelegramAccountCreateSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_code: str = Field(..., min_length=1, max_length=64)
    display_name: str = Field(..., min_length=1, max_length=128)
    account_label: str | None = Field(default=None, max_length=128)
    raw_session_string: str | None = Field(default=None, min_length=1)
    connection_state: Literal[
        "DISCONNECTED", "CONNECTED", "SESSION_EXPIRED", "AUTH_ERROR", "RATE_LIMITED"
    ] = "DISCONNECTED"
    last_balance_amount: Decimal | None = Field(default=None, ge=0)
    last_balance_currency: str | None = Field(default=None, max_length=16)


class TelegramAccountUpdateSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=128)
    account_label: str | None = Field(default=None, max_length=128)
    connection_state: Literal[
        "DISCONNECTED", "CONNECTED", "SESSION_EXPIRED", "AUTH_ERROR", "RATE_LIMITED"
    ] | None = None
    is_active: bool | None = None
    last_balance_amount: Decimal | None = Field(default=None, ge=0)
    last_balance_currency: str | None = Field(default=None, max_length=16)


class TelegramAccountSchema(BaseModel):
    """Public Telegram account view (strictly omits encrypted_session)."""

    id: int
    owner_user_id: int
    account_code: str
    display_name: str
    account_label: str | None
    has_encrypted_session: bool
    connection_state: str
    is_active: bool
    last_connected_at: datetime | None
    last_balance_amount: Decimal | None
    last_balance_currency: str | None
    balance_verified_at: datetime | None
    is_operation_locked: bool
    created_at: datetime


def _to_schema(acc: TelegramAccount) -> TelegramAccountSchema:
    return TelegramAccountSchema(
        id=acc.id,
        owner_user_id=acc.owner_user_id,
        account_code=acc.account_code,
        display_name=acc.display_name,
        account_label=acc.account_label,
        has_encrypted_session=bool(acc.encrypted_session),
        connection_state=acc.connection_state,
        is_active=acc.is_active,
        last_connected_at=acc.last_connected_at,
        last_balance_amount=acc.last_balance_amount,
        last_balance_currency=acc.last_balance_currency,
        balance_verified_at=acc.balance_verified_at,
        is_operation_locked=acc.active_operation_lock is not None,
        created_at=acc.created_at,
    )


@router.get("", response_model=list[TelegramAccountSchema])
def list_telegram_accounts(
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST")),
    db: Session = Depends(get_db),
) -> list[TelegramAccountSchema]:
    is_admin = "ADMIN" in current_user.role_codes
    return [
        _to_schema(acc)
        for acc in _service.list_accounts(db, owner_user_id=current_user.id, is_admin=is_admin)
    ]


@router.post("", response_model=TelegramAccountSchema, status_code=201)
def create_telegram_account(
    payload: TelegramAccountCreateSchema,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> TelegramAccountSchema:
    settings = get_settings()
    try:
        acc = _service.create_account(
            db,
            account_code=payload.account_code,
            display_name=payload.display_name,
            account_label=payload.account_label,
            raw_session_string=payload.raw_session_string,
            encryption_key=settings.telegram_session_encryption_key,
            connection_state=payload.connection_state,
            last_balance_amount=payload.last_balance_amount,
            last_balance_currency=payload.last_balance_currency,
            owner_user_id=current_user.id,
            commit=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="TELEGRAM_ACCOUNT_CREATED",
        status="SUCCESS",
        target_type="telegram_account",
        target_id=str(acc.id),
        ip_address=get_client_ip(request),
    )
    db.commit()
    return _to_schema(acc)


@router.patch("/{account_id}", response_model=TelegramAccountSchema)
def update_telegram_account(
    account_id: int,
    payload: TelegramAccountUpdateSchema,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> TelegramAccountSchema:
    is_admin = "ADMIN" in current_user.role_codes
    try:
        acc = _service.update_account(
            db,
            account_id,
            display_name=payload.display_name,
            account_label=payload.account_label,
            connection_state=payload.connection_state,
            is_active=payload.is_active,
            last_balance_amount=payload.last_balance_amount,
            last_balance_currency=payload.last_balance_currency,
            actor_user_id=current_user.id,
            is_admin=is_admin,
            commit=True,
        )
    except AccountPermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if acc is None:
        raise HTTPException(status_code=404, detail="TelegramAccount not found.")
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="TELEGRAM_ACCOUNT_UPDATED",
        status="SUCCESS",
        target_type="telegram_account",
        target_id=str(acc.id),
        ip_address=get_client_ip(request),
    )
    db.commit()
    return _to_schema(acc)
