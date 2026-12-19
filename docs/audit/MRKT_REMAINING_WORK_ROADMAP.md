# MRKT — Remaining Work Roadmap (Post Phase 10 Baseline)

## الأولوية P0 — Phase 10: Integration POC Gate
1. **`P10.1` — MRKT API (`Primary Integration` — `DEC-10-01`):**
   - إثبات الوصول الرسمي وتفويض API، ثم تفعيل `MrktAdapter` المعزول مع معالجة المصادقة، Rate Limits، Timeouts، Retries، Pagination، Normalization، Freshness، وMonitoring.
   - الحالة الحالية: **`BLOCKED – EXTERNAL ACCESS REQUIRED`** (لا تُستبدل المعمارية بمصدر آخر).
2. **`P10.2` / `Phase 12` — FX Foundation Implementation (`DEC-11-01`–`DEC-11-03`, `DEC-12-01`–`DEC-12-03`):**
   - **الحالة:** **`PHASE 12 = COMPLETED & ACCEPTED`** (`2026-12-19` — Migration `b4d2e8f1c903 (head)`، `FINAL ACCEPTANCE RUN: 163 passed, 0 failed, 0 skipped`).
   - المرجع: [PHASE-12-POSTGRESQL-VERIFICATION-REPORT.md](file:///d:/MRKT/docs/PHASE-12-POSTGRESQL-VERIFICATION-REPORT.md).
   - اختيار مزوّد `OFFICIAL_RATE` الحي النهائي ما زال مفتوحًا (`DEC-10-07`).
3. **`P10.3` — Telegram Native (`MTProto`, Secondary):** توفير `api_id`/`api_hash` وحساب اختبار مصرح به لإثبات `payments.getResaleStarGifts` (قراءة فقط أولًا).
4. **`P10.4` — Portals Partners API (Secondary Read-Only):** توفير مفتاح قراءة فقط وبناء `adapters/portals.py` للمقارنة فقط.
5. **`P10.5` — Keeper / TON Connect (Staging HTTPS):** نشر بيئة Staging بمطابقة `TONCONNECT_EXPECTED_DOMAIN` وإثبات ربط Tonkeeper حي دون توقيع معاملات مالية.

## الأولوية P1 — Phase 13 (`IN PROGRESS` — `DEC-13-01`–`DEC-13-05`)
6. **Phase 13 — الخطة التنفيذية النهائية ([PHASE-13-FINAL-EXECUTION-PLAN.md](file:///d:/MRKT/docs/PHASE-13-FINAL-EXECUTION-PLAN.md)):**
   - **`P13-00`** (DB Safety Gate + ترقية `mrkt` إلى `b4d2e8f1c903` + نسخة احتياطية موثقة): **`PASS`**.
   - **`P13-01`** (FX Management UI): **`COMPLETED & ACCEPTED`** ([PHASE-13-P13-01-FX-UI-CLOSURE.md](file:///d:/MRKT/docs/PHASE-13-P13-01-FX-UI-CLOSURE.md) — شاملةً Chrome E2E وإصلاحي `auth.interceptor.ts` و`fx.component.ts`).
   - **`P13-02`** (Global Kill Switch UI): **`COMPLETED & READY FOR ACCEPTANCE`** ([PHASE-13-P13-02-KILL-SWITCH-UI-CLOSURE.md](file:///d:/MRKT/docs/PHASE-13-P13-02-KILL-SWITCH-UI-CLOSURE.md) — `73/73 Vitest`, `tsc 0`, `build 0`, Chrome E2E `14/14`).
   - **`P13-03`**, **`P13-04`**, **`P13-05`**: **`NOT STARTED`** (بانتظار مراجعة واعتماد `P13-02` وتصريح بدء `P13-03`).
7. **عزل قاعدة بيانات الاختبار الدائمة** وتنظيف الحسابات الاختبارية المتبقية بموافقة المالك.

## الأولوية P2 — المراحل المستقبلية بعد موافقة المالك وتوفر الوصول الخارجي
8. **Phase 14 — Accounts & External Connectors Gate:** إدارة حسابات Telegram (`FR-17`, `FR-18` + QR Login + تشفير الجلسات `NFR-01`) + تفعيل `MRKT API` / `MTProto` / `Portals` / `OFFICIAL_RATE` الحي.
9. **Phase 15 — Financial Wallets, Execution Coordinator & Reconciliation:** `Treasury + 5 Purchase Wallets` (`DEC-10-05`, `FR-19`) + `Execution Coordinator` (`FR-20`–`FR-23`) + `Tonkeeper Staging HTTPS` (`P10.5`).
10. **تحسينات UX غير المانعة:** تقليص CSS في `wallets.component.ts` (< `4.00 kB`)، وتقليل استدعاء `auth/refresh` عند الدخول دون Cookie، وتحديث نصوص المراحل القديمة.
