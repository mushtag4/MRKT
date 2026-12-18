# MRKT — PHASE 08 — P8-T1.4-B — STEP 3.1: Official Closure Record

**Phase / Step:** `PHASE-08 — P8-T1.4-B — STEP 3.1` (API Contract Alignment & Acceptance Closure)  
**Baseline Git HEAD:** `4860729`  
**Alembic Head:** `5bc4e4648437` (`linked_ton_wallets`)  
**Document Date:** `2026-12-18`  
**Final Step Status:** `APPROVED / CLOSED` (`APPROVED / CLOSED — OWNER APPROVAL`)  

---

## 1. Phase Identification & Scope
- **Phase / Step:** `PHASE-08 — P8-T1.4-B — STEP 3.1` (`API Contracts, Schemas, and Backend HTTP Acceptance Closure`).
- **Scope:** Align the 5 TON Wallet API endpoints under `/api/v1/wallets/ton/*` with the approved API Contracts and Acceptance Matrix, enforce fixed 9-decimal `balance_ton` serialization, wire `Settings`-driven worker/fallback rate-limit quotas, manage shared Redis connection pool lifecycle, reuse `TonConnectWalletAdapter.get_public_balance_nanotons()`, and close backend acceptance cases `TC-API-01` through `TC-API-29`.

---

## 2. Implementation Summary
- **`backend/app/core/config.py`:** Added `ton_wallet_rl_worker_count` (`int | None`, `ge=1`) and validated per-operation In-Process fallback limits (`challenge=3`, `verify=3`, `list=10`, `unlink=3`, `balance=4`).
- **`backend/app/core/redis.py` & `backend/app/main.py`:** Added thread-safe shared Redis pool registry (`get_redis_pool`), shared-pool client factory (`get_redis_client`), deterministic `borrow_redis_client()`, and FastAPI `lifespan` shutdown cleanup via `close_redis_pools()`.
- **`backend/app/modules/wallets/rate_limit.py`:** Added `build_policies_from_settings(settings)`, `worker_count`, `get_policy()`, and `effective_aggregate_fallback_ceiling()`.
- **`backend/app/modules/wallets/adapters/ton_connect.py` & `backend/app/modules/wallets/balance_service.py`:** Extracted `parse_non_negative_nanotons()`, added `get_public_balance_nanotons()`, quantized `balance_ton` to `Decimal("0.000000001")`, and used `borrow_redis_client()`.
- **`backend/app/modules/wallets/ton_proof/challenge.py`:** Switched challenge Redis calls to `borrow_redis_client(self._redis)`.
- **`backend/app/api/v1/ton_wallets.py`:** Added fixed-point 9-decimal `@field_serializer("balance_ton", when_used="json")` on `TonWalletBalanceResponseSchema`.

---

## 3. Approved Design Decisions
1. **Decision A — Fixed 9-Decimal TON Balance:** `balance_ton` is quantized to `Decimal("0.000000001")` and JSON-serialized as a fixed-point 9-decimal string (`balance_nanotons` preserved as exact integer string).
2. **Decision B — Settings-Driven Workers & Fallback Quotas:** `Settings` defines `ton_wallet_rl_worker_count` and all 5 per-endpoint fallback quotas; aggregate theoretical fallback ceiling is `per_worker_limit * W` when `W` is configured, and conservative per-worker defaults apply when `W` is `None`, with zero PostgreSQL writes for rate limiting.
3. **Decision C — Documentation Reconciliation:** `PHASE-08-P8-T1.4-B-STEP-3.1-API-CONTRACTS.md` and `PHASE-08-P8-T1.4-B-STEP-3.1-ACCEPTANCE-MATRIX.md` reconciled with actual error codes (`422`, `429`, `500`, `503`), fixed-decimal format, Settings-driven fallback fields, shared Redis pool lifecycle, adapter reuse, and `TC-API-30` deferral.

---

## 4. Blocker Remediation Summary (`BLOCKER-01` & `BLOCKER-02`)
- **`BLOCKER-01` (Acceptance Matrix Reconciliation):** Reconciled `docs/PHASE-08-P8-T1.4-B-STEP-3.1-ACCEPTANCE-MATRIX.md` to cover all 30 rows (`TC-API-01` – `TC-API-30`, `RowCount: 30`, `Unique: 30`, `Seq_1_to_30: True`), explicit `PASS` / `DEFERRED` classifications, verified test-function mappings, and explicit `DEFERRED — NGINX / REVERSE PROXY INFRASTRUCTURE` status for `TC-API-30`.
- **`BLOCKER-02` (`TC-API-28` Full HTTP `/balance` Lifecycle):** Implemented and verified `test_http_balance_rpc_failures_redis_outage_fallback_and_recovery_lifecycle` over HTTP `GET /api/v1/wallets/ton/{wallet_id}/balance` proving all 4 phases (`HEALTHY` 20/60s -> `UNAVAILABLE` 4/60s fallback + `503` RPC timeout + secret-free warning log -> `RECOVERY_GRACE` across multiple requests -> restored `HEALTHY` 20/60s).

---

## 5. Independent Review & Owner Approval
- **Independent Review Result:** `STEP 3.1 — REVIEW PASSED — READY FOR OWNER APPROVAL`
- **Owner Approval:** Explicit approval to close Step 3.1 was issued by the project owner in the session (exact approval timestamp is not stored in git history; documented review/closure date in repository docs is `2026-12-18`).

---

## 6. Verification & Test Results
- **Full Backend Pytest (`backend/.venv/Scripts/python.exe -m pytest backend/tests -v`):**
  - `148 passed`
  - `0 failed`
  - `0 skipped`
  - `1 warning` (`StarletteDeprecationWarning` on `httpx`/`testclient`)
- **Static Compile (`backend/.venv/Scripts/python.exe -m compileall -q backend/app backend/tests`):**
  - `compileall exit 0`
- **Diff Hygiene (`git diff --check`):**
  - `git diff --check exit 0`

---

## 7. Final Acceptance Matrix Summary
- **`TC-API-01` – `TC-API-29` (`29` cases):** `PASS` (verified via HTTP, DB, Redis, and adapter tests as recorded in `docs/PHASE-08-P8-T1.4-B-STEP-3.1-ACCEPTANCE-MATRIX.md`).
- **`TC-API-30` (`1` case):** `DEFERRED — NGINX / REVERSE PROXY INFRASTRUCTURE`.

---

## 8. Deferred Item (`TC-API-30`)
- **Item:** `TC-API-30` (`GET /{wallet_id}/balance` — Production Nginx / Reverse Proxy IP rate limiting `$binary_remote_addr`, NAT shared-IP & multi-IP caveats, and ignoring untrusted client headers such as `X-User-Id`).
- **Reason for Deferral:** Nginx reverse-proxy deployment configuration is external infrastructure not yet provisioned in the repository. It remains open/deferred and is **not** marked closed or `PASS`.

---

## 9. Git State & Restrictions Confirmation
- **Reference Git HEAD:** `4860729`
- **Git Operations:** Confirmed **no `git commit`**, **no `git push`**, **no `git merge`**, and **no branch switch** were executed.

---

## 10. Final Status
`APPROVED / CLOSED`
