# MRKT V1 — Complete Scope Alignment & Database Architecture Cleanup Report

**التاريخ:** `2026-12-20`  
**الفرع:** `scope-alignment-cleanup`  
**التصنيف:** تقرير تنظيف معماري وبرمجي شامل (`Backend` + `Database/Alembic` + `Frontend` + `Tests`)  
**النتيجة النهائية:** `SCOPE_ALIGNED_AND_VERIFIED_ON_ISOLATED_DB` (مع بقاء قاعدة `mrkt` الرئيسية محمية دون تعديل، ودون تنفيذ `commit` أو `push`)

---

## 1. الملخص التنفيذي
تم تنفيذ التنظيف المعماري الكامل لمشروع **MRKT V1** بحيث يتطابق النظام فعلياً مع النطاق المعتمد:
- إزالة كاملة لكل من `SimulatedWallet` و`__v1_rule_anchor_*` و`BuyRule.wallet_id` و`DryRunOpportunity.wallet_id` و`LinkedTonWallet` و`FxRateSnapshot` و`FxTransactionLink` وTreasury/Buy Keeper وTON Connect وإدارة الصرف اليدوية من النماذج والخدمات وواجهات API وواجهة Angular.
- بناء وتفعيل كيانات V1 المعتمدة:
  - `TelegramAccount` (`telegram_accounts`) كحسابات مستقلة بأرصدة وجلسات مشفرة دون خلط أو تجميع للأرصدة.
  - `BuyRule.gift_number` و`BuyRuleAccount` (`buy_rule_accounts`) لربط قواعد الاقتناص بالحسابات المؤهلة.
  - `AccountAllocationService` للاختيار التلقائي للحساب المتصل المناسب ذي الرصيد الكافي دون تعارض.
  - `PurchaseExecutionService` (`purchase_records`) الذي يفرض `IntegrationNotApprovedError` (**Fail-Closed**) ما لم يُحقن منفّذ شراء رسمي ومصرّح به.
  - `GiftOwnershipService` (`gift_ownerships`) لتسجيل الملكية وتكلفة الاقتناء والبيع اليدوي فقط (`OWNED` / `LISTED_MANUAL` / `SOLD_MANUAL` / `TRANSFERRED`).
- إنشاء Migration عكسي جديد [d9a4c3e2b810_v1_scope_alignment_cleanup.py](file:///d:/MRKT/backend/alembic/versions/d9a4c3e2b810_v1_scope_alignment_cleanup.py) واختباره بنجاح (`upgrade` -> `downgrade` -> `upgrade`) على قاعدة الاختبار المعزولة `mrkt_mig_test_p12` مع بقاء قاعدة `mrkt` الرئيسية دون أي تغيير عند `b4d2e8f1c903`.

---

## 2. جرد قاعدة البيانات وقرارات التنظيف (`DB Audit`)

| الجدول | الغرض | القرار | السبب |
|---|---|---|---|
| `users`, `roles`, `user_roles`, `refresh_tokens`, `security_audit_logs` | المصادقة وRBAC والتدقيق | `KEEP` | أساسي لأمان النظام وصلاحياته |
| `market_data_sources`, `ingestion_runs`, `gift_collections`, `gift_identities`, `market_listings`, `price_observations` | مصادر السوق وبيانات الهدايا والأسعار | `KEEP` | صلب منصة المراقبة ومقارنة الأسعار |
| `telegram_monitor_states`, `telegram_poll_cycles`, `telegram_poll_pages` | مراقبة Telegram Live (Phase 1.3) | `KEEP` | مراقبة MTProto الحية |
| `system_control_state` | Kill Switch العالمي | `KEEP` | بوابة إيقاف الطوارئ |
| `buy_rules` | قواعد الاقتناص | `MODIFY` | إضافة `gift_number` وإسقاط `wallet_id` |
| `dry_run_opportunities` | تقييم الفرص | `MODIFY` | إسقاط `wallet_id` وإضافة `selected_account_id` |
| `telegram_accounts` | حسابات Telegram المستقلة | `CREATE` | استبدال المحافظ الافتراضية بحسابات حقيقية |
| `buy_rule_accounts` | أهلية الحسابات لكل قاعدة | `CREATE` | دعم التوزيع التلقائي للحسابات |
| `purchase_records` | سجل المشتريات وقفل التكرار | `CREATE` | تسجيل عمليات الشراء ونتائجها |
| `gift_ownerships` | ملكية الهدايا والبيع اليدوي | `CREATE` | تتبع الهدايا المشتراة وتكلفتها وبيعها يدوياً |
| `simulated_wallets` | محافظ افتراضية / Anchor | `DROP` | خارج نطاق V1 بالكامل |
| `linked_ton_wallets` | محافظ TON Connect | `DROP` | خارج نطاق V1 بالكامل |
| `fx_rate_snapshots`, `fx_transaction_links` | لقطات وربط FX اليدوي/المالي | `DROP` | خارج نطاق V1 بالكامل |

---

## 3. التحقق من Migration (`d9a4c3e2b810`) وعزل قواعد البيانات
- **قاعدة الاختبار المعزولة (`mrkt_mig_test_p12`):**
  - نُفذت دورة كاملة: `upgrade c7e4a9d2f105 -> d9a4c3e2b810` (`EXIT=0`)، ثم `downgrade d9a4c3e2b810 -> c7e4a9d2f105` (`EXIT=0`)، ثم `upgrade -> d9a4c3e2b810` (`EXIT=0`).
  - عدد الجداول الحالية: `22` جدولاً (بما فيها `telegram_accounts`, `buy_rule_accounts`, `purchase_records`, `gift_ownerships`)، وخلوها تماماً من `simulated_wallets`, `linked_ton_wallets`, `fx_rate_snapshots`, `fx_transaction_links`.
  - بيانات Phase 1.2/1.3 الحية محفوظة بالكامل: `17` عرضاً حياً (`is_test_mock=false`) في `market_listings` بما فيها `PlushPepe-1885`.
- **قاعدة البيانات الرئيسية (`mrkt`):**
  - لم يطرأ عليها أي Migration أو كتابة أو حذف؛ لا تزال عند `alembic_version = b4d2e8f1c903`.

---

## 4. الملفات والمكونات المحذوفة والمحدثة
### المحذوفة (خارج نطاق V1):
- `backend/app/modules/wallets/` بالكامل (`SimulatedWallet`, `LinkedTonWallet`, `ton_connect.py`).
- `backend/app/api/v1/fx.py` و`backend/app/api/v1/ton_wallets.py`.
- `backend/app/modules/pricing/fx_{cache,contracts,health,registry,service}.py` (مع الإبقاء فقط على [fx.py](file:///d:/MRKT/backend/app/modules/pricing/fx.py) كخدمة تحويل حسابية مستقلة لمقارنة الأسعار).
- `9` ملفات اختبار قديمة خاصة بـ TON Connect وFX `YER`: `test_phase12_*`, `test_linked_ton_wallets_model.py`, `test_ton_*`.

### المضافة والمحدثة (V1):
- **Models & Services:**
  - [accounts/models.py](file:///d:/MRKT/backend/app/modules/accounts/models.py), [accounts/service.py](file:///d:/MRKT/backend/app/modules/accounts/service.py)
  - [rules/models.py](file:///d:/MRKT/backend/app/modules/rules/models.py), [rules/engine.py](file:///d:/MRKT/backend/app/modules/rules/engine.py)
  - [execution/models.py](file:///d:/MRKT/backend/app/modules/execution/models.py), [execution/service.py](file:///d:/MRKT/backend/app/modules/execution/service.py)
  - [ledger/models.py](file:///d:/MRKT/backend/app/modules/ledger/models.py), [ledger/service.py](file:///d:/MRKT/backend/app/modules/ledger/service.py)
- **APIs & Config:**
  - [telegram_accounts.py](file:///d:/MRKT/backend/app/api/v1/telegram_accounts.py), [purchases.py](file:///d:/MRKT/backend/app/api/v1/purchases.py), [opportunities.py](file:///d:/MRKT/backend/app/api/v1/opportunities.py), [router.py](file:///d:/MRKT/backend/app/api/v1/router.py), [config.py](file:///d:/MRKT/backend/app/core/config.py)
- **Frontend (Angular):**
  - [telegram-accounts.component.ts](file:///d:/MRKT/frontend/src/app/features/telegram-accounts/telegram-accounts.component.ts) (`/telegram-accounts`)
  - [purchases.component.ts](file:///d:/MRKT/frontend/src/app/features/purchases/purchases.component.ts) (`/purchases`)
  - [opportunities.component.ts](file:///d:/MRKT/frontend/src/app/features/opportunities/opportunities.component.ts) (`gift_number`, `allowed_account_ids`, `selected_account_code`)
  - [mrkt-api.service.ts](file:///d:/MRKT/frontend/src/app/core/services/mrkt-api.service.ts), [market.models.ts](file:///d:/MRKT/frontend/src/app/core/models/market.models.ts), [app.routes.ts](file:///d:/MRKT/frontend/src/app/app.routes.ts), [app.ts](file:///d:/MRKT/frontend/src/app/app.ts)

---

## 5. نتائج الاختبارات الفعلية بعد التعديل الأخير
- **Backend (`pytest` على `mrkt_mig_test_p12`):** `95 passed, 0 failed` (`EXIT=0`):
  - `test_scope_alignment.py` (3/3): تحقق من `404` لمسارات `/fx/*`, `/wallets/ton/*`, `/opportunities/wallets`، وإنشاء `TelegramAccount` و`BuyRule` بـ `gift_number` و`allowed_account_ids`، ورفض الحالات (`REJECTED_NO_ELIGIBLE_ACCOUNT`, `REJECTED_ACCOUNT_DISCONNECTED`, `REJECTED_INSUFFICIENT_BALANCE`, `REJECTED_ACCOUNT_CONFLICT`)، وقفل `PurchaseExecutionService` (`IntegrationNotApprovedError` عند `executor=None`)، وتنفيذ الشراء عبر منفّذ محقون (`CONFIRMED` + `GiftOwnership(OWNED)` + خصم رصيد الحساب + البيع اليدوي `SOLD_MANUAL`)، وبقاء مراقبة Telegram وحظر MRKT وحسابات `pricing/fx.py` سليمة.
  - `test_phase_06_rules.py`, `test_phase09_core_requirements.py`, `test_phase_07_step4_rbac_isolation.py`, `test_phase13_telegram_monitoring.py`, `test_telegram_native_poc.py`, `test_adapters_poc.py`, `test_health.py`, `test_ingestion_engine.py`, `test_market_data_foundation.py`, `test_phase_03_3.py`, `test_phase_05_simulation.py`: جميعها ناجحة.
- **Frontend (`Vitest`):** `4 test files, 25 tests passed` (`TEST_EXIT=0`).
- **Frontend (`ng build`):** نجح دون أخطاء (`BUILD_EXIT=0`).

---

## 6. الحدود والمتطلبات الخارجية المتبقية
- لم يُنفذ أي شراء حقيقي أو اتصال حي جديد بـ Telegram أثناء هذا التنظيف.
- تكامل `MRKT API` ما زال `BLOCKED` بانتظار التفويض الرسمي، و`Portals` ينتظر مفتاح Partners API للقراءة فقط، وتطبيق `d9a4c3e2b810` على `mrkt` الرئيسية ينتظر موافقة صريحة من صاحب المشروع بعد النسخ الاحتياطي.
