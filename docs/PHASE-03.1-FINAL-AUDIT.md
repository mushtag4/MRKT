# تقرير التدقيق النهائي لقاعدة البيانات — PHASE-03.1-FINAL-AUDIT

**المشروع:** MRKT  
**المرحلة:** Phase 03.1 — Market Data Foundation & Database Design  
**تاريخ التدقيق:** 17 ديسمبر 2026  

---

## 1. الملفات التي تمت مراجعتها

- [`backend/app/modules/marketplaces/models.py`](file:///d:/MRKT/backend/app/modules/marketplaces/models.py)
- [`backend/app/modules/gifts/models.py`](file:///d:/MRKT/backend/app/modules/gifts/models.py)
- [`backend/app/modules/listings/models.py`](file:///d:/MRKT/backend/app/modules/listings/models.py)
- [`backend/app/modules/pricing/models.py`](file:///d:/MRKT/backend/app/modules/pricing/models.py)
- [`backend/app/modules/listings/repository.py`](file:///d:/MRKT/backend/app/modules/listings/repository.py)
- [`backend/alembic/env.py`](file:///d:/MRKT/backend/alembic/env.py)
- [`backend/alembic/versions/7c11ea219f83_create_market_data_foundation_tables.py`](file:///d:/MRKT/backend/alembic/versions/7c11ea219f83_create_market_data_foundation_tables.py)
- [`backend/tests/test_market_data_foundation.py`](file:///d:/MRKT/backend/tests/test_market_data_foundation.py)

---

## 2. نتائج نقاط التدقيق الإلزامية

### 2.1 فرادة هوية الهدية (`Gift Identity Uniqueness`)
- **التحقق المباشر من PostgreSQL (`pg_constraint`):**
  ```text
  uq_gift_identities_exact_attrs | UNIQUE NULLS NOT DISTINCT (collection_id, model, backdrop, symbol)
  ```
- **الاختبار الفعلي (`test_nulls_not_distinct_prevents_duplicate_null_trait_identity`):** تم التحقق من رفض التكرار عبر `IntegrityError` في جميع الحالات:
  - وجود جميع الخصائص.
  - كون `model` فارغاً (`NULL`).
  - كون `backdrop` فارغاً (`NULL`).
  - كون `symbol` فارغاً (`NULL`).
  - وجود أكثر من خاصية فارغة أو جميعها `NULL`.

### 2.2 سياسة Append-Only في `price_observations`
- **على مستوى Repository:** لا توجد أي دوال تعديل (`UPDATE`) أو حذف (`DELETE`) لـ `PriceObservation` في [`repository.py`](file:///d:/MRKT/backend/app/modules/listings/repository.py)؛ الإضافة تتم عبر `db.add(observation)` فقط.
- **على مستوى قاعدة البيانات (PostgreSQL):** **لا يوجد حالياً Trigger أو Rule في PostgreSQL يمنع `UPDATE` أو `DELETE` مباشرةً** على جدول `price_observations` (هذا قيد موثق بصراحة، والحماية الحالية مطبّقة على مستوى طبقة التطبيق/Repository فقط).

### 2.3 منع تكرار ملاحظات الأسعار (`Duplicate Price Observations`)
- **الخلل المكتشف:** في النسخة الأولية من `upsert_listing_with_observation`، كان استدعاؤها بالبيانات نفسها ينشئ صف `PriceObservation` جديداً في كل مرة دون داعٍ.
- **الإصلاح المنفذ في [`repository.py`](file:///d:/MRKT/backend/app/modules/listings/repository.py):**
  - عند إنشاء `MarketListing` جديد: تُسجَّل ملاحظة سعر ابتدائية دائماً.
  - عند وجود `MarketListing` مسبقاً:
    - إذا كان `dto.observed_at < listing.observed_at` (بيانات متأخرة الترتيب)، يتم تجاهل التحديث دون إنشاء ملاحظة.
    - تُسجَّل ملاحظة `PriceObservation` جديدة **فقط** إذا تغير `price` أو `currency` أو `status`.
    - عند تكرار الاستدعاء بالبيانات نفسها (تحديث `observed_at` فقط دون تغير السعر/العملة/الحالة)، لا يُنشأ سجل تاريخي مكرر وتُعاد `(listing, None)`.
- **الاختبار الفعلي:** نجح `test_upsert_listing_deduplicates_and_preserves_price_history` بالتحقق من: إدراج أولي (1) -> تغير السعر (2) -> إعادة إرسال نفس السعر والحالة (بقي العدد 2) -> تغير الحالة إلى `SOLD` (3).

### 2.4 حداثة العروض (`Listing Freshness`)
- تم التحقق عبر `test_list_fresh_active_listings_filters_stale_expired_sold_and_mock` و`test_freshness_ttl_boundary_and_timezone_utc_handling` من:
  - حد `TTL` الدقيق (`observed_at == now - ttl` مقبول، وأقدم بثانية واحدة يُستبعد).
  - استبعاد العروض المنتهية (`expires_at <= now`).
  - استبعاد العروض غير المتاحة (`SOLD`, `EXPIRED`, `UNAVAILABLE`).
  - توحيد المقارنة بتوقيت UTC حتى عند تمرير توقيت مختلف مثل `+03:00`.

### 2.5 قيود قاعدة البيانات (`Database Constraints`)
- تم التحقق على PostgreSQL الفعلي من:
  - `price > 0` (`ck_market_listings_price_positive`, `ck_price_observations_price_positive`).
  - العملات المدعومة `('TON', 'STARS', 'GRAM')`.
  - منع تكرار `(source_id, external_listing_id)` (`uq_market_listings_source_external_id`).
  - سلامة `ForeignKey` (`ON DELETE RESTRICT` للمصادر والهدايا، و`SET NULL` لـ `listing_id`/`ingestion_run_id`).
  - دقة `Numeric(24, 9)` مع `Decimal`.

### 2.6 اختبار Migration (`upgrade` / `downgrade`) على قاعدة معزولة
تم اختبار Migration على قاعدة اختبار منفصلة `mrkt_migration_test` (دون المساس بقاعدة التطوير `mrkt` ثم حذف قاعدة الاختبار):
- `alembic upgrade head` -> نجح (`-> 7c11ea219f83`).
- `alembic downgrade -1` -> نجح (`7c11ea219f83 -> base`).
- `alembic upgrade head` -> نجح (`-> 7c11ea219f83 (head)`).

### 2.7 تحليل ومعالجة تحذيرات Pytest الأربعة
1. **3 تحذيرات `SAWarning: transaction already deassociated from connection`:**
   - **السبب:** استدعاء `db_session.rollback()` بعد `IntegrityError` داخل اختبار يستخدم fixture تُنهي المعاملة الخارجية أيضاً.
   - **المعالجة:** استخدام `db_session.begin_nested()` (SAVEPOINT) حول عمليات اختبار `IntegrityError` والتحقق من `if transaction.is_active:` في الـ fixture. **اختفت التحذيرات الثلاثة بالكامل.**
2. **تحذير واحد `StarletteDeprecationWarning`:**
   - **السبب:** قادم من `fastapi/testclient.py` (إصدار `fastapi 0.168.1`) بشأن استخدام `httpx` مقابل `httpx2`، وهو خارج نطاق كود المشروع وبقي كما هو دون إخفاء.

---

## 3. نتيجة الاختبارات النهائية

```powershell
cd D:\MRKT\backend
.\.venv\Scripts\pytest.exe -v
```

- **النتيجة الفعلية:** **`23 passed, 1 warning in 0.68s`**
  - `test_health.py`: 2 passed
  - `test_adapters_poc.py`: 14 passed
  - `test_market_data_foundation.py`: 7 passed

---

## 4. القيود المتبقية
- حماية جدول `price_observations` من `UPDATE`/`DELETE` مطبّقة على مستوى طبقة `Repository` فقط، وليس عبر Trigger في PostgreSQL.

---

## 5. القرار النهائي

**القرار:** **`ACCEPTED`**

تمت معالجة جميع الملاحظات المكتشفة والتحقق الفعلي من القيود و`NULLS NOT DISTINCT` و`upgrade/downgrade` على PostgreSQL، مع نجاح جميع الاختبارات الـ 23.
