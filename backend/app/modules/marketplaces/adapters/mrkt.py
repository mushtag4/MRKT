"""MRKT marketplace adapter contract (NEEDS_APPROVAL — no public official API)."""

from decimal import Decimal
from typing import Any

import httpx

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


class MrktAdapter(MarketplaceReadAdapter):
    """Adapter for MRKT marketplace.

    Official public API access is not yet proven/approved.
    Live calls are blocked until official authorization is provided;
    an injected httpx.Client (e.g., MockTransport) may be used in unit tests.
    """

    market_name = "mrkt"
    integration_status = IntegrationStatus.NEEDS_APPROVAL

    def __init__(
        self,
        base_url: str = "https://tgmrkt.io",
        http_client: httpx.Client | None = None,
        approved: bool = False,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._client = http_client
        self._approved = approved

    def _require_approved(self) -> httpx.Client:
        if not self._approved or self._client is None:
            raise IntegrationNotApprovedError(
                "MRKT official API access is not approved; live calls are disabled."
            )
        return self._client

    def fetch_listings(self, collection: str) -> list[MarketListingDTO]:
        client = self._require_approved()
        response = client.get(f"{self._base_url}/api/v1/listings", params={"collection": collection})
        response.raise_for_status()
        payload: dict[str, Any] = response.json()
        return self.parse_listings_payload(payload)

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
                source_type="listing_min",
                is_test_mock=cheapest.is_test_mock,
            )
        ]

    @classmethod
    def parse_listings_payload(cls, payload: dict[str, Any]) -> list[MarketListingDTO]:
        """Parse a normalized MRKT-style listings payload into MarketListingDTOs."""
        items = payload.get("items", [])
        results: list[MarketListingDTO] = []
        for raw in items:
            expires_raw = raw.get("expires_at")
            status_raw = raw.get("status", ListingStatus.ACTIVE.value)
            fees_raw = raw.get("fees")
            results.append(
                MarketListingDTO(
                    market=cls.market_name,
                    listing_id=str(raw["listing_id"]),
                    gift=GiftIdentity(
                        collection=str(raw["collection"]),
                        model=raw.get("model"),
                        backdrop=raw.get("backdrop"),
                        symbol=raw.get("symbol"),
                        gift_number=raw.get("gift_number"),
                    ),
                    price=Decimal(str(raw["price"])),
                    currency=str(raw["currency"]),
                    observed_at=parse_observed_at(raw.get("observed_at")),
                    status=ListingStatus(status_raw),
                    fees=Decimal(str(fees_raw)) if fees_raw is not None else None,
                    expires_at=parse_observed_at(expires_raw) if expires_raw else None,
                    is_test_mock=bool(raw.get("is_test_mock", False)),
                )
            )
        return results
