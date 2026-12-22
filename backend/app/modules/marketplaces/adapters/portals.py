"""Read-only Portals Partner API adapter (GET-only, GRAM currency)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import time
from typing import Any

import httpx

from app.core.config import get_settings
from app.modules.marketplaces.contracts import (
    GiftIdentity,
    IntegrationStatus,
    ListingStatus,
    MarketListingDTO,
    MarketplaceReadAdapter,
    PriceObservationDTO,
    parse_observed_at,
)


class PortalsApiError(RuntimeError):
    """Raised when Portals Partner API returns an error or unreachable response."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code


class PortalsAuthError(PortalsApiError):
    """Raised for HTTP 401/403 authentication or subscription errors from Portals."""


class PortalsRateLimitError(PortalsApiError):
    """Raised when Portals returns HTTP 429 RATE_LIMITED."""

    def __init__(
        self,
        message: str = "Portals rate limit exceeded",
        *,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message, status_code=429, error_code="RATE_LIMITED")
        self.retry_after_seconds = retry_after_seconds


class PortalsAdapter(MarketplaceReadAdapter):
    """Official read-only Portals Partner API adapter (`GET` only, `GRAM` currency)."""

    market_name = "portals"
    integration_status = IntegrationStatus.READY

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout_seconds: float | None = None,
        page_limit: int | None = None,
        max_pages: int | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        settings = get_settings()
        self._api_key = api_key if api_key is not None else settings.portals_partner_api_key
        self._base_url = (base_url or settings.portals_base_url).rstrip("/")
        self._timeout = timeout_seconds or settings.portals_request_timeout_seconds
        self._page_limit = page_limit or settings.portals_page_limit
        self._max_pages = max_pages or settings.portals_max_pages
        self._client = http_client

    def _require_api_key(self) -> str:
        key = (self._api_key or "").strip()
        if not key:
            raise PortalsAuthError(
                "PORTALS_PARTNER_API_KEY is not configured.",
                status_code=401,
                error_code="PARTNER_KEY_MISSING",
            )
        return key

    def _get_json(self, path: str, *, params: dict[str, Any] | None = None) -> tuple[dict[str, Any], httpx.Headers]:
        """Execute a strictly read-only GET request against Portals Partner API."""
        token = self._require_api_key()
        headers = {"Authorization": f"partners {token}"}
        url = f"{self._base_url}/{path.lstrip('/')}"

        try:
            if self._client is not None:
                resp = self._client.get(url, params=params, headers=headers, timeout=self._timeout)
            else:
                with httpx.Client(timeout=self._timeout) as client:
                    resp = client.get(url, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise PortalsApiError(f"Portals connection error: {type(exc).__name__}") from exc

        if resp.status_code == 429:
            reset_raw = resp.headers.get("X-RateLimit-Reset") or resp.headers.get("Retry-After")
            retry_after: float | None = None
            if reset_raw:
                try:
                    retry_after = max(0.0, float(reset_raw))
                except ValueError:
                    retry_after = None
            raise PortalsRateLimitError(
                "Portals API rate limit exceeded (429 RATE_LIMITED).",
                retry_after_seconds=retry_after,
            )

        if resp.status_code in (401, 403):
            err_code = None
            err_msg = f"Portals auth/subscription error ({resp.status_code})"
            try:
                body = resp.json()
                if isinstance(body, dict):
                    err_code = body.get("code")
                    if body.get("message"):
                        err_msg = str(body["message"])
            except ValueError:
                pass
            raise PortalsAuthError(err_msg, status_code=resp.status_code, error_code=err_code)

        if resp.status_code >= 400:
            err_code = None
            err_msg = f"Portals HTTP {resp.status_code}"
            try:
                body = resp.json()
                if isinstance(body, dict):
                    err_code = body.get("code")
                    if body.get("message"):
                        err_msg = str(body["message"])
            except ValueError:
                pass
            raise PortalsApiError(err_msg, status_code=resp.status_code, error_code=err_code)

        try:
            payload = resp.json()
        except ValueError as exc:
            raise PortalsApiError("Portals returned invalid JSON.", status_code=resp.status_code) from exc
        if not isinstance(payload, dict):
            raise PortalsApiError("Portals returned unexpected JSON payload type.", status_code=resp.status_code)
        return payload, resp.headers

    def check_connection(self) -> dict[str, Any]:
        """Verify Portals Partner API connectivity via GET /partners/market/config."""
        payload, _ = self._get_json("/market/config")
        return payload

    def fetch_collections(self) -> list[dict[str, Any]]:
        """Fetch Portals collections via GET /partners/collections/preview."""
        payload, _ = self._get_json("/collections/preview")
        cols = payload.get("collections")
        return list(cols) if isinstance(cols, list) else []

    def resolve_collection_id(self, collection: str) -> str | None:
        """Resolve exact Portals collection UUID by name or short_name (case-insensitive)."""
        target = collection.strip().lower()
        if not target:
            return None
        for col in self.fetch_collections():
            name = str(col.get("name") or "").strip().lower()
            short_name = str(col.get("short_name") or "").strip().lower()
            if target in (name, short_name) and col.get("id"):
                return str(col["id"])
        return None

    def fetch_listings(
        self,
        collection: str,
        *,
        collection_id: str | None = None,
        status: str = "listed",
        limit: int | None = None,
        max_pages: int | None = None,
    ) -> list[MarketListingDTO]:
        """Fetch paginated listings from GET /partners/nfts/search preserving GRAM currency."""
        eff_limit = max(1, min(100, limit or self._page_limit))
        eff_max_pages = max(1, max_pages or self._max_pages)

        resolved_cid = collection_id
        if not resolved_cid and collection and collection.strip():
            resolved_cid = self.resolve_collection_id(collection)
            if resolved_cid is None:
                return []

        all_items: list[MarketListingDTO] = []
        seen_ids: set[str] = set()
        offset = 0

        for _ in range(eff_max_pages):
            params: dict[str, Any] = {
                "limit": eff_limit,
                "offset": offset,
                "sort_by": "listed_at desc",
            }
            if status:
                params["status"] = status
            if resolved_cid:
                params["collection_id"] = resolved_cid

            payload, headers = self._get_json("/nfts/search", params=params)
            parsed = self.parse_nfts_payload(payload, default_collection=collection)
            for item in parsed:
                if item.listing_id not in seen_ids:
                    seen_ids.add(item.listing_id)
                    all_items.append(item)

            raw_results = payload.get("results") or []
            total_count = payload.get("total_count")
            if not raw_results or len(raw_results) < eff_limit:
                break
            offset += len(raw_results)
            if isinstance(total_count, int) and offset >= total_count:
                break

            # Respect X-RateLimit-Remaining header gently before requesting next page
            rem = headers.get("X-RateLimit-Remaining")
            reset = headers.get("X-RateLimit-Reset")
            if rem is not None and rem.isdigit() and int(rem) == 0 and reset:
                try:
                    wait_s = min(5.0, max(0.1, float(reset)))
                    time.sleep(wait_s)
                except ValueError:
                    pass

        return all_items

    def fetch_floor_prices(self, collection: str) -> list[PriceObservationDTO]:
        """Return cheapest active listing floor price in original GRAM currency."""
        listings = [item for item in self.fetch_listings(collection) if item.status == ListingStatus.ACTIVE]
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
                is_test_mock=False,
            )
        ]

    @classmethod
    def parse_nfts_payload(
        cls,
        payload: dict[str, Any],
        *,
        default_collection: str | None = None,
    ) -> list[MarketListingDTO]:
        """Parse Portals GET /nfts/search response into MarketListingDTOs in GRAM."""
        results = payload.get("results")
        if not isinstance(results, list):
            return []

        dtos: list[MarketListingDTO] = []
        for raw in results:
            if not isinstance(raw, dict):
                continue
            ext_id = str(raw.get("id") or "").strip()
            col_name = str(raw.get("name") or default_collection or "").strip()
            price_raw = raw.get("price")
            if not ext_id or not col_name or price_raw is None:
                continue

            try:
                price_dec = Decimal(str(price_raw))
            except (InvalidOperation, ValueError):
                continue
            if price_dec <= Decimal("0"):
                continue

            raw_status = str(raw.get("status") or "").strip().lower()
            if raw_status == "listed":
                listing_status = ListingStatus.ACTIVE
            elif raw_status == "withdrawn":
                listing_status = ListingStatus.SOLD
            else:
                listing_status = ListingStatus.UNAVAILABLE

            model: str | None = None
            backdrop: str | None = None
            symbol: str | None = None
            raw_attrs: list[dict[str, object]] = []
            for attr in raw.get("attributes") or []:
                if not isinstance(attr, dict):
                    continue
                atype = str(attr.get("type") or attr.get("trait_type") or "").strip().lower()
                aval = str(attr.get("value") or "").strip()
                if not aval:
                    continue
                if atype == "model" and model is None:
                    model = aval
                elif atype == "backdrop" and backdrop is None:
                    backdrop = aval
                elif atype in {"symbol", "pattern"} and symbol is None:
                    symbol = aval
                raw_attrs.append(
                    {
                        "key": atype.capitalize() if atype else "Attribute",
                        "tl_type": f"PortalsAttribute{atype.capitalize()}" if atype else "PortalsAttribute",
                        "value": aval,
                        "rarity_permille": attr.get("rarity_per_mille"),
                    }
                )

            gift_num_raw = raw.get("external_collection_number")
            gift_number = int(gift_num_raw) if isinstance(gift_num_raw, int) and gift_num_raw > 0 else None
            observed_at = parse_observed_at(raw.get("listed_at") or raw.get("imported_at"))

            dtos.append(
                MarketListingDTO(
                    market=cls.market_name,
                    listing_id=ext_id,
                    gift=GiftIdentity(
                        collection=col_name,
                        model=model,
                        backdrop=backdrop,
                        symbol=symbol,
                        gift_number=gift_number,
                    ),
                    price=price_dec,
                    currency="GRAM",
                    observed_at=observed_at,
                    status=listing_status,
                    fees=None,
                    is_test_mock=False,
                    raw_attributes=raw_attrs or None,
                )
            )
        return dtos
