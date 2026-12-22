# MRKT V1 — Operational Telegram Accounts & Monitoring Service Separation Report

**التاريخ:** `2026-12-20`  
**الفرع:** `scope-alignment-cleanup`  

---

## 1. القرار المعماري المنفذ
- بقيت جلسة `@ki_g_19` (`TELEGRAM_SESSION_FILE`) حساب خدمة مراقبة السوق (`TelegramMonitoringManager`) حصرياً، دون إنشاء أي سجل لها في `telegram_accounts` أو مشاركة ملف جلستها.
- أُضيف تدفق تسجيل دخول مستقل عبر Telethon (`StringSession`) لإضافة حسابات الاقتناص التشغيلية وتشفير جلسة كل حساب بـ `PyNaCl SecretBox` قبل تخزينها في `telegram_accounts`.

---

## 2. الملفات والجداول وواجهات API المتغيرة
- **قاعدة البيانات والـ Migration (`f1a2b3c4d5e6`):**
  - [f1a2b3c4d5e6_add_telegram_account_identity_fields.py](file:///d:/MRKT/backend/alembic/versions/f1a2b3c4d5e6_add_telegram_account_identity_fields.py) و[accounts/models.py](file:///d:/MRKT/backend/app/modules/accounts/models.py): إضافة `telegram_user_id` (unique)، `masked_phone`، و`phone_hash` (unique) لمنع تكرار نفس حساب Telegram أو نفس رقم الهاتف دون تخزين الرقم الصريح.
- **Backend:**
  - [telethon_auth.py](file:///d:/MRKT/backend/app/modules/accounts/telethon_auth.py): تدفق Telethon المعزول (`StringSession`)، إخفاء الهاتف (`mask_phone_number`)، تجزئة الهاتف (`hash_phone_number`)، التعامل مع `SessionPasswordNeededError` (2FA) و`PhoneCodeInvalidError` و`FloodWaitError`، وفحص الجلسة المستقلة.
  - [accounts/service.py](file:///d:/MRKT/backend/app/modules/accounts/service.py): منع التكرار، وحذف الحسابات غير المرتبطة بسجلات شراء/ملكية (`delete_account`).
  - [api/v1/telegram_accounts.py](file:///d:/MRKT/backend/app/api/v1/telegram_accounts.py):
    - `POST /api/v1/telegram-accounts/auth/start`
    - `POST /api/v1/telegram-accounts/auth/verify`
    - `POST /api/v1/telegram-accounts/{account_id}/reconnect`
    - `POST /api/v1/telegram-accounts/{account_id}/disconnect`
    - `DELETE /api/v1/telegram-accounts/{account_id}`
    - مع تسجيل `SecurityAuditLog` لجميع العمليات الحساسة دون طباعة OTP أو Password أو API Hash أو Session String.
- **Frontend:**
  - [telegram-accounts.component.ts](file:///d:/MRKT/frontend/src/app/features/telegram-accounts/telegram-accounts.component.ts)، [mrkt-api.service.ts](file:///d:/MRKT/frontend/src/app/core/services/mrkt-api.service.ts)، [market.models.ts](file:///d:/MRKT/frontend/src/app/core/models/market.models.ts): واجهة إرسال رمز التحقق + OTP + 2FA، عرض الهاتف المقنع وحالة الاتصال والرصيد الفعلي (أو `غير متاح`)، وأزرار إعادة الاتصال والفصل والإزالة.

---

## 3. نتائج الاختبارات والبناء
- **Backend (`pytest` على `mrkt_mig_test_p12`):** `13 passed, 0 failed` (بما فيها [test_telegram_accounts_auth_and_isolation.py](file:///d:/MRKT/backend/tests/test_telegram_accounts_auth_and_isolation.py) التي تغطي: إضافة حساب، OTP خاطئ، 2FA، منع التكرار، إعادة الاتصال، فصل حساب دون التأثير على `@ki_g_19` أو الحسابات الأخرى، عدم ظهور `@ki_g_19` في الحسابات التشغيلية، وRBAC وعزل المستخدمين).
- **Frontend (`Vitest`):** `4 test files, 25 passed` (`TEST_EXIT=0`).
- **Frontend (`ng build`):** `BUILD_EXIT=0`.
- **قاعدة `mrkt` الرئيسية:** محدثة إلى `f1a2b3c4d5e6 (head)` وخادم Backend يعمل على `http://127.0.0.1:8000`.

---

## 4. المتطلبات الخارجية المتبقية
- لإضافة حساب تشغيلي حقيقي من `/telegram-accounts`، يُدخل المستخدم رقم هاتف الحساب التشغيلي الفعلي ورمز OTP (و2FA إن فُعلت) تفاعلياً.
- عرض الرصيد الفعلي تلقائياً من Telegram (Stars/TON) يعتمد على توفر استعلام الرصيد الموثوق والمسموح لكل حساب تشغيلي.
