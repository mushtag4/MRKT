# MRKT — Phase 12: FX Test Strategy (Planned)

## مصفوفة فئات الاختبارات المطلوبة في `P12-T8`
1. **Unit Tests:** `Decimal` precision, `FxProvider` contract parsing, `FxRegistry` fallback guard (no `OFFICIAL_RATE` ↔ `MARKET_RATE` or `SANA_A` ↔ `ADEN` fallback).
2. **Integration Tests:** `fx_rate_snapshots` + `fx_transaction_links` persistence, `ON DELETE RESTRICT`, PostgreSQL `CHECK` constraints (`rate_value > 0`, `expires_at > effective_from`, `base <> quote`).
3. **API Tests:** All 7 `/api/v1/fx/*` endpoints, `extra="forbid"`, validation errors (`422`, `409`, `404`).
4. **RBAC & `DEC-12-01` Tests:** Unauthenticated (`401`), `VIEWER` (`403` everywhere), `ANALYST` (read-only `200`, write `403`), `OPERATOR` (submit `201`, approve `403`), `ADMIN` (full control, **including same-user submit + approve allowed** per `DEC-12-01` with mandatory `AuditLog`).
5. **AuditLog Tests:** Every submit/approve/reject/correct emits sanitized `SecurityAuditLog` entry with actor, target_id, region, rate_type, `currency_variant` (if provided), and zero secrets.
6. **Regional Isolation & Optional Variant Tests (Negative — `DEC-11-03`, `DEC-12-02`):** Requesting `ADEN` when only `SANA_A` is active **must** return `FX_REGION_RATE_MISSING` (never cross-region substitution or averaging). Submitting `YER MARKET_RATE` without `currency_variant` succeeds with `currency_variant=None` (**never auto-inferred**). Requesting a specific variant (e.g., `OLD_NOTES`) when only `NEW_NOTES` or `NULL` exists **must** return `FX_VARIANT_RATE_MISSING`.
7. **Historical Snapshot Immutability Tests (Negative):** Attempting to modify or delete a snapshot linked via `fx_transaction_links` fails with `FX_SNAPSHOT_IMMUTABLE` / FK `RESTRICT`; corrections create a new row with `supersedes_snapshot_id`.
8. **Transaction Link Tests:** `UNIQUE (transaction_type, transaction_id, purpose)` blocks conflicting duplicate links.
9. **Expired / Missing / Invalid Rate Tests (Negative):** `expires_at <= now` → `FX_RATE_STALE`; missing rate → `FX_RATE_MISSING`; `rate <= 0` or malformed JSON → rejected and **never cached**.
10. **Cache TTL vs `expires_at` Tests (`DEC-12-03`):** Separate Redis key per `(rate_type, base, quote, region, variant)`; `OFFICIAL_RATE` TTL = `900s` (`15 min`), `MARKET_RATE` TTL = `60s`; cached entry with `expires_at <= now` or exceeding freshness policy **must never be served** even while within Cache TTL; invalidation on approval/expiry; Redis failure degrades safely without serving stale/wrong-region rates.
11. **Phase 09 Regression Tests:** Existing `test_phase09_core_requirements.py` (`min_roi_pct`, `transaction_cost`, `conversion_cost`, `REJECTED_ROI`, `REJECTED_KILL_SWITCH`) must continue passing 100%.
