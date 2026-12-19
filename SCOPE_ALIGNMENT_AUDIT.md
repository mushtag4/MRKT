# MRKT — Scope Alignment Audit (Phase A — Read-Only Inventory)

**التاريخ:** `2026-12-20`  
**الفرع:** `phase-01-telegram-native-poc`  
**المرحلة:** المرحلة A (جرد وتحليل فقط قبل أي تعديل على الكود)  
**المرجع المعتمد:** قرارات صاحب المشروع:
- **MRKT** هو السوق الأساسي المستهدف (قراءة/شراء فقط عند توفر تكامل رسمي ومسموح).
- **Telegram** مصدر للعروض المراقَبة، ويمكن الشراء منه مستقبلاً عند توفر مسار شراء حقيقي ومصرح به، مع التوزيع التلقائي على الحسابات المضافة وفق الرصيد الفعلي لكل حساب على حدة دون تجميع أرصدة.
- **Portals** مصدر إضافي لمقارنة الأسعار، قراءة فقط في V1.
- النظام منصة للمراقبة والاقتناص والشراء وتسجيل المشتريات (مع بيع يدوي في V1)، **وليس** محفظة مالية أو نظام إدارة أموال أو خزينة داخلية أو مكتب صرف عملات ورقية أو منصة بيع تلقائي.

---

## 1. ملخص التصنيف العام

| التصنيف | المعنى | العدد الإجمالي للعناصر المصنفة |
|---|---|---|
| **`IN_SCOPE`** | وظيفة مطلوبة ضمن النطاق المعتمد ويجب الإبقاء عليها | `18` مكوناً/شاشةً |
| **`OUT_OF_SCOPE`** | وظيفة خارجة عن النطاق المعتمد ويجب إخفاؤها/تعطيلها في الواجهات والقوائم دون حذف مدمر للبيانات | `6` مكونات/شاشات |
| **`SHARED_DEPENDENCY`** | عنصر مشترك يحمل وظيفة مطلوبة مرتبطة ببنية أو جداول خارجة عن النطاق ويحتاج معالجة حذرة دون كسر التبعيات | `5` مكونات/روابط |
| **`UNVERIFIED`** | تكامل سوق أو مسار تنفيذ لم يُثبت رسمياً/ميدانياً بعد | `5` تكاملات/مسارات |

---

## 2. جرد Backend (الوحدات، الخدمات، والـ APIs)

| المكون / المسار | التصنيف | التبعيات والحالة الفعلية في الكود | التوصية الآمنة للمرحلة B |
|---|---|---|---|
| **المصادقة والصلاحيات والتدقيق والصحة** (`api/v1/{auth,users,audit,health}.py`, `modules/auth/*`, `modules/users/*`) | `IN_SCOPE` | JWT + RBAC (`ADMIN`, `OPERATOR`, `ANALYST`, `VIEWER`) + `security_audit_logs` + `/health`. لا ترتبط بأي وظيفة مالية مستبعدة. | الإبقاء الكامل دون تعديل. |
| **نواة الهدايا والإدراجات والاستقبال** (`modules/gifts/models.py`, `modules/listings/{models,query_service,repository}.py`, `api/v1/listings.py`, `modules/marketplaces/{contracts,models,ingestion,policies,monitoring_service}.py`, `api/v1/monitoring.py`) | `IN_SCOPE` | `GiftCollection`, `GiftIdentityModel` (تحتوي `gift_number` اختيارياً)، `MarketListing`, `MarketDataSource`, `IngestionRun`، تصنيف `LIVE`/`STALE`/`MOCK`/`FAILED`، وحماية عزل Mock. | الإبقاء الكامل؛ ملاحظة مستقبلية: ربط `gift_number` في `BuyRule` والمقارنة ضمن مراحل لاحقة لا في Phase B. |
| **مراقبة Telegram الحية — Phase 1.3** (`adapters/telegram_{mtproto,native,session}.py`, `telegram_monitor.py`, `api/v1/telegram_monitoring.py`) | `IN_SCOPE` | مراقبة حية بقراءة فقط لحساب اختباري واحد (`payments.getResaleStarGifts`) + Redis Lua lock + DB CAS + Start/Stop/Reconnect. | الإبقاء الكامل دون المساس بنتائج أو كود Phase 1.3. |
| **خدمة أقل الأسعار والمقارنة وتاريخ الأسعار** (`modules/pricing/{floor_service,comparison_service,history_service}.py`, `modules/pricing/models.py:PriceObservation`, `api/v1/pricing.py`) | `IN_SCOPE` | تحسب Floors وتنفذ `CrossMarketComparisonService` وتسجل `PriceObservation`. تعتمد فقط على `modules/pricing/fx.py` (`FxRateQuote`). | الإبقاء الكامل. |
| **إيقاف الطوارئ العام (`Kill Switch`)** (`SystemControlState` في `modules/rules/models.py`, `/opportunities/kill-switch` في `api/v1/opportunities.py`) | `SHARED_DEPENDENCY` | ميزة مطلوبة (`IN_SCOPE`) لكنها موضوعة حالياً داخل `rules/models.py` و`api/v1/opportunities.py` وتتحكم في `DryRunOpportunity` (`REJECTED_KILL_SWITCH`). | الإبقاء الكامل مع استمرار ظهورها في القائمة وحماية تفعيلها بالصلاحيات. |
| **قواعد الاقتناص وتقييم الفرص** (`BuyRule`, `DryRunOpportunity`, `RuleEngineService` في `modules/rules/{models,engine}.py`, `api/v1/opportunities.py`) | `SHARED_DEPENDENCY` | القواعد (المجموعة/الموديل/الخلفية/الرمز، `max_buy_price`, `min_discount_pct`, `min_roi_pct`, `transaction_cost`, `conversion_cost`, `require_known_fees`) مطلوبة (`IN_SCOPE`)، **لكن** جدولي `buy_rules` و`dry_run_opportunities` يحملان `ForeignKey("simulated_wallets.id", ondelete="RESTRICT")` غير قابل للـ `NULL`، كما يقرأ `RuleEngineService` جدول `SimulatedWallet` و`FxTransactionLink`. | **حظر الحذف المباشر لـ `simulated_wallets`** في المرحلة B؛ الإبقاء على `BuyRule` والتقييم مع فصل/إخفاء إنشاء المحافظ الافتراضية وأدوار `TREASURY` من واجهة التشغيل المعتمدة، وتهيئة مسار افتراضي آمن داخلي أو تجميد إنشاء المحافظ الجديدة. |
| **المحافظ الافتراضية و`TREASURY` / `BUY_WALLET`** (`SimulatedWallet` في `modules/wallets/models.py`, مسارات `/opportunities/wallets` في `api/v1/opportunities.py`) | `OUT_OF_SCOPE` *(تبعية DB لـ `SHARED_DEPENDENCY`)* | جدول `simulated_wallets` (`role IN ('BUY_WALLET', 'TREASURY')`, `max_budget`, `spent_dry_run`). يُمثّل مفهوم Treasury Keeper / المحافظ الافتراضية والميزانيات الموحدة الخارجة عن النطاق. مرتبط بـ FK `RESTRICT` من `buy_rules` و`dry_run_opportunities`. | عدم حذف الجدول أو Migration أو كسر اختبارات `Phase 06`/`09`؛ إخفاء خيار `TREASURY` وإدارة المحافظ الافتراضية من واجهة المستخدم، أو تعطيل إنشاء محافظ `TREASURY` جديدة من الواجهة مع توثيق التبعية. |
| **محافظ TON Connect و`LinkedTonWallet`** (`api/v1/ton_wallets.py`, `modules/wallets/{linking_service,balance_service,rate_limit,adapters/ton_connect.py,ton_proof/*}`, `LinkedTonWallet` في `modules/wallets/models.py`) | `OUT_OF_SCOPE` | إدارة وتوثيق محافظ TON خارجية عبر TON Connect (`POST /wallets/ton/challenge`, `/verify`, `/unlink`, `/balance`). لا تخدم حسابات Telegram ولا تنفيذ شراء MRKT/Telegram في المسار المعتمد ("ليس محفظة مالية أو نظام إدارة أموال"). ملف `wallets/models.py` مشترك أيضاً مع `SimulatedWallet`. | إخفاء صفحة `/wallets` من القائمة الجانبية وتوجيه/حماية المسار في الواجهة، مع إبقاء الجدول `linked_ton_wallets` والـ API دون حذف مدمر، وتوضيح إمكانية إعادة تفعيل مسار API فقط أو تعطيله بقرار مستقل. |
| **تحويل العملات الأساسية (`TON`/`STARS`/`GRAM`)** (`modules/pricing/fx.py`: `FxRateQuote`, `convert_currency_amount`) | `SHARED_DEPENDENCY` | تستخدمها `comparison_service.py` و`rules/engine.py` لمنع خلط `TON`/`STARS`/`GRAM` أو تحويلها دون سعر صرف موثق. | الإبقاء الكامل وعدم المساس بها. |
| **نظام صرف العملات الورقية (`YER`/`USD`/`SAR` — Phase 11/12)** (`modules/pricing/{fx_contracts,fx_service,fx_registry,fx_cache,fx_health}.py`, `FxRateSnapshot`, `FxTransactionLink` في `pricing/models.py`, `api/v1/fx.py`) | `OUT_OF_SCOPE` | يدير أسعار `OFFICIAL_RATE` و`MARKET_RATE` لعملات `USD/SAR/YER` (`SANA_A`/`ADEN`, `OLD_NOTES`/`NEW_NOTES`) وإدخال يدوي `manual_audited`. خارج النطاق ("تحويل العملات داخل النظام" و"المحاسبة المالية الداخلية"). `RuleEngineService` يستورد `FxTransactionLink` فقط لربط اختياري لـ `DRY_RUN` دون الاعتماد على `YER`. | إخفاء صفحة `/fx` من القائمة الجانبية ومنع الوصول التشغيلي لها في الواجهة، مع الإبقاء على الجداول والملفات دون حذف للحفاظ على سلامة الـ Migrations والانحدار. |
| **المحاكاة المنضبطة (`mock_alpha`, `mock_beta`)** (`modules/marketplaces/simulation.py`) | `SHARED_DEPENDENCY` | بيانات `is_test_mock=True` لاختبارات التطوير والمقارنة العابرة فقط (`allow_mock=False` افتراضياً). | الإبقاء لاختبارات التطوير فقط مع بقائها معزولة تماماً عن بيانات `LIVE`. |
| **الحزم الفارغة المخططة للمسار المعتمد** (`modules/accounts/__init__.py`, `modules/execution/__init__.py`, `modules/ledger/__init__.py`, `modules/notifications/__init__.py`) | `IN_SCOPE` *(غير منفذة بعد — Stubs بسطر واحد)* | تمثل حسابات Telegram المتعددة، التنفيذ الذري مع التوزيع التلقائي للحسابات، سجل المشتريات/البيع اليدوي، والتنبيهات. | تُبقى كحزم جاهزة للمراحل القادمة بعد موافقة صاحب المشروع (لا يبدأ تنفيذ Phase 1.4 الآن). |

---

## 3. جرد Frontend (القائمة الجانبية، المسارات، والشاشات)

| المسار / الشاشة (`app.routes.ts` / `app.ts`) | التصنيف | الوصف الحالي في الكود | الإجراء الموصى به في المرحلة B |
|---|---|---|---|
| `/dashboard` (`DashboardComponent`) | `IN_SCOPE` | نظرة عامة على الإدراجات المؤهلة والمصادر والحالة الصحية. | الإبقاء مع التأكد من تحديث التسميات/الروابط لتنسجم مع النطاق المعتمد. |
| `/listings` (`ListingsComponent`) | `IN_SCOPE` | عرض العروض النشطة والتاريخية وفلاتر السمات والحداثة. | الإبقاء. |
| `/floors` (`FloorsComponent`) | `IN_SCOPE` | حساب أقل أسعار العرض حسب المجموعة/السمات/المصدر/العملة. | الإبقاء. |
| `/comparison` (`ComparisonComponent`) | `IN_SCOPE` | المقارنة العابرة للأسواق بين العرض المرشح والمصادر المرجعية. | الإبقاء. |
| `/history` (`HistoryComponent`) | `IN_SCOPE` | سجل تغيّر الأسعار التاريخي (`PriceObservation`). | الإبقاء. |
| `/monitoring` (`MonitoringComponent`) | `IN_SCOPE` | حالة مصادر السوق، سياسات `TTL`، وسجل `Ingestion Runs`. | الإبقاء. |
| `/telegram-monitoring` (`TelegramMonitoringComponent`) | `IN_SCOPE` | مراقبة سوق Telegram الحية (`Start`/`Stop`/`Reconnect` + جدول العروض + `Activity Log`). | الإبقاء الكامل دون كسر أي اختبار. |
| `/opportunities` (`OpportunitiesComponent`) | `SHARED_DEPENDENCY` | يجمع **`BuyRule` وتقييم الفرص (مطلوب)** مع **قسم إنشاء وعرض `SimulatedWallet` ودور `TREASURY` و`BUY_WALLET` (خارج النطاق)**. | إخفاء قسم إنشاء/إدارة `المحافظ الافتراضية` ودور `TREASURY` من واجهة التشغيل، وحصر الشاشة في إعداد قواعد الاقتناص ومراجعة تقييمات الفرص مع توضيح حالة الارتباط الآمن. |
| `/wallets` (`WalletsComponent`) | `OUT_OF_SCOPE` | إدارة ربط محافظ TON Connect وقراءة أرصدة محافظ خارجية. | **إخفاء من القائمة الجانبية** وتعطيل المسار/تحويله بأمان مع عدم حذف الملفات أو الجداول. |
| `/fx` (`FxComponent`) | `OUT_OF_SCOPE` | إدارة أسعار الصرف اليدوية/الرسمية (`YER/USD/SAR`, `صنعاء/عدن`, `قديم/جديد`). | **إخفاء من القائمة الجانبية** وتعطيل المسار/تحويله بأمان مع عدم حذف الملفات أو الجداول. |
| `/kill-switch` (`KillSwitchComponent`) | `IN_SCOPE` | تفعيل/إيقاف `SystemControlState` (`Global Kill Switch`). | الإبقاء (مع تحديث نص النطاق إذا لزم ليعكس مسار المنصة المعتمد). |
| `/settings` (`SettingsComponent`) | `IN_SCOPE` | تفضيلات العرض المحلية فقط (`apiBaseUrl`, `pageSize`, `includeMock`, `includeStale`). | الإبقاء. |
| `/login` (`LoginComponent`) | `IN_SCOPE` | تسجيل الدخول عبر JWT. | الإبقاء. |

---

## 4. جرد التكاملات غير المثبتة (`UNVERIFIED`)

| التكامل / المسار | التصنيف | السبب الدقيق من الكود | القيد المُلزم |
|---|---|---|---|
| **سوق MRKT (`MrktAdapter` في `adapters/mrkt.py`)** | `UNVERIFIED` | `integration_status = NEEDS_APPROVAL`, `approved = False`. لا يوجد API رسمي معتمد أو تفويض موثق للقراءة الحية أو الشراء. | يُمنع الافتراض بوجود API شراء رسمي أو استخدام Scraping غير مصرح به. |
| **سوق Portals (`portals`)** | `UNVERIFIED` | لا يوجد أي Adapter منفذ في `backend/app/modules/marketplaces/adapters/`، ولا يوجد مفتاح Partners API موثق. | قراءة فقط في V1 (مقارنة أسعار) عند توفر تكامل رسمي، وممنوع جعله سوق شراء في V1. |
| **مجمع GiftSniper (`GiftSniperAdapter` في `adapters/giftsniper.py`)** | `UNVERIFIED` | `integration_status = NEEDS_APPROVAL`، يتطلب API key واشتراكاً غير متوفرين. | يبقى معطلاً عن الاتصال الحي حتى يتوفر تفويض/مفتاح رسمي. |
| **الشراء الحقيقي عبر Telegram MTProto** | `UNVERIFIED` | التوثيق والكود الحاليان في `telegram_mtproto.py` للقراءة فقط (`payments.getResaleStarGifts`). مسار الشراء الفعلي عبر Telegram، شروط الرسوم، وفحص الرصيد/الهدايا المملوكة لكل حساب لم يُنفذ أو يُتحقق منه تشغيلياً بعد. | عدم تنفيذ أي شراء حقيقي أو افتراض توفر آلية شراء دون فحص وتفويض في مرحلة لاحقة. |
| **إخفاء/تعطيل المسارات الخارجة عن النطاق في API** | `UNVERIFIED` *(يحتاج قرار التنفيذ في المرحلة B)* | مسارات `/api/v1/fx/*`, `/api/v1/wallets/ton/*`, `/api/v1/opportunities/wallets` قد تملك اختبارات مستقلة (`test_phase12_*`, `test_ton_*`, `test_phase_06_rules.py`). | في المرحلة B: الإخفاء والتعطيل يبدآن من الواجهات والقوائم والمسارات التشغيلية؛ أما تعطيل endpoints خلفية بـ feature flag (مثلاً `404/410` في التشغيل الافتراضي مع بقائها قابلة للاختبار أو حجب واجهتها) فسيوثق بدقة قبل/أثناء التنفيذ دون كسر الخدمات الأساسية. |

---

## 5. خريطة التبعيات الحرجة قبل الانتقال إلى المرحلة B

1. **`BuyRule` / `DryRunOpportunity` $\leftarrow$ `SimulatedWallet` (`ondelete="RESTRICT"`):**
   - كل سجل في `buy_rules` و`dry_run_opportunities` يفرض `wallet_id NOT NULL`.
   - لذلك **يُمنع حذف جدول `simulated_wallets`** أو كسر `wallet_id` في المرحلة B دون Migration مخطط لها في مرحلة مستقبلية (بعد بناء `TelegramAccount`).
   - الإجراء الآمن في المرحلة B: إخفاء `TREASURY` وإدارة المحافظ الافتراضية من الواجهة (`OpportunitiesComponent`)، وإلزام إنشاء القواعد باستخدام معرف ربط تقني داخلي أو حجب اختيار `TREASURY`، دون المساس بالجدول أو كسر `RuleEngineService`.
2. **`ComparisonService` / `RuleEngineService` $\leftarrow$ `pricing/fx.py`:**
   - خدمات المقارنة وتقييم الفرص تعتمد على `FxRateQuote` و`convert_currency_amount` في `pricing/fx.py` فقط لتحويل `TON/STARS/GRAM`.
   - ملفات Phase 12 الخاصة بـ `YER` (`fx_service.py`, `fx_contracts.py`, `api/v1/fx.py`, `FxComponent`) منفصلة عن `comparison_service.py`؛ لذا يمكن إخفاء `/fx` في الواجهة (وتعطيلها تشغيلياً إذا رُفع علم التفعيل) دون التأثير على `pricing/fx.py`.
3. **`wallets/models.py` يحتوي نموذجين معاً:**
   - يضم `SimulatedWallet` (المرتبط بـ `BuyRule`) و`LinkedTonWallet` (الخاص بـ TON Connect). لا يجوز حذف الملف.

---

## 6. جاهزية الانتقال إلى المرحلة B

- اكتمل جرد المرحلة A دون أي تعديل على ملفات الكود أو قواعد البيانات أو جلسات Telegram.
- **ننتظر مراجعتك واعتمادك لنتائج الجرد أعلاه** قبل بدء المرحلة B (توحيد القوائم والواجهات وإخفاء الوظائف الخارجة عن النطاق وتنفيذ المرحلة C والاختبارات).
