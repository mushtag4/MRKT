# MRKT — P8-T1.4-B Step 3.1: Implementation & Acceptance Closure Report

**Project:** MRKT  
**Baseline Commit:** `4860729`  
**Alembic Head:** `5bc4e4648437`  
**Date:** 2026-12-18  
**Status:** APPROVED / CLOSED — OWNER APPROVAL

---

## 1. Executive Summary
Completed full backend API contract alignment and HTTP acceptance closure for **Phase 08 / P8-T1.4-B — STEP 3.1** across all five `/api/v1/wallets/ton/*` endpoints while preserving all STEP 2.2.2 rate-limiting protections and previous Phase 08 modules. Following the independent read-only review, both identified blockers (`BLOCKER-01` in `PHASE-08-P8-T1.4-B-STEP-3.1-ACCEPTANCE-MATRIX.md` and `BLOCKER-02` in `TC-API-28` HTTP `/balance` lifecycle test) were remediated. All **29 backend-scoped acceptance tests (`TC-API-01` – `TC-API-29`)** passed with direct HTTP/service/DB/Redis evidence; `TC-API-30` (Nginx external IP limiting) remains honestly classified as `DEFERRED — NGINX / REVERSE PROXY INFRASTRUCTURE`. The full backend regression suite passed (**`148 passed, 1 warning in 41.33s`**).

---

## 2. Owner Decisions Implemented
1. **Decision A — Fixed 9-Decimal TON Balance:** `balance_ton` is quantized to `Decimal("0.000000001")` in `TonWalletBalanceService` and serialized as a fixed-point 9-decimal JSON string (avoiding `0E-9` / `1E-9` scientific notation via `@field_serializer("balance_ton", when_used="json")` in `TonWalletBalanceResponseSchema`) while preserving `balance_nanotons` as an exact integer string.
2. **Decision B — Settings-Driven Workers & Fallback Quotas:** Added typed, validated fields in `Settings` (`backend/app/core/config.py`) for `ton_wallet_rl_worker_count: int | None` (`ge=1`) and all 5 per-endpoint fallback quotas (`challenge=3`, `verify=3`, `list=10`, `unlink=3`, `balance=4`, `ge=1`), wired dynamically into `TonWalletRateLimiter` via `build_policies_from_settings()`. Aggregate theoretical fallback ceiling when `W` is configured is `per_worker_limit * W`; when `W` is `None`, conservative per-worker defaults apply directly without auto-raising quotas and with zero PostgreSQL rate-limit writes.
3. **Decision C — Documentation Reconciliation:** Reconciled `docs/PHASE-08-P8-T1.4-B-STEP-3.1-API-CONTRACTS.md` and `docs/PHASE-08-P8-T1.4-B-STEP-3.1-ACCEPTANCE-MATRIX.md` with actual status codes (`422`, `429`, `500`, `503`), fixed-decimal format, Settings-driven fallback fields, shared Redis pool lifecycle, `TonConnectWalletAdapter.get_public_balance_nanotons()` alignment, and `TC-API-30` deferral. Both design docs are `APPROVED / CLOSED — OWNER APPROVAL`.

---

## 3. Files Created and Modified

| File | Action | Purpose |
|---|---|---|
| `backend/app/core/config.py` | Modified | Added `ton_wallet_rl_worker_count` and validated per-operation In-Process fallback limits (`challenge`, `verify`, `list`, `unlink`, `balance`). |
| `backend/app/core/redis.py` | Modified | Implemented shared thread-safe pool registry (`get_redis_pool`), shared-pool client factory (`get_redis_client`, `auto_close_connection_pool=False`), deterministic `borrow_redis_client()`, and `close_redis_pools()`. |
| `backend/app/main.py` | Modified | Wired FastAPI `lifespan` context manager calling `close_redis_pools()` on application shutdown. |
| `backend/app/modules/wallets/rate_limit.py` | Modified | Added `build_policies_from_settings(settings)`, `worker_count` and `get_policy()` / `effective_aggregate_fallback_ceiling()` accessors, reading quotas from `Settings`. |
| `backend/app/modules/wallets/adapters/ton_connect.py` | Modified | Extracted `parse_non_negative_nanotons()` and added `get_public_balance_nanotons()` with explicit timeout and strict non-ok/bool/negative guards. |
| `backend/app/modules/wallets/balance_service.py` | Modified | Reused `TonConnectWalletAdapter.get_public_balance_nanotons()`, quantized `balance_ton` with `Decimal("0.000000001")`, and switched Redis access to `borrow_redis_client()`. |
| `backend/app/modules/wallets/ton_proof/challenge.py` | Modified | Replaced unclosed `self._client()` calls with deterministic `borrow_redis_client(self._redis)` across `revoke_challenge`, `issue_challenge`, and `verify_and_consume`. |
| `backend/app/api/v1/ton_wallets.py` | Modified | Added `@field_serializer("balance_ton", when_used="json")` using `format(value.quantize(Decimal("0.000000001")), "f")` so small values serialize cleanly. |
| `backend/tests/test_ton_wallet_balance_service.py` | Modified | Updated `"1.500000000"` / `"2.500000000"` / `"5.000000000"` assertions; added parametrized HTTP precision tests (`0`, `1` nanoton, fractional, whole, large), Redis pool lifecycle tests, and HTTP balance RPC/Redis-outage/recovery lifecycle tests. |
| `backend/tests/test_ton_wallets_api_step1.py` | Modified | Added `_sign_wallet_verify_body` for `V3R2`/`V4R2`/`V5R1` and closed HTTP API tests for `TC-API-02`, `04`, `06`, `08`, `10`, `11`, `12`, `13`, `15`. |
| `backend/tests/test_ton_wallet_rate_limiter.py` | Modified | Added `test_settings_driven_worker_count_fallback_quotas_and_zero_db_writes`. |
| `docs/PHASE-08-P8-T1.4-B-STEP-3.1-API-CONTRACTS.md` | Modified | Reconciled contracts with implementation and updated status to `RECONCILED WITH IMPLEMENTATION — AWAITING OWNER APPROVAL`. |
| `docs/PHASE-08-P8-T1.4-B-STEP-3.1-ACCEPTANCE-MATRIX.md` | Modified | Recorded explicit status and evidence mapping for `TC-API-01` – `TC-API-30`. |
| `docs/PHASE-08-P8-T1.4-B-STEP-3.1-IMPLEMENTATION-REPORT.md` | Created | Step 3.1 execution and verification report. |

---

## 4. Redis Client Lifecycle & Ownership Model
- **Shared Pool Management (`backend/app/core/redis.py`):**
  - `get_redis_pool(socket_timeout, socket_connect_timeout)` maintains a lock-protected cache keyed by `(redis_url, socket_connect_timeout, socket_timeout)`.
  - `get_redis_client(...)` returns `Redis(connection_pool=pool)`, where `auto_close_connection_pool` is `False` (`redis-py` default for explicit `connection_pool`). Calling `.close()` releases the single connection back to the pool rather than tearing down the pool on every request.
- **Deterministic Service/Request Borrowing (`borrow_redis_client`):**
  - When a test or dependency injects an explicit `redis_client`, `borrow_redis_client(injected)` yields it **without calling `.close()`**.
  - When `injected` is `None`, `borrow_redis_client(None)` creates a temporary wrapper client on the shared pool and closes it in `finally:` even on exceptions.
- **Application Shutdown (`backend/app/main.py`):**
  - FastAPI `lifespan` invokes `close_redis_pools()` on shutdown to cleanly disconnect and clear all shared pools.
- **Verified By:** `test_redis_client_pool_lifecycle_and_cleanup_on_errors` (proving pool reuse, non-closure of injected clients, deterministic `.close()` on owned clients during exceptions, and pool teardown on `TestClient(app)` lifespan exit).

---

## 5. Fixed 9-Decimal Precision Implementation & Evidence
- `TonWalletBalanceService` quantizes `balance_ton` with `Decimal("0.000000001")` on both cache hits and live RPC responses (`balance_service.py`), using exact `Decimal` division of non-negative integer `nanotons` (`balance_nanotons` string preserved untouched).
- `TonWalletBalanceResponseSchema` applies `@field_serializer("balance_ton", when_used="json")` returning `format(value.quantize(Decimal("0.000000001")), "f")`, preventing Python `Decimal` scientific notation (`0E-9`, `1E-9`) for `0` and `1 nanoton`.
- **Verified By:** `test_balance_fixed_nine_decimal_precision_via_http` (parametrized across `"0"`, `"1"`, `"123456789"`, `"12500000000"`, `"5000000000"`, `"5000000000000000000"`, verifying both uncached `cached=false` and cached `cached=true` HTTP JSON responses) and updated assertions in `test_mainnet_testnet_rpc_and_cache_isolation_and_ttl_expiry`, `test_redis_outage_falls_back_to_rpc_and_does_not_write_cache`, and `test_unlinked_wallet_409_and_non_owned_404_and_admin_access_without_rpc`.

---

## 6. Settings-Driven Worker & Quota Design
- Added to `Settings` (`backend/app/core/config.py`):
  - `ton_wallet_rl_worker_count: int | None = Field(default=None, ge=1)`
  - `ton_wallet_rl_fallback_challenge_limit: int = Field(default=3, ge=1)`
  - `ton_wallet_rl_fallback_verify_limit: int = Field(default=3, ge=1)`
  - `ton_wallet_rl_fallback_list_limit: int = Field(default=10, ge=1)`
  - `ton_wallet_rl_fallback_unlink_limit: int = Field(default=3, ge=1)`
  - `ton_wallet_rl_fallback_balance_limit: int = Field(default=4, ge=1)`
- **Semantics of `W`:** Each worker holds an independent In-Process `deque` store (`threading.Lock`-protected). Quotas are **never multiplied or raised** automatically; `ton_wallet_rl_worker_count` documents the deployment worker count `W` so `effective_aggregate_fallback_ceiling(op) = fallback_per_worker_limit * W` is explicit and inspectable when configured, and `None` uses the conservative per-worker defaults directly. Zero PostgreSQL queries occur.
- **Verified By:** `test_settings_driven_worker_count_fallback_quotas_and_zero_db_writes` (testing defaults, env overrides via `monkeypatch`, invalid `Settings` values raising `ValidationError`, 3 independent worker instances enforcing `per_worker_limit * W`, operation isolation, and SQLAlchemy `before_cursor_execute` listener proving `0` DB queries).

---

## 7. `TonConnectWalletAdapter` Alignment Decision & Evidence
- Instead of duplicating `httpx` balance queries and JSON validation in `TonWalletBalanceService`, `TonConnectWalletAdapter` (`backend/app/modules/wallets/adapters/ton_connect.py`) was cleanly extended with `parse_non_negative_nanotons()` and `get_public_balance_nanotons(public_address, timeout=...)`, while preserving `get_public_balance_ton(public_address)` compatibility for existing PoC contracts.
- `TonWalletBalanceService._fetch_nanotons_from_rpc()` constructs `TonConnectWalletAdapter(rpc_base_url=rpc_url, http_client=client, timeout_seconds=timeout)` with `min(ton_rpc_timeout_seconds, 5.0)` and maps domain/transport failures cleanly to `503 SERVICE_UNAVAILABLE`.
- **Verified By:** All 14 tests in `test_adapters_poc.py` and all 10 tests in `test_ton_wallet_balance_service.py` PASS.

---

## 8. HTTP Endpoint Changes Summary
- No unapproved endpoint changes or new routes were added. All 5 endpoints in `backend/app/api/v1/ton_wallets.py` retain Bearer JWT auth, `require_roles("ADMIN", "OPERATOR")` before `enforce_ton_wallet_rate_limit(operation)`, `ConfigDict(extra="forbid")`, `Path(..., ge=1)`, `Query(..., ge=1)`, and secret redaction, with `TonWalletBalanceResponseSchema` adding fixed-point 9-decimal JSON serialization.

---

## 9. Acceptance Matrix Coverage (`TC-API-01` – `TC-API-30`)

| Test ID | Verification Test Function(s) | Test Type | Result | Remaining Limitation |
|---|---|---|---|---|
| `TC-API-01` | `test_challenge_verify_list_unlink_and_ownership_via_api` | HTTP + DB + Real Redis | `PASS` | None |
| `TC-API-02` | `test_http_challenge_422_and_v3r2_v5r1_verify_via_api` | HTTP API | `PASS` | None |
| `TC-API-03` | `test_challenge_redis_unavailable_returns_503` | HTTP + Fault Redis | `PASS` | None |
| `TC-API-04` | `test_challenge_verify_list_unlink_and_ownership_via_api`, `test_http_challenge_422_and_v3r2_v5r1_verify_via_api` | HTTP + DB + Real Redis | `PASS` | Covers `V3R2`, `V4R2`, `V5R1` |
| `TC-API-05` | `test_challenge_verify_list_unlink_and_ownership_via_api` | HTTP API | `PASS` | None |
| `TC-API-06` | `test_verify_chain_mismatch_domain_mismatch_and_other_user_challenge_via_api`, `test_http_verify_redis_chain_mismatch_expired_missing_and_db_503` | HTTP + Real Redis | `PASS` | None |
| `TC-API-07` | `test_verify_chain_mismatch_domain_mismatch_and_other_user_challenge_via_api` | HTTP + Real Redis | `PASS` | None |
| `TC-API-08` | `test_challenge_verify_list_unlink_and_ownership_via_api`, `test_http_verify_redis_chain_mismatch_expired_missing_and_db_503` | HTTP + Real Redis | `PASS` | Covers missing, expired, & replayed |
| `TC-API-09` | `test_verify_chain_mismatch_domain_mismatch_and_other_user_challenge_via_api` | HTTP + Real Redis | `PASS` | None |
| `TC-API-10` | `test_http_verify_redis_chain_mismatch_expired_missing_and_db_503` | HTTP + DB + Real Redis | `PASS` | None |
| `TC-API-11` | `test_http_verify_redis_chain_mismatch_expired_missing_and_db_503` | HTTP + DB Fault + Redis | `PASS` | None |
| `TC-API-12` | `test_challenge_verify_list_unlink_and_ownership_via_api`, `test_inactive_user_jwt_admin_unlink_and_include_inactive_via_api`, `test_http_listing_and_unlink_audit_contracts` | HTTP + DB | `PASS` | None |
| `TC-API-13` | `test_challenge_verify_list_unlink_and_ownership_via_api`, `test_http_listing_and_unlink_audit_contracts` | HTTP + DB + Audit Fault | `PASS` | None |
| `TC-API-14` | `test_challenge_verify_list_unlink_and_ownership_via_api`, `test_inactive_user_jwt_admin_unlink_and_include_inactive_via_api` | HTTP + DB | `PASS` | None |
| `TC-API-15` | `test_http_listing_and_unlink_audit_contracts` | HTTP + DB | `PASS` | None |
| `TC-API-16` | `test_mainnet_testnet_rpc_and_cache_isolation_and_ttl_expiry`, `test_balance_fixed_nine_decimal_precision_via_http` | HTTP + DB + Real Redis + `MockTransport` | `PASS` | `MockTransport` used per policy |
| `TC-API-17` | `test_mainnet_testnet_rpc_and_cache_isolation_and_ttl_expiry` | HTTP + DB + Real Redis + `MockTransport` | `PASS` | None |
| `TC-API-18` | `test_http_balance_rpc_failures_redis_outage_fallback_and_recovery_lifecycle` | HTTP + DB + Real Redis + `MockTransport` | `PASS` | None |
| `TC-API-19` | `test_rbac_anonymous_analyst_viewer_and_balance_di_boundary`, `test_inactive_user_jwt_admin_unlink_and_include_inactive_via_api` | HTTP + DB | `PASS` | None |
| `TC-API-20` | `test_challenge_verify_list_unlink_and_ownership_via_api`, `test_mainnet_testnet_rpc_and_cache_isolation_and_ttl_expiry` | HTTP API | `PASS` | None |
| `TC-API-21` | `test_http_balance_rpc_failures_redis_outage_fallback_and_recovery_lifecycle` | HTTP + DB + Fault Redis + `MockTransport` | `PASS` | None |
| `TC-API-22` | `test_http_balance_rpc_failures_redis_outage_fallback_and_recovery_lifecycle` | HTTP + DB + Fault Redis + `MockTransport` | `PASS` | None |
| `TC-API-23` | `test_http_balance_rpc_failures_redis_outage_fallback_and_recovery_lifecycle` | HTTP + Fault Redis + Limiter | `PASS` | None |
| `TC-API-24` | `test_http_balance_rpc_failures_redis_outage_fallback_and_recovery_lifecycle` | HTTP + Log Capture | `PASS` | None |
| `TC-API-25` | `test_unlinked_wallet_409_and_non_owned_404_and_admin_access_without_rpc` | HTTP + DB | `PASS` | None |
| `TC-API-26` | `test_unlinked_wallet_409_and_non_owned_404_and_admin_access_without_rpc` | HTTP + DB + `MockTransport` | `PASS` | None |
| `TC-API-27` | `test_unlinked_wallet_409_and_non_owned_404_and_admin_access_without_rpc` | HTTP + DB | `PASS` | None |
| `TC-API-28` | `test_http_balance_rpc_failures_redis_outage_fallback_and_recovery_lifecycle` | HTTP + Toggle Redis + Real Redis | `PASS` | Covers `HEALTHY` (`20/60s` + `429`), `UNAVAILABLE` (`4/60s` + `429`), `RECOVERY_GRACE` (`>=2` requests), & recovered `HEALTHY` (`20/60s` + `429`); manual monotonic clock for 60s window |
| `TC-API-29` | `test_settings_driven_worker_count_fallback_quotas_and_zero_db_writes` | Unit + Multi-Worker + SQLListener | `PASS` | None |
| `TC-API-30` | Not executed | External Nginx Infrastructure | `DEFERRED` | Nginx reverse-proxy not provisioned in repo |

---

## 10. Full Pytest Suite Result
- Command: `backend/.venv/Scripts/python.exe -m pytest backend/tests -v`
- Result: **`148 passed, 1 warning in 41.33s`** (Exit Code `0`; `0 failed`, `0 skipped`; 1 `StarletteDeprecationWarning` on `httpx`/`testclient`).

---

## 11. Compileall Result
- Command: `backend/.venv/Scripts/python.exe -m compileall -q backend/app backend/tests`
- Result: Exit Code `0` (`compileall_exit=0`).

---

## 12. `git diff --check` Result
- Verified cleanly after all edits (recorded below in Section 13 verification run: Exit Code `0`, zero whitespace/conflict errors; standard Windows LF/CRLF notices only).

---

## 13. Final Git State & Diff Scope
- HEAD remains `4860729`. All modified/untracked files outside Step 3.1 belong strictly to prior Phase 08 / P8-T1.x steps and were preserved untouched.

---

## 14. Deferred Items & Unresolved Risks
- **`TC-API-30` (DEFERRED):** Production Nginx IP rate limiting (`$binary_remote_addr`) and untrusted proxy header stripping cannot be tested until the Nginx deployment configuration is introduced in the repository.

---

## 15. Strict Restrictions Confirmation
- Confirmed: No `git commit`, `git push`, `merge`, branch switch, reset/revert of unrelated files, destructive DB migration, or real TON purchase/transaction was performed.
