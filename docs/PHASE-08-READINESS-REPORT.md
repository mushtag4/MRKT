# MRKT — Phase 08 (`P8-00`): Readiness Review Report

**Project:** MRKT  
**Baseline Commit:** `4860729` (`feat: complete phase 07 authentication and authorization`)  
**Date:** 2026-12-17  
**Reference Documents:**
- `docs/PHASE-08-INTEGRATION-POC-PLAN.md`
- `docs/PHASE-08-INTEGRATION-ACCEPTANCE-MATRIX.md`
- `docs/PHASE-08-RISK-REGISTER.md`

---

## 1. Track Readiness Summary

> **Policy:** No track is marked `READY` merely because an adapter skeleton or contract class exists.

| Track | Current Status | Rationale (Evidence-Based) |
|---|---|---|
| **1. Portals Partner API** | **`NEEDS_APPROVAL`** | No `PortalsAdapter` exists in `backend/app/`; `portals` is not in `DEFAULT_SOURCES`; no `PORTALS_*` env vars in `config.py`/`.env`; no Partner API approval or docs. |
| **2. Telegram MTProto** | **`NEEDS_APPROVAL`** | `TelegramNativeAdapter` (`IntegrationStatus.NEEDS_APPROVAL`) and `telegram_native` (`SourceStatus.MOCK_ONLY` in `DEFAULT_SOURCES`) exist as skeletons, but no MTProto transport, no isolated test account, and no `TELEGRAM_*` keys exist in `config.py`/`.env`. |
| **3. MRKT Official API** | **`NEEDS_APPROVAL`** | `MrktAdapter` (`IntegrationStatus.NEEDS_APPROVAL`) and `mrkt` (`SourceStatus.MOCK_ONLY` in `DEFAULT_SOURCES`) exist, but official MRKT developer approval, docs, and `MRKT_*` keys are absent. |
| **4. Keeper / TON Connect** | **`BLOCKED`** | `TonConnectWalletAdapter` exists only for `get_public_balance_ton()` and `build_sign_request()`. Blocked on unimplemented `TON Proof` backend verification, `linked_ton_wallets` migration, Redis nonce challenge, reachable `tonconnect-manifest.json`, and Angular `@tonconnect/ui` POC (zero external API approval blockers, but implementation prerequisites are not built yet). |

---

## 2. Infrastructure, Database & Test Readiness (Verified)

- **Docker Services (`docker ps`):**
  - `mrkt-postgres`: **healthy**
  - `mrkt-redis`: **healthy**
- **Alembic (`alembic current`):** `4e462d60c8f8 (head)` — up to date.
- **Backend Test Suite (`pytest -q`):** **72 passed**, 1 Starlette `TestClient` deprecation warning (`29.39s`).

---

## 3. Code & Configuration Audit Evidence

### 3.1 `DEFAULT_SOURCES` & `SourceStatus` (`backend/app/modules/marketplaces/`)
- Verified in `ingestion.py` lines 43–47:
  - `("mrkt", "MRKT Marketplace", SourceStatus.MOCK_ONLY, True)`
  - `("giftsniper", "GiftSniper Aggregator", SourceStatus.MOCK_ONLY, True)`
  - `("telegram_native", "Telegram Native Resale", SourceStatus.MOCK_ONLY, True)`
- Tuple schema is `(code, name, status, is_read_only)` — the 4th element is `is_read_only: bool`, **not** `is_test_mock`.
- `portals` is **not** registered yet in `DEFAULT_SOURCES`.
- `GiftSniper` remains in `DEFAULT_SOURCES` as `MOCK_ONLY` from Phase 03.2, and is explicitly **excluded** from Phase 08 approved tracks.
- `SourceStatus` (`models.py`): `ENABLED`, `DISABLED`, `NEEDS_APPROVAL`, `MOCK_ONLY`.
- `IntegrationStatus` (`contracts.py`): `READY`, `NEEDS_APPROVAL`, `BLOCKED`.

### 3.2 Environment & TTL Configuration (`config.py`, `.env.example`, `.env`)
- Verified `.env` key names (values NOT inspected/printed): `APP_NAME`, `APP_ENV`, `DEBUG`, `API_V1_PREFIX`, `CORS_ORIGINS`, `POSTGRES_*`, `DATABASE_URL`, `REDIS_*`, `SOURCE_FRESHNESS_TTL_SECONDS`, `JWT_SECRET_KEY`.
- **Missing from `config.py`, `.env.example`, and `.env`:**
  - `PORTALS_API_BASE_URL`, `PORTALS_API_KEY`
  - `MRKT_API_BASE_URL`, `MRKT_API_KEY`
  - `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `TELEGRAM_SESSION_ENCRYPTION_KEY`
  - `TONCONNECT_MANIFEST_URL`, `TONCENTER_API_URL`
- `SOURCE_FRESHNESS_TTL_SECONDS` is present in `.env` and `Settings`, defaulting to `{}` in `config.py`, with `CLOCK_SKEW_TOLERANCE_SECONDS = 0`. No real-source TTLs are calibrated yet.

### 3.3 Mandatory Pre-Implementation Gates (`AC-CONC-01`, `AC-ACT-01`, `TON Proof`)
1. **`AC-CONC-01` (PriceObservation Concurrency Gap):**
   - `upsert_listing_detailed` (`listings/repository.py`) reads `MarketListing` without `SELECT ... FOR UPDATE`, and `price_observations` (`pricing/models.py`) has no DB uniqueness guard.
   - **Impact:** Concurrent ingestion is **blocked** until row-level locking and/or atomic DB deduplication + PostgreSQL concurrency/retry/rollback tests are implemented.
2. **`AC-ACT-01` (Programmatic Source Activation):**
   - `_validate_source_access` (`ingestion.py`) currently checks DB `SourceStatus` only; it does not programmatically verify `adapter.integration_status == IntegrationStatus.READY`, credentials, or `SOURCE_FRESHNESS_TTL_SECONDS` when transitioning `NEEDS_APPROVAL -> ENABLED`.
   - **Impact:** Programmatic `ADMIN`-only activation enforcement + `SecurityAuditLog` audit trail must be implemented before enabling any real source.
3. **`TON Proof` Requirements:**
   - No `TON Proof` verification or `linked_ton_wallets` model exists in `backend/app/modules/wallets/`.
   - Implementation must follow the official TON Connect Proof spec (`ton-proof-item-v2/`, `0xffff || "ton-connect" || sha256(msg)`, `Ed25519`), restrict `stateInit` key extraction to **approved wallet contracts only**, verify `address`, `network`, `domain`, `timestamp`, and single-use Redis `nonce`, and include positive/negative tests with **zero** financial transfers.

---

## 4. Missing Requirements per Track

- **Portals Partner API:** Official Partner API approval, API documentation, `PORTALS_API_BASE_URL`, `PORTALS_API_KEY`, `PortalsAdapter` implementation, `DEFAULT_SOURCES` entry (`NEEDS_APPROVAL`, `is_read_only=True`), calibrated TTL, `AC-ACT-01`.
- **Telegram MTProto:** Dedicated non-personal test Telegram account, `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `TELEGRAM_SESSION_ENCRYPTION_KEY`, encrypted MTProto transport, calibrated TTL, `AC-ACT-01`.
- **MRKT Official API:** Written official MRKT developer approval, API docs, `MRKT_API_BASE_URL`, `MRKT_API_KEY`, calibrated TTL, `AC-ACT-01`.
- **Keeper / TON Connect:** `linked_ton_wallets` model + Alembic migration, Redis single-use `ton_proof` challenge endpoints, official `TON Proof` verifier (approved wallet contracts only), reachable `tonconnect-manifest.json` URL, Angular `@tonconnect/ui` integration.

---

## 5. Risks & Constraints

- **No External Connections in `P8-00`:** Zero external HTTP/MTProto/RPC calls performed.
- **Data Integrity:** `GiftIdentity` incomplete-attribute isolation (`is_complete_gift_identity` in `policies.py`) is code-proven, but `PriceObservation` concurrent deduplication (`AC-CONC-01`) is **not yet implemented**.
- **Security:** All secrets remain excluded from Git; no `private_key`/`seed_phrase`/`mnemonic` storage permitted.

---

## 6. Recommended Next Track & Pre-Execution Checklist

### Recommended Decision for Next Step
- **First Track to Unblock (`P8-T1` — Keeper / TON Connect):** It is the only track with **zero external API approval blockers** and can be built and verified offline/locally first (Redis nonce + Ed25519 `TON Proof` vectors + `linked_ton_wallets` schema tests) as an independent wallet track.
- **First Market Track (`P8-T2` vs `P8-T3`):** Proceed with **`P8-T2` (Portals)** *only if* Partner API approval & docs are provided; otherwise proceed with **`P8-T3` (Telegram MTProto)** *only if* an isolated test account and `api_id`/`api_hash` are provisioned. Keep **`P8-T4` (MRKT)** blocked at `NEEDS_APPROVAL`.

### Mandatory Checklist Before Any Execution Starts
1. Approve Phase 08 planning documents (`POC Plan`, `Acceptance Matrix`, `Risk Register`, `Readiness Report`).
2. Decide whether to start **`P8-T1` (Keeper / TON Connect)** first (no external approvals needed).
3. For market tracks: confirm whether `Portals` Partner credentials or `Telegram` isolated test account + `api_id`/`api_hash` are available.
4. Implement `AC-ACT-01` (programmatic `ADMIN`-only source activation gate) before enabling any real source, and `AC-CONC-01` before any concurrent ingestion.
