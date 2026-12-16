"""Telegram Native Resale adapter contract (MTProto user-session required for live)."""

from decimal import Decimal
from typing import Any

from app.modules.marketplaces.contracts import (
    GiftIdentity,
    IntegrationNotApprovedError,
    IntegrationStatus,
    MarketListingDTO,
    MarketplaceReadAdapter,
    PriceObservationDTO,
    parse_observed_at,
)


class TelegramNativeAdapter(MarketplaceReadAdapter):
    """Adapter contract for Telegram Native Resale Marketplace (MTProto).

    Note:
    - Bot API (`getAvailableGifts`) only exposes catalog/sendable gifts, NOT resale listings.
    - Resale listings (`payments.getResaleStarGifts`) require an authorized MTProto user session.
    """

    market_name = "telegram_native"
    integration_status = IntegrationStatus.NEEDS_APPROVAL

    def __init__(self, mtproto_transport: Any | None = None) -> None:
        self._transport = mtproto_transport

    def fetch_listings(self, collection: str) -> list[MarketListingDTO]:
        if self._transport is None:
            raise IntegrationNotApprovedError(
                "Telegram MTProto session transport is not configured in Phase 02 POC."
            )
        payload = self._transport.get_resale_star_gifts(collection=collection)
        return self.parse_resale_payload(payload)

    def fetch_floor_prices(self, collection: str) -> list[PriceObservationDTO]:
        listings = self.fetch_listings(collection)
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
        """Parse normalized payments.getResaleStarGifts response into MarketListingDTOs."""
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
