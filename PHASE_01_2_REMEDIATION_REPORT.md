# PHASE 01.2 Remediation Report — Test Isolation & Telegram Freshness Policy

**التاريخ:** `2026-12-20`  
**الفرع:** `phase-01-telegram-native-poc`  
**الحالة بعد المعالجة:** **`LIVE_FETCH_SUCCESS` + `REMEDIATION_COMPLETE` (`74/74` اختبارات ناجحة دون أي فشل)**

---

## 1. السبب الجذري للفشل السابق

فشل الاختبار `test_isolated_postgres_live_vs_mock_stale_failed_and_idempotency` في Phase 1.2 (`assert summary["STALE"] == 1` ← `assert 2 == 1`) للأسباب الجذرية التالية:

1. **استعلام شامل على مستوى قاعدة البيانات:** الدالة `MonitoringQueryService.get_data_origin_summary(...)` في [monitoring_service.py](file:///d:/MRKT/backend/app/modules/marketplaces/monitoring_service.py#L348-L383) تقرأ **جميع** صفوف `MarketListing` و`IngestionRun` في قاعدة البيانات دون حصرها بمصدر واحد.
2. **افتراض اختباري بقاعدة فارغة:** كان الاختبار في [test_telegram_native_poc.py](file:///d:/MRKT/backend/tests/test_telegram_native_poc.py) يفرض مساواة مطلقة (`summary["LIVE"] == 1`, `summary["STALE"] == 1`, `summary["MOCK"] == 1`, `summary["FAILED"] == 1`) مع تمرير `ttl_map` خاص بمصادر الاختبار الوهمية فقط (`telegram_native_p1_test`, `mock_p1_test`).
3. **التأثير عند وجود بيانات حية مسبقة:** بعد التزام السجل الحقيقي `PlushPepe-1885` (`source_code="telegram_native"`, `id=240`) في `mrkt_mig_test_p12`، قرأ `get_data_origin_summary` ذلك السجل الحقيقي أيضًا، وصنّفه كـ `STALE` لغياب `telegram_native` عن `ttl_map` الاختباري، مما رفع `summary["STALE"]` من `1` إلى `2`.
4. **لماذا لم يكن تعديل TTL وحده كافيًا لإصلاح الاختبار:**
   - الاختبار يمرّر `ttl_map` محليًا لا يقرأ `.env`.
   - وحتى لو أُدرج `telegram_native` في `ttl_map`، فإن السجل الحقيقي يصبح `STALE` بصورة طبيعية بعد انقضاء TTL، كما أن أي سجل مستقبلي في `mrkt_mig_test_p12` كان سيكسر الفرضيات الرقمية المطلقة (`== 1`).

---

## 2. طريقة عزل الاختبار (`Test Isolation`)

تم تعديل [test_telegram_native_poc.py](file:///d:/MRKT/backend/tests/test_telegram_native_poc.py) بحيث يصبح الاختبار مستقلًا تمامًا عن أي بيانات سابقة أو لاحقة في `mrkt_mig_test_p12`:

1. **`isolated_pg_session` Fixture:** يتصل بـ `mrkt_mig_test_p12`، يفتح معاملة صريحة (`conn.begin()`)، وينفّذ `tx.rollback()` في `finally` لتنظيف السجلات التي أنشأها الاختبار **فقط** دون مساس بسجل `PlushPepe-1885`.
2. **معرفات فريدة لكل تشغيل (`uuid4`):** إنشاء `source_code` فريد للمصدر الحي الاختباري والمصدر الـ Mock الاختباري، واسم مجموعة فريد (`Plush Pepe Isolated <suffix>`) حتى لا تتداخل استعلامات `FloorPriceService` أو `CrossMarketComparisonService` مع أي بيانات موجودة مسبقًا.
3. **مقارنة الفارق المرجعي (`Baseline Delta`):** قراءة `baseline = MonitoringQueryService().get_data_origin_summary(...)` عند نفس `now` الثابت **قبل** إدراج صفوف الاختبار، ثم التحقق من زيادة كل فئة بمقدار `+1` بالضبط (`summary[state] - baseline[state] == 1` لـ `LIVE` و`STALE` و`MOCK` و`FAILED`).
4. **الحفاظ على كامل نطاق الاختبار:** بقيت اختبارات `LIVE` و`MOCK` و`STALE` و`FAILED` والمنع ثنائي الاتجاه و`Idempotency` كاملة دون أي تخفيف أو تعطيل.

---

## 3. قيمة `Freshness TTL` المختارة وسببها

تمت إضافة `"telegram_native": 120` إلى `SOURCE_FRESHNESS_TTL_SECONDS` في كل من:
- [.env.example](file:///d:/MRKT/.env.example) (`SOURCE_FRESHNESS_TTL_SECONDS={"telegram_native":120}`)
- الإعداد المحلي `D:\MRKT\.env` (مضافة إلى القيم الموجودة دون كشف أو تغيير أي أسرار).

### الأساس الهندسي لاختيار `120` ثانية (`2` دقيقة)
- **آلية Polling الموثقة:** الفترة الافتراضية `TELEGRAM_POLL_INTERVAL_SECONDS=15` ثانية (الحد الأدنى `5s`، والفترة الآمنة الموصى بها عند `FloodWait` هي `30–60s` في [TELEGRAM_INTEGRATION_GUIDE.md](file:///d:/MRKT/TELEGRAM_INTEGRATION_GUIDE.md#L96))، مع `TELEGRAM_REQUEST_TIMEOUT_SECONDS=20` ثانية و`TELEGRAM_MAX_RECONNECT_ATTEMPTS=3` (بحد أقصى ~`63s` لدورة مهلة وإعادة اتصال واحدة).
- **تعريف Freshness TTL:** `age = now_utc - observed_at`؛ يكون العرض `FRESH` (`LIVE`) عندما `age <= TTL`، و`STALE` عندما `age > TTL`.
- **سبب اختيار `120s`:**
  - يساوي `8 ×` فترة Polling الافتراضية (`15s`)، أو `2 ×` فترة Polling المحافظة (`60s`)، ويستوعب دورة فشل وإعادة اتصال كاملة (~`63s`) مع الجولة التالية دون وصم بيانات نشطة بالتقادم الكاذب.
  - يتوافق مع النطاق التقديري الموثق (`120–300s`) في [PHASE-08-INTEGRATION-POC-PLAN.md](file:///d:/MRKT/docs/PHASE-08-INTEGRATION-POC-PLAN.md#L127).
  - **غير مضخم اصطناعيًا:** السجل الحقيقي `PlushPepe-1885` المرصود عند `2026-12-19T21:38:53.632094+00:00` يُصنّف الآن بصدق كـ `STALE` أمام التوقيت الحالي (`now`) لأنه أقدم من `120` ثانية، ولم يُعدّل `observed_at` الخاص به أبدًا.

---

## 4. إثبات سلامة السجل الحقيقي وقاعدة `mrkt` الرئيسية

| القاعدة / السجل | الحالة الموثقة بعد كافة الاختبارات |
|---|---|
| **`mrkt_mig_test_p12` — سجل `PlushPepe-1885`** | **محفوظ وسليم 100%:** `id=240`, `gift_number=1885`, `price=14000.000000000`, `currency=TON`, `status=ACTIVE`, `is_test_mock=False`, `observed_at=2026-12-19T21:38:53.632094+00:00` |
| **`mrkt_mig_test_p12` — `PriceObservation`** | **محفوظ وسليم 100%:** `id=207`, `listing_id=240`, `price=14000.000000000`, `currency=TON`, `source_type=resale_listing`, `is_test_mock=False` |
| **`mrkt_mig_test_p12` — إجمالي الصفوف** | `listings=1` (`live=1, mock=0`) — صفر بقايا من تشغيل الاختبارات المتكرر |
| **`mrkt` الرئيسية (Development)** | **لم تُمسّ نهائيًا:** `total=12`, `live=0`, `mock=12`, `ingestion_runs=6` |

---

## 5. نتائج الاختبارات قبل وبعد + ملاحظات متبقية

- **قبل المعالجة:** `7 passed, 1 failed` في `tests/test_telegram_native_poc.py`.
- **بعد المعالجة:**
  - `test_isolated_postgres_live_vs_mock_stale_failed_and_idempotency`: **`PASSED`** في التشغيل الأول والثاني على التوالي.
  - حزمة `tests/test_telegram_native_poc.py` الكاملة (`10` اختبارات): **`10 passed, 0 failed`** في التشغيل الأول والثاني على التوالي.
  - حزمة اختبارات الانحدار (`adapters`, `ingestion`, `market_data_foundation`, `phase_03_3`, `rules`, `phase09`): **`64 passed, 0 failed`**.
  - **الإجمالي:** **`74 passed, 0 failed`**.

### ملاحظات متبقية
1. لم يُنفّذ أي `--fetch` جديد أو اتصال بـ Telegram أثناء هذه المعالجة (التزامًا بالحدود الصارمة).
2. إذا نُفّذ تشغيل مستقبلي عبر FastAPI في عملية قيد التشغيل، يجب إعادة تشغيل خادم API أو مسح كاش `get_settings()` ليقرأ قيمة `SOURCE_FRESHNESS_TTL_SECONDS` الجديدة من `.env`.
3. لا يزال `MonitoringQueryService.get_data_origin_summary` يحسب الإجمالي العام عبر كل المصادر في القاعدة عند استدعائه دون فلتر، وهو سلوك مقصود للوحة المراقبة العامة؛ وعُزلت اختباراتنا عنه عبر استخدام الفارق المرجعي (`baseline` delta) ومعرفات فريدة.
