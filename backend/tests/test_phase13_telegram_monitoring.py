"""Comprehensive Unit, Integration, RBAC, and Isolated PostgreSQL tests for Phase 1.3.

Tests run strictly against isolated PostgreSQL (`mrkt_mig_test_p12`) inside a
rolled-back outer transaction so prior real data (`PlushPepe-1885`) and `mrkt`
main DB are never modified.
"""

from __future__ import annotations

import asyncio
from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
from telethon.errors import FloodWaitError, SessionExpiredError
from telethon.tl.types import (
    DocumentEmpty,
    StarGift,
    StarGiftAttributeBackdrop,
    StarGiftAttributeModel,
    StarGiftAttributePattern,
    StarGiftAttributeRarity,
    StarGiftUnique,
    StarsAmount,
    StarsTonAmount,
)
from telethon.tl.types.payments import ResaleStarGifts, StarGifts

from app.core.config import Settings
from app.core.database import get_db
from app.main import app
from app.modules.auth.security import create_access_token, hash_password
from app.modules.listings.models import MarketListing
from app.modules.marketplaces.adapters.telegram_mtproto import (
    MtprotoConnectionState,
    TelegramMtprotoConfig,
    TelethonMtprotoTransport,
)
from app.modules.marketplaces.adapters.telegram_session import generate_encryption_key
from app.modules.marketplaces.contracts import GiftIdentity, MarketListingDTO
from app.modules.marketplaces.models import (
    MarketDataSource,
    SourceStatus,
    TelegramMonitorState,
    TelegramPollCycle,
)
from app.modules.marketplaces.telegram_monitor import (
    REDIS_LOCK_KEY,
    _LUA_RELEASE_LOCK,
    _LUA_RENEW_LOCK,
    MonitorConflictError,
    MonitorConnectionError,
    TelegramMonitoringManager,
    get_telegram_monitoring_manager,
)
from app.modules.users.bootstrap import ensure_default_roles
from app.modules.users.models import User, UserRole

ISOLATED_PG_URL = "postgresql+psycopg://mrkt_user:change_me_local_dev@localhost:5432/mrkt_mig_test_p12"


class _NonClosingSessionProxy:
    """Delegate Session methods while converting commit->flush and ignoring close during rollback tests."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def commit(self) -> None:
        self._session.flush()

    def close(self) -> None:
        pass

    def __enter__(self) -> "_NonClosingSessionProxy":
        return self

    def __exit__(self, *_args: object) -> None:
        pass

    def __getattr__(self, name: str):
        return getattr(self._session, name)


def _make_unique_gift(
    *,
    gift_instance_id: int,
    title: str,
    slug: str,
    num: int,
    price_ton: int,
) -> StarGiftUnique:
    rarity = StarGiftAttributeRarity(permille=10)
    return StarGiftUnique(
        id=gift_instance_id,
        gift_id=5936013938331222567,
        title=title,
        slug=slug,
        num=num,
        attributes=[
            StarGiftAttributeModel(name="Poison Dart", document=DocumentEmpty(id=1), rarity=rarity),
            StarGiftAttributeBackdrop(
                name="Rosewood",
                backdrop_id=1,
                center_color=0x112233,
                edge_color=0x000011,
                pattern_color=0x445566,
                text_color=0xFFFFFF,
                rarity=rarity,
            ),
            StarGiftAttributePattern(name="Coconut", document=DocumentEmpty(id=2), rarity=rarity),
        ],
        availability_issued=100,
        availability_total=500,
        resale_ton_only=True,
        burned=False,
        resell_amount=[StarsTonAmount(amount=price_ton * 1_000_000_000)],
    )


def _make_catalog(title: str = "Plush Pepe") -> StarGifts:
    return StarGifts(
        hash=1,
        gifts=[
            StarGift(
                id=5936013938331222567,
                sticker=DocumentEmpty(id=1),
                stars=100,
                convert_stars=50,
                title=title,
            )
        ],
        chats=[],
        users=[],
    )


class _FakeTelethonClient:
    def __init__(self, responses: list, *, username: str = "mrkt_test_bot") -> None:
        self._responses = list(responses)
        self._username = username
        self.connected = False

    async def connect(self) -> None:
        self.connected = True

    async def disconnect(self) -> None:
        self.connected = False

    def is_connected(self) -> bool:
        return self.connected

    async def is_user_authorized(self) -> bool:
        return True

    async def get_me(self):
        return SimpleNamespace(id=12345678, username=self._username)

    async def __call__(self, _request):
        if not self._responses:
            return ResaleStarGifts(count=0, gifts=[], chats=[], users=[], next_offset=None)
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def isolated_pg() -> Generator[Session, None, None]:
    pg_engine = create_engine(ISOLATED_PG_URL, pool_pre_ping=True, future=True)
    try:
        with pg_engine.connect() as probe:
            assert probe.execute(text("SELECT current_database()")).scalar() == "mrkt_mig_test_p12"
    except Exception as exc:
        pg_engine.dispose()
        pytest.skip(f"Isolated PostgreSQL not reachable: {type(exc).__name__}")

    conn = pg_engine.connect()
    tx = conn.begin()
    session = Session(bind=conn)
    try:
        yield session
    finally:
        session.close()
        if tx.is_active:
            tx.rollback()
        conn.close()
        pg_engine.dispose()


def _test_settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env="development",
        jwt_secret_key="p13_" + "k" * 44,
        telegram_live_enabled=True,
        telegram_api_id=123456,
        telegram_api_hash="0" * 32,
        telegram_session_file="dummy.enc",
        telegram_session_encryption_key=generate_encryption_key(),
        telegram_poll_interval_seconds=15.0,
        telegram_resale_page_limit=2,
        source_freshness_ttl_seconds={"telegram_native": 120},
        clock_skew_tolerance_seconds=0,
    )


def _build_manager(
    db: Session,
    settings: Settings,
    clients: list[_FakeTelethonClient],
) -> TelegramMonitoringManager:
    queue = list(clients)

    def _transport_factory(cfg: TelegramMtprotoConfig) -> TelethonMtprotoTransport:
        client = queue.pop(0) if queue else _FakeTelethonClient([])
        return TelethonMtprotoTransport(
            cfg,
            client_factory=lambda *_: client,
            session_loader=lambda *_: "fake-session-string",
            sleep_fn=lambda _: None,
        )

    return TelegramMonitoringManager(
        session_factory=lambda: _NonClosingSessionProxy(db),  # type: ignore[arg-type,return-value]
        settings_provider=lambda: settings,
        transport_factory=_transport_factory,
        use_redis_lock=False,
    )


def test_pagination_deduplication_and_idempotency(isolated_pg: Session) -> None:
    """Sequential next_offset pagination persists each page, prevents cross-page duplicates, and stays idempotent."""
    suffix = uuid4().hex[:8]
    col_title = f"Plush Pepe Pag {suffix}"
    page1 = ResaleStarGifts(
        count=3,
        gifts=[
            _make_unique_gift(gift_instance_id=101, title=col_title, slug=f"PP-{suffix}-1", num=1, price_ton=10),
            _make_unique_gift(gift_instance_id=102, title=col_title, slug=f"PP-{suffix}-2", num=2, price_ton=12),
        ],
        chats=[],
        users=[],
        next_offset="cursor_2",
    )
    # Page 2 repeats PP-...-2 (cross-page shift duplicate) and adds PP-...-3
    page2 = ResaleStarGifts(
        count=3,
        gifts=[
            _make_unique_gift(gift_instance_id=102, title=col_title, slug=f"PP-{suffix}-2", num=2, price_ton=12),
            _make_unique_gift(gift_instance_id=103, title=col_title, slug=f"PP-{suffix}-3", num=3, price_ton=15),
        ],
        chats=[],
        users=[],
        next_offset=None,
    )
    client = _FakeTelethonClient([_make_catalog(col_title), page1, page2, page1, page2])
    mgr = _build_manager(isolated_pg, _test_settings(), [client])

    async def run() -> None:
        res1 = await mgr.run_single_poll_cycle(collection=col_title, page_limit=2, max_pages_per_poll=5)
        assert res1["status"] == "SUCCEEDED"
        assert res1["pages_processed"] == 2
        assert res1["records_created"] == 3
        assert res1["duplicates_skipped"] == 1

        # Re-run identical poll -> idempotent (0 new listings created)
        res2 = await mgr.run_single_poll_cycle(collection=col_title, page_limit=2, max_pages_per_poll=5)
        assert res2["status"] == "SUCCEEDED"
        assert res2["records_created"] == 0
        assert res2["duplicates_skipped"] == 1

    asyncio.run(run())

    cycles = list(
        isolated_pg.scalars(
            select(TelegramPollCycle)
            .where(TelegramPollCycle.collection_target == col_title)
            .order_by(TelegramPollCycle.id.asc())
        ).all()
    )
    assert len(cycles) == 2
    assert cycles[0].exhausted is True
    assert cycles[0].truncated_by_safety_cap is False
    assert len(cycles[0].pages) == 2
    assert cycles[0].pages[0].next_offset_present is True
    assert cycles[0].pages[1].next_offset_present is False


def test_partial_page_failure_preserves_prior_pages_and_flood_wait(isolated_pg: Session) -> None:
    """If Page 2 fails or hits FloodWait, Page 1 remains persisted and cycle reflects PARTIAL / RATE_LIMITED."""
    suffix = uuid4().hex[:8]
    col_title = f"Plush Pepe Fail {suffix}"
    page1 = ResaleStarGifts(
        count=2,
        gifts=[
            _make_unique_gift(gift_instance_id=201, title=col_title, slug=f"PPF-{suffix}-1", num=11, price_ton=25),
        ],
        chats=[],
        users=[],
        next_offset="cursor_fail",
    )
    fw = FloodWaitError(request=MagicMock(), capture=45)
    client = _FakeTelethonClient([_make_catalog(col_title), page1, fw])
    mgr = _build_manager(isolated_pg, _test_settings(), [client])

    outcome = asyncio.run(mgr.run_single_poll_cycle(collection=col_title, page_limit=1, max_pages_per_poll=5))
    assert outcome["status"] == "RATE_LIMITED"
    assert outcome["pages_processed"] == 1
    assert outcome["records_created"] == 1
    assert outcome["retry_after_seconds"] == 45

    saved = isolated_pg.scalar(
        select(MarketListing).where(MarketListing.external_listing_id == f"PPF-{suffix}-1")
    )
    assert saved is not None
    assert saved.is_test_mock is False

    state = isolated_pg.scalar(select(TelegramMonitorState))
    assert state is not None
    assert state.worker_status == "RATE_LIMITED"
    assert state.retry_after_seconds == 45


def test_worker_lifecycle_single_lock_reconnect_and_session_expiry(isolated_pg: Session) -> None:
    """Start confirms RUNNING+CONNECTED, duplicate Start raises 409 conflict, Stop confirms DISCONNECTED, Reconnect refreshes auth."""
    suffix = uuid4().hex[:8]
    col_title = f"Plush Pepe Life {suffix}"
    empty_resale = ResaleStarGifts(count=0, gifts=[], chats=[], users=[], next_offset=None)
    c1 = _FakeTelethonClient([_make_catalog(col_title), empty_resale], username="poc_tester")
    c2 = _FakeTelethonClient([], username="poc_tester_reconnected")
    c3 = _FakeTelethonClient([], username="poc_tester_bad")

    async def expired_auth() -> bool:
        raise SessionExpiredError(request=MagicMock())

    c3.is_user_authorized = expired_auth  # type: ignore[method-assign]
    mgr = _build_manager(isolated_pg, _test_settings(), [c1, c2, c3])

    async def run() -> None:
        # Truthful status before start -> DISCONNECTED even though config exists
        initial = mgr.build_status(isolated_pg)
        assert initial.is_connected is False
        assert initial.connection_state == MtprotoConnectionState.DISCONNECTED.value
        assert initial.worker_running is False

        started = await mgr.start(collection=col_title, poll_interval_seconds=15.0, page_limit=5, max_pages_per_poll=2)
        assert started.worker_running is True
        assert started.worker_status == "RUNNING"
        assert started.is_connected is True
        assert started.connection_state == "CONNECTED"
        assert started.account_label == "@poc_tester"

        # Duplicate Start must not spawn a second worker
        with pytest.raises(MonitorConflictError):
            await mgr.start(collection=col_title)

        await asyncio.sleep(0.05)
        stopped = await mgr.stop()
        assert stopped.worker_running is False
        assert stopped.worker_status == "STOPPED"
        assert stopped.is_connected is False
        assert stopped.connection_state == "DISCONNECTED"

        reconnected = await mgr.reconnect()
        assert reconnected.is_connected is True
        assert reconnected.connection_state == "CONNECTED"
        assert reconnected.account_label == "@poc_tester_reconnected"

        # Expired session on reconnect fails closed with SESSION_EXPIRED
        with pytest.raises(MonitorConnectionError) as exc_info:
            await mgr.reconnect()
        assert exc_info.value.code == "TelegramSessionExpiredError"
        after_err = mgr.build_status(isolated_pg)
        assert after_err.connection_state == "SESSION_EXPIRED"
        assert after_err.is_connected is False

    asyncio.run(run())


def test_api_endpoints_rbac_listings_activity_and_mock_isolation(
    isolated_pg: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """End-to-end FastAPI + DB integration covering RBAC, controls, live listings filtering, and price history."""
    settings = _test_settings()
    for mod in (
        "app.api.v1.telegram_monitoring.get_settings",
        "app.api.v1.auth.get_settings",
        "app.modules.auth.dependencies.get_settings",
    ):
        monkeypatch.setattr(mod, lambda s=settings: s)

    suffix = uuid4().hex[:8]
    col_title = f"Plush Pepe API {suffix}"
    client_tg = _FakeTelethonClient(
        [
            _make_catalog(col_title),
            ResaleStarGifts(
                count=1,
                gifts=[
                    _make_unique_gift(
                        gift_instance_id=301,
                        title=col_title,
                        slug=f"PP-API-{suffix}",
                        num=888,
                        price_ton=33,
                    )
                ],
                chats=[],
                users=[],
                next_offset=None,
            ),
        ],
        username="api_tester",
    )
    mgr = _build_manager(isolated_pg, settings, [client_tg])

    # Run 1 live cycle before API reads so real listing + activity exist
    asyncio.run(mgr.run_single_poll_cycle(collection=col_title, page_limit=5, max_pages_per_poll=2))

    # Also add a MOCK listing in another source to ensure /monitoring/telegram/listings NEVER returns MOCK
    mock_src = MarketDataSource(
        code=f"mock_leak_p13_{suffix}",
        name="Mock Leak Guard",
        status=SourceStatus.MOCK_ONLY.value,
        is_read_only=True,
        is_enabled=False,
    )
    isolated_pg.add(mock_src)
    isolated_pg.flush()
    from app.modules.listings.repository import upsert_listing_detailed

    upsert_listing_detailed(
        isolated_pg,
        mock_src,
        MarketListingDTO(
            market=mock_src.code,
            listing_id=f"MOCK-P13-{suffix}",
            gift=GiftIdentity(col_title, "Poison Dart", "Rosewood", "Coconut", 999),
            price=Decimal("1.00"),
            currency="TON",
            observed_at=datetime.now(timezone.utc),
            is_test_mock=True,
        ),
    )

    roles = ensure_default_roles(isolated_pg)

    def _mk_user(role_code: str) -> dict[str, str]:
        u = User(
            email=f"p13_{role_code.lower()}_{suffix}@example.com",
            username=f"p13_{role_code.lower()}_{suffix}",
            password_hash=hash_password("StrongPass123!"),
            is_active=True,
            is_superuser=(role_code == "ADMIN"),
        )
        isolated_pg.add(u)
        isolated_pg.flush()
        isolated_pg.add(UserRole(user_id=u.id, role_id=roles[role_code].id))
        isolated_pg.flush()
        tok = create_access_token(subject_user_id=u.id, roles=[role_code], settings=settings)
        return {"Authorization": f"Bearer {tok}"}

    admin_hdr = _mk_user("ADMIN")
    viewer_hdr = _mk_user("VIEWER")
    analyst_hdr = _mk_user("ANALYST")

    def _override_db():
        yield _NonClosingSessionProxy(isolated_pg)

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_telegram_monitoring_manager] = lambda: mgr
    monkeypatch.setattr("app.main.get_telegram_monitoring_manager", lambda: mgr)
    try:
        with TestClient(app) as client:
            # Unauthenticated -> 401
            assert client.get("/api/v1/monitoring/telegram/status").status_code == 401

            # VIEWER can read status & listings, forbidden from activity & controls
            assert client.get("/api/v1/monitoring/telegram/status", headers=viewer_hdr).status_code == 200
            assert client.get("/api/v1/monitoring/telegram/activity", headers=viewer_hdr).status_code == 403
            assert (
                client.post(
                    "/api/v1/monitoring/telegram/start",
                    json={"collection": col_title},
                    headers=viewer_hdr,
                ).status_code
                == 403
            )
            assert (
                client.post(
                    "/api/v1/monitoring/telegram/start",
                    json={"collection": col_title},
                    headers=analyst_hdr,
                ).status_code
                == 403
            )

            # Live listings strictly exclude MOCK and filter by search
            ls_res = client.get(
                "/api/v1/monitoring/telegram/listings",
                params={"search": f"PP-API-{suffix}"},
                headers=admin_hdr,
            )
            assert ls_res.status_code == 200
            ls_body = ls_res.json()
            assert ls_body["total"] == 1
            item = ls_body["items"][0]
            assert item["external_listing_id"] == f"PP-API-{suffix}"
            assert item["is_test_mock"] is False
            assert item["origin_status"] == "LIVE"
            assert item["price"] == "33.000000000"

            # Listing detail & PriceHistory
            det_res = client.get(
                f"/api/v1/monitoring/telegram/listings/{item['id']}",
                headers=admin_hdr,
            )
            assert det_res.status_code == 200
            assert det_res.json()["observation_count"] == 1

            # Activity log includes cycle + pages
            act_res = client.get("/api/v1/monitoring/telegram/activity", headers=analyst_hdr)
            assert act_res.status_code == 200
            assert any(c["collection_target"] == col_title and len(c["pages"]) == 1 for c in act_res.json()["items"])

            # Start -> 409 on duplicate -> Stop
            s_res = client.post(
                "/api/v1/monitoring/telegram/start",
                json={"collection": col_title, "poll_interval_seconds": 15, "page_limit": 5, "max_pages_per_poll": 2},
                headers=admin_hdr,
            )
            assert s_res.status_code == 200
            assert s_res.json()["worker_running"] is True
            assert (
                client.post(
                    "/api/v1/monitoring/telegram/start",
                    json={"collection": col_title},
                    headers=admin_hdr,
                ).status_code
                == 409
            )
            stop_res = client.post("/api/v1/monitoring/telegram/stop", headers=admin_hdr)
            assert stop_res.status_code == 200
            assert stop_res.json()["worker_running"] is False
            assert stop_res.json()["connection_state"] == "DISCONNECTED"
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_telegram_monitoring_manager, None)


class _VirtualClock:
    def __init__(self, initial: float = 1000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> float:
        self.now += seconds
        return self.now


class _FakeRedisLockClient:
    """In-memory Redis simulator supporting atomic NX+PX acquire and Lua renew/release scripts."""

    def __init__(self, clock: _VirtualClock) -> None:
        self._clock = clock
        self._store: dict[str, tuple[str, float]] = {}
        self.renew_calls: list[tuple[str, int, bool]] = []
        self.release_calls: list[tuple[str, bool]] = []
        self.fail_with: Exception | None = None

    def _purge_if_expired(self, key: str) -> None:
        entry = self._store.get(key)
        if entry is not None and self._clock() >= entry[1]:
            self._store.pop(key, None)

    def get(self, key: str) -> str | None:
        if self.fail_with is not None:
            raise self.fail_with
        self._purge_if_expired(key)
        entry = self._store.get(key)
        return entry[0] if entry is not None else None

    def set(self, key: str, value: str, *, nx: bool = False, px: int | None = None) -> bool:
        if self.fail_with is not None:
            raise self.fail_with
        self._purge_if_expired(key)
        if nx and key in self._store:
            return False
        ttl_sec = (px or 60_000) / 1000.0
        self._store[key] = (value, self._clock() + ttl_sec)
        return True

    def eval(self, script: str, numkeys: int, key: str, *args: object) -> int:
        if self.fail_with is not None:
            raise self.fail_with
        assert numkeys == 1
        self._purge_if_expired(key)
        entry = self._store.get(key)
        token = str(args[0])
        if "PEXPIRE" in script:
            ttl_ms = int(args[1])
            if entry is not None and entry[0] == token:
                self._store[key] = (token, self._clock() + (ttl_ms / 1000.0))
                self.renew_calls.append((token, ttl_ms, True))
                return 1
            self.renew_calls.append((token, ttl_ms, False))
            return 0
        if "DEL" in script:
            if entry is not None and entry[0] == token:
                self._store.pop(key, None)
                self.release_calls.append((token, True))
                return 1
            self.release_calls.append((token, False))
            return 0
        raise ValueError("Unsupported Lua script in test double")

    def close(self) -> None:
        pass


class _ControllableTelethonClient(_FakeTelethonClient):
    """Fake Telethon client with async hooks to deterministically pause connect or requests."""

    def __init__(
        self,
        responses: list,
        *,
        username: str = "mrkt_ctrl_bot",
        on_request_entered: asyncio.Event | None = None,
        release_request: asyncio.Event | None = None,
        on_connect_entered: asyncio.Event | None = None,
        release_connect: asyncio.Event | None = None,
    ) -> None:
        super().__init__(responses, username=username)
        self._on_request_entered = on_request_entered
        self._release_request = release_request
        self._on_connect_entered = on_connect_entered
        self._release_connect = release_connect
        self.connect_count = 0
        self.disconnect_count = 0
        self.request_count = 0

    async def connect(self) -> None:
        self.connect_count += 1
        if self._on_connect_entered is not None:
            self._on_connect_entered.set()
        if self._release_connect is not None:
            await self._release_connect.wait()
        await super().connect()

    async def disconnect(self) -> None:
        self.disconnect_count += 1
        await super().disconnect()

    async def __call__(self, request):
        self.request_count += 1
        if isinstance(request, object) and type(request).__name__ == "GetResaleStarGiftsRequest":
            if self._on_request_entered is not None:
                self._on_request_entered.set()
            if self._release_request is not None:
                await self._release_request.wait()
        return await super().__call__(request)


def _build_locked_manager(
    db: Session,
    settings: Settings,
    clients: list[_FakeTelethonClient],
    *,
    redis_client: _FakeRedisLockClient | None = None,
    use_redis_lock: bool = True,
    lock_ttl_ms: int = 60_000,
    lock_renew_interval_seconds: float = 0.02,
    reconnect_lock_timeout_seconds: float = 5.0,
    clock_fn: _VirtualClock | None = None,
) -> TelegramMonitoringManager:
    queue = list(clients)

    def _transport_factory(cfg: TelegramMtprotoConfig) -> TelethonMtprotoTransport:
        client = queue.pop(0) if queue else _FakeTelethonClient([])
        return TelethonMtprotoTransport(
            cfg,
            client_factory=lambda *_: client,
            session_loader=lambda *_: "fake-session-string",
            sleep_fn=lambda _: None,
        )

    kwargs: dict = {
        "session_factory": lambda: _NonClosingSessionProxy(db),
        "settings_provider": lambda: settings,
        "transport_factory": _transport_factory,
        "use_redis_lock": use_redis_lock,
        "lock_ttl_ms": lock_ttl_ms,
        "lock_renew_interval_seconds": lock_renew_interval_seconds,
        "reconnect_lock_timeout_seconds": reconnect_lock_timeout_seconds,
    }
    if redis_client is not None:
        kwargs["redis_client_factory"] = lambda: redis_client
    if clock_fn is not None:
        kwargs["clock_fn"] = clock_fn
    return TelegramMonitoringManager(**kwargs)


# ---------------------------------------------------------------------------
# MEDIUM-01 Tests: Atomic Redis Distributed Lock, Long Waits, DB CAS & Cleanup
# ---------------------------------------------------------------------------


def test_medium01_lock_renews_across_long_wait_over_60s_and_releases_cleanly(isolated_pg: Session) -> None:
    """Lock stays renewed across >60s virtual wait (and FloodWait > TTL) and stops cleanly without leaked tasks."""
    suffix = uuid4().hex[:8]
    col_title = f"Plush Pepe Lock60 {suffix}"
    clock = _VirtualClock(1000.0)
    redis = _FakeRedisLockClient(clock)

    # First cycle hits FloodWait(120) (> 60s TTL); background renewal keeps lock valid across >60s virtual time.
    fw = FloodWaitError(request=MagicMock(), capture=120)
    client = _ControllableTelethonClient([_make_catalog(col_title), fw])
    mgr = _build_locked_manager(
        isolated_pg,
        _test_settings(),
        [client],
        redis_client=redis,
        lock_ttl_ms=60_000,
        lock_renew_interval_seconds=0.015,
        clock_fn=clock,
    )

    async def run() -> None:
        status = await mgr.start(collection=col_title, poll_interval_seconds=75.0, page_limit=2, max_pages_per_poll=1)
        assert status.worker_running is True
        tok = mgr._worker_token
        assert tok is not None
        assert redis.get(REDIS_LOCK_KEY) == tok

        # Advance virtual clock 25s -> 50s -> 75s (> 60s TTL) while real renewals run in background
        for step in (25.0, 25.0, 25.0):
            clock.advance(step)
            await asyncio.sleep(0.04)
            # Ownership remains valid past 60s because PEXPIRE pushed expiration ahead of clock.now!
            assert redis.get(REDIS_LOCK_KEY) == tok
            assert mgr._lock_lost is False
            assert mgr._is_worker_alive() is True

        assert len([c for c in redis.renew_calls if c[2] is True]) >= 3

        # Natural stop must wake FloodWait immediately, cancel renew task, and delete Redis/DB lock
        stopped = await asyncio.wait_for(mgr.stop(), timeout=2.0)
        assert stopped.worker_running is False
        assert mgr._lock_renew_task is None
        assert redis.get(REDIS_LOCK_KEY) is None

        state = isolated_pg.scalar(select(TelegramMonitorState))
        assert state is not None
        assert state.active_worker_token is None

    asyncio.run(run())


def test_medium01_atomic_lua_guards_prevent_cross_worker_renew_or_release(isolated_pg: Session) -> None:
    """Lua renew/release refuse to extend or delete a lock owned by a different worker token."""
    clock = _VirtualClock(2000.0)
    redis = _FakeRedisLockClient(clock)
    mgr = _build_locked_manager(isolated_pg, _test_settings(), [], redis_client=redis, clock_fn=clock)

    assert redis.set(REDIS_LOCK_KEY, "worker_B_token", nx=True, px=60_000) is True
    assert mgr._renew_redis_lock("worker_A_token") is False
    assert mgr._release_redis_lock("worker_A_token") is False
    assert redis.get(REDIS_LOCK_KEY) == "worker_B_token"


def test_medium01_redis_outage_fails_closed_and_db_cas_blocks_competing_worker(isolated_pg: Session) -> None:
    """Redis outage fails closed on start, and DB CAS prevents a second worker from overwriting active_worker_token."""
    clock = _VirtualClock(3000.0)
    redis = _FakeRedisLockClient(clock)
    redis.fail_with = ConnectionError("Redis down")
    mgr = _build_locked_manager(
        isolated_pg,
        _test_settings(),
        [_FakeTelethonClient([])],
        redis_client=redis,
        use_redis_lock=True,
        clock_fn=clock,
    )

    async def run_outage() -> None:
        with pytest.raises(MonitorConflictError, match="Redis distributed lock is unavailable"):
            await mgr.start(collection="Plush Pepe")
        assert mgr._is_worker_alive() is False

    asyncio.run(run_outage())

    # Direct DB CAS protection test
    settings = _test_settings()
    state = mgr._claim_db_worker_lock(
        isolated_pg,
        settings=settings,
        token="cas_owner_1",
        collection="Plush Pepe",
        poll_interval_seconds=15.0,
        page_limit=5,
        max_pages_per_poll=2,
        actor_user_id=None,
    )
    assert state.active_worker_token == "cas_owner_1"

    with pytest.raises(MonitorConflictError, match="database worker lock"):
        mgr._claim_db_worker_lock(
            isolated_pg,
            settings=settings,
            token="cas_competing_2",
            collection="Plush Pepe",
            poll_interval_seconds=15.0,
            page_limit=5,
            max_pages_per_poll=2,
            actor_user_id=None,
        )

    # Release requires matching token
    mgr._release_db_worker_lock(isolated_pg, "wrong_token")
    isolated_pg.flush()
    assert mgr._ensure_monitor_state_row(isolated_pg, settings).active_worker_token == "cas_owner_1"

    mgr._release_db_worker_lock(isolated_pg, "cas_owner_1")
    isolated_pg.flush()
    assert mgr._ensure_monitor_state_row(isolated_pg, settings).active_worker_token is None


def test_medium01_worker_stops_immediately_when_lock_ownership_lost(isolated_pg: Session) -> None:
    """If Redis lock is stolen/expired mid-run, worker stops polling, records MonitorLockLostError, and exits."""
    suffix = uuid4().hex[:8]
    col_title = f"Plush Pepe Lost {suffix}"
    clock = _VirtualClock(4000.0)
    redis = _FakeRedisLockClient(clock)
    empty_resale = ResaleStarGifts(count=0, gifts=[], chats=[], users=[], next_offset=None)
    client = _ControllableTelethonClient([_make_catalog(col_title), empty_resale, empty_resale, empty_resale])
    mgr = _build_locked_manager(
        isolated_pg,
        _test_settings(),
        [client],
        redis_client=redis,
        lock_ttl_ms=60_000,
        lock_renew_interval_seconds=0.015,
        clock_fn=clock,
    )

    async def run() -> None:
        await mgr.start(collection=col_title, poll_interval_seconds=10.0, page_limit=2, max_pages_per_poll=1)
        await asyncio.sleep(0.03)
        calls_before_loss = client.request_count

        # Simulate lock stolen by another node
        redis._store[REDIS_LOCK_KEY] = ("foreign_node_token", clock() + 60.0)
        await asyncio.sleep(0.06)

        assert mgr._lock_lost is True
        assert mgr._is_worker_alive() is False
        assert client.request_count == calls_before_loss
        assert redis.get(REDIS_LOCK_KEY) == "foreign_node_token"

        state = isolated_pg.scalar(select(TelegramMonitorState))
        assert state is not None
        assert state.worker_status == "ERROR"
        assert state.last_error_code == "MonitorLockLostError"
        assert state.active_worker_token is None

        await mgr.shutdown()

    asyncio.run(run())


def test_medium01_real_redis_lua_scripts_atomic_behavior() -> None:
    """Verify actual Redis Lua scripts (_LUA_RENEW_LOCK / _LUA_RELEASE_LOCK) against local Redis."""
    import redis as redis_lib

    settings = _test_settings()
    client = redis_lib.Redis.from_url(settings.redis_url, socket_timeout=1.0, decode_responses=True)
    test_key = f"mrkt:tg_monitor:lock:test_{uuid4().hex[:8]}"
    try:
        client.ping()
    except Exception as exc:
        pytest.skip(f"Local Redis not reachable: {type(exc).__name__}")

    try:
        assert client.set(test_key, "tok_owner", nx=True, px=5000) is True
        assert int(client.eval(_LUA_RENEW_LOCK, 1, test_key, "tok_wrong", "10000") or 0) == 0
        assert int(client.eval(_LUA_RELEASE_LOCK, 1, test_key, "tok_wrong") or 0) == 0
        assert int(client.eval(_LUA_RENEW_LOCK, 1, test_key, "tok_owner", "15000") or 0) == 1
        assert client.pttl(test_key) > 5000
        assert int(client.eval(_LUA_RELEASE_LOCK, 1, test_key, "tok_owner") or 0) == 1
        assert client.get(test_key) is None
        # Ensure production monitoring lock key was never left behind
        assert client.get(REDIS_LOCK_KEY) is None
    finally:
        client.delete(test_key)
        client.close()


# ---------------------------------------------------------------------------
# MEDIUM-02 Tests: Reconnect Coordination, Stop/Shutdown Deadlock Safety, 10-Step E2E
# ---------------------------------------------------------------------------


def test_medium02_reconnect_waits_for_inflight_poll_and_next_cycle_uses_new_transport(isolated_pg: Session) -> None:
    """reconnect() never interrupts an in-flight poll request; next poll uses the newly reconnected transport."""
    suffix = uuid4().hex[:8]
    col_title = f"Plush Pepe Reconn {suffix}"
    entered = asyncio.Event()
    release_req = asyncio.Event()

    page1 = ResaleStarGifts(
        count=1,
        gifts=[_make_unique_gift(gift_instance_id=501, title=col_title, slug=f"PPR-{suffix}-1", num=1, price_ton=19)],
        chats=[],
        users=[],
        next_offset=None,
    )
    page_after = ResaleStarGifts(
        count=1,
        gifts=[_make_unique_gift(gift_instance_id=502, title=col_title, slug=f"PPR-{suffix}-2", num=2, price_ton=22)],
        chats=[],
        users=[],
        next_offset=None,
    )

    old_client = _ControllableTelethonClient(
        [_make_catalog(col_title), page1],
        username="old_session",
        on_request_entered=entered,
        release_request=release_req,
    )
    new_client = _ControllableTelethonClient(
        [_make_catalog(col_title), page_after],
        username="new_session",
    )

    mgr = _build_locked_manager(isolated_pg, _test_settings(), [old_client, new_client], use_redis_lock=False)

    async def run() -> None:
        # Establish initial transport
        init_status = await mgr.reconnect()
        assert init_status.account_label == "@old_session"
        assert old_client.connected is True

        # Start poll cycle and pause mid-request
        poll_task = asyncio.create_task(
            mgr.run_single_poll_cycle(collection=col_title, page_limit=2, max_pages_per_poll=2)
        )
        await asyncio.wait_for(entered.wait(), timeout=2.0)

        # Call reconnect while poll request is in-flight
        reconn_task = asyncio.create_task(mgr.reconnect())
        await asyncio.sleep(0.05)

        # Old client must STILL be connected and reconnect must be waiting for active cycle
        assert old_client.connected is True
        assert new_client.connected is False
        assert reconn_task.done() is False

        # Release the in-flight poll request -> cycle completes and saves page 1, THEN reconnect swaps transport
        release_req.set()
        poll_outcome = await asyncio.wait_for(poll_task, timeout=2.0)
        reconn_status = await asyncio.wait_for(reconn_task, timeout=2.0)

        assert poll_outcome["status"] == "SUCCEEDED"
        assert poll_outcome["records_created"] == 1
        assert old_client.connected is False
        assert new_client.connected is True
        assert reconn_status.account_label == "@new_session"

        # Next cycle must use the new transport
        next_outcome = await mgr.run_single_poll_cycle(collection=col_title, page_limit=2, max_pages_per_poll=2)
        assert next_outcome["status"] == "SUCCEEDED"
        assert next_outcome["records_created"] == 1
        assert new_client.request_count >= 2

        await mgr.shutdown()

    asyncio.run(run())


def test_medium02_concurrent_reconnects_serialize_and_stop_shutdown_never_deadlock(isolated_pg: Session) -> None:
    """Overlapping reconnect calls serialize cleanly; stop() and shutdown() during reconnect never deadlock."""
    connect_entered = asyncio.Event()
    release_connect = asyncio.Event()

    c1 = _ControllableTelethonClient(
        [],
        username="reconn_1",
        on_connect_entered=connect_entered,
        release_connect=release_connect,
    )
    c2 = _ControllableTelethonClient([], username="reconn_2")
    mgr = _build_locked_manager(
        isolated_pg,
        _test_settings(),
        [c1, c2],
        use_redis_lock=False,
        reconnect_lock_timeout_seconds=2.0,
    )

    async def run() -> None:
        r1 = asyncio.create_task(mgr.reconnect())
        await asyncio.wait_for(connect_entered.wait(), timeout=2.0)

        # Second reconnect waits on _control_lock while r1 connects c1
        r2 = asyncio.create_task(mgr.reconnect())
        await asyncio.sleep(0.03)
        assert c2.connect_count == 0
        assert r2.done() is False

        # Trigger shutdown concurrently while reconnects are active -> must not deadlock once connect completes
        shut = asyncio.create_task(mgr.shutdown())
        await asyncio.sleep(0.02)
        release_connect.set()

        st1, st2, _ = await asyncio.wait_for(asyncio.gather(r1, r2, shut), timeout=3.0)
        assert st1.account_label == "@reconn_1"
        assert st2.account_label == "@reconn_2"
        # Shutdown executed stop() after _control_lock released and disconnected all transports
        assert mgr._transport is None
        assert c1.connected is False
        assert c2.connected is False
        assert mgr._control_lock.locked() is False

    asyncio.run(run())


def test_medium02_stop_during_reconnect_waiting_on_poll_unblocks_cleanly(isolated_pg: Session) -> None:
    """Calling stop() while reconnect() is waiting for an active poll cycle never deadlocks."""
    suffix = uuid4().hex[:8]
    col_title = f"Plush Pepe Deadlock {suffix}"
    entered = asyncio.Event()
    release_req = asyncio.Event()

    page1 = ResaleStarGifts(
        count=1,
        gifts=[_make_unique_gift(gift_instance_id=601, title=col_title, slug=f"PPD-{suffix}-1", num=3, price_ton=30)],
        chats=[],
        users=[],
        next_offset="cursor_next",
    )
    c1 = _ControllableTelethonClient(
        [_make_catalog(col_title), page1],
        username="dl_first",
        on_request_entered=entered,
        release_request=release_req,
    )
    c2 = _ControllableTelethonClient([], username="dl_second")

    mgr = _build_locked_manager(
        isolated_pg,
        _test_settings(),
        [c1, c2],
        use_redis_lock=False,
        reconnect_lock_timeout_seconds=1.5,
    )

    async def run() -> None:
        await mgr.start(collection=col_title, poll_interval_seconds=15.0, page_limit=1, max_pages_per_poll=3)
        await asyncio.wait_for(entered.wait(), timeout=2.0)

        reconn_task = asyncio.create_task(mgr.reconnect())
        await asyncio.sleep(0.03)

        # Call stop() while poll holds _transport_cycle_lock and reconnect() holds _control_lock
        stop_task = asyncio.create_task(mgr.stop())
        await asyncio.sleep(0.02)
        release_req.set()

        # reconnect should abort cleanly (MonitorStoppingError) or complete without hanging stop()
        reconn_res, stop_status = await asyncio.wait_for(
            asyncio.gather(reconn_task, stop_task, return_exceptions=True),
            timeout=3.0,
        )
        assert not isinstance(stop_status, Exception)
        assert stop_status.worker_running is False
        assert stop_status.connection_state == "DISCONNECTED"
        if isinstance(reconn_res, Exception):
            assert isinstance(reconn_res, MonitorConnectionError)

    asyncio.run(run())


def test_operational_full_10_step_controlled_lifecycle_sequence(isolated_pg: Session) -> None:
    """10-step controlled lifecycle: Start -> Poll -> Redis Lock -> Mid-poll Reconnect -> Competing Reject -> Stop -> Shutdown."""
    suffix = uuid4().hex[:8]
    col_title = f"Plush Pepe Ops10 {suffix}"
    clock = _VirtualClock(5000.0)
    redis = _FakeRedisLockClient(clock)

    entered = asyncio.Event()
    release_req = asyncio.Event()
    page_cycle1 = ResaleStarGifts(
        count=1,
        gifts=[_make_unique_gift(gift_instance_id=701, title=col_title, slug=f"OPS-{suffix}-1", num=7, price_ton=40)],
        chats=[],
        users=[],
        next_offset=None,
    )
    page_cycle2 = ResaleStarGifts(
        count=1,
        gifts=[_make_unique_gift(gift_instance_id=702, title=col_title, slug=f"OPS-{suffix}-2", num=8, price_ton=42)],
        chats=[],
        users=[],
        next_offset=None,
    )
    c1 = _ControllableTelethonClient(
        [_make_catalog(col_title), page_cycle1],
        username="ops_primary",
        on_request_entered=entered,
        release_request=release_req,
    )
    c2 = _ControllableTelethonClient(
        [_make_catalog(col_title), page_cycle2],
        username="ops_reconnected",
    )

    mgr = _build_locked_manager(
        isolated_pg,
        _test_settings(),
        [c1, c2],
        redis_client=redis,
        lock_ttl_ms=60_000,
        lock_renew_interval_seconds=0.02,
        clock_fn=clock,
    )
    competing_mgr = _build_locked_manager(
        isolated_pg,
        _test_settings(),
        [_FakeTelethonClient([])],
        redis_client=redis,
        clock_fn=clock,
    )

    async def run() -> None:
        # 1. Start & 2. Begin Polling & 3. Redis Lock owned
        st = await mgr.start(collection=col_title, poll_interval_seconds=5.0, page_limit=5, max_pages_per_poll=2)
        assert st.worker_running is True
        tok = mgr._worker_token
        assert tok is not None and redis.get(REDIS_LOCK_KEY) == tok

        # 4. Wait until mid-poll, then trigger Reconnect
        await asyncio.wait_for(entered.wait(), timeout=2.0)
        reconn_task = asyncio.create_task(mgr.reconnect())
        await asyncio.sleep(0.03)
        assert c1.connected is True  # did not interrupt active poll

        # 5. Release cycle -> completes cleanly & 6. New connection succeeds
        release_req.set()
        reconn_status = await asyncio.wait_for(reconn_task, timeout=2.0)
        assert reconn_status.account_label == "@ops_reconnected"
        assert reconn_status.is_connected is True

        # Execute next poll cycle on the new reconnected connection while worker holds single-worker lock
        next_res = await mgr.run_single_poll_cycle(
            collection=col_title, page_limit=5, max_pages_per_poll=2, worker_token=tok
        )
        assert next_res["status"] == "SUCCEEDED"
        assert c2.request_count >= 2

        # 7. Competing worker rejected while polling continues
        with pytest.raises(MonitorConflictError):
            await competing_mgr.start(collection=col_title)

        # 8. Stop & 9. Lock released
        stopped = await asyncio.wait_for(mgr.stop(), timeout=3.0)
        assert stopped.worker_running is False
        assert redis.get(REDIS_LOCK_KEY) is None

        # 10. Clean Shutdown
        await asyncio.wait_for(mgr.shutdown(), timeout=2.0)
        assert mgr._lock_renew_task is None
        assert mgr._transport is None

        saved_1 = isolated_pg.scalar(select(MarketListing).where(MarketListing.external_listing_id == f"OPS-{suffix}-1"))
        saved_2 = isolated_pg.scalar(select(MarketListing).where(MarketListing.external_listing_id == f"OPS-{suffix}-2"))
        assert saved_1 is not None
        assert saved_2 is not None

    asyncio.run(run())
