# MRKT — Phase 11: Proposed FX Provider Architecture

**تاريخ الإعداد:** `2026-12-19`  
**المرحلة:** `Phase 11 — Architecture Proposal Only` (دون تعديل Backend أو إنشاء Migrations).  
**التوافق:** يبني على [fx.py](file:///d:/MRKT/backend/app/modules/pricing/fx.py) الحالي (`FxRateQuote`, `convert_currency_amount`, `FxConversionError`) ويلتزم التزامًا صارمًا بـ `DEC-10-06` و`DEC-10-07`.

---

## 1. المكونات المعمارية المقترحة
1. **`FX Provider Interface` (`Protocol`):** العقد الموحد الذي يلتزم به أي مزوّد، ويعيد:
   `base_currency`, `quote_currency`, `rate` (`Decimal`), `rate_type` (`OFFICIAL_RATE` | `MARKET_RATE`), `provider_id`, `quoted_at` (من المصدر)، `fetched_at` (وقت الاستلام)، `source_metadata` (مثل `region`: `ADEN_NEW` / `SANAA_OLD` أو `note_series`).
2. **`FX Provider Registry`:** سجل ديناميكي للمزودين المفعّلين والمصرّح لهم لكل `(currency_pair, rate_type)` دون ربط منطق الأعمال بمزوّد محدد.
3. **`FX Provider Adapter`:** محوّل معزول لكل مزوّد (يتعامل مع `Auth`, `Timeout`, `Retries`, `Rate Limits`, `Decimal JSON Parsing`).
4. **`FX Rate Service`:** نقطة الدخول الوحيدة لمنطق الأعمال (المقارنة، الفرص، `ROI`, المحاسبة).
5. **`FX Rate Validation`:** تحقق صارم قبل القبول أو التخزين.
6. **`FX Rate Cache`:** تخزين مؤقت في Redis **منفصل لكل `(rate_type, base, quote, region)`**.
7. **`FX Historical Snapshot`:** حفظ غير قابل للتغيير لسعر الصرف المرتبط بكل عملية مالية.
8. **`FX Source Health Monitoring`:** تسجيل حالة كل مزوّد، آخر نجاح، آخر فشل، ونسبة الأخطاء.

---

## 2. المخطط 1: `FX Provider Architecture`

```mermaid
flowchart TD
    subgraph Core["MRKT Core Business Logic"]
        CMP["CrossMarketComparisonService"]
        RULE["RuleEngineService (ROI / Cost / Dry-run)"]
        ACC["Future Ledger & Wallet Accounting"]
    end

    subgraph FXLayer["FX Subsystem (Proposed)"]
        SVC["FX Rate Service"]
        REG["FX Provider Registry"]
        VAL["FX Rate Validator (Decimal / Freshness / Type)"]
        CACHE["FX Rate Cache (Redis — per rate_type)"]
        SNAP["Historical FX Snapshot Store (PostgreSQL)"]
        MON["FX Source Health Monitor"]
    end

    subgraph Providers["Registered Adapters (Future Approval)"]
        P_OFF["Official Rate Adapter\n(e.g. Frankfurter / OXR / CBY Manual)"]
        P_MKT["Market Rate Adapter\n(e.g. Audited Manual / Local Partner)"]
    end

    CMP --> SVC
    RULE --> SVC
    ACC --> SVC

    SVC --> CACHE
    SVC --> REG
    REG --> P_OFF
    REG --> P_MKT
    P_OFF --> VAL
    P_MKT --> VAL
    VAL --> CACHE
    VAL --> SNAP
    P_OFF -.-> MON
    P_MKT -.-> MON
```

---

## 3. المخطط 2: `FX Rate Selection Flow`

```mermaid
flowchart TD
    A["Request: (base, quote, rate_type, region?)"] --> B{"base == quote?"}
    B -- Yes --> C["Return rate = 1 (Decimal), no FX call"]
    B -- No --> D{"rate_type explicitly provided?"}
    D -- No --> E["REJECT: FX_RATE_TYPE_REQUIRED"]
    D -- Yes --> F["Check Cache for exact key:\nfx:{rate_type}:{base}:{quote}:{region}"]
    F --> G{"Fresh cache hit?"}
    G -- Yes --> H["Return cached FxRateQuote"]
    G -- No --> I["Lookup allowed provider for EXACT rate_type"]
    I --> J{"Provider available & healthy?"}
    J -- No --> K["REJECT: FX_PROVIDER_UNAVAILABLE\n(NEVER fallback to other rate_type!)"]
    J -- Yes --> L["Fetch -> Validate -> Cache -> Return Quote"]
```

---

## 4. المخطط 3: `FX Rate Validation Flow`

```mermaid
flowchart TD
    A["Raw Provider Quote"] --> B{"base & quote supported\nand non-identical?"}
    B -- No --> R1["Reject: FX_PAIR_INVALID"]
    B -- Yes --> C{"rate_type matches requested\n(OFFICIAL_RATE / MARKET_RATE)?"}
    C -- No --> R2["Reject: FX_RATE_TYPE_MISMATCH"]
    C -- Yes --> D{"rate is Decimal & > 0?"}
    D -- No --> R3["Reject: FX_RATE_INVALID"]
    D -- Yes --> E{"provider_id & source non-empty?"}
    E -- No --> R4["Reject: FX_SOURCE_MISSING"]
    E -- Yes --> F{"quoted_at <= now + skew\nand age <= TTL(rate_type)?"}
    F -- No --> R5["Reject: FX_RATE_STALE / FUTURE"]
    F -- Yes --> G{"No conflicting duplicate\nquote from same source?"}
    G -- No --> R6["Reject: FX_QUOTE_CONFLICT"]
    G -- Yes --> OK["ACCEPT & Persist/Cache"]
```

---

## 5. المخطط 4: `Provider Failure Flow` (Fail-Closed)

```mermaid
flowchart TD
    A["Adapter Call"] --> B{"Failure Type?"}
    B -- "Timeout / Network Down" --> C["Mark provider degraded\nTry secondary SAME rate_type only"]
    B -- "Malformed / Invalid Rate" --> D["Reject quote, do NOT cache,\nlog warning (no secrets)"]
    B -- "Missing Currency / Type" --> E["Return FX_RATE_MISSING;\nstop conversion immediately"]
    B -- "Stale Timestamp" --> F["Return FX_RATE_STALE;\nstop conversion immediately"]
    C --> G{"Healthy same-type backup?"}
    G -- Yes --> H["Fetch & Validate backup"]
    G -- No --> I["FAIL CLOSED: Reject opportunity /\ntransaction with explicit reason"]
```

---

## 6. سياسة التخزين المؤقت (`TTL` المقترحة — ليست نهائية قبل Staging)
- **`OFFICIAL_RATE`:** `TTL` أطول نسبيًا (مقترح مبدئي: `3600s` إلى `21600s` للمصادر اليومية مثل البنوك المركزية؛ ويُراجع بعد قياس وقت التحديث الرسمي).
- **`MARKET_RATE`:** `TTL` أقصر بكثير (مقترح مبدئي: `300s` إلى `1800s` عند توفر مصدر حي، أو صلاحية يحددها `ADMIN` عند الإدخال اليدوي الموثّق) لأن سعر السوق يتغير بسرعة أكبر.
- **ملاحظة حاسمة:** يُمنع أن يتشارك `OFFICIAL_RATE` و`MARKET_RATE` نفس مفتاح Cache أو نفس TTL.
