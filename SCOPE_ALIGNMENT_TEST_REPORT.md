# MRKT — Scope Alignment Verification & Test Report (Phase C)

**التاريخ:** `2026-12-20`  
**الفرع:** `scope-alignment-cleanup`  
**قاعدة الاختبار المعزولة:** `mrkt_mig_test_p12`  
**النتيجة:** **`87/87` Backend + `25/25` Frontend Vitest + `ng build` EXIT 0 — مع 0 أخطاء**

---

## 1. ملخص النتائج بعد آخر تعديل

| المجموعة | الأمر | الناجح | الفاشل | المتجاوز | الملاحظات |
|---|---|---|---|---|---|
| **Backend Scope Alignment + Core + Phase 1.3 Regression** | `$env:DATABASE_URL="postgresql+psycopg://.../mrkt_mig_test_p12"; .\.venv\Scripts\python.exe -m pytest tests/test_scope_alignment.py tests/test_phase13_telegram_monitoring.py tests/test_telegram_native_poc.py tests/test_adapters_poc.py tests/test_health.py tests/test_ingestion_engine.py tests/test_market_data_foundation.py tests/test_phase_03_3.py tests/test_phase_05_simulation.py tests/test_phase_06_rules.py -v` | **`87`** | **`0`** | **`0`** | `12.26s`؛ وتشمل `2/2` `test_scope_alignment.py`، `13/13` Phase 1.3، `10/10` Phase 1.2، `5/5` Phase 06 |
| **Frontend Vitest** | `npx ng test --watch=false` | **`25`** | **`0`** | **`0`** | `4/4` ملفات اختبار (`app.spec.ts`, `auth.spec.ts`, `kill-switch.component.spec.ts`, `telegram-monitoring.component.spec.ts`) |
| **Angular Build** | `npm run build` | **`EXIT 0`** | `0` | `0` | `12.720s`؛ الحزمة النهائية خالية تماماً من `fx` و`wallets` و`@tonconnect/ui` |

---

## 2. مصفوفة تغطية بنود الاختبار المطلوبة (Phase C)

| البند المطلوب | الحالة الفعلية في الاختبارات | التفصيل والحدود الصريحة |
|---|---|---|
| **عدم ظهور الوظائف الخارجة عن النطاق** | **PASS (Verified)** | `test_scope_alignment.py` أثبت أن `/api/v1/fx/*`, `/api/v1/wallets/ton/*`, `/api/v1/opportunities/wallets` تعيد `404`؛ و`app.spec.ts` + `ng build` أثبتا اختفاء `/wallets` و`/fx` و`TREASURY` من الواجهة والقائمة والحزمة |
| **إعداد قاعدة الهدية (`BuyRule`)** | **PASS (Verified)** | `test_scope_alignment.py` + `test_phase_06_rules.py` أثبتا إنشاء وتعديل `BuyRule` عبر API بدون `wallet_id` (ملاحظة: عمود `gift_number` على `buy_rules` ينتظر موافقة Migration) |
| **حساب حد الشراء والربح المستهدف** | **PASS (Verified)** | `test_scope_alignment.py` (`max_buy_price=85`, `price=80`, `ref=100`, `fees=2`, `tx_cost=1` ← `net_profit=17`, `discount=20%`) + `test_phase_06_rules.py` (`5/5`) |
| **السعر المرجعي وتحديث الأسعار من المصادر المتاحة** | **PASS (Verified)** | `test_phase_03_3.py` (`23/23`), `test_ingestion_engine.py` (`6/6`), `test_scope_alignment.py` (`MrktAdapter` يرفض الاتصال غير المصرح به بـ `IntegrationNotApprovedError`) |
| **مراقبة العروض وعدم تأثر Phase 1.3** | **PASS (Verified)** | `test_phase13_telegram_monitoring.py` (`13/13` شاملة `MEDIUM-01/02`) + `/api/v1/monitoring/telegram/status` داخل `test_scope_alignment.py` |
| **الصلاحيات (`RBAC`) و`Kill Switch`** | **PASS (Verified)** | `VIEWER` مرفوض `403` على إنشاء القواعد وإدارة المراقبة، و`Kill Switch` معتمد لـ `ADMIN` (`kill-switch.component.spec.ts` `10/10` + `test_phase_06_rules.py`) |
| **ربط حساب Telegram (POC الحالي)** | **PASS (Verified for single POC)** | اختبارات التشفير وMTProto (`10/10` في `test_telegram_native_poc.py`) — أما **تعدد الحسابات** فلا يزال ضمن Phase 1.4 ولم يبدأ التزاماً بتوجيهاتك |
| **اختيار الحساب التلقائي وتسجيل المشتريات والبيع اليدوي** | **NOT IMPLEMENTED (Phase 1.4 Gate)** | حزم `modules/accounts/`, `modules/execution/`, `modules/ledger/` لا تزال Stubs ولم يُبدأ تنفيذها لالتزام المهمة بوقف Phase 1.4 حتى اعتمادك |

---

## 3. التحقق من سلامة قواعد البيانات وRedis بعد التنظيف

- **قاعدة `mrkt` الرئيسية (لم تتغير):** `alembic=b4d2e8f1c903`، `tables=19`، `market_listings=(12, 0 live, 12 mock)`، `price_observations=13`، `ingestion_runs=6`، `security_audit_logs=2`.
- **قاعدة `mrkt_mig_test_p12` (سليمة بالكامل):** `alembic=c7e4a9d2f105`، `tables=22`، `market_listings=(17, 17 live, 0 mock)`، وسجل `PlushPepe-1885` (`id=240`, `14000.000000000 TON`) سليم.
- **قفل Redis (`mrkt:tg_monitor:lock:telegram_native`):** `val=None`, `ttl=-2`.
- **الشراء الحقيقي:** لم تُنفّذ أي عملية شراء أو بيع أو تحويل مالي.
