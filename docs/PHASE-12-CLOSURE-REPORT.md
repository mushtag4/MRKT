# MRKT — Phase 12 Planning Closure Report

**تاريخ الإغلاق والاعتماد:** `2026-12-19`  
**الحالة:** **`PHASE 12 = COMPLETED & ACCEPTED`**  
**دليل القبول النهائي:** `FINAL ACCEPTANCE RUN` على `mrkt_mig_test_p12` (`b4d2e8f1c903 (head)`) + Redis 7 الحي — **`163 passed, 0 failed, 0 skipped, 1 warning in 53.33s`**.  
**مؤكد:** صفر `commit`/`push`، لم تبدأ Phase 13.

---

## 1. القرارات الرسمية المنعكسة في الخطة
- **`DEC-11-01` (`MARKET_RATE` = `manual`):** `Manual Audited Entry` + مصدر ودليل مرجعي + منطقة + وقت سريان + `AuditService`.
- **`DEC-11-02` (`FX Data Model` = `hybrid`):** جدولان `fx_rate_snapshots` + `fx_transaction_links` مع `Immutability` و`ON DELETE RESTRICT`.
- **`DEC-11-03` (`Regional Rates` = `separate`):** عزل كامل بين `SANA_A` و`ADEN` ومنع Fallback أو المتوسطات.
- **`DEC-12-01` (`Dual-Control` = `NO`):** السماح للمستخدم المخوّل بإدخال السعر واعتماده بنفسه مع بقاء RBAC و`AuditLog` الإلزامي (إنشاء/اعتماد/رفض/تصحيح) و`Immutability` كاملة.
- **`DEC-12-02` (`currency_variant` = `OPTIONAL`):** اختياري لـ `YER MARKET_RATE` (`OLD_NOTES` | `NEW_NOTES`) دون استنتاج تلقائي؛ رفض صريح إذا تطلبت عملية فئة محددة غير متوفرة.
- **`DEC-12-03` (`Cache TTL`):** `OFFICIAL_RATE = 15 minutes (900s)` و`MARKET_RATE = 60 seconds` — TTL للـ Cache فقط، مفصول عن `expires_at` وحداثة وصلاحية السعر.

## 2. تصحيح ترتيب المهام (Contract Freeze أولًا)
- أُلغي التوازي السابق بين `P12-T1` و`P12-T2`.
- الترتيب المعتمد الآن: **`P12-T2` (Contract Freeze)** ← **`P12-T1` (Models & Migration)** و**`P12-T3` (Registry)** ← **`P12-T4` (FX Service & Cache)** ← **`P12-T5`/`P12-T6`/`P12-T7`** ← **`P12-T8` (Full Regression)**.

## 3. الملفات السبعة المحدّثة داخل `docs/`
1. [PHASE-12-FX-IMPLEMENTATION-PLAN.md](file:///d:/MRKT/docs/PHASE-12-FX-IMPLEMENTATION-PLAN.md)
2. [PHASE-12-FX-TASK-BREAKDOWN.md](file:///d:/MRKT/docs/PHASE-12-FX-TASK-BREAKDOWN.md)
3. [PHASE-12-FX-API-DESIGN.md](file:///d:/MRKT/docs/PHASE-12-FX-API-DESIGN.md)
4. [PHASE-12-FX-MIGRATION-PLAN.md](file:///d:/MRKT/docs/PHASE-12-FX-MIGRATION-PLAN.md)
5. [PHASE-12-FX-TEST-STRATEGY.md](file:///d:/MRKT/docs/PHASE-12-FX-TEST-STRATEGY.md)
6. [PHASE-12-FX-RISKS-AND-DEPENDENCIES.md](file:///d:/MRKT/docs/PHASE-12-FX-RISKS-AND-DEPENDENCIES.md)
7. [PHASE-12-CLOSURE-REPORT.md](file:///d:/MRKT/docs/PHASE-12-CLOSURE-REPORT.md)

## 4. التعارضات الموثقة بين الوثائق والكود الحالي
- `backend/app/modules/pricing/fx.py` (من Phase 09) لا يحتوي بعد على `rate_type`, `region`, `currency_variant`, `effective_from`, `expires_at`, أو فصل `quoted_at`/`fetched_at`.
- لا يوجد حتى الآن جدولا `fx_rate_snapshots` و`fx_transaction_links` في قاعدة البيانات (آخر Revision: `a91c2e4b7d01`).

## 5. حزمة جاهزية التصريح بالتنفيذ (Execution Authorization Readiness)
- **جاهز محليًا دون مفاتيح خارجية (بعد التصريح الصريح):** `P12-T2` → `P12-T1` → `P12-T3` → `P12-T4` → `P12-T5`/`T6`/`T7` → `P12-T8`.
- **متوقف خارجيًا (`BLOCKED`):** `MRKT API` (`Primary Integration` — `DEC-10-01`)، مزوّد `OFFICIAL_RATE` النهائي (`DEC-10-07`)، `Telegram MTProto`، `Portals API`.
- **خارج النطاق (يتطلب موافقة منفصلة):** أي شراء حقيقي أو تحويل TON أو استخدام أسرار إنتاجية.

## 6. الحالة النهائية
**`PHASE 12 = COMPLETED & ACCEPTED`** — اعتمد مالك المشروع إغلاق Phase 12 بناءً على [PHASE-12-POSTGRESQL-VERIFICATION-REPORT.md](file:///d:/MRKT/docs/PHASE-12-POSTGRESQL-VERIFICATION-REPORT.md). لم تبدأ Phase 13 وبانتظار تصريح مستقل من المالك.
