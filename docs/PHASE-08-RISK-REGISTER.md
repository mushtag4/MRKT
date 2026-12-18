# MRKT — Phase 08: Integration Risk Register

**Project:** MRKT  
**Baseline Commit:** `4860729`  
**Date:** 2026-12-17  
**Status:** AWAITING REVIEW AND APPROVAL

---

## Risk Matrix

| Risk ID | Track | Category | Risk Description | Likelihood | Impact | Mitigation | Block / Fallback Trigger |
|---|---|---|---|---|---|---|---|
| `R-01` | **Portals** | Access / Schema | Portals Partner API approval delayed or rate limits (`429`) block multi-page reads. | Medium | Medium | Gate `PortalsAdapter` at `SourceStatus.NEEDS_APPROVAL`; honor `Retry-After` with bounded retry (`<= 2`) and stop on exhaustion (`FAILED`). | Keep `portals` at `NEEDS_APPROVAL`; pivot first market POC to `Telegram MTProto` if test credentials exist. |
| `R-02` | **Telegram** | Operational / ToS | Aggressive MTProto polling triggers `FloodWaitError` or restricts test account. | Medium | High | Dedicated non-personal test account only; manual bounded runs (`limit <= 20`, no schedulers); immediate stop (`FAILED`) on `FloodWaitError`. | Disable `telegram_native` (`SourceStatus.DISABLED`) on repeated FloodWait or account restriction. |
| `R-03` | **Telegram** | Security | Leakage of MTProto session string or `api_hash` in logs, DB, or Git. | Low | Critical | Encrypt session at rest (`TELEGRAM_SESSION_ENCRYPTION_KEY`); store keys only in untracked `.env`; redact secrets in `IngestionRun.error_message` & `SecurityAuditLog`. | Block deployment if any plaintext session or secret is found in repo or logs. |
| `R-04` | **MRKT** | Legal / Access | MRKT team does not grant official API access or docs differ from Phase 02 assumptions. | High | High | Keep `MrktAdapter` locked at `SourceStatus.NEEDS_APPROVAL` (`approved=False`). No scraping or unofficial endpoints. | Block `P8-T4` until written official authorization & docs exist. |
| `R-05` | **Market Sources** | Data Quality | Real POC data mixes with Phase 05 mock data (`mock_alpha`, `mock_beta`) or `Portals` is misregistered as `MOCK_ONLY`. | Low | High | Verify `DEFAULT_SOURCES` 4th tuple element (`is_read_only=True`); register `portals` as `NEEDS_APPROVAL`; enforce `is_test_mock=False` for real adapters and `include_mock=False` default (`422` in prod). | Reject any real-adapter DTO with `is_test_mock=True` or `Portals` row in `MOCK_ONLY`. |
| `R-06` | **Market Sources** | Data Quality / Concurrency | Uncalibrated TTL, incomplete `GiftIdentity` (`VAL-01`), or concurrent `upsert_listing_detailed` creating duplicate `PriceObservation` rows (no `FOR UPDATE` or DB unique guard yet). | Medium | Medium | Calibrate `SOURCE_FRESHNESS_TTL_SECONDS` per source; exclude `NULL`/empty attributes from exact match/floor/comparison/rules; add `SELECT ... FOR UPDATE` / atomic deduplication before concurrent ingestion. | Exclude unconfigured/incomplete records; block concurrent ingestion until atomic guard exists. |
| `R-07` | **TON Connect** | Security / Infra | Spoofed wallet ownership, `TON Proof` replay, unsupported `stateInit` contract layout, or `localhost` manifest unreachable by mobile Tonkeeper. | Medium | High | Enforce official TON Connect Proof spec; support approved wallet contracts only for `stateInit` key extraction; verify `address`, `network`, `domain`, `timestamp`, single-use Redis `nonce`, and Ed25519 sig; host manifest on reachable HTTPS URL. | Reject unsupported contracts and unverified/replayed proofs (`400`/`401`); never trust client-asserted addresses. |
| `R-08` | **TON Connect** | Financial / Custodial | Accidental financial transfer or storage of private keys/seed phrases. | Low | Critical | Separate `TON Proof` from Toncenter balance read; `build_sign_request()` preview only (`0` broadcasts); enforce schema/migration tests + static audit banning `private_key`/`seed_phrase`/`mnemonic`. | Block any PR/migration containing key columns or `sendTransaction`. |
