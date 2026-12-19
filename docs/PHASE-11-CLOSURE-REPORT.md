# MRKT — Phase 11 Closure Report (`FX Provider Research & Architecture`)

**تاريخ الإعداد:** `2026-12-19`  
**الوضع:** `Research, Architecture & Documentation ONLY`  
**الحالة:** **`COMPLETED — AWAITING OWNER DECISIONS`** (لا يوجد اعتماد نهائي لأي مزود FX، ولم تبدأ Phase 12 تلقائيًا).

---

## 1. ما الذي تمت دراسته؟
- مراجعة كود FX الفعلي في [fx.py](file:///d:/MRKT/backend/app/modules/pricing/fx.py) (103 أسطر، `Decimal` فقط، بدون أسعار ثابتة).
- دراسة مستقلة لمصادر **`OFFICIAL_RATE`** (`CBY-Aden`, `Frankfurter v2`, بيانات المؤسسات الدولية).
- دراسة مستقلة لمصادر **`MARKET_RATE`** للريال اليمني (`YETI/ACAPS`, `WFP mVAM`, `Sana'a Center`, الصرافة المحلية وقنوات السوق) مع توثيق **الانقسام المناطقي (`صنعاء / الطبعة القديمة` مقابل `عدن / الطبعة الجديدة`)**.
- تصميم معماري كامل (`Provider Interface`, `Registry`, `Adapter`, `Service`, `Validation`, `Cache`, `Historical Snapshot`, `Health Monitor`) مع **5 رسومات Mermaid**.
- مقارنة 3 خيارات لتخزين `Historical FX Snapshot` مع توصية بالنموذج **الهجين / جدول `append-only`**.
- مقارنة موضوعية من 14 معيارًا بين 5 مزودي FX دون اعتماد أي مزوّد نهائيًا.

---

## 2. المصادر التي تم التحقق منها vs التي لم يمكن التحقق منها
- **تم التحقق منها:** `CBY-Aden` (توثيق الويب — لا REST API عام)، `Frankfurter v2` (وثائق + `HTTP 200` من Phase 10)، `ExchangeRate-API` (وثائق + `ReadTimeout` من Phase 10)، `Open Exchange Rates` (وثائق رسمية وخطط أسعار)، `CurrencyAPI.com` (وثائق رسمية وخطط أسعار)، `fawazahmed0/exchange-api` (وثائق رسمية)، `YETI/ACAPS` (معلومات هيكلية).
- **لم يمكن التحقق منها حيًا:** `Open Exchange Rates` (يحتاج `app_id`)، `CurrencyAPI.com` (يحتاج `apikey`)، `fawazahmed0/exchange-api` (لم يُختبر من Staging)، `Latency/SLA` في بيئة Staging/VPS، ومصدر API رسمي لـ `MARKET_RATE` لليمن.

---

## 3. الملفات التي أُنشئت أو حُدّثت
- **جديدة (5):**
  - [PHASE-11-FX-PROVIDER-RESEARCH.md](file:///d:/MRKT/docs/PHASE-11-FX-PROVIDER-RESEARCH.md)
  - [PHASE-11-FX-ARCHITECTURE.md](file:///d:/MRKT/docs/PHASE-11-FX-ARCHITECTURE.md)
  - [PHASE-11-FX-DATA-MODEL.md](file:///d:/MRKT/docs/PHASE-11-FX-DATA-MODEL.md)
  - [PHASE-11-FX-PROVIDER-COMPARISON.md](file:///d:/MRKT/docs/PHASE-11-FX-PROVIDER-COMPARISON.md)
  - [PHASE-11-CLOSURE-REPORT.md](file:///d:/MRKT/docs/PHASE-11-CLOSURE-REPORT.md)
- **محدّثة (4):**
  - [MRKT_DECISIONS_REQUIRED.md](file:///d:/MRKT/docs/audit/MRKT_DECISIONS_REQUIRED.md)
  - [MRKT_REQUIREMENTS_COMPLIANCE_MATRIX.md](file:///d:/MRKT/docs/audit/MRKT_REQUIREMENTS_COMPLIANCE_MATRIX.md)
  - [MRKT_IMPLEMENTATION_STATUS.md](file:///d:/MRKT/docs/audit/MRKT_IMPLEMENTATION_STATUS.md)
  - [MRKT_REMAINING_WORK_ROADMAP.md](file:///d:/MRKT/docs/audit/MRKT_REMAINING_WORK_ROADMAP.md)

---

## 4. المخاطر المتبقية والقرارات المطلوبة من المالك
- **خطر رئيسي:** عدم توفر REST API عالمي موثوق يقدم `MARKET_RATE` للريال اليمني مع التمييز بين صنعاء وعدن.
- **خطر تشغيلي:** تغير `YER` بسرعة مقابل التحديث اليومي لبعض المصادر الرسمية.
- **قرارات مطلوبة قبل Phase 12:**
  1. اختيار مزوّد **`OFFICIAL_RATE`** النهائي (أو اعتماد اختبار مفتاحي `Open Exchange Rates` / `CurrencyAPI` من VPS).
  2. اعتماد آلية **`MARKET_RATE`** لليمن (`Manual Audited Entry` بدور `ADMIN` أم اتفاق مع مصدر محلي).
  3. اعتماد `FX Data Model` (الجدول `append-only` / النموذج الهجين) وحقول `region` / `note_series` قبل أي Migration.
  4. استمرار انتظار المتطلبات الخارجية لـ `MRKT API` (`Primary Integration` — `BLOCKED`) و`Telegram MTProto` و`Portals` و`Staging HTTPS`.

---

## 5. ما لم يُنفّذ (التزامًا بحدود Phase 11)
- صفر تعديلات على Backend أو Frontend أو Database أو Migrations.
- صفر عمليات شراء أو تحويلات TON.
- صفر اعتماد نهائي لمزوّد FX.
- صفر تغيير على `MRKT API` كـ `Primary Integration` أو نطاق V1.
- صفر `commit` أو `push`.

## 6. الخطوة المنطقية التالية
بعد موافقة مالك المشروع على قرارات `FX Data Model` و`OFFICIAL_RATE`/`MARKET_RATE`، يمكن البدء في تنفيذ طبقة `FX Provider Registry + Snapshot Migration` (Phase 12) بالتوازي مع متابعة فك حظر `MRKT API` (`P10.1`).
