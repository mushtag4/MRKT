# MRKT — Phase 13 Proposal
## Operational Control Plane, Notifications & Inventory Foundation

**تاريخ الإعداد:** `2026-12-19`  
**الحالة:** **`PHASE 13 = APPROVED / READY FOR IMPLEMENTATION`** *(رهنًا ببوابات الأمان وتصريح التنفيذ المستقل — المرجع التنفيذي النهائي: [PHASE-13-FINAL-EXECUTION-PLAN.md](file:///d:/MRKT/docs/PHASE-13-FINAL-EXECUTION-PLAN.md))*  
**خط الأساس المعتمد:** `PHASE 12 = COMPLETED & ACCEPTED` | Git: `master` @ `6e3c26d` (تغييرات Phases 08–12 غير committed بعد) | Alembic head: **`b4d2e8f1c903 (head)`** | Backend Final Acceptance: **`163 passed, 0 failed, 0 skipped`**

---

## 1. الهدف (Phase Objective)
بناء **طبقة التحكم التشغيلي والواجهات الإدارية + أساس الإشعارات والمخزون** للاستفادة الفورية من مخرجات Phase 09 وPhase 12 المكتملة، **دون الاعتماد على أي تكامل خارجي محجوب** (`MRKT API` / `Telegram MTProto` / `Portals API` / `OFFICIAL_RATE live provider`) ودون تنفيذ أي شراء حقيقي أو تحويل TON.

---

## 2. سبب اختيار هذا النطاق لـ Phase 13
1. **الموانع الخارجية قائمة:** `MRKT API` (`DEC-10-01`) = `BLOCKED – EXTERNAL ACCESS REQUIRED`، و`Telegram MTProto` (`DEC-10-03`) و`Portals API` (`DEC-10-04`) ينتظران بيانات اعتماد، و`OFFICIAL_RATE` النهائي (`DEC-10-07`) غير معتمد.
2. **قيمة فورية من Backend جاهز:** واجهة `/api/v1/fx/*` (Phase 12) و`GET/PUT /api/v1/opportunities/kill-switch` (Phase 09) مكتملتان ومختبرتان في Backend لكن ليس لهما واجهة Angular بعد.
3. **إغلاق وحدتين أساسيتين فارغتين محليًا:** `modules/notifications/` (`FR-24`, `FR-27`) و`modules/ledger/` (`FR-25`, `FR-26` — المخزون والبيع اليدوي) يمكن بناؤهما واختبارهما محليًا 100% دون مفاتيح خارجية.
4. **تأجيل Execution Coordinator والمحافظ المالية:** ربط `FR-20`–`FR-23` بالواقع المالي قبل توفر `MRKT API` سيؤدي لمنطق غير قابل للتحقق الحي.

---

## 3. النطاق (In Scope)
1. **FX Management & Manual Audited Entry UI (Angular):**
   - استعراض الأسعار النشطة منفصلةً حسب `rate_type` و`region` (`SANA_A`/`ADEN`) و`currency_variant` (اختياري).
   - نموذج إدخال `MARKET_RATE` يدوي (`POST /api/v1/fx/market-rates`) لـ `ADMIN`/`OPERATOR`.
   - اعتماد/رفض لقطات `PENDING` (`ADMIN` — متوافق مع `DEC-12-01 = NO`).
   - عرض السجل التاريخي (`GET /api/v1/fx/snapshots`) وصحة مزودي FX (`GET /api/v1/fx/providers/health`).
2. **Global Kill Switch UI (`FR-29`):**
   - لوحة تحكم `ADMIN` مرتبطة بـ `GET/PUT /api/v1/opportunities/kill-switch` مع نافذة تأكيد وحقل سبب إلزامي وإظهار الحالة فورًا في الشريط العلوي.
3. **Notifications & Value Alerts Foundation (`FR-24`, `FR-27`):**
   - بناء `backend/app/modules/notifications/` (نموذج `Notification`, خدمة إنشاء/قراءة/تأكيد، قواعد تنبيه ارتفاع القيمة، API `/api/v1/notifications/*`).
   - قناة داخلية (`IN_APP`) فقط في Phase 13 مع تصميم `NotificationChannelProtocol` جاهز لإضافة Telegram Bot لاحقًا دون تغيير المنطق.
4. **Inventory & Manual Resale Foundation (`FR-25`, `FR-26`):**
   - بناء `backend/app/modules/ledger/` (نموذج `InventoryItem`, دورة `HELD` → `LISTED_MANUAL` → `SOLD_MANUAL` / `ARCHIVED`، حساب الربح/الخسارة المحققة بـ `Decimal` وربط `fx_transaction_links` عند الحاجة).
   - API `/api/v1/inventory/*` محمي بـ RBAC و`AuditLog`.
5. **Operational Hygiene (اختياري غير مانع):**
   - تقليص CSS في `wallets.component.ts` (< `4.00 kB`) وتحديث تنبيه `auth/refresh` عند عدم وجود Cookie.

---

## 4. خارج النطاق (Out of Scope)
- أي تكامل حي مع `MRKT API` (`BLOCKED – EXTERNAL ACCESS REQUIRED`)، أو استخدام APIs غير رسمية.
- `Telegram MTProto` (`FR-07`)، حسابات Telegram الخمس وQR Login (`FR-17`, `FR-18`).
- `Portals Partners API` (`FR-08`).
- اعتماد مزوّد `OFFICIAL_RATE` حي (`DEC-10-07`).
- `Execution Coordinator`, الشراء الحقيقي، التسوية (`FR-20`–`FR-23`)، وتحويلات TON الفعلية أو الخزينة/المحافظ المالية الخمس (`DEC-10-05`).
- أي إرسال إشعارات خارجي حي (Telegram/Email).

---

## 5. الأثر المعماري وقواعد البيانات وAPI
- **Architecture:** يحافظ بالكامل على جميع القرارات المعتمدة (`DEC-10-01`, `DEC-10-03`–`DEC-10-06`, `DEC-11-01`–`DEC-11-03`, `DEC-12-01`–`DEC-12-03`). يعيد استخدام `AuditService`, `FxRateService`, `fx_transaction_links`, و`SystemControlState`.
- **Database Impact (تُنفّذ فقط بعد موافقة المالك):**
  - Migration جديدة واحدة بعد `b4d2e8f1c903`: جدولا `notifications` و`inventory_items` مع `Decimal` (`Numeric(18, 9)`), `CHECK` constraints, `ON DELETE RESTRICT`, وفهارس بحث.
- **API Impact:**
  - `/api/v1/notifications/*` (قائمة، غير مقروءة، تعليم كمقروء، قواعد تنبيه).
  - `/api/v1/inventory/*` (إضافة يدوية للمخزون، تعديل حالة البيع اليدوي، إغلاق، سجل P/L).
  - إعادة استخدام `/api/v1/fx/*` و`/api/v1/opportunities/kill-switch` دون تغيير عقودهما.

---

## 6. متطلبات الأمان والاختبار
- Bearer JWT + RBAC (`ADMIN`, `OPERATOR`, `ANALYST`, `VIEWER`).
- `ConfigDict(extra="forbid")` على جميع طلبات الكتابة.
- `AuditService.log_event` لكل تعديل حالة مخزون/بيع يدوي/إعداد تنبيه/Kill Switch.
- عزل تام بين `is_test_mock` والبيانات الحقيقية.
- صفر أسرار إنتاجية أو مفاتيح خاصة أو معاملات TON.
- **Test Strategy:** Unit + PostgreSQL Integration + Migration round-trip (`upgrade`→`downgrade b4d2e8f1c903`→`upgrade`) + API/RBAC/Audit + Angular Vitest + `ng build` + Regression لـ Phase 09 وPhase 12.

---

## 7. تقسيم المراحل المستقبلية المقترح
- **Phase 13 (Proposed):** Operational Control Plane (`FX UI`, `Kill Switch UI`, `Notifications IN_APP`, `Inventory & Manual Resale`).
- **Phase 14 (Future — External Access Gate):** Telegram Accounts (5 accounts + QR Login `FR-17`/`FR-18`, encrypted sessions `NFR-01`) + تفعيل `MRKT API` / `Telegram MTProto` / `Portals Read-Only` / `OFFICIAL_RATE` live provider فور توفر الصلاحيات.
- **Phase 15 (Future — Financial Execution):** `Treasury + 5 Independent Purchase Wallets` (`DEC-10-05`), `Execution Coordinator`, `PurchaseAttempt`, `Reconciliation` (`FR-20`–`FR-23`), واختبار Tonkeeper حي على Staging HTTPS (`P10.5`).
