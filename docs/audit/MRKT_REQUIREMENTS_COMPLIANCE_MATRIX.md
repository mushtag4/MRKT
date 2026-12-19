# MRKT — Requirements Compliance Matrix (DOC-01 to DOC-04)

| ID | المتطلب | الوثيقة | حالة التنفيذ | دليل الكود | اختبار فعلي | النتيجة |
|---|---|---|---|---|---|---|
| `FR-01` | إدارة قواعد الاقتناص (إنشاء/تعديل/إيقاف/استنساخ) | DOC-02 | DONE & VERIFIED | `opportunities.py` (`POST /rules/{id}/clone`), `rules/engine.py:clone_rule` | pytest | إنشاء/تعديل/إيقاف/استنساخ (مع `is_active=False` ودون نسخ السجل) |
| `FR-02` | اختيار Collection/Model/Backdrop/Symbol | DOC-02 | DONE & VERIFIED | `backend/app/modules/rules/models.py`, `engine.py` | pytest | مطبقة مع تحقق كامل من السمات |
| `FR-03` | الاقتصار على الهدايا القابلة للتداول | DOC-02 | PARTIAL | `backend/app/modules/marketplaces/contracts.py` | pytest | النطاق موجه لعروض `resale_listing` لكن بدون تكامل حي |
| `FR-04` | تحديد سوق الشراء | DOC-02 | PARTIAL | `BuyRule` model + adapters | pytest | السوق الافتراضي مرتبط بعقود موصلات لم تُعتمد حيًا |
| `FR-05` | تحديد أسواق المقارنة (Portals قراءة فقط) | DOC-02 | PARTIAL | `comparison_service.py`, `MarketDataSource.is_read_only` | pytest | منطق المقارنة العام مكتمل؛ مصادر المقارنة الحية (`Portals`, `MRKT`, `Telegram`) لم تُربط بعد |
| `FR-06` | مراقبة MRKT (**Primary Integration**) من تكامل موثق/مسموح | DOC-02 / DEC-10-01 | BLOCKED | `adapters/mrkt.py` (`NEEDS_APPROVAL`) | pytest mock | قرار معماري ثابت؛ حالة الوصول: `BLOCKED – EXTERNAL ACCESS REQUIRED` (لا يوجد OpenAPI/Swagger رسمي منشور) |
| `FR-07` | مراقبة Telegram عبر MTProto (`payments.getResaleStarGifts`) | DOC-02 | BLOCKED | `adapters/telegram_native.py` (`NEEDS_APPROVAL`) | pytest mock | بانتظار جلسة MTProto وبيانات اعتماد |
| `FR-08` | مراقبة Portals عبر Partners API (GET فقط) | DOC-02 | NOT STARTED | لا يوجد `adapters/portals.py` منفذ | — | مؤجل لحين توفر مفتاح Partners API |
| `FR-09` | مطابقة دقيقة للمواصفات (Collection/Model/Backdrop/Symbol) | DOC-02 | DONE & VERIFIED | `policies.py:is_complete_gift_identity`, `comparison_service.py` | pytest | يمنع مقارنة الهدايا الناقصة |
| `FR-10` | تحديد أقل سعر عرض نشط (Floor) لكل مصدر مرجعي | DOC-02 | DONE & VERIFIED | `pricing/floor_service.py` | pytest + Browser `/floors` | يعمل بدقة مع استبعاد stale/mock |
| `FR-11` | سقف سعر الشراء (`Max Buy Price`) | DOC-02 | DONE & VERIFIED | `rules/engine.py:434-438` | pytest | يرفض بـ `REJECTED_PRICE_LIMIT` |
| `FR-12` | نسبة الخصم الدنيا (`Min Discount %`) | DOC-02 | DONE & VERIFIED | `rules/engine.py:439-443` | pytest | يرفض بـ `REJECTED_DISCOUNT` |
| `FR-13` | هامش الربح الصافي (`Min Profit` / `ROI`) بعد الرسوم | DOC-02 | PARTIAL | `rules/engine.py` (`min_roi_pct`, `transaction_cost`, `conversion_cost`) | pytest (Dry-run) | يحسب ويرفض بـ `REJECTED_ROI` بدقة `Decimal` في **Dry-run**؛ لم يُختبر على شراء حقيقي بعد |
| `FR-14` | إظهار مصدر السعر المرجعي واستبعاد العرض المرشح | DOC-02 | DONE & VERIFIED | `comparison_service.py`, `opportunities.py` | pytest | يحفظ `reference_listing_id` ويستبعد العرض نفسه |
| `FR-15` | حماية من تلاعب/قدم/نقص السعر المرجعي | DOC-02 | DONE & VERIFIED | `rules/engine.py:380-424` | pytest | يرفض بـ `REJECTED_STALE_DATA` / `INSUFFICIENT_DATA` |
| `FR-16` | تسجيل العملة الأصلية وتحويل العملات بسعر صرف موثق | DOC-02 / DEC-10-06 / DEC-11-01..03 / DEC-12-01..03 | PARTIAL (`Foundation ACCEPTED`) | `pricing/{fx.py,fx_contracts.py,fx_registry.py,fx_cache.py,fx_service.py,fx_health.py,models.py}`, `api/v1/fx.py`, `b4d2e8f1c903` | Phase 12 Final Acceptance (`163 passed`) | **Phase 12 – FX Foundation = `COMPLETED & ACCEPTED`** (بما فيها `Manual Audited Entry`, `SANA_A`/`ADEN`, `currency_variant` اختياري, `Cache TTL 900s/60s`). اختيار مزوّد `OFFICIAL_RATE` الحي النهائي ما زال مفتوحًا (`DEC-10-07`). |
| `FR-17` | دعم 5 حسابات Telegram مستقلة | DOC-02 | NOT STARTED | `modules/accounts/` (فارغ) | — | لم يبدأ |
| `FR-18` | ربط حسابات Telegram عبر QR Login | DOC-02 | NOT STARTED | `modules/accounts/` (فارغ) | — | لم يبدأ |
| `FR-19` | عزل ومنع تجاوز ميزانية الحساب/المحفظة | DOC-02 | PARTIAL | `SimulatedWallet` + `FOR UPDATE` + `CheckConstraint` | pytest | مُتحقق في **Dry-run** فقط؛ نظام المحافظ المالية الحقيقية الخمس والخزينة الرئيسية لم يبدأ بعد |
| `FR-20` | الشراء المتزامن مع قفل/حجز يمنع التكرار | DOC-02 | PARTIAL | `DryRunOpportunity` + `FOR UPDATE` | pytest | منفذ في **Dry-run** فقط؛ محرك الشراء الحقيقي `modules/execution/` فارغ |
| `FR-21` | إعادة التحقق قبل الشراء الحقيقي | DOC-02 | NOT STARTED | `modules/execution/` (فارغ) | — | ينتظر تكاملات الأسواق |
| `FR-22` | تسجيل نتيجة كل محاولة شراء | DOC-02 | PARTIAL | `DryRunOpportunity` (للمحاكاة فقط) | pytest | لا يوجد `PurchaseAttempt` حي بعد |
| `FR-23` | تسوية النتيجة غير المؤكدة (`Reconciliation`) | DOC-02 | NOT STARTED | `modules/execution/` (فارغ) | — | لم يبدأ |
| `FR-24` | نظام الإشعارات | DOC-02 / DEC-13-02 | NOT STARTED (`Phase 13 APPROVED`) | `modules/notifications/` (فارغ) | — | معتمد في `P13-04` (`IN_APP ONLY` — القنوات الخارجية مؤجلة) |
| `FR-25` | المخزون (`InventoryItem`) | DOC-02 / DEC-13-01 | NOT STARTED (`Phase 13 APPROVED`) | `modules/ledger/` (فارغ) | — | معتمد في `P13-03` (`SHARED SYSTEM INVENTORY` + RBAC + `AuditLog`) |
| `FR-26` | البيع اليدوي وتتبع إعادة البيع | DOC-02 / DEC-13-01 | NOT STARTED (`Phase 13 APPROVED`) | `modules/ledger/` (فارغ) | — | معتمد في `P13-03` (يدوي فقط دون بيع آلي أو تحويل TON) |
| `FR-27` | تنبيه ارتفاع القيمة | DOC-02 / DEC-13-02 | NOT STARTED (`Phase 13 APPROVED`) | `modules/notifications/` (فارغ) | — | معتمد في `P13-04` (`IN_APP ONLY`) |
| `FR-28` | سجل تدقيق غير قابل للتعديل من المستخدم العادي (`Audit Log`) | DOC-02 | DONE & VERIFIED | `modules/auth/audit.py`, `api/v1/audit.py` | pytest + Live API | محمي بـ `ADMIN` فقط |
| `FR-29` | زر إيقاف طارئ شامل (`Kill Switch`) | DOC-02 | PARTIAL | `SystemControlState`, `PUT /opportunities/kill-switch`, `engine.py` (`FOR UPDATE` + `populate_existing`) | pytest (Dry-run) | Backend-first محمي بـ `ADMIN` + `AuditLog` + رفض `REJECTED_KILL_SWITCH`؛ بانتظار زر UI وتغطية محرك التنفيذ الحقيقي عند بنائه |
| `FR-30` | إعدادات السوق وحالة الاتصال ووقت التحديث | DOC-02 | PARTIAL | `monitoring_service.py`, `/monitoring` | pytest + Browser | يعرض الحالة وTTL وآخر تشغيل؛ لا يعرض حدود الطلبات بعد |
| `NFR-01` | تشفير جلسات MTProto وعدم وضع الأسرار في المتصفح | DOC-02 | PARTIAL | `auth.service.ts` (in-memory tokens) | Scan + pytest | الواجهة والـJWT نظيفة؛ MTProto لم يبدأ |
| `NFR-02` | عدم تخزين Seed Phrase أو Private Key | DOC-02 | DONE & VERIFIED | `LinkedTonWallet`, `ton-connect.service.ts` | Static scan | صفر تخزين لمفاتيح خاصة |
| `NFR-03` | صلاحيات دقيقة ومصادقة قوية وسجل تدقيق | DOC-02 | DONE & VERIFIED | `security.py`, `dependencies.py` | pytest + Live API | Argon2id + JWT + RBAC + Audit |
| `NFR-08` | تخزين المبالغ بـ `Decimal` (لا `Float`) | DOC-02 | DONE & VERIFIED | SQLAlchemy `Numeric(18,9)`, Angular `BigInt` | pytest + Vitest | دقة مالية كاملة |
| `TON-POC` | ربط محفظة TON عبر TON Proof وقراءة الرصيد | DOC-03 / P8 | DONE & VERIFIED | `api/v1/ton_wallets.py`, `ton-connect.service.ts`, `wallets.component.ts` | pytest + Vitest + Browser | مكتمل برمجيًا؛ Tonkeeper الحي ينتظر Staging HTTPS |

## اختبارات قبول DOC-04 (T-01 إلى T-15)
| ID | الوصف | الحالة | الملاحظة |
|---|---|---|---|
| `T-01` | مطابقة السمات الكاملة | **DONE & VERIFIED** | `test_rule_engine.py` |
| `T-02` | رفض السعر فوق `Max Buy Price` | **DONE & VERIFIED** | `REJECTED_PRICE_LIMIT` |
| `T-03` | رفض الخصم الأقل من الحد | **DONE & VERIFIED** | `REJECTED_DISCOUNT` |
| `T-04` | رفض هامش الربح غير الكافي بعد الرسوم | **DONE & VERIFIED** | `REJECTED_PROFIT` |
| `T-05` | التعامل مع البيانات القديمة (`Stale Price`) | **DONE & VERIFIED** | `REJECTED_STALE_DATA` |
| `T-06` | التعامل مع مصدر مرجعي غير مدعوم / تضخم مرجعي | **PARTIAL** | يرفض غياب المرجع؛ لا يوجد كشف قفزات إحصائية (`outlier`) |
| `T-07` | تغير السعر بين الرصد والشراء | **NOT STARTED** | يحتاج محرك تنفيذ حقيقي |
| `T-08` | اختفاء العرض أو بيعه قبل التنفيذ | **PARTIAL** | `REJECTED_STALE_DATA` في Dry-run؛ لا تنفيذ حي |
| `T-09` | منع تكرار شراء العرض نفسه | **DONE & VERIFIED (Dry-run)** | `REJECTED_DUPLICATE` + قفل صفي |
| `T-10` | منع الشراء عند عدم كفاية الميزانية | **DONE & VERIFIED (Dry-run)** | `REJECTED_BUDGET` + `CheckConstraint` |
| `T-11` | تسوية النتيجة غير المؤكدة (`Reconciliation`) | **NOT STARTED** | يحتاج محرك تنفيذ حقيقي |
| `T-12` | منع الكتابة إلى Portals في V1 | **DONE & VERIFIED (Architecture)** | `is_read_only=True` افتراضيًا ولا يوجد adapter كتابة |
| `T-13` | طلب توقيع معاملة عبر TON Connect دون تجاوز المستخدم | **DEFERRED** | مشروع V1 يقتصر على ربط المحفظة وقراءة الرصيد دون إرسال معاملات |
| `T-14` | `Kill Switch` ومنع شراء جديد | **NOT STARTED** | لم يبدأ |
| `T-15` | تسجيل التعديلات في `Audit Log` | **DONE & VERIFIED** | مسجل لجميع عمليات المستخدمين والقواعد والمحافظ |
