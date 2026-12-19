# PHASE 01.2 — Test & Verification Results

**التاريخ:** `2026-12-20`  
**الفرع:** `phase-01-telegram-native-poc`  
**نتيجة المرحلة:** **`LIVE_FETCH_SUCCESS`**

---

## 1. فحوص ما قبل التنفيذ وعزل قواعد البيانات

| الفحص | النتيجة | التفاصيل الفعلية |
|---|---|---|
| الفرع الحالي | **PASS** | `phase-01-telegram-native-poc` (دون فقدان أي ملفات سابقة: `86` ملفًا في `git status`) |
| الجلسة المشفرة | **PASS** | `D:\MRKT_SECRETS\tg_poc.session.enc` موجودة، و`TELEGRAM_LIVE_ENABLED=true` |
| فحص الجاهزية `--check` | **PASS** | `status="READY_FOR_LIVE_PROBE"`, `session_file_status="ENCRYPTED_FILE_VALID"`, `telethon="INSTALLED (Telethon 1.46.0, Layer 233)"`, `missing_requirements=[]`, `EXIT_CODE=0` |
| عزل القاعدة الرئيسية `mrkt` | **PASS** | قبل الجلب: `12` صفًا (`mock=12, live=0`), `runs=6` — بعد الجلب: `12` صفًا (`mock=12, live=0`), `runs=6` |
| حالة قاعدة الاختبار `mrkt_mig_test_p12` قبل الجلب | **PASS** | `alembic=b4d2e8f1c903`, `listings=0`, `observations=0`, `runs=0`, `sources=[]` |

---

## 2. اختبار الجلب الحي المحدود (`--fetch`)

- **الأمر:** `.\.venv\Scripts\python.exe scripts\telegram_native_poc.py --fetch --collection "Plush Pepe" --limit 1 --polls 1 --db-url <mrkt_mig_test_p12>`
- **رمز الخروج:** `0` (`status: "PASS"`)
- **النتيجة:**
  - `catalog_gifts_count=151` (`payments.getStarGifts`)
  - `total_available_count=106`, `next_offset_present=true` (`payments.getResaleStarGifts`)
  - `latency_ms=837.32`, `connection_state="CONNECTED"`, `disconnect_count=0`, `error=null`
  - `run_id=129`, `status="SUCCEEDED"`, `records_received=1`, `records_accepted=1`, `records_rejected=0`, `records_created=1`, `observations_recorded=1`

---

## 3. اختبار الحفظ والاسترجاع وتصنيف `LIVE` من `mrkt_mig_test_p12`

- **النتيجة:** **`PASS`**
  - استُرجع السجل `id=240` (`external_listing_id="PlushPepe-1885"`, `Plush Pepe` / `Poison Dart` / `Rosewood` / `Coconut`, `gift_number=1885`, `price=14000.000000000`, `currency="TON"`, `status="ACTIVE"`, `is_test_mock=False`).
  - استُرجع سجل المراقبة `PriceObservation` `id=207` (`listing_id=240`, `source_type="resale_listing"`, `is_test_mock=False`).
  - `classify_data_origin(..., ttl_map={"telegram_native": 300}) == DataOriginState.LIVE`
  - `MonitoringQueryService.get_data_origin_summary(db, ttl_map={"telegram_native": 300}) == {"LIVE": 1, "MOCK": 0, "STALE": 0, "FAILED": 0}`
  - `FloorPriceService.get_floors(db, collection="Plush Pepe", include_mock=False, ttl_map={"telegram_native": 300})` أعاد `telegram_native / TON / 14000.000000000 / eligible_count=1`.

---

## 4. اختبارات الوحدة والتكامل الآلية (`pytest tests/test_telegram_native_poc.py -q`)

- **النتيجة:** **`7 passed, 1 failed, 1 warning in 2.40s`**
  - **الناجحة (7/8):**
    1. `test_parse_tl_resale_exact_decimal_and_attributes` — **PASSED**
    2. `test_parse_tl_handles_missing_attrs_burned_and_non_unique` — **PASSED**
    3. `test_session_encryption_secretbox_roundtrip_and_tamper_protection` — **PASSED**
    4. `test_mtproto_preflight_and_secret_redaction` — **PASSED**
    5. `test_mtproto_transport_resolves_gift_id_and_reconnects` — **PASSED**
    6. `test_mtproto_transport_handles_session_expiry_and_flood_wait` — **PASSED**
    7. `test_read_only_boundary_no_purchase_methods` — **PASSED**
  - **الفاشل (1/8) وتفسيره الدقيق:**
    8. `test_isolated_postgres_live_vs_mock_stale_failed_and_idempotency` — **FAILED** (`AssertionError: assert 2 == 1` عند `assert summary["STALE"] == 1`).  
       **السبب:** الاختبار يفترض خلو قاعدة `mrkt_mig_test_p12` من أي صفوف سابقة، ويمرر `ttl_map={"telegram_native_p1_test": 120, "mock_p1_test": 120}` فقط. بعد التزام الصف الحقيقي من مصدر `telegram_native` في `mrkt_mig_test_p12` ضمن Phase 1.2 (ولأننا التزمنا بعدم مسح البيانات)، رأى استعلام `get_data_origin_summary` صف `telegram_native` الحقيقي وصنّفه `STALE` لغياب `telegram_native` عن `ttl_map` الاختباري، فارتفع عداد `STALE` من `1` إلى `2`.
