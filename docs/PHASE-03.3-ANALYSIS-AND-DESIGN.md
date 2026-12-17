# MRKT — Phase 03.3: Technical Analysis & Design
## Market Data Query, Normalization & Cross-Market Comparison

- **Commit Baseline:** `0b9574d`
- **Document Version:** `Rev 1.6`
- **Review Date:** `2026-12-17`
- **Status:** `ANALYSIS AND DESIGN ONLY — NO IMPLEMENTATION`

---

## 1. Executive Summary

تهدف المرحلة **Phase 03.3** إلى تصميم طبقة **الاستعلام والتحليل والمقارنة والمراقبة** فوق أساس بيانات السوق (`Phase 03.1`) ومحرك الاستقبال (`Phase 03.2`) دون تنفيذ أي عمليات شراء أو بيع أو اتصال حي بالأسواق.

توفر هذه الطبقة:
1. استعلاماً مفهرساً عن العروض النشطة (`Market Data Query Layer`) مع عزل Mock الموحد وترتيب حتمي.
2. مطابقة دقيقة للهدايا تشترط اكتمال السمات الأربع (`Collection + Model + Backdrop + Symbol`).
3. حساب `Floor Price` مفصلاً حسب `Aggregation Level + Currency + Source`.
4. مقارنة عبر الأسواق (`Cross-Market Reference`) لعرض مرشح (`listing_id`) مقابل مصدر مرجعي مختلف وبنفس العملة.
5. عرض تاريخ الأسعار من `PriceObservation` مفصولاً حسب المصدر والعملة، مع التمييز الدقيق بين `observation_count` و`change_count`.
6. توفير بيانات لوحة المراقبة (`Monitoring Dashboard Data`) عبر عقود REST API مخصصة للتشغيل على `localhost / loopback` (`127.0.0.1`) فقط.

---

## 2. Current Architecture Assessment

بناءً على حالة المستودع عند Commit الأساس `0b9574d`:
- **النمط المعماري:** Modular Monolith داخل `backend/app/modules/`.
- **الوحدات المنفذة:**
  - `marketplaces`: [`contracts.py`](file:///d:/MRKT/backend/app/modules/marketplaces/contracts.py)، [`models.py`](file:///d:/MRKT/backend/app/modules/marketplaces/models.py) (`MarketDataSource`, `IngestionRun`, `SourceStatus`)، [`ingestion.py`](file:///d:/MRKT/backend/app/modules/marketplaces/ingestion.py) (`MarketDataIngestionService`)، والمحولات الهيكلية (`mrkt.py`, `giftsniper.py`, `telegram_native.py`).
  - `gifts`: [`models.py`](file:///d:/MRKT/backend/app/modules/gifts/models.py) (`GiftCollection`, `GiftIdentityModel` مع `UNIQUE NULLS NOT DISTINCT` على `(collection_id, model, backdrop, symbol)`).
  - `listings`: [`models.py`](file:///d:/MRKT/backend/app/modules/listings/models.py) (`MarketListing`) و[`repository.py`](file:///d:/MRKT/backend/app/modules/listings/repository.py) (`upsert_listing_detailed`, `list_fresh_active_listings`).
  - `pricing`: [`models.py`](file:///d:/MRKT/backend/app/modules/pricing/models.py) (`PriceObservation` بنمط `Logical Append-Only at Repository Level — Not Enforced by Database Trigger`).
  - `wallets`: [`contracts.py`](file:///d:/MRKT/backend/app/modules/wallets/contracts.py) و[`ton_connect.py`](file:///d:/MRKT/backend/app/modules/wallets/adapters/ton_connect.py).
- **الوحدات غير المنفذة (Placeholders):** `auth`, `users`, `accounts`, `rules`, `execution`, `ledger`, `notifications`.
- **الفجوات بالنسبة لـ Phase 03.3:**
  - لا توجد طبقة استعلام بالترتيب الحتمي والـ Pagination وحساب Floor/Reference/History.
  - لا يوجد مصدر صرف عملات (`FX Service`) موثوق؛ لذا يُمنع التحويل أو المقارنة الرقمية بين `TON` و`STARS` و`GRAM`.
  - لا توجد Endpoints في `backend/app/api/v1/` سوى `GET /api/v1/health`.
  - لا يوجد `Authentication` أو `Authorization` منفذ؛ لذا يقتصر التشغيل المسموح به على `localhost / loopback` (`127.0.0.1`) فقط.

---

## 3. Existing Components Reuse

| المكون الموجود | الموقع | الاستخدام في Phase 03.3 |
|---|---|---|
| `GiftIdentity.matches_attributes()` | [`marketplaces/contracts.py`](file:///d:/MRKT/backend/app/modules/marketplaces/contracts.py) | مساعدة المطابقة في الذاكرة بعد التحقق من اكتمال السمات الأربع |
| `MarketListingDTO.is_available()` / `is_stale()` | [`marketplaces/contracts.py`](file:///d:/MRKT/backend/app/modules/marketplaces/contracts.py) | التحقق من التوفر والصلاحية الزمنية |
| `SUPPORTED_CURRENCIES` (`TON`, `STARS`, `GRAM`) | [`marketplaces/contracts.py`](file:///d:/MRKT/backend/app/modules/marketplaces/contracts.py) | التحقق من العملات المدعومة في فلاتر API |
| `GiftCollection` & `GiftIdentityModel` | [`gifts/models.py`](file:///d:/MRKT/backend/app/modules/gifts/models.py) | الاستعلام عن المجموعات ومنع تكرار الهويات في DB |
| `MarketListing` | [`listings/models.py`](file:///d:/MRKT/backend/app/modules/listings/models.py) | مصدر بيانات العروض النشطة والـ Floor الحالي |
| `PriceObservation` | [`pricing/models.py`](file:///d:/MRKT/backend/app/modules/pricing/models.py) | مصدر تاريخ الأسعار وأقل/أعلى سعر واتجاه التغير |
| `MarketDataSource` & `IngestionRun` | [`marketplaces/models.py`](file:///d:/MRKT/backend/app/modules/marketplaces/models.py) | تغذية لوحة المراقبة بحالة المصادر وأخطاء الاستقبال |
| `list_fresh_active_listings()` | [`listings/repository.py`](file:///d:/MRKT/backend/app/modules/listings/repository.py) | أساس يُوسَّع في طبقة الاستعلام مع تطبيق `Mock Isolation Policy` |

---

## 4. Functional Scope

1. **Market Data Query Layer:** البحث في العروض النشطة حسب `collection`, `model`, `backdrop`, `symbol`, `source_code`, `currency`, `min_price`, `max_price`، مع ترتيب حتمي وPagination وتطبيق `Mock Isolation Policy`.
2. **Exact Gift Matching:** مطابقة صارمة تشترط اكتمال السمات الأربع (`Collection + Model + Backdrop + Symbol`).
3. **Floor Price Calculation:** حساب أقل سعر عرض نشط مفصلاً حسب `Aggregation Level + Currency + Source`.
4. **Cross-Market Comparison:** مقارنة عرض مرشح (`listing_id`) بأقل عرض مطابق من مصدر مختلف وبنفس العملة.
5. **Price History:** استخراج السلسلة الزمنية من `PriceObservation` حسب `gift_identity_id + currency + source_code + time_window` مع فصل `observation_count` عن `change_count`.
6. **Stale & Future Data Policy:** TTL مستقل لكل مصدر، وحالة `UNKNOWN_FRESHNESS_POLICY` عند غياب TTL، و`CLOCK_SKEW_TOLERANCE_SECONDS = 0`.
7. **Monitoring Dashboard Data:** إحصائيات العروض النشطة، و`comparable_listings_count`، وتحذيرات `UNKNOWN_FRESHNESS_POLICY` و`FUTURE_TIMESTAMP`، والمستبعدات بسبب التقادم أو Mock.

---

## 5. Business Rules & Mock Isolation Policy

### 5.1 Mock Isolation Policy
تُطبَّق هذه القاعدة في جميع استعلامات `Listings` و`Floor` و`Reference` و`History` و`Monitoring`:
- `include_mock=False` (الافتراضي): السماح فقط بالسجلات التي `is_test_mock IS FALSE`.
- `include_mock=True`: السماح بالسجلات التي `is_test_mock IS FALSE OR is_test_mock IS TRUE`.
- `is_test_mock IS NULL`: تُستبعد في الحالتين ولا تُعد بيانات حقيقية.
- في بيئة `production` (`app_env == "production"`): يُرفض `include_mock=True` بخطأ `HTTP 422`.

### 5.2 Business Rules
- **BR-33-01:** Phase 03.3 للقراءة والمقارنة والمراقبة فقط؛ لا شراء ولا بيع ولا تكامل حي.
- **BR-33-02:** لا تتم مقارنة هديتين إلا عند اكتمال السمات الأربع (`collection`, `model`, `backdrop`, `symbol` غير `NULL` وغير فارغة) وتطابقها تماماً؛ وإلا تكون الحالة `PARTIAL_ATTRIBUTES`.
- **BR-33-03:** في `Cross-Market Reference` لعرض مرشح `C` بمصدر `S_c`، يُستبعد `C` نفسه (`id != C.id`) ويُشترط اختلاف المصدر المرجعي (`source_id != S_c`).
- **BR-33-04:** `Floor Price` هو أقل سعر عرض نشط حالي وليس سعر بيع محقق.
- **BR-33-05:** لا تُقارن الأسعار بين عملتين مختلفتين (`TON`, `STARS`, `GRAM`) دون FX معتمد؛ وتُوسم النتيجة بـ `CURRENCY_MISMATCH`.
- **BR-33-06:** `SOURCE_FRESHNESS_TTL_SECONDS` إعداد مستقل لكل `source_code` دون قيمة عامة تعوّض غيابه؛ غيابه ينتج `UNKNOWN_FRESHNESS_POLICY` ويُستبعد من Floor وReference الموثوق.
- **BR-33-07:** `CLOCK_SKEW_TOLERANCE_SECONDS = 0`؛ أي `observed_at > now_utc` يُصنف `FUTURE_TIMESTAMP` ويُستبعد من Floor وReference وHistory الموثوق.
- **BR-33-08:** يُمنع `float` في الحسابات المالية؛ تُعاد المبالغ والفروق بدقة `Decimal` الأصلية، وتُقرب النسب المئوية بـ `ROUND_HALF_UP` إلى `0.01`.

---

## 6. Data Flow

```mermaid
flowchart TD
    Req["REST API Request (127.0.0.1 / localhost only)"] --> Guard["Validate Filters, Prod Mock Guard (422), Pagination, Currency"]
    Guard --> QLayer["Query & Pricing Services (listings / pricing / marketplaces)"]
    QLayer --> DB[("PostgreSQL: market_listings, gift_identities, price_observations, ingestion_runs")]
    DB --> MockFilter["Mock Isolation Policy (5.1)"]
    MockFilter --> TimeCheck["Time & TTL Policy (FUTURE_TIMESTAMP / UNKNOWN_FRESHNESS_POLICY / STALE / FRESH)"]
    TimeCheck --> Match["Complete 4-Attribute Match (Collection+Model+Backdrop+Symbol)"]
    Match --> Calc["Per-Source Floor / Cross-Market Reference / Per-Source History (Decimal)"]
    Calc --> DTO["Response DTO (UTC ISO-8601, Decimal Strings, Explicit Warnings)"]
```

---

## 7. Matching Algorithm Design

1. قيد `UNIQUE NULLS NOT DISTINCT (collection_id, model, backdrop, symbol)` في `gift_identities` يمنع تكرار الصفوف في DB فقط، ولا يكفي وحده لقبول المقارنة.
2. لا يجوز استخدام `IS NOT DISTINCT FROM` وحدها كشرط كافٍ لقبول المقارنة.
3. تُقبل المقارنة فقط عندما تكون السمات الأربع (`collection`, `model`, `backdrop`, `symbol`) غير `NULL` وغير فارغة ومتطابقة تماماً.
4. تُرفض حالات `NULL` مقابل نص، و`NULL` مقابل `NULL` (حتى لو تطابق `gift_identity_id`)، والهويتان الناقصتان في سمات مختلفة، وتُوسم جميعها بـ `PARTIAL_ATTRIBUTES`.

---

## 8. Floor Price Algorithm

1. يُحسب Floor ويُعرض مفصلاً حسب **`Aggregation Level + Currency + Source`** بصورة مستقلة لكل مصدر وعملة.
2. تُطبق `Mock Isolation Policy` (القسم 5.1)، وتُستبعد العروض غير النشطة والمنتهية و`STALE` و`UNKNOWN_FRESHNESS_POLICY` و`FUTURE_TIMESTAMP`.
3. مستويات التجميع الأربعة:
   - `COLLECTION` / `MODEL` / `BACKDROP`: مؤشرات استكشافية أوسع لكل `(source_code, currency)` ولا تُعد بديلاً للمطابقة الدقيقة في Cross-Market Reference.
   - `EXACT_IDENTITY`: أقل عرض نشط وحديث مكتمل السمات الأربع لكل `(source_code, currency)`.
4. يمكن توفير مؤشر إجمالي اختياري (`overall_min_by_currency`) للمقارنة بين المصادر بشرط: تطابق العملة، نشاط وحداثة العروض، وضوح `source_code` و`observed_at`، وعدم عرضه كسعر بيع محقق.

---

## 9. Reference Price & Cross-Market Comparison

1. يُحدد العرض المرشح `C` حصراً عبر `listing_id` في V1.
2. التحققات المسبقة على `C` (مصدر `S_c`، عملة `Cur_c`):
   - غير نشط أو منتهٍ -> `CANDIDATE_UNAVAILABLE`.
   - `observed_at > now_utc` -> `FUTURE_TIMESTAMP`.
   - غياب TTL لمصدر `S_c` -> `UNKNOWN_FRESHNESS_POLICY`.
   - تجاوز TTL لمصدر `S_c` -> `CANDIDATE_STALE`.
   - نقص أي سمة من السمات الأربع -> `PARTIAL_ATTRIBUTES`.
3. العروض المرجعية المؤهلة يجب أن تحقق:
   - `Mock Isolation Policy` (القسم 5.1) وسياسة الحداثة والوقت (القسم 10).
   - `gift_identity_id == C.gift_identity_id` (مكتملة السمات الأربع).
   - `id != C.id` (استبعاد العرض نفسه).
   - `source_id != C.source_id` (مصدر مرجعي مختلف عن مصدر المرشح).
4. حساب النتيجة:
   - وجود عروض مؤهلة بعملة `Cur_c` -> `COMPARABLE`:
     - `reference_price` = أقل `price` مرجعي مؤهل.
     - `price_diff = reference_price - C.price` (`Decimal`).
     - `discount_pct = ((reference_price - C.price) / reference_price * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)`.
   - وجود عروض مؤهلة بعملات أخرى فقط -> `CURRENCY_MISMATCH`.
   - عدم وجود عروض مؤهلة -> `NO_REFERENCE_DATA`.
5. `Reference Price` و`Price Difference` و`Discount Percentage` مؤشرات مقارنة سعرية فقط وليست فرصة ربح مؤكدة؛ أما `Net Profit / ROI` فخارج نطاق Phase 03.3.

---

## 10. Stale & Future Data Policy

- **Per-Source TTL (`SOURCE_FRESHNESS_TTL_SECONDS`):**
  - TTL مستقل لكل `source_code`؛ لا تُخترع أرقام TTL ولا تُستخدم قيمة عامة لتعويض الغياب.
  - إذا كان TTL مضبوطاً: `age = now_utc - observed_at`؛ `age > TTL` -> `STALE`، و`age <= TTL` (مع توقيت صالح) -> `FRESH`.
  - إذا لم يوجد TTL للمصدر -> `UNKNOWN_FRESHNESS_POLICY`، ويُستبعد من Floor وReference الموثوق ويظهر في Monitoring.
  - لا يُسمح لبيانات مصدر غير معتمد (`MOCK_ONLY` / `NEEDS_APPROVAL`) بالظهور كبيانات سوق حقيقية موثوقة.
- **سلوك المصدر المعطل (`DISABLED`):**
  - لا تُستخدم عروضه في نتائج السوق الحالية أو `Floor` أو `Cross-Market Reference`.
  - يُحتفظ ببياناته التاريخية ولا تُحذف لمجرد تعطيله، ويمكن عرضها في `Price History` مع إظهار حالة المصدر (`DISABLED`).
  - يظل ظاهراً في `Monitoring` باعتباره معطلاً.
- **Clock Skew Policy:**
  - `CLOCK_SKEW_TOLERANCE_SECONDS = 0` هو القرار الافتراضي النهائي.
  - أي `observed_at > now_utc` يُصنف `FUTURE_TIMESTAMP` ويُستبعد من Floor وReference وHistory الموثوق.
  - تغيير هذه السياسة مستقبلاً يتطلب مراجعة مستقلة وقياسات موثقة.
- **غياب العرض:** اختفاء عرض في دفعة استقبال لاحقة لا يُعد دليلاً على `SOLD`.

---

## 11. Price History Design

- **نطاق الاستعلام:** حسب `gift_identity_id` + `currency` + `source_code` (اختياري) + نافذة زمنية (`from_ts`, `to_ts`)، مع تطبيق `Mock Isolation Policy` (القسم 5.1) واستبعاد `FUTURE_TIMESTAMP`.
- **تعريف العدادات:**
  - `observation_count`: عدد جميع سجلات `PriceObservation` المؤهلة ضمن النافذة الزمنية والعملة والمصدر و`Mock Isolation Policy` وسياسة الحداثة والوقت.
  - `change_count`: عدد تغيرات **السعر فقط** بين ملاحظات متتابعة مؤهلة لنفس `listing_id + source_id + currency`. تغيّر الحالة أو تحديث `observed_at` وحده لا يُعد تغيراً سعرياً.
  - **عند غياب `listing_id` (`listing_id IS NULL`):** لا تُجمع ملاحظات عروض مختلفة ولا يُحسب الفرق بينها كتغير في سعر عرض واحد؛ وتكون النتيجة `change_count = null` مع `change_count_status = "UNAVAILABLE_NO_LISTING_ID"` (مقابل `change_count_status = "AVAILABLE"` عند توفر `listing_id`).
- **Trend:**
  - يُحسب `trend` (`UP` / `DOWN` / `FLAT` / `INSUFFICIENT_DATA`) لكل مصدر وعملة على حدة من أول وآخر ملاحظة مؤهلة (`< 2` نقطة -> `INSUFFICIENT_DATA`)، دون خلط المصادر أو العملات.
  - `trend_scope = "LISTING"` عند توفر `listing_id`، و`trend_scope = "IDENTITY_SERIES"` عند غيابه (ولا يُسمى تغيراً في سعر عرض واحد).
- **الحفاظ على التاريخ:** لا تُحذف أو تُعدل السجلات التاريخية ولا تُنشأ أعمدة DB جديدة.

---

## 12. API Contracts

### سياسة أمان API
- لا يوجد `Authentication` أو `Authorization` منفذ في Phase 03.3، ولا يجوز الادعاء بأن RBAC مطبق.
- التشغيل المسموح به محصور في **`localhost / loopback` (`127.0.0.1`) فقط**.
- يُمنع ربط API على `0.0.0.0` أو تعريض API أو Nginx لأي شبكة خارجية أو مشتركة قبل تنفيذ `Authentication` و`Authorization` ومراجعة أمنية مستقلة.

### قواعد العقود العامة
- ترتيب حتمي باستخدام معيار إضافي ثابت عند التساوي (`ORDER BY price ASC, id ASC` أو `observed_at DESC, id DESC`).
- احتساب `total` قبل تطبيق `Pagination` (`LIMIT/OFFSET`)، والتحقق من `page >= 1` و`1 <= page_size <= 100` و`1 <= limit <= 500`.
- التواريخ بـ UTC ISO-8601، والمبالغ والنسب كـ `Decimal` نصي (لا `float`)، وتقريب النسب بـ `ROUND_HALF_UP` إلى `0.01`.
- `include_stale` يؤثر على نتائج استعلام العروض فقط، بينما تعرض لوحة المراقبة دائماً الإحصائيات الحقيقية للتقادم والصحة.

### Endpoints المقترحة (قراءة فقط — غير منفذة)
1. `GET /api/v1/listings`: فلاتر `collection`, `model`, `backdrop`, `symbol`, `source_code`, `currency`, `min_price`, `max_price`, `status`, `include_stale`, `include_mock`, `sort_by` (`price|observed_at`), `sort_order` (`asc|desc`), `page`, `page_size` -> `{ items, total, page, page_size }`.
2. `GET /api/v1/listings/{listing_id}` -> تفاصيل العرض + `freshness_status` + `age_seconds`.
3. `GET /api/v1/pricing/floors`: `collection` (إلزامي), `model`, `backdrop`, `symbol`, `currency`, `source_code`, `include_mock` -> `{ level, is_exploratory_indicator, floors_by_source_currency, overall_min_by_currency }`.
4. `GET /api/v1/pricing/compare`: `listing_id` (إلزامي في V1), `reference_sources[]`, `include_mock` -> `{ candidate_listing, reference_listing, reference_price, price_diff, discount_pct, currency, status, warnings }`.
5. `GET /api/v1/pricing/history/{gift_identity_id}`: `currency` (إلزامي), `source_code`, `listing_id` (اختياري), `from_ts`, `to_ts`, `include_mock`, `limit` -> `{ gift_identity_id, currency, series_by_source }`، حيث يحتوي كل عنصر في `series_by_source` على `{ source_code, listing_id, observation_count, change_count, change_count_status, min_price, max_price, latest_price, trend, trend_scope, points[] }`.
   - **عند عدم إرسال `listing_id`:** تُجمع الملاحظات المؤهلة على مستوى `gift_identity_id + source_id + currency`، وتُعرض السلاسل منفصلة حسب المصدر والعملة، ويُحسب `observation_count` من جميع الملاحظات المؤهلة، ويكون `change_count = null`، و`change_count_status = "UNAVAILABLE_NO_LISTING_ID"`، و`trend_scope = "IDENTITY_SERIES"`، ويُمنع احتساب تغير السعر بين عروض مختلفة وكأنه تغير في سعر `Listing` واحد.
   - **عند إرسال `listing_id`:** يُطبق سلوك القسم 11 الخاص بتغيرات السعر على العرض نفسه (`change_count_status = "AVAILABLE"` و`trend_scope = "LISTING"`).
6. `GET /api/v1/monitoring/overview` -> `{ active_listings_total, active_by_source, comparable_listings_count, stale_excluded_count, mock_excluded_count, unknown_freshness_policy_sources, future_timestamp_warnings_count, price_changes_last_24h, recent_rejected_records, recent_ingestion_errors }`.
7. `GET /api/v1/monitoring/sources` -> حالة كل مصدر، `freshness_policy_status` (`CONFIGURED|UNKNOWN_FRESHNESS_POLICY`)، `freshness_ttl_seconds`، `last_run_status`، `last_observed_at`.
8. `GET /api/v1/monitoring/ingestion-runs` -> سجل `IngestionRun` مع العدادات والأخطاء.

---

## 13. Database Impact

- **قرار التصميم المبدئي:** عدم إنشاء Migration في Phase 03.3 والاكتفاء بالجداول الستة الحالية استناداً إلى المخطط المعتمد في Phase 03.1/03.2، دون الادعاء بأن جميع متطلبات الأداء المستقبلية محسومة.
- أي فهرس إضافي (مثل فهارس مركبة على `market_listings` أو `price_observations`) أو عمود `TTL` يُقرّر لاحقاً بناءً على قياسات أداء فعلية واعتماد مستقل.

---

## 14. Error Handling

- `422 Validation Error`: عملة غير مدعومة، `min_price > max_price`، `page < 1`، `from_ts > to_ts`، أو `include_mock=true` في بيئة `production`.
- `404 Not Found`: `listing_id` أو `gift_identity_id` غير موجود.
- **حالات الأعمال الآمنة (`HTTP 200`):** `CURRENCY_MISMATCH`, `NO_REFERENCE_DATA`, `CANDIDATE_STALE`, `PARTIAL_ATTRIBUTES`, `UNKNOWN_FRESHNESS_POLICY`, `FUTURE_TIMESTAMP`, `CANDIDATE_UNAVAILABLE`.

---

## 15. Security Considerations

- لا يوجد `Authentication` أو `Authorization` منفذ في Phase 03.3، ولا يجوز الادعاء بأن RBAC مطبق.
- التشغيل المسموح به محصور في `localhost / loopback` (`127.0.0.1`) فقط؛ ويُمنع الربط على `0.0.0.0` أو تعريض API/Nginx لأي شبكة خارجية أو مشتركة قبل تنفيذ `Authentication` و`Authorization` ومراجعة أمنية مستقلة.
- عدم كشف أي أسرار أو مفاتيح في الاستجابات.
- استخدام SQLAlchemy Bound Parameters حصراً، وحدود `page_size <= 100` و`limit <= 500`.
- تطبيق `Mock Isolation Policy` ومنع `include_mock=True` في الإنتاج (`422`).

---

## 16. Testing Strategy

خطة اختبار تصميمية موحدة من **27** اختباراً مستقلاً (`T33-01` إلى `T33-27`) — لم تُنفذ بعد:

| Test ID | Test Name | Input | Expected Result | Failure Conditions |
|---|---|---|---|---|
| **T33-01** | Exact Match | عرضان مكتملان: `Plush Pepe + Cozy + Midnight + Crown` بمصدرين مختلفين | تطابق مقبول وحالة `COMPARABLE` | رفض التطابق الصحيح |
| **T33-02** | Partial Match Rejection | عرض مرشح بسمة ناقصة (`model=None`) مقابل عرض من مصدر آخر | رفض المقارنة بحالة `PARTIAL_ATTRIBUTES` | قبولهما في Cross-Market Reference |
| **T33-03** | NULL vs Text | هدية بـ `model=None` مقابل هدية بـ `model="Cozy"` | رفض المقارنة (`PARTIAL_ATTRIBUTES`) | اعتبار `NULL` مساوياً لنص |
| **T33-04** | Active Listing Filtering | عروض `ACTIVE`, `SOLD`, `EXPIRED`, و`expires_at` في الماضي | إرجاع `ACTIVE` غير المنتهية فقط | ظهور عرض مباع أو منتهٍ |
| **T33-05** | Floor Price Calculation | عروض نشطة وحديثة ضمن Collection/Model/Backdrop | نتائج مفصلة حسب `(Level, Currency, Source)` | دمج المصادر أو احتساب غير نشط |
| **T33-06** | Cross-Market Comparison | مرشح `18 TON` (مصدر A) ومطابق `24 TON` (مصدر B) | `reference_price="24"`, `price_diff="6"`, `discount_pct="25.00"` | خطأ حسابي أو استخدام `float` |
| **T33-07** | Excluding Same Listing | عرض واحد فقط في مصدر A دون عروض في مصادر أخرى | `status="NO_REFERENCE_DATA"` | مقارنة العرض بنفسه |
| **T33-08** | Stale Data Rejection | عرض مرجعي أقدم من TTL لمصدره | استبعاده من المرجع ووسمه `STALE` | استخدامه كسعر مرجعي حديث |
| **T33-09** | Currency Mismatch | مرشح `TON` ومرجع `STARS` | `status="CURRENCY_MISMATCH"` دون تحويل | طرح `STARS` من `TON` |
| **T33-10** | Price History | ملاحظات لنفس `(listing_id, source_id, currency)` (`25`, `20`, `22 TON`) وحالة `listing_id IS NULL` | مع `listing_id`: `observation_count=3`, `change_count=2`, `change_count_status="AVAILABLE"`, `trend_scope="LISTING"`; ومع `listing_id IS NULL`: `change_count=null`, `change_count_status="UNAVAILABLE_NO_LISTING_ID"`, `trend_scope="IDENTITY_SERIES"` | حساب تغير بين عروض مختلفة أو خلط العدادين |
| **T33-11** | Pagination & Sorting | 25 عرضاً مع `page=2, page_size=10, sort_by=price` | 10 عناصر + `total=25` | خطأ في `total` أو الترتيب |
| **T33-12** | Empty Results | استعلام عن Collection غير موجود | `items=[]`, `total=0` (`HTTP 200`) | خطأ `500` أو `404` للبحث |
| **T33-13** | Duplicate Listings | عرض مُحدّث بالمعرف الخارجي نفسه | ظهور صف واحد فقط في الاستعلام | ظهور صفين مكررين |
| **T33-14** | Invalid Query Parameters | `min_price=-5` أو `currency="USD"` أو `page=0` | رفض المدخلات (`HTTP 422`) | قبول الاستعلام |
| **T33-15** | Source Failure Isolation | مصدر 1 `FAILED` ومصدر 2 سليم | لوحة المراقبة تعرض خطأ 1 وبيانات 2 | توقف لوحة المراقبة |
| **T33-16** | Mock Isolation | سجلات حقيقية + Mock + `is_test_mock=NULL` مع `include_mock=False` و`True` | `False` يعيد الحقيقية فقط (يستبعد `NULL`)؛ `True` يعيد الحقيقية + Mock معاً (ويستبعد `NULL`) | إرجاع Mock عند `False` أو Mock وحدها عند `True` أو قبول `NULL` |
| **T33-17** | Mock Production Guard | طلب API مع `include_mock=true` عندما `app_env="production"` | رفض الطلب بخطأ `HTTP 422` | تسرب بيانات Mock في الإنتاج |
| **T33-18** | NULL vs NULL | عرضان لهما نفس `gift_identity_id` مع `symbol=None` لكليهما | رفض المقارنة (`PARTIAL_ATTRIBUTES`) | قبولهما في Cross-Market Reference |
| **T33-19** | Partial Attributes Rejection | هويتان ناقصتان في سمة مختلفة (`model=None` مقابل `backdrop=None`) | رفض المقارنة (`PARTIAL_ATTRIBUTES`) | مقارنتهما أو دمجهما |
| **T33-20** | Per-Source TTL | مصدر A (`TTL=30s`) ومصدر B (`TTL=120s`) لعرضين بعمر `60s` | عرض A `STALE` ومستبعد، وعرض B `FRESH` ومقبول | تطبيق TTL واحد على الجميع |
| **T33-21** | Missing TTL | مصدر بدون TTL مضبوط في الإعدادات | `UNKNOWN_FRESHNESS_POLICY` واستبعاده من Floor/Reference الموثوق | اعتباره `FRESH` |
| **T33-22** | Floor Price Per Source | مصدر A (`15 TON`) ومصدر B (`19 TON`) لنفس المجموعة | إرجاع Floor مستقل لكل مصدر (`15` لـ A و`19` لـ B) | إخفاء سعر B خلف A |
| **T33-23** | Same-Source Reference Rejection | عرضان مطابقان (`18` و`25 TON`) داخل نفس المصدر فقط | `NO_REFERENCE_DATA` في Cross-Market Comparison | مقارنة عرضين من نفس المصدر |
| **T33-24** | Stable Pagination | 5 عروض بنفس السعر `20.00 TON` عبر صفحتين | ترتيب حتمي `(price, id)` دون تكرار أو فقدان بين الصفحات | تغير الترتيب أو تكرار صف |
| **T33-25** | History Per Source | ملاحظات من مصدر A ومصدر B لنفس الهدية والعملة | `series_by_source` مفصولة واتجاه مستقل لكل مصدر | دمج المصدرين في اتجاه واحد |
| **T33-26** | Future Timestamp | عرض بـ `observed_at = now + 1s` (`CLOCK_SKEW_TOLERANCE_SECONDS=0`) | استبعاده من Floor/Reference/History الموثوق وتحذير `FUTURE_TIMESTAMP` | اعتباره `FRESH` |
| **T33-27** | Decimal Precision & Rounding | مرشح `19.999` ومرجع `30.000` | `price_diff="10.001"` و`discount_pct="33.34"` (`ROUND_HALF_UP`) دون `float` | فقدان دقة أو استخدام `float` |

---

## 17. Acceptance Criteria

1. اجتياز الاختبارات الـ27 (`T33-01` إلى `T33-27`) بعد التنفيذ، مع الحفاظ على الاختبارات السابقة الـ29 ناجحة.
2. تطبيق `Mock Isolation Policy` دون خلط Mock بالبيانات الحقيقية ومنع `include_mock=true` في الإنتاج (`422`).
3. عدم مقارنة أي هويات ناقصة السمات (`PARTIAL_ATTRIBUTES`) أو بين نفس مصدر المرشح والمصدر المرجعي.
4. عدم خلط العملات دون FX معتمد.
5. استبعاد `STALE` و`UNKNOWN_FRESHNESS_POLICY` و`FUTURE_TIMESTAMP` من الحسابات الموثوقة.
6. فصل `Price History` حسب المصدر والعملة، وحساب `change_count` على `listing_id + source_id + currency` فقط (و`null` مع `UNAVAILABLE_NO_LISTING_ID` عند غياب `listing_id`).
7. عدم كشف API للعامة أو ربطه بغير `localhost / loopback` (`127.0.0.1`) قبل تنفيذ المصادقة والصلاحيات.
8. عدم وجود شراء أو بيع أو اتصال حي بالأسواق.

---

## 18. Risks and Dependencies

- **غياب مصدر FX:** يمنع المقارنة بين `TON` و`STARS` و`GRAM` حتى اعتماد مصدر صرف رسمي.
- **غياب قيم TTL التشغيلية الموثقة:** يبقي المصادر في `UNKNOWN_FRESHNESS_POLICY` في الحسابات الموثوقة حتى قياسات POC الفعلية.
- **اختلاف مسميات السمات (Alias Mapping):** يتطلب جدول ربط لاحقاً عند اختلاف التسمية بين الأسواق.
- **غياب `auth`/`users`:** يحصر التشغيل المسموح به على `localhost / loopback` (`127.0.0.1`) فقط ويمنع النشر على شبكة خارجية أو مشتركة.

---

## 19. Implementation Tasks

1. إضافة إعداد `SOURCE_FRESHNESS_TTL_SECONDS` (بدون قيمة عامة تعوّض الغياب) و`CLOCK_SKEW_TOLERANCE_SECONDS = 0` وحارس الإنتاج في `app/core/config.py`.
2. تنفيذ `ListingsQueryService` و`FloorPriceService` (مع `Mock Isolation Policy`، والترتيب الحتمي، والـ Floor لكل مصدر وعملة).
3. تنفيذ `CrossMarketComparisonService` و`PriceHistoryService` في `pricing/`.
4. تنفيذ `MonitoringQueryService` في `marketplaces/`.
5. إنشاء REST Routers للقراءة فقط في `app/api/v1/` (`listings.py`, `pricing.py`, `monitoring.py`).
6. كتابة وتنفيذ الـ 27 اختباراً والتحقق من النجاح الكامل.

---

## 20. Explicit Out-of-Scope Items

- أي عمليات شراء أو بيع أو حساب `Net Profit / ROI`.
- ربط `MRKT` أو `GiftSniper` أو `Telegram MTProto` حياً.
- إضافة `Scheduler` أو `Background Workers` أو `Proxy`.
- تنفيذ واجهة Angular (`frontend/`) أو نظام `auth`/`users`.
- إنشاء Migrations جديدة في قاعدة البيانات.

---

## 21. Revision History

| رقم المراجعة | التاريخ | ملخص التعديلات | الأقسام المتأثرة |
|---|---|---|---|
| `Rev 1.0` | 2026-12-17 | المسودة الأولية لتحليل وتصميم Phase 03.3 | جميع الأقسام |
| `Rev 1.1` | 2026-12-17 | معالجة `BUG-01` إلى `BUG-09` (إصلاحات أولية وإضافة حالات اختبار) | 1، 3–19 |
| `Rev 1.2` | 2026-12-17 | تصحيح فلتر Mock وتوحيده في `Mock Isolation Policy` (`BUG-10`)، إزالة تعارضات `Rev 1.0`/`Rev 1.1` (`BUG-11`)، وحسم سياسة TTL دون افتراضي عام (`BUG-12`) | جميع الأقسام |
| `Rev 1.3` | 2026-12-17 | حسم `CLOCK_SKEW_TOLERANCE_SECONDS = 0`، توحيد قيد `localhost/loopback`، وإعادة بناء جدول الـ27 اختباراً | 10، 12، 15–18، 22–24 |
| `Rev 1.4` | 2026-12-17 | توحيد الصياغة وتنظيف الرأس وضبط `change_count` عند غياب `listing_id` | جميع الأقسام |
| `Rev 1.5` | 2026-12-17 | إعادة بناء نظيفة للوثيقة وتوحيد جدول الاختبارات الـ27 | جميع الأقسام |
| `Rev 1.6` | 2026-12-17 | الإصدار النهائي الموحد: التحقق الكامل من عدم وجود تكرارات أو تعارضات أو أسهم مكررة، وتثبيت كافة السياسات والعقود | جميع الأقسام |

---

## 22. Final Design Decisions

1. **Mock Isolation Policy:** `include_mock=False` يعني `is_test_mock IS FALSE`؛ `include_mock=True` يعني `FALSE OR TRUE`؛ `NULL` مستبعد دائماً؛ `production` يرفض `include_mock=True` بـ `422`.
2. **Exact Four-Attribute Matching:** اكتمال السمات الأربع إلزامي للمقارنة؛ والناقص يُوسم `PARTIAL_ATTRIBUTES`.
3. **Floor Price:** يُحسب ويُعرض حسب `(Aggregation Level + Currency + Source)`؛ ومستويات `COLLECTION`/`MODEL`/`BACKDROP` استكشافية فقط.
4. **Cross-Market Reference:** عبر `listing_id` في V1، وبمصدر مختلف، وبنفس العملة فقط.
5. **Per-Source TTL & `UNKNOWN_FRESHNESS_POLICY`:** TTL مستقل لكل مصدر دون قيمة عامة تعوّض الغياب؛ وغيابه يستبعد المصدر من الحسابات الموثوقة.
6. **`CLOCK_SKEW_TOLERANCE_SECONDS = 0`:** أي `observed_at > now_utc` يُصنف `FUTURE_TIMESTAMP` ويُستبعد من الحسابات الموثوقة.
7. **Price History:** مفصول حسب المصدر والعملة (`series_by_source`)؛ و`change_count` يُحسب على `listing_id + source_id + currency` لتغيرات السعر فقط (وعند `listing_id IS NULL` يكون `null` مع `change_count_status = "UNAVAILABLE_NO_LISTING_ID"`).
8. **API Security:** التشغيل محصور في `localhost / loopback` (`127.0.0.1`) فقط؛ لا `0.0.0.0` ولا نشر عام أو مشترك قبل `auth`/`users` ومراجعة أمنية.
9. **Database & Scope:** لا Migration في Phase 03.3، ولا تكاملات حية، ولا شراء أو بيع.

---

## 23. Open Decisions

1. **قيم `SOURCE_FRESHNESS_TTL_SECONDS` التشغيلية:** بانتظار قياسات POC وحدود الطلبات الفعلية لكل مصدر عند التفعيل.
2. **اعتماد مصدر صرف عملات (`FX Service`):** مطلوب مستقبلاً لتفعيل المقارنة بين `TON` و`STARS` و`GRAM`.
3. **سياسة `Alias Mapping` للسمات:** عند اختلاف مسميات المجموعات أو السمات بين الأسواق عند الربط الحي لاحقاً.

---

## 24. Implementation Readiness

**القرار:** **`READY WITH CONDITIONS`**

تسمح الوثيقة بالانتقال إلى التنفيذ المحلي لـ Phase 03.3 باستخدام بيانات تطويرية/Mock بعد مراجعة التصميم، لكنها لا تسمح بتفعيل المصادر الحية أو النشر على شبكة خارجية أو مشتركة قبل استيفاء الشروط التالية:
1. حصر تشغيل API على `localhost / loopback` (`127.0.0.1`) فقط، ومنع الربط على `0.0.0.0` أو التعريض لأي شبكة خارجية/مشتركة قبل تنفيذ `Authentication` و`Authorization` ومراجعة أمنية مستقلة.
2. بقاء المصادر التي تفتقر لقيم TTL موثقة في حالة `UNKNOWN_FRESHNESS_POLICY` دون اعتماد أرقام TTL اعتباطية.
3. الالتزام بالمقارنة ضمن نفس العملة حتى توفر مصدر FX معتمد.
