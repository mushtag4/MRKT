"""Repository functions for persisting collections, gift identities, listings, and price history."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import re
from typing import Literal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.modules.gifts.models import GiftCollection, GiftIdentityModel
from app.modules.listings.models import MarketListing
from app.modules.marketplaces.contracts import (
    GiftIdentity,
    ListingStatus,
    MarketListingDTO,
)
from app.modules.marketplaces.models import MarketDataSource
from app.modules.pricing.models import PriceObservation


def _slugify(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    if not cleaned:
        raise ValueError(f"Cannot derive valid slug from {value!r}")
    return cleaned


def get_or_create_collection(db: Session, name: str) -> GiftCollection:
    """Fetch existing collection by canonical slug or create a new one."""
    slug = _slugify(name)
    existing = db.scalar(select(GiftCollection).where(GiftCollection.slug == slug))
    if existing is not None:
        return existing

    collection = GiftCollection(slug=slug, name=name.strip())
    db.add(collection)
    db.flush()
    return collection


def get_or_create_gift_identity(
    db: Session,
    gift: GiftIdentity,
) -> GiftIdentityModel:
    """Fetch or create an exact GiftIdentityModel (Collection + Model + Backdrop + Symbol)."""
    collection = get_or_create_collection(db, gift.collection)
    stmt = select(GiftIdentityModel).where(
        GiftIdentityModel.collection_id == collection.id,
        GiftIdentityModel.model.is_(None)
        if gift.model is None
        else GiftIdentityModel.model == gift.model,
        GiftIdentityModel.backdrop.is_(None)
        if gift.backdrop is None
        else GiftIdentityModel.backdrop == gift.backdrop,
        GiftIdentityModel.symbol.is_(None)
        if gift.symbol is None
        else GiftIdentityModel.symbol == gift.symbol,
    )
    existing = db.scalar(stmt)
    if existing is not None:
        return existing

    identity = GiftIdentityModel(
        collection_id=collection.id,
        model=gift.model,
        backdrop=gift.backdrop,
        symbol=gift.symbol,
    )
    db.add(identity)
    db.flush()
    return identity


@dataclass(frozen=True, slots=True)
class UpsertListingResult:
    """Detailed outcome of upserting a MarketListing and optional PriceObservation."""

    listing: MarketListing
    observation: PriceObservation | None
    outcome: Literal["created", "updated", "unchanged", "ignored_stale"]


def upsert_listing_detailed(
    db: Session,
    source: MarketDataSource,
    dto: MarketListingDTO,
    ingestion_run_id: int | None = None,
) -> UpsertListingResult:
    """Upsert MarketListing by (source_id, external_listing_id) with detailed outcome.

    Observation policy:
    - New listing -> always records an initial PriceObservation.
    - Existing listing -> ignores out-of-order older observed_at; records a new
      PriceObservation ONLY when price, currency, or status changes.
    """
    identity = get_or_create_gift_identity(db, dto.gift)
    if dto.telegram_gift_id is not None and identity.collection.telegram_gift_id != dto.telegram_gift_id:
        identity.collection.telegram_gift_id = dto.telegram_gift_id
    if dto.telegram_emoji and identity.collection.telegram_emoji != dto.telegram_emoji:
        identity.collection.telegram_emoji = dto.telegram_emoji
    attrs_json = json.dumps(dto.raw_attributes, ensure_ascii=False) if dto.raw_attributes is not None else None

    listing = db.scalar(
        select(MarketListing).where(
            MarketListing.source_id == source.id,
            MarketListing.external_listing_id == dto.listing_id,
        )
    )
    if listing is None:
        listing = MarketListing(
            source_id=source.id,
            external_listing_id=dto.listing_id,
            gift_identity_id=identity.id,
            gift_number=dto.gift.gift_number,
            price=dto.price,
            currency=dto.currency,
            fees=dto.fees,
            status=dto.status.value,
            observed_at=dto.observed_at,
            expires_at=dto.expires_at,
            last_ingestion_run_id=ingestion_run_id,
            is_test_mock=dto.is_test_mock,
            telegram_attributes_json=attrs_json,
        )
        db.add(listing)
        db.flush()
        outcome: Literal["created", "updated", "unchanged", "ignored_stale"] = "created"
        should_record_observation = True
    else:
        if listing.is_test_mock != dto.is_test_mock:
            raise ValueError(
                "Cannot mix MOCK and LIVE data on the same listing record "
                f"({source.code}:{dto.listing_id})."
            )
        if dto.observed_at < listing.observed_at:
            return UpsertListingResult(
                listing=listing,
                observation=None,
                outcome="ignored_stale",
            )

        should_record_observation = (
            listing.price != dto.price
            or listing.currency != dto.currency
            or listing.status != dto.status.value
        )
        has_any_field_change = (
            should_record_observation
            or listing.fees != dto.fees
            or listing.expires_at != dto.expires_at
            or listing.observed_at != dto.observed_at
            or listing.gift_identity_id != identity.id
            or listing.gift_number != dto.gift.gift_number
        )
        listing.gift_identity_id = identity.id
        listing.gift_number = dto.gift.gift_number
        listing.price = dto.price
        listing.currency = dto.currency
        listing.fees = dto.fees
        listing.status = dto.status.value
        listing.observed_at = dto.observed_at
        listing.expires_at = dto.expires_at
        listing.last_ingestion_run_id = ingestion_run_id
        listing.is_test_mock = dto.is_test_mock
        if attrs_json is not None:
            listing.telegram_attributes_json = attrs_json
        db.flush()
        outcome = "updated" if has_any_field_change else "unchanged"

    if not should_record_observation:
        return UpsertListingResult(listing=listing, observation=None, outcome=outcome)

    observation = PriceObservation(
        source_id=source.id,
        gift_identity_id=identity.id,
        listing_id=listing.id,
        ingestion_run_id=ingestion_run_id,
        price=dto.price,
        currency=dto.currency,
        source_type="resale_listing",
        observed_at=dto.observed_at,
        is_test_mock=dto.is_test_mock,
    )
    db.add(observation)
    db.flush()
    return UpsertListingResult(listing=listing, observation=observation, outcome=outcome)


def upsert_listing_with_observation(
    db: Session,
    source: MarketDataSource,
    dto: MarketListingDTO,
    ingestion_run_id: int | None = None,
) -> tuple[MarketListing, PriceObservation | None]:
    """Backward-compatible wrapper returning (listing, observation)."""
    result = upsert_listing_detailed(
        db=db,
        source=source,
        dto=dto,
        ingestion_run_id=ingestion_run_id,
    )
    return result.listing, result.observation


def list_fresh_active_listings(
    db: Session,
    gift_identity_id: int,
    ttl_seconds: int,
    now: datetime | None = None,
    include_test_mock: bool = False,
) -> list[MarketListing]:
    """Return non-stale, non-expired ACTIVE listings for a gift identity."""
    ref = now or datetime.now(timezone.utc)
    cutoff = ref - timedelta(seconds=ttl_seconds)

    conditions = [
        MarketListing.gift_identity_id == gift_identity_id,
        MarketListing.status == ListingStatus.ACTIVE.value,
        MarketListing.observed_at >= cutoff,
        or_(MarketListing.expires_at.is_(None), MarketListing.expires_at > ref),
    ]
    if not include_test_mock:
        conditions.append(MarketListing.is_test_mock.is_(False))

    stmt = (
        select(MarketListing)
        .where(and_(*conditions))
        .order_by(MarketListing.price.asc())
    )
    return list(db.scalars(stmt).all())
