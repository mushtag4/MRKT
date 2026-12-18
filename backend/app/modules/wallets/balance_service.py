"""Read-only TON wallet balance service with network-aware RPC and 15s Redis cache."""

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import json
import logging

import httpx
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.redis import borrow_redis_client
from app.modules.users.models import User
from app.modules.wallets.adapters.ton_connect import (
    NANOTON_PER_TON,
    TonConnectWalletAdapter,
    parse_non_negative_nanotons,
)
from app.modules.wallets.linking_service import (
    TonWalletLinkingService,
    WalletLinkingError,
    _require_wallet_role,
)
from app.modules.wallets.models import LinkedTonWallet

logger = logging.getLogger(__name__)

TON_DECIMAL_QUANT = Decimal("0.000000001")
MAX_RPC_TIMEOUT_SECONDS = 5.0
BALANCE_CACHE_TTL_SECONDS = 15
BALANCE_CACHE_PREFIX = "ton_balance:"


@dataclass(frozen=True, slots=True)
class TonWalletBalanceDTO:
    """Public read-only TON wallet balance output."""

    wallet_id: int
    public_address: str
    chain_id: int
    balance_ton: Decimal
    balance_nanotons: str
    fetched_at: datetime
    cached: bool
    source: str


class TonWalletBalanceService:
    """Queries public TON balance with ownership/active checks, 15s Redis cache, and RPC fallback."""

    def __init__(
        self,
        *,
        redis_client: Redis | None = None,
        http_client: httpx.Client | None = None,
        settings: Settings | None = None,
        cache_prefix: str = BALANCE_CACHE_PREFIX,
    ) -> None:
        self._redis = redis_client
        self._http_client = http_client
        self._settings = settings or get_settings()
        self._cache_prefix = cache_prefix

    def _cache_key(self, chain_id: int, canonical_address: str) -> str:
        return f"{self._cache_prefix}{chain_id}:{canonical_address}"

    def _rpc_url_for_chain(self, chain_id: int) -> str:
        if chain_id == -239:
            url = (self._settings.toncenter_mainnet_rpc_url or "").strip().rstrip("/")
        elif chain_id == -3:
            url = (self._settings.toncenter_testnet_rpc_url or "").strip().rstrip("/")
        else:
            raise WalletLinkingError("SERVICE_UNAVAILABLE", 503, "Unsupported TON network.")
        if not url:
            raise WalletLinkingError("SERVICE_UNAVAILABLE", 503, "TON RPC URL is not configured.")
        return url

    def _fetch_nanotons_from_rpc(self, *, chain_id: int, public_address: str) -> int:
        rpc_url = self._rpc_url_for_chain(chain_id)
        timeout = min(float(self._settings.ton_rpc_timeout_seconds), MAX_RPC_TIMEOUT_SECONDS)

        try:
            if self._http_client is not None:
                adapter = TonConnectWalletAdapter(
                    rpc_base_url=rpc_url,
                    http_client=self._http_client,
                    timeout_seconds=timeout,
                )
                return adapter.get_public_balance_nanotons(public_address, timeout=timeout)
            with httpx.Client(timeout=timeout) as client:
                adapter = TonConnectWalletAdapter(
                    rpc_base_url=rpc_url,
                    http_client=client,
                    timeout_seconds=timeout,
                )
                return adapter.get_public_balance_nanotons(public_address, timeout=timeout)
        except ValueError as exc:
            logger.warning("TON RPC returned malformed balance result for chain_id=%s", chain_id)
            raise WalletLinkingError(
                "SERVICE_UNAVAILABLE",
                503,
                "TON RPC service returned a malformed balance.",
            ) from exc
        except Exception as exc:
            logger.warning("TON RPC request failed for chain_id=%s: %s", chain_id, type(exc).__name__)
            raise WalletLinkingError(
                "SERVICE_UNAVAILABLE",
                503,
                "TON RPC service is temporarily unavailable.",
            ) from exc

    def get_wallet_balance(
        self,
        db: Session,
        *,
        actor_user: User,
        wallet_id: int,
        ip_address: str | None = None,
    ) -> TonWalletBalanceDTO:
        """Verify ownership & active status, check 15s Redis cache, and query TON RPC."""
        _require_wallet_role(actor_user)

        wallet = db.scalar(select(LinkedTonWallet).where(LinkedTonWallet.id == wallet_id))
        if wallet is None:
            raise WalletLinkingError("WALLET_NOT_FOUND", 404, "Linked wallet not found.")

        is_admin = "ADMIN" in actor_user.role_codes
        if wallet.user_id != actor_user.id and not is_admin:
            TonWalletLinkingService._record_failure_audit_best_effort(
                db,
                actor_user_id=actor_user.id,
                action="UNAUTHORIZED_WALLET_ACCESS",
                target_type="linked_ton_wallet",
                target_id=str(wallet_id),
                ip_address=ip_address,
                reason_code="NOT_OWNER",
            )
            raise WalletLinkingError("WALLET_NOT_FOUND", 404, "Linked wallet not found.")

        if not wallet.is_active:
            raise WalletLinkingError("WALLET_UNLINKED", 409, "Linked wallet is inactive.")

        cache_key = self._cache_key(wallet.chain_id, wallet.public_address)
        redis_available = True

        # 1. Try Redis 15s cache
        try:
            with borrow_redis_client(self._redis) as r_client:
                cached_raw = r_client.get(cache_key)
        except RedisError:
            redis_available = False
            cached_raw = None
            logger.warning(
                "Redis unavailable during TON balance lookup; bypassing cache for wallet_id=%s chain_id=%s",
                wallet.id,
                wallet.chain_id,
            )

        if isinstance(cached_raw, str) and cached_raw:
            try:
                cached_obj = json.loads(cached_raw)
                if (
                    cached_obj.get("chain_id") == wallet.chain_id
                    and cached_obj.get("public_address") == wallet.public_address
                ):
                    nanotons = parse_non_negative_nanotons(cached_obj.get("balance_nanotons"))
                    fetched_at = datetime.fromisoformat(str(cached_obj["fetched_at"]))
                    return TonWalletBalanceDTO(
                        wallet_id=wallet.id,
                        public_address=wallet.public_address,
                        chain_id=wallet.chain_id,
                        balance_ton=(Decimal(nanotons) / NANOTON_PER_TON).quantize(TON_DECIMAL_QUANT),
                        balance_nanotons=str(nanotons),
                        fetched_at=fetched_at,
                        cached=True,
                        source=str(cached_obj.get("source", "toncenter")),
                    )
            except Exception:
                # Corrupt cache entry -> fall through to live RPC
                pass

        # 2. Query network-specific TON RPC
        nanotons = self._fetch_nanotons_from_rpc(
            chain_id=wallet.chain_id,
            public_address=wallet.public_address,
        )
        fetched_at = datetime.now(timezone.utc)
        balance_ton = (Decimal(nanotons) / NANOTON_PER_TON).quantize(TON_DECIMAL_QUANT)

        # 3. Cache ONLY when Redis was available
        if redis_available:
            ttl = max(1, int(self._settings.ton_balance_cache_ttl_seconds or BALANCE_CACHE_TTL_SECONDS))
            cache_payload = json.dumps(
                {
                    "chain_id": wallet.chain_id,
                    "public_address": wallet.public_address,
                    "balance_nanotons": str(nanotons),
                    "fetched_at": fetched_at.isoformat(),
                    "source": "toncenter",
                },
                separators=(",", ":"),
            )
            try:
                with borrow_redis_client(self._redis) as r_client:
                    r_client.set(cache_key, cache_payload, ex=ttl)
            except RedisError:
                logger.warning(
                    "Redis write failed after TON RPC read for wallet_id=%s chain_id=%s",
                    wallet.id,
                    wallet.chain_id,
                )

        return TonWalletBalanceDTO(
            wallet_id=wallet.id,
            public_address=wallet.public_address,
            chain_id=wallet.chain_id,
            balance_ton=balance_ton,
            balance_nanotons=str(nanotons),
            fetched_at=fetched_at,
            cached=False,
            source="toncenter",
        )
