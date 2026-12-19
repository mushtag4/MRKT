# PHASE 01.3 — Database Isolation & Integrity Audit

**التاريخ:** `2026-12-20`  
**الهدف:** إثبات عزل الاختبارات والتنفيذ الحي في Phase 1.3 بالكامل على `mrkt_mig_test_p12` وبقاء قاعدة `mrkt` الرئيسية دون أي تعديل.

---

## 1. مقارنة حالتَي قواعد البيانات (بعد انتهاء جميع اختبارات Phase 1.3 وE2E)

| المؤشر | القاعدة الرئيسية `mrkt` | قاعدة الاختبار المعزولة `mrkt_mig_test_p12` |
|---|---|---|
| **إصدار Alembic** | `b4d2e8f1c903` *(لم يُرقَّ عمدًا)* | `c7e4a9d2f105` *(ترقية Phase 1.3)* |
| **إجمالي `market_listings`** | **`12`** | **`15`** |
| **عروض حقيقية (`is_test_mock=false`)** | **`0`** | **`15`** |
| **عروض تجريبية (`is_test_mock=true`)** | **`12`** | **`0`** |
| **`price_observations`** | **`13`** | **`15`** |
| **`ingestion_runs`** | **`6`** | **`11`** |
| **`telegram_monitor_states`** | غير موجود في `mrkt` | `1` صف (`STOPPED`, `CONNECTED` بعد Reconnect, `@ki_g_19`, `5` دورات، `0` أخطاء) |
| **`telegram_poll_cycles`** | غير موجود في `mrkt` | `5` دورات (`5/5 SUCCEEDED`) |
| **`telegram_poll_pages`** | غير موجود في `mrkt` | `10` صفحات (`2` صفحة/دورة × `5` دورات) |
| **`security_audit_logs`** | **`2`** *(دون تغيير)* | **`4`** (`AUTH_LOGIN_SUCCESS`, `TELEGRAM_MONITOR_STARTED`, `TELEGRAM_MONITOR_STOPPED`, `TELEGRAM_MONITOR_RECONNECTED`) |

---

## 2. سلامة سجل Phase 1.2 السابق (`PlushPepe-1885`)

- التحقق المباشر من `mrkt_mig_test_p12`:
  - `id=240`, `external_listing_id='PlushPepe-1885'`, `price=14000.000000000`, `currency='TON'`, `is_test_mock=False` — **محفوظ ولم يتلف ولم يتحول إلى Mock**.

---

## 3. ضوابط العزل وحماية الإنتاج

1. عدم وجود أي اختبارات تكتب إلى `mrkt` الرئيسية (`test_phase13_telegram_monitoring.py` و`test_telegram_native_poc.py` يتصلان بـ `mrkt_mig_test_p12` داخل معاملات `rollback`).
2. `TelegramMonitoringManager.shutdown()` يتجاوز DB فورًا عندما لا يكون العامل قد بدأ في العملية (`TestClient` لا يلمس `mrkt`).
3. خادم E2E شُغّل بتوجيه صريح لـ `DATABASE_URL` نحو `mrkt_mig_test_p12`.
