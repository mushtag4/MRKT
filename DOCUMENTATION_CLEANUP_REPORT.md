# MRKT — Documentation Cleanup & Pruning Report

**التاريخ:** `2026-12-20`  
**الفرع:** `scope-alignment-cleanup`

---

## 1. الإحصاء الإجمالي لملفات Markdown

- **إجمالي ملفات `*.md` المفحوصة في المستودع (خارج `node_modules/`, `.venv/`, `.git/`, `.pytest_cache/`):** **`92` ملفاً** قبل التنظيف *(إضافةً إلى ملفين تلقائيين للذاكرة المؤقتة `.pytest_cache/README.md` و`backend/.pytest_cache/README.md` مستبعدين من التتبع)*.
- **الملفات المحذوفة (`DELETE`):** **`40` ملفاً** (مخصصة حصرياً لوظائف خارج نطاق MRKT V1).
- **الملفات المحتفظ بها / المؤرشفة / المحدّثة (`KEEP` + `UPDATE` + `ARCHIVE`):** **`52` ملفاً** (قبل إضافة التقارير الثلاثة الجديدة لهذه المراجعة: `SCOPE_ANCHOR_WALLET_AUDIT.md`, `DOCUMENTATION_CLEANUP_REPORT.md`, `SCOPE_CLEANUP_FINAL_REVIEW.md` ليصبح الإجمالي `55` ملفاً).
- **الملفات التي تعذر تصنيفها بثقة:** **`0` ملفات**.
- **الروابط المكسورة بعد التنظيف:** **`0` روابط** (فُحصت كافة الملفات المتبقية وتم إصلاح `3` روابط في `docs/audit/MRKT_REMAINING_WORK_ROADMAP.md`).

---

## 2. قائمة الملفات المحذوفة (`DELETE` — 40 ملفاً)

### أ. مسار TON Connect / Keeper Wallet Management (`Phase 08 P8-T1*` — 19 ملفاً)
حُذفت لأنها خطط وتقارير وتدقيقات خاصة بإدارة محافظ TON Connect خارج نطاق V1 المعتمد:
1. `docs/PHASE-08-P8-T1-FRONTEND-TON-CONNECT-IMPLEMENTATION-PLAN.md`
2. `docs/PHASE-08-P8-T1-STEP-2-IMPLEMENTATION-PLAN.md`
3. `docs/PHASE-08-P8-T1.1-TON-CONNECT-DESIGN.md`
4. `docs/PHASE-08-P8-T1.2-COMPLETION-AUDIT.md`
5. `docs/PHASE-08-P8-T1.2-TON-PROOF-CORE-REPORT.md`
6. `docs/PHASE-08-P8-T1.3-CHALLENGE-REPLAY-REPORT.md`
7. `docs/PHASE-08-P8-T1.4-ACCEPTANCE-MATRIX.md`
8. `docs/PHASE-08-P8-T1.4-B-STEP-2.2-ACCEPTANCE-MATRIX.md`
9. `docs/PHASE-08-P8-T1.4-B-STEP-2.2-RATE-LIMITING-DESIGN.md`
10. `docs/PHASE-08-P8-T1.4-B-STEP-2.2.2-IMPLEMENTATION-REPORT.md`
11. `docs/PHASE-08-P8-T1.4-B-STEP-3.1-ACCEPTANCE-MATRIX.md`
12. `docs/PHASE-08-P8-T1.4-B-STEP-3.1-API-CONTRACTS.md`
13. `docs/PHASE-08-P8-T1.4-B-STEP-3.1-BLOCKER-REMEDIATION-REPORT.md`
14. `docs/PHASE-08-P8-T1.4-B-STEP-3.1-CLOSURE-RECORD.md`
15. `docs/PHASE-08-P8-T1.4-B-STEP-3.1-IMPLEMENTATION-REPORT.md`
16. `docs/PHASE-08-P8-T1.4-B-STEP-3.2-CLOSURE-RECORD.md`
17. `docs/PHASE-08-P8-T1.4-B-STEP-3.2-SCOPE-RECONCILIATION-REPORT.md`
18. `docs/PHASE-08-P8-T1.4-DESIGN.md`
19. `docs/PHASE-08-P8-T1.4-THREAT-MODEL.md`

### ب. مسار إدارة صرف العملات الورقية (`Phase 11 & Phase 12 FX YER/USD/SAR` — 13 ملفاً)
حُذفت لأنها خطط ومواصفات API وهجرة وتقارير نظام الصرف اليدوي وإدارة العملات المستبعدة من V1:
20. `docs/PHASE-11-CLOSURE-REPORT.md`
21. `docs/PHASE-11-FX-ARCHITECTURE.md`
22. `docs/PHASE-11-FX-DATA-MODEL.md`
23. `docs/PHASE-11-FX-PROVIDER-COMPARISON.md`
24. `docs/PHASE-11-FX-PROVIDER-RESEARCH.md`
25. `docs/PHASE-12-CLOSURE-REPORT.md`
26. `docs/PHASE-12-FX-API-DESIGN.md`
27. `docs/PHASE-12-FX-IMPLEMENTATION-PLAN.md`
28. `docs/PHASE-12-FX-MIGRATION-PLAN.md`
29. `docs/PHASE-12-FX-RISKS-AND-DEPENDENCIES.md`
30. `docs/PHASE-12-FX-TASK-BREAKDOWN.md`
31. `docs/PHASE-12-FX-TEST-STRATEGY.md`
32. `docs/PHASE-12-POSTGRESQL-VERIFICATION-REPORT.md`

### ج. خطط وتقارير Phase 13 القديمة المتعارضة مع نطاق V1 (8 ملفات)
حُذفت لأنها تخطط أو توثق واجهة FX UI (`P13-01`) والخزينة/المحافظ الخمس كمسار نشط:
33. `docs/MRKT-POST-PHASE-12-STRATEGIC-REVIEW.md`
34. `docs/PHASE-13-ACCEPTANCE-CRITERIA.md`
35. `docs/PHASE-13-DEPENDENCY-MAP.md`
36. `docs/PHASE-13-FINAL-EXECUTION-PLAN.md`
37. `docs/PHASE-13-P13-01-FX-UI-CLOSURE.md`
38. `docs/PHASE-13-PROPOSAL.md`
39. `docs/PHASE-13-RISKS-AND-DECISIONS.md`
40. `docs/PHASE-13-TASK-BREAKDOWN.md`

---

## 3. الملفات المحدّثة (`UPDATE` — 4 ملفات)

1. [docs/README_ابدأ_من_هنا.md](file:///d:/MRKT/docs/README_ابدأ_من_هنا.md): تحديث خلاصة النطاق لتعكس V1 المعتمد (MRKT الأساسي، Telegram لمراقبة العروض وتوزيع الحسابات، Portals قراءة فقط، وإزالة Keeper Treasury/المحافظ الافتراضية).
2. [docs/audit/MRKT_REMAINING_WORK_ROADMAP.md](file:///d:/MRKT/docs/audit/MRKT_REMAINING_WORK_ROADMAP.md): إزالة الروابط المكسورة لملفات Phase 12/13 المحذوفة وتحديث خارطة الأولويات لنطاق V1 المعتمد.
3. [docs/MRKT-PROJECT-ROADMAP-AND-CURRENT-STATE.md](file:///d:/MRKT/docs/MRKT-PROJECT-ROADMAP-AND-CURRENT-STATE.md): وسمها صراحةً كلقطة تاريخية لمرحلة Phase 08 والإشارة إلى المرجع المعتمد الحالي.
4. [PROJECT_IMPLEMENTATION_STATUS.md](file:///d:/MRKT/PROJECT_IMPLEMENTATION_STATUS.md): تحديث حالة المسار وإضافة نتائج تنظيف الوثائق وفحص Anchor Wallet.

---

## 4. الملفات المحتفظ بها (`KEEP` + `ARCHIVE` — 48 ملفاً إضافياً، المجموع 52 قبل هذه المراجعة)

- **وثائق التشغيل والمرجعية الحالية (`KEEP`):**
  - `README.md`, `frontend/README.md`, `TELEGRAM_INTEGRATION_GUIDE.md`, `PROJECT_IMPLEMENTATION_STATUS.md`, `PROJECT_FORENSIC_AUDIT.md`, `SCOPE_ALIGNMENT_AUDIT.md`, `SCOPE_ALIGNMENT_IMPLEMENTATION_REPORT.md`, `SCOPE_ALIGNMENT_TEST_REPORT.md`, `OUT_OF_SCOPE_FEATURES_REPORT.md`.
- **وثائق Phase 1 / 1.2 / 1.3 Telegram Native Monitoring (`KEEP`):**
  - `PHASE_01_TELEGRAM_POC_REPORT.md`, `PHASE_01_TEST_RESULTS.md`, `PHASE_01_2_DATA_VALIDATION.md`, `PHASE_01_2_LIVE_FETCH_REPORT.md`, `PHASE_01_2_REMEDIATION_REPORT.md`, `PHASE_01_2_REMEDIATION_TESTS.md`, `PHASE_01_2_TEST_RESULTS.md`, `PHASE_01_3_DATABASE_AUDIT.md`, `PHASE_01_3_DATABASE_SAFETY_AUDIT.md`, `PHASE_01_3_FINAL_ACCEPTANCE_AUDIT.md`, `PHASE_01_3_IMPLEMENTATION_PLAN.md`, `PHASE_01_3_IMPLEMENTATION_REPORT.md`, `PHASE_01_3_REMEDIATION_REPORT.md`, `PHASE_01_3_REMEDIATION_TESTS.md`, `PHASE_01_3_TEST_RESULTS.md`.
- **وثائق البنية والأساس والتدقيق والأمان (`KEEP` / `ARCHIVE`):**
  - `GITHUB_CHECKPOINT_REPORT.md`, `docs/PHASE-01-REPORT.md`, `docs/PHASE-02-FINAL-AUDIT.md`, `docs/PHASE-02-INTEGRATION-FEASIBILITY.md`, `docs/PHASE-03.1-FINAL-AUDIT.md`, `docs/PHASE-03.1-MARKET-DATA-FOUNDATION.md`, `docs/PHASE-03.2-MARKET-DATA-INGESTION.md`, `docs/PHASE-03.3-ANALYSIS-AND-DESIGN.md`, `docs/PHASE-07-AUTH-SECURITY-DESIGN.md`, `docs/PHASE-07-STEP-02-REPORT.md`, `docs/PHASE-07-STEP-03-REPORT.md`, `docs/PHASE-08-INTEGRATION-ACCEPTANCE-MATRIX.md`, `docs/PHASE-08-INTEGRATION-POC-PLAN.md`, `docs/PHASE-08-READINESS-REPORT.md`, `docs/PHASE-08-RISK-REGISTER.md`, `docs/PHASE-09-CORE-REQUIREMENTS-CLOSURE.md`, `docs/PHASE-10-INTEGRATION-POC-PLAN.md`, `docs/PHASE-10-INTEGRATION-POC-REPORT.md`, `docs/PHASE-13-P13-02-KILL-SWITCH-UI-CLOSURE.md`.
  - مجلد `docs/audit/*` (`MRKT_BUG_FIX_LOG.md`, `MRKT_DECISIONS_REQUIRED.md`, `MRKT_FULL_SYSTEM_AUDIT.md`, `MRKT_IMPLEMENTATION_STATUS.md`, `MRKT_PLAYWRIGHT_E2E_REPORT.md`, `MRKT_REQUIREMENTS_COMPLIANCE_MATRIX.md`).
