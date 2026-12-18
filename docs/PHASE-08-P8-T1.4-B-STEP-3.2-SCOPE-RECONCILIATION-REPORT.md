# MRKT — PHASE 08 — P8-T1.4-B — STEP 3.2: Scope Reconciliation & Approval Alignment Report

**Project:** MRKT  
**Phase / Scope:** `PHASE-08 — P8-T1.4-B — STEP 3.2` (Scope Reconciliation & Approval Alignment)  
**Baseline Git HEAD:** `4860729` (`feat: complete phase 07 authentication and authorization`)  
**Alembic Head:** `5bc4e4648437` (`linked_ton_wallets`)  
**Date:** `2026-12-18`  
**Live Redis Validation Status:** `PASS` (`148 passed, 1 warning in 36.66s`, Exit Code `0`, Redis `7.4.12`, PostgreSQL connected)  
**Independent Review Conclusion:** `PASS WITH NON-BLOCKERS — READY FOR OWNER APPROVAL`  
**Owner Decision:** `STEP 3.2 — APPROVED / CLOSED`

---

## 1. Purpose and Reconciliation Scope
This report performs a controlled, evidence-based reconciliation of Phase 08 implementation history, scope boundaries, technical acceptance evidence, and project-owner approvals across **Step 2.2.1**, **Step 2.2.2**, **Step 3.1**, **Step 3.2/1**, and **Step 3.2/2.1**.

No completed functionality was reimplemented, no runtime behavior was changed, and `GET /api/v1/wallets/ton/{wallet_id}/balance` was preserved in accordance with the approved Step 3.1 contract.

---

## 2. Repository Baseline and Working-Tree State
- **Git HEAD:** `4860729` (unchanged; no commits, pushes, merges, or branch switches performed).
- **Working Tree:** Contains uncommitted modifications (`M`) and new Phase 08 files (`??`) built atop `4860729`, including:
  - Tracked modified files: `backend/app/api/v1/router.py`, `backend/app/core/config.py`, `backend/app/core/redis.py`, `backend/app/main.py`, `backend/app/modules/wallets/adapters/ton_connect.py`, `backend/app/modules/wallets/models.py`, `backend/requirements.txt`.
  - Untracked implementation/test files: `backend/app/api/v1/ton_wallets.py`, `backend/app/modules/wallets/balance_service.py`, `backend/app/modules/wallets/linking_service.py`, `backend/app/modules/wallets/rate_limit.py`, `backend/app/modules/wallets/ton_proof/`, `backend/alembic/versions/5bc4e4648437_add_linked_ton_wallets_table.py`, and `backend/tests/test_ton_*.py` / `test_linked_ton_wallets_model.py`.
- All unrelated working-tree changes were preserved untouched.

---

## 3. Evidence Reviewed
- Git history & diff state: `git rev-parse --short HEAD`, `git status --short`, `git log -n 10 --oneline`, `git diff --stat`.
- Code & test files:
  - `backend/app/api/v1/ton_wallets.py`
  - `backend/app/api/v1/router.py`
  - `backend/app/modules/wallets/balance_service.py`
  - `backend/app/modules/wallets/rate_limit.py`
  - `backend/app/modules/wallets/adapters/ton_connect.py`
  - `backend/tests/test_ton_wallets_api_step1.py`
  - `backend/tests/test_ton_wallet_balance_service.py`
  - `backend/tests/test_ton_wallet_rate_limiter.py`
- Documentation & closure records:
  - `docs/PHASE-08-P8-T1.4-B-STEP-2.2-RATE-LIMITING-DESIGN.md`
  - `docs/PHASE-08-P8-T1.4-B-STEP-2.2-ACCEPTANCE-MATRIX.md`
  - `docs/PHASE-08-P8-T1.4-B-STEP-2.2.2-IMPLEMENTATION-REPORT.md`
  - `docs/PHASE-08-P8-T1.4-B-STEP-3.1-API-CONTRACTS.md`
  - `docs/PHASE-08-P8-T1.4-B-STEP-3.1-ACCEPTANCE-MATRIX.md`
  - `docs/PHASE-08-P8-T1.4-B-STEP-3.1-IMPLEMENTATION-REPORT.md`
  - `docs/PHASE-08-P8-T1.4-B-STEP-3.1-BLOCKER-REMEDIATION-REPORT.md`
  - `docs/PHASE-08-P8-T1.4-B-STEP-3.1-CLOSURE-RECORD.md`

---

## 4. Step 2.2.1 Approval & Status
- **Authoritative Status:** **APPROVED** by the project owner.
- **Reconciliation:** Updated stale `AWAITING OWNER APPROVAL` headers in `docs/PHASE-08-P8-T1.4-B-STEP-2.2-RATE-LIMITING-DESIGN.md` and `docs/PHASE-08-P8-T1.4-B-STEP-2.2-ACCEPTANCE-MATRIX.md` to `APPROVED` while preserving the historical review note. Step 2.2.1 is not reopened.

---

## 5. Step 2.2.2 Approval & Status Correction
- **Authoritative Status:** **APPROVED** by the project owner (implementation completed, independent review concluded `PASS WITH NON-BLOCKERS` / `READY FOR OWNER APPROVAL`, followed by explicit project-owner approval).
- **Reconciliation:** `docs/PHASE-08-P8-T1.4-B-STEP-2.2.2-IMPLEMENTATION-REPORT.md` previously carried the stale header `STEP 2.2.2 — IMPLEMENTATION COMPLETE — AWAITING REVIEW`. It has been updated to `APPROVED` with an explicit reconciliation note preserving the historical record.

---

## 6. Step 3.1 Approved / Closed Status
- **Authoritative Status:** **APPROVED / CLOSED**.
- **Closure Record:** `docs/PHASE-08-P8-T1.4-B-STEP-3.1-CLOSURE-RECORD.md`.
- **Preserved Contract:** Includes the reconciled `GET /api/v1/wallets/ton/{wallet_id}/balance` endpoint backed by `TonWalletBalanceService`, `TonConnectWalletAdapter.get_public_balance_nanotons()`, Redis 15s cache, Redis-outage bypass/fallback, `Settings`-driven rate-limit quotas, and fixed 9-decimal `balance_ton` JSON serialization (`TC-API-01` – `TC-API-29`: `PASS`; `TC-API-30`: `DEFERRED — NGINX / REVERSE PROXY INFRASTRUCTURE`).

---

## 7. Step 3.2/1 Original Scope vs. Current Implementation
- **Original Step 3.2/1 Scope:** Implement the 5 FastAPI routes and Pydantic schemas in `backend/app/api/v1/ton_wallets.py` and mount them in `backend/app/api/v1/router.py`, initially returning `501 NOT_IMPLEMENTED` on `GET /api/v1/wallets/ton/{wallet_id}/balance` before `TonWalletBalanceService` existed.
- **Actual Repository Timeline:**
  1. `ton_wallets.py` and `test_ton_wallets_api_step1.py` were created on `2026-12-17 11:56 PM`.
  2. `balance_service.py` and `test_ton_wallet_balance_service.py` were created shortly afterward on `2026-12-18 12:14 AM` and wired into `ton_wallets.py`.
  3. `rate_limit.py` and `test_ton_wallet_rate_limiter.py` were created on `2026-12-18 12:58–1:00 AM` and wired into `ton_wallets.py`.
  4. Step 3.1 reconciliation (`2026-12-18 1:22–1:41 AM`) aligned all 5 endpoints, schemas, `balance_service.py`, `rate_limit.py`, and `ton_connect.py` with `PHASE-08-P8-T1.4-B-STEP-3.1-API-CONTRACTS.md` and passed all 29 backend acceptance cases (`TC-API-01` – `TC-API-29`), culminating in `STEP 3.1 — APPROVED / CLOSED`.
- **Reconciliation Conclusion:** The earlier Step 3.2/1 expectation of `501 NOT_IMPLEMENTED` on `/balance` is **obsolete** because `/balance` was subsequently implemented and incorporated into the approved Step 3.1 contract. No separate owner-approval record exists specifically titled "Step 3.2/1", although its endpoints, schemas, Auth/RBAC, IDOR protections, and tests are implemented and technically validated within Step 3.1.

---

## 8. Step 3.2/2.1 Implementation and Step 3.1 Integration
- **Implementation:** `TonWalletBalanceService` (`backend/app/modules/wallets/balance_service.py`) is implemented and wired into `GET /api/v1/wallets/ton/{wallet_id}/balance` via `get_balance_service()` in `backend/app/api/v1/ton_wallets.py`.
- **Step 3.1 Overlap:** Its RPC adapter reuse (`TonConnectWalletAdapter.get_public_balance_nanotons()`), 9-decimal quantization, Redis 15s cache, Redis-outage fallback, inactive wallet `409 WALLET_UNLINKED`, non-owner `404 WALLET_NOT_FOUND`, and `503 SERVICE_UNAVAILABLE` behaviors are explicitly specified in `PHASE-08-P8-T1.4-B-STEP-3.1-API-CONTRACTS.md` and covered by `TC-API-16` – `TC-API-29` in `PHASE-08-P8-T1.4-B-STEP-3.1-ACCEPTANCE-MATRIX.md`.
- **Distinction:** `TonWalletBalanceService` is **implemented and technically integrated/tested under Step 3.1**, even though no separate administrative closure document titled "Step 3.2/2.1 Closure" was issued.

---

## 9. Stale Docstring Correction Status
- **File:** `backend/app/api/v1/ton_wallets.py` (`TonWalletBalanceProvider`, line 112).
- **Previous Stale Docstring:** `"""Dependency interface for Step 3.2/2 balance service (not implemented in Step 3.2/1)."""`
- **Corrected Docstring:** `"""Protocol interface for the TON wallet balance service dependency (`TonWalletBalanceService`)."""`
- **Scope:** Docstring text only; no behavior, signature, dependency wiring, or import changes.

---

## 10. Implementation-to-Test Traceability

| Component / Requirement | Implementation File(s) | Test File(s) & Coverage |
|---|---|---|
| 5 TON Wallet REST endpoints & schemas (`extra="forbid"`, `Path`/`Query` bounds, 9-decimal serializer) | `backend/app/api/v1/ton_wallets.py`, `backend/app/api/v1/router.py` | `backend/tests/test_ton_wallets_api_step1.py` (`TC-API-01` – `TC-API-15`, `TC-API-19`, `TC-API-20`) |
| `TonWalletBalanceService` & `TonConnectWalletAdapter.get_public_balance_nanotons()` | `backend/app/modules/wallets/balance_service.py`, `backend/app/modules/wallets/adapters/ton_connect.py` | `backend/tests/test_ton_wallet_balance_service.py` (`TC-API-16` – `TC-API-18`, `TC-API-21` – `TC-API-28`) |
| `TonWalletRateLimiter` & `Settings`-driven fallback quotas | `backend/app/modules/wallets/rate_limit.py`, `backend/app/core/config.py`, `backend/app/core/redis.py` | `backend/tests/test_ton_wallet_rate_limiter.py`, `backend/tests/test_ton_wallet_balance_service.py` (`TC-RL-*`, `TC-API-28`, `TC-API-29`) |

---

## 11. Historical Test Evidence vs. Current Validation
- **Historical Full-Suite Evidence (prior to Docker/Redis stop):** `148 passed, 1 warning in 41.79s` (`0 failed`, `0 skipped`), recorded in `docs/PHASE-08-P8-T1.4-B-STEP-3.1-CLOSURE-RECORD.md`.
- **Current Live Redis Validation (`PASS`):** Following restoration of Docker/Redis and PostgreSQL by the project owner, all targeted and full-suite tests passed with Exit Code `0`:
  - **API (`backend/tests/test_ton_wallets_api_step1.py`):** `14 passed, 1 warning in 4.68s` (Exit Code `0`).
  - **Balance Service (`backend/tests/test_ton_wallet_balance_service.py`):** `12 passed, 1 warning in 4.58s` (Exit Code `0`).
  - **Rate Limiter (`backend/tests/test_ton_wallet_rate_limiter.py`):** `11 passed, 1 warning in 5.44s` (Exit Code `0`).
  - **Full Backend Suite (`backend/tests`):** **`148 passed, 1 warning in 36.66s`** (Exit Code `0`; `0 failed`, `0 skipped`).
- **Independent Read-Only Review Conclusion:** `PASS WITH NON-BLOCKERS — READY FOR OWNER APPROVAL`.
  - **`FINDING-01` (MINOR — Resolved):** Documentation snapshot lag in this report has been corrected here to reflect `PASS` and live Redis `7.4.12` validation results.
  - **`FINDING-02` (OBSERVATION — Preserved):** Non-blocking `StarletteDeprecationWarning` (`Using httpx with starlette.testclient is deprecated; install httpx2 instead.`).
  - **`FINDING-03` (OBSERVATION — Preserved):** Deferred Nginx external infrastructure cases (`TC-API-30`, `TC-RL-12..14, 27`).

---

## 12. Redis Environment Status & Limitation Notes
- **Initial Pre-Validation State (Historical):** During initial reconciliation, `com.docker.service` was `Stopped` and `localhost:6379` was unavailable.
- **Restored Live Validation Environment:** Docker/Redis and PostgreSQL were subsequently restored by the project owner, enabling live validation against **Redis `7.4.12`** (`redis_ping= True`) and **PostgreSQL** (`postgres_ok= 1`).
- `fakeredis` was not installed or used; all Redis-dependent tests executed against real Redis `7.4.12` (`TIME` + `ZADD NX` Lua semantics).

---

## 13. Remaining Actions and Dependencies
- **Step 3.2 Administrative Closure:** Explicitly approved by the project owner (`STEP 3.2 — APPROVED / CLOSED`), documented in `docs/PHASE-08-P8-T1.4-B-STEP-3.2-CLOSURE-RECORD.md`.
- **External Infrastructure Dependency (Deferred):** `TC-API-30` and `TC-RL-12..14, 27` (Nginx production IP rate limiting & proxy header filtering) remain deferred until Nginx deployment configuration is provisioned.

---

## 14. Exact List of Files Changed in This Reconciliation
1. `backend/app/api/v1/ton_wallets.py` (stale Docstring correction only on `TonWalletBalanceProvider`)
2. `docs/PHASE-08-P8-T1.4-B-STEP-2.2-RATE-LIMITING-DESIGN.md` (status reconciled to `APPROVED`)
3. `docs/PHASE-08-P8-T1.4-B-STEP-2.2-ACCEPTANCE-MATRIX.md` (status reconciled to `APPROVED`)
4. `docs/PHASE-08-P8-T1.4-B-STEP-2.2.2-IMPLEMENTATION-REPORT.md` (status reconciled to `APPROVED`)
5. `docs/PHASE-08-P8-T1.4-B-STEP-3.2-SCOPE-RECONCILIATION-REPORT.md` (created)

---

## 15. Final Status Table

| Step | Technical Implementation | Technical Validation | Owner Approval | Administrative Status | Remaining Action |
|---|---|---|---|---|---|
| Step 2.2.1 | Design specification complete (`STEP-2.2-RATE-LIMITING-DESIGN.md`, `STEP-2.2-ACCEPTANCE-MATRIX.md`) | Design review complete (`FINAL REVIEW`) | **Approved** (explicit owner approval) | **APPROVED** | None (do not reopen) |
| Step 2.2.2 | Implemented (`rate_limit.py`, `config.py`, `redis.py`, `ton_wallets.py`) | Independent review `PASS WITH NON-BLOCKERS`; live Redis `7.4.12` validation `PASS` (`11 passed` targeted, `148 passed` full) | **Approved** (explicit owner approval) | **APPROVED** (stale `AWAITING REVIEW` header reconciled) | Nginx `TC-RL-12..14, 27` deferred |
| Step 3.1 | Implemented & reconciled across 5 `/api/v1/wallets/ton/*` endpoints, `balance_service.py`, `rate_limit.py`, `ton_connect.py` | Live Redis `7.4.12` validation `PASS` (`148 passed, 1 warning in 36.66s`, Exit Code `0`; `TC-API-01..29` `PASS`; `TC-API-30` `DEFERRED`) | **Approved** (explicit owner approval) | **APPROVED / CLOSED** (`STEP-3.1-CLOSURE-RECORD.md`) | `TC-API-30` deferred to Nginx infra |
| Step 3.2/1 | Implemented (`ton_wallets.py`, `router.py`, schemas, Auth/RBAC, IDOR); `/balance` wired to `TonWalletBalanceService` per Step 3.1 (obsolete `501` expectation superseded) | Live Redis `7.4.12` validation `PASS` (`14 passed` in `test_ton_wallets_api_step1.py`, `148 passed` full) | **Covered under Step 3.1 & Step 3.2 owner approvals** (no separate Step 3.2/1 approval invented) | **SCOPE RECONCILED — CLOSED UNDER STEP 3.2** | None |
| Step 3.2/2.1 | Implemented (`balance_service.py` wired into `ton_wallets.py` & `ton_connect.py`) and integrated into Step 3.1 | Live Redis `7.4.12` validation `PASS` (`12 passed` in `test_ton_wallet_balance_service.py`, `148 passed` full) | **Covered under Step 3.1 & Step 3.2 owner approvals** (integrated into Step 3.1 contract) | **INTEGRATED INTO STEP 3.1 — CLOSED UNDER STEP 3.2** | None |
