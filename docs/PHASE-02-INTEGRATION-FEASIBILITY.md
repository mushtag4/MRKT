# تقرير دراسة الجدوى وإثبات التكامل — PHASE-02-INTEGRATION-FEASIBILITY

**المشروع:** MRKT — منصة اقتناص ومقارنة هدايا تيليجرام  
**المسار الجذري:** `D:\MRKT`  
**تاريخ التقرير:** 17 ديسمبر 2026  
**نطاق المرحلة:** دراسة الجدوى التقنية وإثبات المفهوم الآمن (POC) دون تنفيذ أي شراء حقيقي أو استخدام جلسات أو مفاتيح مستخدمين.

---

## 1. جدول التقييم المقارن للمصادر الأربعة

| البند | 1. MRKT (المصدر الأساسي) | 2. GiftSniper (مصدر بيانات احتياطي) | 3. Telegram (السوق الأصلي والهدايا) | 4. Keeper / TON Connect (المحفظة والتوقيع) |
|---|---|---|---|---|
| **حالة المصدر** | غير مثبت رسمياً للعموم؛ الوصول الرسمي يخضع لطلب وموافقة تقديرية من فريق MRKT | واجهة برمجية قائمة ومحميّة بمصادقة، دون توثيق عام مفتوح بالكامل للأسعار وحدود الطلبات | موثق رسمياً عبر مسارات منفصلة (Bot API وMTProto وTON) | موثق رسمياً ومفتوح المعايير للربط وطلب التوقيع غير الحفظي |
| **الوثائق الرسمية** | لا يوجد بوابة مطورين عامة موثقة للعموم (`tgmrkt.io`؛ قناة الإعلانات الرسمية تتناول الإيداع والسحب وتداول السلسلة فقط). المستودعات مثل `tgmrkt-api` و`amrkt` مجتمعية غير رسمية | موقع `giftsniper.com` وواجهة `/api/v1/floors` وخادم MCP `/api/mcp`؛ صفحة الوثائق/الرئيسية محمية (`403`) دون دليل عام مفتوح للخطط والحدود | `core.telegram.org/api/gifts`، `core.telegram.org/method/payments.getResaleStarGifts`، `core.telegram.org/bots/api` | `docs.ton.org` (TON Connect)، وقائمة المحافظ الرسمية `wallets-v2.json` |
| **طريقة المصادقة** | غير مثبتة رسمياً (الواجهات غير الرسمية تعتمد استخراج Bearer/Session من المتصفح وهذا مرفوض أمنياً) | مفتاح API / Bearer Token (`Authorization: Bearer <API_KEY>`) وفق اشتراك/خطة | **Bot API:** `Bot Token` \| **MTProto:** `api_id` + `api_hash` + جلسة مستخدم (`QR Login`) بموافقة المالك \| **TON RPC:** قراءة عامة أو مفتاح RPC | **TON Connect:** جلسة مشفرة عبر Bridge + إثبات ملكية `TON Proof` (توقيع من محفظة المستخدم دون إرسال المفاتيح) |
| **البيانات المتاحة** | نظرياً: العروض النشطة، الأسعار، العملة، السمات (`Collection`, `Model`, `Backdrop`, `Symbol`)؛ لكنها غير مثبتة عبر API رسمي بعد | أسعار الأرضية (`Floor Prices`) حسب `Collection/Model/Backdrop/Symbol`، بيانات مجمعة عبر الأسواق، سجل تاريخي | **Bot API:** كتالوج الهدايا المتاحة (`getAvailableGifts`) فقط \| **MTProto:** عروض إعادة البيع (`payments.getResaleStarGifts`) والسمات والأسعار بالـ `Stars`/`TON` \| **TON:** الأرصدة والمعاملات على السلسلة | العنوان العام (`public_address`)، الرصيد العام على الشبكة عبر TON RPC، حالة الاتصال، وإثبات الملكية |
| **العمليات المسموحة** | **القراءة والكتابة:** غير مسموحة إنتاجياً قبل الحصول على موافقة/توثيق رسمي من فريق MRKT | **قراءة فقط** كمصدر بيانات احتياطي/مقارنة (عند توفر مفتاح API رسمي) | **Bot API:** قراءة الكتالوج وإرسال هدايا قياسية \| **MTProto:** قراءة سوق إعادة البيع والشراء عبر `inputInvoiceStarGiftResale` وفق شروط Telegram | ربط المحفظة، قراءة الرصيد العام، وإرسال **طلب توقيع** يصل إلى تطبيق Keeper لموافقة المستخدم |
| **الاختبارات التي نُفذت فعلًا** | 1) فحص وصول عام إلى `https://tgmrkt.io/` دون مصادقة.<br>2) بناء `MrktAdapter` واختباره ببيانات Mock (`is_test_mock=True`) | 1) فحص `https://giftsniper.com/` و`https://giftsniper.com/api/v1/floors` دون مصادقة.<br>2) بناء `GiftSniperAdapter` واختباره ببيانات Mock | 1) فحص وثائق `core.telegram.org` (3 صفحات).<br>2) فحص `Bot API` برمز غير صالح (`getAvailableGifts`).<br>3) بناء `TelegramNativeAdapter` واختباره ببيانات Mock | 1) فحص `docs.ton.org`.<br>2) جلب وتحليل `wallets-v2.json` الرسمية.<br>3) فحص `toncenter.com/api/v2/getMasterchainInfo`.<br>4) اختبار `TonConnectWalletAdapter` ببيانات Mock |
| **النتائج والأخطاء** | - `tgmrkt.io`: أعاد `502 Bad Gateway` (`text/plain`).<br>- اختبار الـ Adapter: رفض المكالمات الحية غير المعتمدة (`IntegrationNotApprovedError`) ونجح تحليل Mock | - `giftsniper.com/`: أعاد `403` (`text/html`).<br>- `/api/v1/floors`: أعاد `401` (`application/json`) مما يثبت وجود Endpoint محمي بمصادقة.<br>- اختبار الـ Adapter: نجح مع Mock | - صفحات الوثائق الثلاث: `200 OK`.<br>- `Bot API`: أعاد `401 Unauthorized` JSON كما هو موثق.<br>- اختبار الـ Adapter: نجح تحليل Mock `resale` بـ `Decimal` | - `docs.ton.org`: `200 OK`.<br>- `wallets-v2.json`: `200 OK` (37 محفظة، منها `Keeper` و`Tonkeeper Pro`).<br>- `Toncenter`: `200 ok=True`.<br>- اختبار الـ Adapter: نجح مع Mock |
| **القيود والمخاطر** | - **نقطة حظر:** لا يوجد توثيق عام رسمي للشراء الآلي.<br>- الاعتماد على مستودعات GitHub المجتمعية يعرض النظام للحظر وتكسر الواجهة | - حماية WAF (`403`) على الموقع الرئيسي.<br>- حدود الطلبات (`Rate Limits`) وتفاصيل الباقات والتسعير غير معلنة للعموم دون حساب | - **Bot API** لا يقرأ سوق إعادة البيع.<br>- **MTProto** يخضع لقيود Rate Limits وسياسات مكافحة الإساءة؛ تجاوزها يعرض الحسابات للحظر | - **قيد حاسم:** TON Connect يتطلب موافقة المستخدم داخل المحفظة للتوقيع؛ **لا يدعم التوقيع الآلي غير التفاعلي (unattended) من Backend** دون تعريض المفاتيح (وهو مرفوض) |
| **المتطلبات التي نحتاج توفيرها** | 1) تواصل رسمي مع فريق MRKT للحصول على API Key وتوثيق رسمي وموافقة تجارية.<br>2) إثبات حدود الطلبات وآلية حجز/قفل العروض | 1) حساب ومفتاح API رسمي من GiftSniper.<br>2) توثيق رسمي لـ Rate Limits وWebSockets وصلاحية البيانات (TTL) | 1) `api_id` و`api_hash` من `my.telegram.org`.<br>2) موافقة ملاك الحسابات الخمسة واختبار `QR Login` على حساب تجريبي واحد أولاً.<br>3) قياس زمن التحديث وحدود الاستدعاء | 1) دمج `@tonconnect/ui` في واجهة Angular.<br>2) توفير `tonconnect-manifest.json` عام.<br>3) حسم مسار التمويل: هل الشراء يتم عبر رصيد السوق/Stars أم يتطلب توقيعاً يدوياً عبر Keeper؟ |
| **القرار** | **NEEDS APPROVAL** | **NEEDS APPROVAL** | **NEEDS APPROVAL** | **READY** (للربط غير الحفظي وطلب التوقيع التفاعلي) / **BLOCKED** (للتوقيع الآلي من Backend) |

---

## 2. تفاصيل الدراسة التقنية لكل مصدر

### 2.1 MRKT — المصدر الأساسي
- **الوضع الحالي:** لم يُثبت وجود بوابة API عامة ورسمية من فريق MRKT للشراء الآلي أو مراقبة العروض. الفحص الآمن لعنوان الويب العام `https://tgmrkt.io/` أعاد `502`.
- **المستودعات المجتمعية (`tgmrkt-api`, `amrkt`):** تُستخدم كمرجع بحثي فقط لفهم بنية البيانات المتوقعة (Collections, Floors, Listings)، لكنها تعتمد على عكس الهندسة أو استخراج توكن المتصفح، ولا يجوز اعتمادها كواجهة إنتاجية أو لتنفيذ عمليات مالية.
- **ما نحتاجه من MRKT:** واجهة قراءة العروض (`listings`) مع السمات الكاملة (`Collection`, `Model`, `Backdrop`, `Symbol`, `gift_number`)، ومعرّف العرض، والسعر والعملة، وحالة التوفر، وواجهة شراء رسمية مع استجابة واضحة للنجاح/الفشل/تغير السعر، إضافةً إلى معرفة آلية الرصيد وحدود الطلبات (`Rate Limits`).

### 2.2 GiftSniper — مصدر بيانات احتياطي
- **نتائج الفحص:** الموقع الرئيسي أعاد `403`، بينما أعادت نقطة `GET /api/v1/floors` استجابة `401` بصيغة JSON، ما يثبت وجود خادم API فعلي يفرض المصادقة.
- **الإمكانات الموثقة في المصادر العامة:** دعم تجميع أسعار الأرضية (`Floor Prices`) والبيانات التاريخية حسب السمات (`Collection`, `Model`, `Backdrop`, `Symbol`) عبر عدة أسواق، وذكر وجود خادم MCP (`/api/mcp`) وWebSockets/Webhooks في المراجع العامة.
- **النواقص:** لم نتمكن من التحقق دون حساب مدفوع/مصرح به من تفاصيل الخطط، حدود `Rate Limits` الدقيقة، أو اتفاقية SLA ومعدل تحديث البيانات (`Freshness`). لذا يُصنّف كمصدر مقارن احتياطي (`Read-Only`) بعد توفير مفتاح رسمي.

### 2.3 Telegram — فصل المسارات الرسمية الثلاثة
يجب عدم الخلط بين واجهات تيليجرام الثلاث:
1. **Telegram Bot API:** واجهة بوتات رسمية (`getAvailableGifts`, `sendGift`) تصلح فقط لقراءة كتالوج الهدايا القياسية وإرسالها، **ولا تدعم** قراءة عروض سوق إعادة البيع (`Resale Marketplace`).
2. **Telegram MTProto (User API):** المسار الرسمي الوحيد لقراءة سوق إعادة البيع عبر `payments.getResaleStarGifts` (مع الفرز والتصفية بالسمات) والشراء عبر `inputInvoiceStarGiftResale`. يتطلب `api_id` و`api_hash` وجلسة مستخدم مستقلة لكل حساب (`QR Login`) والالتزام الصارم بشروط Telegram API Terms of Service.
3. **TON Blockchain:** طبقة التسوية على السلسلة لنقل الملكية والعملات (`TON`)، وهي منفصلة عن رصيد `Telegram Stars` الداخلي.

### 2.4 Keeper / TON Connect — حدود الربط والتوقيع
- **آلية العمل:** يربط `TON Connect` واجهة الويب (`Angular`) بمحفظة `Keeper` عبر Bridge مشفر. يمكن للمنصة قراءة العنوان العام، والتحقق من الملكية عبر `TON Proof`، وقراءة الرصيد العام عبر `TON RPC` (`Toncenter` أعاد `200 ok=True`)، وإرسال طلب توقيع معاملة (`TransactionSignRequestDTO`).
- **حدود التوقيع:** التوقيع يتم حصراً داخل تطبيق محفظة المستخدم بموافقته الصريحة ولا يمكن أتمتته من Backend دون تخزين `Private Key` أو `Seed Phrase` (وهو محظور أمنياً في المشروع).

---

## 3. ما تم بناؤه واختباره في POC (الـ Backend)

تم إنشاء عقود مستقلة (Interfaces & Adapter Contracts) دون أي تكامل حي أو بيانات سوق مختلقة:
- عقود الأسواق: [`contracts.py`](file:///d:/MRKT/backend/app/modules/marketplaces/contracts.py) (`GiftIdentity`, `MarketListingDTO`, `PriceObservationDTO`, `MarketplaceReadAdapter`, `MarketplaceExecutionAdapter`) باستخدام `Decimal` حصراً.
- محولات الأسواق (هيكلية + تحليل استجابات Mock):
  - [`mrkt.py`](file:///d:/MRKT/backend/app/modules/marketplaces/adapters/mrkt.py)
  - [`giftsniper.py`](file:///d:/MRKT/backend/app/modules/marketplaces/adapters/giftsniper.py)
  - [`telegram_native.py`](file:///d:/MRKT/backend/app/modules/marketplaces/adapters/telegram_native.py)
- عقود المحفظة غير الحفظية:
  - [`contracts.py`](file:///d:/MRKT/backend/app/modules/wallets/contracts.py)
  - [`ton_connect.py`](file:///d:/MRKT/backend/app/modules/wallets/adapters/ton_connect.py)
- اختبارات الوحدة باستخدام بيانات Mock موضحة بوضوح (`is_test_mock=True`):
  - [`test_adapters_poc.py`](file:///d:/MRKT/backend/tests/test_adapters_poc.py)
- **نتيجة تشغيل `pytest -v`:** **`9 passed, 1 warning in 0.23s`** (تشمل اختباري الصحة من المرحلة الأولى + 7 اختبارات للعقود والـ Adapters).

---

## 4. التوصية المعمارية: دمج المصادر دون الارتباط بمصدر واحد

لضمان عدم ارتباط النظام بمصدر واحد (`MRKT` أو غيره) وحماية منطق القرار المالي:
1. **نمط Ports & Adapters (Hexagonal Architecture):**
   - يتعامل محرك المقارنة (`Price Aggregator`) ومحرك القواعد (`Rules Engine`) حصراً مع الواجهتين المجردتين `MarketplaceReadAdapter` و`MarketplaceExecutionAdapter` والكيانات الموحدة (`GiftIdentity`, `MarketListingDTO`, `PriceObservationDTO`).
2. **فصل القراءة عن التنفيذ:**
   - لا يملك أي مصدر قراءة احتياطي (مثل `GiftSniper` أو `Portals` في V1) واجهة `MarketplaceExecutionAdapter`، مما يمنع برمجياً إرسال أي طلب شراء لمصدر غير مصرح له.
3. **طبقة توحيد المواصفات والعملات (`Normalizer + FX Service`):**
   - توحيد أسماء `Collection/Model/Backdrop/Symbol` عبر جدول ربط (`Mapping Table`) قبل المقارنة، وحفظ الأسعار بعملتها الأصلية بصيغة `Decimal` مع `observed_at` و`Data Freshness TTL` (رفض أي قرار شراء إذا انتهت صلاحية البيانات).
4. **استراتيجية التعدد والاحتياط (`Multi-Source Failover`):**
   - يمكن تشغيل `TelegramNativeAdapter` و`GiftSniperAdapter` و`MrktAdapter` بالتوازي كـ Providers في `Price Aggregator`؛ وإذا تعطل مصدر أو تجاوز `Rate Limit` يتم عزله عبر `Circuit Breaker` دون إسقاط بقية المصادر، مع إيقاف القواعد التي تعتمد عليه كمرجع سعري وحيد (`Fail-Closed`).
5. **حدود المحفظة غير الحفظية (`Non-Custodial Boundary`):**
   - يقتصر `Backend` على قراءة الأرصدة العامة وبناء حمولة المعاملة غير الموقعة (`TransactionSignRequestDTO`)، بينما يبقى التوقيع في متصفح/محفظة المستخدم عبر `TON Connect` أو ضمن تدفقات الشراء الرسمية المعتمدة لكل سوق.
