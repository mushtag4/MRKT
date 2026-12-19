# MRKT — Phase 12: FX Foundation Implementation Plan

**تاريخ الإعداد:** `2026-12-19`  
**الحالة:** **`PHASE 12 = COMPLETED & ACCEPTED`** (`2026-12-19` — `FINAL ACCEPTANCE RUN: 163 passed, 0 failed, 0 skipped`)  
**الـ Baseline:** `master` @ `6e3c26d` | آخر Alembic Revision: **`b4d2e8f1c903 (head)`**  
**المراجع:** `DOC-01`–`DOC-04`, `PHASE-09`, `PHASE-10`, `PHASE-11`, `docs/audit/*`

---

## 1. القرارات الرسمية المعتمدة (مقفلة وغير قابلة لإعادة الفتح)
- **`DEC-11-01` (`MARKET_RATE` = `manual`):** إدخال يدوي مراقب (`Manual Audited Entry`) عبر مستخدم مخوّل مع توثيق المصدر والدليل المرجعي والمنطقة ووقت السريان و`AuditService.log_event`. قابل للتوسع مستقبلًا لإضافة مصدر آلي موثوق. لا يوجد حاليًا مزود آلي موثوق لـ `MARKET_RATE`.
- **`DEC-11-02` (`FX Data Model` = `hybrid`):** اعتماد النموذج الهجين: `fx_rate_snapshots` + `fx_transaction_links` مع `Immutability` كاملة بعد استخدام السعر في معاملة معتمدة/مكتملة (أي تصحيح = سجل جديد).
- **`DEC-11-03` (`Regional Rates` = `separate`):** فصل صارم بين `SANA_A` و`ADEN`. يُمنع الدمج أو استخدام منطقة بديلة تلقائيًا.
- **`DEC-12-01` (`Dual-Control` = `NO` — `2026-12-19`):** لا يُشترط أن يكون `created_by` مختلفًا عن `approved_by`؛ يُسمح للمستخدم المخوّل بإدخال السعر واعتماده بنفسه. تظل صلاحيات RBAC، وتسجيل `AuditLog` الإلزامي (إنشاء، اعتماد، رفض، تصحيح)، و`Immutability` لقطات السعر المستخدمة إلزامية بالكامل.
- **`DEC-12-02` (`currency_variant` = `OPTIONAL` — `2026-12-19`):** الحقل `currency_variant` اختياري لإدخال `YER MARKET_RATE` (`OLD_NOTES` | `NEW_NOTES` عند معرفته). يُمنع الاستنتاج التلقائي (`auto-infer`) عند غيابه. إذا تطلبت عملية فئة نقدية محددة ولم تتوفر، تُرفض صراحةً دون تخمين. الفصل الإلزامي بين `SANA_A` و`ADEN` يبقى دون تغيير.
- **`DEC-12-03` (`Cache TTL` — `2026-12-19`):** `OFFICIAL_RATE` = **`15 minutes` (`900s`)**، و`MARKET_RATE` = **`60 seconds`**. هذه القيم هي **Cache TTL فقط**، ومفصولة تمامًا عن `expires_at`، والحد الأقصى لعمر السعر المقبول، وحداثة المزود (`provider freshness`)، وصلاحية السعر. لا يجوز للـ Cache خدمة سعر منتهي الصلاحية أو تجاوز سياسات الحداثة.

> **ثوابت لا تتغير:** `MRKT API` = `Primary Integration` (`BLOCKED – EXTERNAL ACCESS REQUIRED`)، `Telegram Native` = Secondary، `Portals` = Secondary Read-Only، المحافظ = `Treasury + 5 Independent Purchase Wallets`. لم يُعتمد أي مزوّد `OFFICIAL_RATE` نهائيًا (`DEC-10-07`).

---

## 2. المكونات الهندسية في Phase 12
1. **`FX Provider Interface` (`Protocol` — Contract Freeze أولًا):** عقد موحد في `backend/app/modules/pricing/fx_contracts.py` يحدد المدخلات والمخرجات (`base_currency`, `quote_currency`, `rate: Decimal`, `rate_type`, `region`, `currency_variant` اختياري, `provider`, `quoted_at`, `fetched_at`, `effective_from`, `expires_at`, `source_reference`), وأنواع الأخطاء (`FxProviderError`, `FxConversionError`), و`Timeout`, و`Retry Policy`, و`ProviderStatus` (`HEALTHY`, `DEGRADED`, `UNAVAILABLE`, `DISABLED`).
2. **`FX Provider Registry`:** سجل مركزي في `fx_registry.py` لتسجيل المزودين، تفعيل/تعطيل مزود، وقواعد الأولوية والـ Fallback **داخل نفس `rate_type` ونفس `region` ونفس `currency_variant` فقط** (يُمنع منعًا باتًا تبديل `OFFICIAL_RATE` ↔ `MARKET_RATE` أو `SANA_A` ↔ `ADEN` أو `OLD_NOTES` ↔ `NEW_NOTES`).
3. **`Manual Audited Market Rate Flow`:**
   - الحالات: `PENDING` ← `APPROVED` / `REJECTED` ← `ACTIVE` ← `EXPIRED` (أو `SUPERSEDED` عند إنشاء تصحيح جديد).
   - الصلاحيات (`DEC-12-01`): إدخال (`ADMIN`, `OPERATOR`)، مراجعة واعتماد/رفض (`ADMIN` — دون اشتراط `created_by != approved_by`، مع تسجيل كامل في `AuditLog`).
   - معالجة السعر الخاطئ: لا يُعدّل السجل المستخدم؛ يُنشأ سجل جديد مع `supersedes_snapshot_id` أو يُرفض قبل التفعيل.
   - معالجة التكرار والانتهاء والتعارض وغياب المنطقة: قيد زمني يمنع تداخل فترتي `ACTIVE` لنفس `(rate_type, base, quote, region, currency_variant)`، وفشل صريح (`FX_REGION_RATE_MISSING`) عند غياب سعر المنطقة المطلوبة، وفشل صريح عند طلب فئة نقدية غير متوفرة.
4. **`FX Rate Service` (`fx_service.py`):** نقطة الدخول الوحيدة لـ `CrossMarketComparisonService`, `RuleEngineService`, `ROI`, `Dry-run`, و`Wallet Accounting` المستقبلي.
5. **`FX Rate Validation`:** تحقق موحد (`Decimal > 0`, عملات مدعومة، نوع سعر مطابق، `region` إلزامي عند `YER MARKET_RATE`، `currency_variant` اختياري ولا يُستنتج تلقائيًا، `effective_from < expires_at`, حداثة السعر، `source_reference` إلزامي لليدوي، صلاحية المستخدم، وسلامة `Snapshot` قبل ربطه).
6. **`FX Rate Cache` (Redis):** مفتاح منفصل `fx:{rate_type}:{base}:{quote}:{region}:{variant}` مع `TTL`: **`900s` (`15 min`) لـ `OFFICIAL_RATE`** و**`60s` لـ `MARKET_RATE`** (`DEC-12-03`). هذا `TTL` خاص بالـ Cache فقط ولا يتجاوز `expires_at` أو سياسات الحداثة؛ لا يُخزّن أي سعر منتهي الصلاحية، ولا يُعد Cache بديلًا عن `fx_rate_snapshots`.
7. **`Health Monitoring`:** متابعة آخر نجاح، `Latency`, نسبة الأخطاء، `Timeout`, الأسعار القديمة، وتوفر العملات. لا يظهر أي مزوّد كـ `HEALTHY` لمجرد وجود `Adapter` له.

---

## 3. التكامل مع وحدات MRKT الحالية (دون كسر Phase 09)
- يحافظ بالكامل على: `min_roi_pct`, `transaction_cost`, `conversion_cost`, `REJECTED_ROI`, `REJECTED_KILL_SWITCH`.
- تستخدم `CrossMarketComparisonService` و`RuleEngineService` `Snapshot` محددًا ومقفلًا لحظة القرار (عبر `fx_transaction_links`) بدل سعر حي متغير أثناء التنفيذ.
- تعارض موثق مع الكود الحالي: [fx.py](file:///d:/MRKT/backend/app/modules/pricing/fx.py) لا يحتوي بعد على `rate_type`, `region`, `currency_variant`, `effective_from`, `expires_at`, أو `quoted_at`/`fetched_at` منفصلين (توسعته مخططة في Task `P12-T2` ضمن مرحلة **Contract Freeze** قبل `P12-T1`).

---

## 4. جاهزية التصريح بالتنفيذ (Execution Authorization Readiness)
- **الحالة الحالية:** **`PLANNED — AWAITING EXPLICIT OWNER EXECUTION AUTHORIZATION`**
- **جاهز محليًا دون مفاتيح خارجية (بعد التصريح):** `P12-T2` (Contract Freeze) → `P12-T1` (Models & Migration) → `P12-T3` (Registry) → `P12-T4` (Service & Cache) → `P12-T5`/`P12-T6`/`P12-T7` → `P12-T8` (Full Regression).
- **مؤجل / خارج نطاق التنفيذ الأولي (`BLOCKED`):** ربط مزوّد `OFFICIAL_RATE` حي (`DEC-10-07`)، ربط `MRKT API` (`DEC-10-01`)، `Telegram MTProto`، `Portals API`، وأي عمليات شراء أو تحويل TON حقيقية.
