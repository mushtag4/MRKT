# تقرير المرحلة 03.1 — أساس بيانات السوق وتصميم قاعدة البيانات

**المشروع:** MRKT  
**المرحلة:** Phase 03.1 — Market Data Foundation & Database Design  
**تاريخ التقرير:** 17 ديسمبر 2026  

---

## 1. مخطط الجداول والعلاقات

```mermaid
erDiagram
    market_data_sources ||--o{ ingestion_runs : "logs"
    market_data_sources ||--o{ market_listings : "provides"
    market_data_sources ||--o{ price_observations : "records"
    gift_collections ||--o{ gift_identities : "contains"
    gift_identities ||--o{ market_listings : "listed_as"
    gift_identities ||--o{ price_observations : "priced_for"
    market_listings ||--o{ price_observations : "tracks_history"
    ingestion_runs ||--o{ market_listings : "last_updated_by"
    ingestion_runs ||--o{ price_observations : "captured_in"
```

### تفاصيل الجداول الستة

1. **`market_data_sources`** ([`marketplaces/models.py`](file:///d:/MRKT/backend/app/modules/marketplaces/models.py))
   - `id` (PK, BigInteger), `code` (Unique, String(64)), `name`, `is_read_only`, `is_enabled`, `created_at` (UTC), `updated_at` (UTC).
2. **`ingestion_runs`** ([`marketplaces/models.py`](file:///d:/MRKT/backend/app/modules/marketplaces/models.py))
   - `id` (PK, BigInteger), `source_id` (FK -> `market_data_sources.id`, `ON DELETE RESTRICT`), `status`, `started_at` (UTC), `finished_at` (UTC), `records_received` (`>= 0`), `records_upserted` (`>= 0`), `error_message`, `is_test_mock`.
3. **`gift_collections`** ([`gifts/models.py`](file:///d:/MRKT/backend/app/modules/gifts/models.py))
   - `id` (PK, BigInteger), `slug` (Unique, String(128)), `name` (String(128)), `created_at` (UTC), `updated_at` (UTC).
4. **`gift_identities`** ([`gifts/models.py`](file:///d:/MRKT/backend/app/modules/gifts/models.py))
   - `id` (PK, BigInteger), `collection_id` (FK -> `gift_collections.id`, `ON DELETE RESTRICT`), `model`, `backdrop`, `symbol`, `created_at` (UTC).
   - **قيد الفرادة:** `uq_gift_identities_exact_attrs` على `(collection_id, model, backdrop, symbol)` مع `postgresql_nulls_not_distinct=True` لمنع تكرار الهوية حتى عند وجود قيم `NULL`.
5. **`market_listings`** ([`listings/models.py`](file:///d:/MRKT/backend/app/modules/listings/models.py))
   - `id` (PK, BigInteger), `source_id` (FK), `external_listing_id` (String(255)), `gift_identity_id` (FK), `gift_number`, `price` (`Numeric(24, 9)`), `currency` (`TON`/`STARS`/`GRAM`), `fees` (`Numeric(24, 9)`), `status` (`ACTIVE`/`SOLD`/`EXPIRED`/`UNAVAILABLE`), `observed_at` (UTC), `expires_at` (UTC), `last_ingestion_run_id` (FK `SET NULL`), `is_test_mock`, `created_at` (UTC), `updated_at` (UTC).
   - **قيد منع التكرار:** `uq_market_listings_source_external_id` على `(source_id, external_listing_id)`.
   - **قيود الجودة (DB CheckConstraints):** `price > 0`، و`fees IS NULL OR fees >= 0`، و`currency IN ('TON', 'STARS', 'GRAM')`، و`status IN ('ACTIVE', 'SOLD', 'EXPIRED', 'UNAVAILABLE')`.
   - **فهارس المقارنة:** `ix_market_listings_gift_status_observed` و`ix_market_listings_source_status`.
6. **`price_observations`** ([`pricing/models.py`](file:///d:/MRKT/backend/app/modules/pricing/models.py))
   - جدول **Append-Only** لحفظ تاريخ تغير الأسعار دون حذف أو استبدال السجلات القديمة.
   - `id` (PK, BigInteger), `source_id` (FK), `gift_identity_id` (FK), `listing_id` (FK `SET NULL`), `ingestion_run_id` (FK `SET NULL`), `price` (`Numeric(24, 9)` > 0), `currency` (`TON`/`STARS`/`GRAM`), `source_type`, `observed_at` (UTC), `is_test_mock`, `created_at` (UTC).

---

## 2. قرارات التصميم

- **الدقة المالية (`Numeric(24, 9)` + `Decimal`):** لتجنب أخطاء الفاصلة العائمة (`Float`) وفق `NFR-08` ودعم كسور `TON` (9 خانات عشرية) و`Stars`.
- **تطابق الهوية الدقيقة (`Collection + Model + Backdrop + Symbol`):** استخدام `postgresql_nulls_not_distinct=True` في PostgreSQL 16 يضمن عدم إنشاء صفين مكررين عند غياب بعض السمات الاختيارية، مع فصل الهدايا المختلفة في أي سمة.
- **منع التكرار مع حفظ التاريخ:** `upsert_listing_with_observation` في [`repository.py`](file:///d:/MRKT/backend/app/modules/listings/repository.py) يحدّث `market_listings` استناداً إلى `(source_id, external_listing_id)` ويُدرج صفاً جديداً في `price_observations` في كل مرة.
- **عزل بيانات الاختبار والحداثة:** حقل `is_test_mock` يفصل بيانات الاختبار، ودالة `list_fresh_active_listings` تستبعد العروض المنتهية والقديمة (`TTL`) والمباعة وبيانات Mock افتراضياً.

---

## 3. ملفات الكود الجديدة والمعدلة

- [`backend/app/modules/marketplaces/models.py`](file:///d:/MRKT/backend/app/modules/marketplaces/models.py) (جديد)
- [`backend/app/modules/gifts/models.py`](file:///d:/MRKT/backend/app/modules/gifts/models.py) (جديد)
- [`backend/app/modules/listings/models.py`](file:///d:/MRKT/backend/app/modules/listings/models.py) (جديد)
- [`backend/app/modules/pricing/models.py`](file:///d:/MRKT/backend/app/modules/pricing/models.py) (جديد)
- [`backend/app/modules/listings/repository.py`](file:///d:/MRKT/backend/app/modules/listings/repository.py) (جديد)
- [`backend/alembic/env.py`](file:///d:/MRKT/backend/alembic/env.py) (معدّل لاستيراد نماذج الوحدات في `target_metadata`)
- [`backend/alembic/versions/7c11ea219f83_create_market_data_foundation_tables.py`](file:///d:/MRKT/backend/alembic/versions/7c11ea219f83_create_market_data_foundation_tables.py) (Migration جديد)
- [`backend/tests/test_market_data_foundation.py`](file:///d:/MRKT/backend/tests/test_market_data_foundation.py) (اختبارات تكامل PostgreSQL جديدة)
- [`docs/PHASE-03.1-MARKET-DATA-FOUNDATION.md`](file:///d:/MRKT/docs/PHASE-03.1-MARKET-DATA-FOUNDATION.md) (هذا التقرير)

---

## 4. Migrations

- تم توليد Migration عبر `alembic revision --autogenerate -m "create market data foundation tables"`:
  - الملف: `7c11ea219f83_create_market_data_foundation_tables.py`
- تم تطبيقه فعلياً على قاعدة البيانات المحلية (`PostgreSQL 16` في Docker):
  - `alembic upgrade head` -> `Running upgrade  -> 7c11ea219f83, create market data foundation tables`
  - `alembic current` -> `7c11ea219f83 (head)`

---

## 5. نتائج الاختبارات الفعلية

تم تشغيل كامل اختبارات Backend (`pytest -v`) ضد PostgreSQL المحلي (مع rollback تلقائي لكل اختبار):

- **النتيجة الفعلية:** **`22 passed, 4 warnings in 0.56s`**
  - `test_health.py` (2 passed)
  - `test_adapters_poc.py` (14 passed)
  - `test_market_data_foundation.py` (6 passed):
    - إنشاء `GiftCollection` و`GiftIdentityModel` وإعادة استخدام الهوية المطابقة وفصل أي اختلاف في `Model/Backdrop/Symbol`.
    - منع تكرار الهويات ذات السمات `NULL` عبر `NULLS NOT DISTINCT`.
    - حفظ وتحديث `MarketListing` ومنع التكرار مع حفظ عدة `PriceObservation` تاريخية.
    - رفض الإدخال المكرر مباشرة عبر `IntegrityError`.
    - رفض الأسعار السالبة والعملات غير المدعومة والـ Foreign Keys غير الصالحة عبر قيود PostgreSQL.
    - استبعاد العروض القديمة (`TTL`) والمنتهية والمباعة و`is_test_mock=True` في `list_fresh_active_listings`.

---

## 6. المشكلات والقيود المتبقية

- لم يُبنَ بعد محرك مقارنة الأسعار أو تحويل العملات (`FX Service`) أو استقبال البيانات الحي من الأسواق (مؤجل للخطوات التالية بعد Phase 03.1).
- بوابات الاعتماد الخارجية من المرحلة الثانية (`MRKT`، `GiftSniper`، `Telegram`) ما زالت بانتظار المفاتيح والموافقات الرسمية.
