# PHASE 01.3 — Independent Final Acceptance Audit

**تاريخ المراجعة:** `2026-12-20`  
**الفرع:** `phase-01-telegram-native-poc`  
**نوع المهمة:** مراجعة قبول فنية مستقلة للقراءة فقط (`READ-ONLY — NO CODE CHANGES`)  
**التوصية النهائية:** **`ACCEPT_WITH_CONDITIONS`** *(القرار النهائي لاعتماد المرحلة يعود لصاحب المشروع)*

---

## 1. Executive Summary (الملخص التنفيذي)

بعد الفحص المباشر للكود الفعلي، واستعلامات القراءة فقط لقاعدتي `mrkt` و`mrkt_mig_test_p12` و`Redis`، ومراجعة مخرجات الاختبارات الآلية وتسجيل E2E الفعلي، نؤكد أن الشريحة العمودية لـ **Phase 1.3 (`DB + Monitoring Engine + REST APIs + Angular Dashboard + Live E2E`)** مبنية وتعمل فعليًا مع اتصال MTProto حقيقي بحساب اختباري واحد (`@ki_g_19`)، ومع فصل تام عن قاعدة `mrkt` الرئيسية.

في المقابل، كشف التدقيق المستقل عن **ملاحظتين متوسطتَي الخطورة (`MEDIUM`)** تخصان قفل Redis في التشغيل متعدد العمليات (`Multi-Process`) أو فترات الانتظار الطويلة (`> 60s`)، وتداخل `reconnect` مع جولة قيد التشغيل، إضافةً إلى قيود نطاق موثقة (مثل اقتصار E2E الحي على صفحتين بحد أمان `max_pages_per_poll=2` وعدم ترحيل قاعدة `mrkt` الرئيسية عمدًا). وعليه، فإن التوصية الفنية الصادقة هي **`ACCEPT_WITH_CONDITIONS`**.

---

## 2. Findings (الملاحظات مرتبة حسب الخطورة)

### [MEDIUM-01] انتهاء صلاحية قفل Redis (`60s`) أثناء الانتظار الطويل (>60s) أو تعدد العمليات بدون Redis
- **الوصف:** القفل الموزع `REDIS_LOCK_KEY` مضبوط على `REDIS_LOCK_TTL_MS = 60_000` (60 ثانية)، وتجديده `_renew_redis_lock` يُستدعى مرة واحدة فقط في بداية كل دورة من `_worker_loop`. إذا تجاوز `poll_interval_seconds` أو `FloodWait` (`retry_after_seconds`) مدة `60` ثانية، تنتهي صلاحية قفل Redis أثناء النوم (`asyncio.wait_for(self._stop_event.wait(), ...)`). كذلك عند تعطل Redis يسقط `_acquire_redis_lock` إلى `return True` ويُحدّث `state.active_worker_token` في DB دون شرط `WHERE active_worker_token IS NULL` ذري، كما أن تجديد/تحرير القفل في Redis يتم بخطوتين (`GET` ثم `PEXPIRE`/`DELETE`) بدل Lua ذري.
- **الأثر:** لا يؤثر في التشغيل أحادي العملية الحالي (`uvicorn` بعملية واحدة يحميه `_control_lock` و`_is_worker_alive`)، لكنه يصبح ثغرة سباق إذا شُغّل Backend بأكثر من Worker (`--workers > 1`) مع انقطاع Redis أو `FloodWait > 60s`.
- **الدليل والمرجع:** [telegram_monitor.py](file:///d:/MRKT/backend/app/modules/marketplaces/telegram_monitor.py#L65-L66), [L168-L200](file:///d:/MRKT/backend/app/modules/marketplaces/telegram_monitor.py#L168-L200), [L298-L320](file:///d:/MRKT/backend/app/modules/marketplaces/telegram_monitor.py#L298-L320), [L553-L580](file:///d:/MRKT/backend/app/modules/marketplaces/telegram_monitor.py#L553-L580).

### [MEDIUM-02] استدعاء `POST /reconnect` أثناء عمل حلقة Polling قد يقطع طلبًا قيد التنفيذ
- **الوصف:** `reconnect()` يأخذ `_control_lock` ويفصل `self._transport` ويعيد إنشاءه، بينما `run_single_poll_cycle()` لا يمسك `_control_lock` أثناء استدعاءات `get_resale_star_gifts_async`.
- **الأثر:** إذا ضغط المشغل «إعادة الاتصال» أثناء لحظة تنفيذ جولة حية، قد يفشل الطلب الجاري في تلك الصفحة فتُسجّل دورة `PARTIAL` أو `FAILED` واحدة قبل أن تكمل الدورة التالية على الاتصال الجديد.
- **الدليل والمرجع:** [telegram_monitor.py:250-262](file:///d:/MRKT/backend/app/modules/marketplaces/telegram_monitor.py#L250-L262), [L466-L472](file:///d:/MRKT/backend/app/modules/marketplaces/telegram_monitor.py#L466-L472), [L674-L678](file:///d:/MRKT/backend/app/modules/marketplaces/telegram_monitor.py#L674-L678).

### [LOW-01] `origin_status` في قائمة العروض لا يربط `last_run_status`
- **الوصف:** في `GET /api/v1/monitoring/telegram/listings` و`build_status`، يُستدعى `classify_data_origin` دون تمرير `last_run_status` للجلسة الأخيرة.
- **الأثر:** إذا فشلت جولة لاحقة وبقيت العروض السابقة دون `120` ثانية من عمرها، تظل مصنفة `LIVE` حتى تنقضي `120s` (بينما تعرض بطاقة الحالة/النشاط الفشل بوضوح في الواجهة). عند مرور `120s` تصبح `STALE` تلقائيًا.
- **الدليل والمرجع:** [telegram_monitoring.py:249-257](file:///d:/MRKT/backend/app/api/v1/telegram_monitoring.py#L249-L257), [L514-L522](file:///d:/MRKT/backend/app/api/v1/telegram_monitoring.py#L514-L522), [telegram_monitor.py:1012-1023](file:///d:/MRKT/backend/app/modules/marketplaces/telegram_monitor.py#L1012-L1023).

### [LOW-02] بقاء `connection_state='CONNECTED'` في صف DB عند إيقاف العملية قسريًا
- **الوصف:** بعد انتهاء E2E بأمر `Reconnect` (حالة `STOPPED` + `CONNECTED`) وإيقاف `uvicorn` على Windows، بقي في `telegram_monitor_states` في `mrkt_mig_test_p12` القيمة الخام `connection_state='CONNECTED'` و`active_worker_token=None`.
- **الأثر:** **لا يظهر أثر خاطئ للمستخدم** لأن `build_status()` يتحقق من `_is_transport_connected()` في الذاكرة ويعيد `DISCONNECTED` (`is_connected=False`) عند إعادة التشغيل، لكنه يُترك كحالة خام في الجدول حتى أول `build_status()`/`start()`/`stop()`.
- **الدليل والمرجع:** استعلام `TEST_STATE` في `mrkt_mig_test_p12` + [telegram_monitor.py:965-975](file:///d:/MRKT/backend/app/modules/marketplaces/telegram_monitor.py#L965-L975).

### [LOW-03] تصفية `GET /listings` في الذاكرة + نطاق مجموعة واحدة للعامل
- **الوصف:** (أ) يقوم `get_telegram_live_listings` بجلب صفوف `telegram_native` ثم تصنيف الحداثة والتصفية/التصفح في الذاكرة (مناسب لحجم POC الحالي، وسيحتاج تحسين SQL عند آلاف الصفوف). (ب) يدعم العامل مراقبة `collection_target` واحدة في كل تشغيل (ولا يدور على عدة مجموعات تلقائيًا بعد).
- **الدليل والمرجع:** [telegram_monitoring.py:497-543](file:///d:/MRKT/backend/app/api/v1/telegram_monitoring.py#L497-L543), [telegram_monitor.py:212](file:///d:/MRKT/backend/app/modules/marketplaces/telegram_monitor.py#L212).

---

## 3. Verification Matrix by Audit Area (Sections 1–9)

| المجال | النتيجة | التحقق والأدلة الفعلية |
|---|---|---|
| **1. Single Worker Lock** | **PASS (Single-Process) / MEDIUM (Multi-Process)** | `asyncio.Lock` + `_is_worker_alive()` + قفل Redis `60s` + تحرير في `stop()` و`lifespan`. تعافي الانهيار يعمل عبر انتهاء TTL (`60s`) وتصحيح `build_status`. الملاحظة في `[MEDIUM-01]`. |
| **2. Polling & Pagination** | **PASS (مع حدود E2E الموثقة)** | `offset=""` ← `next_offset` بالتتابع، `seen_listing_ids` لمنع تكرار الصفحات، حفظ كل صفحة مستقلًا (`PARTIAL` عند الفشل)، احترام `FloodWaitError`. E2E الحي أثبت صفحتين (`limit=5, max_pages=2`)؛ أما النفاد الكامل (`exhausted=True`) و`FloodWait` و`SessionExpiredError` فأُثبتت بالاختبارات الآلية (`test_phase13_telegram_monitoring.py`). |
| **3. Persistence & Idempotency** | **PASS** | قيد `uq_market_listings_source_external_id`، منع خلط `MOCK`/`LIVE`، حفظ `PriceObservation` فقط عند تغير السعر/العملة/الحالة، `0` تكرارات في `mrkt_mig_test_p12` (`TEST_DUPLICATE_EXT_IDS = []`, `15` listings / `15` observations عبر `5` دورات)، وخلو السجلات من `owner_id`/`owner_name`/`owner_address`. |
| **4. Freshness & Status** | **PASS** | `SOURCE_FRESHNESS_TTL_SECONDS` يضم `"telegram_native": 120` في `.env` و`.env.example`؛ `classify_data_origin` يفرق `LIVE` (`<=120s`) عن `STALE` (`>120s`, مثل `PlushPepe-1885`) و`MOCK`؛ حالة `CONNECTED` مشروطة بالاتصال الفعلي في الذاكرة. |
| **5. API & RBAC** | **PASS** | جميع المسارات محمية بـ JWT و`require_roles` (مطابقة تامة بين التقرير والكود: `VIEWER`/`ANALYST` مرفوضان `403` على أوامر التحكم، و`VIEWER` مرفوض `403` على `/activity`)، و`SecurityAuditLog` سجّل `STARTED`/`STOPPED`/`RECONNECTED`. |
| **6. Frontend** | **PASS** | `TelegramMonitoringComponent` مرتبط بجميع مسارات `MrktApiService`، يعرض Loading/Error/Empty/Confirmation، التحديث التلقائي عبر `timer(4000,4000) + exhaustMap + takeUntilDestroyed` (يمنع التداخل ويتوقف عند المغادرة)، بدون Mock أو أزرار شكلية. |
| **7. Tests** | **PASS** | مطابقة كاملة للأرقام: `73` اختبار Backend ناجح (`steps/302/output.txt:13`)، `ng build` ناجح (`EXIT 0`)، `77` اختبار Frontend Vitest ناجح (`8/8` ملفات). دليل E2E الحي موثق في `recording.mp4` ومطابق لبيانات DB. |
| **8. Database Isolation** | **PASS** | فحص SQL مباشر أثبت بقاء `mrkt` الرئيسية عند `b4d2e8f1c903` (`12` mock, `0` live, `13` obs, `6` runs, `2` audit)، بينما `mrkt_mig_test_p12` عند `c7e4a9d2f105` (`15` live, `0` mock, `15` obs, `5` cycles, `10` pages, `PlushPepe-1885` سليم). |
| **9. `DOC-00`–`DOC-04` Compliance** | **PASS** | التزام كامل بالقراءة فقط عبر MTProto، `Decimal`، تشفير SecretBox، وعدم تنفيذ شراء أو 5 حسابات أو Portals/MRKT. |

---

## 4. Database Evidence (قراءة فقط مباشرة)

- **`mrkt` (الرئيسية — لم تتغير):**
  - `alembic_version`: `b4d2e8f1c903`
  - `market_data_sources`: `mock_alpha` (`MOCK_ONLY`), `mock_beta` (`MOCK_ONLY`)
  - `market_listings`: `12` (`live=0`, `mock=12`) | `price_observations`: `13` | `ingestion_runs`: `6` | `security_audit_logs`: `2`
- **`mrkt_mig_test_p12` (قاعدة الاختبار المعزولة):**
  - `alembic_version`: `c7e4a9d2f105` (تضم `telegram_monitor_states`, `telegram_poll_cycles`, `telegram_poll_pages`)
  - `market_data_sources`: `telegram_native` (`ENABLED`, `is_read_only=True`, `is_enabled=True`)
  - `market_listings`: `15` (`live=15`, `mock=0`, `0` تكرارات في `(source_id, external_listing_id)`) | `price_observations`: `15`
  - `ingestion_runs`: `11` (`11/11 SUCCEEDED`, `0` mock)
  - `telegram_poll_cycles`: `5` (`#18..#22`, جميعها `SUCCEEDED`, `pages_processed=2`, `truncated_by_safety_cap=True`) | `telegram_poll_pages`: `10`
  - `security_audit_logs`: `4` أحداث (`AUTH_LOGIN_SUCCESS`, `TELEGRAM_MONITOR_STARTED`, `TELEGRAM_MONITOR_STOPPED`, `TELEGRAM_MONITOR_RECONNECTED`)
- **`Redis`:** مفتاح القفل `mrkt:tg_monitor:lock:telegram_native` محرر (`None`, TTL `-2`).

---

## 5. Scope Boundary & Distinction (ما نُفّذ مقابل ما لم يُختبر / ينتظر قرارًا)

- **تم تنفيذه وإثباته فعليًا:** شريحة مراقبة Telegram Native كاملة بحساب اختباري واحد (`@ki_g_19`) في وضع القراءة فقط على قاعدة معزولة (`mrkt_mig_test_p12`) مع E2E حي عبر المتصفح.
- **مؤمّن باختبارات آلية فقط (غير مختبر حيًا على سيرفر Telegram):** استنفاد كامل صفحات مجموعة (`exhausted=True`) حتى آخر `next_offset`، حدوث `FloodWaitError` حقيقي من خادم Telegram، وانتهاء الجلسة الحية (`SessionExpiredError`).
- **خارج نطاق Phase 1.3 (ينتظر مراحل لاحقة وموافقة صريحة):** ترحيل `c7e4a9d2f105` إلى قاعدة `mrkt` الرئيسية، دعم 5 حسابات (`FR-17`/`FR-18`)، الشراء التنفيذي (`execution/`)، وربط `MRKT`/`Portals`.

---

## 6. Outstanding Risks & Final Recommendation

- **المخاطر المتبقية:**
  1. تشغيل Backend بأكثر من Worker (`--workers > 1`) قبل معالجة `[MEDIUM-01]` (تمديد/تجديد قفل Redis دوريًا + ذرية Lua + CAS في DB).
  2. استمرار وجود مستخدم E2E الاختباري `p13_e2e_admin` في `mrkt_mig_test_p12` (معزول ولا يوجد في `mrkt`).
  3. استهلاك ذاكرة متزايد في `GET /listings` عند نمو جدول `telegram_native` لآلاف العروض (`[LOW-03]`).

### التوصية النهائية: **`ACCEPT_WITH_CONDITIONS`**
تُوصي المراجعة المستقلة بقبول **Phase 1.3** مع الشروط الثلاثة التالية:
1. حصر تشغيل خادم Backend في عملية واحدة (`--workers 1`) حتى معالجة `[MEDIUM-01]` (تجديد قفل Redis أثناء الانتظار الطويل + ذرية القفل).
2. إبقاء قاعدة `mrkt` الرئيسية دون ترحيل أو كتابة حتى صدور موافقة صريحة من صاحب المشروع على الترقية (`c7e4a9d2f105`) بعد نسخة احتياطية.
3. معالجة `[MEDIUM-02]` (تنسيق `reconnect` مع `run_single_poll_cycle`) واختبار دورة Pagination كاملة (`exhausted=True`) عند تفعيل المراقبة على نطاق أوسع من المجموعات.
