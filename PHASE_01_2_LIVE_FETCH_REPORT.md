# PHASE 01.2 — First Real Telegram Gift Fetch Report (READ-ONLY)

**التاريخ:** `2026-12-20`  
**الفرع:** `phase-01-telegram-native-poc`  
**الحالة الرسمية للمرحلة (`Phase 1.2`):** **`LIVE_FETCH_SUCCESS`** *(قراءة حية واحدة محدودة `READ-ONLY` + حفظ واسترجاع في قاعدة اختبار معزولة)*  
**الحالة ضمن المقياس المعتمد:** `READY_FOR_LIVE_PROBE` ← **`LIVE_FETCH_SUCCESS`** *(وليست `LIVE_FETCH_EMPTY` أو `LIVE_FETCH_FAILED` أو `BLOCKED`)*

---

## 1. قاعدة البيانات المستخدمة وإثبات العزل

| البند | قاعدة الاختبار المعزولة (`mrkt_mig_test_p12`) | القاعدة الرئيسية (`mrkt`) |
|---|---|---|
| **الاستخدام في Phase 1.2** | **مستخدمة فعليًا عبر `--db-url`** | **غير مستخدمة ولم تُمسّ نهائيًا** |
| **إصدار Alembic** | `b4d2e8f1c903` | `b4d2e8f1c903` |
| **الصفوف قبل الجلب** | `market_listings=0`, `price_observations=0`, `ingestion_runs=0`, `market_data_sources=[]` *(وصف مجموعة/هوية قديم `concpepe` لم يُحذف)* | `market_listings=12` (`mock=12, live=0`), `ingestion_runs=6`, مصادر `mock_alpha`/`mock_beta` (`MOCK_ONLY`) |
| **الصفوف بعد الجلب** | `market_listings=1` (`is_test_mock=false`), `price_observations=1`, `ingestion_runs=1` (`id=129`), `market_data_sources=1` (`telegram_native`) | **`market_listings=12` (`mock=12, live=0`), `ingestion_runs=6` — مطابقة 100% قبل وبعد** |

- **آلية العزل:** تم تمرير عنوان قاعدة الاختبار المعزولة `mrkt_mig_test_p12` عبر `--db-url`، ولم يُنفّذ أي Migration أو حذف بيانات موجودة.

---

## 2. واجهات Telegram التي تم استدعاؤها فعليًا

1. **`payments.getStarGifts(hash=0)`** — لاكتشاف الكتالوج الفعلي ومعرف المجموعة الرقمي (`gift_id`) من Telegram مباشرة.
2. **`payments.getResaleStarGifts(gift_id=5936013938331222567, offset="", limit=1, attributes_hash=0)`** — وفق توقيع Telethon `1.46.0` (Layer `233`) للقراءة فقط.

---

## 3. عدد الطلبات المنفذة

- **أمر التنفيذ الموثق:**
  ```powershell
  .\.venv\Scripts\python.exe scripts\telegram_native_poc.py --fetch --collection "Plush Pepe" --limit 1 --polls 1 --db-url <isolated_mrkt_mig_test_p12_url>
  ```
- **الطلبات المنفذة:**
  - `1` استدعاء إلى `payments.getStarGifts` (لاكتشاف الكتالوج وتخزين `gift_id` في الذاكرة).
  - `1` استدعاء إلى `payments.getResaleStarGifts` (`--polls 1 --limit 1`).
- **لا يوجد** Polling مستمر أو Scheduler أو حلقات إعادة طلب مكثفة.

---

## 4. عدد النتائج المستلمة من Telegram

- **`catalog_gifts_count`:** `151` هدية في كتالوج `payments.getStarGifts`.
- **`total_available_count`:** `106` عرض إعادة بيع متاح لمجموعة `Plush Pepe` (`next_offset_present: true`).
- **`records_received`:** `1` سجل فعلي (بحد أقصى `--limit 1` كأقل حجم يسمح به التنفيذ الحالي).
- **`records_accepted`:** `1` | **`records_rejected`:** `0` | **`skipped_non_unique_or_unpriced`:** `0`.

---

## 5. عدد السجلات المحفوظة والمسترجعة

في قاعدة الاختبار المعزولة `mrkt_mig_test_p12`:
- **`market_data_sources`:** `1` (`code="telegram_native"`, `status="ENABLED"`, `is_read_only=true`, `is_enabled=true`).
- **`ingestion_runs`:** `1` (`id=129`, `status="SUCCEEDED"`, `is_test_mock=false`, `records_created=1`, `records_updated=0`, `observations_recorded=1`).
- **`market_listings`:** `1` (`id=240`, `external_listing_id="PlushPepe-1885"`, `is_test_mock=false`).
- **`price_observations`:** `1` (`id=207`, `listing_id=240`, `source_type="resale_listing"`, `is_test_mock=false`).
- **الاسترجاع والمقارنة:** تمت إعادة قراءة السجل من PostgreSQL عبر SQLAlchemy ومطابقته مع استجابة Telegram الأصلية بنسبة 100%، وتصنيفه كـ `LIVE` عبر `classify_data_origin` و`MonitoringQueryService.get_data_origin_summary` (`LIVE=1, MOCK=0, STALE=0, FAILED=0`) و`FloorPriceService.get_floors(..., include_mock=False)`.

---

## 6. أمثلة من الحقول الحقيقية (دون أي بيانات حساسة)

*(تم حجب `owner_id` و`owner_name` و`owner_address` برمجيًا؛ لم تُسجّل أي أسرار أو رموز مصادقة.)*

| الحقل | القيمة الحقيقية من Telegram | القيمة المسترجعة من `mrkt_mig_test_p12` |
|---|---|---|
| `tl_type` | `StarGiftUnique` | — |
| `id` (معرف النسخة) | `6030347144026653411` | — |
| `gift_id` (معرف المجموعة) | `5936013938331222567` | — |
| `external_listing_id` / `slug` | `PlushPepe-1885` | `PlushPepe-1885` |
| `collection` / `title` | `Plush Pepe` | `Plush Pepe` |
| `model` | `Poison Dart` | `Poison Dart` |
| `backdrop` | `Rosewood` | `Rosewood` |
| `symbol` | `Coconut` | `Coconut` |
| `num` / `gift_number` | `1885` | `1885` |
| `status` | `ACTIVE` (`burned=false`) | `ACTIVE` |
| `is_test_mock` | `false` | `false` |
| `observed_at` | `2026-12-19T21:38:53.632094+00:00` | `2026-12-19T21:38:53.632094+00:00` |
| `availability_issued` / `total` | `2825` / `2861` | — |
| `offer_min_stars` | `null` | — |

---

## 7. العملات والأسعار كما وردت من المصدر

- **القيم الواردة في `resell_amount` من Telegram:**
  - `713505` بعملة `STARS`
  - `14000` بعملة `TON`
- **حقل `resale_ton_only`:** `true`
- **القيمة والعملة المحفوظة في `MarketListing` و`PriceObservation`:** `14000.000000000` بعملة `TON` (تم اختيار `TON` احترامًا لـ `resale_ton_only=true` مع الاحتفاظ بالقيمة والعملة الأصلية دون أي تحويل بين `STARS` و`TON`).
- **الحقول الإضافية في البيانات الوصفية الخام:** `value_amount=757200`, `value_currency="USD"`, `value_usd_amount=757200` (بقيت في المخرجات الوصفية الخام ولم تُحوّل أو تُخزن كسعر عرض).

---

## 8. الأخطاء وحدود Telegram

- **الأخطاء:** `0` (`error: null`).
- **حالة الاتصال:** `CONNECTED`، `disconnect_count: 0`.
- **زمن الاستجابة للجولة (`latency_ms`):** `837.32 ms`.
- **`FloodWaitError` / حدود المعدل:** لم يظهر أي `FloodWaitError` مع طلب واحد محدود (`--polls 1 --limit 1`).

---

## 9. ملخص نتائج الاختبارات

راجع التفاصيل الكاملة في [PHASE_01_2_TEST_RESULTS.md](file:///d:/MRKT/PHASE_01_2_TEST_RESULTS.md):
- فحص الجاهزية `--check`: **`READY_FOR_LIVE_PROBE`** (`EXIT_CODE=0`).
- الجلب الحي المحدود `--fetch`: **`PASS`** (`EXIT_CODE=0`, `status="SUCCEEDED"`).
- استرجاع DB وتصنيف `LIVE` وفحص عدم تسرب `MOCK`: **`PASS`**.
- التحقق من بقاء `mrkt` الرئيسية سليمة (`12` mock, `0` live): **`PASS`**.
- حزمة `pytest tests/test_telegram_native_poc.py`: **`7 passed, 1 failed`** *(سبب الفشل الوحيد في `test_isolated_postgres_live_vs_mock_stale_failed_and_idempotency` هو وجود الصف الحي الملتزم به في `mrkt_mig_test_p12` وعدم إدراج `telegram_native` في `ttl_map` الثابت داخل ذلك الاختبار)*.

---

## 10. القيود والبيانات غير المغطاة في هذه المرحلة

1. **نطاق الجلب:** طلب واحد فقط (`--polls 1`, `--limit 1`) لمجموعة واحدة (`Plush Pepe`) من أصل `106` عرضًا متاحًا في تلك المجموعة و`151` هدية في الكتالوج؛ لم يُختبر التصفح (`next_offset` pagination) أو الاستمرارية متعددة الجولات (`--polls > 1`) في هذه المرحلة.
2. **تمثيل العملات المزدوجة في الجدول:** أعاد Telegram سعرين لنفس الهدية (`713505 STARS` و`14000 TON`)، بينما يخزن نموذج `MarketListing` سعرًا واحدًا مختارًا (`14000 TON`)؛ أي أن السعر الثانوي بعملة `STARS` لا يُخزن في `market_listings` حاليًا.
3. **سياسة حداثة `telegram_native` في `.env`:** القيمة الحالية لـ `SOURCE_FRESHNESS_TTL_SECONDS` في البيئة المحلية تحتوي `{'mock_alpha': 600, 'mock_beta': 600}` فقط ولا تضم `telegram_native` بعد، لذا عند استدعاء خدمات المراقبة/التسعير يجب تمرير TTL صريح لـ `telegram_native` وإلا صُنّف `UNKNOWN_FRESHNESS_POLICY` (`STALE`).
4. **النطاق التشغيلي:** حساب اختباري واحد، قراءة فقط، بدون شراء أو بيع أو MRKT أو Portals أو تشغيل على قاعدة `mrkt` الرئيسية.
