# تقرير المرحلة 03.2 — محرك استقبال بيانات السوق (Market Data Ingestion Engine)

**المشروع:** MRKT  
**المرحلة:** Phase 03.2 — Market Data Ingestion Engine  
**تاريخ التقرير:** 17 ديسمبر 2026  

---

## 1. المعمارية ومسار البيانات

```mermaid
flowchart LR
    Adapter["MarketplaceReadAdapter (Mock / Approved)"] --> Gate{"SourceStatus Gate"}
    Gate -- "DISABLED / NEEDS_APPROVAL / Live on MOCK_ONLY" --> FailRun["IngestionRun: FAILED"]
    Gate -- "Allowed" --> Fetch["fetch_listings(collection)"]
    Fetch -- "Exception" --> FailRun
    Fetch -- "DTO Batch" --> Loop["Per-Record SAVEPOINT (begin_nested)"]
    Loop -- "Invalid / Non-Mock on MOCK_ONLY" --> Reject["records_rejected += 1 (Rollback SAVEPOINT)"]
    Loop -- "Valid MarketListingDTO" --> Upsert["upsert_listing_detailed"]
    Upsert --> DB[("PostgreSQL: market_listings + price_observations")]
    Loop --> Finish["Finalize IngestionRun (SUCCEEDED / PARTIAL / FAILED)"]
```

### دورة عمل `MarketDataIngestionService` ([`ingestion.py`](file:///d:/MRKT/backend/app/modules/marketplaces/ingestion.py))
1. التحقق من وجود المصدر في `market_data_sources` وإنشاء سجل `IngestionRun` بحالة `RUNNING`.
2. تطبيق بوابة حالة المصدر (`ENABLED`, `DISABLED`, `NEEDS_APPROVAL`, `MOCK_ONLY`) قبل أي اتصال بالـ Adapter.
3. استدعاء `adapter.fetch_listings(collection)` داخل كتلة عزل أخطاء؛ عند فشل المصدر تُسجَّل رسالة الخطأ وتُغلق الدورة بحالة `FAILED` دون التأثير على المصادر الأخرى (`ingest_many`).
4. معالجة كل سجل وارد داخل `SAVEPOINT` مستقل (`db.begin_nested()`):
   - رفض السجلات غير الصالحة أو غير الـ Mock في وضع `MOCK_ONLY` دون إسقاط بقية الدفعة.
   - توحيد الهوية (`GiftIdentityModel`) وتنفيذ `upsert_listing_detailed`.
5. تحديث العدادات (`records_received`, `records_accepted`, `records_rejected`, `records_created`, `records_updated`, `records_upserted`, `observations_recorded`) وإنهاء `IngestionRun` بحالة `SUCCEEDED` أو `PARTIAL` أو `FAILED`.

---

## 2. حالات المصادر المعتمدة

| المصدر | الحالة الافتراضية | السماح بالاتصال الحي |
|---|---|---|
| `mrkt` | `MOCK_ONLY` | محظور تلقائياً حتى الموافقة الرسمية |
| `giftsniper` | `MOCK_ONLY` | محظور تلقائياً حتى توفير مفتاح API رسمي |
| `telegram_native` | `MOCK_ONLY` | محظور تلقائياً حتى اعتماد مسار الوصول والحساب التجريبي |

- الحالات المدعومة في قاعدة البيانات عبر `ck_market_data_sources_status_valid`:
  `ENABLED`, `DISABLED`, `NEEDS_APPROVAL`, `MOCK_ONLY`.

---

## 3. آلية منع التكرار والتعامل مع الأخطاء

- **منع تكرار العروض:** الاعتماد على `UniqueConstraint(source_id, external_listing_id)` في `market_listings` ودالة `upsert_listing_detailed` في [`repository.py`](file:///d:/MRKT/backend/app/modules/listings/repository.py).
- **منع تكرار `PriceObservation`:** تُسجَّل ملاحظة سعر جديدة فقط عند إنشاء عرض جديد أو تغيّر `price` أو `currency` أو `status`، بينما تُعاد نتيجة `unchanged` دون ملاحظة إضافية عند تكرار البيانات نفسها.
- **تجاهل التحديثات المتأخرة:** إذا كان `dto.observed_at < listing.observed_at` تُعاد نتيجة `ignored_stale` دون استبدال السعر الأحدث.
- **عزل الأخطاء:**
  - على مستوى السجل: `db.begin_nested()` (SAVEPOINT).
  - على مستوى المصدر: `ingest_many` يعزل كل مصدر في `IngestionRun` مستقل.

---

## 4. الملفات المضافة والمعدلة والـ Migration

- [`backend/app/modules/marketplaces/models.py`](file:///d:/MRKT/backend/app/modules/marketplaces/models.py): إضافة `SourceStatus`، وعمود `MarketDataSource.status`، وعدادات `IngestionRun` مع قيود `CheckConstraint`.
- [`backend/app/modules/listings/repository.py`](file:///d:/MRKT/backend/app/modules/listings/repository.py): إضافة `UpsertListingResult` و`upsert_listing_detailed` مع الإبقاء على `upsert_listing_with_observation` متوافقاً.
- [`backend/app/modules/marketplaces/ingestion.py`](file:///d:/MRKT/backend/app/modules/marketplaces/ingestion.py): إنشاء `MarketDataIngestionService` و`IngestionTask` و`SourceAccessBlockedError`.
- [`backend/alembic/versions/abff4efed587_add_source_status_and_ingestion_run_.py`](file:///d:/MRKT/backend/alembic/versions/abff4efed587_add_source_status_and_ingestion_run_.py): Migration مطبق فعلياً على PostgreSQL (`abff4efed587 (head)`).
- [`backend/tests/test_ingestion_engine.py`](file:///d:/MRKT/backend/tests/test_ingestion_engine.py): 6 اختبارات تكامل PostgreSQL لنظام الاستقبال.
- [`docs/PHASE-03.2-MARKET-DATA-INGESTION.md`](file:///d:/MRKT/docs/PHASE-03.2-MARKET-DATA-INGESTION.md): هذا التقرير.

---

## 5. نتائج الاختبارات الفعلية (`pytest -v`)

```powershell
cd D:\MRKT\backend
.\.venv\Scripts\pytest.exe -v
```

- **النتيجة الفعلية:** **`29 passed, 1 warning in 2.18s`**
  - `test_health.py`: 2 passed
  - `test_adapters_poc.py`: 14 passed
  - `test_market_data_foundation.py`: 7 passed
  - `test_ingestion_engine.py`: 6 passed (الدفعة + Idempotency + تحديث السعر + تجاهل السجلات القديمة + رفض سجل غير صالح دون إسقاط الدفعة + عزل فشل مصدر + حظر `MOCK_ONLY`/`NEEDS_APPROVAL` حياً + سلامة Transaction عند `rollback`).
- **التحذيرات:** تحذير واحد فقط (`StarletteDeprecationWarning` من `fastapi.testclient`).

---

## 6. القيود المتبقية

- استقبال البيانات في هذه المرحلة مقتصر على بيانات `Mock` (`allow_mock=True`) دون أي اتصال HTTP حي أو مفاتيح API أو جلسات Telegram.
- لا يوجد Scheduler أو Background Workers في هذه المرحلة.
- لم يبدأ بعد محرك مقارنة الأسعار أو تحويل العملات (`FX Service`) — مؤجل لما بعد Phase 03.2.
