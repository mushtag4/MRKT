# MRKT — Phase 10: Integration POC Report

**تاريخ التحديث:** `2026-12-18`  
**البيئة:** محلية (`D:\MRKT`, Python 3.13, `httpx`, `Decimal` parsing)  
**الضوابط:** لا مشتريات حقيقية، لا تحويلات TON، لا استخدام واجهات غير رسمية إنتاجيًا، لا إدراج أسرار، ولا اعتماد نهائي لأي مزود FX (`DEC-10-07`).

---

## 1. `P10.1` — MRKT API Feasibility (`Primary Integration`)
- **القرار المعماري:** معتمد وثابت (`DEC-10-01`) — `MRKT API` هو **`Primary Integration`**.
- **نتيجة التحقق من الوثائق الرسمية:** لا يوجد توثيق عام رسمي (Swagger/OpenAPI) منشور لـ `tgmrkt.io` للمطورين الخارجيين؛ ما يتوفر علنًا هو فقط مستودعات مجتمعية غير رسمية مبنية بالهندسة العكسية (`tgmrkt-api`, `amrkt`, `boostNT/MRKT-API`) وتعتمد على `tgWebAppData` / `initData` من Telegram Mini App.
- **الحالة الحالية:** **`BLOCKED – EXTERNAL ACCESS REQUIRED`**.
- **ما تم إثباته:** طبقة العقد المعزولة (`adapters/mrkt.py`) موجودة وترفض أي اتصال حي ما لم يُفعّل تفويض صريح (`approved=False`).

---

## 2. `P10.2` — FX Provider Comparison (`DEC-10-06` & `DEC-10-07`)

**الحالة:** **`COMPARISON CONTINUES – FINAL PROVIDER NOT APPROVED`**  
*(لا يُعتمد حاليًا أي من المزودين المدرجين أدناه.)*

### أ) نتائج موثقة من المصادر الرسمية

| المعيار | `Frankfurter v2` | `ExchangeRate-API Open` | `Open Exchange Rates` | `CurrencyAPI.com` | `fawazahmed0/exchange-api` |
|---|---|---|---|---|---|
| **الوثائق الرسمية** | `https://api.frankfurter.dev` | `https://www.exchangerate-api.com/docs` | `https://openexchangerates.org` | `https://currencyapi.com/docs` | `https://github.com/fawazahmed0/exchange-api` |
| **دعم `USD`, `SAR`, `YER`** | نعم (`v2`, ~219 عملة) | نعم (160+) | نعم (200+) | نعم (`v3`) | نعم (JSON عبر jsDelivr CDN) |
| **نوع السعر (`OFFICIAL_RATE` / `MARKET_RATE`)** | **أقرب إلى `OFFICIAL_RATE`** (بنوك مركزية ومؤسسات رسمية) | **غير محدد صراحةً** (سعر مجمّع / متوسط) | **غير محدد صراحةً** (مجمّع Blended) | **غير محدد صراحةً** (مصادر مالية مجمّعة) | **غير محدد صراحةً** (ملف JSON يومي مفتوح) |
| **حداثة البيانات وتواتر التحديث** | يومي (`date` دون ساعة) | يومي (`time_last_update_unix`) | كل ساعة (`timestamp` Unix) | يومي (Free) / كل دقيقة–ساعة (Paid) | يومي (`date` دون ساعة) |
| **المصادقة (`Auth`)** | لا يتطلب مفتاحًا | لا يتطلب مفتاحًا (Open tier) | يتطلب `app_id` | يتطلب `apikey` | لا يتطلب مفتاحًا |
| **Free / Paid Tier** | مجاني بالكامل (مفتوح المصدر) | مجاني (مع إسناد ظاهر) / Paid plans | Forever Free (`1,000` طلب/شهر، `base=USD`) / Paid | Free (`300` طلب/شهر، `10` طلب/دقيقة) / Paid | مجاني بالكامل (`CC0-1.0`) |
| **Rate Limits** | مفتوح للاستخدام المعتدل | `HTTP 429` وحظر 20 دقيقة | `1,000/month` (Free) | `300/month`, `10/min` (Free) | بدون حدود صريحة (CDN) |
| **دعم Caching / Fallback** | ممتاز (تحديث يومي) | ممتاز (موصى به رسميًا) | ممتاز (موصى به) | جيد | ممتاز (ملفات ثابتة على CDN) |
| **ملاءمته لـ `OFFICIAL_RATE`** | **مرتفعة** (مصادر بنوك مركزية) | متوسطة (يحتاج تحقق من مصدر `YER`) | متوسطة (يحتاج تحقق من مصدر `YER`) | متوسطة (يحتاج تحقق) | منخفضة للإنتاج المالي دون توثيق مصدر `YER` |
| **ملاءمته لـ `MARKET_RATE` (ليمن)** | **غير مناسب** | **غير مُثبت** | **غير مُثبت** | **غير مُثبت** | **غير مُثبت** |
| **الجاهزية للإنتاج** | جيدة كسعر مرجعي يومي؛ لا توفر توقيتًا بالساعة | مقبولة بعد اختبار SLA من VPS | جيدة للإنتاج المالي على الخطة المدفوعة | جيدة على الخطة المدفوعة | مناسبة للأغراض غير الحرجة فقط (CDN مجاني) |

### ب) نتائج الاختبارات العملية الحية (`2026-12-18`، Python `httpx` + `Decimal`)
*(ملاحظة: هذه اختبارات قراءة عامة نُفذت في Phase 10 — منفصلة تمامًا عن اختبارات `pytest` في Phase 09.)*
- **`Frankfurter v2` (`https://api.frankfurter.dev/v2/rates?base=USD&quotes=SAR,YER`):** **`HTTP 200`** | Latency: **`7689.7 ms`** | `SAR = 3.75`, `YER = 236.29` (`date = 2026-12-18`).
- **`ExchangeRate-API` (`https://open.er-api.com/v6/latest/USD`):** **`ReadTimeout`** بعد **`10157.7 ms`** من الشبكة المحلية الحالية.
- **`Open Exchange Rates`:** لم يُختبر حيًا (يتطلب `app_id`).
- **`CurrencyAPI.com`:** لم يُختبر حيًا (يتطلب `apikey`).
- **`fawazahmed0/exchange-api`:** لم يُختبر حيًا في هذه الجولة (يتطلب اختبار زمن استجابة وتوثيق مصدر السعر من نفس بيئة التشغيل).

### ج) توافق التصميم الحالي (`pricing/fx.py`) مع `DEC-10-06`
- **`pricing/fx.py` الحالي (من Phase 09)** يدعم: `base_currency`, `quote_currency`, `rate`, `source`, `observed_at`, `max_age_seconds` مع دقة `Decimal` ورفض القيم المفقودة/القديمة/غير الصالحة.
- **الفجوة قبل تنفيذ `DEC-10-06` في قاعدة البيانات (دون Migration الآن):** يحتاج التصميم إلى إضافة حقول `rate_type` (`OFFICIAL_RATE` | `MARKET_RATE`)، و`quoted_at`، و`fetched_at`، و`transaction_reference` في نموذج لقطة الصرف التاريخية عند ربطه بالعمليات المالية الفعلية، حتى لا يُعاد حساب أي عملية تاريخية بسعر أحدث.

### د) استنتاجات ونقاط تحتاج تأكيدًا من مالك المشروع
1. **لا يوجد حتى الآن مزوّد عالمي مُثبت يُقدّم `MARKET_RATE` موثوقًا للريال اليمني (`YER`)** — معظم المزودين العالميين يعرضون السعر الرسمي أو متوسطًا غير واضح المصدر.
2. يلزم قرار المالك بشأن:
   - مصدر **`OFFICIAL_RATE`** المعتمد (ومعرفة إن كان تحديث يومي يكفي).
   - مصدر **`MARKET_RATE`** المعتمد لليمن أو آلية الإدخال/التوثيق اليدوي المراقب في `Audit Log` عند غياب API موثوق.
   - إعادة اختبار المزودين من بيئة **Staging/VPS** لقياس `Latency` و`Availability` بدقة بعيدًا عن قيود الشبكة المحلية.

---

## 3. حالة المسارات الأخرى (`P10.3` – `P10.5`)
- **`P10.3` — Telegram Native (`MTProto` — Secondary):** **`BLOCKED – CREDENTIALS REQUIRED`**.
- **`P10.4` — Portals (`Secondary Read-Only`):** **`NOT STARTED / BLOCKED – API KEY REQUIRED`**.
- **`P10.5` — Keeper / TON Connect:** الكود مكتمل محليًا؛ اختبار **Tonkeeper** الحي **`BLOCKED – STAGING HTTPS REQUIRED`**.
