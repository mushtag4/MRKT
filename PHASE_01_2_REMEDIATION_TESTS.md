# PHASE 01.2 Remediation — Detailed Test Results

**التاريخ:** `2026-12-20`  
**الفرع:** `phase-01-telegram-native-poc`  
**النتيجة الإجمالية:** **`74 passed, 0 failed`** *(مع إثبات الثبات عبر تشغيلين متتاليين)*

---

## 1. مقارنة النتائج قبل المعالجة وبعدها

| الحزمة / الاختبار | قبل المعالجة | بعد المعالجة (التشغيل 1) | بعد المعالجة (التشغيل 2) |
|---|---|---|---|
| `test_isolated_postgres_live_vs_mock_stale_failed_and_idempotency` | **FAILED** (`assert 2 == 1`) | **PASSED** (`3.47s`) | **PASSED** (`1.74s`) |
| `tests/test_telegram_native_poc.py` (كاملة) | **7 passed, 1 failed** | **10 passed** (`2.34s`) | **10 passed** (`2.50s`) |
| اختبارات الانحدار (`ingestion`, `monitoring`, `floor`, `rules`, `phase09`) | — | **64 passed** (`10.68s`) | — |

---

## 2. تغطية الاختبارات المطلوبة (البنود 1–7)

| # | الاختبار المطلوب | اسم الاختبار / التحقق الفعلي | النتيجة |
|---|---|---|---|
| 1 | الاختبار الفاشل بعد الإصلاح | `test_isolated_postgres_live_vs_mock_stale_failed_and_idempotency` (مرتين متتاليتين) | **PASSED (2/2)** |
| 2 | الاختبارات الثمانية الأصلية + الاختباران المضافان | `pytest tests/test_telegram_native_poc.py -v` (مرتين متتاليتين) | **PASSED (10/10 × 2)** |
| 3 | اختبارات الانحدار المرتبطة بـ ingestion وmonitoring وfloor service | `pytest tests/test_adapters_poc.py tests/test_ingestion_engine.py tests/test_market_data_foundation.py tests/test_phase_03_3.py tests/test_phase_06_rules.py tests/test_phase09_core_requirements.py -q` | **PASSED (64/64)** |
| 4 | اختبار وجود سجل `telegram_native` حقيقي مسبقًا في قاعدة الاختبار | `test_existing_live_telegram_native_record_remains_intact_and_non_mock` | **PASSED** |
| 5 | اختبار تصنيف سجل حديث `LIVE` وسجل قديم `STALE` وفق `TTL=120s` | `test_telegram_native_freshness_ttl_live_vs_stale_and_mock_exclusion` (يشمل أيضًا إثبات أن `PlushPepe-1885` الحقيقي يصنّف `STALE` أمام التوقيت الحالي) | **PASSED** |
| 6 | اختبار عدم تسرب `Mock` إلى استعلامات `Live` | `test_telegram_native_freshness_ttl_live_vs_stale_and_mock_exclusion` + `test_isolated_postgres_live_vs_mock_stale_failed_and_idempotency` (`FloorPriceService` و`CrossMarketComparisonService` مع `include_mock=False`) | **PASSED** |
| 7 | التحقق من بقاء `PlushPepe-1885` وسلامة `mrkt` الرئيسية | فحص SQL مباشر بعد التشغيلين: `PlushPepe-1885` (`id=240`, `14000 TON`, `is_test_mock=False`)، و`mrkt` (`12` صفًا، `0` live، `12` mock، `6` runs) | **PASSED** |

---

## 3. قائمة اختبارات `tests/test_telegram_native_poc.py` (10/10)

1. `test_parse_tl_resale_exact_decimal_and_attributes` — **PASSED**
2. `test_parse_tl_handles_missing_attrs_burned_and_non_unique` — **PASSED**
3. `test_session_encryption_secretbox_roundtrip_and_tamper_protection` — **PASSED**
4. `test_mtproto_preflight_and_secret_redaction` — **PASSED**
5. `test_mtproto_transport_resolves_gift_id_and_reconnects` — **PASSED**
6. `test_mtproto_transport_handles_session_expiry_and_flood_wait` — **PASSED**
7. `test_read_only_boundary_no_purchase_methods` — **PASSED**
8. `test_isolated_postgres_live_vs_mock_stale_failed_and_idempotency` — **PASSED** *(Run 1 & Run 2)*
9. `test_existing_live_telegram_native_record_remains_intact_and_non_mock` — **PASSED** *(Run 1 & Run 2)*
10. `test_telegram_native_freshness_ttl_live_vs_stale_and_mock_exclusion` — **PASSED** *(Run 1 & Run 2)*

*(تحذير غير مرتبط في pytest: `StarletteDeprecationWarning` من `fastapi/testclient.py` حول `httpx`/`httpx2`.)*
