# MRKT — Phase 08 / P8-T1.4-A: Wallet Linking Acceptance Matrix

**Project:** MRKT  
**Baseline Commit:** `4860729`  
**Date:** 2026-12-17  
**Status:** AWAITING FINAL REVIEW AND APPROVAL

---

## Single Consolidated Acceptance Table (`TC-WL-01` – `TC-WL-23`)

| Test ID | Scenario | Expected Outcome | Evidence |
|---|---|---|---|
| `TC-WL-01` | Valid wallet link (`V3R2`/`V4R2`/`V5R1`) | `201`; `linked_ton_wallets` (`chain_id: int` as declared linking context) + `TON_WALLET_LINKED` committed atomically; nonce deleted | Pytest API + PostgreSQL + Redis |
| `TC-WL-02` | Invalid `TON Proof` | `400`/`422` (`INVALID_TON_PROOF`); no DB row; nonce **not** consumed | Pytest API + Redis + DB |
| `TC-WL-03` | Expired or already-consumed `nonce` | Unified `401` (`CHALLENGE_NOT_FOUND`) | Pytest API + Redis |
| `TC-WL-04` | Another user links same active `(public_address, chain_id)` | `409 Conflict` (`WALLET_ALREADY_LINKED`); User A untouched | Pytest Partial Unique Index |
| `TC-WL-05` | Same user links multiple distinct wallets vs. duplicate active wallet | Distinct wallets allowed (`201`); duplicate active `(public_address, chain_id)` rejected (`409 WALLET_ALREADY_LINKED`) | Pytest DB assertion |
| `TC-WL-06` | Re-link wallet after unlink | Unlinked (`is_active=False`, `unlinked_at != NULL`) + new `TON Proof` -> `201` new active row | Pytest DB assertion |
| `TC-WL-07` | DB failure after atomic nonce consumption | `409 WALLET_ALREADY_LINKED` / `503 DATABASE_UNAVAILABLE` / `500 INTERNAL_SERVER_ERROR`; DB rolled back; nonce stays consumed | Pytest fault-injection + Redis |
| `TC-WL-08` | Inactive user (`is_active=False`) | `401` on all `/wallets/ton/*` endpoints | Pytest Auth test |
| `TC-WL-09` | Unauthorized role (`ANALYST`, `VIEWER`, Anonymous) | Anonymous -> `401`; `ANALYST`/`VIEWER` -> `403` | Pytest RBAC sweep |
| `TC-WL-10` | Cross-user wallet access (`GET`/`DELETE`/`balance`) | External **`404 Not Found`** + internal `UNAUTHORIZED_WALLET_ACCESS` audit log | Pytest ownership isolation |
| `TC-WL-11` | CSRF & Origin checks | Bearer-only works without CSRF; Cookie-auth rejects missing CSRF/bad Origin (`403`) | Pytest CSRF/Origin test |
| `TC-WL-12` | Redis unavailable | `503` (`REDIS_UNAVAILABLE`), fail-closed, no DB link | Pytest fault-injection |
| `TC-WL-13` | RPC unavailable on balance read | `503` (`RPC_UNAVAILABLE`); `linked_ton_wallets` stays `is_active=True` | Pytest `MockTransport` + DB |
| `TC-WL-14` | Mainnet (`-239`) vs. Testnet (`-3`) RPC routing & single-use challenge replay | Balance queries route to the RPC configured for the declared `linked_ton_wallets.chain_id`; once a challenge `nonce` is consumed, replaying that challenge (on the same or another network) is rejected (`401 CHALLENGE_NOT_FOUND`); RPC checks verify on-chain state on `chain_id` without claiming cryptographic network proof | Pytest network RPC + Redis |
| `TC-WL-15` | Concurrent link requests (same `nonce` or same wallet) | Exactly 1 succeeds (`201`), 1 fails (`401 CHALLENGE_NOT_FOUND` or `409 WALLET_ALREADY_LINKED`) | Pytest concurrency test |
| `TC-WL-16` | Angular sends spoofed/wrong `domain_value` | Backend enforces `settings.tonconnect_expected_domain` -> `400`/`422` (`INVALID_TON_PROOF`) | Pytest domain test |
| `TC-WL-17` | Untrusted `chain_id` / `account_chain_id` declared context mismatch | If `request.chain_id != redis.chain_id` OR `request.account_chain_id != redis.chain_id`, rejected (`400`/`422` `CHAIN_CONTEXT_MISMATCH`) before DB write (nonce not consumed); documents that matching client values is a consistency check on untrusted context, not cryptographic network proof | Pytest chain-context test |
| `TC-WL-18` | Nonexistent vs. expired vs. post-`DEL` consumed nonce | All return unified `401` (`CHALLENGE_NOT_FOUND`) | Pytest API + Redis |
| `TC-WL-19` | Address format normalization (`EQ...`, `UQ...`, `0:...`) | Normalized to identical lowercase `{wc}:{64_hex}`; blocks duplicate active link across formats | Pytest normalization test |
| `TC-WL-20` | `LinkedWalletDTO` field redaction | Response never contains `public_key` or `state_init_hash` | Pytest response schema check |
| `TC-WL-21` | Atomic `linked_ton_wallets` + `SecurityAuditLog` commit | Audit failure rolls back wallet insert; wallet failure rolls back audit; failed-attempt audit failure never converts failure into `201` | Pytest transaction atomicity |
| `TC-WL-22` | DB failure differentiation | Unique violation -> `409 WALLET_ALREADY_LINKED`; `OperationalError` -> `503 DATABASE_UNAVAILABLE`; unexpected -> `500 INTERNAL_SERVER_ERROR` | Pytest fault-injection |
| `TC-WL-23` | Redis 15s balance cache (`ton_balance:{chain_id}:{canonical_address}`) | Cache hit avoids RPC within 15s; distinct keys for `-239` vs `-3`; expires after 15s | Pytest + real Redis |
