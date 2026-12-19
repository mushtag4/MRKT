# PHASE 01 — Telegram Native MTProto POC Report

**التاريخ:** `2026-12-20`  
**الفرع المستقل:** `phase-01-telegram-native-poc` (مبني على `6e3c26d` مع الحفاظ على كامل حالة العمل السابقة دون حذف أو Commit)  
**الهدف:** إثبات اتصال حقيقي بـ Telegram Native عبر MTProto (`payments.getResaleStarGifts`) باستخدام معمارية المشروع الحالية.

---

## 1. الحالة النهائية الصريحة

> **الحالة الإجمالية لـ POC الحي:** **`BLOCKED` (موقوف عند بوابة بيانات الاعتماد — ليس `PASS`)**  
> **حالة البنية البرمجية والتكامل المحلي وقاعدة البيانات:** **`READY_FOR_LIVE_PROBE`** (جاهزة للاتصال الحي فور توفير بيانات الاعتماد الرسمية)

سبب التوقف الصريح: بعد فحص `.env` وبيئة النظام وملفات المشروع، **لا تتوفر حاليًا**:
1. `TELEGRAM_API_ID`
2. `TELEGRAM_API_HASH`
3. حساب Telegram اختباري مصرح باستخدامه وجلسة مصادقة (`TELEGRAM_SESSION_FILE`)
4. مفتاح تشفير الجلسة (`TELEGRAM_SESSION_ENCRYPTION_KEY`)
5. تفعيل صريح (`TELEGRAM_LIVE_ENABLED=true`)

وفق القاعدة الإلزامية في المهمة: **لم تُخترع أي بيانات اعتماد، ولم يُستبدل التكامل بمحاكي `MOCK`، ولم يُنفّذ أي شراء حقيقي.**

---

## 2. فحص المتطلبات الرسمية وطبقة MTProto

| المتطلب | الحالة | الدليل الفعلي |
|---|---|---|
| **مكتبة MTProto حديثة** | **تم التثبيت والتحقق (`READY`)** | **`telethon 1.46.0` (Layer `233`)** مثبتة في `backend\.venv` على `Python 3.13.7` ومضافة إلى [requirements.txt](file:///d:/MRKT/backend/requirements.txt) |
| **تشفير الجلسة (`NFR-01`)** | **تم التنفيذ (`READY`)** | `PyNaCl` `SecretBox` (`xsalsa20poly1305` AEAD) عبر [telegram_session.py](file:///d:/MRKT/backend/app/modules/marketplaces/adapters/telegram_session.py) — لا تُحفظ أي جلسة كنص صريح على القرص أو Git |
| **API ID / API Hash** | **`MISSING (BLOCKED)`** | غير موجودين في `.env` أو متغيرات البيئة |
| **حساب Telegram اختباري مصرح** | **`MISSING (BLOCKED)`** | لا توجد أي ملفات `.session` في المشروع |
| **صلاحية `payments.getResaleStarGifts`** | **`UNVERIFIED LIVE (BLOCKED)`** | المخطط الرسمي (TL Schema) مُتحقّق منه داخل `Telethon 1.46.0` و`core.telegram.org`؛ التحقق الحي ينتظر الجلسة |

### المخطط الرسمي المتحقق منه فعليًا داخل `Telethon 1.46.0` (Layer `233`)

- **`payments.getStarGifts#c4563590(hash: int)`** — لاكتشاف `gift_id` الرقمي لكل مجموعة (`StarGift.id` + `StarGift.title`).
- **`payments.getResaleStarGifts#7a5fa236(...)`**:
  - المعاملات الفعلية: `gift_id: int`, `offset: str`, `limit: int`, `sort_by_price?: bool`, `sort_by_num?: bool`, `for_craft?: bool`, `stars_only?: bool`, `attributes_hash?: int`, `attributes?: Vector<StarGiftAttributeId>`.
  - ملاحظة حاسمة: `sort_by_price` و`sort_by_num` متنافيتان، والواجهة تقبل **`gift_id` الرقمي وليس اسم المجموعة** — لذا جرى بناء حلقة حل الاسم→`gift_id` عبر `payments.getStarGifts`.
- **`payments.ResaleStarGifts#947a12df`**: يعيد `count`, `gifts`, `chats`, `users`, `next_offset?`, `attributes?`, `attributes_hash?`, `counters?`.
- **`StarGiftUnique#85f0a9cd`**:
  - `id` (معرف النسخة), `gift_id` (معرف المجموعة), `title` (Collection), `slug`, `num` (رقم الهدية), `attributes`, `availability_issued`, `availability_total`, `resale_ton_only?`, `burned?`, `crafted?`, `resell_amount?: Vector<StarsAmount>`, `offer_min_stars?`, `value_amount?`, `value_currency?`, `value_usd_amount?`.
- **تمثيل الأسعار (`Vector<StarsAmount>`) بدقة `Decimal` (`NFR-08`):**
  - `StarsAmount#bbb6b4a3(amount, nanos)` → `Decimal(amount) + Decimal(nanos) / 10^9` (`STARS`).
  - `StarsTonAmount#74aee3e0(amount)` → `Decimal(amount) / 10^9` (`TON`).
- **تمثيل السمات (`StarGiftAttribute`):**
  - `StarGiftAttributeModel#565251e2` → `model`
  - `StarGiftAttributeBackdrop#9f2504e4` → `backdrop`
  - `StarGiftAttributePattern#4e7085ea` → `symbol`
  - أي سمة غير موجودة تبقى `None` دون افتراض أو تزوير.

> **توثيق القيود:** الآلية المعتمدة هنا هي **Polling** بفاصل آمن (`>= 5s`، افتراضي `15s`) وليست Real-time؛ ولا تتضمن أي ضمان سرعة قبل قياس استجابة Telegram الحية.

---

## 3. ما بُني وعُدّل فعليًا (ضمن المعمارية الحالية دون نماذج موازية)

### ملفات جديدة
1. [telegram_session.py](file:///d:/MRKT/backend/app/modules/marketplaces/adapters/telegram_session.py) — تشفير/فك تشفير الجلسة باستخدام `PyNaCl SecretBox` (`xsalsa20poly1305`) مع كشف العبث والمفتاح الخاطئ وحجب الأسرار.
2. [telegram_mtproto.py](file:///d:/MRKT/backend/app/modules/marketplaces/adapters/telegram_mtproto.py) — ناقل MTProto حقيقي للقراءة فقط (`TelethonMtprotoTransport`):
   - يتتبع حالات الاتصال الصريحة: `DISCONNECTED`, `CONNECTING`, `CONNECTED`, `RECONNECTING`, `AUTH_ERROR`, `SESSION_EXPIRED`, `RATE_LIMITED`, `DISCONNECTED_ERROR`.
   - يتعامل مع انتهاء/إلغاء الجلسة (`SessionExpiredError`, `AuthKeyUnregisteredError`, `AuthKeyInvalidError`, `SessionRevokedError`, `UserDeactivatedError`) بالتوقف الفوري دون حلقات لا نهائية.
   - يتعامل مع `FloodWaitError` بتسجيل `retry_after_seconds` والانتقال إلى `RATE_LIMITED`.
   - يعيد الاتصال بـ Exponential Backoff محدود عند انقطاع الشبكة ويسجل `disconnect_count` وزمن الاستجابة (`MtprotoCallMetrics`).
   - **لا يحتوي أي دالة شراء أو إرسال أو نقل هدايا.**
3. [telegram_native_poc.py](file:///d:/MRKT/backend/scripts/telegram_native_poc.py) — أداة CLI قابلة للتشغيل الفوري:
   - `--check` (فحص الجاهزية الآمن، يعيد رمز خروج `2` وحالة `BLOCKED` عند غياب البيانات).
   - `--generate-key` (توليد مفتاح تشفير عشوائي 32 بايت Base64).
   - `--login` (تسجيل دخول تفاعلي محلي يحفظ جلسة مشفرة فقط دون طباعتها).
   - `--fetch --collection <name> --polls 3 --interval 15` (جلب حي + تخزين PostgreSQL + استرجاع + اختبار استمرارية Polling بالزمن وعدد النتائج والجديدة والأخطاء والانقطاعات).
4. [test_telegram_native_poc.py](file:///d:/MRKT/backend/tests/test_telegram_native_poc.py) — 8 اختبارات Offline + PostgreSQL معزول (`mrkt_mig_test_p12`).

### تعديلات محدودة على الملفات القائمة
1. [telegram_native.py](file:///d:/MRKT/backend/app/modules/marketplaces/adapters/telegram_native.py) — إضافة محلل TL حقيقي (`parse_tl_resale_result`, `parse_tl_star_gift_to_listing`, `parse_tl_resell_amounts`, `parse_tl_gift_attributes`) مع الحفاظ على التوافق الكامل مع الاختبارات السابقة واستمرار كونه للقراءة فقط.
2. [policies.py](file:///d:/MRKT/backend/app/modules/marketplaces/policies.py) — إضافة `DataOriginState` (`LIVE`, `MOCK`, `STALE`, `FAILED`) و`classify_data_origin(...)` باستخدام الأعمدة الموجودة دون Migration مدمّرة.
3. [ingestion.py](file:///d:/MRKT/backend/app/modules/marketplaces/ingestion.py) — **إصلاح أمان ثنائي الاتجاه**: منع تسرب سجلات `is_test_mock=True` إلى مصدر حي أو تشغيل `allow_mock=False` + تنقيح الأسرار/الهاشات في `IngestionRun.error_message` (`sanitize_error_message`).
4. [repository.py](file:///d:/MRKT/backend/app/modules/listings/repository.py) — منع الكتابة فوق سجل `MOCK` ببيانات `LIVE` أو العكس (`Cannot mix MOCK and LIVE`).
5. [monitoring_service.py](file:///d:/MRKT/backend/app/modules/marketplaces/monitoring_service.py) — إضافة `get_data_origin_summary(...)` لفصل إحصاءات `LIVE` / `MOCK` / `STALE` / `FAILED`.
6. [audit.py](file:///d:/MRKT/backend/app/modules/auth/audit.py) — إضافة مفاتيح Telegram الحساسة إلى `_REDACTED_KEYS` (`api_id`, `api_hash`, `session_string`, `phone_code`, `password_2fa`, إلخ).
7. [config.py](file:///d:/MRKT/backend/app/core/config.py) و[.env.example](file:///d:/MRKT/.env.example) و[requirements.txt](file:///d:/MRKT/backend/requirements.txt) — إضافة إعدادات Telegram الاختيارية (معطّلة افتراضيًا `telegram_live_enabled=False`) وتوثيق أسماء المتغيرات فقط دون أي أسرار.

---

## 4. الحفاظ على النطاق وقاعدة البيانات

- **لم يُعدّل `YER FX` أو `TON Connect` أو أي سوق خارج النطاق.**
- **لم تُنفّذ أي Migration جديدة** لأن الجداول الحالية (`market_data_sources`, `ingestion_runs`, `gift_collections`, `gift_identities`, `market_listings`, `price_observations`) تستوعب الفصل الكامل بين بيانات الهدية والعرض والسوق والسعر والعملة ووقت الرصد والمصدر وحالة `LIVE/MOCK/STALE/FAILED`.
- **قاعدة التطوير `mrkt` لم تُمسّ:** ما زالت تحتوي `12` صفًا تجريبيًا (`all_mock=t`) دون أي فقدان أو خلط.
- **الاختبارات على PostgreSQL جرت حصريًا داخل معاملة مُتراجع عنها (`rollback`) على القاعدة المعزولة `mrkt_mig_test_p12`** (`0` صفوف متبقية).

---

## 5. المطلوب من مالك المشروع لرفع الحظر (`BLOCKED` → تنفيذ حي)

اتبع الخطوات التفصيلية في [TELEGRAM_INTEGRATION_GUIDE.md](file:///d:/MRKT/TELEGRAM_INTEGRATION_GUIDE.md):
1. استخراج `TELEGRAM_API_ID` و`TELEGRAM_API_HASH` من `https://my.telegram.org`.
2. تخصيص حساب Telegram اختباري مصرح باستخدامه (غير حساب شخصي حرج).
3. توليد مفتاح تشفير عبر `python backend/scripts/telegram_native_poc.py --generate-key`.
4. تشغيل `python backend/scripts/telegram_native_poc.py --login` محليًا لحفظ الجلسة المشفرة خارج Git.
5. تشغيل `--check` ثم `--fetch --collection "Plush Pepe" --polls 3 --interval 15 --db-url <isolated_db>` لتوثيق أول استجابة حية فعلية ونتائج الاستمرارية.
