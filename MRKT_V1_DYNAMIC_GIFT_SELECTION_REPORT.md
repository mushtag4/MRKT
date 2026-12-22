# MRKT V1 — Dynamic Telegram-Linked Gift Selection & Auto-Matching Report

**التاريخ:** `2026-12-20`  
**الفرع:** `scope-alignment-cleanup`  
**النطاق:** ربط اختيار الهدايا في قواعد الاقتناص والفرص بالبيانات الحية من `telegram_native` في قاعدة `mrkt` دون أي بيانات Mock أو خيارات ثابتة.

---

## 1. المقارنة: قبل التعديل وبعده
- **قبل التعديل:** كانت شاشة `/opportunities` تعتمد على حقول إدخال نصية حرة لاسم المجموعة (`Collection`) و`Model` و`Backdrop` و`Symbol` و`Gift Number`، مع نموذج تقييم يدوي (`Evaluate Opportunity`) مقابل قائمة إدراجات، دون قوائم مترابطة أو ملخص سعر حي أو مطابقة تلقائية عند استقبال دفعات Telegram Native.
- **بعد التعديل:**
  - أصبحت حقول الهدية في `/opportunities` قوائم منسدلة مترابطة وقابلة للبحث (`Collection -> Model -> Backdrop -> Symbol -> Gift Number`) تُعبّأ ديناميكياً من قاعدة البيانات الحية (`market_listings` غير التجريبية لـ `telegram_native`).
  - تغيير أي مستوى أعلى يمسح الاختيارات التابعة التي لم تعد صالحة ويعيد تحميل الخيارات المرتبطة تلقائياً.
  - فُصل ملخص الهدية والسعر المرجعي (`Floor Price`، مصدر السعر، وقت آخر تحديث، عدد الإدراجات المطابقة، والحقول المفقودة) عن شروط الاقتناص التي يتحكم بها المستخدم (`Max Buy Price`، `Min Discount %`، `Min Profit`، `Min ROI %`، العملة، وحسابات Telegram المؤهلة مع سبب عدم الأهلية).
  - دُمجت المطابقة التلقائية (`evaluate_ingestion_run_matches`) في مسار مراقبة `telegram_native` مع تحديث الفرص غير المعتمدة في مكانها ومنع تكرار الفرص عند تكرار الإدراج.

---

## 2. مصادر البيانات وAPIs
- **مصدر البيانات:** جدول `market_listings` (صفوف `is_test_mock=false`، `status='ACTIVE'`، `source_code='telegram_native'`) مرتبطاً بـ `gift_identities` و`gift_collections` و`market_data_sources`.
- **API الجديد:** `GET /api/v1/opportunities/gift-catalog` ([opportunities.py](file:///d:/MRKT/backend/app/api/v1/opportunities.py) + [catalog_service.py](file:///d:/MRKT/backend/app/modules/listings/catalog_service.py)):
  - يقبل `collection_id` (المعرف الحقيقي من `gift_collections.id`)، `model`، `backdrop`، `symbol`، `gift_number`، `currency`، `source_code`.
  - يُرجع القوائم المترابطة و`summary` (`matching_count`, `fresh_count`, `floor_price`, `floor_currency`, `price_source`, `last_observed_at`, `freshness_status`, `missing_fields`).
- **تحديث `POST /api/v1/opportunities/rules`:** يقبل `collection_id` ويربطه بجدول `gift_collections`.
- **تحديث `GET /api/v1/opportunities`:** يُرجع تفاصيل الهدية (`collection`, `model`, `backdrop`, `symbol`, `gift_number`, `source_code`, `observed_at`) لكل فرصة.

---

## 3. تغييرات قاعدة البيانات وMigration
- **لم تُنشأ Migration جديدة** لأن أعمدة `buy_rules` (`collection`, `model`, `backdrop`, `symbol`, `gift_number`) و`buy_rule_accounts` و`dry_run_opportunities` كانت جاهزة بالفعل من Migration `d9a4c3e2b810`.
- أُضيفت علاقة ORM فقط (`DryRunOpportunity.listing` في [rules/models.py](file:///d:/MRKT/backend/app/modules/rules/models.py)) دون أي تغيير على مخطط الإنتاج أو فقدان للبيانات.

---

## 4. آلية إنشاء الفرص تلقائياً ومنع التكرار
- في [telegram_monitor.py](file:///d:/MRKT/backend/app/modules/marketplaces/telegram_monitor.py)، بعد نجاح `ingest_from_adapter` داخل نقطة حفظ (`db.begin_nested()`), يستدعي المحرك `RuleEngineService.evaluate_ingestion_run_matches`:
  - يقرأ الإدراجات الحية الجديدة/المحدثة في `IngestionRun` الحالي ويقارنها بجميع قواعد `BuyRule` النشطة (`allow_mock=false`).
  - يحافظ على قيد منع التكرار (`uq_dry_run_opps_approved_rule_listing`) ويُحدّث الفرص غير المعتمدة لنفس `(rule_id, listing_id)` بدلاً من تكرارها.

---

## 5. الحقول الناقصة من المصدر الحالي (بكل شفافية)
- في بيانات `mrkt` الحية من `telegram_native` (`106` إدراجاً لـ `Plush Pepe`):
  - تتوفر بالكامل: `collection`, `model`, `backdrop`, `symbol`, `gift_number`, `price`, `currency`, `observed_at`.
  - **حقل `fees` غير متوفر (`NULL` في `106/106` إدرجاً)** لأن واجهة Telegram `payments.getResaleStarGifts` لا ترسل تفصيل رسوم إعادة البيع، كما أن `MRKT API` و`Portals` غير متصلين بعد كمصدر مرجعي ثانٍ.
  - لا يخترع النظام قيماً تقديرية؛ يظهر الحقل ضمن `missing_fields: ["fees"]` في الواجهة، وتُسجل الفرص المطابقة بقرار `INSUFFICIENT_DATA` مع السبب الواضح حتى تتوفر الرسوم والسعر المرجعي.

---

## 6. نتائج الاختبارات والتحقق
- **Backend (`pytest` على `mrkt_mig_test_p12`):** `22 passed, 0 failed` (بما فيها [test_dynamic_gift_catalog_and_matching.py](file:///d:/MRKT/backend/tests/test_dynamic_gift_catalog_and_matching.py) و`test_scope_alignment.py` و`test_phase_06_rules.py` و`test_phase13_telegram_monitoring.py`).
- **Frontend (`Vitest`):** `4 test files, 25 tests passed`.
- **Frontend (`ng build`):** `BUILD_EXIT=0`.
- **التحقق الحي على `mrkt` (`http://127.0.0.1:8000`):** فُحص `GET /api/v1/opportunities/gift-catalog?source_code=telegram_native` وأعاد بيانات `Plush Pepe` الحقيقية (`38` نموذجاً، `48` خلفية، `87` رمزاً، `106` رقم هدية، `floor_price=8999.000000000 TON`، `missing_fields=['fees']`).
