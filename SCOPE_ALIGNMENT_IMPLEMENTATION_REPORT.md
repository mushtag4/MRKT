# MRKT — Scope Alignment Implementation Report

**التاريخ:** `2026-12-20`  
**الفرع:** `scope-alignment-cleanup` *(مشتق من `d40b3843b02513bc5a9458a643ab159d22d048a5`)*  
**الحالة النهائية:** **`SCOPE_ALIGNED`** *(ضمن حدود عدم تنفيذ Migrations أو بدء Phase 1.4 قبل موافقة صاحب المشروع)*

---

## 1. ملخص التعديلات المنفذة

تم توحيد النظام التشغيلي (Backend APIs + Services + Angular UI + Tests) مع نطاق **MRKT V1** المعتمد:

### أ. Backend ([router.py](file:///d:/MRKT/backend/app/api/v1/router.py), [opportunities.py](file:///d:/MRKT/backend/app/api/v1/opportunities.py), [engine.py](file:///d:/MRKT/backend/app/modules/rules/engine.py), [fx.py](file:///d:/MRKT/backend/app/modules/pricing/fx.py))
1. **إلغاء المسارات المالية الخارجة عن النطاق من التشغيل:**
   - إزالة `fx_router` (`/api/v1/fx/*`) و`ton_wallets_router` (`/api/v1/wallets/ton/*`) من `api_v1_router`.
   - إزالة مسارات المحافظ الداخلية `/api/v1/opportunities/wallets` (`GET` و`POST`) من `opportunities.py`.
2. **فصل `BuyRule` تشغيلياً عن المحافظ الافتراضية دون Migration:**
   - جُعل حقل `wallet_id` اختيارياً في `BuyRuleCreateSchema` (`wallet_id: int | None = None`).
   - أُضيف في `RuleEngineService` مسار داخلي `_resolve_or_create_scope_anchor_wallet()` يُوفر صف توافق تقني غير تشغيلي (`__v1_rule_anchor_{owner}_{currency}`) لتلبية قيد المفتاح الأجنبي القائم في PostgreSQL (`buy_rules.wallet_id -> simulated_wallets.id`) دون أي تغيير على الجداول أو الـ Migrations.
   - في `evaluate_opportunity()`: عند استخدام مرساة V1 (`is_v1_anchor_wallet`), يقيّم المحرك القاعدة (السعر المرجعي، الحد الأقصى للشراء، الخصم، صافي الربح، ROI%، الحداثة، الرسوم المعروفة، Kill Switch) دون اقتطاع أو رفض مبني على أرصدة محافظ افتراضية، ويظهر `wallet_code` كـ `"V1_ACCOUNT_ALLOCATION"`.
3. **فصل تحويل عملات الهدايا (`TON/STARS/GRAM`) عن إدارة الصرف:**
   - فُصل [fx.py](file:///d:/MRKT/backend/app/modules/pricing/fx.py) و[engine.py](file:///d:/MRKT/backend/app/modules/rules/engine.py) عن `fx_contracts.py` باستخدام `validate_supported_currency` (`TON`, `STARS`, `GRAM` فقط).
4. **الحفاظ التام على حدود الأسواق وPhase 1.3:**
   - بقيت [telegram_monitor.py](file:///d:/MRKT/backend/app/modules/marketplaces/telegram_monitor.py) و[telegram_monitoring.py](file:///d:/MRKT/backend/app/api/v1/telegram_monitoring.py) سليمة دون تغيير.
   - بقي `MrktAdapter` محجوباً عن الاتصال الحي (`IntegrationNotApprovedError`) لعدم توفر تفويض/API رسمي بعد.

### ب. Frontend ([app.ts](file:///d:/MRKT/frontend/src/app/app.ts), [app.routes.ts](file:///d:/MRKT/frontend/src/app/app.routes.ts), [mrkt-api.service.ts](file:///d:/MRKT/frontend/src/app/core/services/mrkt-api.service.ts), [market.models.ts](file:///d:/MRKT/frontend/src/app/core/models/market.models.ts), [opportunities.component.ts](file:///d:/MRKT/frontend/src/app/features/opportunities/opportunities.component.ts))
1. إزالة `/wallets` و`/fx` من القائمة الجانبية ومسارات التوجيه.
2. إعادة بناء شاشة `/opportunities` (`قواعد الاقتناص والفرص`) بدون أي إنشاء أو اختيار للمحافظ الافتراضية أو `TREASURY`، مع تمكين إدخال سمات الهدية (`Collection`, `Model`, `Backdrop`, `Symbol`)، والحد الأقصى للشراء، والخصم، والربح المستهدف، وROI %، ورسوم المعاملة، وعرض القواعد والفرص المقيّمة بوضوح.
3. تنظيف `MrktApiService` و`market.models.ts` وحذف ملفات الواجهة والخدمات والنماذج والاختبارات الخاصة بـ `fx` و`wallets` (`9` ملفات) ومواءمة `app.spec.ts`.

---

## 2. بوابات الموافقة المطلوبة للمرحلة القادمة (لم تُنفذ تلقائياً)

بالتزام تام بقواعد التوقف:
1. **موافقة Migration قاعدة البيانات:** لإسقاط قيد `wallet_id` عن `buy_rules` و`dry_run_opportunities`، وإضافة `gift_number` لـ `buy_rules`، وإضافة جداول Phase 1.4 (`TelegramAccount`، التوزيع التلقائي للحسابات، وسجل المشتريات والملكية).
2. **موافقة تنظيف الجداول التاريخية:** في حال الرغبة بحذف `simulated_wallets`, `linked_ton_wallets`, `fx_rate_snapshots`, `fx_transaction_links` مستقبلاً.
3. **إثبات مسارات التكامل الرسمية (عند توفرها):** تفويض `MRKT` API، مفتاح `Portals` للقراءة فقط، ومسار الشراء المعتمد عبر Telegram.
