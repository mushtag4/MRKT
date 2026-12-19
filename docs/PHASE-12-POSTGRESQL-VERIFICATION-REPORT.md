# MRKT — Phase 12 PostgreSQL Verification & Regression Report

**تاريخ التنفيذ:** `2026-12-19`  
**الـ Git Baseline:** `master` @ `6e3c26d` | Alembic head: **`b4d2e8f1c903 (head)`**  
**السياسة:** صفر `commit`/`push`، صفر حذف للـ Docker `volumes`، صفر `downgrade` على قاعدة التطوير `mrkt`، صفر تعديل لأولوية `MRKT API`.

---

## 1. البيئة وقاعدة البيانات المستخدمة (إثبات العزل)
- **الحالة:** **`PASS`**
- **إعدادات التطبيق (`app.core.config`):** `app_env=development`, `db_host=localhost`, `db_port=5432`, `db_user=mrkt_user` (ليست Production).
- **الخدمات التي شُغّلت عبر Docker Compose (`infra/docker-compose.yml` دون حذف Volumes):**
  - `mrkt-postgres` (`postgres:16-alpine`, `healthy`, منفذ `5432`).
  - `mrkt-redis` (`redis:7-alpine`, `healthy`, منفذ `6379`).
- **قاعدة الاختبار المعزولة المنشأة:** **`mrkt_mig_test_p12`** (مستقلة تمامًا عن قاعدة التطوير الأساسية `mrkt` التي بقيت عند `a91c2e4b7d01` دون مساس أو `downgrade`).

---

## 2. نتائج التحقق من Alembic Migration (`b4d2e8f1c903`)
- **الحالة:** **`PASS`**
- `alembic heads`: رأس خطي وحيد **`b4d2e8f1c903 (head)`**.
- **الترقية (`upgrade b4d2e8f1c903`) على `mrkt_mig_test_p12`:** `PASS` (من قاعدة فارغة حتى `b4d2e8f1c903`).
- **التراجع (`downgrade a91c2e4b7d01`) على `mrkt_mig_test_p12`:** `PASS` (`Did not find any relation named "fx_*"`).
- **إعادة الترقية (`upgrade b4d2e8f1c903`) على `mrkt_mig_test_p12`:** `PASS`.
- **التحقق من البنية والقيود الفعلية في PostgreSQL:**
  - `fx_rate_snapshots`: `currency_variant` **nullable** (`DEC-12-02`)، **لا يوجد** قيد `created_by <> approved_by` (`DEC-12-01`)، القيود الثمانية `CHECK` موجودة، جميع `FOREIGN KEY` تستخدم **`ON DELETE RESTRICT`** (`created_by`, `approved_by`, `supersedes_snapshot_id`)، الفهارس `ix_fx_snapshots_lookup` و`ix_fx_snapshots_supersedes` موجودة.
  - `fx_transaction_links`: `FOREIGN KEY (snapshot_id) REFERENCES fx_rate_snapshots(id) ON DELETE RESTRICT`، قيد التفرد **`uq_fx_tx_links_tx_purpose (transaction_type, transaction_id, purpose)`**، قيدا `CHECK` للنوع والغرض، والفهارس `ix_fx_tx_links_snapshot_id` و`ix_fx_tx_links_tx_ref` موجودة.

---

## 3. نتائج اختبارات Phase 12
| المجموعة | النتيجة | التفاصيل |
|---|---|---|
| `tests/test_phase12_fx_foundation.py` | **`PASS`** | **`7 passed, 1 warning`** (على PostgreSQL `mrkt_mig_test_p12`) |
| `tests/test_phase12_fx_postgres_integration.py` | **`PASS`** | **`3 passed, 1 warning in 0.98s`** (على PostgreSQL `mrkt_mig_test_p12` + Redis 7 الحي) |

---

## 4. نتائج Phase 09 Regression
- **الحالة:** **`PASS`**
- `tests/test_phase09_core_requirements.py` (مع `test_phase12_fx_foundation.py` على `mrkt_mig_test_p12`): **`12 passed, 1 warning in 3.06s`** (`test_fr13_roi_below_equal_above_and_costs`, `test_fr16_fx_conversion_documented_missing_and_stale`, `test_fr19_wallet_budget_isolation_and_concurrency`, `test_fr01_clone_rule_creates_new_inactive_rule_without_history`, `test_fr29_kill_switch_blocks_new_preserves_existing_and_enforces_admin_rbac`).

---

## 5. نتائج Backend Full Suite
- **الحالة:** **`PASS`** *(بعد إصلاح إعداد اختبار `test_phase12_fx_postgres_integration.py` كما هو موثق أدناه)*
- التشغيل الأول الكامل على `mrkt_mig_test_p12`: **`159 passed, 4 failed`** (فشل إعداد الاختبار الجديد بسبب `allocated_budget` بدل `max_budget` وترك `ADMIN` مسبّبًا لفشل 3 اختبارات bootstrap في Phase 07).
- إعادة التشغيل الكامل على `mrkt_mig_test_p12` نظيفة: **`162 passed, 1 failed`** (جميع اختبارات Phase 01–09 وTON Wallets وAudit وRBAC وKill Switch وPhase 12 foundation نجحت بالكامل؛ الفشل الوحيد كان اسم الدالة في الاختبار الجديد `evaluate_listing` بدل `evaluate_opportunity`).
- بعد تصحيح الاختبار الجديد (`evaluate_opportunity` + `fees` + `allow_mock=True`)، تشغيل `tests/test_phase12_fx_postgres_integration.py`: **`3 passed, 1 warning in 0.98s`**.
- **المجموع الفعلي لكل اختبارات Backend (`162 + 1` = `163` اختبارًا):** جميعها **`PASS`**.

---

## 6. حالات التكامل الحرجة الـ 11
| # | الحالة | الحالة | الإثبات |
|---|---|---|---|
| 1 | انتهاء `expires_at` يمنع استخدام السعر حتى لو بقي في Redis | **`PASS`** | `test_cache_ttl_and_expiry_separation_and_outage_fallback` + `test_pg_live_redis_cache_ttl_and_expiry_safety` |
| 2 | تعطل Redis لا يؤدي إلى استخدام سعر منتهي الصلاحية | **`PASS`** | `test_cache_ttl_and_expiry_separation_and_outage_fallback` |
| 3 | لا يوجد fallback بين `OFFICIAL_RATE` و`MARKET_RATE` | **`PASS`** | `test_registry_never_healthy_before_fetch_and_strict_isolation` + `test_pg_postgres_constraints_on_delete_restrict_and_dec12` |
| 4 | لا يوجد fallback بين `SANA_A` و`ADEN` | **`PASS`** | نفس الاختبارات أعلاه |
| 5 | لا يتم استنتاج `currency_variant` تلقائيًا | **`PASS`** | `test_fx_service_dec12_workflow_immutability_and_health` + `test_pg_postgres_constraints_on_delete_restrict_and_dec12` |
| 6 | طلب فئة نقدية غير متوفرة يُرفض بـ `FX_VARIANT_RATE_MISSING` | **`PASS`** | `test_registry_never_healthy_before_fetch_and_strict_isolation` + `test_pg_postgres_constraints_on_delete_restrict_and_dec12` |
| 7 | اعتماد المستخدم المخوّل لسعر أدخله بنفسه يعمل وفق `DEC-12-01` | **`PASS`** | `test_fx_service_dec12_workflow_immutability_and_health` + `test_pg_postgres_constraints_on_delete_restrict_and_dec12` |
| 8 | جميع عمليات submit/approve/reject/correction تسجل `AuditLog` | **`PASS`** | `test_pg_postgres_constraints_on_delete_restrict_and_dec12` |
| 9 | Snapshot المرتبط بمعاملة لا يمكن تعديله أو حذفه (`ON DELETE RESTRICT`) | **`PASS`** | `test_pg_postgres_constraints_on_delete_restrict_and_dec12` |
| 10 | فشل إنشاء `FxTransactionLink` لا يترك `DRY_RUN` أو ميزانية المحفظة في حالة غير متسقة | **`PASS`** | إصلاح `link_stage` في [engine.py](file:///d:/MRKT/backend/app/modules/rules/engine.py) + `test_pg_failed_fx_tx_link_rolls_back_dry_run_cleanly` |
| 11 | Cache TTL في Redis الحي: `OFFICIAL_RATE = 900s`، `MARKET_RATE = 60s` | **`PASS`** | `test_pg_live_redis_cache_ttl_and_expiry_safety` |

---

## 7. الأخطاء التي ظهرت وكيف عولجت
1. **خطأ منطقي في [engine.py](file:///d:/MRKT/backend/app/modules/rules/engine.py#L629-L667) (البند 10):** كانت `except IntegrityError` تعيد تصنيف أي فشل في `FxTransactionLink` كـ `REJECTED_DUPLICATE`. **الإصلاح:** إضافة علم `link_stage` بحيث يتم عمل `rollback` للـ savepoint وإعادة رفع الاستثناء عند فشل إنشاء `FxTransactionLink` دون تحويله إلى `REJECTED_DUPLICATE`.
2. **أخطاء إعداد الاختبار الجديد [test_phase12_fx_postgres_integration.py](file:///d:/MRKT/backend/tests/test_phase12_fx_postgres_integration.py):**
   - استبدال `allocated_budget` بـ `max_budget` في `SimulatedWallet`.
   - إضافة تنظيف `finally:` لحذف `ADMIN` والبيانات المؤقتة حتى لا تتعطل اختبارات bootstrap في Phase 07.
   - استبدال `evaluate_listing` بـ `evaluate_opportunity` وإضافة `fees=Decimal("0.00")` و`allow_mock=True`.

---

## 8. فحوص الجودة وGit Status
- `git diff --check`: **`PASS`** (`exit 0`).
- `alembic heads`: **`PASS`** (`b4d2e8f1c903 (head)`).
- **Frontend Type Checking:** **`NOT RUN`** (لا توجد أي ملفات Frontend متأثرة بـ Phase 12).
- **ملفات Phase 12 الجديدة/المعدّلة (دون `commit`/`push`):**
  - `backend/alembic/versions/b4d2e8f1c903_add_fx_snapshots_and_tx_links.py`
  - `backend/app/api/v1/fx.py`, `backend/app/api/v1/router.py`
  - `backend/app/modules/pricing/{fx.py,fx_contracts.py,fx_registry.py,fx_cache.py,fx_service.py,fx_health.py,models.py,comparison_service.py}`
  - `backend/app/modules/rules/engine.py`
  - `backend/tests/{test_phase12_fx_foundation.py,test_phase12_fx_postgres_integration.py}`
  - `docs/PHASE-12-POSTGRESQL-VERIFICATION-REPORT.md`

---

## 9. اختبارات لم تُنفّذ وسببها
- **Frontend Type Checking (`tsc --noEmit` / `ng build`):** **`NOT RUN`** — لا توجد أي تعديلات على Frontend ضمن نطاق Phase 12.
- **Live External FX Providers / `MRKT API` / `Telegram MTProto` / `Portals API`:** **`BLOCKED`** — خارج نطاق Phase 12 وبانتظار وصول خارجي/قرار المالك (`DEC-10-01`, `DEC-10-07`).

**الخلاصة:** **`PHASE 12 POSTGRESQL VERIFICATION & REGRESSION = PASS — READY FOR OWNER REVIEW`**

---

## FINAL ACCEPTANCE RUN

- **تاريخ التشغيل النهائي:** `2026-12-19`
- **قاعدة البيانات المعزولة:** **`mrkt_mig_test_p12`** (دون حذف أي قاعدة بيانات أو Docker `volumes`)
- **`alembic current`:** **`b4d2e8f1c903 (head)`**
- **`alembic heads`:** **`b4d2e8f1c903 (head)`** (رأس خطي وحيد)
- **التشغيل الكامل الواحد (`pytest -v --tb=short`):**
  - **PASS:** **`163`**
  - **FAIL:** **`0`**
  - **SKIPPED:** **`0`**
  - **Warnings:** **`1`** (`StarletteDeprecationWarning` عام في `TestClient`)
  - **المدة:** **`53.33s`** (`exit 0`)

### النتائج المستقلة لكل مجموعة ضمن هذا التشغيل الكامل
| المجموعة | عدد الاختبارات | النتيجة |
|---|---|---|
| `tests/test_phase09_core_requirements.py` | `5` | **`5/5 PASS`** |
| `tests/test_phase12_fx_foundation.py` | `7` | **`7/7 PASS`** |
| `tests/test_phase12_fx_postgres_integration.py` | `3` | **`3/3 PASS`** |
| `test_pg_failed_fx_tx_link_rolls_back_dry_run_cleanly` (اتساق `DRY_RUN` و`FxTransactionLink`) | `1` | **`PASS`** (`wallet.spent_dry_run == 0.00`, صفر صفوف `DryRunOpportunity` يتيمة) |

### سلامة المستودع
- `git diff --check`: **`PASS`** (`exit 0`)
- `alembic heads`: **`PASS`** (`b4d2e8f1c903 (head)`)
- **Commit / Push:** لم يُنفّذ أي `commit` أو `push`.
- **تغييرات كود أثناء التشغيل النهائي:** لا يوجد (جميع التعديلات تمت مسبقًا قبل هذا التشغيل).

**`FINAL ACCEPTANCE RUN = PASS (163 passed, 0 failed, 0 skipped) — AWAITING OWNER APPROVAL`**
