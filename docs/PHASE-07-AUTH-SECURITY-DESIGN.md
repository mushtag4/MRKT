# MRKT — Phase 07: Authentication & Authorization Design

- **Commit Baseline:** `3fc7338` (`fix: secure dry-run budget concurrency and financial integrity`)
- **Date:** `2026-12-17`
- **Status:** `ANALYSIS AND DESIGN ONLY — NO IMPLEMENTATION`

---

## 1. الوضع الحالي المثبت (Verified Current State)

بناءً على الفحص الفعلي للمستودع `D:\MRKT`:

1. **Backend (`D:\MRKT\backend`):**
   - البنية: Modular Monolith بـ FastAPI + SQLAlchemy 2.0 + Alembic + PostgreSQL + Redis.
   - الحزم المثبتة في `requirements.txt`: `fastapi`, `uvicorn[standard]`, `pydantic-settings`, `sqlalchemy`, `alembic`, `psycopg[binary]`, `redis`, `pytest`, `httpx`. لا توجد حالياً أي مكتبة JWT أو Password Hashing (مثل `PyJWT` أو `pwdlib[argon2]`).
   - الوحدات `auth`, `users`, `accounts`, `ledger`, `execution`, `notifications` تحتوي على `__init__.py` فقط دون أي نماذج أو خدمات.
   - موجه `api_v1_router` في `app/api/v1/router.py` يربط 5 موجهات:
     - `/api/v1/health` (`GET /health`)
     - `/api/v1/listings` (`GET /listings`, `GET /listings/{listing_id}`)
     - `/api/v1/pricing` (`GET /floors`, `GET /compare`, `GET /history`, `GET /history/{gift_identity_id}`)
     - `/api/v1/monitoring` (`GET /overview`, `GET /sources`, `GET /ingestion-runs`)
     - `/api/v1/opportunities` (`GET/POST /wallets`, `GET/POST /rules`, `PATCH /rules/{rule_id}`, `POST /evaluate`, `GET /`)
   - **جميع نقاط API الحالية (14 نقطة) مفتوحة بالكامل دون مصادقة أو تفويض.**
   - `app/core/config.py`: `cors_origins = ["http://localhost:4200", "http://127.0.0.1:4200"]` وتُفعّل في `main.py` فقط عند `app_env == "development"`.
   - `app/core/redis.py`: يوفر `get_redis_client()` و`check_redis_health()`.
   - الكيانات المالية/التشغيلية في Phase 06 (`SimulatedWallet`, `BuyRule`, `DryRunOpportunity`) لا تحتوي على `owner_user_id`.

2. **Frontend (`D:\MRKT\frontend`):**
   - Angular 21.1.0 + TypeScript + `provideHttpClient(withFetch())` في `app.config.ts`.
   - 8 مسارات Lazy-loaded في `app.routes.ts`: `/dashboard`, `/listings`, `/floors`, `/comparison`, `/history`, `/opportunities`, `/monitoring`, `/settings`.
   - لا توجد صفحة Login، ولا `HttpInterceptor` للمصادقة، ولا `Route Guards`.

3. **Infrastructure & Tests:**
   - `infra/docker-compose.yml` يشغّل `postgres` و`redis` فقط؛ مجلد `infra/nginx` فارغ.
   - الاختبارات الحالية: `62` اختبار Backend (`pytest`) على PostgreSQL المحلي داخل معاملات `rollback` + `4` اختبارات Frontend (`vitest`).

---

## 2. الثغرات الحالية (Current Security Gaps)

1. **غياب المصادقة (Unauthenticated Access):** أي عميل محلي يمكنه استدعاء جميع نقاط القراءة والكتابة (إنشاء محافظ وقواعد وتقييم فرص).
2. **غياب التفويض (Missing RBAC):** لا يوجد فصل بين قراءة السوق، إدارة المصادر، إدارة المحافظ والقواعد، وإدارة المستخدمين.
3. **غياب عزل البيانات (No Tenant/Owner Isolation):** `SimulatedWallet` و`BuyRule` و`DryRunOpportunity` مشتركة عالمياً بلا مالك.
4. **غياب سجل التدقيق الأمني (No Security Audit Log):** لا تُسجّل عمليات تسجيل الدخول أو تغيير الصلاحيات أو تعديل المحافظ والقواعد.
5. **غياب حماية Brute Force:** لا يوجد Rate Limiting على محاولات تسجيل الدخول.

---

## 3. Architecture المقترحة

- تفعيل وحدتي `app/modules/users` و`app/modules/auth` داخل الـ Modular Monolith دون كسر الوحدات القائمة:
  - **`users` module:** نماذج `User`, `Role`, `UserRole`, وإدارة المستخدمين والأدوار.
  - **`auth` module:** `AuthService` (Argon2id hashing عبر `pwdlib[argon2]`, JWT HS256 عبر `PyJWT`), `RefreshSession` (تدوير وإبطال Refresh Tokens مخزنة كـ SHA-256 hash), `AuthAuditLog`, و`LoginRateLimiter` عبر Redis.
  - **FastAPI Dependencies:** `get_current_user`, `get_current_active_user`, `require_roles(...)` / `require_permissions(...)`.
- **تخزين الرموز:**
  - `Access Token` قصير العمر (15 دقيقة) يُرسل عبر `Authorization: Bearer <token>` ويُحفظ في الذاكرة داخل Angular (لا يُخزن في `localStorage`).
  - `Refresh Token` (7 أيام) يُخزن في قاعدة البيانات بصيغة SHA-256 hash فقط (`token_hash`) مع `family_id` لاكتشاف إعادة الاستخدام (`Reuse Detection`)، ويُنقل عبر `HttpOnly; SameSite=Lax; Path=/api/v1/auth` Cookie (أو body صريح في الاختبارات البرمجية مع دعم Cookie في المتصفح).

---

## 4. Database Design

الجداول الجديدة (Alembic Migration جديدة):

1. **`users`**:
   - `id` (PK), `email` (unique, indexed, lowercase), `username` (unique), `password_hash` (Argon2id, nullable=False), `is_active` (bool, default True), `is_superuser` (bool, default False), `failed_login_attempts` (int, default 0), `locked_until` (timestamptz, nullable), `created_at`, `updated_at`.
2. **`roles`**:
   - `id` (PK), `code` (unique: `ADMIN`, `OPERATOR`, `ANALYST`, `VIEWER`), `name`, `description`.
3. **`user_roles`**:
   - `user_id` (FK -> `users.id`), `role_id` (FK -> `roles.id`), `assigned_at`, PK مركب `(user_id, role_id)`.
4. **`refresh_tokens`**:
   - `id` (PK), `user_id` (FK -> `users.id`, indexed), `token_hash` (String(64), unique), `family_id` (UUID/String(36), indexed), `expires_at` (timestamptz), `revoked_at` (timestamptz, nullable), `replaced_by_id` (FK -> `refresh_tokens.id`, nullable), `created_ip`, `user_agent`, `created_at`.
5. **`security_audit_logs`** (Append-Only):
   - `id` (PK), `actor_user_id` (FK -> `users.id`, nullable), `action` (String(64), indexed), `target_type` (String(64), nullable), `target_id` (String(64), nullable), `status` (`SUCCESS` / `FAILURE`), `ip_address` (nullable), `details_json` (Text — خالٍ تماماً من كلمات المرور أو الرموز), `created_at`.

**تحديث الجداول القائمة لعزل البيانات:**
- إضافة `owner_user_id` (FK -> `users.id`, `ON DELETE RESTRICT`, indexed) إلى:
  - `simulated_wallets`
  - `buy_rules`
  - `dry_run_opportunities`
- **ملاحظة الترحيل:** لتفادي كسر السجلات الموجودة (إن وجدت)، يُضاف العمود في البداية أو يُنشأ حساب Admin أولي (Bootstrap Admin) تُربط به السجلات اليتيمة قبل فرض `NOT NULL`.

---

## 5. RBAC Matrix

| الصلاحية / العملية | `VIEWER` | `ANALYST` | `OPERATOR` | `ADMIN` |
|---|---|---|---|---|
| `GET /health` | عام | عام | عام | عام |
| قراءة بيانات السوق (`listings`, `floors`, `compare`, `history`) | نعم | نعم | نعم | نعم |
| قراءة المراقبة (`monitoring/overview`, `sources`, `ingestion-runs`) | نعم (محدود) | نعم | نعم | نعم |
| إدارة مصادر السوق (`ENABLE/DISABLE/TTL` مستقبلاً) | لا | لا | نعم | نعم |
| إنشاء وإدارة محافظه الافتراضية (`wallets`) | لا | لا | نعم (ملكيته) | نعم (الكل) |
| إنشاء وتعديل قواعده (`rules`) | لا | لا | نعم (ملكيته) | نعم (الكل) |
| تقييم الفرص (`POST /opportunities/evaluate`) وقراءة فرصه | لا | قراءة ملكيته فقط | نعم (ملكيته) | نعم (الكل) |
| الاطلاع على سجل التدقيق (`audit-logs`) | لا | لا | لا | نعم |
| إدارة المستخدمين والأدوار (`users`, `roles`) | لا | لا | لا | نعم |

- **حماية حساب الإدارة الأخير:** يمنع النظام برمجياً تعطيل أو حذف أو سحب دور `ADMIN` من آخر مستخدم نشط يملك دور `ADMIN` (`HTTP 409 / 422`).

---

## 6. Data Isolation Strategy

إضافة `owner_user_id` وحدها لا تكفي؛ سيُفرض العزل في الطبقات الثلاث:

1. **API Layer:** يمرر `current_user` المستخرج من JWT (وليس من request body أو query param) إلى الخدمات.
2. **Service / Repository Layer:**
   - عند `create_wallet` و`create_rule`: يُفرض `owner_user_id = current_user.id` من الخادم.
   - عند `list_wallets`, `list_rules`, `list_opportunities`, `update_rule`, `evaluate_opportunity`:
     - إذا لم يكن المستخدم `ADMIN`، يضيف الاستعلام شرطاً إلزامياً `owner_user_id == current_user.id`.
     - عند محاولة تعديل `rule` أو استخدام `wallet` مملوكة لمستخدم آخر -> يُرفض الطلب بـ `HTTP 403` (أو `404` مع تسجيل محاولة وصول غير مصرح به في `security_audit_logs`).
   - يُمنع ربط `BuyRule` لمستخدم بمحفظة مملوكة لمستخدم آخر!
3. **Database Layer:** `ForeignKey("users.id", ondelete="RESTRICT")` وفهارس على `owner_user_id` لضمان السلامة المرجعية والأداء.

---

## 7. API Endpoints

- `POST /api/v1/auth/login` — تحقق من البريد/الاسم وكلمة المرور + Rate Limit + إصدار Access Token وRefresh Cookie.
- `POST /api/v1/auth/refresh` — تدوير Refresh Token (Rotation) + إبطال القديم + كشف Reuse وإبطال العائلة كاملة.
- `POST /api/v1/auth/logout` — إبطال Refresh Token الحالي + تسجيل Audit Log.
- `GET /api/v1/auth/me` — بيانات المستخدم الحالي وأدواره وصلاحياته.
- `GET /api/v1/users`، `POST /api/v1/users`، `PATCH /api/v1/users/{user_id}`، `PUT /api/v1/users/{user_id}/roles` — محصورة بـ `ADMIN`.
- `GET /api/v1/audit-logs` — محصور بـ `ADMIN` (مقروء فقط).
- جميع نقاط `listings`, `pricing`, `monitoring`, `opportunities` تصبح محمية بـ `Depends(get_current_active_user)` + `Depends(require_roles(...))`.
- تبقى `GET /api/v1/health` عامةً (مع إبقاء الاستجابة خالية من الأسرار).

---

## 8. Angular Integration Design

1. **`AuthService` (`core/services/auth.service.ts`):**
   - يحتفظ بـ `accessToken` في الذاكرة (`signal<string | null>`) فقط، وبـ `currentUser` (`signal<AuthUser | null>`).
   - دوال: `login()`, `refresh()`, `logout()`, `loadMe()`, `hasRole(roles[])`.
2. **`authInterceptor` (`core/interceptors/auth.interceptor.ts`):**
   - يضيف `Authorization: Bearer <accessToken>` و`withCredentials: true` (لـ Refresh Cookie) لطلبات `apiBaseUrl`.
   - عند `401 Unauthorized`: يحاول `refresh()` مرة واحدة (مع قفل لمنع تكرار الطلبات المتزامنة)، وإذا فشل يفرّغ الجلسة ويوجه إلى `/login`.
3. **Route Guards:**
   - `authGuard`: يحمي المسارات من غير المصادقين ويوجه لـ `/login`.
   - `roleGuard`: يتحقق من الأدوار المطلوبة للمسارات الحساسة (مثل `/opportunities` و`/monitoring` وصفحة إدارة المستخدمين `/admin/users` مستقبلاً).
4. **UI & Login Page:**
   - صفحة `/login` بتصميم Dark Premium RTL.
   - إظهار اسم المستخدم والدور في Topbar وزر تسجيل الخروج، وإخفاء الروابط غير المصرّح بها بصرياً (بينما الحماية الفعلية مفروضة في Backend).

---

## 9. Audit Logging Design

تسجل `AuditService` الأحداث التالية في `security_audit_logs` (Append-Only):
- `AUTH_LOGIN_SUCCESS`, `AUTH_LOGIN_FAILURE`, `AUTH_LOGIN_LOCKED`
- `AUTH_LOGOUT`, `AUTH_REFRESH_ROTATED`, `AUTH_REFRESH_REUSE_DETECTED`
- `USER_CREATED`, `USER_UPDATED`, `USER_DISABLED`, `USER_ROLE_CHANGED`
- `WALLET_CREATED`, `RULE_CREATED`, `RULE_UPDATED`, `OPPORTUNITY_EVALUATED`
- `ACCESS_DENIED_CROSS_OWNER`
- **قاعدة صارمة:** يُمنع منعاً باتاً تسجيل `password`, `password_hash`, `access_token`, `refresh_token`, أو `Cookie` داخل `details_json`.

---

## 10. Security Threats and Mitigations

| التهديد | المعالجة |
|---|---|
| Brute Force على `/auth/login` | Redis sliding-window rate limiter (مثلاً 5 محاولات / 5 دقائق لكل IP + Email) + قفل مؤقت `locked_until`. |
| سرقة Refresh Token أو إعادة استخدامه | تخزين SHA-256 hash فقط، تدوير فوري مع كل استخدام، وإبطال كامل `family_id` عند اكتشاف Reuse. |
| تخزين Token في `localStorage` (XSS) | `Access Token` في الذاكرة فقط؛ `Refresh Token` في `HttpOnly; SameSite=Lax` Cookie. |
| كسر كلمة المرور | استخدام `Argon2id` (`pwdlib[argon2]`) بدلاً من MD5/SHA/plain. |
| تصعيد الصلاحيات أو IDOR | فرض `require_roles` + `owner_user_id == current_user.id` في Backend Services/Repositories. |
| حذف آخر Admin | فحص عددي في معاملة DB يمنع تعطيل أو تجريد آخر `ADMIN` نشط. |
| تعريض CORS | تقييد `allow_origins` بالروابط المحلية المصرّح بها وعدم استخدام `*` مع `allow_credentials=True`. |

---

## 11. Migration Plan

1. إضافة `PyJWT` و`pwdlib[argon2]` إلى `backend/requirements.txt` وتثبيتهما في `.venv`.
2. إنشاء موديلات `users/models.py` و`auth/models.py` وتسجيلها في `alembic/env.py`.
3. إنشاء Migration 1: إنشاء جداول `users`, `roles`, `user_roles`, `refresh_tokens`, `security_audit_logs` + زرع الأدوار الأساسية (`ADMIN`, `OPERATOR`, `ANALYST`, `VIEWER`).
4. إنشاء Migration 2: إضافة `owner_user_id` إلى `simulated_wallets`, `buy_rules`, `dry_run_opportunities` (nullable أولاً ثم ربطها بمستخدم Admin أولي إن وجدت صفوف، أو فرض `NOT NULL` بعد التأكد).
5. إعداد `JWT_SECRET_KEY` عبر متغير بيئي إلزامي في `.env` (دون إيداعه في Git).

---

## 12. Test Plan

1. **Unauthenticated (`401`):** جميع نقاط `/listings`, `/pricing/*`, `/monitoring/*`, `/opportunities/*`, `/users/*`, `/audit-logs` ترفض الطلب بدون Bearer Token.
2. **Insufficient Role (`403`):** `VIEWER` يحصل على `403` عند محاولة إنشاء/تعديل محفظة أو قاعدة أو تقييم فرصة أو إدارة مستخدمين.
3. **Cross-Owner Data Isolation:** المستخدم A لا يرى ولا يستطيع تعديل أو تقييم محافظ/قواعد/فرص المستخدم B (`403/404` + تسجيل في Audit Log).
4. **Access Token Expiry:** رمز منتهي الصلاحية يُرفض بـ `401`.
5. **Refresh Token Rotation:** استخدام Refresh Token يصدر زوجاً جديداً ويبطل القديم.
6. **Refresh Reuse Detection:** إعادة استخدام Refresh Token مُبطل يبطل كامل العائلة (`family_id`) ويرفض الطلب.
7. **Disabled User:** تعطيل `is_active=False` يمنع Login ويبطل الوصول بالرموز الحالية.
8. **Last Admin Protection:** منع تعطيل أو سحب دور `ADMIN` من آخر مدير نشط.
9. **Brute Force Rate Limiting:** تجاوز حد المحاولات الفاشلة يعيد `429 Too Many Requests` ويسجل في Audit Log.
10. **RBAC Matrix Sweep:** اختبار شامل لجميع نقاط API مقابل الأدوار الأربعة.

---

## 13. التنفيذ المرحلي المقترح (Phased Implementation)

- **Step 2:** تثبيت الحزم، إنشاء نماذج `users` و`auth` وMigrations، وحساب Bootstrap Admin عبر CLI آمن.
- **Step 3:** تنفيذ `AuthService`, `UserService`, `AuditService`, Rate Limiter، ونقاط `/auth/*` و`/users/*` و`/audit-logs`.
- **Step 4:** حماية نقاط Phase 03.3 – Phase 06 وفرض عزل `owner_user_id` في `RuleEngineService` وتحديث الاختبارات.
- **Step 5:** تنفيذ `LoginComponent`, `AuthService`, `authInterceptor`, `authGuard`, `roleGuard` في Angular + الاختبارات والبناء الإنتاجي.

---

## 14. Acceptance Criteria

1. نجاح `alembic upgrade head` دون المساس بالبيانات.
2. حماية 100% من نقاط API (عدا `/health` و`/auth/login` و`/auth/refresh`).
3. نجاح جميع اختبارات الأمان العشرة في بند 12، بالإضافة إلى نجاح جميع اختبارات المراحل السابقة (62+ Backend و4+ Frontend).
4. عدم وجود أي كلمة مرور أو Token أو Secret في الكود المصدري أو `security_audit_logs`.
5. نجاح `ng build --configuration production` و`git diff --check`.
