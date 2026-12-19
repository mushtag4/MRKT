# MRKT — Phase 11: Historical FX Snapshot Data Model

**تاريخ الإعداد:** `2026-12-19`  
**الحالة:** تصميم بيانات مقترح فقط — **لا تُنشأ Migration في Phase 11.**

---

## 1. مقارنة خيارات التخزين

| المعيار | الخيار 1: تضمين اللقطة داخل جدول العملية فقط | الخيار 2: جدول `fx_rate_snapshots` مستقل فقط مع FK | **الخيار 3: النموذج الهجين (موصى به)** |
|---|---|---|---|
| **سلامة البيانات (`Immutability`)** | عالية (لا تتغير عند تغيّر جدول أسعار) | عالية بشرط منع `UPDATE`/`DELETE` على الصف | **ممتازة** (سجل أسعار `append-only` + حفظ `fx_rate_value`/`fx_rate_type` المنسوخ داخل العملية عند الضرورة) |
| **سهولة المراجعة والتدقيق** | متوسطة (مبعثرة بين عدة جداول عمليات) | ممتازة (سجل مركزي موحد) | **ممتازة** (استعلام واحد يعرض كل التحويلات + ربط مباشر بالعملية) |
| **الأداء** | سريع (دون Join) | يحتاج Join | سريع للقراءة التاريخية وللمراجعة |
| **التكرار** | مرتفع (لو استخدمت عدة عمليات نفس السعر) | منخفض | متوازن ومحسوب |
| **التوسع لأنواع/مصادر مستقبلية** | محدود (تعديل عدة جداول) | **ممتاز** | **ممتاز** |
| **حفظ السجلات التاريخية** | جيد | ممتاز | **ممتاز** |

### التوصية المعمارية
اعتماد **الخيار 2 أو 3 (الهجين)**: جدول مركزي غير قابل للتعديل (`fx_rate_snapshots` — `append-only`) يحتوي جميع الحقول المطلوبة في `DEC-10-06` (`rate_type`, `rate_value`, `base_currency`, `quote_currency`, `provider`, `quoted_at`, `fetched_at`, `source_metadata_json`) مع جدول ربط أو `transaction_reference`، وربط `dry_run_opportunities` / `purchase_attempts` (مستقبلًا) بمعرف `fx_snapshot_id` مع `ondelete="RESTRICT"`.

---

## 2. المخطط المقترح (`Historical FX Snapshot ERD`)

```mermaid
erDiagram
    FX_PROVIDERS ||--o{ FX_RATE_SNAPSHOTS : supplies
    FX_RATE_SNAPSHOTS ||--o{ DRY_RUN_OPPORTUNITIES : "used_by (optional)"
    FX_RATE_SNAPSHOTS ||--o{ FX_TRANSACTION_LINKS : references
    USERS ||--o{ FX_RATE_SNAPSHOTS : "recorded_by (if manual)"

    FX_PROVIDERS {
        bigint id PK
        varchar code UK
        varchar name
        varchar allowed_rate_type "OFFICIAL_RATE | MARKET_RATE | BOTH"
        boolean is_enabled
        boolean is_manual
        timestamptz created_at
    }

    FX_RATE_SNAPSHOTS {
        bigint id PK
        bigint provider_id FK
        varchar rate_type "OFFICIAL_RATE | MARKET_RATE | ..."
        varchar base_currency "USD | SAR | YER | TON | STARS | GRAM"
        varchar quote_currency
        numeric rate_value "Numeric(18, 9) > 0"
        varchar region "nullable: ADEN_NEW | SANAA_OLD"
        timestamptz quoted_at "timestamp from provider"
        timestamptz fetched_at "timestamp received by MRKT"
        bigint recorded_by_user_id FK "nullable"
        text metadata_json
        timestamptz created_at
    }

    FX_TRANSACTION_LINKS {
        bigint id PK
        bigint fx_snapshot_id FK
        varchar transaction_type "DRY_RUN | PURCHASE | TRANSFER | LEDGER"
        varchar transaction_reference "indexed reference ID"
        timestamptz linked_at
    }

    DRY_RUN_OPPORTUNITIES {
        bigint id PK
        bigint fx_snapshot_id FK "nullable (future)"
        numeric expected_net_profit
        numeric expected_roi_pct
        varchar decision
    }
```

---

## 3. القيود والفهارس المطلوبة (عند التنفيذ المستقبلي)
- `CHECK (rate_value > 0)`
- `CHECK (base_currency <> quote_currency)`
- `CHECK (rate_type IN ('OFFICIAL_RATE', 'MARKET_RATE'))` *(قابل للتوسع لاحقًا)*
- `FK ... ON DELETE RESTRICT` لمنع حذف أي لقطة سعر مرتبطة بعملية مالية أو فرصة.
- فهرس: `(rate_type, base_currency, quote_currency, region, quoted_at DESC)` للاسترجاع السريع.
- فهرس: `(transaction_type, transaction_reference)` على `fx_transaction_links` للتدقيق الفوري.
- **قاعدة `Immutability`:** لا يُعدَّل أي صف في `fx_rate_snapshots` بعد إنشائه؛ أي سعر جديد يُدرج كصف جديد.

---

## 4. ربط `FX` بالمتطلبات المالية في MRKT
- جميع الحسابات (`Purchase Price`, `Reference Price`, `Fees`, `Transaction Costs`, `Conversion Costs`, `Expected Net Profit`, `ROI %`) تستخدم **`Decimal` (`Numeric(18,9)`)** — لا `float` إطلاقًا.
- لا يُسمح باستخدام سعر صرف غير محدد النوع (`rate_type`) في حساب `ROI` أو تقييم الفرص (`RuleEngineService`).
- كل عملية تحويل مالي تُحفظ مرتبطةً بلقطة `FX_RATE_SNAPSHOT` التي استُخدمت لحظة القرار، ما يجعل إعادة التدقيق بعد أشهر أو سنوات دقيقة بنسبة 100%.
