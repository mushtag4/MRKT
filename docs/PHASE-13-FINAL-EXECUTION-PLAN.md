# MRKT — Phase 13 Final Execution Plan

**تاريخ الإعداد:** `2026-12-19`  
**الحالة:** **`PHASE 13 = APPROVED / READY FOR IMPLEMENTATION`** *(رهنًا ببوابات الأمان وتصريح التنفيذ المستقل — لم يبدأ تنفيذ أي مهمة بعد)*  
**خط الأساس:** `PHASE 12 = COMPLETED & ACCEPTED` | Git: `master` @ `6e3c26d` | Alembic head: **`b4d2e8f1c903 (head)`** | `mrkt` (dev DB): **`a91c2e4b7d01`** | `mrkt_mig_test_p12` (test DB): **`b4d2e8f1c903 (head)`**

---

## 1. القرارات الرسمية المعتمدة من مالك المشروع (Phase 13)
| المعرّف | القرار | التفاصيل الإلزامية |
|---|---|---|
| **`DEC-13-01`** | **Inventory Ownership = `SHARED SYSTEM INVENTORY`** | المخزون مملوك للنظام وليس لمستخدم فردي. الصلاحيات عبر RBAC فقط، وتُسجل هوية المستخدم المنفّذ في `AuditLog` لكل عملية. لا يُضاف `owner_user_id` للمخزون إلا بقرار Multi-Tenant مستقبلي صريح. |
| **`DEC-13-02`** | **Notification Channels = `IN_APP ONLY`** | قناة داخلية فقط في Phase 13. Telegram Bot والقنوات الخارجية مؤجلة. يُبنى عبر `NotificationChannelProtocol` للسماح بإضافة قنوات لاحقًا دون إعادة تصميم. |
| **`DEC-13-03`** | **Git Handling = `REVIEW ONLY`** | فحص `status`/`diff`/untracked/secret-scan وإصدار توصيات فقط. **ممنوع** `commit`/`push`/`reset`/`clean`/`stash`/`checkout` أو التخلص من أي تغييرات. |
| **`DEC-13-04`** | **Development Database = `BACKUP REQUIRED BEFORE UPGRADE`** | قاعدة التطوير المستهدفة: `mrkt` (`a91c2e4b7d01` → `b4d2e8f1c903`). إعداد خطة نسخ احتياطي واستعادة فقط **دون تنفيذها الآن** ودون تشغيل `alembic upgrade/downgrade`. تتطلب الترقية تصريحًا مستقلًا لاحقًا. |
| **`DEC-13-05`** | **Phase 13 Scope = `APPROVE ALL FOUR WORKSTREAMS`** | اعتماد المسارات الأربعة وتنفيذها **بالتتابع** مع بوابة قبول مستقلة لكل مسار: (1) FX Management UI، (2) Global Kill Switch UI، (3) Inventory & Manual Resale Foundation، (4) Notifications Foundation (`IN_APP` فقط). |

> **القرارات السابقة المحفوظة:** `DEC-10-01` (`MRKT API` = Primary Integration, `BLOCKED – EXTERNAL ACCESS REQUIRED`), `DEC-10-03` (`Telegram MTProto` Secondary), `DEC-10-04` (`Portals` Secondary Read-Only), `DEC-10-05` (`Treasury + 5 Purchase Wallets`), `DEC-10-06`–`DEC-10-07`, `DEC-11-01`–`DEC-11-03`, `DEC-12-01`–`DEC-12-03`.

---

## 2. التسلسل النهائي للتنفيذ والاعتماديات (`P13-00` → `P13-05`)

```mermaid
flowchart TD
    P1300["P13-00: Pre-Implementation Readiness (Git Review + DB Backup Plan)"] --> GATE0{"Explicit Owner Gate: Upgrade mrkt / Start P13-01"}
    GATE0 --> P1301["P13-01: FX Management UI"]
    P1301 --> G1{"Gate 1: FX UI Accepted"}
    G1 --> P1302["P13-02: Global Kill Switch UI"]
    P1302 --> G2{"Gate 2: Kill Switch UI Accepted"}
    G2 --> P1303["P13-03: Inventory & Manual Resale Foundation (Shared System Inventory)"]
    P1303 --> G3{"Gate 3: Inventory Accepted"}
    G3 --> P1304["P13-04: Notifications Foundation (IN_APP Only)"]
    P1304 --> G4{"Gate 4: Notifications Accepted"}
    G4 --> P1305["P13-05: Integration & Final Acceptance"]
```

### `P13-00` — Pre-Implementation Readiness (منجز توثيقيًا في هذه المهمة — دون تنفيذ DB/Git)
- **نتائج مراجعة Git (`DEC-13-03`):**
  - `HEAD`: `master` @ `6e3c26d86ce968c4e4eadcac6a191a3a2dc13c31`.
  - **12 ملفًا متتبعًا معدّلًا** (`617 insertions(+), 13 deletions(-)`): كلها تخص Phases 08/09/12 (`BUG-01`/`BUG-02`, Kill Switch/ROI, FX models/comparison/router/engine).
  - **ملفات غير متتبعة:** كلها مرتبطة مباشرةً بـ Phases 08–13 وتقارير `docs/audit/`.
  - **فحص الأسرار/الملفات العرضية:** **صفر** ملفات `.env`, `.pem`, `.key`, `.sqlite`, `.bak`, `.log` أو `secret`/`credential` في الملفات غير المتتبعة.
  - **تحذير غير مانع:** رسائل `LF will be replaced by CRLF` على 12 ملفًا معدّلًا (إعداد Windows Git الطبيعي).
  - **مخاطر Git المتبقية:** تراكم عمل Phases 08–12 غير committed في شجرة عمل واحدة. **توصية:** عدم تنفيذ `commit` إلا بتصريح صريح لاحق من المالك (ويُفضّل تقسيمها منطقيًا أو أخذ checkpoint commit قبل بدء `P13-01`).
- **خطة النسخ الاحتياطي والتحقق من الاستعادة لقاعدة `mrkt` (`DEC-13-04` — لم تُنفّذ بعد):**
  1. **المتطلبات المسبقة:** تأكد من تشغيل `mrkt-postgres` (`healthy`)، وجود مساحة قرص كافية خارج المستودع، عدم وجود جلسات كتابة نشطة أثناء اللقطة، وموافقة المالك الصريحة.
  2. **موقع النسخة الاحتياطية:** مجلد محلي آمن **خارج مستودع Git** (مثل `D:\MRKT_BACKUPS\`) بصلاحيات وصول مقيدة؛ يُمنع وضع ملفات dump داخل `D:\MRKT`.
  3. **أمر النسخ المقترح (للتنفيذ لاحقًا فقط بعد التصريح):**
     `docker exec mrkt-postgres pg_dump -U mrkt_user -d mrkt -Fc -f /tmp/mrkt_pre_b4d2e8f1c903.dump` ثم نسخه إلى الموقع الخارجي وحذف النسخة المؤقتة داخل الحاوية.
  4. **التحقق من السلامة (Integrity Verification):**
     حساب `SHA-256` للنسخة + `pg_restore --list` للتحقق من قابلية القراءة واكتمال الجداول (`alembic_version`, `users`, `buy_rules`, `system_control_state`, `linked_ton_wallets`).
  5. **اختبار الاستعادة (Restore Verification):**
     استعادة النسخة في **قاعدة مؤقتة منفصلة** (مثل `mrkt_restore_check`) والتأكد من تطابق `alembic_version = a91c2e4b7d01` وعدد الصفوف، دون المساس بـ `mrkt`.
  6. **الترقية والتحقق (بعد تصريح مستقل فقط):**
     `alembic upgrade b4d2e8f1c903` على `mrkt` ثم التحقق من `alembic current = b4d2e8f1c903` وسلامة `/api/v1/fx/*`.
  7. **إجراء التراجع (Rollback Procedure):**
     عند أي خلل، إيقاف التطبيق، إجراء `alembic downgrade a91c2e4b7d01` (أو الاستعادة الكاملة من نسخة `mrkt_pre_b4d2e8f1c903.dump` إن لزم)، وإعادة التحقق من التطبيق وقاعدة البيانات.

### `P13-01` — FX Management UI (المسار الأول — Frontend فقط)
- **المراجع:** عقود `/api/v1/fx/*` الجاهزة في Phase 12 (`b4d2e8f1c903`).
- **المخرجات:**
  - فصل واضح بين `OFFICIAL_RATE` و`MARKET_RATE` (يُمنع أي استبدال تلقائي).
  - معالجة `region` (`SANA_A` / `ADEN`) و`currency_variant` الاختياري (`DEC-12-02` — دون استنتاج تلقائي).
  - إدخال `MARKET_RATE` يدوي (`ADMIN`/`OPERATOR`) واعتماد/رفض `PENDING` (`ADMIN` فقط، متوافق مع `DEC-12-01`).
  - عرض السجل التاريخي (`snapshots`)، `Audit` metadata، وحداثة/انتهاء السعر (`expires_at` منفصل عن `Cache TTL 900s/60s` وفق `DEC-12-03`).
  - عرض صحة مزودي FX الفعلية (`GET /api/v1/fx/providers/health`).
  - التحقق ومعالجة أخطاء `401/403/404/409/422` (`FX_REGION_RATE_MISSING`, `FX_VARIANT_RATE_MISSING`, `FX_ACTIVE_CONFLICT`).
- **بوابة القبول 1:** اختبارات Vitest + `ng build` + اختبار API/UI على `mrkt` بعد ترقيته بتصريح مستقل أو بيئة اختبار معزولة.

### `P13-02` — Global Kill Switch UI (المسار الثاني — Frontend + Integration Tests)
- **المراجع:** `GET/PUT /api/v1/opportunities/kill-switch` (Phase 09).
- **المخرجات:**
  - عرض الحالة الحالية (`ON`/`OFF`) وسبب وآخر تحديث في لوحة الإدارة.
  - تفعيل/تعطيل مصرح به لـ `ADMIN` فقط مع نافذة تأكيد وحقل سبب إلزامي.
  - التحقق من تسجيل `SecurityAuditLog`.
  - إثبات رفض تقييمات `Dry-run` الجديدة بـ `REJECTED_KILL_SWITCH` أثناء التفعيل.
- **بوابة القبول 2:** اختبارات Vitest + API/Backend integration (`FR-29`) + التحقق البصري.

### `P13-03` — Inventory & Manual Resale Foundation (المسار الثالث — Backend + Migration + UI)
- **المراجع:** `DEC-13-01` (`SHARED SYSTEM INVENTORY`)، `FR-25`, `FR-26`.
- **المخرجات:**
  - عقود وORM وMigration جديدة لـ `inventory_items` (بدون `owner_user_id` — ملكية مشتركة للنظام).
  - حالات: `HELD` → `LISTED_MANUAL` → `SOLD_MANUAL` / `ARCHIVED`.
  - RBAC دقيق + تسجيل هوية المستخدم المنفّذ في `AuditLog` لكل عملية تغيير حالة.
  - حسابات مالية بدقة `Decimal` (`Numeric(18, 9)`) + ربط `fx_transaction_links` عند وجود تحويل عملة.
  - API `/api/v1/inventory/*` + واجهة Angular لإدارة المخزون وتتبع البيع اليدوي والربح/الخسارة المحققة.
  - **استثناءات صريحة:** صفر شراء آلي، صفر بيع آلي، صفر تحويل TON حقيقي.
- **بوابة القبول 3:** Migration round-trip في DB معزولة + اختبارات Backend/RBAC/Audit/Decimal + Vitest.

### `P13-04` — Notifications Foundation (`IN_APP` Only — المسار الرابع)
- **المراجع:** `DEC-13-02` (`IN_APP ONLY`)، `FR-24`, `FR-27`.
- **المخرجات:**
  - `NotificationChannelProtocol` قابل للتوسع مستقبلًا دون إعادة تصميم + تنفيذ `InAppNotificationChannel` فقط.
  - ORM وMigration لـ `notifications` (النوع، الأولوية، حالة `read`/`unread`, الطوابع الزمنية، المرجع).
  - ربط الأحداث المعتمدة (مثل تغيّر `Kill Switch`، اعتماد/رفض سعر `MARKET_RATE`، تنبيه ارتفاع قيمة `InventoryItem` أو فرصة `Dry-run`).
  - API `/api/v1/notifications/*` مع RBAC و`AuditLog` لإدارة القواعد/الإعدادات + واجهة Angular لعرض الإشعارات وتعليمها كمقروءة.
  - **استثناءات صريحة:** صفر Telegram Bot أو أي إرسال خارجي.
- **بوابة القبول 4:** Migration round-trip في DB معزولة + اختبارات Backend/RBAC + Vitest.

### `P13-05` — Integration & Final Acceptance
- اختبارات Backend الكاملة (بما فيها Regression لـ Phase 09 وPhase 12).
- اختبارات Frontend (`Vitest`, `tsc --noEmit`, `ng build`).
- اختبارات RBAC و`AuditLog` وIntegration عبر المسارات الأربعة.
- اختبارات الفشل و`rollback` (تعطل DB/Redis، فشل الربط، أخطاء `409/422`).
- تقرير إغلاق Phase 13 النهائي وتحديث مصفوفة الامتثال وحالة التنفيذ.

---

## 3. الموانع الخارجية المحفوظة (ليست مانعة لـ Phase 13)
- `MRKT API` (`DEC-10-01`): **`BLOCKED – EXTERNAL ACCESS REQUIRED`**.
- `Telegram MTProto` (`DEC-10-03`): **`BLOCKED`**.
- `Portals Partners API` (`DEC-10-04`): **`BLOCKED`**.
- `OFFICIAL_RATE` live provider (`DEC-10-07`): **`NOT APPROVED`**.
- `Tonkeeper Staging HTTPS` (`P10.5`): **`BLOCKED`**.

---

## 4. بوابات التصريح الصريح قبل التنفيذ
1. تصريح صريح بتنفيذ خطة النسخ الاحتياطي واختبار الاستعادة ثم ترقية `mrkt` من `a91c2e4b7d01` إلى `b4d2e8f1c903` (`DEC-13-04`).
2. تصريح مستقل ببدء تنفيذ **`P13-01` (FX Management UI)**.
3. بعد اجتياز كل بوابة قبول مستقلة، يُنتقل إلى المسار التالي (`P13-02` ← `P13-03` ← `P13-04` ← `P13-05`).
