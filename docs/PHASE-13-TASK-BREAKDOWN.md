# MRKT — Phase 13 Task Breakdown (Proposed)

**الحالة:** **`APPROVED / READY FOR IMPLEMENTATION`** — التنفيذ متسلسل ببوابات قبول مستقلة وفق `DEC-13-05` ([PHASE-13-FINAL-EXECUTION-PLAN.md](file:///d:/MRKT/docs/PHASE-13-FINAL-EXECUTION-PLAN.md)). لم يبدأ التنفيذ بعد.

| المسار | الوصف | الاعتمادية | قرار المالك |
|---|---|---|---|
| **`P13-00`** | Pre-Implementation Readiness: Git Review (`DEC-13-03`) + DB Backup/Restore Plan لـ `mrkt` (`DEC-13-04`) | — | موثّق؛ الترقية تتطلب تصريحًا مستقلًا |
| **`P13-01`** | **FX Management UI** (فصل `OFFICIAL_RATE`/`MARKET_RATE`, `region`, `currency_variant` اختياري, اعتماد/رفض, `snapshots`, `health`) | `P13-00` + تصريح البدء | **`DEC-13-05`** (بوابة قبول 1) |
| **`P13-02`** | **Global Kill Switch UI** (`FR-29`, تأكيد, سبب, `AuditLog`, رفض `Dry-run` الجديد) | اجتياز `P13-01` | **`DEC-13-05`** (بوابة قبول 2) |
| **`P13-03`** | **Inventory & Manual Resale Foundation** (`SHARED SYSTEM INVENTORY`, `Decimal`, `fx_transaction_links`, RBAC + `AuditLog`, Migration جديدة) | اجتياز `P13-02` | **`DEC-13-01`**, **`DEC-13-05`** (بوابة قبول 3) |
| **`P13-04`** | **Notifications Foundation** (`IN_APP ONLY`, `NotificationChannelProtocol`, أنواع/أولويات/read-unread, Migration جديدة) | اجتياز `P13-03` | **`DEC-13-02`**, **`DEC-13-05`** (بوابة قبول 4) |
| **`P13-05`** | **Integration & Final Acceptance** (Backend Full Suite, Phase 09/12 Regression, Vitest, `ng build`, Failure/Rollback tests, تقرير إغلاق) | اجتياز `P13-04` | بوابة الإغلاق النهائية |

### ترتيب التنفيذ المعتمد (Sequential — `DEC-13-05`)
**`P13-00`** ← *(تصريح مستقل)* **`P13-01`** ← *(Gate 1)* **`P13-02`** ← *(Gate 2)* **`P13-03`** ← *(Gate 3)* **`P13-04`** ← *(Gate 4)* **`P13-05`**.
