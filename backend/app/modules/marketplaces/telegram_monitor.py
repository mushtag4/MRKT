"""Continuous read-only Telegram Native MTProto monitoring engine (Phase 1.3).

Responsibilities:
- Manage single-worker lifecycle (start / stop / reconnect) with explicit lock protection.
- Perform real sequential pagination (`next_offset`) over `payments.getResaleStarGifts`.
- Deduplicate listings across pages in a poll cycle and persist each page atomically.
- Record cycle/page telemetry (`TelegramPollCycle`, `TelegramPollPage`, `IngestionRun`).
- Respect `FloodWaitError`, session expiration, and transient reconnect limits.
- Never execute purchases, transfers, or secret logging.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
import time
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings, get_settings
from app.core.database import SessionLocal
from app.core.redis import borrow_redis_client
from app.modules.auth.audit import AuditService
from app.modules.gifts.models import GiftCollection
from app.modules.listings.models import MarketListing
from app.modules.marketplaces.adapters.telegram_mtproto import (
    MtprotoConnectionState,
    TelegramConnectionError,
    TelegramCredentialError,
    TelegramMtprotoConfig,
    TelegramRateLimitError,
    TelegramSessionExpiredError,
    TelethonMtprotoTransport,
)
from app.modules.marketplaces.adapters.telegram_native import parse_tl_resale_result
from app.modules.marketplaces.adapters.telegram_session import TelegramSessionError
from app.modules.marketplaces.contracts import IntegrationStatus, ListingStatus
from app.modules.marketplaces.ingestion import (
    MarketDataIngestionService,
    SourceAccessBlockedError,
    sanitize_error_message,
)
from app.modules.marketplaces.models import (
    IngestionRun,
    MarketDataSource,
    SourceStatus,
    TelegramMonitorState,
    TelegramPollCycle,
    TelegramPollPage,
    utcnow,
)
from app.modules.marketplaces.policies import DataOriginState, classify_data_origin, ensure_utc
from app.modules.pricing.models import PriceObservation

logger = logging.getLogger(__name__)

SOURCE_CODE = "telegram_native"
REDIS_LOCK_KEY = "mrkt:tg_monitor:lock:telegram_native"
REDIS_LOCK_TTL_MS = 60_000
REDIS_LOCK_RENEW_INTERVAL_SECONDS = 20.0
DB_LOCK_STALE_SECONDS = 90.0

_LUA_RENEW_LOCK = """
if redis.call("GET", KEYS[1]) == ARGV[1] then
    return redis.call("PEXPIRE", KEYS[1], tonumber(ARGV[2]))
end
return 0
"""

_LUA_RELEASE_LOCK = """
if redis.call("GET", KEYS[1]) == ARGV[1] then
    return redis.call("DEL", KEYS[1])
end
return 0
"""


class MonitorConflictError(RuntimeError):
    """Raised when starting a second competing worker or source access is blocked."""


class MonitorConnectionError(RuntimeError):
    """Raised when Telegram MTProto connection or authentication fails."""

    def __init__(self, code: str, message: str, *, retry_after_seconds: int | None = None) -> None:
        self.code = code
        self.retry_after_seconds = retry_after_seconds
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class TelegramMonitorStatusDTO:
    """Live monitoring status snapshot combining worker, connection, and DB metrics."""

    source_code: str
    desired_state: str
    worker_status: str
    worker_running: bool
    connection_state: str
    is_connected: bool
    account_label: str | None
    collection_target: str
    poll_interval_seconds: float
    page_limit: int
    max_pages_per_poll: int
    freshness_ttl_seconds: int | None
    freshness_policy_status: str
    last_connected_at: datetime | None
    last_poll_started_at: datetime | None
    last_poll_finished_at: datetime | None
    last_poll_duration_ms: float | None
    last_response_latency_ms: float | None
    last_listing_observed_at: datetime | None
    last_pages_processed: int
    last_total_available_count: int | None
    last_error_code: str | None
    last_error_message: str | None
    retry_after_seconds: int | None
    total_polls_completed: int
    total_errors: int
    total_live_listings: int
    fresh_live_listings: int
    stale_live_listings: int
    total_observations: int
    latest_cycle_id: int | None
    latest_cycle_status: str | None
    latest_cycle_received: int
    latest_cycle_created: int
    latest_cycle_updated: int
    latest_cycle_duplicates_skipped: int


def _utc(dt: datetime | None) -> datetime | None:
    return ensure_utc(dt) if dt is not None else None


class _SinglePageAdapter:
    """Adapter bridge feeding one deduplicated page into MarketDataIngestionService."""

    market_name = SOURCE_CODE
    integration_status = IntegrationStatus.READY

    def __init__(self, listings: list[Any]) -> None:
        self._listings = listings

    def fetch_listings(self, _collection: str) -> list[Any]:
        return list(self._listings)

    def fetch_floor_prices(self, _collection: str) -> list[Any]:
        return []


class TelegramMonitoringManager:
    """Singleton coordinator for Telegram Native read-only live monitoring."""

    def __init__(
        self,
        *,
        session_factory: Callable[[], Session] = SessionLocal,
        settings_provider: Callable[[], Settings] = get_settings,
        transport_factory: Callable[[TelegramMtprotoConfig], TelethonMtprotoTransport] | None = None,
        use_redis_lock: bool = True,
        redis_client_factory: Callable[[], Any] | None = None,
        lock_ttl_ms: int = REDIS_LOCK_TTL_MS,
        lock_renew_interval_seconds: float = REDIS_LOCK_RENEW_INTERVAL_SECONDS,
        reconnect_lock_timeout_seconds: float = 30.0,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._session_factory = session_factory
        self._settings_provider = settings_provider
        self._transport_factory = transport_factory or (
            lambda cfg: TelethonMtprotoTransport(cfg)
        )
        self._use_redis_lock = use_redis_lock
        self._redis_client_factory = redis_client_factory
        self._lock_ttl_ms = max(100, int(lock_ttl_ms))
        self._lock_renew_interval_seconds = max(0.01, float(lock_renew_interval_seconds))
        self._reconnect_lock_timeout_seconds = max(0.1, float(reconnect_lock_timeout_seconds))
        self._clock_fn = clock_fn
        self._control_lock = asyncio.Lock()
        self._transport_cycle_lock = asyncio.Lock()
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._lock_renew_task: asyncio.Task[None] | None = None
        self._transport: TelethonMtprotoTransport | None = None
        self._worker_token: str | None = None
        self._lock_lost: bool = False
        self._reconnect_pending: bool = False
        self._last_lock_confirmed_monotonic: float | None = None
        self._ingestion = MarketDataIngestionService()

    def _borrow_redis(self):
        if self._redis_client_factory is not None:
            from contextlib import nullcontext

            return nullcontext(self._redis_client_factory())
        return borrow_redis_client()

    def _acquire_redis_lock(self, token: str) -> bool:
        if not self._use_redis_lock:
            return True
        try:
            with self._borrow_redis() as client:
                acquired = bool(
                    client.set(REDIS_LOCK_KEY, token, nx=True, px=self._lock_ttl_ms)
                )
                if acquired:
                    self._last_lock_confirmed_monotonic = self._clock_fn()
                return acquired
        except Exception as exc:
            logger.error(
                "Redis distributed lock unavailable during start (%s); failing closed.",
                type(exc).__name__,
            )
            raise MonitorConflictError(
                "Redis distributed lock is unavailable; refusing to start worker without safe lock ownership."
            ) from exc

    def _renew_redis_lock(self, token: str) -> bool:
        """Atomically renew Redis lock ONLY if owned by `token`.

        Returns False if lock ownership was lost or lease expired while Redis was unreachable.
        """
        if not self._use_redis_lock:
            return True
        try:
            with self._borrow_redis() as client:
                result = client.eval(_LUA_RENEW_LOCK, 1, REDIS_LOCK_KEY, token, str(self._lock_ttl_ms))
                owned = int(result or 0) == 1
                if owned:
                    self._last_lock_confirmed_monotonic = self._clock_fn()
                    return True
                logger.error("Lost Redis lock ownership for token=%s; stopping worker.", token[:8])
                return False
        except Exception as exc:
            now_mono = self._clock_fn()
            last_ok = self._last_lock_confirmed_monotonic
            ttl_sec = self._lock_ttl_ms / 1000.0
            if last_ok is not None and (now_mono - last_ok) < ttl_sec:
                logger.warning(
                    "Transient Redis error during lock renewal (%s); lease still within TTL.",
                    type(exc).__name__,
                )
                return True
            logger.error(
                "Redis unreachable beyond lock TTL (%s); treating lock ownership as lost.",
                type(exc).__name__,
            )
            return False

    def _release_redis_lock(self, token: str | None) -> bool:
        """Atomically release Redis lock ONLY if owned by `token`."""
        if not self._use_redis_lock or not token:
            return True
        try:
            with self._borrow_redis() as client:
                result = client.eval(_LUA_RELEASE_LOCK, 1, REDIS_LOCK_KEY, token)
                return int(result or 0) == 1
        except Exception as exc:
            logger.warning("Failed to release Redis lock (%s); will expire by TTL.", type(exc).__name__)
            return False

    def _claim_db_worker_lock(
        self,
        db: Session,
        *,
        settings: Settings,
        token: str,
        collection: str,
        poll_interval_seconds: float,
        page_limit: int,
        max_pages_per_poll: int,
        actor_user_id: int | None,
    ) -> TelegramMonitorState:
        """Atomically claim `active_worker_token` via conditional SQL UPDATE (CAS)."""
        self._ensure_monitor_state_row(db, settings)
        db.flush()
        now_utc = utcnow()
        stale_cutoff = now_utc - timedelta(seconds=DB_LOCK_STALE_SECONDS)
        stmt = (
            update(TelegramMonitorState)
            .where(
                TelegramMonitorState.source_code == SOURCE_CODE,
                (
                    TelegramMonitorState.active_worker_token.is_(None)
                    | TelegramMonitorState.worker_heartbeat_at.is_(None)
                    | (TelegramMonitorState.worker_heartbeat_at < stale_cutoff)
                ),
            )
            .values(
                desired_state="RUNNING",
                worker_status="STARTING",
                collection_target=collection,
                poll_interval_seconds=poll_interval_seconds,
                page_limit=page_limit,
                max_pages_per_poll=max_pages_per_poll,
                active_worker_token=token,
                worker_heartbeat_at=now_utc,
                updated_by_user_id=actor_user_id,
                updated_at=now_utc,
            )
        )
        res = db.execute(stmt.execution_options(synchronize_session="fetch"))
        if int(res.rowcount or 0) != 1:
            raise MonitorConflictError(
                "Another active Telegram monitoring worker holds the database worker lock."
            )
        state = db.scalar(
            select(TelegramMonitorState).where(TelegramMonitorState.source_code == SOURCE_CODE)
        )
        assert state is not None
        db.refresh(state)
        return state

    def _release_db_worker_lock(self, db: Session, token: str | None) -> None:
        if not token:
            return
        db.execute(
            update(TelegramMonitorState)
            .where(
                TelegramMonitorState.source_code == SOURCE_CODE,
                TelegramMonitorState.active_worker_token == token,
            )
            .values(active_worker_token=None, updated_at=utcnow())
            .execution_options(synchronize_session="fetch")
        )

    def _ensure_monitor_state_row(self, db: Session, settings: Settings) -> TelegramMonitorState:
        state = db.scalar(
            select(TelegramMonitorState).where(TelegramMonitorState.source_code == SOURCE_CODE)
        )
        if state is None:
            state = TelegramMonitorState(
                source_code=SOURCE_CODE,
                desired_state="STOPPED",
                worker_status="STOPPED",
                connection_state=MtprotoConnectionState.DISCONNECTED.value,
                collection_target="Plush Pepe",
                poll_interval_seconds=max(5.0, float(settings.telegram_poll_interval_seconds)),
                page_limit=int(settings.telegram_resale_page_limit),
                max_pages_per_poll=10,
            )
            db.add(state)
            db.flush()
        return state

    def _ensure_telegram_source(self, db: Session) -> MarketDataSource:
        source = db.scalar(select(MarketDataSource).where(MarketDataSource.code == SOURCE_CODE))
        if source is None:
            source = MarketDataSource(
                code=SOURCE_CODE,
                name="Telegram Native Resale",
                status=SourceStatus.ENABLED.value,
                is_read_only=True,
                is_enabled=True,
            )
            db.add(source)
            db.flush()
            return source
        if source.status != SourceStatus.ENABLED.value:
            raise SourceAccessBlockedError(
                f"Source '{SOURCE_CODE}' has status {source.status}; live monitoring requires ENABLED."
            )
        return source

    def _is_worker_alive(self) -> bool:
        return self._task is not None and not self._task.done()

    def _is_transport_connected(self) -> bool:
        return self._transport is not None and self._transport.is_connected()

    def _build_transport(self, settings: Settings) -> TelethonMtprotoTransport:
        cfg = TelegramMtprotoConfig.from_settings(settings)
        return self._transport_factory(cfg)

    async def _connect_fresh_transport(
        self, settings: Settings
    ) -> tuple[TelethonMtprotoTransport, str]:
        if self._transport is not None:
            with suppress(Exception):
                await self._transport.disconnect_async()
            self._transport = None

        transport = self._build_transport(settings)
        await transport.connect_async()
        label = await transport.get_me_safe_label_async()
        self._transport = transport
        return transport, label

    async def start(
        self,
        *,
        collection: str | None = None,
        poll_interval_seconds: float | None = None,
        page_limit: int | None = None,
        max_pages_per_poll: int | None = None,
        actor_user_id: int | None = None,
    ) -> TelegramMonitorStatusDTO:
        """Start the single live Telegram polling worker after confirming Telegram auth."""
        async with self._control_lock:
            if self._is_worker_alive():
                raise MonitorConflictError("Telegram monitoring worker is already running.")

            settings = self._settings_provider()
            eff_collection = (collection or "Plush Pepe").strip() or "Plush Pepe"
            eff_interval = float(
                poll_interval_seconds
                if poll_interval_seconds is not None
                else settings.telegram_poll_interval_seconds
            )
            eff_limit = int(
                page_limit if page_limit is not None else settings.telegram_resale_page_limit
            )
            eff_max_pages = int(max_pages_per_poll if max_pages_per_poll is not None else 10)

            if eff_interval < 5.0:
                raise ValueError("poll_interval_seconds must be >= 5.0 seconds.")
            if eff_limit < 1 or eff_limit > 100:
                raise ValueError("page_limit must be between 1 and 100.")
            if eff_max_pages < 1 or eff_max_pages > 50:
                raise ValueError("max_pages_per_poll must be between 1 and 50.")

            token = uuid4().hex
            if not self._acquire_redis_lock(token):
                raise MonitorConflictError(
                    "Another active Telegram monitoring worker already holds the distributed lock."
                )

            with self._session_factory() as db:
                try:
                    self._ensure_telegram_source(db)
                    self._claim_db_worker_lock(
                        db,
                        settings=settings,
                        token=token,
                        collection=eff_collection,
                        poll_interval_seconds=eff_interval,
                        page_limit=eff_limit,
                        max_pages_per_poll=eff_max_pages,
                        actor_user_id=actor_user_id,
                    )
                    db.commit()
                except (SourceAccessBlockedError, MonitorConflictError) as exc:
                    db.rollback()
                    self._release_redis_lock(token)
                    raise MonitorConflictError(str(exc)) from exc

            try:
                transport, account_label = await self._connect_fresh_transport(settings)
            except (
                TelegramCredentialError,
                TelegramSessionError,
                TelegramSessionExpiredError,
                TelegramConnectionError,
                Exception,
            ) as exc:
                self._release_redis_lock(token)
                err_code = type(exc).__name__
                err_msg = sanitize_error_message(str(exc))
                conn_state = (
                    transport_state
                    if (transport_state := getattr(self._transport, "connection_state", None))
                    else None
                )
                if isinstance(exc, TelegramSessionExpiredError):
                    mapped_conn = MtprotoConnectionState.SESSION_EXPIRED.value
                elif isinstance(exc, (TelegramSessionError, TelegramCredentialError)):
                    mapped_conn = MtprotoConnectionState.AUTH_ERROR.value
                elif isinstance(exc, TelegramConnectionError):
                    mapped_conn = MtprotoConnectionState.DISCONNECTED_ERROR.value
                else:
                    mapped_conn = conn_state.value if conn_state else MtprotoConnectionState.DISCONNECTED_ERROR.value

                with self._session_factory() as db:
                    state = self._ensure_monitor_state_row(db, settings)
                    state.desired_state = "STOPPED"
                    state.worker_status = "ERROR"
                    state.connection_state = mapped_conn
                    self._release_db_worker_lock(db, token)
                    state.last_error_code = err_code
                    state.last_error_message = err_msg
                    state.total_errors += 1
                    state.updated_by_user_id = actor_user_id
                    if actor_user_id is not None:
                        AuditService.log_event(
                            db,
                            actor_user_id=actor_user_id,
                            action="TELEGRAM_MONITOR_START_FAILED",
                            status="FAILURE",
                            target_type="market_data_source",
                            target_id=SOURCE_CODE,
                            details={"error_code": err_code, "collection": eff_collection},
                        )
                    db.commit()
                raise MonitorConnectionError(err_code, err_msg) from exc

            self._worker_token = token
            self._lock_lost = False
            self._stop_event.clear()
            started_event = asyncio.Event()
            if self._use_redis_lock:
                self._lock_renew_task = asyncio.create_task(
                    self._lock_renew_loop(token),
                    name="mrkt-telegram-monitor-lock-renew",
                )
            self._task = asyncio.create_task(
                self._worker_loop(
                    token=token,
                    collection=eff_collection,
                    poll_interval_seconds=eff_interval,
                    page_limit=eff_limit,
                    max_pages_per_poll=eff_max_pages,
                    started_event=started_event,
                ),
                name="mrkt-telegram-monitor-worker",
            )
            await asyncio.wait_for(started_event.wait(), timeout=5.0)

            with self._session_factory() as db:
                state = self._ensure_monitor_state_row(db, settings)
                state.worker_status = "RUNNING"
                state.connection_state = transport.connection_state.value
                state.account_label = account_label
                state.last_connected_at = utcnow()
                state.last_error_code = None
                state.last_error_message = None
                state.retry_after_seconds = None
                state.worker_heartbeat_at = utcnow()
                if actor_user_id is not None:
                    AuditService.log_event(
                        db,
                        actor_user_id=actor_user_id,
                        action="TELEGRAM_MONITOR_STARTED",
                        status="SUCCESS",
                        target_type="market_data_source",
                        target_id=SOURCE_CODE,
                        details={
                            "collection": eff_collection,
                            "poll_interval_seconds": eff_interval,
                            "page_limit": eff_limit,
                            "max_pages_per_poll": eff_max_pages,
                        },
                    )
                db.commit()
                return self.build_status(db)

    async def _stop_lock_renew_task(self) -> None:
        renew_task = self._lock_renew_task
        self._lock_renew_task = None
        if renew_task is not None:
            if not renew_task.done():
                renew_task.cancel()
            with suppress(asyncio.CancelledError):
                await renew_task

    async def _lock_renew_loop(self, token: str) -> None:
        """Periodically renew Redis distributed lock and DB heartbeat while worker runs."""
        while not self._stop_event.is_set():
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=self._lock_renew_interval_seconds,
                )
                break
            except asyncio.TimeoutError:
                pass

            if self._stop_event.is_set():
                break

            still_owned = self._renew_redis_lock(token)
            if not still_owned:
                self._lock_lost = True
                self._stop_event.set()
                settings = self._settings_provider()
                with self._session_factory() as db:
                    state = self._ensure_monitor_state_row(db, settings)
                    state.desired_state = "STOPPED"
                    state.worker_status = "ERROR"
                    state.last_error_code = "MonitorLockLostError"
                    state.last_error_message = (
                        "Distributed lock ownership lost or expired; worker stopped safely."
                    )
                    state.total_errors += 1
                    self._release_db_worker_lock(db, token)
                    db.commit()
                break

            with self._session_factory() as db:
                db.execute(
                    update(TelegramMonitorState)
                    .where(
                        TelegramMonitorState.source_code == SOURCE_CODE,
                        TelegramMonitorState.active_worker_token == token,
                    )
                    .values(worker_heartbeat_at=utcnow())
                )
                db.commit()

    async def stop(self, *, actor_user_id: int | None = None) -> TelegramMonitorStatusDTO:
        """Stop the running monitoring worker, await full shutdown, and close MTProto."""
        # Signal stop_event BEFORE acquiring _control_lock so any running poll cycle or
        # pending reconnect unblocks promptly without deadlock.
        self._stop_event.set()
        async with self._control_lock:
            settings = self._settings_provider()
            with self._session_factory() as db:
                state = self._ensure_monitor_state_row(db, settings)
                state.desired_state = "STOPPED"
                if self._is_worker_alive():
                    state.worker_status = "STOPPING"
                state.updated_by_user_id = actor_user_id
                db.commit()

            task = self._task
            if task is not None:
                if not task.done():
                    try:
                        await asyncio.wait_for(task, timeout=15.0)
                    except asyncio.TimeoutError:
                        task.cancel()
                        with suppress(asyncio.CancelledError):
                            await task
                self._task = None

            await self._stop_lock_renew_task()

            if self._transport is not None:
                with suppress(Exception):
                    await self._transport.disconnect_async()
                self._transport = None

            token_to_release = self._worker_token
            self._release_redis_lock(token_to_release)
            self._worker_token = None

            with self._session_factory() as db:
                state = self._ensure_monitor_state_row(db, settings)
                state.desired_state = "STOPPED"
                state.worker_status = "STOPPED"
                state.connection_state = MtprotoConnectionState.DISCONNECTED.value
                self._release_db_worker_lock(db, token_to_release)
                state.worker_heartbeat_at = utcnow()
                state.updated_by_user_id = actor_user_id
                if actor_user_id is not None:
                    AuditService.log_event(
                        db,
                        actor_user_id=actor_user_id,
                        action="TELEGRAM_MONITOR_STOPPED",
                        status="SUCCESS",
                        target_type="market_data_source",
                        target_id=SOURCE_CODE,
                    )
                db.commit()
                return self.build_status(db)

    async def reconnect(self, *, actor_user_id: int | None = None) -> TelegramMonitorStatusDTO:
        """Force a fresh MTProto connection safely coordinated with any active poll cycle."""
        async with self._control_lock:
            settings = self._settings_provider()
            self._reconnect_pending = True
            acquired_cycle_lock = False
            try:
                await asyncio.wait_for(
                    self._transport_cycle_lock.acquire(),
                    timeout=self._reconnect_lock_timeout_seconds,
                )
                acquired_cycle_lock = True
                if self._stop_event.is_set() and self._is_worker_alive():
                    raise MonitorConnectionError(
                        "MonitorStoppingError",
                        "Monitoring worker is stopping; reconnect aborted cleanly.",
                    )
                transport, account_label = await self._connect_fresh_transport(settings)
            except (
                asyncio.TimeoutError,
                TelegramCredentialError,
                TelegramSessionError,
                TelegramSessionExpiredError,
                TelegramConnectionError,
                MonitorConnectionError,
                Exception,
            ) as exc:
                if isinstance(exc, MonitorConnectionError):
                    err_code = exc.code
                    err_msg = str(exc)
                elif isinstance(exc, asyncio.TimeoutError):
                    err_code = "ReconnectTimeoutError"
                    err_msg = "Timed out waiting for active poll cycle to finish before reconnect."
                else:
                    err_code = type(exc).__name__
                    err_msg = sanitize_error_message(str(exc))
                if isinstance(exc, TelegramSessionExpiredError):
                    mapped_conn = MtprotoConnectionState.SESSION_EXPIRED.value
                elif isinstance(exc, (TelegramSessionError, TelegramCredentialError)):
                    mapped_conn = MtprotoConnectionState.AUTH_ERROR.value
                else:
                    mapped_conn = MtprotoConnectionState.DISCONNECTED_ERROR.value

                with self._session_factory() as db:
                    state = self._ensure_monitor_state_row(db, settings)
                    state.connection_state = mapped_conn
                    if self._is_worker_alive():
                        state.worker_status = "ERROR"
                    state.last_error_code = err_code
                    state.last_error_message = err_msg
                    state.total_errors += 1
                    state.updated_by_user_id = actor_user_id
                    if actor_user_id is not None:
                        AuditService.log_event(
                            db,
                            actor_user_id=actor_user_id,
                            action="TELEGRAM_MONITOR_RECONNECT_FAILED",
                            status="FAILURE",
                            target_type="market_data_source",
                            target_id=SOURCE_CODE,
                            details={"error_code": err_code},
                        )
                    db.commit()
                raise MonitorConnectionError(err_code, err_msg) from exc
            finally:
                self._reconnect_pending = False
                if acquired_cycle_lock and self._transport_cycle_lock.locked():
                    self._transport_cycle_lock.release()

            with self._session_factory() as db:
                state = self._ensure_monitor_state_row(db, settings)
                state.connection_state = transport.connection_state.value
                state.account_label = account_label
                state.last_connected_at = utcnow()
                state.last_error_code = None
                state.last_error_message = None
                state.retry_after_seconds = None
                if self._is_worker_alive():
                    state.worker_status = "RUNNING"
                else:
                    state.worker_status = "STOPPED"
                state.updated_by_user_id = actor_user_id
                if actor_user_id is not None:
                    AuditService.log_event(
                        db,
                        actor_user_id=actor_user_id,
                        action="TELEGRAM_MONITOR_RECONNECTED",
                        status="SUCCESS",
                        target_type="market_data_source",
                        target_id=SOURCE_CODE,
                        details={"worker_running": self._is_worker_alive()},
                    )
                db.commit()
                return self.build_status(db)

    async def shutdown(self) -> None:
        """Cleanly stop worker and close Telegram client during FastAPI shutdown."""
        if (
            not self._is_worker_alive()
            and self._lock_renew_task is None
            and self._transport is None
            and self._worker_token is None
            and not self._control_lock.locked()
        ):
            return
        await self.stop(actor_user_id=None)

    async def _worker_loop(
        self,
        *,
        token: str,
        collection: str,
        poll_interval_seconds: float,
        page_limit: int,
        max_pages_per_poll: int,
        started_event: asyncio.Event,
    ) -> None:
        started_event.set()
        try:
            while not self._stop_event.is_set() and not self._lock_lost:
                wait_seconds = poll_interval_seconds
                fatal_stop = False

                try:
                    outcome = await self.run_single_poll_cycle(
                        collection=collection,
                        page_limit=page_limit,
                        max_pages_per_poll=max_pages_per_poll,
                        worker_token=token,
                    )
                    if outcome.get("retry_after_seconds"):
                        wait_seconds = max(poll_interval_seconds, float(outcome["retry_after_seconds"]))
                    if outcome.get("fatal_auth_error") or outcome.get("lock_lost"):
                        fatal_stop = True
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.exception("Unexpected error inside Telegram monitor loop: %s", type(exc).__name__)

                if fatal_stop or self._stop_event.is_set() or self._lock_lost:
                    break

                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=wait_seconds)
                except asyncio.TimeoutError:
                    continue
        finally:
            renew_task = self._lock_renew_task
            if renew_task is not None and not renew_task.done():
                renew_task.cancel()
            if self._lock_lost and self._worker_token == token:
                self._release_redis_lock(token)
                with self._session_factory() as db:
                    self._release_db_worker_lock(db, token)
                    db.commit()
                self._worker_token = None

    async def run_single_poll_cycle(
        self,
        *,
        collection: str,
        page_limit: int = 20,
        max_pages_per_poll: int = 10,
        worker_token: str | None = None,
    ) -> dict[str, Any]:
        """Execute one full multi-page poll cycle under `_transport_cycle_lock`."""
        if self._lock_lost or (worker_token and self._worker_token and worker_token != self._worker_token):
            return {"status": "STOPPED", "lock_lost": True, "fatal_auth_error": False, "retry_after_seconds": None}

        # Do not start a new cycle while reconnect is actively swapping transport.
        while self._reconnect_pending and not self._stop_event.is_set():
            await asyncio.sleep(0.01)
        if self._stop_event.is_set() or self._lock_lost:
            return {"status": "STOPPED", "lock_lost": self._lock_lost, "fatal_auth_error": False, "retry_after_seconds": None}

        async with self._transport_cycle_lock:
            return await self._run_poll_cycle_locked(
                collection=collection,
                page_limit=page_limit,
                max_pages_per_poll=max_pages_per_poll,
                worker_token=worker_token,
            )

    async def _run_poll_cycle_locked(
        self,
        *,
        collection: str,
        page_limit: int,
        max_pages_per_poll: int,
        worker_token: str | None,
    ) -> dict[str, Any]:
        settings = self._settings_provider()
        cycle_started = utcnow()
        t_cycle_start = time.perf_counter()

        with self._session_factory() as db:
            self._ensure_telegram_source(db)
            state = self._ensure_monitor_state_row(db, settings)
            state.last_poll_started_at = cycle_started
            state.worker_heartbeat_at = cycle_started
            if worker_token:
                state.active_worker_token = worker_token
            cycle = TelegramPollCycle(
                source_code=SOURCE_CODE,
                collection_target=collection,
                status="RUNNING",
                connection_state=(
                    self._transport.connection_state.value
                    if self._transport is not None
                    else MtprotoConnectionState.CONNECTING.value
                ),
                started_at=cycle_started,
            )
            db.add(cycle)
            db.commit()
            db.refresh(cycle)
            cycle_id = cycle.id

        if self._transport is None or not self._transport.is_connected():
            try:
                await self._connect_fresh_transport(settings)
            except Exception as exc:
                err_code = type(exc).__name__
                err_msg = sanitize_error_message(str(exc))
                fatal = isinstance(
                    exc, (TelegramSessionExpiredError, TelegramSessionError, TelegramCredentialError)
                )
                self._finalize_cycle_failure(
                    cycle_id=cycle_id,
                    settings=settings,
                    t_cycle_start=t_cycle_start,
                    status="FAILED",
                    error_code=err_code,
                    error_message=err_msg,
                    connection_state=(
                        MtprotoConnectionState.SESSION_EXPIRED.value
                        if isinstance(exc, TelegramSessionExpiredError)
                        else MtprotoConnectionState.AUTH_ERROR.value
                        if fatal
                        else MtprotoConnectionState.DISCONNECTED_ERROR.value
                    ),
                    fatal_auth_error=fatal,
                )
                return {"status": "FAILED", "fatal_auth_error": fatal, "retry_after_seconds": None}

        assert self._transport is not None
        seen_listing_ids: set[str] = set()
        offset = ""
        pages_processed = 0
        total_available_count: int | None = None
        exhausted = False
        truncated_by_safety_cap = False
        latencies: list[float] = []
        tot_received = 0
        tot_accepted = 0
        tot_rejected = 0
        tot_created = 0
        tot_updated = 0
        tot_dups = 0
        tot_obs = 0
        latest_observed_at: datetime | None = None
        cycle_status = "SUCCEEDED"
        error_code: str | None = None
        error_message: str | None = None
        retry_after_seconds: int | None = None
        fatal_auth_error = False

        for page_index in range(1, max_pages_per_poll + 1):
            if self._stop_event.is_set() or self._lock_lost:
                cycle_status = "STOPPED" if pages_processed == 0 else "PARTIAL"
                break

            t_page = time.perf_counter()
            try:
                tl_result = await self._transport.get_resale_star_gifts_async(
                    collection=collection,
                    offset=offset,
                    limit=page_limit,
                )
                page_latency = round((time.perf_counter() - t_page) * 1000.0, 2)
                latencies.append(page_latency)

                batch = parse_tl_resale_result(tl_result, market_name=SOURCE_CODE)
                if batch.total_count is not None:
                    total_available_count = int(batch.total_count)

                unique_listings = []
                page_dups = 0
                for dto in batch.listings:
                    if dto.listing_id in seen_listing_ids:
                        page_dups += 1
                        continue
                    seen_listing_ids.add(dto.listing_id)
                    unique_listings.append(dto)
                    if latest_observed_at is None or dto.observed_at > latest_observed_at:
                        latest_observed_at = dto.observed_at

                with self._session_factory() as db:
                    run_id: int | None = None
                    p_accepted = 0
                    p_rejected = 0
                    p_created = 0
                    p_updated = 0
                    p_obs = 0
                    run_err: str | None = None
                    page_status = "SUCCEEDED"

                    if unique_listings or len(batch.raw_records) == 0:
                        run = self._ingestion.ingest_from_adapter(
                            db=db,
                            source_code=SOURCE_CODE,
                            adapter=_SinglePageAdapter(unique_listings),
                            collection=collection,
                            allow_mock=False,
                            commit=True,
                        )
                        run_id = run.id
                        p_accepted = run.records_accepted
                        p_rejected = run.records_rejected
                        p_created = run.records_created
                        p_updated = run.records_updated
                        p_obs = run.observations_recorded
                        run_err = run.error_message
                        if run.status in {"FAILED", "PARTIAL"}:
                            page_status = run.status
                        elif run.id is not None and (run.records_created > 0 or run.records_updated > 0):
                            try:
                                from app.modules.rules.engine import RuleEngineService

                                with db.begin_nested():
                                    RuleEngineService().evaluate_ingestion_run_matches(
                                        db,
                                        ingestion_run_id=run.id,
                                        ttl_map=self._settings.source_freshness_ttl_seconds,
                                        app_env=self._settings.app_env,
                                        clock_skew_tolerance_seconds=self._settings.clock_skew_tolerance_seconds,
                                        commit=False,
                                    )
                            except Exception:
                                logging.getLogger(__name__).exception(
                                    "Auto-matching failed for ingestion_run_id=%s", run.id
                                )

                    p_received = len(batch.raw_records)
                    page_row = TelegramPollPage(
                        cycle_id=cycle_id,
                        ingestion_run_id=run_id,
                        page_index=page_index,
                        offset_used=offset[:255],
                        next_offset_present=bool(batch.next_offset),
                        status=page_status,
                        records_received=p_received,
                        records_accepted=p_accepted,
                        records_rejected=p_rejected,
                        records_created=p_created,
                        records_updated=p_updated,
                        duplicates_skipped=page_dups,
                        observations_recorded=p_obs,
                        latency_ms=page_latency,
                        error_message=run_err,
                    )
                    db.add(page_row)
                    db.commit()

                pages_processed += 1
                tot_received += p_received
                tot_accepted += p_accepted
                tot_rejected += p_rejected
                tot_created += p_created
                tot_updated += p_updated
                tot_dups += page_dups
                tot_obs += p_obs

                raw_gifts = getattr(tl_result, "gifts", None) or []
                if not batch.next_offset or len(raw_gifts) == 0:
                    exhausted = True
                    break
                if page_index >= max_pages_per_poll:
                    truncated_by_safety_cap = True
                    break
                offset = batch.next_offset

            except TelegramRateLimitError as exc:
                page_latency = round((time.perf_counter() - t_page) * 1000.0, 2)
                retry_after_seconds = max(1, exc.retry_after_seconds)
                error_code = "FloodWaitError"
                error_message = sanitize_error_message(str(exc))
                cycle_status = "RATE_LIMITED"
                self._record_failed_page(
                    cycle_id=cycle_id,
                    page_index=page_index,
                    offset_used=offset,
                    status="RATE_LIMITED",
                    latency_ms=page_latency,
                    error_message=error_message,
                )
                break
            except (TelegramSessionExpiredError, TelegramSessionError, TelegramCredentialError) as exc:
                page_latency = round((time.perf_counter() - t_page) * 1000.0, 2)
                error_code = type(exc).__name__
                error_message = sanitize_error_message(str(exc))
                cycle_status = "FAILED" if pages_processed == 0 else "PARTIAL"
                fatal_auth_error = True
                self._record_failed_page(
                    cycle_id=cycle_id,
                    page_index=page_index,
                    offset_used=offset,
                    status="FAILED",
                    latency_ms=page_latency,
                    error_message=error_message,
                )
                break
            except (TelegramConnectionError, Exception) as exc:
                page_latency = round((time.perf_counter() - t_page) * 1000.0, 2)
                error_code = type(exc).__name__
                error_message = sanitize_error_message(str(exc))
                cycle_status = "PARTIAL" if pages_processed > 0 else "FAILED"
                self._record_failed_page(
                    cycle_id=cycle_id,
                    page_index=page_index,
                    offset_used=offset,
                    status="FAILED",
                    latency_ms=page_latency,
                    error_message=error_message,
                )
                break

        finished_at = utcnow()
        duration_ms = round((time.perf_counter() - t_cycle_start) * 1000.0, 2)
        avg_latency_ms = round(sum(latencies) / len(latencies), 2) if latencies else None
        conn_state_val = (
            self._transport.connection_state.value
            if self._transport is not None
            else MtprotoConnectionState.DISCONNECTED.value
        )

        with self._session_factory() as db:
            cycle = db.scalar(select(TelegramPollCycle).where(TelegramPollCycle.id == cycle_id))
            if cycle is not None:
                cycle.status = cycle_status
                cycle.connection_state = conn_state_val
                cycle.finished_at = finished_at
                cycle.duration_ms = duration_ms
                cycle.avg_latency_ms = avg_latency_ms
                cycle.pages_processed = pages_processed
                cycle.total_available_count = total_available_count
                cycle.exhausted = exhausted
                cycle.truncated_by_safety_cap = truncated_by_safety_cap
                cycle.records_received = tot_received
                cycle.records_accepted = tot_accepted
                cycle.records_rejected = tot_rejected
                cycle.records_created = tot_created
                cycle.records_updated = tot_updated
                cycle.duplicates_skipped = tot_dups
                cycle.observations_recorded = tot_obs
                cycle.error_code = error_code
                cycle.error_message = error_message

            state = self._ensure_monitor_state_row(db, settings)
            state.connection_state = conn_state_val
            state.last_poll_finished_at = finished_at
            state.last_poll_duration_ms = duration_ms
            state.last_response_latency_ms = avg_latency_ms
            if latest_observed_at is not None:
                state.last_listing_observed_at = latest_observed_at
            state.last_pages_processed = pages_processed
            state.last_total_available_count = total_available_count
            state.worker_heartbeat_at = finished_at

            if self._lock_lost:
                state.desired_state = "STOPPED"
                state.worker_status = "ERROR"
                if not state.last_error_code:
                    state.last_error_code = "MonitorLockLostError"
                    state.last_error_message = (
                        "Distributed lock ownership lost or expired; worker stopped safely."
                    )
                if worker_token:
                    self._release_db_worker_lock(db, worker_token)
            elif cycle_status == "RATE_LIMITED":
                state.worker_status = "RATE_LIMITED"
                state.last_error_code = error_code
                state.last_error_message = error_message
                state.retry_after_seconds = retry_after_seconds
                state.total_errors += 1
            elif fatal_auth_error:
                state.worker_status = "ERROR"
                state.desired_state = "STOPPED"
                state.active_worker_token = None
                state.last_error_code = error_code
                state.last_error_message = error_message
                state.retry_after_seconds = None
                state.total_errors += 1
            elif cycle_status in {"FAILED", "PARTIAL"}:
                if self._is_worker_alive():
                    state.worker_status = "RUNNING"
                state.last_error_code = error_code
                state.last_error_message = error_message
                state.retry_after_seconds = None
                state.total_errors += 1
            else:
                if self._is_worker_alive():
                    state.worker_status = "RUNNING"
                state.last_error_code = None
                state.last_error_message = None
                state.retry_after_seconds = None
                state.total_polls_completed += 1
            db.commit()

        return {
            "cycle_id": cycle_id,
            "status": cycle_status,
            "pages_processed": pages_processed,
            "records_received": tot_received,
            "records_created": tot_created,
            "records_updated": tot_updated,
            "duplicates_skipped": tot_dups,
            "retry_after_seconds": retry_after_seconds,
            "fatal_auth_error": fatal_auth_error,
            "lock_lost": self._lock_lost,
        }

    def _record_failed_page(
        self,
        *,
        cycle_id: int,
        page_index: int,
        offset_used: str,
        status: str,
        latency_ms: float,
        error_message: str,
    ) -> None:
        with self._session_factory() as db:
            db.add(
                TelegramPollPage(
                    cycle_id=cycle_id,
                    ingestion_run_id=None,
                    page_index=page_index,
                    offset_used=offset_used[:255],
                    next_offset_present=False,
                    status=status,
                    latency_ms=latency_ms,
                    error_message=error_message,
                )
            )
            db.commit()

    def _finalize_cycle_failure(
        self,
        *,
        cycle_id: int,
        settings: Settings,
        t_cycle_start: float,
        status: str,
        error_code: str,
        error_message: str,
        connection_state: str,
        fatal_auth_error: bool,
    ) -> None:
        finished_at = utcnow()
        duration_ms = round((time.perf_counter() - t_cycle_start) * 1000.0, 2)
        with self._session_factory() as db:
            cycle = db.scalar(select(TelegramPollCycle).where(TelegramPollCycle.id == cycle_id))
            if cycle is not None:
                cycle.status = status
                cycle.connection_state = connection_state
                cycle.finished_at = finished_at
                cycle.duration_ms = duration_ms
                cycle.error_code = error_code
                cycle.error_message = error_message

            state = self._ensure_monitor_state_row(db, settings)
            state.connection_state = connection_state
            state.last_poll_finished_at = finished_at
            state.last_poll_duration_ms = duration_ms
            state.last_error_code = error_code
            state.last_error_message = error_message
            state.total_errors += 1
            if fatal_auth_error:
                state.worker_status = "ERROR"
                state.desired_state = "STOPPED"
                state.active_worker_token = None
            db.commit()

    def build_status(self, db: Session) -> TelegramMonitorStatusDTO:
        """Build authoritative live status combining in-memory worker/transport and DB telemetry."""
        settings = self._settings_provider()
        state = self._ensure_monitor_state_row(db, settings)
        db.commit()

        worker_running = self._is_worker_alive()
        transport_connected = self._is_transport_connected()

        effective_worker_status = state.worker_status
        if not worker_running and state.worker_status in {"RUNNING", "STARTING", "STOPPING", "RATE_LIMITED"}:
            effective_worker_status = "STOPPED"

        if transport_connected and self._transport is not None:
            effective_conn_state = self._transport.connection_state.value
        elif state.connection_state in {
            MtprotoConnectionState.SESSION_EXPIRED.value,
            MtprotoConnectionState.AUTH_ERROR.value,
            MtprotoConnectionState.RATE_LIMITED.value,
            MtprotoConnectionState.DISCONNECTED_ERROR.value,
        }:
            effective_conn_state = state.connection_state
        else:
            effective_conn_state = MtprotoConnectionState.DISCONNECTED.value

        ttl_map = settings.source_freshness_ttl_seconds
        ttl_val = ttl_map.get(SOURCE_CODE)
        has_ttl = ttl_val is not None and ttl_val > 0

        now_utc = utcnow()
        source_row = db.scalar(select(MarketDataSource).where(MarketDataSource.code == SOURCE_CODE))
        live_rows: list[MarketListing] = []
        total_obs = 0
        if source_row is not None:
            live_rows = list(
                db.scalars(
                    select(MarketListing).where(
                        MarketListing.source_id == source_row.id,
                        MarketListing.is_test_mock.is_(False),
                        MarketListing.status == ListingStatus.ACTIVE.value,
                    )
                ).all()
            )
            total_obs = int(
                db.scalar(
                    select(func.count(PriceObservation.id)).where(
                        PriceObservation.source_id == source_row.id,
                        PriceObservation.is_test_mock.is_(False),
                    )
                )
                or 0
            )

        fresh_count = 0
        stale_count = 0
        max_listing_obs = _utc(state.last_listing_observed_at)
        for row in live_rows:
            row_obs = ensure_utc(row.observed_at)
            if max_listing_obs is None or row_obs > max_listing_obs:
                max_listing_obs = row_obs
            origin = classify_data_origin(
                is_test_mock=row.is_test_mock,
                observed_at=row.observed_at,
                source_code=SOURCE_CODE,
                ttl_map=ttl_map,
                now=now_utc,
                clock_skew_tolerance_seconds=settings.clock_skew_tolerance_seconds,
            )
            if origin == DataOriginState.LIVE:
                fresh_count += 1
            else:
                stale_count += 1

        latest_cycle = db.scalar(
            select(TelegramPollCycle)
            .where(TelegramPollCycle.source_code == SOURCE_CODE)
            .order_by(TelegramPollCycle.started_at.desc(), TelegramPollCycle.id.desc())
            .limit(1)
        )

        return TelegramMonitorStatusDTO(
            source_code=SOURCE_CODE,
            desired_state=state.desired_state if worker_running else "STOPPED",
            worker_status=effective_worker_status,
            worker_running=worker_running,
            connection_state=effective_conn_state,
            is_connected=transport_connected,
            account_label=state.account_label,
            collection_target=state.collection_target,
            poll_interval_seconds=state.poll_interval_seconds,
            page_limit=state.page_limit,
            max_pages_per_poll=state.max_pages_per_poll,
            freshness_ttl_seconds=ttl_val if has_ttl else None,
            freshness_policy_status="CONFIGURED" if has_ttl else "UNKNOWN_FRESHNESS_POLICY",
            last_connected_at=_utc(state.last_connected_at),
            last_poll_started_at=_utc(state.last_poll_started_at),
            last_poll_finished_at=_utc(state.last_poll_finished_at),
            last_poll_duration_ms=state.last_poll_duration_ms,
            last_response_latency_ms=state.last_response_latency_ms,
            last_listing_observed_at=max_listing_obs,
            last_pages_processed=state.last_pages_processed,
            last_total_available_count=state.last_total_available_count,
            last_error_code=state.last_error_code,
            last_error_message=state.last_error_message,
            retry_after_seconds=state.retry_after_seconds,
            total_polls_completed=state.total_polls_completed,
            total_errors=state.total_errors,
            total_live_listings=len(live_rows),
            fresh_live_listings=fresh_count,
            stale_live_listings=stale_count,
            total_observations=total_obs,
            latest_cycle_id=latest_cycle.id if latest_cycle else None,
            latest_cycle_status=latest_cycle.status if latest_cycle else None,
            latest_cycle_received=latest_cycle.records_received if latest_cycle else 0,
            latest_cycle_created=latest_cycle.records_created if latest_cycle else 0,
            latest_cycle_updated=latest_cycle.records_updated if latest_cycle else 0,
            latest_cycle_duplicates_skipped=latest_cycle.duplicates_skipped if latest_cycle else 0,
        )

    async def get_available_collections(self, db: Session) -> list[str]:
        """Return known collectible gift collection titles (cached from Telegram + DB)."""
        names: set[str] = {"Plush Pepe"}
        db_names = list(db.scalars(select(GiftCollection.name)).all())
        for name in db_names:
            if isinstance(name, str) and name.strip():
                names.add(name.strip())

        transport = self._transport
        if transport is not None:
            try:
                if transport.is_connected():
                    catalog = await transport.get_star_gifts_async(hash_value=0)
                    for gift in getattr(catalog, "gifts", None) or []:
                        title = getattr(gift, "title", None)
                        if isinstance(title, str) and title.strip():
                            names.add(title.strip())
            except Exception:
                pass
        return sorted(names)


_MANAGER_SINGLETON: TelegramMonitoringManager | None = None


def get_telegram_monitoring_manager() -> TelegramMonitoringManager:
    """Return the process-wide TelegramMonitoringManager singleton."""
    global _MANAGER_SINGLETON
    if _MANAGER_SINGLETON is None:
        _MANAGER_SINGLETON = TelegramMonitoringManager()
    return _MANAGER_SINGLETON
