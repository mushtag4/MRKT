# PROJECT IMPLEMENTATION STATUS MATRIX (Compared Strictly Against DOC-00 to DOC-04)

**تاريخ التدقيق:** `2026-12-19` | **المرجع التفصيلي:** [PROJECT_FORENSIC_AUDIT.md](file:///d:/MRKT/PROJECT_FORENSIC_AUDIT.md)  
**مقياس الحالات:** `REAL` | `PARTIAL` | `MOCK` | `HARDCODED` | `PLACEHOLDER` | `NOT IMPLEMENTED` | `BLOCKED` | `UNVERIFIED`  
**الأولويات:** `P0` يمنع عمل النظام الأساسي | `P1` أساسي للإصدار الأول | `P2` مهم | `P3` تحسين مستقبلي

---

## 1. المتطلبات الوظيفية (`FR-01` – `FR-30` — `DOC-02`)

| Requirement ID | Required Function | Current Status | Evidence | Gap | Priority |
|---|---|---|---|---|---|
| `FR-01` | إدارة قواعد الاقتناص (إنشاء/تعديل/إيقاف/استنساخ) | `REAL` (`SCOPE_ALIGNED` لـ V1) | `opportunities.py` (`POST`, `PATCH`, `POST /clone`), `rules/engine.py`, `OpportunitiesComponent` مرتبطة بـ `allowed_account_ids` بدون محافظ افتراضية | إغلاق كامل لتبعية `SimulatedWallet` / Anchor Wallet في V1 | `P1` |
| `FR-02` | اختيار Collection/Model/Backdrop/Symbol/رقم الهدية | `REAL` (`SCOPE_ALIGNED` لـ V1) | `BuyRule.gift_number` (Migration `d9a4c3e2b810`) + مطابقة `listing.gift_number` في `RuleEngineService._matches_rule_attributes` + حقل `gift_number` في `/opportunities` | مكتمل على مستوى القواعد والـ API والواجهة وقاعدة الاختبار | `P1` |
| `FR-03` | الاقتصار على الهدايا القابلة للتداول | `PARTIAL` | `marketplaces/contracts.py` (`resale_listing`) | غير مرتبط بأي سوق حقيقي بعد (بيانات Mock فقط) | `P1` |
| `FR-04` | تحديد سوق الشراء | `NOT IMPLEMENTED` | `BuyRule` لا يحتوي `buy_market` | يجب إضافة `buy_market` إلى النموذج وAPI وUI ومحرك القواعد | `P0` |
| `FR-05` | تحديد أسواق المقارنة (مع كون Portals قراءة فقط) | `NOT IMPLEMENTED` | `BuyRule` لا يحتوي `reference_markets` | لا اختيار لمصادر المقارنة داخل القاعدة؛ ولا توجد مصادر حية | `P1` |
| `FR-06` | مراقبة MRKT من تكامل موثق/مسموح | `BLOCKED` | `adapters/mrkt.py` (`NEEDS_APPROVAL`, `approved=False`) | لا يوجد API رسمي/تفويض مكتوب ولا جلب حي | `P0` |
| `FR-07` | مراقبة Telegram عبر MTProto (`payments.getResaleStarGifts`) | `REAL` (حساب اختباري واحد — `READY_FOR_FINAL_ACCEPTANCE`) | تم تنفيذ الشريحة الكاملة في Phase 1.3، ومعالجة `MEDIUM-01`/`MEDIUM-02`، وإغلاق `test_ingest_many_isolates_source_failure` بعزل `mock_iso_healthy` مع الحفاظ على قيد حماية المصادر الحية: `80/80` Backend و`77/77` Vitest و`ng build` ناجحة + تحقق تشغيلي حي على `@ki_g_19` (`Start -> Poll -> Reconnect -> Post-Reconnect Poll -> Stop -> Redis Unlock`) وبقاء `mrkt` دون تغيير (`b4d2e8f1c903`) — راجع [PHASE_01_3_REMEDIATION_REPORT.md](file:///d:/MRKT/PHASE_01_3_REMEDIATION_REPORT.md) و[PHASE_01_3_REMEDIATION_TESTS.md](file:///d:/MRKT/PHASE_01_3_REMEDIATION_TESTS.md) | بانتظار اعتماد صاحب المشروع الرسمي؛ لم يتوسع بعد إلى 5 حسابات (`FR-17`) أو الشراء التنفيذي (`execution/`) أو الترحيل لقاعدة `mrkt` الرئيسية | `P0` |
| `FR-08` | مراقبة Portals عبر Partners API (`GET` فقط) | `NOT IMPLEMENTED` | لا يوجد `adapters/portals.py` | غير منفذ أصلًا وينتظر مفتاح Partners API | `P1` |
| `FR-09` | مطابقة دقيقة للمواصفات (عدم خلط هديتين مختلفتين) | `PARTIAL` | `policies.py:is_complete_gift_identity`, `comparison_service.py` | يعمل على 4 سمات فقط؛ **`gift_number` غير مطابَق** وبيانات Mock فقط | `P1` |
| `FR-10` | تحديد أقل سعر عرض نشط (Floor) لكل مصدر مرجعي | `MOCK` (بيانات) / `PARTIAL` (كود) | `pricing/floor_service.py` | الكود يعمل بدقة لكن `12/12` صفًا في `mrkt` هي `is_test_mock=true` | `P0` |
| `FR-11` | سقف سعر الشراء (`Max Buy Price`) | `PARTIAL` | `rules/engine.py` (`REJECTED_PRICE_LIMIT`) | يعمل في **Dry-run فقط**؛ ينقصه سقف أدنى لمجموعة/مواصفات فرعية | `P1` |
| `FR-12` | نسبة الخصم الدنيا (`Min Discount %`) | `PARTIAL` | `rules/engine.py` (`REJECTED_DISCOUNT`) | يعمل في **Dry-run فقط** | `P1` |
| `FR-13` | هامش الربح الصافي (`Min ROI %`) بعد الرسوم والتكاليف | `PARTIAL` | `rules/engine.py` (`min_roi_pct`, `transaction_cost`, `conversion_cost`) | غير معروض في شاشة `/opportunities` ولم يُختبر على شراء حقيقي | `P1` |
| `FR-14` | إظهار مصدر السعر المرجعي واستبعاد العرض المرشح | `PARTIAL` | `comparison_service.py`, `DryRunOpportunity.reference_listing_id` | يعمل في Dry-run فقط (بيانات Mock) | `P1` |
| `FR-15` | حماية من تلاعب/قدم/نقص السعر المرجعي | `PARTIAL` | `rules/engine.py` (`REJECTED_STALE_DATA`, `INSUFFICIENT_DATA`) | لا يوجد كشف قفزات سعرية إحصائية (`outlier` — `T-06`) | `P1` |
| `FR-16` | تسجيل العملة الأصلية وتحويل `GRAM/Stars/TON` بسعر صرف موثق لمقارنة الأسعار فقط | `PARTIAL` (`SCOPE_ALIGNED`) | `pricing/fx.py` المفصول تماماً عن `fx_contracts.py` ومسارات `/fx/*` المعطلة | نظام `YER` وواجهة `/fx` أُخرجا من التشغيل الفعلي في V1؛ وتمرير `fx_rate` حيّ لـ `/pricing/compare` ينتظر مزوداً موثقاً للعملات الثلاث | `P0` |
| `FR-17` | دعم حسابات Telegram متعددة مستقلة | `REAL` (نموذج + API + UI) | `TelegramAccount` (`telegram_accounts`), `TelegramAccountService`, `/api/v1/telegram-accounts`, وشاشة `/telegram-accounts` | التوسع التشغيلي الحي لربط جلسات حسابات إضافية يعتمد على تسجيل دخول المستخدم المحلي | `P0` |
| `FR-18` | ربط حسابات Telegram عبر QR Login | `NOT IMPLEMENTED` | `TelegramAccount` يدعم تخزين الجلسة المشفرة محلياً | QR Login التفاعلي في الواجهة غير منفذ بعد | `P0` |
| `FR-19` | عزل ومنع تجاوز رصيد الحساب المختار (`Automatic Account Allocation`) | `REAL` (`SCOPE_ALIGNED` لـ V1) | `BuyRuleAccount`, `AccountAllocationService` (`SELECT ... FOR UPDATE`), `PurchaseExecutionService` | مختبر على PostgreSQL المعزول (`test_scope_alignment.py`, `test_phase_06_rules.py`, `test_phase09_core_requirements.py`) دون خلط أرصدة | `P0` |
| `FR-20` | الشراء المتزامن مع قفل يمنع التكرار | `REAL` (تنسيق + قفل) | `PurchaseRecord` (`uq_purchase_records_active_listing`) + `active_operation_lock` على `TelegramAccount` | التنفيذ الحي مقفل (`fail-closed`: `IntegrationNotApprovedError`) حتى توفر مسار شراء رسمي ومصرح به | `P0` |
| `FR-21` | إعادة التحقق قبل الشراء الحقيقي | `PARTIAL` | `PurchaseExecutionService` يفحص Kill Switch وحالة `ACTIVE` والرصيد والقفل قبل استدعاء `PurchaseExecutorProtocol` | ينتظر منفّذ شراء حقيقي مصرح به | `P0` |
| `FR-22` | تسجيل نتيجة كل محاولة شراء | `REAL` | جدول `purchase_records` + `GET /api/v1/purchases` + شاشة `/purchases` | مختبر بمنفّذ محقون في الاختبارات؛ التنفيذ الحي مقفل | `P0` |
| `FR-23` | تسوية النتيجة غير المؤكدة (`Reconciliation`) | `PARTIAL` | حالات `RECONCILIATION_REQUIRED` و`reconciled_at` في `PurchaseRecord` | آلية التسوية التلقائية الحية تُفعّل مع منفّذ الشراء المعتمد | `P0` |
| `FR-24` | نظام الإشعارات (نجاح/فشل/سقف/نفاد ميزانية/انقطاع) | `NOT IMPLEMENTED` | `modules/notifications/` (`1` سطر) | غير منفذ | `P1` |
| `FR-25` | المخزون (`GiftOwnership`) | `REAL` | جدول `gift_ownerships` + `GiftOwnershipService` + `GET /api/v1/ownerships` + شاشة `/purchases` | مكتمل على قاعدة الاختبار المعزولة | `P1` |
| `FR-26` | البيع اليدوي وتتبع إعادة البيع | `REAL` | `PATCH /api/v1/ownerships/{id}` (`SOLD_MANUAL` / `LISTED_MANUAL`) + شاشة `/purchases` | مكتمل في V1 (البيع التلقائي مستبعد من V1) | `P1` |
| `FR-27` | تنبيه ارتفاع القيمة | `NOT IMPLEMENTED` | `modules/notifications/` (`1` سطر) | غير منفذ | `P2` |
| `FR-28` | سجل تدقيق غير قابل للتعديل من المستخدم العادي | `REAL` | `modules/auth/audit.py`, `GET /audit-logs` | Backend حقيقي؛ **تغيب صفحة Angular لعرضه** | `P2` |
| `FR-29` | زر إيقاف طارئ شامل (`Kill Switch`) | `PARTIAL` | `SystemControlState`, `/kill-switch` UI (`P13-02`) | يوقف **Dry-run فقط** لأن محرك الشراء الحقيقي غير موجود | `P1` |
| `FR-30` | إعدادات السوق وحالة الاتصال وحدود الطلبات ووقت التحديث | `PARTIAL` (`REAL` لـ `telegram_native` في Phase 1.3) | شاشة `/telegram-monitoring` + `/api/v1/monitoring/telegram/{status,activity}` تعرض حالة الاتصال الفعلية، زمن الاستجابة، `FloodWait`، `TTL`، وتفاصيل الصفحات | باقي الأسواق (`MRKT`, `Portals`) ما زالت غير مفعلة | `P1` |

---

## 2. المتطلبات غير الوظيفية (`NFR-01` – `NFR-12` — `DOC-02`)

| Requirement ID | Required Function | Current Status | Evidence | Gap | Priority |
|---|---|---|---|---|---|
| `NFR-01` | تشفير جلسات MTProto ومفاتيح API وعدم وضع الأسرار بالمتصفح | `PARTIAL` | `telegram_session.py` (`PyNaCl SecretBox xsalsa20poly1305`) + `_REDACTED_KEYS` محدثة + `sanitize_error_message` | تشفير جلسة POC جاهز؛ لم تُبنَ بعد إدارة جلسات الحسابات الخمسة (`accounts/`) | `P0` |
| `NFR-02` | عدم تخزين Seed Phrase أو Private Key | `REAL` | `LinkedTonWallet`, `ton-connect.service.ts` | متحقق منه بالكامل | `P0` |
| `NFR-03` | صلاحيات دقيقة ومصادقة قوية وسجل تدقيق | `REAL` | `modules/auth/*`, `modules/users/*` | تغيب واجهة إدارة المستخدمين + حساب `ADMIN` غير موجود في `mrkt` | `P1` |
| `NFR-04` | إعادة المحاولة بتدرج زمني مع منع التكرار ومراعاة حدود API | `PARTIAL` (`REAL` لـ `telegram_native`) | `TelethonMtprotoTransport` + `TelegramMonitoringManager` (Backoff + `FloodWaitError` + `seen_listing_ids` + Single Worker Lock) | ينتظر تطبيقًا مماثلًا عند ربط `MRKT`/`Portals` | `P1` |
| `NFR-05` | قياس زمن الرصد والتحليل والتنفيذ لكل سوق | `PARTIAL` (`REAL` للرصد في `telegram_native`) | `TelegramPollCycle.duration_ms`، `avg_latency_ms`، و`TelegramPollPage.latency_ms` مقاسة ومخزنة حيًا | زمن التنفيذ الشرائي لم يُبنَ بعد | `P1` |
| `NFR-06` | الالتزام بشروط المنصات ومنع التحايل/Proxy | `REAL` (سياسة) | حظر الاستدعاءات غير المصرح بها | يلتزم برمجيًا بعدم استدعاء واجهات غير رسمية | `P0` |
| `NFR-07` | تخزين الأسعار مع المصدر والعملة ووقت الجلب والانتهاء | `REAL` (بنية) | `MarketListing`, `PriceObservation` | يعمل مع Mock فقط | `P1` |
| `NFR-08` | تخزين المبالغ بـ `Decimal` لا `Float` | `REAL` | `Numeric(18,9)` / `Numeric(24,9)` | متحقق في الكود وDB | `P0` |
| `NFR-09` | مراقبة صحة الموصلات والسيرفر وDB والتنبيه عند الانقطاع | `PARTIAL` | `/health`, `/monitoring` | لا يوجد تنبيه تلقائي عند الانقطاع ولا مراقبة لموصلات حية | `P1` |
| `NFR-10` | تصميم موصل مستقل لكل سوق | `REAL` (معماريًا) | `MarketplaceReadAdapter` | ينقصه `PortalsAdapter` والتنفيذ الحي | `P1` |
| `NFR-11` | نسخ احتياطي **مشفر** لـ DB والإعدادات | `PARTIAL` | `D:\MRKT_BACKUPS\*.dump` (يدوي) | النسخ يدوي وغير مجدول وغير مشفر | `P2` |
| `NFR-12` | تتبع كل قرار شراء من السعر المصدر إلى النتيجة | `PARTIAL` | `DryRunOpportunity` + `fx_transaction_links` | مقتصر على Dry-run فقط | `P1` |

---

## 3. اختبارات قبول `DOC-04` (`T-01` – `T-15`)

| Requirement ID | Required Function | Current Status | Evidence | Gap | Priority |
|---|---|---|---|---|---|
| `T-01` | مطابقة السمات الكاملة | `PARTIAL` | `test_phase_06_rules.py` | ينقصه `gift_number` + بيانات حية | `P1` |
| `T-02` | رفض فوق `Max Buy Price` | `MOCK` (Dry-run) | `REJECTED_PRICE_LIMIT` | غير مختبر على شراء حي | `P1` |
| `T-03` | رفض الخصم الأقل | `MOCK` (Dry-run) | `REJECTED_DISCOUNT` | غير مختبر على شراء حي | `P1` |
| `T-04` | رفض هامش الربح غير الكافي بعد الرسوم | `MOCK` (Dry-run) | `REJECTED_PROFIT`, `REJECTED_ROI` | غير مختبر على شراء حي | `P1` |
| `T-05` | التعامل مع البيانات القديمة | `MOCK` (Dry-run) | `REJECTED_STALE_DATA` | يعمل على Mock فقط | `P1` |
| `T-06` | تضخم/قفزة مرجعية (`outlier`) | `NOT IMPLEMENTED` | لا يوجد كود كشف شذوذ إحصائي | مطلوب لحماية رأس المال | `P1` |
| `T-07` | تغير السعر بين الرصد والشراء | `NOT IMPLEMENTED` | `execution/` فارغ | يتطلب Execution Coordinator | `P0` |
| `T-08` | اختفاء/بيع العرض قبل التنفيذ | `PARTIAL` (Dry-run) | `REJECTED_STALE_DATA` | يتطلب تحقق حي قبل الشراء | `P0` |
| `T-09` | منع تكرار شراء العرض من حسابين | `MOCK` (Dry-run) | `uq_dry_run_opps_approved_rule_listing` | لا توجد 5 حسابات ولا شراء حي | `P0` |
| `T-10` | منع تجاوز ميزانية الحساب | `MOCK` (Dry-run) | `SimulatedWallet` + `FOR UPDATE` | لا توجد محافظ/حسابات حية | `P0` |
| `T-11` | تسوية النتيجة غير المؤكدة (`Reconciliation`) | `NOT IMPLEMENTED` | `execution/` فارغ | غير منفذ | `P0` |
| `T-12` | منع الكتابة لـ `Portals` في V1 | `PLACEHOLDER` | لا يوجد `adapters/portals.py` | يُثبت عند بناء موصل Portals | `P1` |
| `T-13` | طلب توقيع معاملة عبر TON Connect | `UNVERIFIED` | `TonConnectWalletAdapter.build_sign_request` | غير مختبر حيًا على Keeper | `P2` |
| `T-14` | `Kill Switch` ومنع شراء جديد | `PARTIAL` | `test_phase09_core_requirements.py` + `P13-02` UI | يوقف Dry-run فقط (لا محرك شراء حي) | `P1` |
| `T-15` | تسجيل التعديلات في `AuditLog` | `REAL` | `SecurityAuditLog` | يعمل فعليًا | `P1` |

---

## 4. انحرافات النطاق الموثقة (خارج `DOC-01`/`DOC-02`)

| بند | الحالة الفعلية | التقييم | الإجراء الموصى به |
|---|---|---|---|
| **نظام `YER` (`SANA_A`/`ADEN`/`OLD_NOTES`/`NEW_NOTES`)** (`Phases 11–12`, `P13-01`) | `REMOVED_FROM_OPERATIONAL_V1` | فُصل `fx_router` من `api_v1_router`، وحُذفت واجهة وخدمات `/fx` في `scope-alignment-cleanup` | بقاء الجداول التاريخية معزولة دون حذف بانتظار موافقة DB المستقلة |
| **بنية `TON Connect` + المحافظ الداخلية / `TREASURY` Keeper** (`Phase 08`, `SimulatedWallet`) | `REMOVED_FROM_OPERATIONAL_V1` | فُصل `ton_wallets_router` ومسارات `/opportunities/wallets` وحُذفت واجهتا `/wallets` و`TREASURY`، واستُبدل ربط `BuyRule` داخلياً بمِرساة التوافق دون أرصدة افتراضية | إزالة FK `wallet_id` وجداولها في DB تنتظر موافقة Migration |
| **`GiftSniperAdapter`** (`adapters/giftsniper.py`) | `PLACEHOLDER` / `BLOCKED` | خارج نطاق V1 (`DOC-01`) | إبقاءه معطلاً أو أرشفته بقرار المالك |

---

## 5. حالة مسار `Telegram Native POC & Live Monitoring`

| المرحلة | الحالة | الدليل |
|---|---|---|
| **Phase 1 — POC البنية والتشفير** | `READY_FOR_LIVE_PROBE` | اجتياز `--check` واختبارات التشفير وMTProto |
| **Phase 1.2 — أول جلب حي + معالجة العزل وTTL** | `LIVE_FETCH_SUCCESS` | `PlushPepe-1885` (`14000 TON`) + `TTL=120s` + عزل اختبارات PostgreSQL |
| **Phase 1.3 — الشريحة الكاملة لمراقبة سوق Telegram (بعد معالجة `MEDIUM-01/02` وإغلاق الانحدار)** | **`READY_FOR_FINAL_ACCEPTANCE`** | [PHASE_01_3_REMEDIATION_REPORT.md](file:///d:/MRKT/PHASE_01_3_REMEDIATION_REPORT.md)، [PHASE_01_3_REMEDIATION_TESTS.md](file:///d:/MRKT/PHASE_01_3_REMEDIATION_TESTS.md)، [PHASE_01_3_DATABASE_SAFETY_AUDIT.md](file:///d:/MRKT/PHASE_01_3_DATABASE_SAFETY_AUDIT.md) *(محفوظة على `phase-01-telegram-native-poc` @ `d40b384`)* |
| **توحيد نطاق MRKT V1 وتنظيف الوثائق (`scope-alignment-cleanup`)** | **`SCOPE_CLEANUP_COMPLETE`** | [SCOPE_CLEANUP_FINAL_REVIEW.md](file:///d:/MRKT/SCOPE_CLEANUP_FINAL_REVIEW.md)، [SCOPE_ANCHOR_WALLET_AUDIT.md](file:///d:/MRKT/SCOPE_ANCHOR_WALLET_AUDIT.md)، [DOCUMENTATION_CLEANUP_REPORT.md](file:///d:/MRKT/DOCUMENTATION_CLEANUP_REPORT.md) *(حُذفت 40 وثيقة خارجة عن النطاق مع 0 روابط مكسورة؛ بانتظار موافقتك قبل Commit/Push أو Phase 1.4/Migration)* |
