"""Tests for read-only Portals Partner API adapter, ingestion, and GRAM currency preservation."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.modules.marketplaces.adapters.portals import (
    PortalsAdapter,
    PortalsApiError,
    PortalsAuthError,
    PortalsRateLimitError,
)
from app.modules.marketplaces.contracts import ListingStatus
from app.modules.marketplaces.ingestion import MarketDataIngestionService
from app.modules.marketplaces.models import IngestionRun, MarketDataSource
from app.modules.listings.models import MarketListing
from app.modules.pricing.models import PriceObservation
from app.modules.pricing.comparison_service import CrossMarketComparisonService
from app.modules.gifts.models import GiftCollection, GiftIdentityModel


def test_portals_auth_header_and_config_success() -> None:
    seen_methods: list[str] = []
    seen_auth: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_methods.append(request.method)
        seen_auth.append(request.headers.get("Authorization", ""))
        assert request.url.path == "/partners/market/config"
        return httpx.Response(
            200,
            json={
                "commission": "0.05",
                "withdrawal_fee": "0.2",
                "usd_course": "0.015",
                "rub_course": "1.45",
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    adapter = PortalsAdapter(api_key="secret_test_key", http_client=client)
    cfg = adapter.check_connection()

    assert seen_methods == ["GET"]
    assert seen_auth == ["partners secret_test_key"]
    assert cfg["commission"] == "0.05"
    assert cfg["withdrawal_fee"] == "0.2"


def test_portals_auth_errors_and_missing_key() -> None:
    adapter_missing = PortalsAdapter(api_key="")
    with pytest.raises(PortalsAuthError) as exc_missing:
        adapter_missing.check_connection()
    assert exc_missing.value.error_code == "PARTNER_KEY_MISSING"

    def handler_403(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={"code": "PARTNER_SUBSCRIPTION_REQUIRED", "message": "partner api subscription required"},
        )

    adapter_403 = PortalsAdapter(
        api_key="valid_key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler_403)),
    )
    with pytest.raises(PortalsAuthError) as exc_403:
        adapter_403.check_connection()
    assert exc_403.value.status_code == 403
    assert exc_403.value.error_code == "PARTNER_SUBSCRIPTION_REQUIRED"


def test_portals_rate_limit_and_connection_failure() -> None:
    def handler_429(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            headers={"X-RateLimit-Reset": "2"},
            json={"code": "RATE_LIMITED", "message": "too many requests"},
        )

    adapter_429 = PortalsAdapter(
        api_key="valid_key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler_429)),
    )
    with pytest.raises(PortalsRateLimitError) as exc_rl:
        adapter_429.fetch_collections()
    assert exc_rl.value.status_code == 429
    assert exc_rl.value.retry_after_seconds == 2.0

    def handler_conn_err(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network down", request=request)

    adapter_err = PortalsAdapter(
        api_key="valid_key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler_conn_err)),
    )
    with pytest.raises(PortalsApiError):
        adapter_err.check_connection()


def test_portals_pagination_attributes_and_gram_currency() -> None:
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, str(request.url)))
        if request.url.path == "/partners/collections/preview":
            return httpx.Response(
                200,
                json={
                    "collections": [
                        {"id": "col-uuid-pepe", "name": "Plush Pepe", "short_name": "plushpepe", "floor_price": "120.5"}
                    ]
                },
            )
        if request.url.path == "/partners/nfts/search":
            offset = int(request.url.params.get("offset", "0"))
            if offset == 0:
                return httpx.Response(
                    200,
                    headers={"X-RateLimit-Remaining": "5"},
                    json={
                        "total_count": 3,
                        "results": [
                            {
                                "id": "nft-1",
                                "collection_id": "col-uuid-pepe",
                                "name": "Plush Pepe",
                                "external_collection_number": 101,
                                "price": "120.5",
                                "status": "listed",
                                "listed_at": "2026-12-22T18:00:00Z",
                                "attributes": [
                                    {"type": "model", "value": "Gold", "rarity_per_mille": 10},
                                    {"type": "backdrop", "value": "Emerald", "rarity_per_mille": 25},
                                    {"type": "symbol", "value": "Star", "rarity_per_mille": 15},
                                ],
                            },
                            {
                                "id": "nft-2",
                                "collection_id": "col-uuid-pepe",
                                "name": "Plush Pepe",
                                "external_collection_number": 102,
                                "price": "135.0",
                                "status": "unlisted",
                                "listed_at": "2026-12-22T17:00:00Z",
                                "attributes": [
                                    {"type": "model", "value": "Silver"},
                                    {"type": "backdrop", "value": "Cobalt"},
                                    {"type": "symbol", "value": "Moon"},
                                ],
                            },
                        ],
                    },
                )
            return httpx.Response(
                200,
                json={
                    "total_count": 3,
                    "results": [
                        {
                            "id": "nft-3",
                            "collection_id": "col-uuid-pepe",
                            "name": "Plush Pepe",
                            "external_collection_number": 103,
                            "price": "115.0",
                            "status": "listed",
                            "listed_at": "2026-12-22T18:05:00Z",
                            "attributes": [
                                {"type": "model", "value": "Bronze"},
                                {"type": "backdrop", "value": "Amber"},
                                {"type": "symbol", "value": "Crown"},
                            ],
                        }
                    ],
                },
            )
        return httpx.Response(404)

    adapter = PortalsAdapter(
        api_key="valid_key",
        page_limit=2,
        max_pages=5,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    items = adapter.fetch_listings("Plush Pepe")

    assert all(m == "GET" for m, _ in calls)
    assert len(items) == 3
    assert items[0].currency == "GRAM"
    assert items[0].price == Decimal("120.5")
    assert items[0].status == ListingStatus.ACTIVE
    assert items[0].gift.model == "Gold"
    assert items[0].gift.backdrop == "Emerald"
    assert items[0].gift.symbol == "Star"
    assert items[0].gift.gift_number == 101
    assert items[1].status == ListingStatus.UNAVAILABLE
    assert items[2].price == Decimal("115.0")

    floors = adapter.fetch_floor_prices("Plush Pepe")
    assert len(floors) == 1
    assert floors[0].price == Decimal("115.0")
    assert floors[0].currency == "GRAM"


def test_portals_ingestion_and_no_gram_to_ton_assumption() -> None:
    from tests.db_isolation import create_isolated_pg_engine

    eng, _ = create_isolated_pg_engine()
    SessionLocal = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    db = SessionLocal()
    suffix = uuid4().hex[:6]
    src_code = f"portals_t_{suffix}"
    tg_code = f"tg_t_{suffix}"
    col_name = f"PortalsPepe-{suffix}"

    now = datetime.now(timezone.utc)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/partners/collections/preview":
            return httpx.Response(
                200,
                json={"collections": [{"id": f"cid-{suffix}", "name": col_name, "short_name": col_name.lower()}]},
            )
        return httpx.Response(
            200,
            json={
                "total_count": 2,
                "results": [
                    {
                        "id": f"p-act-{suffix}",
                        "collection_id": f"cid-{suffix}",
                        "name": col_name,
                        "external_collection_number": 55,
                        "price": "250.0",
                        "status": "listed",
                        "listed_at": now.isoformat(),
                        "attributes": [
                            {"type": "model", "value": "Gold"},
                            {"type": "backdrop", "value": "Emerald"},
                            {"type": "symbol", "value": "Star"},
                        ],
                    },
                    {
                        "id": f"p-inact-{suffix}",
                        "collection_id": f"cid-{suffix}",
                        "name": col_name,
                        "external_collection_number": 56,
                        "price": "100.0",
                        "status": "unlisted",
                        "listed_at": now.isoformat(),
                        "attributes": [
                            {"type": "model", "value": "Gold"},
                            {"type": "backdrop", "value": "Emerald"},
                            {"type": "symbol", "value": "Star"},
                        ],
                    },
                ],
            },
        )

    created_run_ids: list[int] = []
    created_src_ids: list[int] = []
    try:
        p_src = MarketDataSource(
            code=src_code, name="Portals Test", status="ENABLED", is_read_only=True, is_enabled=True
        )
        t_src = MarketDataSource(
            code=tg_code, name="TG Test", status="ENABLED", is_read_only=True, is_enabled=True
        )
        db.add_all([p_src, t_src])
        db.commit()
        created_src_ids.extend([p_src.id, t_src.id])

        adapter = PortalsAdapter(
            api_key="valid_key",
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        )
        run = MarketDataIngestionService().ingest_from_adapter(
            db=db,
            source_code=src_code,
            adapter=adapter,
            collection=col_name,
            allow_mock=False,
            commit=True,
        )
        created_run_ids.append(run.id)
        assert run.status == "SUCCEEDED"
        assert run.records_accepted == 2

        listings = db.query(MarketListing).filter(MarketListing.source_id == p_src.id).all()
        assert len(listings) == 2
        by_ext = {l.external_listing_id: l for l in listings}
        assert by_ext[f"p-act-{suffix}"].currency == "GRAM"
        assert by_ext[f"p-act-{suffix}"].price == Decimal("250.000000000")
        assert by_ext[f"p-act-{suffix}"].status == "ACTIVE"
        assert by_ext[f"p-inact-{suffix}"].status == "UNAVAILABLE"

        # Add a TON listing with same identity -> CrossMarketComparisonService must NOT assume GRAM == TON
        col_obj = db.query(GiftCollection).filter(GiftCollection.name == col_name).one()
        ident_obj = db.query(GiftIdentityModel).filter(GiftIdentityModel.collection_id == col_obj.id).one()
        tg_run = IngestionRun(source_id=t_src.id, status="SUCCESS", started_at=now, finished_at=now)
        db.add(tg_run)
        db.flush()
        created_run_ids.append(tg_run.id)
        tg_lst = MarketListing(
            source_id=t_src.id,
            gift_identity_id=ident_obj.id,
            external_listing_id=f"tg-l-{suffix}",
            gift_number=77,
            price=Decimal("10.00"),
            currency="TON",
            status="ACTIVE",
            observed_at=now,
            last_ingestion_run_id=tg_run.id,
            is_test_mock=False,
        )
        db.add(tg_lst)
        db.commit()

        cmp = CrossMarketComparisonService().compare_listing(
            db,
            listing_id=tg_lst.id,
            ttl_map={src_code: 300, tg_code: 120},
            now=now,
        )
        assert cmp is not None
        assert cmp.status == "CURRENCY_MISMATCH"
        assert cmp.reference_price is None
    finally:
        if created_src_ids:
            lst_ids = [
                r[0]
                for r in db.query(MarketListing.id)
                .filter(MarketListing.source_id.in_(created_src_ids))
                .all()
            ]
            if lst_ids:
                db.query(PriceObservation).filter(PriceObservation.listing_id.in_(lst_ids)).delete(
                    synchronize_session=False
                )
                db.query(MarketListing).filter(MarketListing.id.in_(lst_ids)).delete(
                    synchronize_session=False
                )
        if created_run_ids:
            db.query(IngestionRun).filter(IngestionRun.id.in_(created_run_ids)).delete(
                synchronize_session=False
            )
        if created_src_ids:
            db.query(MarketDataSource).filter(MarketDataSource.id.in_(created_src_ids)).delete(
                synchronize_session=False
            )
        col_row = db.query(GiftCollection).filter(GiftCollection.name == col_name).first()
        if col_row is not None:
            db.query(GiftIdentityModel).filter(GiftIdentityModel.collection_id == col_row.id).delete(
                synchronize_session=False
            )
            db.delete(col_row)
        db.commit()
        db.close()
        eng.dispose()
