# MRKT — Phase 12: Database & Migration Plan (No Migration Created)

- **Migration Dependency:** `down_revision = "a91c2e4b7d01"` (الـ head الحالي).
- **مبدأ الأمان:** لا تُنشأ أي Migration فعلية في هذه المهمة؛ تُنفّذ فقط في Task `P12-T1` **بعد إكمال `P12-T2` (Contract Freeze)** وتصريح التنفيذ الصريح من المالك.
- **ملاحظة القرارات المعتمدة (`DEC-12-01..03`):**
  - **لا يُضاف قيد `CHECK (created_by <> approved_by)`** لأن `DEC-12-01` اعتمد `Dual-Control = NO`.
  - **`currency_variant` يظل `NULL` (اختياري)** وفق `DEC-12-02` مع عدم الاستنتاج التلقائي.
  - **`expires_at` مستقل تمامًا عن Cache TTL** (`OFFICIAL_RATE: 900s`, `MARKET_RATE: 60s` وفق `DEC-12-03`).

## 1. جدول `fx_rate_snapshots`
| الحقل | النوع المقترح | القيود / السبب |
|---|---|---|
| `id` | `BigInteger PK` | معرف فريد |
| `rate_type` | `String(32) NOT NULL` | `CHECK IN ('OFFICIAL_RATE', 'MARKET_RATE')` (فصل `DEC-10-06`) |
| `rate_value` | `Numeric(18, 9) NOT NULL` | `CHECK (rate_value > 0)` (دقة مالية دون float) |
| `base_currency` | `String(16) NOT NULL` | العملة الأساسية |
| `quote_currency` | `String(16) NOT NULL` | `CHECK (base_currency <> quote_currency)` |
| `region` | `String(32) NULL` | `SANA_A` / `ADEN` (إلزامي لـ `YER` + `MARKET_RATE` عبر CHECK) |
| `currency_variant` | `String(32) NULL` | `OLD_NOTES` / `NEW_NOTES` (اختياري وفق `DEC-12-02`، `NULL` عند عدم التحديد، لا يُستنتج تلقائيًا) |
| `provider` | `String(64) NOT NULL` | اسم المزود أو `manual_audited` |
| `source_reference` | `Text NULL` | دليل مرجعي / رابط / رقم نشرة (إلزامي لليدوي) |
| `quoted_at` | `DateTime(timezone=True) NOT NULL` | وقت نشر السعر من المصدر |
| `fetched_at` | `DateTime(timezone=True) NOT NULL` | وقت استلام/إدخال السعر في MRKT |
| `effective_from` | `DateTime(timezone=True) NOT NULL` | بداية سريان السعر |
| `expires_at` | `DateTime(timezone=True) NULL` | `CHECK (expires_at IS NULL OR expires_at > effective_from)` (صلاحية السعر — منفصلة عن Cache TTL) |
| `status` | `String(24) NOT NULL` | `PENDING`, `APPROVED`, `ACTIVE`, `REJECTED`, `EXPIRED`, `SUPERSEDED` |
| `created_by` | `BigInteger FK(users.id) NULL` | `ON DELETE RESTRICT` |
| `approved_by` | `BigInteger FK(users.id) NULL` | `ON DELETE RESTRICT` (يُسمح بمساواة `created_by` وفق `DEC-12-01`) |
| `created_at` | `DateTime(timezone=True) NOT NULL` | وقت إنشاء السجل |

## 2. جدول `fx_transaction_links`
| الحقل | النوع المقترح | القيود / السبب |
|---|---|---|
| `id` | `BigInteger PK` | معرف فريد |
| `snapshot_id` | `BigInteger FK(fx_rate_snapshots.id) NOT NULL` | `ON DELETE RESTRICT` (منع حذف لقطة مستخدمة) |
| `transaction_id` | `BigInteger NOT NULL` | معرف المعاملة/الفرصة |
| `transaction_type` | `String(32) NOT NULL` | `DRY_RUN`, `PURCHASE`, `TRANSFER`, `LEDGER` |
| `purpose` | `String(32) NOT NULL` | `COMPARISON`, `COST`, `ROI`, `SETTLEMENT` |
| `linked_at` | `DateTime(timezone=True) NOT NULL` | وقت الربط |

- **Unique Index:** `UNIQUE (transaction_type, transaction_id, purpose)` لمنع ربط متعارض مكرر لنفس الغرض.
- **مخاطر قاعدة البيانات والتحقق:**
  - احتمال تداخل فترتي `ACTIVE` لنفس `(rate_type, base_currency, quote_currency, region, currency_variant)` مع `NULL` في `currency_variant` (يُعالج باستخدام `COALESCE(currency_variant, '')` في فهرس/استعلام منع التعارض).
  - منع `UPDATE`/`DELETE` على أي `Snapshot` مرتبط في `fx_transaction_links` (`ON DELETE RESTRICT` + فحص طبقة الخدمة).
- **Upgrade / Downgrade Strategy:**
  - `upgrade()`: إنشاء `fx_rate_snapshots` ثم `fx_transaction_links` والفهارس.
  - `downgrade()`: حذف `fx_transaction_links` ثم `fx_rate_snapshots`.
  - التحقق الإلزامي في قاعدة اختبار معزولة (`upgrade head` → `downgrade a91c2e4b7d01` → `upgrade head`).
