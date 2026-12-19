# MRKT — Project Roadmap and Current State *(Historical Phase 08 Snapshot)*

> **تنبيه مرجعي (`2026-12-20`):** هذه الوثيقة لقطة تاريخية لمرحلة Phase 08 فقط. أُزيلت وظائف `Keeper / TON Connect` و`Treasury / Buy Keeper` و`YER FX` من نطاق V1 التشغيلي؛ المرجع المعتمد للوضع الحالي هو [PROJECT_IMPLEMENTATION_STATUS.md](file:///d:/MRKT/PROJECT_IMPLEMENTATION_STATUS.md) و[SCOPE_ALIGNMENT_IMPLEMENTATION_REPORT.md](file:///d:/MRKT/SCOPE_ALIGNMENT_IMPLEMENTATION_REPORT.md).

**Project:** MRKT — Telegram Gift Sniping & Cross-Market Intelligence Platform  
**Repository Root:** `D:\MRKT`  
**Document Date:** `2026-12-18`  
**Mode:** READ-ONLY Discovery & Documentation (`docs/MRKT-PROJECT-ROADMAP-AND-CURRENT-STATE.md`)  

---

## 1. Executive Summary
- **Current Position:** **Phases 01–07** are completed and committed up to Git HEAD `4860729` (`feat: complete phase 07 authentication and authorization`). Within **Phase 08 (Integration POC & Non-Custodial Wallet Track)**, the entire **Backend** portion of **Track B1 (`P8-T1` — Keeper / TON Connect)**—from `P8-00` Readiness Review through `P8-T1.4-B Step 3.2`—is implemented, tested against live Redis `7.4.12` and PostgreSQL (`148 passed, 1 warning in 36.66s`, Exit Code `0`), independently reviewed, and officially **APPROVED / CLOSED** (`STEP 3.2 — OFFICIALLY APPROVED / CLOSED`).
- **What Remains Open in Phase 08:**
  1. **Frontend Angular `@tonconnect/ui` Wallet Linking & Staging Manifest (`P8-T1` Frontend / E2E)** — `frontend/src/app/` currently has no TON Connect UI components or `@tonconnect/ui` integration.
  2. **Market Data Track (`P8-T2` Portals, `P8-T3` Telegram MTProto, `P8-T4` MRKT Official API, `P8-T5` Cross-Source Normalization)** plus mandatory offline pre-gates **`AC-CONC-01`** (`PriceObservation` concurrency lock/deduplication) and **`AC-ACT-01`** (programmatic `ADMIN`-only source activation gate). All live market tracks remain blocked on external partner approvals or test-account credentials.
  3. **External Infrastructure (`DEFERRED`):** Production Nginx IP rate limiting & proxy header filtering (`TC-API-30`, `TC-RL-12..14, 27`).
- **No Pre-Approved Step Number After `Step 3.2`:** The repository documents do not yet contain an approved design or execution prompt for the next step after `P8-T1.4-B Step 3.2`; two clear candidate paths exist in the Phase 08 plan (see Section 13).

---

## 2. Project Overview
- **Architecture:** Modular Monolith (`backend/` — FastAPI + SQLAlchemy 2.0 + Alembic + PostgreSQL 16 + Redis 7) + Standalone SPA (`frontend/` — Angular 21 + TypeScript, RTL Arabic Dark Premium UI) + Local Infra (`infra/docker-compose.yml`).
- **Core Scope (`V1`):**
  - Read-only market monitoring, exact gift identity normalization (`Collection`, `Model`, `Backdrop`, `Symbol`), floor pricing, cross-market comparison, rule-based dry-run buy simulation, RBAC/JWT authentication, and non-custodial TON Connect wallet linking + public balance reading.
  - **Strict Safety Boundaries:** Zero live financial transfers, zero unattended wallet signing, zero private key/seed/mnemonic storage, zero live market purchases.

---

## 3. Repository Baseline
- **Branch:** `master`
- **Git HEAD:** `4860729` (`feat: complete phase 07 authentication and authorization`)
- **Commit History (`git log -n 20 --oneline`):**
  1. `3bf052f` — `chore: complete phase 01 project foundation`
  2. `f384e4d` — `chore: complete phase 02 integration feasibility and audit`
  3. `0b9574d` — `feat: complete phases 03.1 and 03.2 market data foundation and ingestion`
  4. `3fc7338` — `fix: secure dry-run budget concurrency and financial integrity` (includes Phases 03.3, 04, 05, 06, 06.1)
  5. `4860729` — `feat: complete phase 07 authentication and authorization`
- **Alembic Head:** `5bc4e4648437` (`linked_ton_wallets`, `down_revision = 4e462d60c8f8`).
- **Working Tree State:** All Phase 08 code, migrations, tests, and documentation reside uncommitted above `4860729` (`7` modified tracked files + untracked Phase 08 backend/test/docs files). No commit, push, or merge has been authorized.

---

## 4. Complete Project Roadmap
1. **Pre-Implementation Specification Package (`00`–`05` PDFs + `README_ابدأ_من_هنا.md`)** -> Project charter, SRS, architecture, test plan, risk/decision register.
2. **Phase 01:** Project Foundation & Infrastructure (`infra/docker-compose.yml`, FastAPI Modular Monolith, Angular 21 skeleton, `GET /api/v1/health`).
3. **Phase 02:** Integration Feasibility & Mock POC (`contracts.py`, `MrktAdapter`, `GiftSniperAdapter`, `TelegramNativeAdapter`, `TonConnectWalletAdapter`).
4. **Phase 03:**
   - **03.1:** Market Data Foundation & Database Design.
   - **03.2:** Market Data Ingestion Engine (`MarketDataIngestionService`).
   - **03.3:** Query, Floor Price, Cross-Market Comparison, Price History & Monitoring APIs.
5. **Phase 04:** Angular 21 Dashboard & API Integration (RTL Arabic Dark Premium UI).
6. **Phase 05:** Controlled Market Simulation (`mock_alpha`, `mock_beta`, `is_test_mock=True`).
7. **Phase 06 & 06.1:** Rule Engine, Dry-Run Simulation & Budget Concurrency/Financial Integrity Fixes.
8. **Phase 07 (Steps 1–5):** Centralized Authentication & RBAC (PyJWT HS256, Argon2id, HttpOnly Refresh Cookie + Rotation/Reuse Detection, CSRF/Origin, Angular Auth).
9. **Phase 08:** Controlled Integration POC & Non-Custodial Wallet Track:
   - **`P8-00`:** Pre-Implementation Readiness Review.
   - **Track B1 (`P8-T1` — Keeper / TON Connect, Independent Parallel Track):**
     - `P8-T1.1` (TON Connect Proof Design) -> `P8-T1.2` (TON Proof Verification Core) -> `P8-T1.3` (Challenge & Replay Protection) -> `P8-T1.4-A` (Wallet Linking Architecture) -> `P8-T1.4-B` (`Step 1` Model/Migration, `Step 2/2.1` Linking Service & Audit, `Step 2.2.1/2.2.2` Rate Limiting & Redis Timeout, `Step 3.1` API Contract Alignment, `Step 3.2` Scope Reconciliation & Live Redis Validation) -> **`[NEXT CANDIDATE]` Frontend `@tonconnect/ui` + Staging Manifest + Live Tonkeeper / Unsigned Sign Preview**.
   - **Track A (`P8-T2`..`P8-T5` — Market Data Integration Track):**
     - Offline Pre-Gates: `AC-ACT-01` (Programmatic Source Activation Gate) & `AC-CONC-01` (`PriceObservation` Concurrency Guard).
     - `P8-T2`: Portals Partner API Read-Only POC (1st market track if approved).
     - `P8-T3`: Telegram MTProto Read-Only POC (1st market track if Portals unapproved).
     - `P8-T4`: MRKT Official API Read-Only POC (strictly gated).
     - `P8-T5`: Cross-Source Normalization & Freshness TTL Calibration (`is_test_mock=False`).
   - **External Infra (`DEFERRED`):** Nginx IP Rate Limiting & Proxy Header Filtering (`TC-API-30`, `TC-RL-12..14, 27`).

---

## 5. Phase-by-Phase Status

| Phase | Name | Technical Implementation | Tests / Review | Administrative / Owner Status | Git Baseline |
|---|---|---|---|---|---|
| **Phase 01** | Project Foundation | Implemented | Verified (`test_health.py`) | **APPROVED / CLOSED** | `3bf052f` |
| **Phase 02** | Integration Feasibility (Mock POC) | Implemented | Audited (`PHASE-02-FINAL-AUDIT.md`) | **APPROVED / CLOSED** | `f384e4d` |
| **Phase 03.1** | Market Data Foundation | Implemented | Audited (`PHASE-03.1-FINAL-AUDIT.md`) | **APPROVED / CLOSED** | `0b9574d` |
| **Phase 03.2** | Market Data Ingestion Engine | Implemented | Tested (`test_ingestion_engine.py`) | **APPROVED / CLOSED** | `0b9574d` |
| **Phase 03.3** | Pricing, Comparison & Monitoring APIs | Implemented | Verified (27 tests in `test_phase_03_3.py`) | **APPROVED / CLOSED** | `3fc7338` |
| **Phase 04** | Angular 21 Dashboard & API Integration | Implemented | Verified (Frontend tests & build) | **APPROVED / CLOSED** | `3fc7338` |
| **Phase 05** | Controlled Market Simulation | Implemented | Verified (`test_phase_05_simulation.py`) | **APPROVED / CLOSED** | `3fc7338` |
| **Phase 06 & 06.1** | Rule Engine, Dry-Run & Concurrency Fixes | Implemented | Verified (`test_phase_06_rules.py`) | **APPROVED / CLOSED** | `3fc7338` |
| **Phase 07** | Authentication & Authorization | Implemented | Verified (Backend + Angular E2E) | **APPROVED / CLOSED** | `4860729` |
| **Phase 08** | Integration POC & TON Connect | Backend `P8-T1` Implemented; Market Tracks & Frontend `P8-T1` Pending | Backend `148 passed` (Live Redis `7.4.12`) | **IN PROGRESS** (`Step 3.2` Closed; Ready for Next Approved Step) | Uncommitted above `4860729` |

---

## 6. Detailed Step Status (Phase 08)

| Step / Gate | Description | Classification | Reference Document(s) | Notes |
|---|---|---|---|---|
| `P8-00` | Readiness Review | **APPROVED / CLOSED** *(Note: Plan/Matrix/Risk headers still say `AWAITING REVIEW AND APPROVAL`)* | `docs/PHASE-08-READINESS-REPORT.md`, `PHASE-08-INTEGRATION-POC-PLAN.md` | Executed as gate before `P8-T1`. |
| `P8-T1.1` | TON Connect Proof Design | **APPROVED / CLOSED** *(Header still says `AWAITING REVIEW AND APPROVAL`)* | `docs/PHASE-08-P8-T1.1-TON-CONNECT-DESIGN.md` | Superseded/implemented in `P8-T1.2`–`P8-T1.4`. |
| `P8-T1.2` | TON Proof Verification Core (`V3R2`/`V4R2`/`V5R1`) | **APPROVED / CLOSED** | `docs/PHASE-08-P8-T1.2-TON-PROOF-CORE-REPORT.md`, `COMPLETION-AUDIT.md` | Tested with official `@ton/ton v16.3.0` Code BOCs. |
| `P8-T1.3` | TON Proof Challenge & Replay Protection | **APPROVED / CLOSED** *(Header says `COMPLETED — AWAITING REVIEW`)* | `docs/PHASE-08-P8-T1.3-CHALLENGE-REPLAY-REPORT.md` | Covered & validated in `P8-T1.4-B`. |
| `P8-T1.4-A` | Wallet Linking Architecture & API Design | **APPROVED / CLOSED** *(Header says `AWAITING FINAL REVIEW`)* | `docs/PHASE-08-P8-T1.4-DESIGN.md`, `ACCEPTANCE-MATRIX.md`, `THREAT-MODEL.md` | Implemented in `P8-T1.4-B`. |
| `P8-T1.4-B Step 1` | `LinkedTonWallet` Model & Migration `5bc4e4648437` | **APPROVED / CLOSED** | `backend/app/modules/wallets/models.py` | Verified in `test_linked_ton_wallets_model.py`. |
| `P8-T1.4-B Step 2 / 2.1` | `TonWalletLinkingService` & Audit Logging | **APPROVED / CLOSED** | `backend/app/modules/wallets/linking_service.py` | Verified in `test_ton_wallet_linking_service.py`. |
| `P8-T1.4-B Step 2.2.1` | TON Wallet Rate Limiting Design | **APPROVED** | `docs/PHASE-08-P8-T1.4-B-STEP-2.2-RATE-LIMITING-DESIGN.md`, `ACCEPTANCE-MATRIX.md` | Reconciled in Step 3.2. |
| `P8-T1.4-B Step 2.2.2` | `TonWalletRateLimiter` & Redis `socket_timeout` | **APPROVED** | `docs/PHASE-08-P8-T1.4-B-STEP-2.2.2-IMPLEMENTATION-REPORT.md` | Reconciled in Step 3.2; live-verified with Redis `7.4.12`. |
| `P8-T1.4-B Step 3.1` | API Contracts Alignment & Acceptance Closure | **APPROVED / CLOSED** | `docs/PHASE-08-P8-T1.4-B-STEP-3.1-CLOSURE-RECORD.md` | `TC-API-01..29` `PASS`; `TC-API-30` `DEFERRED`. |
| `P8-T1.4-B Step 3.2` (`3.2/1` & `3.2/2.1`) | Scope Reconciliation, Docstring Fix, Live Redis Validation | **APPROVED / CLOSED** | `docs/PHASE-08-P8-T1.4-B-STEP-3.2-CLOSURE-RECORD.md`, `SCOPE-RECONCILIATION-REPORT.md` | `3.2/1` = `SCOPE RECONCILED`; `3.2/2.1` = `INTEGRATED INTO STEP 3.1`; `148 passed`. |
| `P8-T1` Frontend / E2E | Angular `@tonconnect/ui` + `tonconnect-manifest.json` + Sign Preview | **PLANNED / NOT STARTED** | `docs/PHASE-08-P8-T1.1-TON-CONNECT-DESIGN.md`, `PHASE-08-P8-T1.4-DESIGN.md` | Zero TON Connect files in `frontend/src/app/`. |
| `AC-CONC-01` & `AC-ACT-01` | Concurrency Guard & Programmatic Source Activation | **PLANNED / NOT STARTED** | `docs/PHASE-08-INTEGRATION-POC-PLAN.md`, `READINESS-REPORT.md` | Mandatory before enabling real market sources. |
| `P8-T2` | Portals Partner API Read-Only POC | **BLOCKED** | `docs/PHASE-08-INTEGRATION-POC-PLAN.md` | Missing Partner API approval, docs, keys. |
| `P8-T3` | Telegram MTProto Read-Only POC | **BLOCKED** | `docs/PHASE-08-INTEGRATION-POC-PLAN.md` | Missing test account & `TELEGRAM_*` keys. |
| `P8-T4` | MRKT Official API Read-Only POC | **BLOCKED** | `docs/PHASE-08-INTEGRATION-POC-PLAN.md` | Missing written official approval & docs. |
| `P8-T5` | Cross-Source Normalization & TTL Calibration | **PLANNED / NOT STARTED** | `docs/PHASE-08-INTEGRATION-POC-PLAN.md` | Depends on `P8-T2` or `P8-T3`. |
| Nginx Rate Limiting | `TC-API-30`, `TC-RL-12..14, 27` | **DEFERRED** | `docs/PHASE-08-P8-T1.4-B-STEP-3.1-CLOSURE-RECORD.md`, `STEP-3.2-CLOSURE-RECORD.md` | External Nginx / reverse-proxy infra not in repo. |

---

## 7. Completed and Approved Work
- **Committed (`<= 4860729`):** Phases 01 through 07 (Foundation, Mock POC, Market Data Foundation & Ingestion, Pricing/Comparison/Monitoring APIs, Angular 21 Dashboard, Controlled Market Simulation, Rule Engine + Dry-Run + Budget Concurrency, Auth + RBAC + Angular Auth).
- **Phase 08 Backend (`P8-T1`, Uncommitted above `4860729`):**
  - `TonProofVerifier` (`V3R2`/`V4R2`/`V5R1`), `TonProofChallengeService` (Redis Lua atomic consume), `LinkedTonWallet` (`5bc4e4648437`), `TonWalletLinkingService`, `TonWalletBalanceService` + `TonConnectWalletAdapter.get_public_balance_nanotons()`, `TonWalletRateLimiter` (Redis 7 Lua + In-Process fallback + Recovery Grace), shared Redis pool lifecycle, and 5 REST endpoints under `/api/v1/wallets/ton/*`.
  - Steps `2.2.1`, `2.2.2`, `3.1`, and `3.2` are explicitly **APPROVED / CLOSED**.

---

## 8. Pending and Deferred Work
- **Pending (`PLANNED / NOT STARTED`):**
  - Angular `@tonconnect/ui` wallet-linking UI, staging `tonconnect-manifest.json`, and unsigned `TransactionSignRequestDTO` preview (`P8-T1` Frontend/E2E).
  - Programmatic `ADMIN`-only source activation gate (`AC-ACT-01`) and `PriceObservation` concurrent deduplication (`AC-CONC-01`).
  - `P8-T5` (Cross-source normalization & TTL calibration).
- **Blocked on External Approvals/Credentials (`BLOCKED`):**
  - `P8-T2` (Portals Partner API), `P8-T3` (Telegram MTProto), `P8-T4` (MRKT Official API).
- **Deferred (`DEFERRED`):**
  - `TC-API-30` & `TC-RL-12..14, 27` (Production Nginx IP rate limiting & proxy header filtering).

---

## 9. Dependencies and Blockers
- **Unblocked Path:** `P8-T1` Frontend (`@tonconnect/ui`) depends only on the already-closed `/api/v1/wallets/ton/*` backend API and a reachable staging `tonconnect-manifest.json` URL (no external market API approvals required).
- **Market Track Blockers:** `P8-T2` (Portals approval/keys), `P8-T3` (isolated Telegram test account + `api_id`/`api_hash`), `P8-T4` (written MRKT approval), plus `AC-ACT-01` & `AC-CONC-01` code gates before any live ingestion.

---

## 10. Architecture and Major Decisions
- **Modular Monolith + Non-Custodial Wallet Policy:** No private keys/mnemonics/seed phrases in DB or Git; `TON Proof` proves address control, **not** cryptographic Network ID (`chain_id`/`account_chain_id` are untrusted client context).
- **Fixed 9-Decimal TON Serialization:** `balance_ton` quantized to `Decimal("0.000000001")` and serialized as a fixed-point string; `balance_nanotons` preserved as exact integer string.
- **Rate Limiting Architecture:** Redis 7.0+ Lua Sliding Window (`TIME` + `ZADD NX`) -> In-Process per-worker fallback (`Settings`-driven quotas) -> `RECOVERY_GRACE` (`>= 60s`) -> external Nginx IP limiting (`DEFERRED`). Never uses PostgreSQL for rate limiting.

---

## 11. Testing and Verification Summary
- **Latest Verified Run (Live Redis `7.4.12` + PostgreSQL):**
  - `backend/tests/test_ton_wallets_api_step1.py`: `14 passed, 1 warning in 4.68s` (`Exit Code 0`).
  - `backend/tests/test_ton_wallet_balance_service.py`: `12 passed, 1 warning in 4.58s` (`Exit Code 0`).
  - `backend/tests/test_ton_wallet_rate_limiter.py`: `11 passed, 1 warning in 5.44s` (`Exit Code 0`).
  - Full Backend Suite (`backend/tests`): **`148 passed, 1 warning in 36.66s`** (`Exit Code 0`, `0 failed`, `0 skipped`).
  - Non-blocking warning: `StarletteDeprecationWarning` (`httpx` with `starlette.testclient`).
- **Static Checks:** `compileall` (`exit 0`), `git diff --check` (`exit 0`).

---

## 12. Git and Working Tree Status
- **HEAD:** `4860729` on `master`.
- **Uncommitted Scope:** All Phase 08 work (`P8-00` through `Step 3.2`) is uncommitted in the working tree (`7` modified tracked files + Phase 08 backend/alembic/test/docs files). No commit/push/merge performed.

---

## 13. Next Recommended Step (With Documentary References)
**Important Transparency Note:** There is **no single pre-numbered, pre-approved step document** after `P8-T1.4-B Step 3.2` in `docs/`. Based on `docs/PHASE-08-INTEGRATION-POC-PLAN.md`, `docs/PHASE-08-READINESS-REPORT.md`, `docs/PHASE-08-P8-T1.1-TON-CONNECT-DESIGN.md`, and `docs/PHASE-08-P8-T1.4-DESIGN.md`, the two documented next options are:

1. **Option A — Direct Continuation of the Unblocked `P8-T1` Track: Frontend Angular `@tonconnect/ui` Wallet Linking & Manifest POC** *(closest unblocked step)*:
   - **References:** `docs/PHASE-08-P8-T1.1-TON-CONNECT-DESIGN.md` (Section 1 & Flow), `docs/PHASE-08-P8-T1.4-DESIGN.md` (Section 3.1 `@tonconnect/ui` mapping), `docs/PHASE-08-INTEGRATION-ACCEPTANCE-MATRIX.md` (`AC-TON-02`, `AC-TON-03`, `AC-TON-05`).
   - **Scope:** Integrate `@tonconnect/ui` in `frontend/src/app/`, host/configure `tonconnect-manifest.json`, wire `/api/v1/wallets/ton/{challenge,verify,/,{id},{id}/balance}`, and preview unsigned `TransactionSignRequestDTO` (zero live broadcasts/purchases).
   - **Pre-requisites:** Backend Step 3.2 (`APPROVED / CLOSED` — satisfied) + Staging HTTPS manifest strategy for mobile Tonkeeper testing.
2. **Option B — Market Data Track Offline Pre-Gates (`AC-ACT-01` & `AC-CONC-01`) or Git Checkpoint:**
   - **References:** `docs/PHASE-08-INTEGRATION-POC-PLAN.md` (Sections 4 & 7), `docs/PHASE-08-READINESS-REPORT.md` (Section 3.3).
   - **Scope:** Implement programmatic `ADMIN`-only source activation gate (`AC-ACT-01`) and `PriceObservation` row-locking/unique deduplication (`AC-CONC-01`), or authorize a Git checkpoint commit for the closed Phase 08 backend work above `4860729`.

---

## 14. Open Questions and Documentation Gaps
1. **Uncommitted Phase 08 Backend Work:** Should a Git checkpoint commit be authorized for the completed & closed Phase 08 backend work (`P8-00` through `Step 3.2`) before beginning Frontend `@tonconnect/ui` or Market Track work?
2. **Stale Pre-Execution Headers on Earlier Phase 08 Docs:** `PHASE-08-INTEGRATION-POC-PLAN.md`, `PHASE-08-INTEGRATION-ACCEPTANCE-MATRIX.md`, `PHASE-08-RISK-REGISTER.md`, `PHASE-08-P8-T1.1-TON-CONNECT-DESIGN.md`, `PHASE-08-P8-T1.3-CHALLENGE-REPLAY-REPORT.md`, and `PHASE-08-P8-T1.4-DESIGN.md` still carry `AWAITING REVIEW` headers from 2026-12-17 despite their implementations being completed and superseded/closed in `Step 3.1` & `Step 3.2` (left untouched per READ-ONLY rule).
3. **External Credentials:** Confirmation on whether Portals Partner API approval or an isolated Telegram MTProto test account (`TELEGRAM_API_ID`/`TELEGRAM_API_HASH`) is available yet.

---

## 15. Source Documents Index
- `README.md`, `docs/README_ابدأ_من_هنا.md`
- `docs/00_دليل_الحزمة_والاعتماد.pdf` – `docs/05_سجل_القرارات_والمخاطر_والتقدم.pdf`, `docs/الملف_المتكامل_للمشروع.pdf`
- `docs/PHASE-01-REPORT.md`, `docs/PHASE-02-INTEGRATION-FEASIBILITY.md`, `docs/PHASE-02-FINAL-AUDIT.md`
- `docs/PHASE-03.1-MARKET-DATA-FOUNDATION.md`, `docs/PHASE-03.1-FINAL-AUDIT.md`, `docs/PHASE-03.2-MARKET-DATA-INGESTION.md`, `docs/PHASE-03.3-ANALYSIS-AND-DESIGN.md`
- `docs/PHASE-07-AUTH-SECURITY-DESIGN.md`, `docs/PHASE-07-STEP-02-REPORT.md`, `docs/PHASE-07-STEP-03-REPORT.md`
- `docs/PHASE-08-INTEGRATION-POC-PLAN.md`, `docs/PHASE-08-INTEGRATION-ACCEPTANCE-MATRIX.md`, `docs/PHASE-08-RISK-REGISTER.md`, `docs/PHASE-08-READINESS-REPORT.md`
- `docs/PHASE-08-P8-T1.1-TON-CONNECT-DESIGN.md`, `docs/PHASE-08-P8-T1.2-TON-PROOF-CORE-REPORT.md`, `docs/PHASE-08-P8-T1.2-COMPLETION-AUDIT.md`, `docs/PHASE-08-P8-T1.3-CHALLENGE-REPLAY-REPORT.md`
- `docs/PHASE-08-P8-T1.4-DESIGN.md`, `docs/PHASE-08-P8-T1.4-ACCEPTANCE-MATRIX.md`, `docs/PHASE-08-P8-T1.4-THREAT-MODEL.md`
- `docs/PHASE-08-P8-T1.4-B-STEP-2.2-RATE-LIMITING-DESIGN.md`, `docs/PHASE-08-P8-T1.4-B-STEP-2.2-ACCEPTANCE-MATRIX.md`, `docs/PHASE-08-P8-T1.4-B-STEP-2.2.2-IMPLEMENTATION-REPORT.md`
- `docs/PHASE-08-P8-T1.4-B-STEP-3.1-API-CONTRACTS.md`, `docs/PHASE-08-P8-T1.4-B-STEP-3.1-ACCEPTANCE-MATRIX.md`, `docs/PHASE-08-P8-T1.4-B-STEP-3.1-IMPLEMENTATION-REPORT.md`, `docs/PHASE-08-P8-T1.4-B-STEP-3.1-BLOCKER-REMEDIATION-REPORT.md`, `docs/PHASE-08-P8-T1.4-B-STEP-3.1-CLOSURE-RECORD.md`
- `docs/PHASE-08-P8-T1.4-B-STEP-3.2-SCOPE-RECONCILIATION-REPORT.md`, `docs/PHASE-08-P8-T1.4-B-STEP-3.2-CLOSURE-RECORD.md`
