"""GiftSniper backup data adapter contract (read-only aggregator)."""

from decimal import Decimal
from typing import Any

import httpx

from app.modules.marketplaces.contracts import (
    GiftIdentity,
    IntegrationNotApprovedError,
    IntegrationStatus,
    MarketListingDTO,
    MarketplaceReadAdapter,
    PriceObservationDTO,
    parse_observed_at,
)


class GiftSniperAdapter(MarketplaceReadAdapter):
    """Read-only adapter for GiftSniper aggregated floor/listing data.

    Requires an API key/subscription (unauthenticated calls return HTTP 401).
    """

    market_name = "giftsniper"
    integration_status = IntegrationStatus.NEEDS_APPROVAL

    def __init__(
        self,
        base_url: str = "https://giftsniper.com",
        api_key: str | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._client = http_client

    def _get_client_and_headers(self) -> tuple[httpx.Client, dict[str, str]]:
        if not self._api_key or self._client is None:
            raise IntegrationNotApprovedError(
                "GiftSniper requires an API key and configured client."
            )
        return self._client, {"Authorization": f"Bearer {self._api_key}"}

    def fetch_listings(self, collection: str) -> list[MarketListingDTO]:
        # GiftSniper is evaluated primarily as a floor/analytics backup source.
        return []

    def fetch_floor_prices(self, collection: str) -> list[PriceObservationDTO]:
        client, headers = self._get_client_and_headers()
        response = client.get(
            f"{self._base_url}/api/v1/floors",
            params={"coll": collection},
            headers=headers,
        )
        response.raise_for_status()
        payload: dict[str, Any] = response.json()
        return self.parse_floors_payload(payload)

    @classmethod
    def parse_floors_payload(cls, payload: dict[str, Any]) -> list[PriceObservationDTO]:
        """Parse a GiftSniper floors payload into PriceObservationDTOs."""
        rows = payload.get("floors", [])
        observations: list[PriceObservationDTO] = []
        for row in rows:
            observations.append(
                PriceObservationDTO(
                    market=cls.market_name,
                    gift=GiftIdentity(
                        collection=str(row["collection"]),
                        model=row.get("model"),
                        backdrop=row.get("backdrop"),
                        symbol=row.get("symbol"),
                    ),
                    price=Decimal(str(row["floor_price"])),
                    currency=str(row.get("currency", "TON")),
                    observed_at=parse_observed_at(row.get("updated_at")),
                    source_type="floor",
                    is_test_mock=bool(row.get("is_test_mock", False)),
                )
            )
        return observations
