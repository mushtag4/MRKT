# MRKT — Phase 08: Integration POC Plan & Readiness

**Project:** MRKT  
**Baseline Commit:** `4860729` (`feat: complete phase 07 authentication and authorization`)  
**Document Type:** Controlled Integration POC Plan & Readiness (NO IMPLEMENTATION)  
**Date:** 2026-12-17  
**Status:** AWAITING REVIEW AND APPROVAL

---

## 1. Executive Summary & Track Separation

Phase 08 prepares controlled, read-only Integration Proofs of Concept (POC) across two **independent, parallel workstreams**:
1. **Market Data Integration Track:** `Portals Partner API`, `Telegram MTProto`, and `MRKT Official API` (read-only market ingestion, normalization, and isolation).
2. **Non-Custodial Wallet Track:** `Keeper / TON Connect` (`TON Proof` ownership verification, public balance read, unsigned payload preview).

> **Strict Separation:** Completing `Keeper / TON Connect` proves non-custodial wallet connection only; it does **not** prove or substitute for market data integration.

### Mandatory Safety Rules
- No live purchase/sale execution, financial transfers, or unattended wallet signing.
- No storage of private keys, seed phrases, mnemonics, raw passwords, or raw Telegram sessions in Git or plaintext DB columns.
- No unofficial scraping, reverse-engineered private APIs, or proxy bypasses.
- No mixing of real data (`is_test_mock=False`) with mock data (`is_test_mock=True`).
- Fail-closed by default (`IntegrationNotApprovedError` / `SourceStatus` gate).

---

## 2. Phase 02 Baseline vs. Unproven Gaps

### Proved in Phase 02
- **Contracts (`contracts.py`):** `GiftIdentity`, `MarketListingDTO`, `PriceObservationDTO`, `Decimal`-only prices, `SUPPORTED_CURRENCIES = {"TON", "STARS", "GRAM"}`, UTC `observed_at`, `is_test_mock`, `is_stale(ttl_seconds)`, `MarketplaceReadAdapter`, `MarketplaceExecutionAdapter`.
- **Adapters:** `MrktAdapter` and `TelegramNativeAdapter` fail closed with `IntegrationNotApprovedError` when unapproved.
- **Wallet (`wallets/contracts.py`, `ton_connect.py`):** `WalletAdapter`, `WalletSessionDTO`, `TransactionSignRequestDTO`, `CustodialViolationError`, `TonConnectWalletAdapter` (Toncenter public `getAddressBalance`, unattended backend signing marked `BLOCKED`).

### Unproven (Phase 08 Scope)
- **Portals Partner API:** Not evaluated in Phase 02; partner access, schema, pagination, and rate limits unproven.
- **Telegram MTProto:** Real test-session `payments.getResaleStarGifts`, attribute extraction, currency (`STARS`/`TON`), and `FloodWaitError` handling unproven.
- **MRKT Official API:** Authorization status, documented endpoints, and rate limits unproven (`tgmrkt.io` returned `502` in Phase 02).
- **Keeper / TON Connect:** Browser `@tonconnect/ui`, `TON Proof` server-side cryptographic verification, and unsigned `TransactionSignRequestDTO` preview unproven in MRKT UI.

*(Note: `GiftSniper` is explicitly excluded from Phase 08 approved tracks and fallback paths.)*

---

## 3. Reusable Components (Phases 03–07)

- **Models:** `MarketDataSource`, `IngestionRun` (`marketplaces/models.py`), `GiftCollection`, `GiftIdentityModel` (`UNIQUE NULLS NOT DISTINCT`), `MarketListing`, `PriceObservation` (`listings/models.py`, `pricing/models.py`), `SecurityAuditLog`.
- **Services:** `MarketDataIngestionService` (per-record `SAVEPOINT`, source isolation), `upsert_listing_detailed` (`listings/repository.py`), `ListingsQueryService`, `FloorPriceService`, `CrossMarketComparisonService`, `PriceHistoryService`, `MonitoringQueryService`, `RuleEngineService`, `AuthService`, RBAC (`ADMIN`, `OPERATOR`, `ANALYST`, `VIEWER`).
- **Policies:** `policies.py` (`Mock Isolation Policy`, per-source `SOURCE_FRESHNESS_TTL_SECONDS`, `CLOCK_SKEW_TOLERANCE_SECONDS = 0`).

---

## 4. `SourceStatus` vs. `IntegrationStatus` & Governance

| Concept | Enum & Values | Scope |
|---|---|---|
| **`IntegrationStatus`** (`contracts.py`) | `READY`, `NEEDS_APPROVAL`, `BLOCKED` | Code/adapter-level feasibility & approval state. |
| **`SourceStatus`** (`models.py`) | `ENABLED`, `DISABLED`, `NEEDS_APPROVAL`, `MOCK_ONLY` | Runtime DB gate enforced by `MarketDataIngestionService`. |

- **Relationship:** An adapter with `IntegrationStatus.NEEDS_APPROVAL` or `BLOCKED` must never be paired with `SourceStatus.ENABLED`.
- **Code-Verified Gap:** Currently `MarketDataIngestionService._validate_source_access` checks DB `SourceStatus` only; programmatic enforcement of `IntegrationStatus.READY`, credentials, and TTL at activation time does **not** exist yet in code and **must be implemented** (documentation alone is not enforcement).
- **Mandatory Programmatic Activation Gate (`NEEDS_APPROVAL` -> `ENABLED`, no new Enum values):**
  - Permitted **only** via an `ADMIN`-only activation service/endpoint that **programmatically verifies**:
    1. Adapter `integration_status == IntegrationStatus.READY`.
    2. Recorded official approval flag/metadata (for `Portals` / `MRKT`).
    3. Valid non-empty credentials present in runtime config (`.env`, never in Git).
    4. `SOURCE_FRESHNESS_TTL_SECONDS` has an explicit, calibrated entry for the source.
  - Every transition **must** be recorded in `SecurityAuditLog` (actor `user_id`, `source_code`, `old_status`, `new_status`, UTC timestamp — no secrets).

### `IngestionRun` Statuses (Verified in `ingestion.py` & `models.py`)
Existing `IngestionRun` uses string statuses: `"RUNNING"`, `"FAILED"`, `"PARTIAL"`, `"SUCCEEDED"` (no `"STOPPED"` status exists in the current enum/code):
- **`FAILED`:** Halted pre-processing (e.g., `SourceAccessBlockedError`, HTTP `401`/`403`/`429`, `FloodWaitError`) OR `records_received > 0 and records_accepted == 0`.
- **`PARTIAL`:** `records_accepted > 0` AND `records_rejected > 0`.
- **`SUCCEEDED`:** All received records accepted (`records_rejected == 0`).

---

## 5. Missing Credentials & Approvals

| Track | Required Credential / Approval | Current Status | Blocker |
|---|---|---|---|
| **Portals Partner API** | Official Partner API approval, Base URL, API Key, endpoint docs | **MISSING / UNPROVEN** | Portals Partner approval |
| **Telegram MTProto** | Isolated non-personal test account, `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `TELEGRAM_SESSION_ENCRYPTION_KEY` | **MISSING** | Operator test account + keys |
| **MRKT Official API** | Official API approval, Base URL, API Key / Token, official docs | **MISSING / UNPROVEN** | MRKT Team approval |
| **Keeper / TON Connect** | Reachable `tonconnect-manifest.json` URL, Tonkeeper wallet | **READY FOR LOCAL/STAGING POC** | Public/reachable manifest URL |

---

## 6. Isolated POC Plans

### Pre-Implementation Gate: `P8-00` Readiness Review
Before any Phase 08 code is written:
1. Audit `DEFAULT_SOURCES` in `ingestion.py` (`(code, name, status, is_read_only)` — 4th field is `is_read_only: bool`, NOT `is_test_mock`), `SourceStatus`, `IntegrationStatus`, and `policies.py` Mock Isolation rules.
2. Verify which external approvals/credentials actually exist (`Portals`, `Telegram`, `MRKT`) and confirm `tonconnect-manifest.json` reachability strategy.

### Track A1: Portals Partner API (First Market Track if Approved)
- Implement `PortalsAdapter(MarketplaceReadAdapter)` (`IntegrationStatus.NEEDS_APPROVAL` by default).
- Test authenticated read-only listing search, pagination (`>= 2` pages), attribute extraction, `Decimal` prices, and **Rate Limiting** (`429` + `Retry-After` -> immediate pause, bounded retry max 1–2 attempts, no continuous retry loops, `FAILED` on exhaustion).
- Ingest with `is_test_mock=False` and verify idempotency on `MarketListing` and `PriceObservation`.
- **Fallback:** If unapproved or `401`/`403`/`429`, keep `NEEDS_APPROVAL`/`DISABLED` and use Telegram MTProto (if credentials exist).

### Track A2: Telegram MTProto (Fallback/Parallel First Market Track if Portals Unapproved)
- Dedicated test account only; session encrypted at rest (Fernet/AES-GCM, never logged/committed).
- Bounded read-only `payments.getResaleStarGifts` (`limit <= 20`), normalize `STARS`/`TON` and `GiftIdentity`, ingest with `is_test_mock=False`.
- Catch `FloodWaitError` / `AuthKeyUnregisteredError` cleanly (`FAILED`, no session leakage). Zero purchase calls (`payments.buyStarGift` / `inputInvoiceStarGiftResale`).

### Track A3: MRKT Official API (Strictly Gated)
- Remains `SourceStatus.NEEDS_APPROVAL` / `approved=False` until written official approval and docs exist.
- Once approved, run single-collection read-only fetch, normalize to `MarketListingDTO(is_test_mock=False)`, verify idempotency.

### Track B1: Keeper / TON Connect (Independent Parallel Wallet Track)
- **Manifest:** `tonconnect-manifest.json` must be hosted at a URL reachable by the user's wallet app (Tonkeeper mobile/extension); do **not** assume `localhost` works in all environments (use HTTPS staging/tunnel for mobile wallets).
- **TON Proof Ownership Verification (Official TON Connect Proof Spec, Separate from Balance Read):**
  1. Backend issues a single-use `ton_proof` `nonce` (`TTL <= 300s` in Redis) as `payload`.
  2. Wallet signs; backend reconstructs `message = "ton-proof-item-v2/" || workchain(int32_be) || address_hash(32B) || domain_len(uint32_le) || domain || timestamp(uint64_le) || payload`, then `digest = sha256(0xffff || "ton-connect" || sha256(message))`.
  3. **Approved Wallet Contracts Only:** Do **not** assume `walletStateInit` public-key extraction is uniform across all TON wallet contracts. Support only explicitly approved wallet versions (e.g., standard v3R2 / v4R2 / v5R1), verify `hash(stateInit) == address_hash`, extract the public key per the approved contract layout, and verify the Ed25519 signature over `digest`.
  4. Verify `address`, `chain`/`network` (`-239` mainnet / `-3` testnet), `domain`, `timestamp` freshness, and single-use Redis `nonce` (invalidated immediately). Reject unsupported wallets, invalid proofs, or replays (`400`/`401`) and log in `SecurityAuditLog`.
  5. **Zero financial transfers or transaction signing** are permitted in this POC.
- **Public Balance Read (Separate Step):** Query `TonConnectWalletAdapter.get_public_balance_ton()` via Toncenter RPC.
- **Sign Preview:** `build_sign_request()` generates unsigned `TransactionSignRequestDTO` preview only — zero broadcast.

---

## 7. Real-Source vs. Mock Data Isolation & Idempotency

- **Mock vs. Real:** Phase 05 mocks use `SourceStatus.MOCK_ONLY` + `is_test_mock=True`. Phase 08 real sources use `SourceStatus.ENABLED` + `is_test_mock=False`. Default API queries (`include_mock=False`) return only `is_test_mock IS FALSE`; `include_mock=True` returns `422` in `production`.
- **Freshness TTL:** `SOURCE_FRESHNESS_TTL_SECONDS` is configured per source in `settings`; no `120–300s` value is finalized without empirical evidence of each source's actual update rate. Unconfigured sources yield `UNKNOWN_FRESHNESS_POLICY`.
- **Idempotency & Mandatory Concurrency Gate (Code-Verified in `repository.py` & `pricing/models.py`):**
  - **Code-Proven:** Sequential re-ingestion of an unchanged snapshot produces `outcome="unchanged"` and inserts `0` `PriceObservation` rows.
  - **Untested / Required Before Concurrent Ingestion:** `upsert_listing_detailed` currently reads `MarketListing` without `SELECT ... FOR UPDATE`, and `price_observations` has no DB uniqueness guard. `COUNT(*)` alone is not proof of deduplication. **Mandatory Gate:** Concurrent ingestion is blocked until `SELECT ... FOR UPDATE` row locking on `MarketListing` and/or an atomic DB uniqueness constraint on `price_observations` is implemented and verified with PostgreSQL concurrency, retry, and rollback tests.
- **Incomplete `GiftIdentity` (`VAL-01`, Code-Proven):** `GiftIdentity` (`contracts.py`) and `GiftIdentityModel` (`gifts/models.py`) allow `NULL` `model`/`backdrop`/`symbol` for raw storage, while `is_complete_gift_identity()` (`policies.py:80-90`) is enforced by `FloorPriceService` (`EXACT_IDENTITY`), `CrossMarketComparisonService` (`PARTIAL_ATTRIBUTES`), and `RuleEngineService` (`INSUFFICIENT_DATA`) so incomplete records never enter exact matching, comparison, or buy opportunities. Do not alter `GiftIdentity` or DB schema without a separate impact analysis.

---

## 8. Schema & Config Changes Required Before Implementation

1. **Register `portals` in `DEFAULT_SOURCES` (`ingestion.py`):**
   - Verified tuple signature: `(code, name, status, is_read_only)` -> `("portals", "Portals Partner API", SourceStatus.NEEDS_APPROVAL, True)`.
   - `is_read_only=True`, `status=NEEDS_APPROVAL`, never `MOCK_ONLY`. Uses existing `market_data_sources` table (no migration needed).
2. **`linked_ton_wallets` Table (New Migration — only when starting `P8-T1`):**
   - Columns: `id`, `user_id` (FK `users.id`), `public_address`, `chain`, `wallet_app`, `ton_proof_verified_at` (UTC), `is_active`, `created_at`.
   - Enforced via **Schema/Model/Migration tests and Static Audit** ensuring `private_key`, `seed_phrase`, and `mnemonic` columns/fields are never created or stored.
3. **`gift_attribute_aliases` (Conditional):** Only if live payloads prove naming differences across sources without merging distinct gifts.
4. **`.env.example`:** Add `PORTALS_*`, `MRKT_*`, `TELEGRAM_*`, `TONCONNECT_MANIFEST_URL`, `TONCENTER_API_URL` placeholders.

---

## 9. Tasks, Dependencies & Safest Execution Order

| Task ID | Task | Depends On | Track |
|---|---|---|---|
| **P8-00** | Pre-implementation readiness review (`DEFAULT_SOURCES`, policies, approvals check) | Phase 07 | Gate |
| **P8-T1** | Keeper / TON Connect (`ton_proof` verification, `linked_ton_wallets`, Toncenter read, unsigned preview) | P8-00 (Parallel) | Wallet (Independent) |
| **P8-T2** | Portals Partner API Read-Only POC (`PortalsAdapter`, rate-limit handling, `is_test_mock=False` ingestion) | P8-00 + Portals Approval & Docs | Market (1st if approved) |
| **P8-T3** | Telegram MTProto Read-Only POC (isolated test account, encrypted session, `payments.getResaleStarGifts`) | P8-00 + Test Account & Keys | Market (1st if Portals unapproved) |
| **P8-T4** | MRKT Official API Read-Only POC (strictly gated until written approval) | P8-00 + MRKT Approval & Docs | Market (Gated) |
| **P8-T5** | Cross-source normalization & freshness TTL calibration (`is_test_mock=False`) | P8-T2 or P8-T3 | Market |

**Recommended Order:** Run **`P8-00`** first. Then run **`P8-T1` (TON Connect)** in parallel as an independent wallet track, while starting **`P8-T2` (Portals)** first among market tracks *if* Partner API approval/docs are ready — otherwise start **`P8-T3` (Telegram MTProto)** once the isolated test account and credentials are ready. Keep **`P8-T4` (MRKT)** blocked at `NEEDS_APPROVAL` until official authorization.
