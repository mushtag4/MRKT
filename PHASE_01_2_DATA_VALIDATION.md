# PHASE 01.2 — Telegram Live Data Validation Report

**التاريخ:** `2026-12-20`  
**المصدر:** `telegram_native` (`payments.getStarGifts` + `payments.getResaleStarGifts`)  
**قاعدة التحقق المعزولة:** `mrkt_mig_test_p12`  
**حالة التحقق:** **`LIVE_FETCH_SUCCESS`**

---

## 1. مطابقة الحقول المستلمة من Telegram مقابل المحفوظة في DB

| الحقل في `StarGiftUnique` | موجود في استجابة Telegram؟ | القيمة المستلمة | الحقل المقابل في `mrkt_mig_test_p12` | مطابقة الاسترجاع |
|---|---|---|---|---|
| `id` | نعم | `6030347144026653411` | غير مخزن في `MarketListing` (وصف خام فقط) | مؤكد في `sample_fields` |
| `gift_id` | نعم | `5936013938331222567` | غير مخزن في `MarketListing` (يُحل عبر الكتالوج) | مؤكد في `sample_fields` |
| `slug` | نعم | `PlushPepe-1885` | `market_listings.external_listing_id` = `PlushPepe-1885` | متطابق |
| `title` | نعم | `Plush Pepe` | `gift_collections.name` = `Plush Pepe` | متطابق |
| `StarGiftAttributeModel.name` | نعم | `Poison Dart` | `gift_identities.model` = `Poison Dart` | متطابق |
| `StarGiftAttributeBackdrop.name` | نعم | `Rosewood` | `gift_identities.backdrop` = `Rosewood` | متطابق |
| `StarGiftAttributePattern.name` | نعم | `Coconut` | `gift_identities.symbol` = `Coconut` | متطابق |
| `num` | نعم | `1885` | `market_listings.gift_number` = `1885` | متطابق |
| `resell_amount` (STARS) | نعم | `713505 STARS` | محفوظ في `available_amounts` فقط (`resale_ton_only=true`) | محفوظ في raw metadata |
| `resell_amount` (TON) | نعم | `14000 TON` | `market_listings.price=14000.000000000`, `currency=TON` | متطابق |
| `resale_ton_only` | نعم | `true` | وجّه الاختيار نحو `TON` دون تحويل عملة | متطابق |
| `burned` | نعم | `false` | `market_listings.status` = `ACTIVE` | متطابق |
| `crafted` | نعم | `false` | وصف خام فقط | مؤكد |
| `offer_min_stars` | نعم (`null`) | `null` | لم تُوضع قيمة افتراضية | متطابق |
| `availability_issued` / `total` | نعم | `2825` / `2861` | وصف خام فقط | مؤكد |
| `value_amount` / `value_currency` / `value_usd_amount` | نعم | `757200` / `USD` / `757200` | وصف خام فقط | مؤكد |
| `observed_at` | نعم (UTC) | `2026-12-19T21:38:53.632094+00:00` | `market_listings.observed_at` & `price_observations.observed_at` | متطابق |
| `owner_id` / `owner_name` / `owner_address` | محجوب برمجيًا | محذوف قبل التسجيل | غير مخزن نهائيًا | متطابق (أمان) |

---

## 2. التحقق من سياسات النزاهة والعملات (`NFR-08` / `Mock Isolation`)

1. **العملة الأصلية والدقة العشرية (`Decimal`):**
   - خُزّن السعر كـ `Decimal("14000.000000000")` بعملة `"TON"` في `market_listings.price` و`price_observations.price` دون استخدام `float` ودون تحويل بين `STARS` و`TON`.
   - احتُفظ بالعملتين (`713505 STARS` و`14000 TON`) في المخرجات الوصفية الخام قبل الاختيار وفق `resale_ton_only=true`.
2. **عزل البيانات الحية عن Mock:**
   - `MarketListing.is_test_mock = False`
   - `PriceObservation.is_test_mock = False`
   - `IngestionRun.is_test_mock = False`
   - عند تشغيل `MonitoringQueryService.get_data_origin_summary(db, ttl_map={"telegram_native": 300})`:
     `{"LIVE": 1, "MOCK": 0, "STALE": 0, "FAILED": 0}`
   - عند تشغيل `FloorPriceService.get_floors(db, collection="Plush Pepe", include_mock=False, ttl_map={"telegram_native": 300})`:
     أعاد مصدرًا واحدًا فقط `telegram_native` بـ `floor_price=14000.000000000 TON` و`eligible_count=1` دون أي تسرب من مصادر `MOCK`.
3. **تنبيه التهيئة الملحوظ (`Freshness TTL`):**
   - القيمة المقروءة حاليًا من `.env` لـ `SOURCE_FRESHNESS_TTL_SECONDS` هي `{'mock_alpha': 600, 'mock_beta': 600}` ولا تتضمن `telegram_native` بعد. عند استخدام واجهات المراقبة/التسعير في التشغيل الفعلي، يجب إضافة `"telegram_native"` إلى `SOURCE_FRESHNESS_TTL_SECONDS` لكي لا يصنف السجل كـ `UNKNOWN_FRESHNESS_POLICY` (`STALE`).
