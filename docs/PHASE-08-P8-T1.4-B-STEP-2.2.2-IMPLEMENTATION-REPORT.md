# MRKT — P8-T1.4-B Step 2.2.2: Implementation & Verification Report

**Project:** MRKT  
**Baseline Commit:** `4860729`  
**Date:** 2026-12-18  
**Status:** APPROVED (Reconciled 2026-12-18; previously `STEP 2.2.2 — IMPLEMENTATION COMPLETE — AWAITING REVIEW`, passed independent review as `PASS WITH NON-BLOCKERS` / `READY FOR OWNER APPROVAL` and explicitly approved by project owner)

---

## 1. Files Created and Modified

| File | Action | Purpose |
|---|---|---|
| `backend/app/core/config.py` | Modified | Added explicit Redis timeout settings (`redis_socket_connect_timeout_seconds`, `redis_socket_timeout_seconds`) and TON wallet rate-limiter settings (`ton_wallet_rl_probe_interval_seconds`, `ton_wallet_rl_probe_timeout_seconds`, `ton_wallet_rl_grace_period_seconds`, `ton_wallet_rl_max_in_process_keys`). |
| `backend/app/core/redis.py` | Modified | Updated `get_redis_client()` to enforce configured `socket_timeout` alongside `socket_connect_timeout` with optional per-call overrides (used by the bounded health probe). |
| `backend/app/modules/wallets/rate_limit.py` | Created | Implemented `TonWalletRateLimiter`, Redis 7.0+ atomic Lua script (`TIME` + `ZREMRANGEBYSCORE` + `ZSCORE` short-circuit + `ZADD NX` + `PEXPIRE`), `state_generation` epoch protection, independent `PING` single-flight probe with `finally` cleanup, and per-worker In-Process `deque` fallback with `MAX_GENERATION_RETRIES = 2`. |
| `backend/app/api/v1/ton_wallets.py` | Modified | Added synchronous `get_ton_wallet_rate_limiter()` and `enforce_ton_wallet_rate_limit(operation)` FastAPI dependencies running after `require_roles("ADMIN", "OPERATOR")` across all 5 `/api/v1/wallets/ton/*` endpoints, mapping exceeded limits to HTTP `429` (`Retry-After`) and fail-closed states to `503 SERVICE_UNAVAILABLE`. |
| `backend/tests/test_ton_wallet_rate_limiter.py` | Created | Added 10 comprehensive test functions covering Redis socket/connect timeouts, Redis 7 Lua quotas & bursts, `ZSCORE` score-preserving idempotency, fallback cap & monotonic clock, `ResponseError` fail-closed behavior, single-flight `PING` probe, `RECOVERY_GRACE` verified exit, `state_generation` races, FastAPI ordering/redaction, and non-blocked asyncio event loop checks. |
| `docs/PHASE-08-P8-T1.4-B-STEP-2.2.2-IMPLEMENTATION-REPORT.md` | Created | Execution, timeout justification, test result, and acceptance-coverage report for Step 2.2.2. |

---

## 2. Final Timeout Configuration & Justification

- **`redis_socket_connect_timeout_seconds = 2.0`:** Preserves the pre-existing `socket_connect_timeout=2` value previously hardcoded in `backend/app/core/redis.py`.
- **`redis_socket_timeout_seconds = 2.0`:** Aligns read/write socket timeout with `socket_connect_timeout = 2.0s` and the design ceiling (`<= 2.0s` in Section 7.3 of `PHASE-08-P8-T1.4-B-STEP-2.2-RATE-LIMITING-DESIGN.md`). Worst-case retry budget (`1` initial attempt + `MAX_GENERATION_RETRIES = 2`) stays bounded to `<= 6.0s` total Redis wait time without conflicting with upstream gateway timeouts or false-tripping local Redis operations.
- **`ton_wallet_rl_probe_timeout_seconds = 2.0` (clamped):** Always clamped via `min(probe_timeout_seconds, redis_socket_timeout_seconds)` so the independent `PING` probe can never exceed the application's configured Redis timeout.
- **`ton_wallet_rl_probe_interval_seconds = 5.0`:** Configurable default matching Section 7.3.
- **`ton_wallet_rl_grace_period_seconds = 60.0`:** Configurable default matching Section 7.1 (`>= 60s`).
- **`ton_wallet_rl_max_in_process_keys = 10_000`:** Configurable hard key cap matching Section 5.

---

## 3. Executed Checks & Actual Results

1. **Redis Runtime Verification (`mrkt-redis` Docker container):**
   - `redis_version = 7.4.12`, `ping() = True`.
2. **Full Backend Test Suite (`backend/.venv/Scripts/python.exe -m pytest backend/tests -v`):**
   - **Result:** **136 passed, 1 warning in 50.18s** (Exit Code `0`, run after all final code & test edits).
   - Includes all 10 new tests in `backend/tests/test_ton_wallet_rate_limiter.py`:
     - `test_redis_client_socket_timeout_connect_timeout_and_probe_clamp` — PASSED
     - `test_redis_healthy_quotas_user_isolation_ttl_and_non_recording` — PASSED
     - `test_redis_lua_concurrent_burst_and_boundary_expiry` — PASSED
     - `test_redis_lua_idempotency_zscore_preserves_original_score_on_retry` — PASSED
     - `test_in_process_fallback_cleanup_key_cap_and_monotonic_clock` — PASSED
     - `test_non_availability_redis_error_fails_closed_without_fallback` — PASSED
     - `test_independent_health_probe_and_no_429_recovery` — PASSED
     - `test_recovery_grace_parallel_checks_rollback_and_verified_exit` — PASSED
     - `test_state_generation_races_and_bounded_stale_re_evaluation` — PASSED
     - `test_fastapi_endpoint_ordering_redaction_unlink_and_event_loop` — PASSED
   - All existing wallet, TON Proof, balance service, health, Phase 03.3, Phase 05, Phase 06, and Phase 07 suites also PASSED (`126` existing tests).
3. **Static & Diff Integrity Checks:**
   - `python -m compileall -q backend/app backend/tests`: Exit Code `0` (`compileall_exit=0`).
   - `git diff --check`: Exit Code `0` (`diff_check_exit=0`, with standard Windows LF/CRLF warnings on previously modified files).
   - Dedicated linter (`ruff`/`mypy`/`flake8`): not installed in `backend/.venv/Scripts`.

---

## 4. Acceptance Matrix Coverage (`TC-RL-01` – `TC-RL-84`)

- **Directly Verified in `backend/tests/test_ton_wallet_rate_limiter.py` (PASS):**
  - Redis Healthy, Quotas, Burst, User Isolation, `Retry-After`, TTL, Non-Recording, Redis 7+: `TC-RL-01`, `TC-RL-02`, `TC-RL-03`, `TC-RL-04`, `TC-RL-25`, `TC-RL-26`, `TC-RL-29`, `TC-RL-36`, `TC-RL-41`.
  - Auth/RBAC Ordering, Endpoint `Depends`, Redaction, Zero Downstream/DB Calls on `429`, Event Loop Non-Blocking: `TC-RL-05`, `TC-RL-08`, `TC-RL-11`, `TC-RL-28`, `TC-RL-34`, `TC-RL-35`, `TC-RL-54`, `TC-RL-55`, `TC-RL-66`.
  - In-Process Fallback, Pruning, Active-Key Cap Non-Eviction, Monotonic Clock, Fail-Closed `ResponseError`: `TC-RL-06`, `TC-RL-07`, `TC-RL-20`, `TC-RL-21`, `TC-RL-22`, `TC-RL-23`, `TC-RL-24`, `TC-RL-33`, `TC-RL-42`, `TC-RL-43`, `TC-RL-63`.
  - Independent `PING` Probe, Grace Checks & Transitions, Verified Exit, Lock Non-Blocking: `TC-RL-09`, `TC-RL-10`, `TC-RL-15`, `TC-RL-16`, `TC-RL-17`, `TC-RL-18`, `TC-RL-19`, `TC-RL-30`, `TC-RL-31`, `TC-RL-32`, `TC-RL-37`, `TC-RL-38`, `TC-RL-39`, `TC-RL-40`, `TC-RL-44`, `TC-RL-45`, `TC-RL-47`, `TC-RL-48`, `TC-RL-49`, `TC-RL-50`, `TC-RL-51`, `TC-RL-52`, `TC-RL-53`, `TC-RL-57`, `TC-RL-58`, `TC-RL-59`, `TC-RL-60`, `TC-RL-61`, `TC-RL-62`, `TC-RL-70`, `TC-RL-71`.
  - `state_generation` Races, Stale Re-Evaluation, & `ZSCORE` Score-Preserving Idempotency: `TC-RL-67`, `TC-RL-68`, `TC-RL-69`, `TC-RL-73`, `TC-RL-74`, `TC-RL-75`, `TC-RL-76`, `TC-RL-77`, `TC-RL-78`, `TC-RL-79`, `TC-RL-80`, `TC-RL-81`, `TC-RL-82`, `TC-RL-83`, `TC-RL-84`.
- **Covered by Component / Equivalent Concurrency Paths (No Dedicated Multi-Thread Trace Scenario):**
  - `TC-RL-46`, `TC-RL-56`, `TC-RL-64`, `TC-RL-65`, `TC-RL-72`: individual locking, probe leader election, stale generation guards, and `RECOVERY_GRACE -> UNAVAILABLE` fallback paths passed; exact 3-thread A/B/C trace (`TC-RL-56`) and multi-thread simultaneous `RECOVERY_GRACE` / post-`grace_until` barriers (`TC-RL-64`, `TC-RL-65`, `TC-RL-72`) are exercised piecemeal rather than as separate multi-barrier harnesses.
- **Deferred / Blocked by Missing External Infrastructure (Nginx):**
  - `TC-RL-12`, `TC-RL-13`, `TC-RL-14`, `TC-RL-27`: Nginx IP-level production rate-limiting and untrusted proxy header rules (no Nginx proxy configuration exists in the repository; outside backend scope).
