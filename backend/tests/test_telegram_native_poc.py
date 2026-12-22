"""Offline contract, security, resilience, and isolated PostgreSQL tests for Telegram Native POC.

IMPORTANT HONESTY NOTE:
These tests use real Telethon 1.46.0 (Layer 233) TL classes constructed in memory
plus an isolated PostgreSQL database (`mrkt_mig_test_p12`) when reachable.
They prove adapter/parser/crypto/persistence correctness ONLY — they do NOT prove
live network connectivity to Telegram MTProto servers (which requires real credentials
and is checked separately via `scripts/telegram_native_poc.py --check`).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, joinedload
from telethon.errors import AuthKeyUnregisteredError, FloodWaitError, SessionExpiredError
from telethon.tl.types import (
    DocumentEmpty,
    PeerUser,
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

from app.core.config import Settings, get_settings
from app.modules.auth.audit import _sanitize_details
from app.modules.gifts.models import GiftIdentityModel
from app.modules.listings.models import MarketListing
from app.modules.listings.repository import upsert_listing_detailed
from app.modules.marketplaces.adapters.telegram_mtproto import (
    MtprotoConnectionState,
    TelegramConnectionError,
    TelegramCredentialError,
    TelegramMtprotoConfig,
    TelegramRateLimitError,
    TelegramSessionExpiredError,
    TelethonMtprotoTransport,
    check_telegram_preflight_missing,
)
from app.modules.marketplaces.adapters.telegram_native import (
    TelegramNativeAdapter,
    parse_tl_resale_result,
)
from app.modules.marketplaces.adapters.telegram_session import (
    TelegramSessionError,
    decrypt_session_string,
    encrypt_session_string,
    generate_encryption_key,
    load_encrypted_session_file,
    save_encrypted_session_file,
)
from app.modules.marketplaces.contracts import (
    GiftIdentity,
    IntegrationStatus,
    ListingStatus,
    MarketListingDTO,
    MarketplaceExecutionAdapter,
)
from app.modules.marketplaces.ingestion import (
    MarketDataIngestionService,
    sanitize_error_message,
)
from app.modules.marketplaces.models import IngestionRun, MarketDataSource, SourceStatus
from app.modules.marketplaces.monitoring_service import MonitoringQueryService
from app.modules.marketplaces.policies import DataOriginState, classify_data_origin
from app.modules.pricing.comparison_service import CrossMarketComparisonService
from app.modules.pricing.floor_service import FloorPriceService
from app.modules.pricing.models import PriceObservation

from tests.db_isolation import create_isolated_pg_engine


def _make_unique_gift(
    *,
    gift_instance_id: int = 9001,
    gift_id: int = 5170145012310081615,
    title: str = "Plush Pepe",
    slug: str = "PlushPepe-42",
    num: int = 42,
    resell_amount: list | None = None,
    resale_ton_only: bool = False,
    burned: bool = False,
    include_all_attrs: bool = True,
) -> StarGiftUnique:
    rarity = StarGiftAttributeRarity(permille=15)
    attrs = (
        [
            StarGiftAttributeModel(name="Cozy", document=DocumentEmpty(id=1), rarity=rarity),
            StarGiftAttributeBackdrop(
                name="Midnight",
                backdrop_id=10,
                center_color=0x112233,
                edge_color=0x000011,
                pattern_color=0x445566,
                text_color=0xFFFFFF,
                rarity=rarity,
            ),
            StarGiftAttributePattern(name="Crown", document=DocumentEmpty(id=2), rarity=rarity),
        ]
        if include_all_attrs
        else [StarGiftAttributeModel(name="Cozy", document=DocumentEmpty(id=1), rarity=rarity)]
    )
    return StarGiftUnique(
        id=gift_instance_id,
        gift_id=gift_id,
        title=title,
        slug=slug,
        num=num,
        attributes=attrs,
        availability_issued=100,
        availability_total=500,
        resale_ton_only=resale_ton_only,
        burned=burned,
        owner_id=PeerUser(user_id=999999),
        owner_name="Sensitive Owner Name",
        resell_amount=resell_amount,
    )


def _make_tl_resale_response(gifts: list, *, count: int | None = None, next_offset: str | None = None) -> ResaleStarGifts:
    return ResaleStarGifts(
        count=count if count is not None else len(gifts),
        gifts=gifts,
        chats=[],
        users=[],
        next_offset=next_offset,
    )


def test_parse_tl_resale_exact_decimal_and_attributes() -> None:
    """Real TL StarsAmount/StarsTonAmount convert to exact Decimal and map all attributes."""
    now = datetime(2026, 12, 20, 0, 0, 0, tzinfo=timezone.utc)
    g_stars = _make_unique_gift(
        slug="PlushPepe-42",
        num=42,
        resell_amount=[StarsAmount(amount=1500, nanos=250_000_000)],
    )
    g_ton = _make_unique_gift(
        gift_instance_id=9002,
        slug="PlushPepe-43",
        num=43,
        resale_ton_only=True,
        resell_amount=[
            StarsAmount(amount=5000, nanos=0),
            StarsTonAmount(amount=12_345_000_000),
        ],
    )
    resp = _make_tl_resale_response([g_stars, g_ton], count=250, next_offset="page2")
    batch = parse_tl_resale_result(resp, observed_at=now)

    assert batch.total_count == 250
    assert batch.next_offset == "page2"
    assert batch.skipped_count == 0
    assert len(batch.listings) == 2

    first, second = batch.listings
    assert first.is_test_mock is False
    assert first.currency == "STARS"
    assert first.price == Decimal("1500.25")
    assert isinstance(first.price, Decimal)
    assert first.gift.collection == "Plush Pepe"
    assert first.gift.model == "Cozy"
    assert first.gift.backdrop == "Midnight"
    assert first.gift.symbol == "Crown"
    assert first.gift.gift_number == 42

    assert second.currency == "TON"
    assert second.price == Decimal("12.345")
    assert isinstance(second.price, Decimal)
    # No owner PII in raw_records
    for meta in batch.raw_records:
        assert "owner_id" not in meta
        assert "owner_name" not in meta
        assert "owner_address" not in meta


def test_parse_tl_handles_missing_attrs_burned_and_non_unique() -> None:
    """Missing attributes stay None, burned gifts are UNAVAILABLE, non-unique/unpriced skipped."""
    partial = _make_unique_gift(
        slug="PlushPepe-77",
        num=77,
        include_all_attrs=False,
        resell_amount=[StarsTonAmount(amount=5_000_000_000)],
    )
    burned = _make_unique_gift(
        gift_instance_id=9003,
        slug="PlushPepe-78",
        num=78,
        burned=True,
        resell_amount=[StarsTonAmount(amount=9_000_000_000)],
    )
    unpriced = _make_unique_gift(
        gift_instance_id=9004,
        slug="PlushPepe-79",
        num=79,
        resell_amount=[],
    )
    catalog_only = StarGift(
        id=111,
        sticker=DocumentEmpty(id=3),
        stars=50,
        convert_stars=25,
        title="Regular Gift",
    )
    batch = parse_tl_resale_result(
        _make_tl_resale_response([partial, burned, unpriced, catalog_only])
    )
    assert batch.skipped_count == 2
    assert len(batch.listings) == 2

    p_dto, b_dto = batch.listings
    assert p_dto.gift.model == "Cozy"
    assert p_dto.gift.backdrop is None
    assert p_dto.gift.symbol is None
    assert p_dto.status == ListingStatus.ACTIVE
    assert b_dto.status == ListingStatus.UNAVAILABLE

    class _TlTransport:
        def get_resale_star_gifts(self, collection: str) -> ResaleStarGifts:
            return _make_tl_resale_response([partial, burned])

    adapter = TelegramNativeAdapter(mtproto_transport=_TlTransport())
    floors = adapter.fetch_floor_prices("Plush Pepe")
    assert len(floors) == 1
    assert floors[0].price == Decimal("5")
    assert floors[0].currency == "TON"


def test_session_encryption_secretbox_roundtrip_and_tamper_protection(tmp_path: Path) -> None:
    """PyNaCl SecretBox encrypts sessions cleanly and rejects wrong keys / tampering."""
    key1 = generate_encryption_key()
    key2 = generate_encryption_key()
    fake_session = "1BVtsOHoBu_TEST_ONLY_NON_REAL_SESSION_STRING_ABC123"

    envelope = encrypt_session_string(fake_session, key1)
    assert fake_session not in envelope
    assert json.loads(envelope)["alg"] == "xsalsa20poly1305"
    assert decrypt_session_string(envelope, key1) == fake_session

    with pytest.raises(TelegramSessionError):
        decrypt_session_string(envelope, key2)

    tampered = json.loads(envelope)
    tampered["ciphertext"] = "A" + tampered["ciphertext"][1:]
    with pytest.raises(TelegramSessionError):
        decrypt_session_string(json.dumps(tampered), key1)

    with pytest.raises(TelegramSessionError):
        encrypt_session_string("   ", key1)

    session_file = tmp_path / "tg.session.enc"
    save_encrypted_session_file(session_file, fake_session, key1)
    assert fake_session not in session_file.read_text(encoding="utf-8")
    assert load_encrypted_session_file(session_file, key1) == fake_session

    with pytest.raises(TelegramSessionError):
        load_encrypted_session_file(tmp_path / "missing.enc", key1)


def test_mtproto_preflight_and_secret_redaction() -> None:
    """Missing env credentials fail closed and sensitive fields stay hidden."""
    empty = Settings(
        _env_file=None,
        telegram_live_enabled=False,
        telegram_api_id=None,
        telegram_api_hash=None,
        telegram_session_file=None,
        telegram_session_encryption_key=None,
    )
    missing = check_telegram_preflight_missing(empty)
    assert "TELEGRAM_LIVE_ENABLED=true" in missing
    assert "TELEGRAM_API_ID" in missing
    assert "TELEGRAM_API_HASH" in missing
    assert "TELEGRAM_SESSION_FILE" in missing
    assert "TELEGRAM_SESSION_ENCRYPTION_KEY" in missing

    with pytest.raises(TelegramCredentialError):
        TelegramMtprotoConfig.from_settings(empty)

    cfg = TelegramMtprotoConfig(
        api_id=123456,
        api_hash="abcdef1234567890abcdef1234567890",
        session_file="/secret/path/tg.enc",
        session_encryption_key="SUPER_SECRET_KEY",
    )
    rendered = repr(cfg)
    assert "abcdef1234567890" not in rendered
    assert "SUPER_SECRET_KEY" not in rendered
    assert "/secret/path/tg.enc" not in rendered

    sanitized_err = sanitize_error_message(
        "Failed api_hash=abcdef1234567890abcdef1234567890 Bearer tok_xyz123"
    )
    assert "abcdef1234567890abcdef1234567890" not in sanitized_err
    assert "tok_xyz123" not in sanitized_err

    audit_json = _sanitize_details(
        {"api_hash": "secret1", "session_string": "secret2", "collection": "Plush Pepe"}
    )
    audit_obj = json.loads(audit_json)
    assert audit_obj["api_hash"] == "[REDACTED]"
    assert audit_obj["session_string"] == "[REDACTED]"
    assert audit_obj["collection"] == "Plush Pepe"


class _FakeTelethonClient:
    def __init__(self, responses: list) -> None:
        self._responses = list(responses)
        self.connected = False

    async def connect(self) -> None:
        self.connected = True

    async def disconnect(self) -> None:
        self.connected = False

    async def is_user_authorized(self) -> bool:
        return True

    async def __call__(self, request):
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _make_transport_cfg() -> TelegramMtprotoConfig:
    return TelegramMtprotoConfig(
        api_id=123456,
        api_hash="0" * 32,
        session_file="dummy.enc",
        session_encryption_key=generate_encryption_key(),
        max_reconnect_attempts=3,
    )


def test_mtproto_transport_resolves_gift_id_and_reconnects() -> None:
    """Transport resolves gift_id via payments.getStarGifts and reconnects on transient drop."""
    catalog = StarGifts(
        hash=1,
        gifts=[
            StarGift(
                id=5170145012310081615,
                sticker=DocumentEmpty(id=1),
                stars=100,
                convert_stars=50,
                title="Plush Pepe",
            )
        ],
        chats=[],
        users=[],
    )
    resale = _make_tl_resale_response(
        [_make_unique_gift(resell_amount=[StarsTonAmount(amount=10_000_000_000)])]
    )
    fake_client = _FakeTelethonClient([catalog, ConnectionError("drop"), resale])
    transport = TelethonMtprotoTransport(
        _make_transport_cfg(),
        client_factory=lambda *_: fake_client,
        session_loader=lambda *_: "fake-session",
        sleep_fn=lambda _: None,
    )

    async def run() -> None:
        await transport.connect_async()
        assert transport.connection_state == MtprotoConnectionState.CONNECTED
        result = await transport.get_resale_star_gifts_async(collection="Plush Pepe", limit=10)
        assert len(result.gifts) == 1
        assert transport.disconnect_count == 1
        assert transport.gift_id_cache["plushpepe"] == 5170145012310081615
        with pytest.raises(ValueError):
            await transport.get_resale_star_gifts_async(
                gift_id=123, sort_by_price=True, sort_by_num=True
            )
        await transport.disconnect_async()
        assert transport.connection_state == MtprotoConnectionState.DISCONNECTED

    asyncio.run(run())


def test_mtproto_transport_handles_session_expiry_and_flood_wait() -> None:
    """Session expiry and FloodWait fail fast with explicit states (no infinite retry)."""
    # 1. Session expiry
    expired_client = _FakeTelethonClient([SessionExpiredError(request=MagicMock())])
    t_exp = TelethonMtprotoTransport(
        _make_transport_cfg(),
        client_factory=lambda *_: expired_client,
        session_loader=lambda *_: "fake-session",
        sleep_fn=lambda _: None,
    )
    with pytest.raises(TelegramSessionExpiredError):
        asyncio.run(t_exp.get_resale_star_gifts_async(gift_id=123))
    assert t_exp.connection_state == MtprotoConnectionState.SESSION_EXPIRED

    # 2. FloodWaitError
    fw = FloodWaitError(request=MagicMock(), capture=42)
    fw_client = _FakeTelethonClient([fw])
    t_fw = TelethonMtprotoTransport(
        _make_transport_cfg(),
        client_factory=lambda *_: fw_client,
        session_loader=lambda *_: "fake-session",
        sleep_fn=lambda _: None,
    )
    with pytest.raises(TelegramRateLimitError) as exc_info:
        asyncio.run(t_fw.get_resale_star_gifts_async(gift_id=123))
    assert exc_info.value.retry_after_seconds == 42
    assert t_fw.connection_state == MtprotoConnectionState.RATE_LIMITED

    # 3. Exhausted reconnects
    conn_client = _FakeTelethonClient(
        [ConnectionError("1"), ConnectionError("2"), ConnectionError("3")]
    )
    t_conn = TelethonMtprotoTransport(
        _make_transport_cfg(),
        client_factory=lambda *_: conn_client,
        session_loader=lambda *_: "fake-session",
        sleep_fn=lambda _: None,
    )
    with pytest.raises(TelegramConnectionError):
        asyncio.run(t_conn.get_resale_star_gifts_async(gift_id=123))
    assert t_conn.connection_state == MtprotoConnectionState.DISCONNECTED_ERROR
    assert t_conn.disconnect_count == 3

    # 4. AuthKeyUnregisteredError on connect
    unreg_client = _FakeTelethonClient([])
    async def bad_auth():
        raise AuthKeyUnregisteredError(request=MagicMock())
    unreg_client.is_user_authorized = bad_auth  # type: ignore[method-assign]
    t_unreg = TelethonMtprotoTransport(
        _make_transport_cfg(),
        client_factory=lambda *_: unreg_client,
        session_loader=lambda *_: "fake-session",
    )
    with pytest.raises(TelegramSessionExpiredError):
        asyncio.run(t_unreg.connect_async())
    assert t_unreg.connection_state == MtprotoConnectionState.SESSION_EXPIRED


def test_read_only_boundary_no_purchase_methods() -> None:
    """Neither TelegramNativeAdapter nor TelethonMtprotoTransport exposes execution methods."""
    adapter = TelegramNativeAdapter()
    assert not isinstance(adapter, MarketplaceExecutionAdapter)
    for forbidden in ("execute_purchase", "buy_gift", "send_gift", "transfer_gift"):
        assert not hasattr(adapter, forbidden)
        assert not hasattr(TelethonMtprotoTransport, forbidden)


@pytest.fixture
def isolated_pg_session() -> Session:
    """Provide a rolled-back PostgreSQL session on the isolated temporary test database."""
    pg_engine, _ = create_isolated_pg_engine()

    conn = pg_engine.connect()
    tx = conn.begin()
    db = Session(bind=conn)
    try:
        yield db
    finally:
        db.close()
        if tx.is_active:
            tx.rollback()
        conn.close()
        pg_engine.dispose()


def test_isolated_postgres_live_vs_mock_stale_failed_and_idempotency(
    isolated_pg_session: Session,
) -> None:
    """Verify PostgreSQL persistence, LIVE/MOCK/STALE/FAILED separation, and poll idempotency.

    Runs strictly on isolated DB `mrkt_mig_test_p12` inside a rolled-back transaction
    with unique per-run source codes/collections and baseline delta assertions so prior
    real records (e.g. PlushPepe-1885) are never modified and never break assertions.
    """
    db = isolated_pg_session
    suffix = uuid4().hex[:8]
    live_code = f"telegram_native_p1_test_{suffix}"
    mock_code = f"mock_p1_test_{suffix}"
    collection_name = f"Plush Pepe Isolated {suffix}"
    now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
    ttl_map = {live_code: 120, mock_code: 120}

    baseline = MonitoringQueryService().get_data_origin_summary(db, ttl_map=ttl_map, now=now)

    live_source = MarketDataSource(
        code=live_code,
        name="Telegram Native Test",
        status=SourceStatus.ENABLED.value,
        is_read_only=True,
        is_enabled=True,
    )
    mock_source = MarketDataSource(
        code=mock_code,
        name="Mock Test Source",
        status=SourceStatus.MOCK_ONLY.value,
        is_read_only=True,
        is_enabled=False,
    )
    db.add_all([live_source, mock_source])
    db.flush()

    # 1. Ingest real-shaped TL batch as non-mock (LIVE)
    batch = parse_tl_resale_result(
        _make_tl_resale_response(
            [
                _make_unique_gift(
                    title=collection_name,
                    slug=f"PlushPepe-ISO-{suffix}-42",
                    num=42,
                    resell_amount=[StarsTonAmount(amount=10_000_000_000)],
                )
            ]
        ),
        observed_at=now,
        market_name=live_code,
    )

    class _LiveBatchAdapter:
        market_name = live_code
        integration_status = IntegrationStatus.READY

        def __init__(self, items: list[MarketListingDTO]) -> None:
            self._items = items

        def fetch_listings(self, _collection: str) -> list[MarketListingDTO]:
            return list(self._items)

        def fetch_floor_prices(self, _collection: str) -> list:
            return []

    ingestion = MarketDataIngestionService()
    run1 = ingestion.ingest_from_adapter(
        db, live_code, _LiveBatchAdapter(batch.listings), collection_name, allow_mock=False, commit=False
    )
    assert run1.status == "SUCCEEDED"
    assert run1.records_created == 1
    assert run1.observations_recorded == 1

    # 2. Repeat identical poll -> idempotent (0 created, 0 updated, 0 duplicate obs)
    run2 = ingestion.ingest_from_adapter(
        db, live_code, _LiveBatchAdapter(batch.listings), collection_name, allow_mock=False, commit=False
    )
    assert run2.status == "SUCCEEDED"
    assert run2.records_created == 0
    assert run2.records_updated == 0
    assert run2.observations_recorded == 0

    # 3. Bidirectional isolation: ENABLED live source rejects MOCK DTO
    mock_dto = MarketListingDTO(
        market=live_code,
        listing_id=f"MOCK-LEAK-{suffix}-1",
        gift=GiftIdentity(collection_name, "Cozy", "Midnight", "Crown", 1),
        price=Decimal("1.00"),
        currency="TON",
        observed_at=now,
        is_test_mock=True,
    )
    run_leak = ingestion.ingest_from_adapter(
        db, live_code, _LiveBatchAdapter([mock_dto]), collection_name, allow_mock=False, commit=False
    )
    assert run_leak.status == "FAILED"
    assert run_leak.records_rejected == 1

    # 4. Repository forbids overwriting LIVE listing with MOCK DTO
    with pytest.raises(ValueError, match="Cannot mix MOCK and LIVE"):
        upsert_listing_detailed(
            db,
            live_source,
            MarketListingDTO(
                market=live_code,
                listing_id=f"PlushPepe-ISO-{suffix}-42",
                gift=GiftIdentity(collection_name, "Cozy", "Midnight", "Crown", 42),
                price=Decimal("9.00"),
                currency="TON",
                observed_at=now + timedelta(seconds=10),
                is_test_mock=True,
            ),
        )

    # 5. Insert STALE non-mock listing + MOCK listing
    stale_dto = MarketListingDTO(
        market=live_code,
        listing_id=f"PlushPepe-ISO-{suffix}-STALE",
        gift=GiftIdentity(collection_name, "Cozy", "Midnight", "Crown", 99),
        price=Decimal("8.00"),
        currency="TON",
        observed_at=now - timedelta(hours=2),
        is_test_mock=False,
    )
    ingestion.ingest_from_adapter(
        db, live_code, _LiveBatchAdapter([stale_dto]), collection_name, allow_mock=False, commit=False
    )

    mock_ref_dto = MarketListingDTO(
        market=mock_code,
        listing_id=f"MOCK-REF-{suffix}-1",
        gift=GiftIdentity(collection_name, "Cozy", "Midnight", "Crown", 100),
        price=Decimal("50.00"),
        currency="TON",
        observed_at=now,
        is_test_mock=True,
    )
    ingestion.ingest_from_adapter(
        db, mock_code, _LiveBatchAdapter([mock_ref_dto]), collection_name, allow_mock=True, commit=False
    )

    # 6. Verify strict DataOriginState classification & baseline-isolated summary deltas
    assert (
        classify_data_origin(
            is_test_mock=False, observed_at=now, source_code=live_code, ttl_map=ttl_map, now=now
        )
        == DataOriginState.LIVE
    )
    assert (
        classify_data_origin(
            is_test_mock=True, observed_at=now, source_code=mock_code, ttl_map=ttl_map, now=now
        )
        == DataOriginState.MOCK
    )
    assert (
        classify_data_origin(
            is_test_mock=False,
            observed_at=now - timedelta(hours=2),
            source_code=live_code,
            ttl_map=ttl_map,
            now=now,
        )
        == DataOriginState.STALE
    )
    assert (
        classify_data_origin(
            is_test_mock=False,
            observed_at=now,
            source_code=live_code,
            ttl_map=ttl_map,
            now=now,
            last_run_status="FAILED",
        )
        == DataOriginState.FAILED
    )

    summary = MonitoringQueryService().get_data_origin_summary(db, ttl_map=ttl_map, now=now)
    assert summary["LIVE"] - baseline["LIVE"] == 1
    assert summary["STALE"] - baseline["STALE"] == 1
    assert summary["MOCK"] - baseline["MOCK"] == 1
    assert summary["FAILED"] - baseline["FAILED"] == 1

    # 7. Verify cross-market comparison & floor exclude MOCK when include_mock=False
    live_row = db.scalar(
        select(MarketListing).where(MarketListing.external_listing_id == f"PlushPepe-ISO-{suffix}-42")
    )
    assert live_row is not None
    comp = CrossMarketComparisonService().compare_listing(
        db, listing_id=live_row.id, include_mock=False, ttl_map=ttl_map, now=now
    )
    assert comp is not None
    assert comp.reference_listing is None
    assert comp.status == "NO_REFERENCE_DATA"

    floors = FloorPriceService().get_floors(
        db, collection=collection_name, include_mock=False, ttl_map=ttl_map, now=now
    )
    source_codes = {f.source_code for f in floors.floors_by_source_currency}
    assert source_codes == {live_code}

    obs_count = len(
        db.scalars(
            select(PriceObservation.id).where(PriceObservation.listing_id == live_row.id)
        ).all()
    )
    assert obs_count == 1


def test_existing_live_telegram_native_record_remains_intact_and_non_mock(
    isolated_pg_session: Session,
) -> None:
    """Verify a non-mock telegram_native live record persists cleanly and classifies as LIVE."""
    get_settings.cache_clear()
    settings = get_settings()
    db = isolated_pg_session
    now = datetime.now(timezone.utc)

    tg_source = db.scalar(select(MarketDataSource).where(MarketDataSource.code == "telegram_native"))
    if tg_source is None:
        tg_source = MarketDataSource(
            code="telegram_native",
            name="Telegram Native Resale",
            status=SourceStatus.ENABLED.value,
            is_read_only=True,
            is_enabled=True,
        )
        db.add(tg_source)
        db.flush()

    dto = MarketListingDTO(
        market="telegram_native",
        listing_id="PlushPepe-1885",
        gift=GiftIdentity(
            collection="Plush Pepe",
            model="Cozy",
            backdrop="Midnight",
            symbol="Crown",
            gift_number=1885,
        ),
        price=Decimal("14000"),
        currency="TON",
        status=ListingStatus.ACTIVE,
        observed_at=now - timedelta(seconds=10),
        is_test_mock=False,
    )
    upsert_listing_detailed(db, tg_source, dto)
    db.flush()

    live_row = db.scalar(
        select(MarketListing)
        .join(MarketListing.source)
        .join(MarketListing.gift_identity)
        .join(GiftIdentityModel.collection)
        .options(
            joinedload(MarketListing.source),
            joinedload(MarketListing.gift_identity).joinedload(GiftIdentityModel.collection),
        )
        .where(
            MarketDataSource.code == "telegram_native",
            MarketListing.external_listing_id == "PlushPepe-1885",
        )
    )
    assert live_row is not None
    assert live_row.is_test_mock is False
    assert live_row.source.code == "telegram_native"
    assert live_row.gift_identity.collection.name == "Plush Pepe"
    assert live_row.gift_number == 1885
    assert live_row.price == Decimal("14000")
    assert live_row.currency == "TON"
    assert live_row.status == ListingStatus.ACTIVE.value
    assert (
        classify_data_origin(
            is_test_mock=live_row.is_test_mock,
            observed_at=live_row.observed_at,
            source_code="telegram_native",
            ttl_map=settings.source_freshness_ttl_seconds,
            now=now,
        )
        == DataOriginState.LIVE
    )


def test_telegram_native_freshness_ttl_live_vs_stale_and_mock_exclusion(
    isolated_pg_session: Session,
) -> None:
    """Verify configured telegram_native TTL classifies fresh as LIVE, expired as STALE, and excludes MOCK."""
    get_settings.cache_clear()
    settings = get_settings()
    assert "telegram_native" in settings.source_freshness_ttl_seconds
    ttl_seconds = settings.source_freshness_ttl_seconds["telegram_native"]
    assert ttl_seconds == 120
    ttl_map = settings.source_freshness_ttl_seconds

    db = isolated_pg_session
    suffix = uuid4().hex[:8]
    collection_name = f"Plush Pepe TTL {suffix}"
    now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)

    tg_source = db.scalar(select(MarketDataSource).where(MarketDataSource.code == "telegram_native"))
    if tg_source is None:
        tg_source = MarketDataSource(
            code="telegram_native",
            name="Telegram Native Resale",
            status=SourceStatus.ENABLED.value,
            is_read_only=True,
            is_enabled=True,
        )
        db.add(tg_source)
        db.flush()

    mock_code = f"mock_ttl_leak_{suffix}"
    mock_source = MarketDataSource(
        code=mock_code,
        name="Mock TTL Isolation Check",
        status=SourceStatus.MOCK_ONLY.value,
        is_read_only=True,
        is_enabled=False,
    )
    db.add(mock_source)
    db.flush()

    fresh_dto = MarketListingDTO(
        market="telegram_native",
        listing_id=f"TG-FRESH-{suffix}",
        gift=GiftIdentity(collection_name, "Poison Dart", "Rosewood", "Coconut", 1),
        price=Decimal("20.00"),
        currency="TON",
        observed_at=now - timedelta(seconds=30),
        is_test_mock=False,
    )
    stale_dto = MarketListingDTO(
        market="telegram_native",
        listing_id=f"TG-STALE-{suffix}",
        gift=GiftIdentity(collection_name, "Poison Dart", "Rosewood", "Coconut", 2),
        price=Decimal("10.00"),
        currency="TON",
        observed_at=now - timedelta(seconds=ttl_seconds + 1),
        is_test_mock=False,
    )
    mock_dto = MarketListingDTO(
        market=mock_code,
        listing_id=f"MOCK-EXCLUDED-{suffix}",
        gift=GiftIdentity(collection_name, "Poison Dart", "Rosewood", "Coconut", 3),
        price=Decimal("5.00"),
        currency="TON",
        observed_at=now - timedelta(seconds=10),
        is_test_mock=True,
    )
    upsert_listing_detailed(db, tg_source, fresh_dto)
    upsert_listing_detailed(db, tg_source, stale_dto)
    upsert_listing_detailed(db, mock_source, mock_dto)

    assert (
        classify_data_origin(
            is_test_mock=False,
            observed_at=fresh_dto.observed_at,
            source_code="telegram_native",
            ttl_map=ttl_map,
            now=now,
        )
        == DataOriginState.LIVE
    )
    assert (
        classify_data_origin(
            is_test_mock=False,
            observed_at=stale_dto.observed_at,
            source_code="telegram_native",
            ttl_map=ttl_map,
            now=now,
        )
        == DataOriginState.STALE
    )

    # An expired non-mock listing is truthfully STALE against wall-clock now (>120s old)
    wallclock_stale_id = f"tg-wallclock-stale-{suffix}"
    upsert_listing_detailed(
        db,
        tg_source,
        MarketListingDTO(
            market="telegram_native",
            listing_id=wallclock_stale_id,
            gift=GiftIdentity(
                collection=f"Plush Pepe Wallclock {suffix}",
                model="Poison Dart",
                backdrop="Rosewood",
                symbol="Coconut",
                gift_number=1885,
            ),
            price=Decimal("14000"),
            currency="TON",
            status=ListingStatus.ACTIVE,
            observed_at=datetime.now(timezone.utc) - timedelta(seconds=ttl_seconds + 600),
            is_test_mock=False,
        ),
    )
    db.flush()
    real_row = db.scalar(
        select(MarketListing).where(MarketListing.external_listing_id == wallclock_stale_id)
    )
    assert real_row is not None
    assert real_row.is_test_mock is False
    assert (
        classify_data_origin(
            is_test_mock=real_row.is_test_mock,
            observed_at=real_row.observed_at,
            source_code="telegram_native",
            ttl_map=ttl_map,
            now=datetime.now(timezone.utc),
        )
        == DataOriginState.STALE
    )

    # Floor query with include_mock=False returns ONLY the fresh LIVE listing (20 TON),
    # excluding both the STALE listing (10 TON) and the MOCK listing (5 TON).
    floors = FloorPriceService().get_floors(
        db,
        collection=collection_name,
        model="Poison Dart",
        backdrop="Rosewood",
        symbol="Coconut",
        include_mock=False,
        ttl_map=ttl_map,
        now=now,
    )
    assert len(floors.floors_by_source_currency) == 1
    assert floors.floors_by_source_currency[0].source_code == "telegram_native"
    assert floors.floors_by_source_currency[0].floor_price == Decimal("20.00")
    assert floors.floors_by_source_currency[0].eligible_count == 1
    assert floors.excluded_stale_or_invalid_count == 1
