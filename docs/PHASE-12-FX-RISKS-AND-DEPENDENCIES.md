# MRKT — Phase 12: Risks, Dependencies & Owner Decisions

## المخاطر الرئيسية
| المعرّف | الوصف | الأثر | التخفيف المخطط |
|---|---|---|---|
| `R12-01` | خطأ بشري أثناء إدخال `MARKET_RATE` يدويًا (`DEC-11-01`) مع غياب `Dual-Control` (`DEC-12-01 = NO`) | حساب `ROI` أو تكلفة غير صحيحة | RBAC صارم + Validation صارم + `AuditLog` إلزامي (إنشاء، اعتماد، رفض، تصحيح) + منع تعديل Snapshot المستخدم (التصحيح بسجل جديد مع `supersedes_snapshot_id`) |
| `R12-02` | خلط سعر `SANA_A` مع `ADEN` أو افتراض `currency_variant` عند غيابه (`DEC-12-02 = OPTIONAL`) | تشويه حسابات الربحية | حقل `region` إلزامي ومنفصل + `currency_variant` اختياري دون استنتاج تلقائي + رفض صريح (`FX_REGION_RATE_MISSING` / `FX_VARIANT_RATE_MISSING`) + اختبارات سلبية |
| `R12-03` | تعديل أو حذف سجل `fx_rate_snapshots` مستخدم تاريخيًا | فقدان سلامة التدقيق المحاسبي | `ON DELETE RESTRICT` + منع `UPDATE` بعد الربط + تصحيح عبر `supersedes_snapshot_id` |
| `R12-04` | تعليق `MRKT API` (`Primary Integration`) | عدم توفر عروض سوق حقيقية | فصل تام بين تطوير FX Foundation وبين `MRKT API` (`BLOCKED – EXTERNAL ACCESS REQUIRED`) |
| `R12-05` | غياب مزوّد `OFFICIAL_RATE` معتمد نهائيًا (`DEC-10-07`) | تأخر ربط `Official Rate Adapter` الحي | بناء الواجهة والسجل أولًا دون ربط مزوّد غير معتمد |
| `R12-06` | تداخل فترتي `ACTIVE` عند كون `currency_variant IS NULL` أو خدمة سعر منتهي من Cache (`DEC-12-03`) | استخدام سعر متضارب أو منتهي الصلاحية | فهرس/تحقق باستخدام `COALESCE(currency_variant, '')` + فحص `expires_at` وحداثة السعر قبل الإرجاع من Cache (`900s`/`60s` هو TTL للـ Cache فقط) |

## حزمة جاهزية التصريح بالتنفيذ (Execution Authorization Readiness)
- **قرارات Phase 12 المحسومة بالكامل (`2026-12-19`):**
  - `DEC-12-01` (`Dual-Control` = `NO`) — معتمد ومغلق.
  - `DEC-12-02` (`currency_variant` = `OPTIONAL`) — معتمد ومغلق.
  - `DEC-12-03` (`Cache TTL`: `OFFICIAL_RATE = 15 min (900s)`, `MARKET_RATE = 60s`) — معتمد ومغلق.
- **تصنيف الجاهزية:**
  1. **قابل للتنفيذ محليًا فور التصريح (دون مفاتيح خارجية):** `P12-T2` (Contract Freeze) → `P12-T1` (Models & Migration) → `P12-T3` (Registry) → `P12-T4` (FX Service & Cache) → `P12-T5`/`P12-T6`/`P12-T7` → `P12-T8` (Full Regression).
  2. **متوقف على اعتماد/وصول خارجي (`BLOCKED`):** ربط `MRKT API` (`Primary Integration`)، مزوّد `OFFICIAL_RATE` حي (`DEC-10-07`)، `Telegram MTProto`، `Portals Partners API`.
  3. **يتطلب موافقة منفصلة:** أي عمليات شراء فعلية أو تحويلات TON أو تنظيف بيانات خارج بيئة الاختبار.
- **الشرط الوحيد المتبقي للبدء:** **تصريح تنفيذ صريح من مالك المشروع** لبدء `P12-T2`–`P12-T8`.
