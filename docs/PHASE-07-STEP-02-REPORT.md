# MRKT — Phase 07 Step 2 Report: Authentication Foundation & Database Implementation

- **Date:** `2026-12-17`
- **Status:** `COMPLETED (STEP 2 ONLY)`

---

## 1. ما تم إنجازه

1. **تثبيت مكتبات التشفير والمصادقة:**
   - إضافة `PyJWT>=2.10.0,<3.0.0` و`pwdlib[argon2]>=0.2.1,<1.0.0` إلى [requirements.txt](file:///D:/MRKT/backend/requirements.txt) وتثبيتهما في `.venv` (`PyJWT 2.15.1` و`pwdlib 0.4.2` + `argon2-cffi 25.1.0`).
2. **إعدادات الأمان والتكوين:**
   - تحديث [config.py](file:///D:/MRKT/backend/app/core/config.py) بإعدادات `jwt_secret_key` (بدون قيمة افتراضية)، `jwt_algorithm="HS256"`، `access_token_expire_minutes=15`، `refresh_token_expire_days=7`، `auth_cookie_name`، `csrf_cookie_name`.
   - تحديث [.env.example](file:///D:/MRKT/.env.example) بمتغير `JWT_SECRET_KEY=` فارغاً دون أي سر حقيقي.
   - إنشاء [security.py](file:///D:/MRKT/backend/app/modules/auth/security.py) لـ Argon2id password hashing، وSHA-256 refresh token hashing، وHS256 JWT issuance/validation مع فشل مغلق عند غياب `JWT_SECRET_KEY` أو قصره عن 32 حرفاً.
3. **نماذج قاعدة البيانات وعزل الملكية:**
   - [users/models.py](file:///D:/MRKT/backend/app/modules/users/models.py): `User`, `Role`, `UserRole`.
   - [auth/models.py](file:///D:/MRKT/backend/app/modules/auth/models.py): `RefreshToken`, `SecurityAuditLog`.
   - [wallets/models.py](file:///D:/MRKT/backend/app/modules/wallets/models.py) و[rules/models.py](file:///D:/MRKT/backend/app/modules/rules/models.py): إضافة `owner_user_id` (`NOT NULL`, `ForeignKey("users.id", ondelete="RESTRICT")`, indexed) إلى `simulated_wallets`, `buy_rules`, `dry_run_opportunities`.
   - تحديث [engine.py](file:///D:/MRKT/backend/app/modules/rules/engine.py) لربط السجلات المنشأة بـ `owner_user_id`.
4. **Alembic Migration جديدة:**
   - [4e462d60c8f8_add_auth_users_roles_audit_logs_and_.py](file:///D:/MRKT/backend/alembic/versions/4e462d60c8f8_add_auth_users_roles_audit_logs_and_.py) (دون تعديل أي migration سابقة) وتطبيقها على قاعدة البيانات المحلية (`alembic upgrade head`)، مع زرع الأدوار الأساسية: `ADMIN`, `OPERATOR`, `ANALYST`, `VIEWER`.
5. **Bootstrap Admin CLI:**
   - [bootstrap.py](file:///D:/MRKT/backend/app/modules/users/bootstrap.py) و[bootstrap_admin.py](file:///D:/MRKT/backend/scripts/bootstrap_admin.py): إنشاء أول حساب `ADMIN` تفاعلياً عبر `getpass` دون كلمة مرور افتراضية أو طباعتها في Logs، مع ربط أي سجلات يتيمة بالحساب.

---

## 2. نتائج الاختبارات الفعلية

- **Backend Pytest (`pytest -v` مع [test_phase_07_step2_auth_db.py](file:///D:/MRKT/backend/tests/test_phase_07_step2_auth_db.py)):**
  - **66 passed, 0 failed** (1 warning) في `26.27s`.
  - شملت:
    - اختبار Argon2id hashing ورفض غياب `JWT_SECRET_KEY`.
    - اختبار `Unique` على `email` و`username` وربط الأدوار الأربعة.
    - اختبار `create_bootstrap_admin` ومنع التكرار وربط السجلات اليتيمة وخلو Audit Log من كلمات المرور.
    - اختبار `alembic upgrade head` و`downgrade -1` وإعادة `upgrade head` في قاعدة اختبار معزولة (`mrkt_phase07_mig_test`).
- **`git diff --check`:** نجح (`Exit code 0`).

---

## 3. القيود والخطوة التالية

- لم تُفعّل حماية نقاط API أو CSRF أو `LoginComponent` في Angular بعد (مخصصة للخطوات 3–5 من Phase 07).
- لتشغيل Auth Endpoints في Step 3 محلياً، يلزم توليد `JWT_SECRET_KEY` عشوائي (>= 32 حرفاً) داخل `.env` المحلي وتشغيل `python scripts/bootstrap_admin.py`.
