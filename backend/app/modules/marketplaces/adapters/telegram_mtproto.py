"""Read-only Telegram Native MTProto transport powered by Telethon (Layer 233).

STRICT SAFETY BOUNDARY:
- Read-only ONLY: implements `payments.getStarGifts` and `payments.getResaleStarGifts`.
- Contains NO purchase, send, transfer, or account mutation methods.
- Never logs API hashes, session strings, phone numbers, or login codes.
- Fails closed with clear error states when credentials or sessions are missing/expired.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import logging
import time
from typing import Any

from app.core.config import Settings
from app.modules.marketplaces.adapters.telegram_session import (
    TelegramSessionError,
    load_encrypted_session_file,
)
from app.modules.marketplaces.contracts import IntegrationNotApprovedError

logger = logging.getLogger(__name__)


class MtprotoConnectionState(str, Enum):
    """Explicit MTProto connection lifecycle state."""

    DISCONNECTED = "DISCONNECTED"
    CONNECTING = "CONNECTING"
    CONNECTED = "CONNECTED"
    RECONNECTING = "RECONNECTING"
    AUTH_ERROR = "AUTH_ERROR"
    SESSION_EXPIRED = "SESSION_EXPIRED"
    RATE_LIMITED = "RATE_LIMITED"
    DISCONNECTED_ERROR = "DISCONNECTED_ERROR"


class TelegramCredentialError(IntegrationNotApprovedError):
    """Raised when required Telegram MTProto credentials are missing or invalid."""


class TelegramSessionExpiredError(RuntimeError):
    """Raised when the MTProto user session is expired, revoked, or unregistered."""


class TelegramRateLimitError(RuntimeError):
    """Raised when Telegram returns FloodWaitError."""

    def __init__(self, retry_after_seconds: int, message: str | None = None) -> None:
        self.retry_after_seconds = max(0, int(retry_after_seconds))
        super().__init__(
            message or f"Telegram FloodWaitError: retry after {self.retry_after_seconds}s"
        )


class TelegramConnectionError(RuntimeError):
    """Raised when MTProto connection fails after bounded reconnect attempts."""


@dataclass(frozen=True, slots=True)
class TelegramMtprotoConfig:
    """Validated MTProto runtime configuration (sensitive fields excluded from repr)."""

    api_id: int
    api_hash: str = field(repr=False)
    session_file: str = field(repr=False)
    session_encryption_key: str = field(repr=False)
    request_timeout_seconds: float = 20.0
    max_reconnect_attempts: int = 3
    resale_page_limit: int = 20

    @classmethod
    def from_settings(cls, settings: Settings) -> "TelegramMtprotoConfig":
        """Build validated config from application Settings without leaking secrets."""
        missing = check_telegram_preflight_missing(settings)
        if missing:
            raise TelegramCredentialError(
                "Telegram MTProto live configuration incomplete; missing: "
                + ", ".join(missing)
            )
        return cls(
            api_id=int(settings.telegram_api_id),  # type: ignore[arg-type]
            api_hash=str(settings.telegram_api_hash).strip(),
            session_file=str(settings.telegram_session_file).strip(),
            session_encryption_key=str(settings.telegram_session_encryption_key).strip(),
            request_timeout_seconds=float(settings.telegram_request_timeout_seconds),
            max_reconnect_attempts=int(settings.telegram_max_reconnect_attempts),
            resale_page_limit=int(settings.telegram_resale_page_limit),
        )


def check_telegram_preflight_missing(settings: Settings) -> list[str]:
    """Return list of missing config keys/requirements for live Telegram MTProto POC."""
    missing: list[str] = []
    if not settings.telegram_live_enabled:
        missing.append("TELEGRAM_LIVE_ENABLED=true")
    if not settings.telegram_api_id:
        missing.append("TELEGRAM_API_ID")
    if not settings.telegram_api_hash or not settings.telegram_api_hash.strip():
        missing.append("TELEGRAM_API_HASH")
    if not settings.telegram_session_file or not settings.telegram_session_file.strip():
        missing.append("TELEGRAM_SESSION_FILE")
    if (
        not settings.telegram_session_encryption_key
        or not settings.telegram_session_encryption_key.strip()
    ):
        missing.append("TELEGRAM_SESSION_ENCRYPTION_KEY")
    return missing


@dataclass(frozen=True, slots=True)
class MtprotoCallMetrics:
    """Measured telemetry for a single MTProto request."""

    method: str
    started_at: datetime
    finished_at: datetime
    latency_ms: float
    items_returned: int
    succeeded: bool
    connection_state: MtprotoConnectionState
    error_type: str | None = None
    error_message: str | None = None


def _import_telethon() -> dict[str, Any]:
    """Lazily import Telethon symbols so offline unit tests stay fast and isolated."""
    from telethon import TelegramClient
    from telethon.errors import (
        AuthKeyInvalidError,
        AuthKeyUnregisteredError,
        FloodWaitError,
        RPCError,
        SessionExpiredError,
        SessionRevokedError,
        UserDeactivatedBanError,
        UserDeactivatedError,
    )
    from telethon.sessions import StringSession
    from telethon.tl.functions.payments import (
        GetResaleStarGiftsRequest,
        GetStarGiftsRequest,
    )

    return {
        "TelegramClient": TelegramClient,
        "StringSession": StringSession,
        "GetStarGiftsRequest": GetStarGiftsRequest,
        "GetResaleStarGiftsRequest": GetResaleStarGiftsRequest,
        "FloodWaitError": FloodWaitError,
        "RPCError": RPCError,
        "AuthKeyInvalidError": AuthKeyInvalidError,
        "AuthKeyUnregisteredError": AuthKeyUnregisteredError,
        "SessionExpiredError": SessionExpiredError,
        "SessionRevokedError": SessionRevokedError,
        "UserDeactivatedError": UserDeactivatedError,
        "UserDeactivatedBanError": UserDeactivatedBanError,
    }


def _normalize_key(value: str) -> str:
    return "".join(ch for ch in value.strip().lower() if ch.isalnum())


class TelethonMtprotoTransport:
    """Read-only Telethon transport for `payments.getStarGifts` & `payments.getResaleStarGifts`.

    Supports dependency injection (`client_factory`, `session_loader`, `sleep_fn`) so
    auth errors, session expiration, FloodWait, and reconnect behavior can be tested
    deterministically offline without claiming live Telegram verification.
    """

    def __init__(
        self,
        config: TelegramMtprotoConfig,
        *,
        client_factory: Callable[[str, int, str], Any] | None = None,
        session_loader: Callable[[str, str], str] | None = None,
        sleep_fn: Callable[[float], Any] | None = None,
    ) -> None:
        self._config = config
        self._client_factory = client_factory
        self._session_loader = session_loader or load_encrypted_session_file
        self._sleep_fn = sleep_fn
        self._client: Any | None = None
        self._state: MtprotoConnectionState = MtprotoConnectionState.DISCONNECTED
        self._gift_id_cache: dict[str, int] = {}
        self.call_history: list[MtprotoCallMetrics] = []
        self.disconnect_count: int = 0

    @property
    def connection_state(self) -> MtprotoConnectionState:
        return self._state

    @property
    def gift_id_cache(self) -> dict[str, int]:
        return dict(self._gift_id_cache)

    def _build_client(self) -> Any:
        try:
            session_string = self._session_loader(
                self._config.session_file,
                self._config.session_encryption_key,
            )
        except TelegramSessionError:
            self._state = MtprotoConnectionState.AUTH_ERROR
            raise

        if self._client_factory is not None:
            return self._client_factory(
                session_string,
                self._config.api_id,
                self._config.api_hash,
            )
        tl = _import_telethon()
        return tl["TelegramClient"](
            tl["StringSession"](session_string),
            self._config.api_id,
            self._config.api_hash,
            timeout=self._config.request_timeout_seconds,
            connection_retries=1,
            auto_reconnect=False,
        )

    async def _sleep(self, seconds: float) -> None:
        if self._sleep_fn is not None:
            res = self._sleep_fn(seconds)
            if asyncio.iscoroutine(res):
                await res
        else:
            await asyncio.sleep(seconds)

    async def connect_async(self) -> None:
        """Connect to Telegram MTProto and verify the user session is authorized."""
        self._state = MtprotoConnectionState.CONNECTING
        tl = _import_telethon()
        auth_errors = (
            tl["AuthKeyInvalidError"],
            tl["AuthKeyUnregisteredError"],
            tl["SessionExpiredError"],
            tl["SessionRevokedError"],
            tl["UserDeactivatedError"],
            tl["UserDeactivatedBanError"],
        )

        if self._client is None:
            self._client = self._build_client()

        try:
            await asyncio.wait_for(
                self._client.connect(),
                timeout=self._config.request_timeout_seconds,
            )
            authorized = await asyncio.wait_for(
                self._client.is_user_authorized(),
                timeout=self._config.request_timeout_seconds,
            )
        except auth_errors as exc:
            self._state = MtprotoConnectionState.SESSION_EXPIRED
            logger.warning("Telegram MTProto session rejected: %s", type(exc).__name__)
            raise TelegramSessionExpiredError(
                f"Telegram session is no longer valid ({type(exc).__name__})."
            ) from exc
        except (ConnectionError, TimeoutError, OSError) as exc:
            self._state = MtprotoConnectionState.DISCONNECTED_ERROR
            raise TelegramConnectionError(
                f"Failed to connect to Telegram MTProto ({type(exc).__name__})."
            ) from exc

        if not authorized:
            self._state = MtprotoConnectionState.SESSION_EXPIRED
            raise TelegramSessionExpiredError(
                "Telegram MTProto session is not authorized. Run --login locally."
            )

        self._state = MtprotoConnectionState.CONNECTED
        logger.info("Telegram MTProto connected (read-only session authorized).")

    def is_connected(self) -> bool:
        """Return True only when an active MTProto client is connected in this process."""
        if self._client is None or self._state != MtprotoConnectionState.CONNECTED:
            return False
        checker = getattr(self._client, "is_connected", None)
        if callable(checker):
            try:
                return bool(checker())
            except Exception:
                return False
        return True

    async def get_me_safe_label_async(self) -> str:
        """Return a non-sensitive display label for the authorized test account."""
        if self._client is None or not self.is_connected():
            return "disconnected"
        get_me = getattr(self._client, "get_me", None)
        if not callable(get_me):
            return "authorized_test_account"
        try:
            me = await asyncio.wait_for(
                get_me(),
                timeout=self._config.request_timeout_seconds,
            )
        except Exception:
            return "authorized_test_account"
        if me is None:
            return "authorized_test_account"
        username = getattr(me, "username", None)
        if isinstance(username, str) and username.strip():
            return f"@{username.strip()}"
        uid = getattr(me, "id", None)
        if isinstance(uid, int):
            suffix = str(uid)[-4:]
            return f"tg_user_***{suffix}"
        return "authorized_test_account"

    async def disconnect_async(self) -> None:
        """Gracefully close the MTProto connection."""
        if self._client is not None:
            try:
                await self._client.disconnect()
            finally:
                self._state = MtprotoConnectionState.DISCONNECTED

    async def _invoke_with_resilience(self, method_name: str, request: Any) -> Any:
        tl = _import_telethon()
        auth_errors = (
            tl["AuthKeyInvalidError"],
            tl["AuthKeyUnregisteredError"],
            tl["SessionExpiredError"],
            tl["SessionRevokedError"],
            tl["UserDeactivatedError"],
            tl["UserDeactivatedBanError"],
        )
        flood_wait_error = tl["FloodWaitError"]

        started_at = datetime.now(timezone.utc)
        t0 = time.perf_counter()

        last_exc: Exception | None = None
        for attempt in range(1, self._config.max_reconnect_attempts + 1):
            if self._client is None or self._state != MtprotoConnectionState.CONNECTED:
                if attempt > 1:
                    self._state = MtprotoConnectionState.RECONNECTING
                await self.connect_async()

            try:
                result = await asyncio.wait_for(
                    self._client(request),
                    timeout=self._config.request_timeout_seconds,
                )
                finished_at = datetime.now(timezone.utc)
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                items_count = len(getattr(result, "gifts", []) or [])
                self.call_history.append(
                    MtprotoCallMetrics(
                        method=method_name,
                        started_at=started_at,
                        finished_at=finished_at,
                        latency_ms=latency_ms,
                        items_returned=items_count,
                        succeeded=True,
                        connection_state=self._state,
                    )
                )
                return result
            except auth_errors as exc:
                self._state = MtprotoConnectionState.SESSION_EXPIRED
                self._record_failure(method_name, started_at, t0, exc)
                raise TelegramSessionExpiredError(
                    f"Telegram session invalid during {method_name} ({type(exc).__name__})."
                ) from exc
            except flood_wait_error as exc:
                wait_seconds = int(getattr(exc, "seconds", 0))
                self._state = MtprotoConnectionState.RATE_LIMITED
                self._record_failure(method_name, started_at, t0, exc)
                raise TelegramRateLimitError(
                    wait_seconds,
                    f"Telegram FloodWait during {method_name}: retry after {wait_seconds}s",
                ) from exc
            except (ConnectionError, TimeoutError, OSError) as exc:
                last_exc = exc
                self.disconnect_count += 1
                self._state = MtprotoConnectionState.RECONNECTING
                logger.warning(
                    "Telegram MTProto disconnect on %s (attempt %d/%d): %s",
                    method_name,
                    attempt,
                    self._config.max_reconnect_attempts,
                    type(exc).__name__,
                )
                if attempt < self._config.max_reconnect_attempts:
                    backoff = min(2.0 ** (attempt - 1), 10.0)
                    await self._sleep(backoff)
                    continue
                self._state = MtprotoConnectionState.DISCONNECTED_ERROR
                self._record_failure(method_name, started_at, t0, exc)
                raise TelegramConnectionError(
                    f"Telegram MTProto failed on {method_name} after "
                    f"{self._config.max_reconnect_attempts} attempts ({type(exc).__name__})."
                ) from exc
            except Exception as exc:
                self._record_failure(method_name, started_at, t0, exc)
                raise

        assert last_exc is not None
        raise TelegramConnectionError(f"Telegram MTProto failed on {method_name}.") from last_exc

    def _record_failure(
        self,
        method_name: str,
        started_at: datetime,
        t0: float,
        exc: Exception,
    ) -> None:
        self.call_history.append(
            MtprotoCallMetrics(
                method=method_name,
                started_at=started_at,
                finished_at=datetime.now(timezone.utc),
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                items_returned=0,
                succeeded=False,
                connection_state=self._state,
                error_type=type(exc).__name__,
                error_message=type(exc).__name__,
            )
        )

    async def get_star_gifts_async(self, *, hash_value: int = 0) -> Any:
        """Invoke `payments.getStarGifts` to discover collectible gift_ids."""
        tl = _import_telethon()
        request = tl["GetStarGiftsRequest"](hash=int(hash_value))
        result = await self._invoke_with_resilience("payments.getStarGifts", request)
        gifts = getattr(result, "gifts", None) or []
        for gift in gifts:
            gift_id = getattr(gift, "id", None)
            title = getattr(gift, "title", None)
            if isinstance(gift_id, int) and title:
                self._gift_id_cache[_normalize_key(title)] = gift_id
        return result

    async def resolve_gift_id_async(self, collection: str) -> int:
        """Resolve a collection title or numeric gift_id string to Telegram's int gift_id."""
        raw = collection.strip()
        if raw.isdigit():
            return int(raw)
        key = _normalize_key(raw)
        if key in self._gift_id_cache:
            return self._gift_id_cache[key]
        await self.get_star_gifts_async(hash_value=0)
        if key in self._gift_id_cache:
            return self._gift_id_cache[key]
        raise ValueError(
            f"Collection {collection!r} not found in Telegram payments.getStarGifts catalog."
        )

    async def get_resale_star_gifts_async(
        self,
        *,
        collection: str | None = None,
        gift_id: int | None = None,
        offset: str = "",
        limit: int | None = None,
        sort_by_price: bool | None = None,
        sort_by_num: bool | None = None,
        stars_only: bool | None = None,
    ) -> Any:
        """Invoke official `payments.getResaleStarGifts` (read-only)."""
        if sort_by_price and sort_by_num:
            raise ValueError("sort_by_price and sort_by_num are mutually exclusive in Telegram API.")
        resolved_id = gift_id
        if resolved_id is None:
            if not collection:
                raise ValueError("Either collection or gift_id must be provided.")
            resolved_id = await self.resolve_gift_id_async(collection)

        tl = _import_telethon()
        effective_limit = int(limit if limit is not None else self._config.resale_page_limit)
        request = tl["GetResaleStarGiftsRequest"](
            gift_id=int(resolved_id),
            offset=offset,
            limit=max(1, min(effective_limit, 100)),
            sort_by_price=sort_by_price,
            sort_by_num=sort_by_num,
            stars_only=stars_only,
            attributes_hash=0 if offset == "" else None,
        )
        return await self._invoke_with_resilience("payments.getResaleStarGifts", request)

    def get_resale_star_gifts(
        self,
        collection: str,
        *,
        offset: str = "",
        limit: int | None = None,
    ) -> Any:
        """Synchronous bridge matching `TelegramNativeAdapter.fetch_listings()`."""
        return asyncio.run(
            self._run_once_async(collection=collection, offset=offset, limit=limit)
        )

    async def _run_once_async(
        self,
        *,
        collection: str,
        offset: str = "",
        limit: int | None = None,
    ) -> Any:
        try:
            await self.connect_async()
            return await self.get_resale_star_gifts_async(
                collection=collection,
                offset=offset,
                limit=limit,
            )
        finally:
            await self.disconnect_async()
