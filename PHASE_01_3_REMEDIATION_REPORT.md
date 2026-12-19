# PHASE 01.3 — Final Remediation Report (`MEDIUM-01`, `MEDIUM-02` & Regression Closure)

**التاريخ:** `2026-12-20`  
**الفرع:** `phase-01-telegram-native-poc`  
**المرجع:** [PHASE_01_3_FINAL_ACCEPTANCE_AUDIT.md](file:///d:/MRKT/PHASE_01_3_FINAL_ACCEPTANCE_AUDIT.md)  
**النتيجة النهائية:** **`READY_FOR_FINAL_ACCEPTANCE`** *(بانتظار اعتماد صاحب المشروع الرسمي)*

---

## 1. ملخص الإغلاق

أُغلقت جميع الملاحظات المتوسطة والملاحظة الانحدارية المتبقية دون المساس بقاعدة `mrkt` الرئيسية أو إنشاء Migrations جديدة أو إضعاف قيود الأمان:

| البند | الحالة | الملخص |
|---|---|---|
| **`MEDIUM-01`** | **`FIXED`** | سكربتا Lua ذريان (`_LUA_RENEW_LOCK`, `_LUA_RELEASE_LOCK`)، تجديد خلفي مستمر (`_lock_renew_loop`)، إيقاف فوري عند فقدان الملكية (`MonitorLockLostError`)، Fail-closed عند تعطل Redis، DB CAS على `active_worker_token`، وقيد `--workers 1`. |
| **`MEDIUM-02`** | **`FIXED`** | تنسيق `reconnect()` مع `run_single_poll_cycle()` و`stop()` و`shutdown()` عبر `_transport_cycle_lock` و`_reconnect_pending` دون قطع الطلب الجاري في Telegram أو حدوث Deadlock. |
| **ملاحظة الانحدار (`test_ingest_many_isolates_source_failure`)** | **`FIXED`** | إغلاق خلل التهيئة في Fixture الاختبار باستخدام مصدر اختباري معزول `mock_iso_healthy` بحالة `MOCK_ONLY` مع الإبقاء التام على قيد منع إدخال سجلات `MOCK` في مصادر `Live ENABLED`. |
| **التحقق التشغيلي الحي المحدود (`Telegram MTProto`)** | **`PASS`** | تنفيذ `Start -> Poll -> Reconnect أثناء المراقبة -> إكمال دورة على الاتصال الجديد -> Stop -> تحرير قفل Redis` فعلياً على `@ki_g_19` و`mrkt_mig_test_p12`. |

---

## 2. تحليل وإغلاق ملاحظة الانحدار (`test_ingest_many_isolates_source_failure`)

### أ. السبب الجذري
- عند تشغيل الاختبار على `mrkt_mig_test_p12` (حيث مصدر `telegram_native` مُرقّى فعلاً إلى `status='ENABLED', is_enabled=True`)، مرّر الاختبار القديم في [test_ingestion_engine.py](file:///d:/MRKT/backend/tests/test_ingestion_engine.py) سجلاً تجريبياً (`is_test_mock=True`) إلى `"telegram_native"`.
- أطلق [ingestion.py](file:///d:/MRKT/backend/app/modules/marketplaces/ingestion.py#L200-L203) الخطأ الصحيح:
  `ValueError: Live ENABLED source 'telegram_native' cannot ingest MOCK records.`
- إذن **التطبيق سليم تماماً** والخلل كان في افتراض الاختبار أن `"telegram_native"` سيظل دائماً `MOCK_ONLY` في أي قاعدة اختبار.

### ب. الإصلاح المنفذ
- حُوفظ على منطق الحماية في [ingestion.py](file:///d:/MRKT/backend/app/modules/marketplaces/ingestion.py) دون أي تعديل أو تخفيف.
- عُدّل `test_ingest_many_isolates_source_failure` في [test_ingestion_engine.py](file:///d:/MRKT/backend/tests/test_ingestion_engine.py#L246-L292) لإنشاء واستخدام مصدر اختباري معزول `mock_iso_healthy` (`status=MOCK_ONLY, is_enabled=False`) داخل معاملة `db_session` المتراجعة (`rollback`)، مع الإبقاء على اختبار عزل فشل `"mrkt"` وعلى جميع Assertions الأصلية.

---

## 3. ملخص `MEDIUM-01` و`MEDIUM-02` والتحقق الحي

- **قفل Redis الموزع (`MEDIUM-01`):** تجديد ذري بـ Lua كل `20.0s` (TTL `60_000 ms`) يحمي فترات الانتظار الطويلة و`FloodWaitError` مع حماية DB CAS وقيد `--workers 1` الموثق في [README.md](file:///d:/MRKT/README.md) و[TELEGRAM_INTEGRATION_GUIDE.md](file:///d:/MRKT/TELEGRAM_INTEGRATION_GUIDE.md).
- **تنسيق Reconnect (`MEDIUM-02`):** ينتظر `reconnect()` انتهاء `_transport_cycle_lock` ضمن مهلة محددة، ويمنع بدء دورة جديدة أثناء التبديل، بينما يضع `stop()` علامة `_stop_event.set()` قبل انتظار `_control_lock` لمنع Deadlock.
- **التحقق الحي على `@ki_g_19` (`mrkt_mig_test_p12`):**
  1. `Start`: `worker_running=True`, `worker_status=RUNNING`, `conn=CONNECTED`, `account=@ki_g_19`, قفل Redis مطابق (`pttl=57413 ms`).
  2. `Reconnect` أثناء المراقبة: انتظر اكتمال الدورة الحية `#79` (`SUCCEEDED`) ثم أنشأ اتصالاً جديداً (`CONNECTED`).
  3. دورة بعد Reconnect (`#80`): `SUCCEEDED` (`1` صفحة، `5` عروض، `0` created، `5` updated).
  4. `Stop`: `worker_running=False`, `worker_status=STOPPED`, `conn=DISCONNECTED` خلال `7.51s`.
  5. تحرير قفل Redis: `val=None`, `ttl=-2`.

---

## 4. الملفات المعدلة

| الملف | الغرض |
|---|---|
| [telegram_monitor.py](file:///d:/MRKT/backend/app/modules/marketplaces/telegram_monitor.py) | تنفيذ `MEDIUM-01` و`MEDIUM-02`. |
| [test_phase13_telegram_monitoring.py](file:///d:/MRKT/backend/tests/test_phase13_telegram_monitoring.py) | إضافة 9 اختبارات شاملة لـ `MEDIUM-01` و`MEDIUM-02` + تسلسل التشغيل ذو الـ 10 خطوات + Redis Lua الفعلي. |
| [test_ingestion_engine.py](file:///d:/MRKT/backend/tests/test_ingestion_engine.py) | عزل `test_ingest_many_isolates_source_failure` باستخدام `mock_iso_healthy` (`MOCK_ONLY`) دون مساس بقيد حماية المصادر الحية. |
| [README.md](file:///d:/MRKT/README.md) و[TELEGRAM_INTEGRATION_GUIDE.md](file:///d:/MRKT/TELEGRAM_INTEGRATION_GUIDE.md) | توثيق قيد `--workers 1`. |
