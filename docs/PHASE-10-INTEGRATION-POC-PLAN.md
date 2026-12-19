# MRKT — Phase 10: Integration POC Plan (`Primary Integration Strategy & FX Provider POC`)

**تاريخ الإعداد:** `2026-12-18`  
**المرجع:** `DOC-01`–`DOC-04`, `DEC-10-01`–`DEC-10-05`, `PHASE-09-CORE-REQUIREMENTS-CLOSURE.md`  
**الحالة:** معتمد كخطة عمل — لا يشمل أي شراء حقيقي أو تحويلات TON أو استخدام واجهات غير رسمية.

---

## 1. المبدأ المعماري المعتمد (`DEC-10-01`)
- **`MRKT API` هو `Primary Integration`** والمحور الأساسي الذي يُبنى النظام حوله عبر طبقة معزولة `MRKT API Adapter` (`backend/app/modules/marketplaces/adapters/mrkt.py`).
- **`Telegram Native (MTProto)`** مصدر مساند مهم (لا يحل محل MRKT API).
- **`Portals Partners API`** مصدر مساند للقراءة والمقارنة فقط في V1 (لا تنفيذ شراء منه).
- **`FX Provider`** طبقة موثقة منفصلة لتوفير أسعار صرف `USD`, `SAR`, `YER` (وغيرها عند اعتمادها) دون أي أسعار ثابتة أو وهمية.
- **`Keeper / TON Connect`** مسار مستقل لربط المحافظ والتحقق من الملكية وقراءة الرصيد، منفصل تمامًا عن محافظ الشراء التشغيلية الخمس والخزينة الرئيسية (`DEC-10-05`).

```mermaid
flowchart TD
    subgraph External["External Integrations"]
        MRKT["MRKT API (PRIMARY INTEGRATION)\nStatus: BLOCKED - External Access"]
        TG["Telegram Native MTProto\n(Secondary Supporting)"]
        PT["Portals Partners API\n(Secondary Read-Only)"]
        FX["FX Provider\n(USD / SAR / YER)"]
        KC["Keeper / TON Connect\n(Independent Wallet Linking)"]
    end

    subgraph Adapters["Isolated Adapter Layer"]
        MA["MRKT API Adapter\nAuth / RateLimit / Retry / Pagination / Monitoring"]
        TA["Telegram Native Adapter"]
        PA["Portals Read-Only Adapter"]
        FXA["FX Rate Client\nDecimal / Timestamp / Source"]
    end

    subgraph Core["Core Business Logic"]
        NORM["Normalization Layer\n(Contracts & GiftIdentity)"]
        COMP["Cross-Market Comparison Engine\n(Floor & FX-aware Compare)"]
        OPP["Opportunity & Rule Engine\n(ROI / Discount / Budget / Kill Switch)"]
        EXEC["Execution Coordinator\n(Future — Post-POC & Approval)"]
    end

    subgraph Wallets["Operational Wallets (DEC-10-05)"]
        TR["Treasury Wallet\n(Deposit / Withdraw)"]
        BW["5 Independent Buy Wallets\n(Isolated Budgets)"]
    end

    MRKT --> MA
    TG --> TA
    PT --> PA
    FX --> FXA

    MA --> NORM
    TA --> NORM
    PA --> NORM

    NORM --> COMP
    FXA --> COMP
    COMP --> OPP
    FXA --> OPP
    OPP --> EXEC

    TR -. "Tracked Funding" .-> BW
    BW -. "Future Budget Binding" .-> EXEC
    KC -. "Separate Ownership & Balance Read" .-> OPP
```

---

## 2. المسارات الخمسة المستقلة للمرحلة العاشرة

### `P10.1` — MRKT API Feasibility (`الأولوية الأعلى`)
- التحقق من توفر توثيق رسمي وتفويض وصول لـ MRKT API.
- عزل جميع تفاصيل MRKT داخل `MrktAdapter` مع معالجة: `API Authentication`, `Rate Limits`, `Timeouts`, `Retries`, `Pagination`, `API Errors`, `Data Normalization`, `Data Freshness`, `Availability Monitoring`.
- الاحتفاظ بالمصدر الأصلي (`source_code = 'mrkt'`) ووقت الجلب (`observed_at`) لكل عرض وسعر وفرصة.
- **شرط صارم:** لا تُعد بيانات Mock أو Telegram أو Portals إثباتًا لعمل MRKT API. في غياب تفويض رسمي يُصنّف التكامل **`BLOCKED – EXTERNAL ACCESS REQUIRED`**.

### `P10.2` — FX Provider Comparison (`USD`, `SAR`, `YER`) — `DEC-10-06` & `DEC-10-07`
- **الحالة الحالية:** **`COMPARISON CONTINUES – FINAL PROVIDER NOT APPROVED`**.
- **قواعد `DEC-10-06` (معتمدة):**
  - دعم نوعين مستقلين للريال اليمني: **`OFFICIAL_RATE`** (السعر الرسمي) و**`MARKET_RATE`** (سعر السوق).
  - تحديد `rate_type` صراحةً في كل عملية مالية/تحويل؛ يُمنع الخلط أو الاستبدال التلقائي بين النوعين.
  - حفظ لقطة سعر الصرف وقت التنفيذ (دون إعادة حساب العمليات التاريخية بأحدث سعر) بالحقول:
    `rate_type`, `rate_value`, `base_currency`, `quote_currency`, `provider`, `quoted_at`, `fetched_at`, `transaction_reference`.
  - إيقاف العملية مع سبب واضح عند غياب نوع السعر المطلوب.
  - دعم إضافة أنواع أو مصادر أسعار مستقبلية دون كسر العمليات الحالية.
- **مهام المقارنة:** تقييم 5 مزودين موثقين على الأقل، وفصل نتائج الوثائق الرسمية عن نتائج POC الحي، وعدم تثبيت أي مزوّد نهائي قبل موافقة مالك المشروع.

### `P10.3` — Telegram Native (`MTProto`)
- مراجعة متطلبات `api_id`/`api_hash` وجلسة اختبار مصرح بها لإثبات `payments.getResaleStarGifts` (قراءة فقط).
- توثيق حدود الاستخدام والأخطاء دون إجراء أي شراء حقيقي.

### `P10.4` — Portals (`Read-Only`)
- التحقق من صلاحيات Partners API ومفتاح القراءة فقط لجمع بيانات المقارنة.
- عدم تفعيل أي عملية كتابة أو شراء في V1.

### `P10.5` — Keeper / TON Connect (`Staging HTTPS`)
- نشر بيئة Staging بنطاق HTTPS مطابق لـ `TONCONNECT_EXPECTED_DOMAIN`.
- اختبار ربط محفظة Tonkeeper حقيقية، عرض العنوان، والانفصال فقط — دون طلب توقيع معاملات مالية أو إرسال TON.
