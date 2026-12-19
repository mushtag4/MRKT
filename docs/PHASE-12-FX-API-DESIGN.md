# MRKT — Phase 12: Proposed FX API Design (Not Implemented)

جميع المسارات مقترحة تحت `/api/v1/fx` وتستخدم `Bearer JWT` + `require_roles(...)` + `ConfigDict(extra="forbid")` + `AuditService.log_event(...)`.

| Method | Endpoint | الهدف | الصلاحية | Audit Action |
|---|---|---|---|---|
| `POST` | `/api/v1/fx/market-rates` | إدخال سعر سوق يدوي (`PENDING`) مع `base_currency`, `quote_currency`, `rate_value`, `region` (`SANA_A`/`ADEN`), **`currency_variant` اختياري** (`OLD_NOTES`/`NEW_NOTES` عند معرفته — يُمنع الاستنتاج التلقائي)، `source_reference`, `effective_from`, `expires_at` | `ADMIN`, `OPERATOR` | `FX_MARKET_RATE_SUBMITTED` |
| `POST` | `/api/v1/fx/market-rates/{snapshot_id}/approve` | اعتماد سعر يدوي وفق RBAC مع تسجيل إلزامي في `AuditLog`. بناءً على `DEC-12-01` (`Dual-Control = NO`) يُسمح لنفس المستخدم المخوّل بإدخال السعر واعتماده. | `ADMIN` | `FX_MARKET_RATE_APPROVED` |
| `POST` | `/api/v1/fx/market-rates/{snapshot_id}/reject` | رفض سعر معلق مع سبب | `ADMIN` | `FX_MARKET_RATE_REJECTED` |
| `GET` | `/api/v1/fx/rates/active` | جلب السعر النشط حاليًا حسب `rate_type`, `base`, `quote`, `region?`, `currency_variant?` (يرجع `404`/`422` عند غياب المنطقة المطلوبة أو طلب `currency_variant` محدد غير متوفر — لا fallback ولا تخمين) | `ADMIN`, `OPERATOR`, `ANALYST` | — |
| `GET` | `/api/v1/fx/snapshots` | استعراض سجل `fx_rate_snapshots` التاريخي مع فلاتر | `ADMIN`, `OPERATOR`, `ANALYST` | — |
| `GET` | `/api/v1/fx/transactions/{tx_type}/{tx_ref}` | استعراض لقطات السعر المرتبطة بمعاملة عبر `fx_transaction_links` | `ADMIN`, `OPERATOR`, `ANALYST` | — |
| `GET` | `/api/v1/fx/providers/health` | حالة مزودي FX المسجلين (لا يعرض `HEALTHY` لمجرد وجود Adapter) | `ADMIN`, `OPERATOR`, `ANALYST` | — |

### أخطاء Validation الموحدة
- `401 UNAUTHENTICATED`, `403 FORBIDDEN`
- `422 FX_RATE_INVALID` (`rate_value <= 0`), `422 FX_PAIR_INVALID`, `422 FX_REGION_REQUIRED` (لـ `YER` عند `MARKET_RATE`), `422 FX_WINDOW_INVALID` (`expires_at <= effective_from`), `422 FX_SOURCE_MISSING`
- `409 FX_ACTIVE_CONFLICT` (تداخل فترتي سريان نشطتين لنفس الزوج والمنطقة والفئة)
- `404 FX_REGION_RATE_MISSING` (عدم توفر سعر المنطقة المطلوبة)
- `404 FX_VARIANT_RATE_MISSING` (طلب `currency_variant` محدد غير متوفر — دون استنتاج أو بديل تلقائي، `DEC-12-02`)
- `409 FX_SNAPSHOT_IMMUTABLE` (محاولة تعديل أو حذف Snapshot مستخدم في معاملة)

### سياسة Cache المرتبطة بالقراءة (`DEC-12-03`)
- `OFFICIAL_RATE`: Cache TTL = **`15 minutes` (`900s`)**.
- `MARKET_RATE`: Cache TTL = **`60 seconds`**.
- **تنبيه صارم:** هذه القيم خاصة بـ Redis Cache فقط، ومفصولة عن `expires_at` وحداثة المزود وصلاحية السعر؛ لا يُعاد أي سعر منتهي الصلاحية من الـ Cache.
