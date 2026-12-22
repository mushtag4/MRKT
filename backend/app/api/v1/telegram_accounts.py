"""REST API endpoints for managing independent Telegram Accounts (V1 Scope)."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.modules.auth.audit import AuditService
from app.modules.auth.dependencies import get_client_ip, require_roles
from app.modules.accounts.models import TelegramAccount
from app.modules.accounts.service import AccountPermissionDeniedError, TelegramAccountService
from app.modules.accounts.telethon_auth import (
    InvalidTwoFactorPasswordError,
    InvalidVerificationCodeError,
    TelegramAccountAuthError,
    TelegramAuthRateLimitError,
    TwoFactorPasswordRequiredError,
    get_telegram_login_store,
    get_telethon_client_driver,
    hash_phone_number,
    mask_phone_number,
    normalize_phone_number,
    require_telethon_api_credentials,
)
from app.modules.marketplaces.adapters.telegram_session import decrypt_session_string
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


class TelegramAccountBalanceSchema(BaseModel):
    currency: str
    balance_amount: Decimal | None = None
    verified_at: datetime | None = None
    last_error: str | None = None


class TelegramAccountSchema(BaseModel):
    """Public Telegram account view (strictly omits encrypted_session)."""

    id: int
    owner_user_id: int
    account_code: str
    display_name: str
    account_label: str | None
    telegram_user_id: int | None = None
    masked_phone: str | None = None
    has_encrypted_session: bool
    connection_state: str
    is_active: bool
    last_connected_at: datetime | None
    last_balance_amount: Decimal | None
    last_balance_currency: str | None
    balance_verified_at: datetime | None
    balances: list[TelegramAccountBalanceSchema] = Field(default_factory=list)
    is_operation_locked: bool
    created_at: datetime


def _to_schema(acc: TelegramAccount) -> TelegramAccountSchema:
    return TelegramAccountSchema(
        id=acc.id,
        owner_user_id=acc.owner_user_id,
        account_code=acc.account_code,
        display_name=acc.display_name,
        account_label=acc.account_label,
        telegram_user_id=acc.telegram_user_id,
        masked_phone=acc.masked_phone,
        has_encrypted_session=bool(acc.encrypted_session),
        connection_state=acc.connection_state,
        is_active=acc.is_active,
        last_connected_at=acc.last_connected_at,
        last_balance_amount=acc.last_balance_amount,
        last_balance_currency=acc.last_balance_currency,
        balance_verified_at=acc.balance_verified_at,
        balances=[
            TelegramAccountBalanceSchema(
                currency=b.currency,
                balance_amount=b.balance_amount,
                verified_at=b.verified_at,
                last_error=b.last_error,
            )
            for b in (getattr(acc, "balances", None) or [])
        ],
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


class TelegramAuthStartSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone_number: str = Field(..., min_length=7, max_length=32)
    account_code: str | None = Field(default=None, max_length=64)
    display_name: str | None = Field(default=None, max_length=128)


class TelegramAuthStartResponseSchema(BaseModel):
    login_token: str
    masked_phone: str
    status: Literal["CODE_SENT"]


class TelegramAuthVerifySchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    login_token: str = Field(..., min_length=8, max_length=128)
    code: str = Field(..., min_length=2, max_length=16)
    password: str | None = Field(default=None, min_length=1, max_length=256)
    account_code: str | None = Field(default=None, max_length=64)
    display_name: str | None = Field(default=None, max_length=128)


class TelegramAuthVerifyResponseSchema(BaseModel):
    status: Literal["CONNECTED", "PASSWORD_REQUIRED"]
    login_token: str | None = None
    account: TelegramAccountSchema | None = None


@router.post("/auth/start", response_model=TelegramAuthStartResponseSchema)
async def start_telegram_account_login(
    payload: TelegramAuthStartSchema,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> TelegramAuthStartResponseSchema:
    settings = get_settings()
    try:
        normalized_phone = normalize_phone_number(payload.phone_number)
        masked = mask_phone_number(normalized_phone)
        p_hash = hash_phone_number(normalized_phone)
        if db.scalar(select(TelegramAccount.id).where(TelegramAccount.phone_hash == p_hash)) is not None:
            raise HTTPException(status_code=409, detail="This Telegram phone number is already registered.")
        if payload.account_code and payload.account_code.strip():
            code_clean = payload.account_code.strip()
            if db.scalar(select(TelegramAccount.id).where(TelegramAccount.account_code == code_clean)) is not None:
                raise HTTPException(status_code=409, detail=f"Account code '{code_clean}' already exists.")

        api_id, api_hash, _ = require_telethon_api_credentials(settings)
        driver = get_telethon_client_driver()
        phone_code_hash, pending_session = await driver.send_code(
            api_id=api_id, api_hash=api_hash, phone=normalized_phone
        )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except TelegramAuthRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except TelegramAccountAuthError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    pending = await get_telegram_login_store().create(
        owner_user_id=current_user.id,
        phone=normalized_phone,
        masked_phone=masked,
        phone_hash=p_hash,
        phone_code_hash=phone_code_hash,
        pending_session_string=pending_session,
        account_code=payload.account_code.strip() if payload.account_code and payload.account_code.strip() else None,
        display_name=payload.display_name.strip() if payload.display_name and payload.display_name.strip() else None,
    )
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="TELEGRAM_ACCOUNT_LOGIN_STARTED",
        status="SUCCESS",
        target_type="telegram_account",
        target_id=masked,
        ip_address=get_client_ip(request),
    )
    db.commit()
    return TelegramAuthStartResponseSchema(
        login_token=pending.login_token,
        masked_phone=masked,
        status="CODE_SENT",
    )


@router.post("/auth/verify", response_model=TelegramAuthVerifyResponseSchema)
async def verify_telegram_account_login(
    payload: TelegramAuthVerifySchema,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> TelegramAuthVerifyResponseSchema:
    settings = get_settings()
    store = get_telegram_login_store()
    pending = await store.get_for_user(payload.login_token, current_user.id)
    if pending is None:
        raise HTTPException(status_code=404, detail="Login session expired or not found.")

    try:
        api_id, api_hash, enc_key = require_telethon_api_credentials(settings)
        driver = get_telethon_client_driver()
        identity = await driver.verify_code(
            api_id=api_id,
            api_hash=api_hash,
            session_string=pending.pending_session_string,
            phone=pending.phone,
            code=payload.code.strip(),
            phone_code_hash=pending.phone_code_hash,
            password=payload.password,
        )
    except TwoFactorPasswordRequiredError:
        return TelegramAuthVerifyResponseSchema(
            status="PASSWORD_REQUIRED",
            login_token=pending.login_token,
            account=None,
        )
    except InvalidVerificationCodeError as exc:
        AuditService.log_event(
            db,
            actor_user_id=current_user.id,
            action="TELEGRAM_ACCOUNT_LOGIN_FAILED",
            status="FAILURE",
            target_type="telegram_account",
            target_id=pending.masked_phone,
            ip_address=get_client_ip(request),
            details={"reason": "invalid_code"},
        )
        db.commit()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except InvalidTwoFactorPasswordError as exc:
        AuditService.log_event(
            db,
            actor_user_id=current_user.id,
            action="TELEGRAM_ACCOUNT_LOGIN_FAILED",
            status="FAILURE",
            target_type="telegram_account",
            target_id=pending.masked_phone,
            ip_address=get_client_ip(request),
            details={"reason": "invalid_2fa_password"},
        )
        db.commit()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except TelegramAuthRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except TelegramAccountAuthError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    if (
        db.scalar(
            select(TelegramAccount.id).where(TelegramAccount.telegram_user_id == identity.telegram_user_id)
        )
        is not None
    ):
        await store.consume(pending.login_token)
        raise HTTPException(status_code=409, detail="This Telegram account is already registered.")

    final_code = (
        (payload.account_code.strip() if payload.account_code and payload.account_code.strip() else None)
        or pending.account_code
        or f"tg_{identity.telegram_user_id}"
    )
    final_name = (
        (payload.display_name.strip() if payload.display_name and payload.display_name.strip() else None)
        or pending.display_name
        or identity.display_name
    )

    try:
        acc = _service.create_account(
            db,
            account_code=final_code,
            display_name=final_name,
            account_label=identity.username,
            telegram_user_id=identity.telegram_user_id,
            masked_phone=pending.masked_phone,
            phone_hash=pending.phone_hash,
            raw_session_string=identity.session_string,
            encryption_key=enc_key,
            connection_state="CONNECTED",
            owner_user_id=current_user.id,
            commit=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    await store.consume(pending.login_token)
    try:
        balances = await get_telethon_client_driver().fetch_account_balances(
            api_id=api_id,
            api_hash=api_hash,
            session_string=identity.session_string,
        )
        acc = _service.apply_balance_snapshots(db, acc, balances, commit=False)
    except Exception:
        pass
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="TELEGRAM_ACCOUNT_CONNECTED",
        status="SUCCESS",
        target_type="telegram_account",
        target_id=str(acc.id),
        ip_address=get_client_ip(request),
        details={"masked_phone": pending.masked_phone},
    )
    db.commit()
    return TelegramAuthVerifyResponseSchema(
        status="CONNECTED",
        login_token=None,
        account=_to_schema(acc),
    )


@router.post("/{account_id}/reconnect", response_model=TelegramAccountSchema)
async def reconnect_telegram_account(
    account_id: int,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> TelegramAccountSchema:
    settings = get_settings()
    is_admin = "ADMIN" in current_user.role_codes
    try:
        acc = _service.get_account(db, account_id, actor_user_id=current_user.id, is_admin=is_admin)
    except AccountPermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    if acc is None:
        raise HTTPException(status_code=404, detail="TelegramAccount not found.")
    if not acc.encrypted_session:
        raise HTTPException(status_code=422, detail="Account has no stored encrypted session.")

    try:
        api_id, api_hash, enc_key = require_telethon_api_credentials(settings)
        session_str = decrypt_session_string(acc.encrypted_session, enc_key)
        connected, new_state, username = await get_telethon_client_driver().check_session(
            api_id=api_id, api_hash=api_hash, session_string=session_str
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Session check failed: {type(exc).__name__}") from exc

    updated = _service.update_account(
        db,
        account_id,
        account_label=username if username is not None else acc.account_label,
        connection_state=new_state,
        actor_user_id=current_user.id,
        is_admin=is_admin,
        commit=True,
    )
    if connected and updated is not None:
        try:
            balances = await get_telethon_client_driver().fetch_account_balances(
                api_id=api_id, api_hash=api_hash, session_string=session_str
            )
            updated = _service.apply_balance_snapshots(db, updated, balances, commit=True)
        except Exception:
            pass
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="TELEGRAM_ACCOUNT_RECONNECTED",
        status="SUCCESS" if connected else "FAILURE",
        target_type="telegram_account",
        target_id=str(account_id),
        ip_address=get_client_ip(request),
        details={"connection_state": new_state},
    )
    db.commit()
    assert updated is not None
    return _to_schema(updated)


@router.post("/{account_id}/refresh-balance", response_model=TelegramAccountSchema)
async def refresh_telegram_account_balance(
    account_id: int,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> TelegramAccountSchema:
    settings = get_settings()
    is_admin = "ADMIN" in current_user.role_codes
    try:
        acc = _service.get_account(db, account_id, actor_user_id=current_user.id, is_admin=is_admin)
    except AccountPermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    if acc is None:
        raise HTTPException(status_code=404, detail="TelegramAccount not found.")
    if not acc.encrypted_session:
        raise HTTPException(status_code=422, detail="Account has no stored encrypted session.")

    try:
        api_id, api_hash, enc_key = require_telethon_api_credentials(settings)
        session_str = decrypt_session_string(acc.encrypted_session, enc_key)
        balances = await get_telethon_client_driver().fetch_account_balances(
            api_id=api_id, api_hash=api_hash, session_string=session_str
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Balance fetch failed: {type(exc).__name__}") from exc

    updated = _service.apply_balance_snapshots(db, acc, balances, commit=False)
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="TELEGRAM_ACCOUNT_BALANCE_REFRESHED",
        status="SUCCESS",
        target_type="telegram_account",
        target_id=str(account_id),
        ip_address=get_client_ip(request),
        details={
            cur: {
                "verified": snap.amount is not None,
                "error": snap.error,
            }
            for cur, snap in balances.items()
        },
    )
    db.commit()
    db.refresh(updated)
    return _to_schema(updated)


@router.post("/{account_id}/disconnect", response_model=TelegramAccountSchema)
def disconnect_telegram_account(
    account_id: int,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> TelegramAccountSchema:
    is_admin = "ADMIN" in current_user.role_codes
    try:
        acc = _service.update_account(
            db,
            account_id,
            connection_state="DISCONNECTED",
            actor_user_id=current_user.id,
            is_admin=is_admin,
            commit=True,
        )
    except AccountPermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    if acc is None:
        raise HTTPException(status_code=404, detail="TelegramAccount not found.")
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="TELEGRAM_ACCOUNT_DISCONNECTED",
        status="SUCCESS",
        target_type="telegram_account",
        target_id=str(account_id),
        ip_address=get_client_ip(request),
    )
    db.commit()
    return _to_schema(acc)


@router.delete("/{account_id}", status_code=204)
def delete_telegram_account(
    account_id: int,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> None:
    is_admin = "ADMIN" in current_user.role_codes
    try:
        deleted = _service.delete_account(
            db, account_id, actor_user_id=current_user.id, is_admin=is_admin, commit=True
        )
    except AccountPermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="TelegramAccount not found.")
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="TELEGRAM_ACCOUNT_DELETED",
        status="SUCCESS",
        target_type="telegram_account",
        target_id=str(account_id),
        ip_address=get_client_ip(request),
    )
    db.commit()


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


class TelegramAuthStartSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone_number: str = Field(..., min_length=7, max_length=32)
    account_code: str | None = Field(default=None, max_length=64)
    display_name: str | None = Field(default=None, max_length=128)


class TelegramAuthStartResponseSchema(BaseModel):
    login_token: str
    masked_phone: str
    status: Literal["CODE_SENT"]


class TelegramAuthVerifySchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    login_token: str = Field(..., min_length=8, max_length=128)
    code: str = Field(..., min_length=2, max_length=16)
    password: str | None = Field(default=None, min_length=1, max_length=256)
    account_code: str | None = Field(default=None, max_length=64)
    display_name: str | None = Field(default=None, max_length=128)


class TelegramAuthVerifyResponseSchema(BaseModel):
    status: Literal["CONNECTED", "PASSWORD_REQUIRED"]
    login_token: str | None = None
    account: TelegramAccountSchema | None = None


@router.post("/auth/start", response_model=TelegramAuthStartResponseSchema)
async def start_telegram_account_login(
    payload: TelegramAuthStartSchema,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> TelegramAuthStartResponseSchema:
    settings = get_settings()
    try:
        normalized_phone = normalize_phone_number(payload.phone_number)
        masked = mask_phone_number(normalized_phone)
        p_hash = hash_phone_number(normalized_phone)
        if db.scalar(select(TelegramAccount.id).where(TelegramAccount.phone_hash == p_hash)) is not None:
            raise HTTPException(status_code=409, detail="This Telegram phone number is already registered.")
        if payload.account_code and payload.account_code.strip():
            code_clean = payload.account_code.strip()
            if db.scalar(select(TelegramAccount.id).where(TelegramAccount.account_code == code_clean)) is not None:
                raise HTTPException(status_code=409, detail=f"Account code '{code_clean}' already exists.")

        api_id, api_hash, _ = require_telethon_api_credentials(settings)
        driver = get_telethon_client_driver()
        phone_code_hash, pending_session = await driver.send_code(
            api_id=api_id, api_hash=api_hash, phone=normalized_phone
        )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except TelegramAuthRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except TelegramAccountAuthError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    pending = await get_telegram_login_store().create(
        owner_user_id=current_user.id,
        phone=normalized_phone,
        masked_phone=masked,
        phone_hash=p_hash,
        phone_code_hash=phone_code_hash,
        pending_session_string=pending_session,
        account_code=payload.account_code.strip() if payload.account_code and payload.account_code.strip() else None,
        display_name=payload.display_name.strip() if payload.display_name and payload.display_name.strip() else None,
    )
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="TELEGRAM_ACCOUNT_LOGIN_STARTED",
        status="SUCCESS",
        target_type="telegram_account",
        target_id=masked,
        ip_address=get_client_ip(request),
    )
    db.commit()
    return TelegramAuthStartResponseSchema(
        login_token=pending.login_token,
        masked_phone=masked,
        status="CODE_SENT",
    )


@router.post("/auth/verify", response_model=TelegramAuthVerifyResponseSchema)
async def verify_telegram_account_login(
    payload: TelegramAuthVerifySchema,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> TelegramAuthVerifyResponseSchema:
    settings = get_settings()
    store = get_telegram_login_store()
    pending = await store.get_for_user(payload.login_token, current_user.id)
    if pending is None:
        raise HTTPException(status_code=404, detail="Login session expired or not found.")

    try:
        api_id, api_hash, enc_key = require_telethon_api_credentials(settings)
        driver = get_telethon_client_driver()
        identity = await driver.verify_code(
            api_id=api_id,
            api_hash=api_hash,
            session_string=pending.pending_session_string,
            phone=pending.phone,
            code=payload.code.strip(),
            phone_code_hash=pending.phone_code_hash,
            password=payload.password,
        )
    except TwoFactorPasswordRequiredError:
        return TelegramAuthVerifyResponseSchema(
            status="PASSWORD_REQUIRED",
            login_token=pending.login_token,
            account=None,
        )
    except InvalidVerificationCodeError as exc:
        AuditService.log_event(
            db,
            actor_user_id=current_user.id,
            action="TELEGRAM_ACCOUNT_LOGIN_FAILED",
            status="FAILURE",
            target_type="telegram_account",
            target_id=pending.masked_phone,
            ip_address=get_client_ip(request),
            details={"reason": "invalid_code"},
        )
        db.commit()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except InvalidTwoFactorPasswordError as exc:
        AuditService.log_event(
            db,
            actor_user_id=current_user.id,
            action="TELEGRAM_ACCOUNT_LOGIN_FAILED",
            status="FAILURE",
            target_type="telegram_account",
            target_id=pending.masked_phone,
            ip_address=get_client_ip(request),
            details={"reason": "invalid_2fa_password"},
        )
        db.commit()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except TelegramAuthRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except TelegramAccountAuthError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    if (
        db.scalar(
            select(TelegramAccount.id).where(TelegramAccount.telegram_user_id == identity.telegram_user_id)
        )
        is not None
    ):
        await store.consume(pending.login_token)
        raise HTTPException(status_code=409, detail="This Telegram account is already registered.")

    final_code = (
        (payload.account_code.strip() if payload.account_code and payload.account_code.strip() else None)
        or pending.account_code
        or f"tg_{identity.telegram_user_id}"
    )
    final_name = (
        (payload.display_name.strip() if payload.display_name and payload.display_name.strip() else None)
        or pending.display_name
        or identity.display_name
    )

    try:
        acc = _service.create_account(
            db,
            account_code=final_code,
            display_name=final_name,
            account_label=identity.username,
            telegram_user_id=identity.telegram_user_id,
            masked_phone=pending.masked_phone,
            phone_hash=pending.phone_hash,
            raw_session_string=identity.session_string,
            encryption_key=enc_key,
            connection_state="CONNECTED",
            owner_user_id=current_user.id,
            commit=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    await store.consume(pending.login_token)
    try:
        balances = await get_telethon_client_driver().fetch_account_balances(
            api_id=api_id,
            api_hash=api_hash,
            session_string=identity.session_string,
        )
        acc = _service.apply_balance_snapshots(db, acc, balances, commit=False)
    except Exception:
        pass
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="TELEGRAM_ACCOUNT_CONNECTED",
        status="SUCCESS",
        target_type="telegram_account",
        target_id=str(acc.id),
        ip_address=get_client_ip(request),
        details={"masked_phone": pending.masked_phone},
    )
    db.commit()
    return TelegramAuthVerifyResponseSchema(
        status="CONNECTED",
        login_token=None,
        account=_to_schema(acc),
    )


@router.post("/{account_id}/reconnect", response_model=TelegramAccountSchema)
async def reconnect_telegram_account(
    account_id: int,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> TelegramAccountSchema:
    settings = get_settings()
    is_admin = "ADMIN" in current_user.role_codes
    try:
        acc = _service.get_account(db, account_id, actor_user_id=current_user.id, is_admin=is_admin)
    except AccountPermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    if acc is None:
        raise HTTPException(status_code=404, detail="TelegramAccount not found.")
    if not acc.encrypted_session:
        raise HTTPException(status_code=422, detail="Account has no stored encrypted session.")

    try:
        api_id, api_hash, enc_key = require_telethon_api_credentials(settings)
        session_str = decrypt_session_string(acc.encrypted_session, enc_key)
        connected, new_state, username = await get_telethon_client_driver().check_session(
            api_id=api_id, api_hash=api_hash, session_string=session_str
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Session check failed: {type(exc).__name__}") from exc

    updated = _service.update_account(
        db,
        account_id,
        account_label=username if username is not None else acc.account_label,
        connection_state=new_state,
        actor_user_id=current_user.id,
        is_admin=is_admin,
        commit=True,
    )
    if connected and updated is not None:
        try:
            balances = await get_telethon_client_driver().fetch_account_balances(
                api_id=api_id, api_hash=api_hash, session_string=session_str
            )
            updated = _service.apply_balance_snapshots(db, updated, balances, commit=True)
        except Exception:
            pass
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="TELEGRAM_ACCOUNT_RECONNECTED",
        status="SUCCESS" if connected else "FAILURE",
        target_type="telegram_account",
        target_id=str(account_id),
        ip_address=get_client_ip(request),
        details={"connection_state": new_state},
    )
    db.commit()
    assert updated is not None
    return _to_schema(updated)


@router.post("/{account_id}/refresh-balance", response_model=TelegramAccountSchema)
async def refresh_telegram_account_balance(
    account_id: int,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> TelegramAccountSchema:
    settings = get_settings()
    is_admin = "ADMIN" in current_user.role_codes
    try:
        acc = _service.get_account(db, account_id, actor_user_id=current_user.id, is_admin=is_admin)
    except AccountPermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    if acc is None:
        raise HTTPException(status_code=404, detail="TelegramAccount not found.")
    if not acc.encrypted_session:
        raise HTTPException(status_code=422, detail="Account has no stored encrypted session.")

    try:
        api_id, api_hash, enc_key = require_telethon_api_credentials(settings)
        session_str = decrypt_session_string(acc.encrypted_session, enc_key)
        balances = await get_telethon_client_driver().fetch_account_balances(
            api_id=api_id, api_hash=api_hash, session_string=session_str
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Balance fetch failed: {type(exc).__name__}") from exc

    updated = _service.apply_balance_snapshots(db, acc, balances, commit=False)
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="TELEGRAM_ACCOUNT_BALANCE_REFRESHED",
        status="SUCCESS",
        target_type="telegram_account",
        target_id=str(account_id),
        ip_address=get_client_ip(request),
        details={
            cur: {
                "verified": snap.amount is not None,
                "error": snap.error,
            }
            for cur, snap in balances.items()
        },
    )
    db.commit()
    db.refresh(updated)
    return _to_schema(updated)


@router.post("/{account_id}/disconnect", response_model=TelegramAccountSchema)
def disconnect_telegram_account(
    account_id: int,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> TelegramAccountSchema:
    is_admin = "ADMIN" in current_user.role_codes
    try:
        acc = _service.update_account(
            db,
            account_id,
            connection_state="DISCONNECTED",
            actor_user_id=current_user.id,
            is_admin=is_admin,
            commit=True,
        )
    except AccountPermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    if acc is None:
        raise HTTPException(status_code=404, detail="TelegramAccount not found.")
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="TELEGRAM_ACCOUNT_DISCONNECTED",
        status="SUCCESS",
        target_type="telegram_account",
        target_id=str(account_id),
        ip_address=get_client_ip(request),
    )
    db.commit()
    return _to_schema(acc)


@router.delete("/{account_id}", status_code=204)
def delete_telegram_account(
    account_id: int,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> None:
    is_admin = "ADMIN" in current_user.role_codes
    try:
        deleted = _service.delete_account(
            db, account_id, actor_user_id=current_user.id, is_admin=is_admin, commit=True
        )
    except AccountPermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="TelegramAccount not found.")
    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="TELEGRAM_ACCOUNT_DELETED",
        status="SUCCESS",
        target_type="telegram_account",
        target_id=str(account_id),
        ip_address=get_client_ip(request),
    )
    db.commit()
