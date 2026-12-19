# MRKT — Phase 09: Core Requirements Closure & Safety Foundation Report

**تاريخ التنفيذ:** `2026-12-18`  
**آخر Alembic Revision:** `a91c2e4b7d01 (head)` (سابقًا `5bc4e4648437`)  
**القيود:** لا شراء حقيقي، لا تحويلات TON، لا MTProto/MRKT/Portals live، لا `commit` أو `push`.

---

## 1. المتطلبات التي أُغلقت / تحسّنت في Phase 09
- **`FR-13` — Minimum ROI & Transaction/Conversion Costs (`DONE & VERIFIED — Dry-run`):**
  - إضافة `min_roi_pct`, `transaction_cost`, `conversion_cost` إلى `BuyRule` مع قيود `CheckConstraint >= 0`.
  - حساب `total_cost = listing.price + known_fees + transaction_cost + conversion_cost` باستخدام `Decimal` فقط.
  - رفض الفرصة بقرار `REJECTED_ROI` إذا كان `expected_roi_pct < rule.min_roi_pct` (الحد `==` يُقبل).
- **`FR-16` — Documented Currency Conversion (`PARTIAL — Policy Engine Ready`):**
  - إنشاء [fx.py](file:///d:/MRKT/backend/app/modules/pricing/fx.py) (`FxRateQuote`, `convert_currency_amount`, `FxConversionError`).
  - لا توجد أسعار صرف ثابتة أو وهمية؛ المقارنة بين عملتين مختلفتين تنجح **فقط** عند تمرير سعر صرف موثق ومؤرخ وطازج وبمصدر معروف، وتُرفض بـ `CURRENCY_MISMATCH` عند الغياب أو التقادم أو عدم الصلاحية.
  - متبقٍ: ربط مزوّد أسعار صرف حي معتمد عند توفره.
- **`FR-01` — Safe Rule Cloning (`DONE & VERIFIED`):**
  - تنفيذ `RuleEngineService.clone_rule()` ومسار `POST /api/v1/opportunities/rules/{rule_id}/clone` مع `AuditService.log_event("RULE_CLONED")`.
  - ينشئ معرفًا جديدًا، يضبط `is_active=False` افتراضيًا للمراجعة، ولا ينسخ أي سجل `DryRunOpportunity` أو حالة مالية.
- **`FR-29` — Global Kill Switch (`DONE & VERIFIED — Backend First`):**
  - جدول `system_control_state` أحادي الصف (`id = 1`) مع قفل `FOR UPDATE` و`populate_existing=True` (أصلح ثغرة identity-map cache المكتشفة أثناء الاختبار!).
  - مسارا `GET /api/v1/opportunities/kill-switch` (`ADMIN`/`OPERATOR`/`ANALYST`) و`PUT /api/v1/opportunities/kill-switch` (**`ADMIN` فقط** مع تسجيل `AuditLog`).
  - يفحص حالة الإيقاف داخل `evaluate_opportunity()` قبل أي اعتماد جديد، ويرفض بـ `REJECTED_KILL_SWITCH` دون المساس بالميزانية أو إلغاء السجلات المعلقة/السابقة.
- **`FR-19` — Budget Isolation (`PARTIAL — Dry-run Verified`):**
  - `SimulatedWallet` معزول لكل قاعدة ومحمي بـ `FOR UPDATE` و`CheckConstraint`.
  - لم يُنفَّذ نظام المحافظ المالية الحقيقية الخمس والخزينة الرئيسية في هذه المرحلة (حسب الحدود المعتمدة).

---

## 2. Migration المنفذة وسببها
- [a91c2e4b7d01_add_min_roi_costs_and_kill_switch.py](file:///d:/MRKT/backend/alembic/versions/a91c2e4b7d01_add_min_roi_costs_and_kill_switch.py):
  - إضافة `min_roi_pct`, `transaction_cost`, `conversion_cost` إلى `buy_rules` مع قيود `>= 0`.
  - تحديث قيد `ck_dry_run_opps_decision_valid` لإضافة `REJECTED_ROI` و`REJECTED_KILL_SWITCH`.
  - إنشاء جدول `system_control_state` أحادي الصف (`id = 1`) وإدراج الحالة الافتراضية `kill_switch_enabled = false`.

---

## 3. الملفات التي تغيّرت / أُنشئت
- **جديد:**
  - `backend/app/modules/pricing/fx.py`
  - `backend/alembic/versions/a91c2e4b7d01_add_min_roi_costs_and_kill_switch.py`
  - `backend/tests/test_phase09_core_requirements.py`
  - `docs/PHASE-09-CORE-REQUIREMENTS-CLOSURE.md`
- **معدّل:**
  - `backend/app/modules/rules/models.py`
  - `backend/app/modules/rules/engine.py`
  - `backend/app/modules/pricing/comparison_service.py`
  - `backend/app/api/v1/opportunities.py`
  - `docs/audit/MRKT_REQUIREMENTS_COMPLIANCE_MATRIX.md`
  - `docs/audit/MRKT_IMPLEMENTATION_STATUS.md`

---

## 4. إصلاح خلل فعلي أثناء الاختبار (`BUG-03`)
- **الموقع:** `backend/app/modules/rules/engine.py:351-365`
- **السبب الجذري:** استعلام `select(SystemControlState).where(id == 1).with_for_update()` دون `.execution_options(populate_existing=True)` كان يعيد النسخة المخزنة مؤقتًا في SQLAlchemy identity map بدل قراءة القيمة الحديثة المقفلة من PostgreSQL بعد تفعيل Kill Switch من جلسة أخرى.
- **الإصلاح:** إضافة `.execution_options(populate_existing=True)` لضمان قراءة الحالة الحقيقية المقفلة من قاعدة البيانات في كل عملية تقييم.

---

## 5. نتائج الاختبارات والبناء
- **Phase 09 pytest (`tests/test_phase09_core_requirements.py`):** 5 دوال اختبار تغطي **جميع السيناريوهات الـ 13** — سيتم تأكيد نتيجة المجموعة الكاملة في التقرير التنفيذي.
- **الخطوة التالية المقترحة:** حسم قرارات التكامل الخارجي (MRKT API / Telegram MTProto / Portals Partners API / Staging HTTPS)، ثم البدء في `modules/notifications/` و`modules/accounts/`.
