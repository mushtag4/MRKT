"""Telegram Native Resale adapter (official MTProto `payments.getResaleStarGifts`).

Read-only ONLY:
- Bot API (`getAvailableGifts`) only exposes catalog/sendable gifts, NOT resale listings.
- Resale listings (`payments.getResaleStarGifts`) require an authorized MTProto user session.
- Supports both real Telethon TL objects (`payments.ResaleStarGifts` / `StarGiftUnique`)
  and legacy normalized dictionaries for backward-compatible unit tests.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from app.modules.marketplaces.contracts import (
    GiftIdentity,
    IntegrationNotApprovedError,
    IntegrationStatus,
    ListingStatus,
    MarketListingDTO,
    MarketplaceReadAdapter,
    PriceObservationDTO,
    parse_observed_at,
)

NANOSCALE = Decimal("1000000000")


@dataclass(frozen=True, slots=True)
class TelegramResaleBatch:
    """Normalized batch returned from a real TL `payments.ResaleStarGifts` response."""

    listings: list[MarketListingDTO]
    raw_records: list[dict[str, Any]] = field(default_factory=list)
    skipped_count: int = 0
    total_count: int | None = None
    next_offset: str | None = None
    observed_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


def parse_tl_resell_amounts(resell_amount: Any) -> list[tuple[Decimal, str]]:
    """Convert Telegram `Vector<StarsAmount>` into exact Decimal `(amount, currency)` pairs.

    Exact official TL semantics (core.telegram.org / Layer 233):
    - `StarsAmount(amount, nanos)` -> `Decimal(amount) + Decimal(nanos) / 1e9`, currency `STARS`
    - `StarsTonAmount(amount)` -> `Decimal(amount) / 1e9`, currency `TON`
    """
    if not resell_amount:
        return []
    parsed: list[tuple[Decimal, str]] = []
    for item in resell_amount:
        cls_name = type(item).__name__
        raw_amount = getattr(item, "amount", None)
        if raw_amount is None:
            continue
        if cls_name == "StarsTonAmount":
            value = Decimal(int(raw_amount)) / NANOSCALE
            if value > Decimal("0"):
                parsed.append((value, "TON"))
        elif cls_name == "StarsAmount":
            raw_nanos = getattr(item, "nanos", 0) or 0
            value = Decimal(int(raw_amount)) + (Decimal(int(raw_nanos)) / NANOSCALE)
            if value > Decimal("0"):
                parsed.append((value, "STARS"))
    return parsed


def parse_tl_gift_attributes(attributes: Any) -> dict[str, str | None]:
    """Extract canonical Model / Backdrop / Pattern(Symbol) names from `StarGiftAttribute` list.

    Missing attributes strictly stay `None` — never fabricated.
    """
    model: str | None = None
    backdrop: str | None = None
    symbol: str | None = None
    if not attributes:
        return {"model": None, "backdrop": None, "symbol": None}

    for attr in attributes:
        cls_name = type(attr).__name__
        name = getattr(attr, "name", None)
        if not isinstance(name, str) or not name.strip():
            continue
        clean = name.strip()
        if cls_name == "StarGiftAttributeModel":
            model = clean
        elif cls_name == "StarGiftAttributeBackdrop":
            backdrop = clean
        elif cls_name == "StarGiftAttributePattern":
            symbol = clean
    return {"model": model, "backdrop": backdrop, "symbol": symbol}


def _select_resale_price(
    amounts: list[tuple[Decimal, str]],
    *,
    resale_ton_only: bool,
    currency_preference: str | None = None,
) -> tuple[Decimal, str] | None:
    if not amounts:
        return None
    if currency_preference:
        pref = currency_preference.strip().upper()
        for price, currency in amounts:
            if currency == pref:
                return price, currency
    if resale_ton_only:
        for price, currency in amounts:
            if currency == "TON":
                return price, currency
    return amounts[0]


def parse_tl_star_gift_to_listing(
    gift: Any,
    *,
    observed_at: datetime | None = None,
    currency_preference: str | None = None,
    market_name: str = "telegram_native",
) -> tuple[MarketListingDTO | None, dict[str, Any]]:
    """Map one real Telethon `StarGiftUnique` into `(MarketListingDTO | None, raw_metadata)`.

    Does NOT include owner PII (`owner_id`, `owner_name`, `owner_address`) in `raw_metadata`.
    """
    obs_utc = observed_at or datetime.now(timezone.utc)
    if obs_utc.tzinfo is None:
        obs_utc = obs_utc.replace(tzinfo=timezone.utc)

    cls_name = type(gift).__name__
    if cls_name != "StarGiftUnique":
        return None, {"tl_type": cls_name, "skipped_reason": "not_star_gift_unique"}

    raw_id = getattr(gift, "id", None)
    raw_gift_id = getattr(gift, "gift_id", None)
    title = getattr(gift, "title", None)
    slug = getattr(gift, "slug", None)
    num = getattr(gift, "num", None)
    burned = bool(getattr(gift, "burned", False))
    crafted = bool(getattr(gift, "crafted", False))
    resale_ton_only = bool(getattr(gift, "resale_ton_only", False))

    attrs = parse_tl_gift_attributes(getattr(gift, "attributes", None))
    amounts = parse_tl_resell_amounts(getattr(gift, "resell_amount", None))

    raw_metadata: dict[str, Any] = {
        "tl_type": cls_name,
        "id": raw_id,
        "gift_id": raw_gift_id,
        "title": title,
        "slug": slug,
        "num": num,
        "model": attrs["model"],
        "backdrop": attrs["backdrop"],
        "symbol": attrs["symbol"],
        "resale_ton_only": resale_ton_only,
        "burned": burned,
        "crafted": crafted,
        "availability_issued": getattr(gift, "availability_issued", None),
        "availability_total": getattr(gift, "availability_total", None),
        "available_amounts": [
            {"price": str(price), "currency": currency} for price, currency in amounts
        ],
        "offer_min_stars": getattr(gift, "offer_min_stars", None),
        "value_amount": getattr(gift, "value_amount", None),
        "value_currency": getattr(gift, "value_currency", None),
        "value_usd_amount": getattr(gift, "value_usd_amount", None),
        "observed_at": obs_utc.isoformat(),
    }

    listing_id = str(slug).strip() if isinstance(slug, str) and slug.strip() else str(raw_id or "")
    collection = str(title).strip() if isinstance(title, str) and title.strip() else ""
    if not listing_id or not collection:
        raw_metadata["skipped_reason"] = "missing_identity_fields"
        return None, raw_metadata

    selected = _select_resale_price(
        amounts,
        resale_ton_only=resale_ton_only,
        currency_preference=currency_preference,
    )
    if selected is None:
        raw_metadata["skipped_reason"] = "no_positive_resell_amount"
        return None, raw_metadata

    price, currency = selected
    status = ListingStatus.UNAVAILABLE if burned else ListingStatus.ACTIVE
    raw_metadata["selected_price"] = str(price)
    raw_metadata["selected_currency"] = currency
    raw_metadata["status"] = status.value

    dto = MarketListingDTO(
        market=market_name,
        listing_id=listing_id,
        gift=GiftIdentity(
            collection=collection,
            model=attrs["model"],
            backdrop=attrs["backdrop"],
            symbol=attrs["symbol"],
            gift_number=int(num) if isinstance(num, int) and not isinstance(num, bool) else None,
        ),
        price=price,
        currency=currency,
        observed_at=obs_utc,
        status=status,
        is_test_mock=False,
    )
    return dto, raw_metadata


def parse_tl_resale_result(
    result: Any,
    *,
    observed_at: datetime | None = None,
    currency_preference: str | None = None,
    market_name: str = "telegram_native",
) -> TelegramResaleBatch:
    """Parse a real Telethon `payments.ResaleStarGifts` response into DTOs + raw metadata."""
    obs_utc = observed_at or datetime.now(timezone.utc)
    if obs_utc.tzinfo is None:
        obs_utc = obs_utc.replace(tzinfo=timezone.utc)

    gifts = getattr(result, "gifts", None) or []
    listings: list[MarketListingDTO] = []
    raw_records: list[dict[str, Any]] = []
    skipped = 0

    for gift in gifts:
        dto, raw_meta = parse_tl_star_gift_to_listing(
            gift,
            observed_at=obs_utc,
            currency_preference=currency_preference,
            market_name=market_name,
        )
        raw_records.append(raw_meta)
        if dto is None:
            skipped += 1
        else:
            listings.append(dto)

    return TelegramResaleBatch(
        listings=listings,
        raw_records=raw_records,
        skipped_count=skipped,
        total_count=getattr(result, "count", None),
        next_offset=getattr(result, "next_offset", None),
        observed_at=obs_utc,
    )


class TelegramNativeAdapter(MarketplaceReadAdapter):
    """Read-only adapter for Telegram Native Resale Marketplace (MTProto)."""

    market_name = "telegram_native"
    integration_status = IntegrationStatus.NEEDS_APPROVAL

    def __init__(
        self,
        mtproto_transport: Any | None = None,
        *,
        currency_preference: str | None = None,
        integration_status: IntegrationStatus = IntegrationStatus.NEEDS_APPROVAL,
    ) -> None:
        self._transport = mtproto_transport
        self._currency_preference = currency_preference
        self.integration_status = integration_status
        self.last_batch: TelegramResaleBatch | None = None

    def fetch_listings(self, collection: str) -> list[MarketListingDTO]:
        if self._transport is None:
            raise IntegrationNotApprovedError(
                "Telegram MTProto session transport is not configured."
            )
        payload = self._transport.get_resale_star_gifts(collection=collection)
        if isinstance(payload, dict):
            self.last_batch = None
            return self.parse_resale_payload(payload)
        batch = parse_tl_resale_result(
            payload,
            currency_preference=self._currency_preference,
            market_name=self.market_name,
        )
        self.last_batch = batch
        return batch.listings

    def fetch_floor_prices(self, collection: str) -> list[PriceObservationDTO]:
        listings = [item for item in self.fetch_listings(collection) if item.is_available()]
        if not listings:
            return []
        cheapest = min(listings, key=lambda item: item.price)
        return [
            PriceObservationDTO(
                market=self.market_name,
                gift=cheapest.gift,
                price=cheapest.price,
                currency=cheapest.currency,
                observed_at=cheapest.observed_at,
                source_type="resale_listing",
                is_test_mock=cheapest.is_test_mock,
            )
        ]

    @classmethod
    def parse_resale_payload(cls, payload: dict[str, Any]) -> list[MarketListingDTO]:
        """Legacy normalized dict parser (kept for backward-compatible unit tests)."""
        gifts = payload.get("gifts", [])
        results: list[MarketListingDTO] = []
        for raw in gifts:
            results.append(
                MarketListingDTO(
                    market=cls.market_name,
                    listing_id=str(raw["slug_or_id"]),
                    gift=GiftIdentity(
                        collection=str(raw["collection"]),
                        model=raw.get("model"),
                        backdrop=raw.get("backdrop"),
                        symbol=raw.get("symbol"),
                        gift_number=raw.get("num"),
                    ),
                    price=Decimal(str(raw["resale_amount"])),
                    currency=str(raw["currency"]),  # "STARS" or "TON"
                    observed_at=parse_observed_at(raw.get("observed_at")),
                    is_test_mock=bool(raw.get("is_test_mock", False)),
                )
            )
        return results
