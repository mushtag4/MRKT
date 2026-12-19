# MRKT — SimulatedWallet Anchor Audit

**التاريخ:** `2026-12-20`  
**الفرع:** `scope-alignment-cleanup`  
**نطاق الفحص:** `_resolve_or_create_scope_anchor_wallet` والعلاقة `BuyRule.wallet_id -> simulated_wallets.id`

---

## 1. نتائج الفحص البرمجي التفصيلي

### أ. جميع استدعاءات الدالة ومسار التنفيذ
- **تعريف الدالة:** `RuleEngineService._resolve_or_create_scope_anchor_wallet` في [engine.py](file:///d:/MRKT/backend/app/modules/rules/engine.py#L186-L214).
- **المستدعي الوحيد:** `RuleEngineService.create_rule()` في [engine.py](file:///d:/MRKT/backend/app/modules/rules/engine.py#L251) عندما يُمرر `wallet_id=None` (وهو المسار الافتراضي من [opportunities.py](file:///d:/MRKT/backend/app/api/v1/opportunities.py) وواجهة Angular).
- **دالة التمييز:** `is_v1_anchor_wallet(wallet)` في [engine.py](file:///d:/MRKT/backend/app/modules/rules/engine.py#L88-L90) تتحقق من `wallet.code.startswith("__v1_rule_anchor_")`.

### ب. كيفية إنشاء سجلات `__v1_rule_anchor_*` ونطاق المشاركة
- يُبنى الكود بالصيغة: `f"__v1_rule_anchor_{resolved_owner}_{normalized_currency}"`.
- **نطاق السجل:** سجل واحد **لكل مستخدم + عملة** (`owner_user_id` × `currency`)، ويُشارك بين جميع قواعد `BuyRule` التي يملكها نفس المستخدم وبالعملة نفسها؛ **ولا يُشارك بين مستخدمين مختلفين إطلاقاً**، ولا يُنشأ صف لكل قاعدة على حدة.
- **خصائص الصف التقنية:** `role="BUY_WALLET"`, `max_budget=Decimal("0")`, `spent_dry_run=Decimal("0")`, `is_active=True` (لتلبية قيود `CHECK` في `simulated_wallets` دون أي رصيد افتراضي).

### ج. الأثر على جميع عمليات النظام
| المحور | الأثر الفعلي المثبت في الكود |
|---|---|
| **إنشاء `BuyRule`** | يعمل دون تمرير `wallet_id`؛ يتحقق من العملة و`max_buy_price > 0` والخصم والربح والرسوم فقط، ويربط القاعدة بصف المرساة المطابق لـ `(owner_user_id, currency)`. |
| **تعديل واستنساخ `BuyRule`** | `update_rule` لا يمس `wallet_id`. `clone_rule` ينسخ `source.wallet_id` فتبقى القاعدة المستنسخة مربوطة بمرساة المالك نفسه وبحالة `is_active=False`. |
| **حذف `BuyRule`** | لا يوجد Endpoint لحذف القاعدة حالياً؛ وقيد `ondelete="RESTRICT"` يمنع فقط حذف صف `simulated_wallets` ما دامت هناك قواعد مرتبطة به. |
| **تقييم `Opportunities`** | عند تحقق `is_v1_anchor_wallet(wallet)`، يتخطى `evaluate_opportunity()` فحص `wallet.role` وفحص `wallet.remaining_budget < total_cost`، ولا يزيد `wallet.spent_dry_run` عند القرار `APPROVED_FOR_DRY_RUN`. |
| **الأرصدة الافتراضية / Treasury / Buy Keeper** | لا توجد أي أرصدة افتراضية فعالة (`max_budget=0`, `spent_dry_run=0`)؛ مسارات `/opportunities/wallets` محذوفة (`404`) وخيار `TREASURY` غير متاح تشغيلياً. |
| **RBAC وعزل المستخدمين** | المرساة مفصولة بـ `resolved_owner` في `code` وفي `owner_user_id`؛ وعمليات `list_rules` / `update_rule` / `clone_rule` / `evaluate_opportunity` تتحقق من `rule.owner_user_id == actor_user_id` لغير `ADMIN`. |
| **التقارير ولوحات القيادة** | تُخفي واجهة [opportunities.py](file:///d:/MRKT/backend/app/api/v1/opportunities.py) الكود الداخلي `__v1_rule_anchor_*` وتعرض `wallet_code="V1_ACCOUNT_ALLOCATION"` و`wallet_remaining_budget=0`؛ ولا تعرض واجهة [opportunities.component.ts](file:///d:/MRKT/frontend/src/app/features/opportunities/opportunities.component.ts) أي حقول محافظ أو أرصدة. |

---

## 2. التحقق من قاعدة البيانات (قراءة فقط)

- **`mrkt` الرئيسية:** `simulated_wallets = 0`, `buy_rules = 0`, `dry_run_opportunities = 0` *(دون أي تعديل)*.
- **`mrkt_mig_test_p12` المعزولة:** `simulated_wallets = 0`, `buy_rules = 0`, `dry_run_opportunities = 0` *(الاختبارات تعمل داخل معاملات `rollback` ولا تترك صفوفاً عالقة)*.

---

## 3. مقارنة البدائل المعمارية واتخاذ القرار الفني

| البديل | المزايا | المخاطر والتوافق |
|---|---|---|
| **1. الإبقاء على Anchor Wallet مؤقتاً (المطبق حالياً)** | يحقق توافق V1 الكامل فوراً دون أي Migration أو كسر لـ `test_phase_06_rules.py` أو قيود `FK` القائمة في PostgreSQL؛ معزول لكل مستخدم، وصفر بيانات افتراضية في الواجهة. | يُبقي عمود `wallet_id` إلزامياً شكلياً في DB، ويحتاج تصفية صفوف `__v1_rule_anchor_*` عند أي جرد مستقبلي لـ `simulated_wallets`. |
| **2. فصل `BuyRule` عن `SimulatedWallet` عبر Migration مستقبلية** | يزيل `BuyRule.wallet_id` و`DryRunOpportunity.wallet_id` نهائياً، ويمكّن من إضافة `gift_number` لـ `buy_rules` وربط القواعد بـ `TelegramAccount` (Phase 1.4). | يتطلب Migration على PostgreSQL + تحديث `rules/models.py` + تحديث/أرشفة `test_phase_06_rules.py` و`test_phase09_core_requirements.py` و`bootstrap.py`، ويخضع لبوابة موافقة المالك. |
| **3. جعل `wallet_id` قابلاً للـ `NULL` مع الإبقاء على `simulated_wallets`** | يزيل الحاجة لصفوف `__v1_rule_anchor_*` في DB. | يتطلب أيضاً Migration + تعديل `joinedload(BuyRule.wallet)` و`DryRunOpportunity.wallet_id` في `engine.py` و`opportunities.py` مع بقاء جدول خارج النطاق في المخطط. |

### القرار الفني الموصى به والمعتمد مؤقتاً
- **للمرحلة الحالية (قبل Phase 1.4):** الإبقاء على **البديل 1 (Anchor Wallet المؤقت)** لأن الصفر-صفوف في القاعدتين وتكافؤ العزل عبر `(owner_user_id, currency)` يضمنان عدم وجود أي أثر تشغيلي أو مالي مع التزام تام بحظر الـ Migrations في هذه المهمة.
- **في Phase 1.4 (بعد موافقة المالك):** الانتقال مباشرةً إلى **البديل 2** (Migration واحدة نظيفة تُسقط `wallet_id` من `buy_rules` و`dry_run_opportunities` وتُضيف `gift_number` وربط حسابات Telegram).
