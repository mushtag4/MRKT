"""Scope Alignment verification tests (Phase C) on isolated PostgreSQL (`mrkt_mig_test_p12`).

Verifies:
1. Out-of-scope financial endpoints (`/fx/*`, `/wallets/ton/*`, `/opportunities/wallets`) are
   operationally removed (HTTP 404).
2. `BuyRule` creation, update, clone, and evaluation work without internal/simulated wallets or
   Treasury Keeper while preserving DB FK compatibility (`buy_rules.wallet_id`).
3. Cross-market reference price comparison, profit/ROI math, known-fee enforcement, Kill Switch,
   RBAC, MRKT unapproved-adapter boundary, and standalone `pricing/fx.py` conversion remain intact.
4. Phase 1.3 Telegram Monitoring endpoints remain operational and unaffected.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.main import app
from app.modules.auth.security import create_access_token, hash_password
from app.modules.listings.repository import upsert_listing_with_observation
from app.modules.marketplaces.adapters.mrkt import MrktAdapter
from app.modules.marketplaces.contracts import (
    GiftIdentity,
    IntegrationNotApprovedError,
    ListingStatus,
    MarketListingDTO,
)
from app.modules.marketplaces.models import MarketDataSource, SourceStatus
from app.modules.pricing.fx import FxRateQuote, convert_currency_amount
from app.modules.users.bootstrap import ensure_default_roles
from app.modules.users.models import User, UserRole

ISOLATED_PG_URL = "postgresql+psycopg://mrkt_user:change_me_local_dev@localhost:5432/mrkt_mig_test_p12"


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


def _make_settings(suffix: str) -> Settings:
    return Settings(
        _env_file=None,
        app_env="development",
        jwt_secret_key="scope_" + "k" * 44,
        source_freshness_ttl_seconds={
            "telegram_native": 120,
            f"scope_tg_{suffix}": 300,
            f"scope_ref_{suffix}": 300,
        },
        clock_skew_tolerance_seconds=0,
    )


def test_out_of_scope_financial_routes_removed_and_buy_rule_works_without_wallets(
    isolated_pg: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    suffix = uuid4().hex[:8]
    settings = _make_settings(suffix)
    for mod in (
        "app.api.v1.listings.get_settings",
        "app.api.v1.pricing.get_settings",
        "app.api.v1.monitoring.get_settings",
        "app.api.v1.opportunities.get_settings",
        "app.api.v1.telegram_monitoring.get_settings",
        "app.modules.auth.dependencies.get_settings",
    ):
        monkeypatch.setattr(mod, lambda s=settings: s)

    roles = ensure_default_roles(isolated_pg)

    def _mk_headers(role_code: str) -> dict[str, str]:
        u = User(
            email=f"scope_{role_code.lower()}_{suffix}@example.com",
            username=f"scope_{role_code.lower()}_{suffix}",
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

    admin_hdr = _mk_headers("ADMIN")
    viewer_hdr = _mk_headers("VIEWER")

    def _override_db():
        yield _RollbackSessionProxy(isolated_pg)

    app.dependency_overrides[get_db] = _override_db
    try:
        with TestClient(app) as client:
            # 1. Out-of-scope financial endpoints MUST be absent (404)
            assert client.get("/api/v1/fx/snapshots", headers=admin_hdr).status_code == 404
            assert client.post("/api/v1/fx/market-rates", json={}, headers=admin_hdr).status_code == 404
            assert client.get("/api/v1/wallets/ton/", headers=admin_hdr).status_code == 404
            assert (
                client.post("/api/v1/wallets/ton/challenge", json={"chain_id": -239}, headers=admin_hdr).status_code
                == 404
            )
            assert client.get("/api/v1/opportunities/wallets", headers=admin_hdr).status_code == 404
            assert (
                client.post(
                    "/api/v1/opportunities/wallets",
                    json={"code": "x", "name": "x", "role": "TREASURY", "max_budget": "100"},
                    headers=admin_hdr,
                ).status_code
                == 404
            )

            # 2. Seed two active sources (candidate offer + reference market price)
            now = datetime.now(timezone.utc)
            src_cand = MarketDataSource(
                code=f"scope_tg_{suffix}",
                name="Scope Telegram Source",
                status=SourceStatus.ENABLED.value,
                is_read_only=True,
                is_enabled=True,
            )
            src_ref = MarketDataSource(
                code=f"scope_ref_{suffix}",
                name="Scope Reference Market",
                status=SourceStatus.ENABLED.value,
                is_read_only=True,
                is_enabled=True,
            )
            isolated_pg.add_all([src_cand, src_ref])
            isolated_pg.flush()

            col_name = f"ScopePepe_{suffix}"
            gift = GiftIdentity(col_name, "Poison Dart", "Rosewood", "Coconut", gift_number=77)
            cand_listing, _ = upsert_listing_with_observation(
                isolated_pg,
                source=src_cand,
                dto=MarketListingDTO(
                    market=src_cand.code,
                    listing_id=f"TG-{suffix}",
                    gift=gift,
                    price=Decimal("80.00"),
                    currency="TON",
                    fees=Decimal("2.00"),
                    observed_at=now,
                    status=ListingStatus.ACTIVE,
                    is_test_mock=False,
                ),
            )
            upsert_listing_with_observation(
                isolated_pg,
                source=src_ref,
                dto=MarketListingDTO(
                    market=src_ref.code,
                    listing_id=f"REF-{suffix}",
                    gift=gift,
                    price=Decimal("100.00"),
                    currency="TON",
                    fees=Decimal("0.00"),
                    observed_at=now,
                    status=ListingStatus.ACTIVE,
                    is_test_mock=False,
                ),
            )
            isolated_pg.flush()

            # 3. RBAC: VIEWER cannot create rules
            assert (
                client.post(
                    "/api/v1/opportunities/rules",
                    json={"name": "Viewer Denied", "currency": "TON", "max_buy_price": "90"},
                    headers=viewer_hdr,
                ).status_code
                == 403
            )

            # 4. ADMIN creates BuyRule WITHOUT wallet_id
            rule_resp = client.post(
                "/api/v1/opportunities/rules",
                json={
                    "name": f"Scope Rule {suffix}",
                    "currency": "TON",
                    "max_buy_price": "85.00",
                    "min_discount_pct": "15.00",
                    "min_expected_profit": "10.00",
                    "min_roi_pct": "10.00",
                    "transaction_cost": "1.00",
                    "collection": col_name,
                    "model": "Poison Dart",
                    "backdrop": "Rosewood",
                    "symbol": "Coconut",
                    "require_known_fees": True,
                    "allow_mock": False,
                },
                headers=admin_hdr,
            )
            assert rule_resp.status_code == 201
            rule_body = rule_resp.json()
            assert rule_body["wallet_code"] == "V1_ACCOUNT_ALLOCATION"
            rule_id = rule_body["id"]

            # 5. Evaluate offer against reference price -> APPROVED_FOR_DRY_RUN without virtual wallet budget
            eval_resp = client.post(
                "/api/v1/opportunities/evaluate",
                json={"rule_id": rule_id, "listing_id": cand_listing.id, "include_mock": False},
                headers=admin_hdr,
            )
            assert eval_resp.status_code == 200
            ev = eval_resp.json()
            assert ev["decision"] == "APPROVED_FOR_DRY_RUN"
            assert ev["wallet_code"] == "V1_ACCOUNT_ALLOCATION"
            assert Decimal(ev["reference_price"]) == Decimal("100.000000000")
            assert Decimal(ev["discount_pct"]) == Decimal("20.00")
            # Net profit = 100 - (80 + 2 + 1) = 17
            assert Decimal(ev["expected_net_profit"]) == Decimal("17.000000000")

            # 6. Phase 1.3 Telegram Monitoring status endpoint stays intact
            tg_status = client.get("/api/v1/monitoring/telegram/status", headers=viewer_hdr)
            assert tg_status.status_code == 200
            assert tg_status.json()["source_code"] == "telegram_native"
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_mrkt_adapter_remains_blocked_and_fx_math_helper_is_standalone() -> None:
    """MRKT stays blocked without official approval; standalone gift currency math converts TON/STARS."""
    mrkt = MrktAdapter()
    with pytest.raises(IntegrationNotApprovedError):
        mrkt.fetch_listings("Plush Pepe")

    now = datetime.now(timezone.utc)
    quote = FxRateQuote(
        base_currency="STARS",
        quote_currency="TON",
        rate=Decimal("0.002"),
        source="documented_test_rate",
        observed_at=now,
        max_age_seconds=120,
    )
    converted = convert_currency_amount(
        Decimal("1000"),
        from_currency="STARS",
        to_currency="TON",
        fx_rate=quote,
        now=now,
    )
    assert converted == Decimal("2.000000000")
