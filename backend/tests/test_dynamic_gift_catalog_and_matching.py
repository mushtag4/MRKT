"""Tests for Dynamic Gift Catalog cascading API & Auto-Opportunity Matching on Ingestion."""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.main import app
from app.modules.accounts.service import TelegramAccountService
from app.modules.auth.security import create_access_token, hash_password
from app.modules.listings.repository import upsert_listing_with_observation
from app.modules.marketplaces.contracts import GiftIdentity, ListingStatus, MarketListingDTO
from app.modules.marketplaces.models import IngestionRun, MarketDataSource, SourceStatus
from app.modules.rules.engine import RuleEngineService
from app.modules.rules.models import DryRunOpportunity
from app.modules.users.bootstrap import ensure_default_roles
from app.modules.users.models import User, UserRole

from tests.db_isolation import create_isolated_pg_engine


class _RollbackSessionProxy:
    def __init__(self, session: Session) -> None:
        self._session = session

    def commit(self) -> None:
        self._session.flush()

    def close(self) -> None:
        pass

    def __getattr__(self, name: str):
        return getattr(self._session, name)


@pytest.fixture
def isolated_pg() -> Generator[Session, None, None]:
    pg_engine, _ = create_isolated_pg_engine()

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


def test_cascading_gift_catalog_and_auto_matching_without_duplicates(
    isolated_pg: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    suffix = uuid4().hex[:8]
    settings = Settings(
        _env_file=None,
        app_env="development",
        jwt_secret_key="cat_" + "k" * 44,
        source_freshness_ttl_seconds={
            "telegram_native": 300,
            f"cat_tg_{suffix}": 300,
            f"cat_ref_{suffix}": 300,
        },
        clock_skew_tolerance_seconds=0,
    )
    for mod in (
        "app.api.v1.opportunities.get_settings",
        "app.api.v1.telegram_accounts.get_settings",
        "app.modules.auth.dependencies.get_settings",
    ):
        monkeypatch.setattr(mod, lambda s=settings: s)

    roles = ensure_default_roles(isolated_pg)
    admin = User(
        email=f"cat_admin_{suffix}@example.com",
        username=f"cat_admin_{suffix}",
        password_hash=hash_password("StrongPass123!"),
        is_active=True,
        is_superuser=True,
    )
    isolated_pg.add(admin)
    isolated_pg.flush()
    isolated_pg.add(UserRole(user_id=admin.id, role_id=roles["ADMIN"].id))
    isolated_pg.flush()
    tok = create_access_token(subject_user_id=admin.id, roles=["ADMIN"], settings=settings)
    hdr = {"Authorization": f"Bearer {tok}"}

    now = datetime.now(timezone.utc)
    src_tg = MarketDataSource(
        code=f"cat_tg_{suffix}",
        name="TG Catalog Src",
        status=SourceStatus.ENABLED.value,
        is_read_only=True,
        is_enabled=True,
    )
    src_ref = MarketDataSource(
        code=f"cat_ref_{suffix}",
        name="Ref Catalog Src",
        status=SourceStatus.ENABLED.value,
        is_read_only=True,
        is_enabled=True,
    )
    isolated_pg.add_all([src_tg, src_ref])
    isolated_pg.flush()
    run1 = IngestionRun(source_id=src_tg.id, status="SUCCEEDED", started_at=now, finished_at=now)
    run2 = IngestionRun(source_id=src_tg.id, status="SUCCEEDED", started_at=now, finished_at=now)
    isolated_pg.add_all([run1, run2])
    isolated_pg.flush()

    col_name = f"CatPepe_{suffix}"
    l1, _ = upsert_listing_with_observation(
        isolated_pg,
        source=src_tg,
        dto=MarketListingDTO(
            market=src_tg.code,
            listing_id=f"CAT-1-{suffix}",
            gift=GiftIdentity(col_name, "Poison Dart", "Rosewood", "Coconut", gift_number=101),
            price=Decimal("75.00"),
            currency="TON",
            fees=Decimal("2.00"),
            observed_at=now,
            status=ListingStatus.ACTIVE,
            is_test_mock=False,
        ),
        ingestion_run_id=run1.id,
    )
    # Mock listing in same source MUST be excluded from catalog
    upsert_listing_with_observation(
        isolated_pg,
        source=src_tg,
        dto=MarketListingDTO(
            market=src_tg.code,
            listing_id=f"CAT-MOCK-{suffix}",
            gift=GiftIdentity(f"MockCol_{suffix}", "FakeModel", "FakeBg", "FakeSym", gift_number=999),
            price=Decimal("10.00"),
            currency="TON",
            fees=Decimal("0.00"),
            observed_at=now,
            status=ListingStatus.ACTIVE,
            is_test_mock=True,
        ),
        ingestion_run_id=run1.id,
    )
    # Reference listing for cross-market approval
    upsert_listing_with_observation(
        isolated_pg,
        source=src_ref,
        dto=MarketListingDTO(
            market=src_ref.code,
            listing_id=f"CAT-REF-{suffix}",
            gift=GiftIdentity(col_name, "Poison Dart", "Rosewood", "Coconut", gift_number=101),
            price=Decimal("100.00"),
            currency="TON",
            fees=Decimal("0.00"),
            observed_at=now,
            status=ListingStatus.ACTIVE,
            is_test_mock=False,
        ),
    )
    isolated_pg.flush()

    acc = TelegramAccountService().create_account(
        isolated_pg,
        account_code=f"cat_acc_{suffix}",
        display_name="Catalog Account",
        connection_state="CONNECTED",
        last_balance_amount=Decimal("200.00"),
        last_balance_currency="TON",
        owner_user_id=admin.id,
        commit=False,
    )

    def _override_db():
        yield _RollbackSessionProxy(isolated_pg)

    app.dependency_overrides[get_db] = _override_db
    try:
        with TestClient(app) as client:
            # 1. Fetch catalog for src_tg -> excludes mock, includes CatPepe
            cat_resp = client.get(
                f"/api/v1/opportunities/gift-catalog?source_code={src_tg.code}",
                headers=hdr,
            )
            assert cat_resp.status_code == 200
            cat_body = cat_resp.json()
            assert any(c["name"] == col_name for c in cat_body["collections"])
            assert not any(c["name"] == f"MockCol_{suffix}" for c in cat_body["collections"])
            col_id = next(c["id"] for c in cat_body["collections"] if c["name"] == col_name)

            # 2. Cascade by collection_id -> models, backdrops, symbols, gift_numbers, floor_price
            cat_col = client.get(
                f"/api/v1/opportunities/gift-catalog?source_code={src_tg.code}&collection_id={col_id}&model=Poison%20Dart",
                headers=hdr,
            )
            assert cat_col.status_code == 200
            sub = cat_col.json()
            assert [m["value"] for m in sub["models"]] == ["Poison Dart"]
            assert [b["value"] for b in sub["backdrops"]] == ["Rosewood"]
            assert [s["value"] for s in sub["symbols"]] == ["Coconut"]
            assert sub["gift_numbers"][0]["gift_number"] == 101
            assert Decimal(sub["summary"]["floor_price"]) == Decimal("75.000000000")
            assert sub["summary"]["matching_count"] == 1

            # 3. Create BuyRule using collection_id (real DB ID)
            rule_resp = client.post(
                "/api/v1/opportunities/rules",
                json={
                    "name": f"AutoMatch_{suffix}",
                    "collection_id": col_id,
                    "model": "Poison Dart",
                    "backdrop": "Rosewood",
                    "symbol": "Coconut",
                    "gift_number": 101,
                    "currency": "TON",
                    "max_buy_price": "85.00",
                    "min_discount_pct": "10.00",
                    "min_expected_profit": "10.00",
                    "allowed_account_ids": [acc.id],
                },
                headers=hdr,
            )
            assert rule_resp.status_code == 201
            rule_id = rule_resp.json()["id"]
            assert rule_resp.json()["collection"] == col_name

            # 4. Auto-match ingestion run -> creates APPROVED_FOR_DRY_RUN opportunity
            svc = RuleEngineService()
            matched1 = svc.evaluate_ingestion_run_matches(
                isolated_pg,
                ingestion_run_id=run1.id,
                ttl_map=settings.source_freshness_ttl_seconds,
                now=now,
                commit=False,
            )
            assert len(matched1) == 1
            assert matched1[0].decision == "APPROVED_FOR_DRY_RUN"
            assert matched1[0].collection == col_name
            assert matched1[0].gift_number == 101

            # 5. Re-ingest same listing in run2 -> NO duplicate opportunity created
            upsert_listing_with_observation(
                isolated_pg,
                source=src_tg,
                dto=MarketListingDTO(
                    market=src_tg.code,
                    listing_id=f"CAT-1-{suffix}",
                    gift=GiftIdentity(col_name, "Poison Dart", "Rosewood", "Coconut", gift_number=101),
                    price=Decimal("75.00"),
                    currency="TON",
                    fees=Decimal("2.00"),
                    observed_at=now,
                    status=ListingStatus.ACTIVE,
                    is_test_mock=False,
                ),
                ingestion_run_id=run2.id,
            )
            isolated_pg.flush()
            matched2 = svc.evaluate_ingestion_run_matches(
                isolated_pg,
                ingestion_run_id=run2.id,
                ttl_map=settings.source_freshness_ttl_seconds,
                now=now,
                commit=False,
            )
            assert matched2 == []
            opp_count = len(
                list(
                    isolated_pg.scalars(
                        select(DryRunOpportunity.id).where(
                            DryRunOpportunity.rule_id == rule_id,
                            DryRunOpportunity.listing_id == l1.id,
                        )
                    ).all()
                )
            )
            assert opp_count == 1

            # 6. Dynamic Telethon TL attribute extraction + Multi-Select (OR within attr, AND across attrs)
            from types import SimpleNamespace
            from app.modules.marketplaces.adapters.telegram_native import parse_tl_star_gift_to_listing

            class _FakeTL:
                def __init__(self, name, **kw):
                    self._n = name
                    for k, v in kw.items():
                        setattr(self, k, v)
                def __repr__(self):
                    return self._n

            def _make_tl(cls_name, **kw):
                return type(cls_name, (), kw)()

            sticker_doc = _make_tl(
                "Document",
                id=777001,
                attributes=[_make_tl("DocumentAttributeSticker", alt="🐸")],
            )
            pattern_doc = _make_tl(
                "Document",
                id=888001,
                attributes=[_make_tl("DocumentAttributeSticker", alt="👑")],
            )
            tl_gift = _make_tl(
                "StarGiftUnique",
                id=99001,
                gift_id=55501,
                title=f"MultiColA_{suffix}",
                slug=f"MultiColA-{suffix}-55",
                num=55,
                resale_ton_only=True,
                crafted=False,
                require_premium=True,
                burned=False,
                resell_amount=[_make_tl("StarsTonAmount", amount=80_000_000_000)],
                attributes=[
                    _make_tl("StarGiftAttributeModel", name="ModelX", document=sticker_doc, rarity=_make_tl("StarGiftAttributeRarity", permille=20)),
                    _make_tl("StarGiftAttributeBackdrop", name="Rosewood", backdrop_id=12, center_color=0x6B2D3C, edge_color=0x3B101C, pattern_color=0xFFFFFF, text_color=0xFFFFFF, rarity=None),
                    _make_tl("StarGiftAttributePattern", name="Crown", document=pattern_doc, rarity=None),
                ],
            )
            tl_dto, _ = parse_tl_star_gift_to_listing(tl_gift, observed_at=now, market_name=src_tg.code)
            assert tl_dto is not None
            assert tl_dto.telegram_gift_id == 55501
            assert tl_dto.telegram_emoji == "🐸"
            l_tl, _ = upsert_listing_with_observation(isolated_pg, source=src_tg, dto=tl_dto, ingestion_run_id=run2.id)

            tl_gift_b = _make_tl(
                "StarGiftUnique",
                id=99002,
                gift_id=55502,
                title=f"MultiColB_{suffix}",
                slug=f"MultiColB-{suffix}-56",
                num=56,
                resale_ton_only=True,
                crafted=False,
                burned=False,
                resell_amount=[_make_tl("StarsTonAmount", amount=70_000_000_000)],
                attributes=[
                    _make_tl("StarGiftAttributeModel", name="ModelY", document=sticker_doc, rarity=None),
                    _make_tl("StarGiftAttributeBackdrop", name="Rosewood", backdrop_id=12, center_color=0x6B2D3C, edge_color=0x3B101C, pattern_color=0xFFFFFF, text_color=0xFFFFFF, rarity=None),
                    _make_tl("StarGiftAttributePattern", name="Crown", document=pattern_doc, rarity=None),
                ],
            )
            tl_dto_b, _ = parse_tl_star_gift_to_listing(tl_gift_b, observed_at=now, market_name=src_tg.code)
            assert tl_dto_b is not None
            l_tl_b, _ = upsert_listing_with_observation(isolated_pg, source=src_tg, dto=tl_dto_b, ingestion_run_id=run2.id)
            isolated_pg.flush()

            col_a_id = l_tl.gift_identity.collection_id
            col_b_id = l_tl_b.gift_identity.collection_id
            assert l_tl.gift_identity.collection.telegram_emoji == "🐸"

            ms_cat = client.get(
                f"/api/v1/opportunities/gift-catalog?source_code={src_tg.code}&collection_ids={col_a_id},{col_b_id}",
                headers=hdr,
            )
            assert ms_cat.status_code == 200
            ms_body = ms_cat.json()
            attr_keys = [g["key"] for g in ms_body["attributes"]]
            assert "Model" in attr_keys and "Backdrop" in attr_keys and "Pattern" in attr_keys
            assert "resale_ton_only" in attr_keys
            backdrop_grp = next(g for g in ms_body["attributes"] if g["key"] == "Backdrop")
            assert backdrop_grp["options"][0]["center_color"] == "#6b2d3c"

            ms_rule_resp = client.post(
                "/api/v1/opportunities/rules",
                json={
                    "name": f"MultiRule_{suffix}",
                    "collection_ids": [col_a_id, col_b_id],
                    "attribute_filters": {
                        "Model": ["ModelX", "ModelY"],
                        "Backdrop": ["Rosewood"],
                    },
                    "currency": "TON",
                    "max_buy_price": "95.00",
                    "allowed_account_ids": [acc.id],
                },
                headers=hdr,
            )
            assert ms_rule_resp.status_code == 201
            ms_rule_body = ms_rule_resp.json()
            assert ms_rule_body["collection_ids"] == [col_a_id, col_b_id]
            assert ms_rule_body["attribute_filters"] == {"Model": ["ModelX", "ModelY"], "Backdrop": ["Rosewood"]}

            # Verify OR-within-attr / AND-across-attrs matching on both listings
            from app.modules.rules.models import BuyRule as BuyRuleModel

            ms_rule_obj = isolated_pg.get(BuyRuleModel, ms_rule_body["id"])
            assert ms_rule_obj is not None
            assert svc._matches_rule_attributes(ms_rule_obj, l_tl) is True
            assert svc._matches_rule_attributes(ms_rule_obj, l_tl_b) is True
            assert svc._matches_rule_attributes(ms_rule_obj, l1) is False
    finally:
        app.dependency_overrides.pop(get_db, None)
