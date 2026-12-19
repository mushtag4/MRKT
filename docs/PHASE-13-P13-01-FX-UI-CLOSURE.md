# MRKT — Phase 13 / P13-01: FX Management UI Closure Report

**تاريخ الإغلاق والاعتماد:** `2026-12-19`  
**الحالة:** **`P13-01 = COMPLETED & ACCEPTED`** *(بناءً على تقرير Browser E2E المعزول على `mrkt_mig_test_p12` — لم تبدأ `P13-02`–`P13-05`)*  
**قاعدة البيانات:** `mrkt` عند **`b4d2e8f1c903 (head)`** (لم تُمس أثناء Browser E2E؛ صفر تعديلات أو Migrations جديدة)

---

## 1. الميزات المنفذة
- **لوحة أسعار الصرف (`Arabic RTL` — `/fx`):**
  - فصل بصري ودلالي صارم بين **`OFFICIAL_RATE`** (`Cache TTL: 900s`) و**`MARKET_RATE`** (`Cache TTL: 60s`) دون أي استبدال تلقائي.
  - عرض الزوج، المنطقة (`صنعاء` / `عدن`)، الفئة النقدية الاختيارية (`OLD_NOTES` / `NEW_NOTES` أو `غير محددة`)، القيمة، المزوّد، المرجع، وقت المصدر (`quoted_at`)، وقت الجلب (`fetched_at`)، بداية السريان (`effective_from`)، الانتهاء (`expires_at`)، والحالة.
- **إدخال سعر سوق يدوي مراقب (`Manual Audited Entry`):**
  - متاح لـ `ADMIN` و`OPERATOR` فقط (مخفي لـ `ANALYST` مع بقاء التحقق السلطوي في Backend).
  - تحقق محلي + رسائل عربية لأخطاء Backend (`rate_value > 0`، زوج مختلف، مرجع إلزامي، نافذة صلاحية صالحة، **`currency_variant = null` عند عدم الاختيار** دون أي استنتاج تلقائي، وإظهار `FX_VARIANT_RATE_MISSING` / `FX_REGION_RATE_MISSING`).
- **الاعتماد والرفض (`DEC-12-01`):**
  - متاح لـ `ADMIN` فقط على لقطات `PENDING` (يسمح للمستخدم المخوّل باعتماد السعر الذي أدخله بنفسه دون Dual-Control).
  - نافذة رفض مدمجة تتطلب سببًا إلزاميًا.
- **سجل اللقطات التاريخية (`Snapshots History`):**
  - فلاتر متوافقة مع Backend (`rate_type`, `region`, `currency_variant`, `status`) + ترتيب تفاعلي بالـ Signals (`effective_from`, `snapshot_id`, `rate_value`).
- **لوحة صحة مزودي FX (`Providers Health`):**
  - عرض الحالة الفعلية (`HEALTHY` / `DEGRADED` / `UNAVAILABLE` / `DISABLED`)، الطلبات/الأخطاء، وآخر رمز خطأ.
- **معالجة الأخطاء:**
  - معالجة صريحة لـ `401`, `403`, `404`, `409`, `422`, و`status=0` (تعذر الاتصال) دون ابتلاع الأخطاء أو إظهار نجاح وهمي.

## 2. الملفات المنشأة والمعدّلة
- **إنشاء:**
  - [fx.models.ts](file:///d:/MRKT/frontend/src/app/core/models/fx.models.ts)
  - [fx.component.ts](file:///d:/MRKT/frontend/src/app/features/fx/fx.component.ts)
  - [fx.component.spec.ts](file:///d:/MRKT/frontend/src/app/fx.component.spec.ts)
  - [PHASE-13-P13-01-FX-UI-CLOSURE.md](file:///d:/MRKT/docs/PHASE-13-P13-01-FX-UI-CLOSURE.md)
- **تعديل (Frontend فقط — صفر تعديلات Backend/Migration):**
  - [mrkt-api.service.ts](file:///d:/MRKT/frontend/src/app/core/services/mrkt-api.service.ts) (إضافة 7 دوال FX مطابقة لعقود Phase 12)
  - [app.routes.ts](file:///d:/MRKT/frontend/src/app/app.routes.ts) (مسار `/fx` محمي بـ `authGuard` و`roleGuard(['ADMIN', 'OPERATOR', 'ANALYST'])`)
  - [app.ts](file:///d:/MRKT/frontend/src/app/app.ts) (عنصر القائمة `أسعار الصرف (FX)`)

## 3. مسارات Backend المستخدمة فعليًا
1. `POST /api/v1/fx/market-rates`
2. `POST /api/v1/fx/market-rates/{snapshot_id}/approve`
3. `POST /api/v1/fx/market-rates/{snapshot_id}/reject`
4. `GET /api/v1/fx/rates/active`
5. `GET /api/v1/fx/snapshots`
6. `GET /api/v1/fx/transactions/{tx_type}/{tx_ref}` (مربوطة في `MrktApiService`)
7. `GET /api/v1/fx/providers/health`

## 4. RBAC و`AuditLog`
- **RBAC:** `VIEWER` محظور على `/fx`؛ `ANALYST` قراءة فقط؛ `OPERATOR` قراءة + إدخال `MARKET_RATE`؛ `ADMIN` قراءة + إدخال + اعتماد + رفض. Backend يبقى المرجع السلطوي.
- **`AuditLog`:** جميع عمليات الإرسال والاعتماد والرفض تمر عبر مسارات Phase 12 التي تسجل تلقائيًا في `SecurityAuditLog`.

## 5. نتائج الاختبارات والبناء
| الفحص | النتيجة | التفاصيل |
|---|---|---|
| Full Frontend Vitest (`npm test -- --watch=false`) | **`PASS`** | **`6/6 test files passed — 63 passed (63)`** (منها `9/9` في `fx.component.spec.ts`) |
| TypeScript (`npx tsc --noEmit`) | **`PASS`** | **`exit 0`** |
| Production Build (`npm run build`) | **`PASS`** | **`exit 0`** (`fx-component`: `34.96 kB` lazy chunk، صفر تحذيرات budget لـ FX) |
| `git diff --check` | **`PASS`** | **`exit 0`** |
| Live Browser E2E على `/fx` (Chrome Desktop `1280×800` & Mobile `390×844` — `mrkt_mig_test_p12`) | **`PASS`** | تم التحقق بالأدوار الثلاثة (`OPERATOR`, `ANALYST`, `ADMIN`)، واكتشاف وإصلاح خطأ `401` في [auth.interceptor.ts](file:///d:/MRKT/frontend/src/app/core/interceptors/auth.interceptor.ts) وتحسين Mobile header/table في [fx.component.ts](file:///d:/MRKT/frontend/src/app/features/fx/fx.component.ts) |

## 6. إصلاح عُثر عليه أثناء الاختبار
1. استبدال `state` بـ `mode` في `<app-state-panel>` داخل `fx.component.ts`.
2. تحويل `sortBy` إلى `signal<SortField>` داخل `fx.component.ts` لتفعيل إعادة حساب `sortedSnapshots` تفاعليًا.

## 7. التأكيدات والقيود
- تحذير البناء الموروث الوحيد (`wallets.component.ts` CSS budget `4.62 kB > 4.00 kB`) من Phase 08 ولا يخص `P13-01`.
- **لا توجد أي تغييرات على Backend أو DB أو Migrations أو Dependencies.**
- **لم يُنفّذ `commit` أو `push`.**
- **`P13-02`, `P13-03`, `P13-04`, `P13-05`: `NOT STARTED`** — متوقف بانتظار مراجعتك وتصريحك المستقل لبدء `P13-02`.
