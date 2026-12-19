# MRKT — Decisions Log & Decisions Required From Project Owner

## أولاً: القرارات المعتمدة والمثبتة (Approved & Locked)

| المعرّف | القرار المعتمد | الحالة | ملاحظة |
|---|---|---|---|
| `DEC-10-01` | **MRKT API هو `Primary Integration`** — المحور الأساسي الذي يُبنى النظام حوله عبر طبقة `MRKT API Adapter` معزولة عن منطق الأعمال. | **APPROVED** | قرار معماري ثابت لا يُلغى ولا يُستبدل. حالة الوصول التقني الحالية: `BLOCKED – EXTERNAL ACCESS REQUIRED` لعدم توفر API رسمي/تفويض مكتوب حتى الآن. |
| `DEC-10-02` | **FX Provider Comparison** — تقييم مزودي أسعار صرف موثقين للعملات `USD`, `SAR`, `YER` بأدلة عملية قبل اعتماد المزود النهائي. | **APPROVED (superseded on status by `DEC-10-07`)** | لا أسعار ثابتة أو وهمية داخل الكود. |
| `DEC-10-06` | **فصل أسعار الريال اليمني (`OFFICIAL_RATE` vs `MARKET_RATE`)** — يجب دعم نوعين مستقلين من أسعار صرف `YER`، وتحديد نوع السعر صراحةً في كل عملية مالية/تحويل، ومنع الخلط أو البديل التلقائي، وحفظ لقطة السعر التاريخي (`rate_type`, `rate_value`, `base_currency`, `quote_currency`, `provider`, `quoted_at`, `fetched_at`, `transaction_reference`). | **APPROVED** | عدم تعديل العمليات التاريخية بأحدث سعر؛ رفض التحويل عند غياب النوع المطلوب؛ التصميم يدعم إضافة أنواع ومصادر مستقبلية. لا تُنشأ Migration إلا بعد مراجعة الأثر وتحديد المزودات. |
| `DEC-10-07` | **استمرار مقارنة مزودي FX (`COMPARISON CONTINUES`)** — لا يُعتمد حاليًا `Frankfurter v2` أو `ExchangeRate-API` أو `Open Exchange Rates` أو غيرهم كمزوّد نهائي. | **COMPARISON CONTINUES – FINAL PROVIDER NOT APPROVED** | تستمر المقارنة العملية والتوثيقية (تشمل 5 مزودين في `PHASE-10-INTEGRATION-POC-REPORT.md`) مع تقييم ملاءمة كل مزود لـ `OFFICIAL_RATE` و`MARKET_RATE`. |
| `DEC-11-01` | **`MARKET_RATE` Mechanism = `manual`** — اعتماد `Manual Audited Entry` لسعر السوق مع المصدر والدليل المرجعي والمنطقة ووقت السريان و`AuditLog`، قابل للتوسع لمصدر آلي مستقبلًا. | **APPROVED** | مُنعكس في خطة Phase 12 (`PLANNED`). |
| `DEC-11-02` | **`FX Data Model` = `hybrid`** — اعتماد `fx_rate_snapshots` + `fx_transaction_links` مع `Immutability` بعد الاستخدام في معاملة معتمدة/مكتملة. | **APPROVED** | مُنعكس في `docs/PHASE-12-FX-MIGRATION-PLAN.md` (`PLANNED`). |
| `DEC-11-03` | **`Regional Rates` = `separate`** — فصل صارم بين `SANA_A` و`ADEN` دون دمج أو بديل تلقائي. | **APPROVED** | مُنعكس في خطة Phase 12 (`PLANNED`). |
| `DEC-12-01` | **`Dual-Control` = `NO`** (`2026-12-19`) — لا يُشترط اختلاف `created_by` عن `approved_by`؛ يُسمح للمستخدم المخوّل بإدخال السعر واعتماده بنفسه مع بقاء RBAC و`AuditLog` الإلزامي (إنشاء/اعتماد/رفض/تصحيح) و`Immutability` للقطات المستخدمة. | **IMPLEMENTED & ACCEPTED (Phase 12)** | مُختبر ومُعتمد (`b4d2e8f1c903`). |
| `DEC-12-02` | **`currency_variant` = `OPTIONAL`** (`2026-12-19`) — اختياري لـ `YER MARKET_RATE` (`OLD_NOTES` \| `NEW_NOTES` عند معرفته). يُمنع الاستنتاج التلقائي، وتُرفض أي عملية تطلب فئة محددة غير متوفرة (`FX_VARIANT_RATE_MISSING`). فصل `SANA_A` / `ADEN` يبقى إلزاميًا. | **IMPLEMENTED & ACCEPTED (Phase 12)** | مُختبر ومُعتمد (`b4d2e8f1c903`). |
| `DEC-12-03` | **`FX Cache TTL`** (`2026-12-19`) — `OFFICIAL_RATE = 15 minutes (900s)`، `MARKET_RATE = 60 seconds`. هذا TTL خاص بـ Redis Cache فقط ومفصول تمامًا عن `expires_at` وحداثة وصلاحية السعر. | **IMPLEMENTED & ACCEPTED (Phase 12)** | مُختبر على Redis 7 الحي ومُعتمد. |
| `DEC-13-01` | **`Inventory Ownership` = `SHARED SYSTEM INVENTORY`** (`2026-12-19`) — المخزون مملوك للنظام لا لمستخدم فردي؛ الصلاحيات عبر RBAC، وتُسجل هوية المستخدم المنفّذ في `AuditLog` لكل عملية. | **APPROVED (Phase 13)** | لا يُضاف `owner_user_id` إلا بقرار Multi-Tenant مستقبلي. |
| `DEC-13-02` | **`Notification Channels` = `IN_APP ONLY`** (`2026-12-19`) — إشعارات داخلية فقط في Phase 13 مع تأجيل Telegram Bot والقنوات الخارجية، وتصميم قابل للتوسع عبر `NotificationChannelProtocol`. | **APPROVED (Phase 13)** | لا إرسال خارجي في Phase 13. |
| `DEC-13-03` | **`Git Handling` = `REVIEW ONLY`** (`2026-12-19`) — فحص وإصدار توصيات فقط؛ يُمنع `commit`/`push`/`reset`/`clean`/`stash`/`checkout` أو التخلص من أي تغييرات. | **APPROVED (Phase 13)** | أُنجزت المراجعة القرائية في `PHASE-13-FINAL-EXECUTION-PLAN.md`. |
| `DEC-13-04` | **`Development Database` = `BACKUP REQUIRED BEFORE UPGRADE`** (`2026-12-19`) — يجب إعداد وتوثيق خطة نسخ احتياطي واستعادة لقاعدة `mrkt` (`a91c2e4b7d01` → `b4d2e8f1c903`) قبل أي ترقية بتصريح مستقل لاحق. | **APPROVED (Phase 13)** | لم يُنفّذ النسخ أو الترقية بعد. |
| `DEC-13-05` | **`Phase 13 Scope` = `APPROVE ALL FOUR WORKSTREAMS`** (`2026-12-19`) — تنفيذ متسلسل ببوابات قبول مستقلة: (1) FX Management UI، (2) Global Kill Switch UI، (3) Inventory & Manual Resale، (4) Notifications (`IN_APP`). | **APPROVED (Phase 13)** | `APPROVED / READY FOR IMPLEMENTATION` (لم يبدأ التنفيذ). |
| `DEC-10-03` | **Telegram Native (`MTProto`)** يبقى مصدرًا مساندًا مهمًا ولا يحل محل MRKT API. | **APPROVED** | `BLOCKED` بانتظار `api_id`/`api_hash` وجلسة اختبار مصرح بها. |
| `DEC-10-04` | **Portals Partners API** يبقى في V1 مصدرًا مساندًا للقراءة والمقارنة فقط (دون شراء). | **APPROVED** | `BLOCKED` بانتظار مفتاح قراءة فقط. |
| `DEC-10-05` | **هيكل المحافظ المعتمد:** محفظة خزينة رئيسية للإيداع والسحب + 5 محافظ شراء مستقلة بميزانيات منفصلة، مفصولة عن المحافظ المرتبطة عبر TON Connect. | **APPROVED** | التنفيذ المالي الكامل مؤجل لما بعد إثبات التكاملات. |
| `DEC-09-01` | **`min_roi_pct` + `transaction_cost` + `conversion_cost`** في `BuyRule`. | **IMPLEMENTED (Phase 09)** | Migration `a91c2e4b7d01` (`REJECTED_ROI`). |

---

## ثانياً: قرارات ومدخلات خارجية ما زالت مطلوبة من مالك المشروع

1. **الوصول الرسمي لـ MRKT API (`P10.1`):** توفير توثيق رسمي وتفويض وصول أو قرار واضح بشأن التعامل مع غياب API رسمي منشور. (ملاحظة: المستودعات المجتمعية مثل `tgmrkt-api`/`amrkt`/`boostNT/MRKT-API` غير رسمية ولا تُعتمد إنتاجيًا دون تفويض صريح.)
2. **اعتماد مزوّد `OFFICIAL_RATE` النهائي (`P10.2` — `DEC-10-07`):** **غير معتمد بعد.** (تم تنفيذ واعتماد **`PHASE 12 = COMPLETED & ACCEPTED`** بما في ذلك `DEC-11-01`–`DEC-11-03` و`DEC-12-01`–`DEC-12-03`، بنتيجة `163 passed, 0 failed, 0 skipped`.)
3. **بيانات اعتماد Telegram MTProto (`P10.3`):** توفير `api_id`/`api_hash` وحساب اختبار مصرح به لإثبات `payments.getResaleStarGifts`.
4. **مفتاح Portals Partners API (`P10.4`):** مفتاح قراءة فقط (Read-Only) لإنشاء `adapters/portals.py`.
5. **نطاق Staging HTTPS لاختبار Tonkeeper الحي (`P10.5`):** مطابقة `tonconnect-manifest.json` مع `TONCONNECT_EXPECTED_DOMAIN`.
6. **عزل قاعدة بيانات الاختبار وتنظيف الحسابات المتبقية (`rlapi_operator_*`, `rlapi_analyst_*`):** الموافقة على التنظيف وتخصيص DB اختبار منفصلة.
