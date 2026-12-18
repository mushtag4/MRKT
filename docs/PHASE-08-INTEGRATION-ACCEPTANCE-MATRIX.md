# MRKT — Phase 08: Integration Acceptance Matrix

**Project:** MRKT  
**Baseline Commit:** `4860729`  
**Date:** 2026-12-17  
**Status:** AWAITING REVIEW AND APPROVAL

---

## 1. Market Data Track Acceptance Gates

| ID | Precondition | Test Procedure | Measurable Expected Result | Required Evidence | Mode |
|---|---|---|---|---|---|
| `AC-PRT-01` | `PortalsAdapter` unconfigured (no key/URL) | Call `fetch_listings()` via `MarketDataIngestionService` | Raises `IntegrationNotApprovedError`; `IngestionRun.status == "FAILED"` | Pytest unit + DB assertion | **Offline** |
| `AC-PRT-02` | Portals approval, docs, API key available | Fetch 1 collection across `>= 2` pages; ingest with `is_test_mock=False` | HTTP `200`; `>= 1` `MarketListingDTO` (`Decimal > 0`, valid currency, UTC `observed_at`, `is_test_mock=False`) | Live POC log + DB rows | **Live Approval-Dependent** |
| `AC-PRT-03` | Portals `MockTransport` or live `429` | Simulate HTTP `429` with `Retry-After` header | Stops immediately, honors `Retry-After`, bounded retry (`<= 2`), no continuous loop; `FAILED` on exhaustion | Pytest `MockTransport` + timing/call-count log | **Offline** |
| `AC-PRT-04` | Portals + another `ENABLED` real source share `GiftIdentity` & currency | Query `CrossMarketComparisonService` with `include_mock=False` | Returns valid comparison with `Decimal` diff & `ROUND_HALF_UP` `discount_pct` | Comparison API JSON | **Live Approval-Dependent** |
| `AC-TG-01` | No MTProto transport configured | Call `TelegramNativeAdapter.fetch_listings()` | Raises `IntegrationNotApprovedError`; `IngestionRun.status == "FAILED"` | Pytest unit + DB assertion | **Offline** |
| `AC-TG-02` | Isolated test account + `api_id`/`api_hash` + encrypted session | Run `payments.getResaleStarGifts` (`limit <= 20`) and ingest | Valid `MarketListingDTO`s (`is_test_mock=False`, `STARS`/`TON`, `GiftIdentity` fields) persisted | Live POC log + DB rows | **Live Approval-Dependent** |
| `AC-TG-03` | Mocked `FloodWaitError` / `AuthKeyUnregisteredError` | Trigger error during `fetch_listings()` | Exception caught; `IngestionRun.status == "FAILED"`; zero session/phone in logs/API | Pytest fault-injection + log grep | **Offline** |
| `AC-TG-04` | Phase 08 codebase | Run static audit for `buyStarGift` / `inputInvoiceStarGiftResale` | `0` purchase execution calls | Static search output | **Offline** |
| `AC-MRKT-01` | `MrktAdapter(approved=False)` | Call `fetch_listings()` via ingestion service | Raises `IntegrationNotApprovedError`; `IngestionRun.status == "FAILED"` | Pytest unit + DB assertion | **Offline** |
| `AC-MRKT-02` | Written MRKT approval + official docs + key | Execute documented read-only fetch and ingest (`is_test_mock=False`) | HTTP `200`; `>= 1` valid `MarketListingDTO` persisted | Live POC log + DB rows | **Live Approval-Dependent** |
| `AC-IDEM-01` | Snapshot already ingested in `market_listings` & `price_observations` | Re-ingest identical snapshot sequentially | `outcome="unchanged"`, `0` new `MarketListing` / `PriceObservation` rows (row-level DB check, not `COUNT(*)` alone) | Row-level DB query + `IngestionRun` | **Offline** (Mock) / **Live** |
| `AC-CONC-01` | **Mandatory Gate Before Concurrent Ingestion:** `FOR UPDATE` lock +/or atomic DB unique guard implemented | Run two concurrent PostgreSQL ingestion transactions for the same listing (unchanged + price-change + rollback/retry) | `0` duplicate `PriceObservation` rows; clean serialization or `IntegrityError` rollback/retry without corrupting session | Pytest PostgreSQL concurrency, retry & rollback tests | **Offline** (Future Implementation) |
| `AC-ACT-01` | Source in `NEEDS_APPROVAL` | Attempt `ADMIN` activation without `IntegrationStatus.READY`, missing approval/credentials, or unset TTL; then with all satisfied | Rejected (`400`/`422`) when any condition is missing; non-`ADMIN` returns `403`; valid `ADMIN` activation succeeds + writes `SecurityAuditLog` | Pytest RBAC + programmatic activation test | **Offline** (Future Implementation) |

---

## 2. Independent Wallet Track Acceptance Gates (Keeper / TON Connect)

| ID | Precondition | Test Procedure | Measurable Expected Result | Required Evidence | Mode |
|---|---|---|---|---|---|
| `AC-TON-01` | Authenticated user; Redis running | Request `ton_proof` challenge; replay used/expired nonce | Nonce `TTL <= 300s`; second use or expired nonce returns `400`/`401` | Pytest + Redis TTL check | **Offline** |
| `AC-TON-02` | Valid/tampered `TON Proof` (`ton-proof-item-v2/` message, `0xffff \|\| "ton-connect" \|\| sha256(msg)`, approved wallet `stateInit`->address, Ed25519 sig, `network`, `domain`, `timestamp`, `nonce`) | Positive test with approved wallet contract; negative tests tampering address, network, domain, timestamp, nonce, sig, or using unsupported wallet contract | Positive: binds `(user_id, public_address, chain)` (`200`); all negative/unsupported cases return `400`/`401`; `0` transfers/tx signing | Pytest positive/negative Ed25519 vectors + browser POC | **Offline** (vectors) / **Live** (Tonkeeper) |
| `AC-TON-03` | Reachable `tonconnect-manifest.json` URL | Fetch manifest URL from wallet/client context | HTTP `200` valid JSON with app URL/name/icon | HTTP check / browser DevTools | **Offline** (local) / **Live** (staging) |
| `AC-TON-04` | Verified `public_address` (separate from proof) | Call `TonConnectWalletAdapter.get_public_balance_ton()` | Exact `Decimal` (`nanotons / 10^9`) returned | Pytest `MockTransport` + Toncenter RPC check | **Offline** / **Live** |
| `AC-TON-05` | `linked_ton_wallets` model/migration & `WalletAdapter` | Run schema/migration/model tests + `CustodialViolationError` test + static audit | `0` `private_key`/`seed_phrase`/`mnemonic` columns; `build_sign_request()` never broadcasts (`0` `sendTransaction` calls) | Pytest schema + static audit | **Offline** |

---

## 3. Data Validation, `VAL-01` & Security Gates

| ID | Precondition | Test Procedure | Measurable Expected Result | Required Evidence | Mode |
|---|---|---|---|---|---|
| `VAL-01` | Real listing with `NULL`/empty `model`, `backdrop`, or `symbol` | Ingest via `MarketDataIngestionService`, then query `FloorPriceService`, `CrossMarketComparisonService`, `RuleEngineService` | Raw listing persisted in `market_listings` if schema-valid (preserving raw data), **but strictly excluded** from exact matching, floor, comparison, and rule evaluation | Pytest DB + service assertions | **Offline** |
| `VAL-02` | Payload with `price <= 0`, `float`, or unsupported currency | Ingest batch containing 1 invalid + 1 valid item | Invalid item rejected in `SAVEPOINT` (`records_rejected=1`); valid item commits (`PARTIAL`) | Pytest DB assertion | **Offline** |
| `VAL-03` | Listing with `observed_at > now_utc` | Query active listings/floors/comparison/history | Excluded (`CLOCK_SKEW_TOLERANCE_SECONDS = 0`) | Pytest DB assertion | **Offline** |
| `VAL-04` | Real (`is_test_mock=False`) + Mock (`is_test_mock=True`) rows in DB | Query API with `include_mock=False`, and `include_mock=True` in `production` | `include_mock=False` returns real rows only; `include_mock=True` in `production` returns `422` | Pytest API test | **Offline** |
| `VAL-05` | Real source missing from `SOURCE_FRESHNESS_TTL_SECONDS` | Query `FloorPriceService` / `CrossMarketComparisonService` | Excluded with `UNKNOWN_FRESHNESS_POLICY`; no guessed `120–300s` default | Pytest service test | **Offline** |
| `SEC-01` | Authenticated users (`ADMIN`, `OPERATOR`, `ANALYST`, `VIEWER`) & anonymous | Trigger POC ingestion, transition `NEEDS_APPROVAL -> ENABLED`, or link wallet | Ingestion: `ADMIN`/`OPERATOR` only (`403`/`401` others); status change: `ADMIN` only + `SecurityAuditLog`; wallet link: CSRF+Origin + `current_user.id` | Pytest RBAC + `SecurityAuditLog` query | **Offline** |
| `SEC-02` | Working tree with local `.env`/sessions | Run `git status --short` and check `.gitignore` | `0` secrets, `.env`, or session files tracked | Git command output | **Offline** |
