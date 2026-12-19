# MRKT — Remaining Work Roadmap (Aligned to V1 Scope)

*(محدّثة في `2026-12-20` بعد تنظيف النطاق وإزالة مسارات FX `YER` ومحافظ TON Connect و`Treasury`/`Buy Keeper` من التشغيل الفعلي.)*

## أولاً: المسارات المكتملة / المعزولة في خط الأساس الحالي
1. **Phase 1.3 — Telegram Live Monitoring (`telegram_native`):** مكتملة وجاهزة للاعتماد النهائي ([PHASE_01_3_REMEDIATION_REPORT.md](file:///d:/MRKT/PHASE_01_3_REMEDIATION_REPORT.md)).
2. **Global Kill Switch UI (`P13-02`):** مكتملة ([PHASE-13-P13-02-KILL-SWITCH-UI-CLOSURE.md](file:///d:/MRKT/docs/PHASE-13-P13-02-KILL-SWITCH-UI-CLOSURE.md)).
3. **Scope Alignment (`scope-alignment-cleanup`):** أُزيلت شاشات ومسارات `/fx`, `/wallets`, `/opportunities/wallets` من التشغيل الفعلي ([SCOPE_ALIGNMENT_IMPLEMENTATION_REPORT.md](file:///d:/MRKT/SCOPE_ALIGNMENT_IMPLEMENTATION_REPORT.md)).

## ثانياً: الأولويات المتبقية ضمن نطاق V1 المعتمد (تنتظر موافقة صاحب المشروع)
1. **Database Cleanup Migration Gate:**
   - إضافة عمود `gift_number` لجدول `buy_rules` وإسقاط قيد `BuyRule.wallet_id -> simulated_wallets.id` في Migration معتمدة.
2. **Phase 1.4 — Multi-Account Telegram Management & Ownership Ledger Gate:**
   - إدارة حسابات Telegram المتعددة، فحص الرصيد الفعلي والهدايا المملوكة لكل حساب على حدة، التوزيع التلقائي للحسابات (`Automatic Account Allocation`)، وتسجيل المشتريات والملكية مع البيع اليدوي.
3. **`MRKT API` Primary Integration (`FR-06`):**
   - إثبات الوصول الرسمي وتفويض API لتفعيل `MrktAdapter` المعزول (الحالة الحالية: `BLOCKED – EXTERNAL ACCESS REQUIRED`).
4. **`Portals` Partners API (`FR-08` — قراءة فقط في V1):**
   - توفير مفتاح قراءة فقط وبناء `adapters/portals.py` للمقارنة فقط.
5. **مسار الشراء الحقيقي من Telegram (فقط عند توفر مسار رسمي ومصرح به ومُثبت).**
