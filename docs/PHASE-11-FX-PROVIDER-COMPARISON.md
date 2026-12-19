# MRKT — Phase 11: Final FX Provider Comparison Matrix

**تاريخ الإعداد:** `2026-12-19`  
**الحالة:** **`COMPARISON CONTINUES – FINAL PROVIDER NOT APPROVED`** (`DEC-10-07`).  
*(لا يُعتمد أي مزوّد في هذه المرحلة. القرار النهائي لمالك المشروع.)*

---

## 1. المعلومات المثبتة من الوثائق الرسمية (Official Docs)

| المعيار | `Frankfurter v2` | `ExchangeRate-API` | `Open Exchange Rates` | `CurrencyAPI.com` | `fawazahmed0/exchange-api` |
|---|---|---|---|---|---|
| **`USD` / `SAR` / `YER`** | نعم (`v2`, ~219 عملة) | نعم (160+) | نعم (200+) | نعم (`v3`) | نعم (JSON عبر jsDelivr CDN) |
| **`Official Rate` Support** | **قريب من الرسمي** (130+ بنك مركزي ومؤسسة رسمية) | غير مصرح به كرسمي بحت (Blended) | غير مصرح به كرسمي بحت (Blended) | غير مصرح به كرسمي بحت | غير موثق المصدر المركزي |
| **`Market Rate` Support (`YER`)** | **لا** (سعر بنوك مركزية فقط) | **غير مُثبت** | **غير مُثبت** | **غير مُثبت** | **غير مُثبت** |
| **Source Transparency** | عالية (بنوك مركزية معلنة) | متوسطة | متوسطة | متوسطة | منخفضة للإنتاج المالي |
| **Update Frequency** | يومي | يومي (Free) / 60m (Pro) / 5m (Business) | كل ساعة (Free) / 30m / 5m | يومي (Free) / 15m / 60s (Paid) | يومي |
| **Timestamp** | `date` (`YYYY-MM-DD`) | `time_last_update_unix` / UTC | `timestamp` (Unix seconds) | `meta.last_updated_at` | `date` (`YYYY-MM-DD`) |
| **API Auth** | بدون مفتاح | بدون مفتاح (Open) / مفتاح (Paid) | `app_id` مطلوب | `apikey` مطلوب | بدون مفتاح |
| **Rate Limits** | استخدام معتدل | Open: `429` وحظر 20 دقيقة؛ Paid: حسب الباقة | Free: `1,000/mo` | Free: `300/mo`, `10/min` | CDN مفتوح دون حد صريح |
| **Free Tier** | مجاني 100% | $0 (`1,500/mo` مسجل أو Open) | $0 (`1,000/mo`, `base=USD` فقط) | $0 (`300/mo`, استخدام خاص) | مجاني 100% (`CC0-1.0`) |
| **Paid Pricing (تقديري من الوثائق)** | مجاني / مفتوح المصدر | Pro `~$10/mo` (30k)، Business `~$30/mo` (125k) | Dev `$12/mo` (10k)، Ent `$47/mo` (100k)، Unlim `$97/mo` | Small `~$10.83/mo` (15k)، Pro `~$24.99/mo` (100k)، Med `~$58.33/mo` (600k) | مجاني |
| **Licensing / Terms** | مفتوح المصدر | يشترط إسناد المصدر في الخطة المجانية؛ يمنع إعادة توزيع Feed الخام | ترخيص تجاري حسب الباقة | للاستخدام الخاص في Free؛ التجاري في Paid | `CC0-1.0` |
| **Production Suitability** | جيدة كمرجع رسمي يومي (دون ساعة) | جيدة في Paid مع Cache وإسناد | جيدة في Paid (تحديث نصف ساعي/ساعي) | جيدة في Paid | **منخفضة للقرارات المالية الحرجة** |

---

## 2. نتائج الاختبارات الحية المسجلة (من Phase 10 — `2026-12-18`)
*(لم يُعد تشغيل الاختبارات الحية في Phase 11 لأنها مرحلة بحث وتصميم فقط، ولم تتغير بيانات الاعتماد.)*
- **`Frankfurter v2`:** `HTTP 200` | Latency: `7689.7 ms` | `SAR = 3.75`, `YER = 236.29`, `date = 2026-12-18`.
- **`ExchangeRate-API Open`:** `ReadTimeout` بعد `10157.7 ms` من الشبكة المحلية الحالية.

---

## 3. المعلومات غير المتاحة / غير المختبرة
- **`Open Exchange Rates`:** لم يُختبر حيًا (يتطلب `app_id`).
- **`CurrencyAPI.com`:** لم يُختبر حيًا (يتطلب `apikey`).
- **`fawazahmed0/exchange-api`:** لم يُختبر حيًا من بيئة Staging/VPS.
- **`Latency` & `Availability (SLA)`:** لم تُقس من بيئة **Staging/VPS** الإنتاجية لأي مزوّد بعد.
- **`MARKET_RATE` لليمن (`صنعاء` مقابل `عدن`):** غير موثق رسميًا لدى أي من المزودين الخمسة.

---

## 4. استنتاجات وخيارات معروضة لمالك المشروع
- **لـ `OFFICIAL_RATE`:**
  - *خيار أ:* **`Frankfurter v2`** (مجاني، مصادر بنوك مركزية، مُثبت حيًا `HTTP 200`) إذا كان التحديث اليومي كافيًا.
  - *خيار ب:* **`Open Exchange Rates` (Dev `$12/mo`)** أو **`ExchangeRate-API` (Pro `~$10/mo`)** إذا لزم تحديث ساعي و`timestamp` بالثانية.
- **لـ `MARKET_RATE` (`YER`):**
  - **لا يوجد مزوّد عالمي معتمد حاليًا** — يلزم قرار المالك بين: (1) إدخال يدوي موثق بدور `ADMIN` + `AuditLog` مع تحديد المنطقة (`ADEN_NEW`/`SANAA_OLD`)، أو (2) التعاقد/الاتفاق المباشر مع مصدر محلي موثوق يوفّر Feed رسمي.
