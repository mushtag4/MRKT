"""Dynamic Gift Catalog & Telegram Attribute Discovery Service (Multi-Select, Zero Hardcoding)."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.modules.gifts.models import GiftCollection, GiftIdentityModel
from app.modules.listings.models import MarketListing
from app.modules.marketplaces.contracts import ListingStatus
from app.modules.marketplaces.models import MarketDataSource, SourceStatus
from app.modules.marketplaces.policies import FreshnessStatus, classify_freshness, ensure_utc

ATTRIBUTE_DISPLAY_LABELS: dict[str, str] = {
    "Model": "Model (النموذج)",
    "Backdrop": "Backdrop (الخلفية)",
    "Pattern": "Pattern (الرمز)",
    "num": "num (رقم الهدية)",
    "resale_ton_only": "resale_ton_only (TON فقط)",
    "crafted": "crafted (مصنوعة)",
    "require_premium": "require_premium (تتطلب Premium)",
    "theme_available": "theme_available (ثيم متاح)",
    "OriginalDetails": "OriginalDetails (التفاصيل الأصلية)",
}


@dataclass(frozen=True, slots=True)
class CatalogCollectionOption:
    id: int
    slug: str
    name: str
    listing_count: int
    fresh_count: int = 0
    floor_price: Decimal | None = None
    floor_currency: str | None = None
    last_observed_at: datetime | None = None
    freshness_status: str | None = None
    telegram_gift_id: int | None = None
    telegram_emoji: str | None = None


@dataclass(frozen=True, slots=True)
class CatalogTraitOption:
    value: str
    listing_count: int
    floor_price: Decimal | None = None
    floor_currency: str | None = None


@dataclass(frozen=True, slots=True)
class CatalogGiftNumberOption:
    gift_number: int
    listing_id: int
    price: Decimal
    currency: str
    observed_at: datetime


@dataclass(frozen=True, slots=True)
class CatalogAttributeOption:
    value: str
    listing_count: int
    floor_price: Decimal | None = None
    floor_currency: str | None = None
    telegram_id: int | None = None
    emoji: str | None = None
    center_color: str | None = None
    edge_color: str | None = None
    pattern_color: str | None = None
    text_color: str | None = None
    rarity_permille: int | None = None


@dataclass(frozen=True, slots=True)
class CatalogAttributeGroup:
    key: str
    tl_type: str
    display_label: str
    supports_multi_select: bool
    options: list[CatalogAttributeOption] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class CatalogSummary:
    matching_count: int
    fresh_count: int
    floor_price: Decimal | None
    floor_currency: str | None
    price_source: str | None
    last_observed_at: datetime | None
    freshness_status: str | None
    missing_fields: list[str]


@dataclass(frozen=True, slots=True)
class GiftCatalogResult:
    source_code: str
    resolved_collection_id: int | None
    resolved_collection_name: str | None
    collections: list[CatalogCollectionOption]
    attributes: list[CatalogAttributeGroup]
    models: list[CatalogTraitOption]
    backdrops: list[CatalogTraitOption]
    symbols: list[CatalogTraitOption]
    gift_numbers: list[CatalogGiftNumberOption]
    summary: CatalogSummary


def extract_listing_attribute_entries(listing: MarketListing) -> list[dict[str, Any]]:
    """Return original Telegram attribute entries for a listing, with legacy DB fallback."""
    entries: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    if listing.telegram_attributes_json:
        try:
            parsed = json.loads(listing.telegram_attributes_json)
            if isinstance(parsed, list):
                for item in parsed:
                    if isinstance(item, dict) and item.get("key") and item.get("value") is not None:
                        key = str(item["key"])
                        seen_keys.add(key)
                        entries.append(item)
        except ValueError:
            pass

    ident = listing.gift_identity
    if ident is not None:
        if "Model" not in seen_keys and ident.model:
            entries.append({"key": "Model", "tl_type": "StarGiftAttributeModel", "value": ident.model})
            seen_keys.add("Model")
        if "Backdrop" not in seen_keys and ident.backdrop:
            entries.append({"key": "Backdrop", "tl_type": "StarGiftAttributeBackdrop", "value": ident.backdrop})
            seen_keys.add("Backdrop")
        if "Pattern" not in seen_keys and ident.symbol:
            entries.append({"key": "Pattern", "tl_type": "StarGiftAttributePattern", "value": ident.symbol})
            seen_keys.add("Pattern")
    if "num" not in seen_keys and listing.gift_number is not None:
        entries.append({"key": "num", "tl_type": "StarGiftUnique", "value": str(listing.gift_number)})

    return entries


def listing_matches_attribute_filters(
    listing: MarketListing,
    attribute_filters: Mapping[str, list[str]],
    *,
    exclude_key: str | None = None,
) -> bool:
    """Evaluate OR-within-attribute and AND-across-attributes against a real listing."""
    if not attribute_filters:
        return True
    entries = extract_listing_attribute_entries(listing)
    by_key: dict[str, set[str]] = defaultdict(set)
    for entry in entries:
        by_key[str(entry["key"])].add(str(entry["value"]))

    # Alias legacy key 'Symbol' <-> 'Pattern' seamlessly
    if "Pattern" in by_key:
        by_key["Symbol"].update(by_key["Pattern"])

    for key, allowed in attribute_filters.items():
        if exclude_key and key == exclude_key:
            continue
        if not allowed:
            continue
        allowed_set = {str(v) for v in allowed if str(v).strip()}
        if not allowed_set:
            continue
        if not (by_key.get(key, set()) & allowed_set):
            return False
    return True


class GiftCatalogService:
    """Provides multi-select real Telegram gift options, original attributes, and live summaries."""

    def get_catalog(
        self,
        db: Session,
        *,
        collection_id: int | None = None,
        collection_ids: list[int] | None = None,
        collection: str | None = None,
        model: str | None = None,
        backdrop: str | None = None,
        symbol: str | None = None,
        gift_number: int | None = None,
        attribute_filters: Mapping[str, list[str]] | None = None,
        currency: str | None = None,
        source_code: str = "telegram_native",
        ttl_map: Mapping[str, int] | None = None,
        clock_skew_tolerance_seconds: int = 0,
        now: datetime | None = None,
    ) -> GiftCatalogResult:
        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        effective_ttl = ttl_map or {}

        rows = list(
            db.scalars(
                select(MarketListing)
                .join(MarketListing.source)
                .join(MarketListing.gift_identity)
                .join(GiftIdentityModel.collection)
                .where(
                    MarketListing.is_test_mock.is_(False),
                    MarketListing.status == ListingStatus.ACTIVE.value,
                    MarketDataSource.code == source_code,
                    MarketDataSource.status != SourceStatus.DISABLED.value,
                )
                .options(
                    joinedload(MarketListing.source),
                    joinedload(MarketListing.gift_identity).joinedload(GiftIdentityModel.collection),
                )
            ).all()
        )

        # 1. Collections present in real non-mock listings for this source
        col_counts: Counter[int] = Counter()
        col_fresh: Counter[int] = Counter()
        col_floor: dict[int, MarketListing] = {}
        col_last_obs: dict[int, datetime] = {}
        col_meta: dict[int, GiftCollection] = {}
        for row in rows:
            col = row.gift_identity.collection
            cid = col.id
            col_counts[cid] += 1
            col_meta[cid] = col
            obs = ensure_utc(row.observed_at)
            if cid not in col_last_obs or obs > col_last_obs[cid]:
                col_last_obs[cid] = obs
            if cid not in col_floor or row.price < col_floor[cid].price:
                col_floor[cid] = row
            f_status, _ = classify_freshness(
                observed_at=obs,
                source_code=source_code,
                ttl_map=effective_ttl,
                now=now_utc,
                clock_skew_tolerance_seconds=clock_skew_tolerance_seconds,
            )
            if f_status == FreshnessStatus.FRESH:
                col_fresh[cid] += 1

        collections = [
            CatalogCollectionOption(
                id=cid,
                slug=col_meta[cid].slug,
                name=col_meta[cid].name,
                listing_count=cnt,
                fresh_count=col_fresh[cid],
                floor_price=col_floor[cid].price if cid in col_floor else None,
                floor_currency=col_floor[cid].currency if cid in col_floor else None,
                last_observed_at=col_last_obs.get(cid),
                freshness_status="FRESH" if col_fresh[cid] > 0 else "STALE",
                telegram_gift_id=col_meta[cid].telegram_gift_id,
                telegram_emoji=col_meta[cid].telegram_emoji,
            )
            for cid, cnt in sorted(col_counts.items(), key=lambda kv: col_meta[kv[0]].name.lower())
        ]

        # Resolve collection filters (supports multi-select collection_ids + legacy single collection_id/name)
        selected_col_ids: set[int] = set(collection_ids or [])
        resolved_col_id: int | None = None
        resolved_col_name: str | None = None
        if collection_id is not None:
            selected_col_ids.add(collection_id)
        if len(selected_col_ids) == 1:
            only_cid = next(iter(selected_col_ids))
            resolved_col_id = only_cid
            if only_cid in col_meta:
                resolved_col_name = col_meta[only_cid].name
            else:
                db_col = db.get(GiftCollection, only_cid)
                if db_col is not None:
                    resolved_col_name = db_col.name
        elif len(selected_col_ids) > 1:
            names = [col_meta[cid].name for cid in sorted(selected_col_ids) if cid in col_meta]
            resolved_col_name = ", ".join(names) if names else None
        elif collection and collection.strip():
            target_col = collection.strip()
            for cid, meta in col_meta.items():
                if meta.name == target_col:
                    selected_col_ids.add(cid)
                    resolved_col_id = cid
                    resolved_col_name = meta.name
                    break
            if resolved_col_name is None:
                resolved_col_name = target_col

        # Merge legacy single-value params with dynamic attribute_filters
        merged_filters: dict[str, list[str]] = {
            k: list(v) for k, v in (attribute_filters or {}).items() if v
        }
        if model and model.strip() and "Model" not in merged_filters:
            merged_filters["Model"] = [model.strip()]
        if backdrop and backdrop.strip() and "Backdrop" not in merged_filters:
            merged_filters["Backdrop"] = [backdrop.strip()]
        if symbol and symbol.strip() and "Pattern" not in merged_filters:
            merged_filters["Pattern"] = [symbol.strip()]
        if gift_number is not None and "num" not in merged_filters:
            merged_filters["num"] = [str(gift_number)]

        # Stage 1: Filter by selected collections
        if selected_col_ids:
            col_filtered = [r for r in rows if r.gift_identity.collection_id in selected_col_ids]
        elif resolved_col_name is not None:
            col_filtered = [r for r in rows if r.gift_identity.collection.name == resolved_col_name]
        else:
            col_filtered = rows

        # Dynamically discover ALL attribute groups present in collection-filtered listings
        # Options for attribute K are computed from listings matching all OTHER selected filters (excluding K)
        # so multi-select within K never hides sibling options of K!
        attr_tl_types: dict[str, str] = {}
        attr_order: list[str] = []
        for r in col_filtered:
            for entry in extract_listing_attribute_entries(r):
                k = str(entry["key"])
                if k not in attr_tl_types:
                    attr_tl_types[k] = str(entry.get("tl_type") or "StarGiftUnique")
                    attr_order.append(k)

        dynamic_groups: list[CatalogAttributeGroup] = []
        for attr_key in attr_order:
            eligible_rows = [
                r for r in col_filtered if listing_matches_attribute_filters(r, merged_filters, exclude_key=attr_key)
            ]
            val_counts: Counter[str] = Counter()
            val_floor: dict[str, MarketListing] = {}
            val_meta: dict[str, dict[str, Any]] = {}
            for r in eligible_rows:
                for entry in extract_listing_attribute_entries(r):
                    if str(entry["key"]) != attr_key:
                        continue
                    v = str(entry["value"])
                    val_counts[v] += 1
                    if v not in val_floor or r.price < val_floor[v].price:
                        val_floor[v] = r
                    if v not in val_meta:
                        val_meta[v] = entry

            # Sort num numerically by price, others alphabetically
            if attr_key == "num":
                sorted_vals = sorted(
                    val_counts.items(),
                    key=lambda kv: (val_floor[kv[0]].price, int(kv[0]) if kv[0].isdigit() else 0),
                )[:200]
            else:
                sorted_vals = sorted(val_counts.items(), key=lambda kv: kv[0].lower())

            options = [
                CatalogAttributeOption(
                    value=val,
                    listing_count=cnt,
                    floor_price=val_floor[val].price if val in val_floor else None,
                    floor_currency=val_floor[val].currency if val in val_floor else None,
                    telegram_id=val_meta[val].get("telegram_id"),
                    emoji=val_meta[val].get("emoji"),
                    center_color=val_meta[val].get("center_color"),
                    edge_color=val_meta[val].get("edge_color"),
                    pattern_color=val_meta[val].get("pattern_color"),
                    text_color=val_meta[val].get("text_color"),
                    rarity_permille=val_meta[val].get("rarity_permille"),
                )
                for val, cnt in sorted_vals
            ]
            dynamic_groups.append(
                CatalogAttributeGroup(
                    key=attr_key,
                    tl_type=attr_tl_types[attr_key],
                    display_label=ATTRIBUTE_DISPLAY_LABELS.get(attr_key, attr_key),
                    supports_multi_select=True,
                    options=options,
                )
            )

        # Backward-compatible Model / Backdrop / Symbol / GiftNumber slices
        by_key_group = {g.key: g for g in dynamic_groups}
        models = [
            CatalogTraitOption(value=o.value, listing_count=o.listing_count, floor_price=o.floor_price, floor_currency=o.floor_currency)
            for o in (by_key_group["Model"].options if "Model" in by_key_group else [])
        ]
        backdrops = [
            CatalogTraitOption(value=o.value, listing_count=o.listing_count, floor_price=o.floor_price, floor_currency=o.floor_currency)
            for o in (by_key_group["Backdrop"].options if "Backdrop" in by_key_group else [])
        ]
        symbols = [
            CatalogTraitOption(value=o.value, listing_count=o.listing_count, floor_price=o.floor_price, floor_currency=o.floor_currency)
            for o in (by_key_group["Pattern"].options if "Pattern" in by_key_group else [])
        ]

        matched = [r for r in col_filtered if listing_matches_attribute_filters(r, merged_filters)]
        numbered_rows = sorted(
            [r for r in matched if r.gift_number is not None],
            key=lambda r: (r.price, r.gift_number or 0, r.id),
        )
        gift_numbers = [
            CatalogGiftNumberOption(
                gift_number=int(r.gift_number),
                listing_id=r.id,
                price=r.price,
                currency=r.currency,
                observed_at=ensure_utc(r.observed_at),
            )
            for r in numbered_rows[:200]
            if r.gift_number is not None
        ]

        if currency and currency.strip():
            norm_cur = currency.strip().upper()
            summary_rows = [r for r in matched if r.currency == norm_cur]
        else:
            summary_rows = matched

        fresh_count = 0
        floor_row: MarketListing | None = None
        last_observed: datetime | None = None
        has_any_fees = False
        has_any_gift_number = False

        for r in summary_rows:
            obs = ensure_utc(r.observed_at)
            if last_observed is None or obs > last_observed:
                last_observed = obs
            if r.fees is not None:
                has_any_fees = True
            if r.gift_number is not None:
                has_any_gift_number = True
            freshness, _ = classify_freshness(
                observed_at=obs,
                source_code=source_code,
                ttl_map=effective_ttl,
                now=now_utc,
                clock_skew_tolerance_seconds=clock_skew_tolerance_seconds,
            )
            if freshness == FreshnessStatus.FRESH:
                fresh_count += 1
            if floor_row is None or r.price < floor_row.price:
                floor_row = r

        missing_fields: list[str] = []
        if summary_rows and not has_any_fees:
            missing_fields.append("fees")
        if summary_rows and not has_any_gift_number:
            missing_fields.append("gift_number")

        freshness_label: str | None = None
        if summary_rows:
            freshness_label = "FRESH" if fresh_count > 0 else "STALE"

        return GiftCatalogResult(
            source_code=source_code,
            resolved_collection_id=resolved_col_id,
            resolved_collection_name=resolved_col_name,
            collections=collections,
            attributes=dynamic_groups,
            models=models,
            backdrops=backdrops,
            symbols=symbols,
            gift_numbers=gift_numbers,
            summary=CatalogSummary(
                matching_count=len(summary_rows),
                fresh_count=fresh_count,
                floor_price=floor_row.price if floor_row is not None else None,
                floor_currency=floor_row.currency if floor_row is not None else None,
                price_source=source_code if summary_rows else None,
                last_observed_at=last_observed,
                freshness_status=freshness_label,
                missing_fields=missing_fields,
            ),
        )
