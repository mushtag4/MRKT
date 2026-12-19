# TELEGRAM INTEGRATION GUIDE — Read-Only MTProto POC

دليل التشغيل الآمن لتفعيل واختبار موصل **Telegram Native** (`payments.getResaleStarGifts`) باستخدام **Telethon 1.46.0 (Layer 233)** دون كشف أي أسرار أو التأثير على قاعدة التطوير `mrkt`.

---

## 1. المتطلبات المسبقة

1. `TELEGRAM_API_ID` و`TELEGRAM_API_HASH` من بوابة المطورين الرسمية: `https://my.telegram.org` (قسم API development tools).
2. **حساب Telegram اختباري مصرح باستخدامه** (تجنّب استخدام حساب شخصي رئيسي؛ استخدم حسابًا مخصصًا للتحقق).
3. Docker PostgreSQL (`mrkt-postgres`) يعمل محليًا (يُنصح بالاختبار أولًا على القاعدة المعزولة `mrkt_mig_test_p12`).
4. البيئة الافتراضية `D:\MRKT\backend\.venv` (مثبت فيها `telethon 1.46.0` و`PyNaCl 1.6.2`).

---

## 2. قواعد الأمان الإلزامية

- **ممنوع** وضع `TELEGRAM_API_ID` أو `TELEGRAM_API_HASH` أو ملف الجلسة أو كلمة مرور 2FA داخل الكود أو Git أو الرسائل.
- `.gitignore` يتجاهل بالفعل `.env` و`secrets/` و`*.session` و`*.session-journal` و`*.key`.
- الجلسة تُحفظ **مشفرة فقط** عبر `PyNaCl SecretBox` (`xsalsa20poly1305`)؛ احتفظ بملف الجلسة مثل `D:\MRKT_SECRETS\tg_poc.session.enc` خارج مجلد المستودع أو داخل `secrets/`.
- هذا التكامل **للقراءة فقط (`READ-ONLY`)** ولا يحتوي أي أوامر شراء أو تحويل أو إرسال هدايا.

---

## 3. خطوات الإعداد (محليًا على جهاز المالك)

### الخطوة 1: توليد مفتاح تشفير الجلسة
```powershell
Set-Location D:\MRKT\backend
.\.venv\Scripts\python.exe scripts\telegram_native_poc.py --generate-key
```

### الخطوة 2: تعبئة ملف `.env` المحلي
أضف القيم الحقيقية إلى `D:\MRKT\.env` (لا تُعدل `.env.example` بقيم حقيقية):

```dotenv
TELEGRAM_LIVE_ENABLED=true
TELEGRAM_API_ID=<رقم API ID الحقيقي>
TELEGRAM_API_HASH=<قيمة API Hash الحقيقية>
TELEGRAM_SESSION_FILE=D:\MRKT_SECRETS\tg_poc.session.enc
TELEGRAM_SESSION_ENCRYPTION_KEY=<المفتاح الناتج من --generate-key>
TELEGRAM_POLL_INTERVAL_SECONDS=15
TELEGRAM_REQUEST_TIMEOUT_SECONDS=20
TELEGRAM_MAX_RECONNECT_ATTEMPTS=3
TELEGRAM_RESALE_PAGE_LIMIT=20
```

### الخطوة 3: تسجيل الدخول التفاعلي وحفظ الجلسة المشفرة
نفّذ الأمر في الطرفية المحلية (يُطلب رقم الهاتف ورمز التحقق و2FA إن وجد، وتُحفظ الجلسة مشفرة فقط دون طباعتها):

```powershell
Set-Location D:\MRKT\backend
.\.venv\Scripts\python.exe scripts\telegram_native_poc.py --login
```

### الخطوة 4: التحقق من الجاهزية قبل الاتصال
```powershell
.\.venv\Scripts\python.exe scripts\telegram_native_poc.py --check
```
- النتيجة المتوقعة عند اكتمال البيانات: `"status": "READY_FOR_LIVE_PROBE"` وخروج برمز `0`.
- عند نقص أي متطلب: `"status": "BLOCKED"` وخروج برمز `2` مع قائمة العناصر الناقصة.

### الخطوة 5: تشغيل اختبار الجلب الحي + التخزين + الاستمرارية (على قاعدة معزولة أولًا)
```powershell
.\.venv\Scripts\python.exe scripts\telegram_native_poc.py `
  --fetch `
  --collection "Plush Pepe" `
  --limit 20 `
  --polls 3 `
  --interval 15 `
  --db-url "postgresql+psycopg://mrkt_user:change_me_local_dev@localhost:5432/mrkt_mig_test_p12"
```

*(يمكن تمرير معرف رقمي للمجموعة مباشرة عبر `--collection "<gift_id>"` أو اختيار العملة المفضلة عبر `--currency-preference TON` أو `STARS`.)*

---

## 4. ما يخرجه السكربت كدليل فعلي

- `catalog_gifts_count`: عدد الهدايا العائدة من `payments.getStarGifts`.
- لكل جولة Polling:
  - `started_at` / `finished_at` / `latency_ms`
  - `connection_state` / `disconnect_count`
  - `total_available_count` / `next_offset_present`
  - `records_received` / `records_accepted` / `records_rejected` / `records_created` / `records_updated` / `observations_recorded`
  - `skipped_non_unique_or_unpriced`
  - `live_listings_stored_total`
  - `sample_fields`: أول 5 سجلات حقيقية دون أي بيانات شخصية للمالك (`owner_id`/`owner_name`/`owner_address` محذوفة).

---

## 5. حدود Telegram والتعامل مع الأخطاء

> **قيد التشغيل الإنتاجي:** حتى إثبات دعم تعدد العمليات بالكامل، يجب تشغيل خادم FastAPI بعامل واحد فقط (`uvicorn app.main:app --workers 1`).

| الخطأ / الحالة | سلوك النظام | الإجراء الموصى به |
|---|---|---|
| `FloodWaitError` | يتحول إلى `RATE_LIMITED` ويُرجع `retry_after_seconds` دون تكرار عدواني | ارفع `TELEGRAM_POLL_INTERVAL_SECONDS` إلى `30`–`60` ثانية |
| `SessionExpiredError` / `AuthKeyUnregisteredError` | يتحول إلى `SESSION_EXPIRED` ويتوقف فورًا | أعد تشغيل `--login` لتجديد الجلسة المشفرة |
| انقطاع شبكة مؤقت (`ConnectionError`/`TimeoutError`) | يحاول إعادة الاتصال بحد أقصى `max_reconnect_attempts` مع Exponential Backoff ويزيد `disconnect_count` | تحقق من اتصال الشبكة أو استقرار الخادم |
| `TELEGRAM_SESSION_ENCRYPTION_KEY` خاطئ أو ملف تالف | يرفع `TelegramSessionError` ويضبط الحالة `AUTH_ERROR` | تأكد من مطابقة المفتاح مع الملف الذي أنشئ به |
| مصدر `telegram_native` بحالة `MOCK_ONLY` | يرفض السكربت الكتابة التلقائية ويُرجع `BLOCKED` | اختبر على قاعدة معزولة أو غيّر حالة المصدر بقرار صريح من المالك |
