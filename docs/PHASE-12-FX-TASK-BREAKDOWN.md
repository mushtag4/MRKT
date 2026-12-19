# MRKT — Phase 12: Task Breakdown

**الحالة:** **`PLANNED — AWAITING EXPLICIT OWNER EXECUTION AUTHORIZATION`** — لا يُنفّذ أي Task قبل تصريح تنفيذ صريح من مالك المشروع.

| Task ID | الهدف | الملفات المتوقعة | Dependencies | يتطلب Migration؟ | قرارات مالك متبقية؟ |
|---|---|---|---|---|---|
| **`P12-T2`** *(Contract Freeze — أولًا)* | تجميد العقود المشتركة وبناء `fx_contracts.py` (Provider Interface + أخطاء + DTOs + `currency_variant` اختياري) وتوسيع `fx.py` مع التوافق الخلفي | `pricing/fx_contracts.py`, `pricing/fx.py` | تصريح التنفيذ | لا | لا (`DEC-12-01..03` معتمدة) |
| **`P12-T1`** *(بعد تجميد العقود)* | إنشاء نماذج البيانات الهجينة وMigration (`fx_rate_snapshots`, `fx_transaction_links`) مع القيود والفهارس (`currency_variant` nullable، دون قيد `created_by <> approved_by`) | `pricing/models.py`, `alembic/versions/<rev>_add_fx_snapshots.py` | **`P12-T2` (Contract Freeze)** | **نعم** | لا (`DEC-12-01..03` معتمدة) |
| **`P12-T3`** | بناء `fx_registry.py` (Provider Registry مع منع fallback بين `rate_type` أو `region` أو `currency_variant`) | `pricing/fx_registry.py` | `P12-T2` | لا | لا |
| **`P12-T4`** | بناء `fx_service.py` و`fx_cache.py` (Validation موحد + `Manual Audited Entry` workflow + `AuditService` + Cache TTL `900s`/`60s` مفصول عن `expires_at`) | `pricing/fx_service.py`, `pricing/fx_cache.py` | `P12-T1`, `P12-T2`, `P12-T3` | لا | لا |
| **`P12-T5`** | إنشاء REST API Router (`/api/v1/fx/*`) مع RBAC (اعتماد `ADMIN` دون `Dual-Control` + `AuditLog` إلزامي) وCSRF و`ConfigDict(extra="forbid")` | `api/v1/fx.py`, `api/v1/router.py` | `P12-T4` | لا | لا (`DEC-12-01` معتمد) |
| **`P12-T6`** | ربط `CrossMarketComparisonService` و`RuleEngineService` بـ `FX Rate Service` و`fx_transaction_links` دون كسر Phase 09 | `pricing/comparison_service.py`, `rules/engine.py` | `P12-T4` | لا | لا |
| **`P12-T7`** | إضافة `FX Source Health Monitoring` ودمجه مع `GET /api/v1/monitoring/sources` أو endpoint مستقل | `pricing/fx_health.py`, `api/v1/fx.py` | `P12-T3`, `P12-T4` | لا | لا |
| **`P12-T8`** | تنفيذ اختبارات Unit / Integration / API / RBAC / Audit / Same-User Approval / Optional Variant / Cache TTL vs `expires_at` / Regional Isolation / Immutability / Phase 09 Regression | `tests/test_phase12_fx_*.py` | `P12-T1`–`P12-T7` | لا | لا |

### ترتيب التنفيذ والتسلسل المعتمد (لا توازي قبل تجميد العقود)
1. **`P12-T2` (Contract Freeze)** أولًا لتثبيت العقود المشتركة (`rate_type`, `region`, `currency_variant`, `effective_from`, `expires_at`, `quoted_at`, `fetched_at`, الأخطاء).
2. **`P12-T1` (Models & Migration)** و**`P12-T3` (Provider Registry)** بعد اكتمال `P12-T2` (يُمنع تنفيذ `T1` بالتوازي مع `T2` قبل تجميد العقود).
3. **`P12-T4` (FX Service & Cache)** بعد اكتمال `P12-T1`, `P12-T2`, `P12-T3`.
4. **`P12-T5`, `P12-T6`, `P12-T7`** بالتوازي بعد `P12-T4`.
5. **`P12-T8` (Full Regression & Acceptance Tests)** كاختبار قبول نهائي قبل المراجعة.
