# MRKT — Full System Audit Report

**تاريخ المراجعة:** `2026-12-18`  
**المسار:** `D:\MRKT`  
**الفرع / Commit الأساسي:** `master` @ `6e3c26d` (`origin/master`)  
**إصدار Alembic الحالي:** `5bc4e4648437 (head)`  
**الحكم النهائي:** **`NOT READY — CRITICAL/HIGH ISSUES`** *(للشراء الحقيقي والإنتاج؛ أما لمنصة التحليل والمحاكاة وربط المحافظ القابل للقراءة فمستوى النضج مرتفع ومناسب لبيئة **`STAGING / CONTROLLED TESTING`** بعد إغلاق تكاملات الأسواق.)*

---

## 1. ملخص تنفيذي
يمتلك مشروع **MRKT** أساسًا هندسيًا وأمنيًا متينًا للغاية على مستوى:
- المصادقة والصلاحيات (`Argon2id`, `HS256 JWT`, Refresh Rotation + Reuse Detection, CSRF double-submit, `AuditService`).
- قاعدة بيانات PostgreSQL 16 + Redis 7 + ترحيلات Alembic المتزامنة عند `5bc4e4648437 (head)`.
- محرك استقبال بيانات السوق بعزل أخطاء لكل سجل (`SAVEPOINT`) وسياسات منع تسرب البيانات الوهمية (`MOCK_ONLY` / `include_mock`).
- محرك التسعير والمقارنة العابرة (`FloorPriceService`, `CrossMarketComparisonService`, `PriceHistoryService`) بحسابات `Decimal` دقيقة دون استخدام `float`.
- محرك القواعد والمحاكاة (`RuleEngineService` / Dry-run) مع أقفال صفية `FOR UPDATE` لعزل الميزانيات ومنع التكرار.
- تكامل **TON Connect / TON Proof** الكامل (Backend + Angular Frontend `/wallets`) مع عزل الجلسات (`sessionEpoch`, `listRequestEpoch`, `balanceRequestEpochs`, `unlinkRequestEpoch`) وقراءة الأرصدة باستخدام `BigInt`.

**في المقابل، لم يبدأ بعد التنفيذ الإنتاجي لكل من:**
- تكامل الأسواق الحقيقي (MRKT API الرسمي غير متاح/غير معتمد، Telegram MTProto غير منفذ حيًا، Portals Partner API غير مربوط).
- إدارة حسابات Telegram الخمسة (FR-17, FR-18).
- محرك التنفيذ المالي الفعلي و`Reconciliation` (FR-20 إلى FR-23).
- المخزون والتتبع اليدوي لإعادة البيع (FR-25, FR-26) ونظام الإشعارات (FR-24, FR-27) و`Kill Switch` الشامل (FR-29).

---

## 2. المعمارية الفعلية للنظام
- **Backend:** FastAPI (`Python 3.13`), SQLAlchemy 2.x, Alembic (`5bc4e4648437`), PostgreSQL 16 (`mrkt-postgres:5432`), Redis 7 (`mrkt-redis:6379`).
- **Frontend:** Angular 21 Standalone + Signals + Vitest 4 + `@tonconnect/ui@^6.2.1`, Dark Premium Arabic RTL.
- **API Routers (`/api/v1`):** `auth`, `users`, `audit-logs`, `health`, `listings`, `pricing`, `monitoring`, `opportunities`, `wallets/ton`.
- **Frontend Routes:** `/login`, `/dashboard`, `/listings`, `/floors`, `/comparison`, `/history`, `/opportunities`, `/monitoring`, `/wallets`, `/settings`.

---

## 3. ملخص الأخطاء والملاحظات المكتشفة
| المعرّف | الخطورة | الموقع | الوصف | الحالة |
|---|---|---|---|---|
| `BUG-01` | **MEDIUM** | `frontend/src/app/app.scss:120-133` | شريط `<header class="topbar">` بارتفاع ثابت `60px` يفيض عموديًا على شاشة الجوال `390×844` ويتداخل مع عنوان الصفحة. | **FIXED** (`min-height: 60px; flex-wrap: wrap;`) |
| `BUG-02` | **LOW** | `frontend/src/app/features/monitoring/monitoring.component.ts:109` | قائمة تصفية `Ingestion Runs` تستخدم القيمة `SUCCESS` بينما Backend يعيد `SUCCEEDED`. | **FIXED** (`SUCCEEDED`) |
| `SEC-01` | **LOW** | PostgreSQL dev DB (`users`) | بقاء حسابات اختبار متبقية (`rlapi_operator_*`, `rlapi_analyst_*`) في قاعدة بيانات التطوير من اختبارات سابقة. | **OPEN** (توصية بعزل قاعدة بيانات الاختبار) |
| `UX-01` | **LOW** | `auth.service.ts` / Bootstrap | استدعاء `POST /api/v1/auth/refresh` عند تحميل `/login` دون جلسة يعيد `403` في Console. | **OPEN** |
| `UX-02` | **LOW** | TON Connect SDK | ضوضاء Console من `analytics.ton.org` (`ERR_BLOCKED_BY_CLIENT`) وبعض جسور SSE الخارجية غير المتاحة محليًا. | **OPEN** |
| `UX-03` | **LOW** | `app.html:50`, `settings.component.ts` | نصوص مراحل قديمة (`Phase 07 — Authenticated`، `نطاق المرحلة الرابعة:`). | **OPEN** |
| `BLD-01` | **LOW** | `wallets.component.ts` | تحذير ميزانية CSS (`4.62 kB` vs `4.00 kB`, `+622 bytes`). | **OPEN** (غير مانع) |
| `INT-01` | **CRITICAL (للإنتاج)** | `adapters/mrkt.py`, `telegram_native.py`, `giftsniper.py` | جميع موصلات الأسواق بحالة `NEEDS_APPROVAL`/`MOCK_ONLY`؛ لا يوجد تكامل حي مع الأسواق. | **BLOCKED** (اعتماديات خارجية) |

---

## 4. نتائج الفحص الأمني
- **RBAC الحي على FastAPI:**
  - غير المسجّل: `401` على جميع المسارات المحمية (`/wallets/ton/`, `/wallets/ton/challenge`, `/users`, `/audit-logs`, `/opportunities`, `/listings`)، و`200` على `/health`.
  - دور `VIEWER`: `403` على `/wallets/ton/`, `/wallets/ton/challenge`, `/users`, `/audit-logs`, `/opportunities`.
  - دور `ADMIN`: `200` على المسارات المصرح بها، `422` على `/wallets/ton/0/balance` (`Path(..., ge=1)`), `404` على `/wallets/ton/99999/balance`.
- **فحص الأسرار والأنماط الخطرة:**
  - **Backend:** لا توجد استدعاءات `eval()`/`exec()` بايثون (الاستدعاءان الوحيدان هما Redis Lua `client.eval()`). لا يوجد `sendTransaction` أو `seed_phrase` أو `private_key` أو `mnemonic` أو `TODO`/`FIXME`.
  - **Frontend:** لا يوجد تخزين Tokens في `localStorage`/`sessionStorage` (يستخدم `localStorage` فقط لتفضيلات الواجهة). لا يوجد `innerHTML` أو `bypassSecurityTrust` أو `sendTransaction`.
- **الإعدادات الإنتاجية:** `/docs` و`/redoc` وCORS معطلة خارج `app_env == "development"`. `tonconnect_expected_domain` يرفض القيم الفارغة و`localhost` و`.local` في الإنتاج.

---

## 5. نتائج الاختبارات والبناء
- **Backend pytest:** `148 passed, 1 warning in 38.51s` (exit code `0`).
- **Alembic:** `5bc4e4648437 (head)`.
- **Infrastructure:** `mrkt-postgres` (`postgres:16-alpine`, healthy), `mrkt-redis` (`redis:7-alpine`, healthy).
- **Frontend Vitest + Build + TypeScript:** مُعاد تشغيلها بعد الإصلاحين (`BUG-01`, `BUG-02`) — **انظر نتيجة المهمة الأخيرة في التقرير التنفيذي.**
- **Browser E2E (Chrome):** جميع المسارات الـ 10 (`/`، `/login`، `/dashboard`، `/listings`، `/floors`، `/comparison`، `/history`، `/opportunities`، `/monitoring`، `/wallets`، `/settings`) تعمل مع تسجيل الدخول والخروج وحماية المسارات، عبر 4 مقاسات شاشة (`1440×900`, `1024×768`, `768×1024`, `390×844`).

---

## 6. جاهزية الإنتاج vs الجاهزية التجريبية
- **الاستخدام التجريبي الداخلي (تحليل + Dry-run + ربط محافظ قراءة فقط):** **جاهز للاختبار المضبوط** (مع ضرورة Staging HTTPS لاختبار Tonkeeper الحي).
- **الإنتاج والشراء المالي الحقيقي:** **غير جاهز** حتى إثبات تكاملات الأسواق الرسمية (MRKT, Telegram MTProto, Portals)، وإضافة وحدات الحسابات والمحافظ الخمس والتنفيذ والمخزون والإشعارات و`Kill Switch`.
