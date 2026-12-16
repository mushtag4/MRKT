"""Unit tests for Phase 02 adapter contracts using clearly labeled MOCK data.

IMPORTANT: All payloads in this file are synthetic test fixtures (is_test_mock=True),
NOT real market data.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest

from app.modules.marketplaces.adapters.giftsniper import GiftSniperAdapter
from app.modules.marketplaces.adapters.mrkt import MrktAdapter
from app.modules.marketplaces.adapters.telegram_native import TelegramNativeAdapter
from app.modules.marketplaces.contracts import (
    GiftIdentity,
    IntegrationNotApprovedError,
    ListingStatus,
    MarketListingDTO,
    MarketplaceExecutionAdapter,
    PriceObservationDTO,
)
from app.modules.wallets.adapters.ton_connect import TonConnectWalletAdapter


def test_mrkt_adapter_blocks_unapproved_live_calls() -> None:
    """MRKT adapter must refuse live calls when not officially approved."""
    adapter = MrktAdapter()
    with pytest.raises(IntegrationNotApprovedError):
        adapter.fetch_listings("Plush Pepe")


def test_mrkt_adapter_parses_mock_listings_with_decimal() -> None:
    """MRKT adapter parses synthetic mock listing payload into Decimal DTOs."""
    mock_payload = {
        "items": [
            {
                "listing_id": "MOCK-MRKT-001",
                "collection": "Plush Pepe",
                "model": "Cozy",
                "backdrop": "Midnight",
                "symbol": "Crown",
                "gift_number": 42,
                "price": "19.75",
                "currency": "TON",
                "observed_at": "2026-12-17T00:00:00+00:00",
                "is_test_mock": True,
            }
        ]
    }
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json=mock_payload)
    )
    with httpx.Client(transport=transport) as client:
        adapter = MrktAdapter(http_client=client, approved=True)
        listings = adapter.fetch_listings("Plush Pepe")

    assert len(listings) == 1
    item = listings[0]
    assert item.is_test_mock is True
    assert item.price == Decimal("19.75")
    assert isinstance(item.price, Decimal)
    assert item.gift.collection == "Plush Pepe"
    assert item.gift.model == "Cozy"
    assert item.gift.backdrop == "Midnight"
    assert item.gift.symbol == "Crown"
    assert item.gift.gift_number == 42


def test_giftsniper_adapter_requires_api_key() -> None:
    """GiftSniper adapter must refuse calls without an API key."""
    adapter = GiftSniperAdapter()
    with pytest.raises(IntegrationNotApprovedError):
        adapter.fetch_floor_prices("Plush Pepe")


def test_giftsniper_adapter_parses_mock_floors_with_decimal() -> None:
    """GiftSniper adapter parses synthetic mock floor payload into PriceObservationDTO."""
    mock_payload = {
        "floors": [
            {
                "collection": "Plush Pepe",
                "model": "Cozy",
                "backdrop": "Midnight",
                "symbol": "Crown",
                "floor_price": "22.50",
                "currency": "TON",
                "updated_at": "2026-12-17T00:00:00+00:00",
                "is_test_mock": True,
            }
        ]
    }
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json=mock_payload)
    )
    with httpx.Client(transport=transport) as client:
        adapter = GiftSniperAdapter(api_key="TEST_MOCK_KEY", http_client=client)
        floors = adapter.fetch_floor_prices("Plush Pepe")

    assert len(floors) == 1
    obs = floors[0]
    assert obs.is_test_mock is True
    assert obs.market == "giftsniper"
    assert obs.price == Decimal("22.50")
    assert obs.currency == "TON"


def test_telegram_native_adapter_blocks_without_mtproto_transport() -> None:
    """Telegram Native adapter refuses live calls without an authorized transport."""
    adapter = TelegramNativeAdapter()
    with pytest.raises(IntegrationNotApprovedError):
        adapter.fetch_listings("Plush Pepe")


def test_telegram_native_adapter_parses_mock_resale_payload() -> None:
    """Telegram Native adapter parses synthetic mock MTProto resale response."""

    class MockMtprotoTransport:
        def get_resale_star_gifts(self, collection: str) -> dict:
            return {
                "gifts": [
                    {
                        "slug_or_id": "MOCK-TG-777",
                        "collection": collection,
                        "model": "Classic",
                        "backdrop": "Gold",
                        "symbol": "Star",
                        "num": 777,
                        "resale_amount": "1500",
                        "currency": "STARS",
                        "observed_at": "2026-12-17T00:00:00+00:00",
                        "is_test_mock": True,
                    }
                ]
            }

    adapter = TelegramNativeAdapter(mtproto_transport=MockMtprotoTransport())
    listings = adapter.fetch_listings("Plush Pepe")

    assert len(listings) == 1
    item = listings[0]
    assert item.is_test_mock is True
    assert item.market == "telegram_native"
    assert item.price == Decimal("1500")
    assert item.currency == "STARS"
    assert item.gift.gift_number == 777


def test_ton_connect_wallet_adapter_reads_mock_balance_and_builds_unsigned_request() -> None:
    """TonConnectWalletAdapter reads public balance and builds unsigned sign request."""
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"ok": True, "result": "12500000000"})
    )
    with httpx.Client(transport=transport) as client:
        wallet = TonConnectWalletAdapter(http_client=client)
        balance = wallet.get_public_balance_ton("EQ_MOCK_ADDRESS")
        sign_req = wallet.build_sign_request(
            destination_address="EQ_MOCK_DEST",
            amount_ton=Decimal("5.5"),
            valid_until=1800000000,
        )

    assert balance == Decimal("12.5")
    assert sign_req.amount_ton == Decimal("5.5")
    assert sign_req.destination_address == "EQ_MOCK_DEST"



def test_contracts_reject_negative_zero_and_float_prices() -> None:
    """Negative, zero, and float prices must be rejected."""
    gift = GiftIdentity(collection="Plush Pepe")
    now = datetime.now(timezone.utc)

    with pytest.raises(ValueError):
        MarketListingDTO(
            market="mrkt",
            listing_id="L-NEG",
            gift=gift,
            price=Decimal("-1.50"),
            currency="TON",
            observed_at=now,
            is_test_mock=True,
        )

    with pytest.raises(ValueError):
        PriceObservationDTO(
            market="giftsniper",
            gift=gift,
            price=Decimal("0"),
            currency="TON",
            observed_at=now,
            source_type="floor",
            is_test_mock=True,
        )

    with pytest.raises(TypeError):
        MarketListingDTO(
            market="mrkt",
            listing_id="L-FLT",
            gift=gift,
            price=10.5,  # type: ignore[arg-type]
            currency="TON",
            observed_at=now,
            is_test_mock=True,
        )


def test_contracts_reject_unsupported_currencies() -> None:
    """Unsupported currencies must raise ValueError."""
    gift = GiftIdentity(collection="Plush Pepe")
    now = datetime.now(timezone.utc)

    with pytest.raises(ValueError):
        MarketListingDTO(
            market="mrkt",
            listing_id="L-CUR",
            gift=gift,
            price=Decimal("10"),
            currency="USD",
            observed_at=now,
            is_test_mock=True,
        )


def test_contracts_handle_optional_fields_cleanly() -> None:
    """Optional attributes (model, backdrop, symbol, gift_number, fees, expires_at) may be None."""
    gift = GiftIdentity(collection="Plush Pepe")
    now = datetime.now(timezone.utc)
    listing = MarketListingDTO(
        market="mrkt",
        listing_id="L-OPT",
        gift=gift,
        price=Decimal("15"),
        currency="ton",
        observed_at=now,
        is_test_mock=True,
    )

    assert listing.currency == "TON"
    assert listing.gift.model is None
    assert listing.gift.backdrop is None
    assert listing.gift.symbol is None
    assert listing.gift.gift_number is None
    assert listing.fees is None
    assert listing.expires_at is None


def test_listing_availability_distinguishes_active_expired_and_sold() -> None:
    """is_available must distinguish ACTIVE vs EXPIRED vs SOLD/UNAVAILABLE."""
    gift = GiftIdentity(collection="Plush Pepe")
    now = datetime.now(timezone.utc)

    active = MarketListingDTO(
        market="mrkt",
        listing_id="L-ACT",
        gift=gift,
        price=Decimal("12"),
        currency="TON",
        observed_at=now,
        status=ListingStatus.ACTIVE,
        expires_at=now + timedelta(minutes=5),
        is_test_mock=True,
    )
    expired = MarketListingDTO(
        market="mrkt",
        listing_id="L-EXP",
        gift=gift,
        price=Decimal("12"),
        currency="TON",
        observed_at=now - timedelta(minutes=10),
        status=ListingStatus.ACTIVE,
        expires_at=now - timedelta(seconds=1),
        is_test_mock=True,
    )
    sold = MarketListingDTO(
        market="mrkt",
        listing_id="L-SOLD",
        gift=gift,
        price=Decimal("12"),
        currency="TON",
        observed_at=now,
        status=ListingStatus.SOLD,
        is_test_mock=True,
    )

    assert active.is_available(now=now) is True
    assert expired.is_available(now=now) is False
    assert sold.is_available(now=now) is False


def test_gift_identity_prevents_comparing_differing_attributes() -> None:
    """Gifts differing in model, backdrop, or symbol must not match (FR-09 / T-01)."""
    g1 = GiftIdentity(collection="Plush Pepe", model="Cozy", backdrop="Midnight", symbol="Crown")
    g2 = GiftIdentity(collection="Plush Pepe", model="Cozy", backdrop="Midnight", symbol="Crown")
    g_diff_model = GiftIdentity(collection="Plush Pepe", model="Golden", backdrop="Midnight", symbol="Crown")
    g_diff_backdrop = GiftIdentity(collection="Plush Pepe", model="Cozy", backdrop="Ruby", symbol="Crown")

    assert g1.matches_attributes(g2) is True
    assert g1.matches_attributes(g_diff_model) is False
    assert g1.matches_attributes(g_diff_backdrop) is False


def test_stale_price_observation_detected_by_ttl() -> None:
    """Stale observations older than TTL must be flagged (NFR-07 / T-05)."""
    gift = GiftIdentity(collection="Plush Pepe", model="Cozy")
    now = datetime.now(timezone.utc)
    fresh = PriceObservationDTO(
        market="giftsniper",
        gift=gift,
        price=Decimal("20"),
        currency="TON",
        observed_at=now - timedelta(seconds=10),
        source_type="floor",
        is_test_mock=True,
    )
    stale = PriceObservationDTO(
        market="giftsniper",
        gift=gift,
        price=Decimal("20"),
        currency="TON",
        observed_at=now - timedelta(seconds=120),
        source_type="floor",
        is_test_mock=True,
    )

    assert fresh.is_stale(ttl_seconds=30, now=now) is False
    assert stale.is_stale(ttl_seconds=30, now=now) is True


def test_read_only_adapters_do_not_implement_execution_contract() -> None:
    """Backup/read-only sources must not expose purchase execution capability."""
    assert not isinstance(GiftSniperAdapter(), MarketplaceExecutionAdapter)
    assert not isinstance(MrktAdapter(), MarketplaceExecutionAdapter)
    assert not isinstance(TelegramNativeAdapter(), MarketplaceExecutionAdapter)
