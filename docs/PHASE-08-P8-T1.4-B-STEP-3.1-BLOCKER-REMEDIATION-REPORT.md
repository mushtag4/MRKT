# MRKT — P8-T1.4-B Step 3.1: Blocker Remediation Report

**Project:** MRKT  
**Baseline Commit:** `4860729`  
**Date:** 2026-12-18  
**Status:** APPROVED / CLOSED — OWNER APPROVAL

---

## 1. Summary of Fixes
Remediated both blockers (`BLOCKER-01` and `BLOCKER-02`) identified by the Step 3.1 independent read-only review without modifying any Step 2.2.2 rate-limiter logic, Redis settings, database schema, or unrelated files.

---

## 2. `BLOCKER-01` — Acceptance Matrix Reconciliation
- **File Updated:** `docs/PHASE-08-P8-T1.4-B-STEP-3.1-ACCEPTANCE-MATRIX.md`
- **Changes Applied:**
  - Updated document header and range from `TC-API-01 – TC-API-20` to `TC-API-01 – TC-API-30` (`Date: 2026-12-18`, `Status: RECONCILED WITH IMPLEMENTATION — AWAITING OWNER APPROVAL`).
  - Added explicit `Classification` (`PASS` / `DEFERRED`) and `Verified Test Function(s)` columns for every row `TC-API-01` – `TC-API-30`.
  - Classified `TC-API-30` explicitly as `DEFERRED — NGINX / REVERSE PROXY INFRASTRUCTURE`.

---

## 3. `BLOCKER-02` — `TC-API-28` Full HTTP `/balance` Lifecycle Closure
- **File Updated:** `backend/tests/test_ton_wallet_balance_service.py`
- **Test Function:** `test_http_balance_rpc_failures_redis_outage_fallback_and_recovery_lifecycle`
- **Full 4-Phase Verification Proven Over HTTP `GET /api/v1/wallets/ton/{wallet_id}/balance`:**
  1. **`HEALTHY` (Pre-Outage):** Uses actual `/balance` policy (`build_policies_from_settings(settings)` -> `20/60s` Redis, `4/60s` fallback). Sends 20 HTTP `200` requests, then asserts 21st request returns `429 RATE_LIMITED` (`Retry-After >= 1`).
  2. **`UNAVAILABLE`:** Simulates Redis outage (`toggle_redis.down = True`); verifies `HEALTHY -> UNAVAILABLE`, cache bypass (`cached=false`, `set_calls_while_down == 0`), `503` on RPC timeout, 4 allowed fallback requests, `429 RATE_LIMITED` on 5th request, and secret-free warning log.
  3. **`RECOVERY_GRACE`:** Restores Redis, advances manual monotonic clock `+6.0s` (`>= 5.0s` probe interval). Probe Leader `PING` transitions to `RECOVERY_GRACE` (`429` due to exhausted local quota); 2nd request (`+10.0s`) remains in `RECOVERY_GRACE` (does not jump prematurely to `HEALTHY`) and enforces local fallback (`429`).
  4. **Return to `HEALTHY`:** Advances manual monotonic clock `+55.0s` (past `grace_until` and local 60s window). Verifies `r_rec_1` transitions `RECOVERY_GRACE -> HEALTHY` (`cached=false`), `r_rec_2` hits Redis cache (`cached=true`), remaining 18/20 requests succeed (`200`), and the 21st request triggers `429 RATE_LIMITED` via Redis primary limiter.

---

## 4. Targeted & Related Test Results
- `backend/.venv/Scripts/python.exe -m pytest backend/tests/test_ton_wallet_balance_service.py::test_http_balance_rpc_failures_redis_outage_fallback_and_recovery_lifecycle backend/tests/test_ton_wallet_rate_limiter.py -v`
  - **Result:** **`12 passed, 1 warning in 7.07s`** (Exit Code `0`).

---

## 5. Final Classification (`TC-API-01` – `TC-API-30`)
- **`TC-API-01` – `TC-API-29` (`29` cases):** **`PASS`** (direct HTTP/service/DB/Redis execution evidence recorded in `docs/PHASE-08-P8-T1.4-B-STEP-3.1-ACCEPTANCE-MATRIX.md`).
- **`TC-API-30` (`1` case):** **`DEFERRED — NGINX / REVERSE PROXY INFRASTRUCTURE`**.

---

## 6. Full Backend Test Suite Result
- Command: `backend/.venv/Scripts/python.exe -m pytest backend/tests -v`
- **Result:** **`148 passed, 1 warning in 41.33s`** (Exit Code `0`; `0 failed`, `0 skipped`).

---

## 7. `compileall` and `git diff --check`
- `backend/.venv/Scripts/python.exe -m compileall -q backend/app backend/tests`: Exit Code **`0`**.
- `git diff --check`: Exit Code **`0`** (verified in post-report check below).

---

## 8. Git HEAD & Status
- **HEAD:** `4860729` (no commit, push, merge, or branch switch executed).

---

## 9. Files Modified/Created in This Remediation
1. `backend/tests/test_ton_wallet_balance_service.py` (modified `test_http_balance_rpc_failures_redis_outage_fallback_and_recovery_lifecycle`)
2. `docs/PHASE-08-P8-T1.4-B-STEP-3.1-ACCEPTANCE-MATRIX.md` (reconciled all 30 rows, classifications, test mappings, and `TC-API-30` deferral)
3. `docs/PHASE-08-P8-T1.4-B-STEP-3.1-IMPLEMENTATION-REPORT.md` (updated `TC-API-28` evidence & `41.33s` full suite output)
4. `docs/PHASE-08-P8-T1.4-B-STEP-3.1-BLOCKER-REMEDIATION-REPORT.md` (created)

---

## 10. Remaining Notes / Risks
- `TC-API-30` (Nginx IP rate limiting and proxy header filtering) remains deferred until Nginx deployment configuration is added to the repository.
- Step 3.1 passed independent review and is `APPROVED / CLOSED — OWNER APPROVAL`.
