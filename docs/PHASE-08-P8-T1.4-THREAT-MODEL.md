# MRKT — Phase 08 / P8-T1.4-A: Wallet Linking Threat Model

**Project:** MRKT  
**Baseline Commit:** `4860729`  
**Date:** 2026-12-17  
**Status:** AWAITING FINAL REVIEW AND APPROVAL

---

## Threat Matrix (STRIDE / OWASP Aligned)

| Threat ID | Threat | Attack Vector | Impact | Mitigation |
|---|---|---|---|---|
| `TM-01` | **Spoofing / Domain & Address Format Bypass** | Client sends spoofed `domain_value` or links same wallet using `EQ...` vs `UQ...` vs `0:...`. | High | Backend enforces `settings.tonconnect_expected_domain`; normalizes all addresses to `{wc}:{64_hex}` before indexing/uniqueness (`409 WALLET_ALREADY_LINKED`). |
| `TM-02` | **Untrusted Client Network Context & Challenge Replay** | `TON Proof` signature does not bind `chain_id`, and both `chain_id` and `account_chain_id` come from an untrusted HTTP client that could be modified. | High | Treat both `chain_id` and `account_chain_id` as untrusted client context (not cryptographic evidence); check `request.chain_id == redis.chain_id == request.account_chain_id` to catch declared mismatches, and atomically delete single-use `nonce` to block challenge replay. Store `chain_id` only as declared context; forbid enabling financial transfers/signing from network-context comparisons. |
| `TM-03` | **Nonce Theft & Concurrent Replay** | User B steals User A's `nonce`, or two parallel requests race on the same `nonce`. | High | Nonce bound to `user_id`; atomic Lua `GET + user_id + DEL` allows 1 winner; post-`DEL` replays return unified `401 CHALLENGE_NOT_FOUND`. |
| `TM-04` | **DB Failure / Audit Desync** | DB fails after nonce consumption, or wallet links without an audit record. | Medium | Wallet insert + `TON_WALLET_LINKED` audit share one DB transaction; failure-audit failure never turns `4xx`/`5xx` into success; consumed nonce is never restored. |
| `TM-05` | **IDOR & Wallet Enumeration** | `OPERATOR` probes sequential `wallet_id` values belonging to other users. | High | Non-owned `{wallet_id}` returns **`404 Not Found`** externally while logging `UNAUTHORIZED_WALLET_ACCESS` internally; `ANALYST`/`VIEWER` get `403`. |
| `TM-06` | **Internal Crypto Metadata Exposure** | API leaks `public_key` or `state_init_hash` in list/verify responses. | Low | `public_key` and `state_init_hash` remain DB-internal only and are omitted from `LinkedWalletDTO`. |
| `TM-07` | **RPC Spoofing, Float Rounding & Cross-Network Cache Leak** | Untrusted RPC, `float` balance rounding, or balance cache shared between Mainnet and Testnet. | Medium | Allowlisted Mainnet/Testnet RPC URLs; `Decimal`; `<= 5s` timeout; 15s Redis cache keyed by `ton_balance:{chain_id}:{canonical_address}`. |
| `TM-08` | **Secret / Custodial Leakage** | Logging `nonce`, `signature`, `walletStateInit`, or storing private keys/seed phrases. | Critical | Sanitized `AuditService` + ban on logging proofs/nonces/`walletStateInit`; schema/static audit banning `private_key`/`seed_phrase`/`mnemonic`. |
