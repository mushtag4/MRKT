"""REST API Router & Pydantic Schemas for TON Wallet Linking (P8-T1.4-B Step 3.2/1)."""

from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from typing import Literal, Protocol

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field, field_serializer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.auth.audit import AuditService
from app.modules.auth.dependencies import get_client_ip, require_roles
from app.modules.users.models import User
from app.modules.wallets.balance_service import TonWalletBalanceDTO, TonWalletBalanceService
from app.modules.wallets.linking_service import (
    LinkedWalletDTO,
    LinkWalletCommand,
    TonWalletLinkingService,
    WalletLinkingError,
)
from app.modules.wallets.rate_limit import (
    RateLimitExceededError,
    RateLimiterUnavailableError,
    TonWalletRateLimiter,
    get_shared_ton_wallet_rate_limiter,
)
from app.modules.wallets.ton_proof import (
    TonProofChallengeError,
    TonProofChallengeService,
)

router = APIRouter(prefix="/wallets/ton", tags=["ton-wallets"])


class TonChallengeRequestSchema(BaseModel):
    """Request payload for issuing a TON Proof challenge."""

    model_config = ConfigDict(extra="forbid")

    chain_id: Literal[-239, -3]


class TonChallengeResponseSchema(BaseModel):
    """Response payload containing a single-use TON Proof nonce."""

    nonce: str
    chain_id: Literal[-239, -3]
    ttl_seconds: int
    expires_at: datetime


class TonVerifyRequestSchema(BaseModel):
    """TON Connect Proof payload submitted by Angular for verification & linking."""

    model_config = ConfigDict(extra="forbid")

    address: str = Field(..., min_length=1, max_length=128)
    chain_id: Literal[-239, -3]
    account_chain_id: Literal[-239, -3]
    account_public_key: str | None = Field(default=None, max_length=128)
    wallet_state_init: str = Field(..., min_length=1, max_length=65536)
    timestamp: int = Field(..., gt=0)
    domain_value: str = Field(..., min_length=1, max_length=128)
    domain_length_bytes: int = Field(..., ge=1, le=128)
    payload: str = Field(..., min_length=1, max_length=128)
    signature: str = Field(..., min_length=1, max_length=512)
    wallet_app: str | None = Field(default=None, max_length=64)


class LinkedWalletResponseSchema(BaseModel):
    """Public linked TON wallet DTO (omits public_key and state_init_hash)."""

    id: int
    public_address: str
    workchain: int
    chain_id: int
    wallet_version: str
    wallet_app: str | None
    ton_proof_verified_at: datetime
    is_active: bool
    created_at: datetime
    unlinked_at: datetime | None


class LinkedWalletListResponseSchema(BaseModel):
    """List wrapper for linked TON wallets."""

    items: list[LinkedWalletResponseSchema]


class TonWalletBalanceResponseSchema(BaseModel):
    """Public read-only TON balance response schema."""

    wallet_id: int
    public_address: str
    chain_id: int
    balance_ton: Decimal
    balance_nanotons: str
    fetched_at: datetime
    cached: bool
    source: str

    @field_serializer("balance_ton", when_used="json")
    def _serialize_balance_ton(self, value: Decimal) -> str:
        """Serialize Decimal as fixed-point 9-decimal string (never scientific notation)."""
        return format(value.quantize(Decimal("0.000000001")), "f")


class TonWalletBalanceProvider(Protocol):
    """Protocol interface for the TON wallet balance service dependency (`TonWalletBalanceService`)."""

    def get_wallet_balance(
        self,
        db: Session,
        *,
        actor_user: User,
        wallet_id: int,
        ip_address: str | None = None,
    ) -> TonWalletBalanceDTO | TonWalletBalanceResponseSchema: ...


def get_challenge_service() -> TonProofChallengeService:
    """DI provider for TonProofChallengeService."""
    return TonProofChallengeService()


def get_linking_service() -> TonWalletLinkingService:
    """DI provider for TonWalletLinkingService."""
    return TonWalletLinkingService()


def get_balance_service() -> TonWalletBalanceProvider:
    """DI provider for TonWalletBalanceService."""
    return TonWalletBalanceService()


def get_ton_wallet_rate_limiter() -> TonWalletRateLimiter:
    """DI provider returning the per-worker singleton TON wallet rate limiter."""
    return get_shared_ton_wallet_rate_limiter()


def enforce_ton_wallet_rate_limit(operation: str) -> Callable[..., User]:
    """Build synchronous dependency enforcing auth/RBAC first, then per-user rate limit."""

    def _rate_limit_dependency(
        current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
        limiter: TonWalletRateLimiter = Depends(get_ton_wallet_rate_limiter),
    ) -> User:
        try:
            limiter.check_and_consume(operation=operation, user_id=current_user.id)
        except RateLimitExceededError as exc:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                headers={"Retry-After": str(exc.retry_after_seconds)},
                detail={
                    "code": "RATE_LIMITED",
                    "message": "Too many requests. Please retry later.",
                },
            ) from exc
        except RateLimiterUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={
                    "code": "SERVICE_UNAVAILABLE",
                    "message": "Rate limiter unavailable.",
                },
            ) from exc
        return current_user

    return _rate_limit_dependency


def _to_response_schema(dto: LinkedWalletDTO) -> LinkedWalletResponseSchema:
    return LinkedWalletResponseSchema(
        id=dto.id,
        public_address=dto.public_address,
        workchain=dto.workchain,
        chain_id=dto.chain_id,
        wallet_version=dto.wallet_version,
        wallet_app=dto.wallet_app,
        ton_proof_verified_at=dto.ton_proof_verified_at,
        is_active=dto.is_active,
        created_at=dto.created_at,
        unlinked_at=dto.unlinked_at,
    )


def _raise_http_from_linking_error(exc: WalletLinkingError) -> None:
    raise HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": str(exc)},
    ) from exc


@router.post(
    "/challenge",
    response_model=TonChallengeResponseSchema,
    status_code=status.HTTP_201_CREATED,
)
def create_ton_proof_challenge(
    body: TonChallengeRequestSchema,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(enforce_ton_wallet_rate_limit("challenge")),
    challenge_service: TonProofChallengeService = Depends(get_challenge_service),
) -> TonChallengeResponseSchema:
    """Issue a single-use TON Proof challenge bound to the authenticated user."""
    try:
        challenge = challenge_service.issue_challenge(
            user_id=current_user.id,
            chain=str(body.chain_id),
        )
    except TonProofChallengeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": exc.code.value, "message": str(exc)},
        ) from exc

    try:
        AuditService.log_event(
            db,
            actor_user_id=current_user.id,
            action="TON_PROOF_CHALLENGE_ISSUED",
            status="SUCCESS",
            target_type="ton_challenge",
            target_id=None,
            ip_address=get_client_ip(request),
            details={"chain_id": body.chain_id},
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        challenge_service.revoke_challenge(challenge.nonce)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "code": "INTERNAL_SERVER_ERROR",
                "message": "Could not record challenge audit log.",
            },
        ) from exc

    return TonChallengeResponseSchema(
        nonce=challenge.nonce,
        chain_id=body.chain_id,
        ttl_seconds=challenge.ttl_seconds,
        expires_at=challenge.expires_at,
    )


@router.post(
    "/verify",
    response_model=LinkedWalletResponseSchema,
    status_code=status.HTTP_201_CREATED,
)
def verify_and_link_ton_wallet(
    body: TonVerifyRequestSchema,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(enforce_ton_wallet_rate_limit("verify")),
    linking_service: TonWalletLinkingService = Depends(get_linking_service),
) -> LinkedWalletResponseSchema:
    """Verify TON Proof, consume nonce atomically, and link wallet to current_user."""
    command = LinkWalletCommand(
        address=body.address,
        chain_id=body.chain_id,
        account_chain_id=body.account_chain_id,
        account_public_key=body.account_public_key,
        wallet_state_init=body.wallet_state_init,
        timestamp=body.timestamp,
        domain_value=body.domain_value,
        domain_length_bytes=body.domain_length_bytes,
        payload=body.payload,
        signature=body.signature,
        wallet_app=body.wallet_app,
    )
    try:
        dto = linking_service.verify_and_link_wallet(
            db,
            actor_user=current_user,
            command=command,
            ip_address=get_client_ip(request),
        )
        return _to_response_schema(dto)
    except WalletLinkingError as exc:
        _raise_http_from_linking_error(exc)


@router.get(
    "/",
    response_model=LinkedWalletListResponseSchema,
    status_code=status.HTTP_200_OK,
)
def list_linked_ton_wallets(
    request: Request,
    include_inactive: bool = False,
    user_id: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    current_user: User = Depends(enforce_ton_wallet_rate_limit("list")),
    linking_service: TonWalletLinkingService = Depends(get_linking_service),
) -> LinkedWalletListResponseSchema:
    """List linked TON wallets for current_user (or target user_id for ADMIN)."""
    try:
        items = linking_service.list_wallets(
            db,
            actor_user=current_user,
            target_user_id=user_id,
            include_inactive=include_inactive,
            ip_address=get_client_ip(request),
        )
        return LinkedWalletListResponseSchema(
            items=[_to_response_schema(item) for item in items]
        )
    except WalletLinkingError as exc:
        _raise_http_from_linking_error(exc)


@router.delete(
    "/{wallet_id}",
    response_model=LinkedWalletResponseSchema,
    status_code=status.HTTP_200_OK,
)
def unlink_ton_wallet(
    request: Request,
    wallet_id: int = Path(..., ge=1),
    db: Session = Depends(get_db),
    current_user: User = Depends(enforce_ton_wallet_rate_limit("unlink")),
    linking_service: TonWalletLinkingService = Depends(get_linking_service),
) -> LinkedWalletResponseSchema:
    """Soft-unlink an active TON wallet owned by current_user (or any for ADMIN)."""
    try:
        dto = linking_service.unlink_wallet(
            db,
            actor_user=current_user,
            wallet_id=wallet_id,
            ip_address=get_client_ip(request),
        )
        return _to_response_schema(dto)
    except WalletLinkingError as exc:
        _raise_http_from_linking_error(exc)


@router.get(
    "/{wallet_id}/balance",
    response_model=TonWalletBalanceResponseSchema,
    status_code=status.HTTP_200_OK,
)
def get_linked_ton_wallet_balance(
    request: Request,
    wallet_id: int = Path(..., ge=1),
    db: Session = Depends(get_db),
    current_user: User = Depends(enforce_ton_wallet_rate_limit("balance")),
    balance_service: TonWalletBalanceProvider = Depends(get_balance_service),
) -> TonWalletBalanceResponseSchema:
    """Read public TON balance for an active linked wallet."""
    try:
        res = balance_service.get_wallet_balance(
            db,
            actor_user=current_user,
            wallet_id=wallet_id,
            ip_address=get_client_ip(request),
        )
        if isinstance(res, TonWalletBalanceResponseSchema):
            return res
        return TonWalletBalanceResponseSchema(
            wallet_id=res.wallet_id,
            public_address=res.public_address,
            chain_id=res.chain_id,
            balance_ton=res.balance_ton,
            balance_nanotons=res.balance_nanotons,
            fetched_at=res.fetched_at,
            cached=res.cached,
            source=res.source,
        )
    except WalletLinkingError as exc:
        _raise_http_from_linking_error(exc)
