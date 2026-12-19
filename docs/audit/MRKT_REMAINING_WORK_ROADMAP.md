# MRKT — Remaining Work Roadmap (Aligned to V1 Scope)

*(محدّثة في `2026-12-20` بعد إتمام التنظيف المعماري الكامل لنطاق V1 وتطبيق Migration `d9a4c3e2b810` على قاعدة الاختبار المعزولة `mrkt_mig_test_p12`.)*

## أولاً: المسارات المكتملة على خط الأساس الحالي (`scope-alignment-cleanup`)
1. **Phase 1.3 — Telegram Live Monitoring (`telegram_native`):** مكتملة وجاهزة للاعتماد النهائي ([PHASE_01_3_REMEDIATION_REPORT.md](file:///d:/MRKT/PHASE_01_3_REMEDIATION_REPORT.md)).
2. **Global Kill Switch UI (`P13-02`):** مكتملة ([PHASE-13-P13-02-KILL-SWITCH-UI-CLOSURE.md](file:///d:/MRKT/docs/PHASE-13-P13-02-KILL-SWITCH-UI-CLOSURE.md)).
3. **Complete V1 Scope & Database Architecture Cleanup (`d9a4c3e2b810`):**
   - إزالة `SimulatedWallet` / Anchor Wallet، `LinkedTonWallet`، `FxRateSnapshot`، `FxTransactionLink`، Treasury Keeper، Buy Keeper، TON Connect، ومسارات `/fx/*` و`/wallets/ton/*` و`/opportunities/wallets` بالكامل من النماذج والخدمات والواجهات.
   - إضافة `TelegramAccount`، `BuyRuleAccount`، `BuyRule.gift_number`، `DryRunOpportunity.selected_account_id`، `PurchaseRecord`، و`GiftOwnership` مع البيع اليدوي (`SOLD_MANUAL`) واختيار الحساب التلقائي (`AccountAllocationService`).
   - موثقة في [MRKT_V1_COMPLETE_SCOPE_ALIGNMENT_REPORT.md](file:///d:/MRKT/MRKT_V1_COMPLETE_SCOPE_ALIGNMENT_REPORT.md).

## ثانياً: الأولويات المتبقية وبوابات الموافقة
1. **بوابة ترحيل قاعدة البيانات الرئيسية (`mrkt`):**
   - أخذ نسخة احتياطية كاملة قبل أي ترحيل، ثم مراجعة واعتماد تطبيق `c7e4a9d2f105` -> `d9a4c3e2b810` على `mrkt` (توقفت المراجعة هنا لحماية `mrkt` دون تعديل).
2. **`MRKT API` Primary Integration (`FR-06`):**
   - إثبات الوصول الرسمي وتفويض API لتفعيل `MrktAdapter` المعزول (الحالة الحالية: `BLOCKED – EXTERNAL ACCESS REQUIRED`).
3. **`Portals` Partners API (`FR-08` — قراءة فقط في V1):**
   - توفير مفتاح قراءة فقط وبناء `adapters/portals.py` للمقارنة فقط.
4. **مسار الشراء الحقيقي (`PurchaseExecutorProtocol`):**
   - يبقى `PurchaseExecutionService` مقفلاً (`IntegrationNotApprovedError`) حتى يتوفر مسار شراء رسمي ومصرح به ومُثبت.
