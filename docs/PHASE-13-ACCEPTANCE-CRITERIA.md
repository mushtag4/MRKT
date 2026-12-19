# MRKT — Phase 13 Acceptance Criteria (Approved — Independent Workstream Gates)

> كل مسار (`P13-01`–`P13-04`) يخضع لبوابة قبول مستقلة قبل الانتقال إلى المسار التالي (`DEC-13-05`).

| المعرّف | المعيار | طريقة التحقق |
|---|---|---|
| `AC-13-01` | واجهة `FX Management` تتيح إدخال `MARKET_RATE` يدوي (`ADMIN`/`OPERATOR`) واعتماد/رفض `PENDING` (`ADMIN` فقط، متوافق مع `DEC-12-01`) دون استنتاج `currency_variant` (`DEC-12-02`) | Vitest + Playwright/Browser |
| `AC-13-02` | عرض الأسعار النشطة يعزل `OFFICIAL_RATE` عن `MARKET_RATE` و`SANA_A` عن `ADEN`، ويعرض حالة `FX Providers Health` الفعلية (لا يظهر `HEALTHY` دون نشاط) | Vitest + Browser |
| `AC-13-03` | زر `Global Kill Switch` محمي بـ `ADMIN` فقط، يتطلب سببًا وتأكيدًا، ويمنع تقييم فرص جديدة فور التفعيل (`REJECTED_KILL_SWITCH`) | pytest + Vitest + Browser |
| `AC-13-04` | نظام `Notifications` (`IN_APP`) ينشئ إشعارات ويعلّمها كمقروءة ويدعم تنبيهات ارتفاع القيمة (`FR-24`, `FR-27`) مع RBAC وعدم تسريب أسرار | pytest (Postgres) + API tests |
| `AC-13-05` | نظام `Inventory` (`FR-25`, `FR-26`) يدعم دورة `HELD` → `LISTED_MANUAL` → `SOLD_MANUAL`/`ARCHIVED` ويحسب الربح المحقق بدقة `Decimal` ويربط `fx_transaction_links` عند التحويل | pytest (Postgres) + API tests |
| `AC-13-06` | كل عملية كتابة (مخزون، بيع يدوي، تنبيه، Kill Switch) مسجلة في `SecurityAuditLog` | pytest |
| `AC-13-07` | Migration الجديدة بعد `b4d2e8f1c903` تجتاز `upgrade` → `downgrade b4d2e8f1c903` → `upgrade` في قاعدة معزولة دون `heads` متعددة | Alembic على DB معزولة |
| `AC-13-08` | نجاح جميع اختبارات Backend (بما فيها Phase 09 وPhase 12 دون Regression) و`Vitest` و`ng build` و`git diff --check` | pytest + npm test + ng build |
| `AC-13-09` | صفر تعديلات على أولوية `MRKT API`، صفر شراء حقيقي، صفر تحويل TON، صفر أسرار إنتاجية | مراجعة Diff وStatic scan |
