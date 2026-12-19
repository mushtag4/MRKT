# PHASE 01 — Telegram Native POC Test Results

**التاريخ:** `2026-12-20`  
**الفرع:** `phase-01-telegram-native-poc`  
**الحالة الإجمالية لمعيار القبول الحي:** **`BLOCKED`** *(لا يُحتسب `PASS` بدون اتصال حي حقيقي بـ Telegram MTProto وجلب عروض حقيقية)*

---

## 1. مصفوفة معايير القبول العشرة (القسم 6 من طلب المهمة)

| # | معيار الاختبار | الحالة | الدليل الفعلي / ملاحظة الصدق |
|---|---|---|---|
| 1 | نجاح اتصال MTProto حقيقي | **`BLOCKED`** | غير متاح بسبب غياب `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, وحساب الاختبار. (`--check` أعاد `BLOCKED`, exit `2`.) |
| 2 | جلب بيانات حقيقية من Telegram (`payments.getResaleStarGifts`) | **`BLOCKED`** | ينتظر بيانات الاعتماد؛ تم التحقق فقط من توقيع TL الفعلي في `Telethon 1.46.0` (Layer 233) واختبار المحلل بكائنات TL مبنية في الذاكرة. |
| 3 | التحقق من صحة الحقول | **`PASS (Offline TL)`** | `test_parse_tl_resale_exact_decimal_and_attributes` + `test_parse_tl_handles_missing_attrs_burned_and_non_unique` (`Decimal` دقيق لـ `StarsAmount` و`StarsTonAmount`، والسمات المفقودة `None`). *الحقول الفعلية من السيرفر الحي تبقى `UNVERIFIED` حتى أول `--fetch`.* |
| 4 | حفظ النتائج في PostgreSQL | **`PASS (Isolated DB)`** | `test_isolated_postgres_live_vs_mock_stale_failed_and_idempotency` على `mrkt_mig_test_p12` (داخل transaction rolled back، `0` صفوف متبقية). |
| 5 | استرجاع البيانات المحفوظة | **`PASS (Isolated DB)`** | تم استرجاع `MarketListing` و`PriceObservation` وتشغيل `FloorPriceService.get_floors` و`CrossMarketComparisonService.compare_listing`. |
| 6 | التمييز بين `LIVE` و`MOCK` (و`STALE` و`FAILED`) | **`PASS (Isolated DB)`** | تم التحقق من `classify_data_origin` و`get_data_origin_summary` (`LIVE=1`, `STALE=1`, `MOCK=1`, `FAILED=1`) + رفض تسرب `MOCK` إلى مصدر `ENABLED` + منع الكتابة فوق `LIVE` بـ `MOCK` أو العكس. |
| 7 | التعامل مع انقطاع الاتصال (`FloodWait`, انتهاء الجلسة, reconnect) | **`PASS (Simulated Transport)`** | `test_mtproto_transport_resolves_gift_id_and_reconnects` + `test_mtproto_transport_handles_session_expiry_and_flood_wait` (reconnect محدود، `disconnect_count`, `SESSION_EXPIRED`, `RATE_LIMITED`). *اختبار الاستمرارية الحي بالزمن الحقيقي يبقى `BLOCKED`.* |
| 8 | عدم تكرار العروض دون داعٍ | **`PASS (Isolated DB)`** | إعادة إدخال نفس الدفعة أعطت `records_created=0`, `records_updated=0`, `observations_recorded=0`. |
| 9 | عدم كشف بيانات المصادقة | **`PASS`** | تشفير `PyNaCl SecretBox` + `repr=False` على الأسرار + `sanitize_error_message` + تحديث `_REDACTED_KEYS` في `audit.py` + حذف `owner_id`/`owner_name`/`owner_address` من `raw_records`. |
| 10 | عدم تنفيذ أي معاملة شراء | **`PASS`** | `test_read_only_boundary_no_purchase_methods` يثبت خلو `TelegramNativeAdapter` و`TelethonMtprotoTransport` من أي دوال شراء/تحويل/إرسال. |

---

## 2. مخرجات الاختبارات الفعلية المنفّذة

### أ. اختبارات POC الجديدة (`backend/tests/test_telegram_native_poc.py`)
```text
8 passed, 1 warning in 1.65s
```
1. `test_parse_tl_resale_exact_decimal_and_attributes` — `PASSED`
2. `test_parse_tl_handles_missing_attrs_burned_and_non_unique` — `PASSED`
3. `test_session_encryption_secretbox_roundtrip_and_tamper_protection` — `PASSED`
4. `test_mtproto_preflight_and_secret_redaction` — `PASSED`
5. `test_mtproto_transport_resolves_gift_id_and_reconnects` — `PASSED`
6. `test_mtproto_transport_handles_session_expiry_and_flood_wait` — `PASSED`
7. `test_read_only_boundary_no_purchase_methods` — `PASSED`
8. `test_isolated_postgres_live_vs_mock_stale_failed_and_idempotency` — `PASSED`

### ب. اختبارات الانحدار (Regression Suite)
الأمر: `pytest tests/test_adapters_poc.py tests/test_ingestion_engine.py tests/test_market_data_foundation.py tests/test_phase_03_3.py tests/test_phase_06_rules.py tests/test_phase09_core_requirements.py -q`
```text
64 passed, 1 warning in 7.60s
```
- **إجمالي الاختبارات الناجحة في هذه المرحلة:** **`72 passed, 0 failed`**.
- **تحذير غير مرتبط:** `StarletteDeprecationWarning` (`httpx` / `httpx2` مع `TestClient`).

### ج. مخرج فحص الجاهزية الحي الفعلي (`scripts/telegram_native_poc.py --check`)
```json
{
  "status": "BLOCKED",
  "telethon": "INSTALLED (Telethon 1.46.0, Layer 233)",
  "session_encryption": "PyNaCl SecretBox (xsalsa20poly1305)",
  "session_file_status": "MISSING",
  "database": "OK (alembic=b4d2e8f1c903)",
  "missing_requirements": [
    "TELEGRAM_LIVE_ENABLED=true",
    "TELEGRAM_API_ID",
    "TELEGRAM_API_HASH",
    "TELEGRAM_SESSION_FILE",
    "TELEGRAM_SESSION_ENCRYPTION_KEY"
  ]
}
```
- **رمز الخروج:** `2` (`BLOCKED`).

### د. التحقق من سلامة قواعد البيانات
- `mrkt_mig_test_p12`: `test_db_listings = 0` (نظيفة بعد التراجع عن المعاملة).
- `mrkt`: `dev_db_listings = 12`, `all_mock = t` (لم تُمسّ ولم يُفقد أي صف).

---

## 3. قياسات الاتصال الحي والاستمرارية (Polling)

**`BLOCKED` — لم تُسجَّل أزمنة استجابة حية من Telegram بعد.** تُملأ هذه الخانة تلقائيًا فور تشغيل المالك لأمر `--fetch` الموضح في [TELEGRAM_INTEGRATION_GUIDE.md](file:///d:/MRKT/TELEGRAM_INTEGRATION_GUIDE.md).
