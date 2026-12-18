# MRKT — Phase 08 / P8-T1.3: TON Proof Challenge & Replay Protection Report

**Project:** MRKT  
**Baseline Commit:** `4860729` (`feat: complete phase 07 authentication and authorization`)  
**Design Reference:** `docs/PHASE-08-P8-T1.1-TON-CONNECT-DESIGN.md`  
**Date:** 2026-12-17  
**Status:** COMPLETED — AWAITING REVIEW BEFORE `P8-T1.4`

---

## 1. Files Added & Modified
- **Modified:**
  - [`backend/app/modules/wallets/ton_proof/exceptions.py`](file:///d:/MRKT/backend/app/modules/wallets/ton_proof/exceptions.py) — added `ChallengeErrorCode` (`CHALLENGE_NOT_FOUND`, `CHALLENGE_EXPIRED`, `CHALLENGE_USER_MISMATCH`, `INVALID_TON_PROOF`, `CHALLENGE_ALREADY_CONSUMED`, `REDIS_UNAVAILABLE`) and `TonProofChallengeError`.
  - [`backend/app/modules/wallets/ton_proof/__init__.py`](file:///d:/MRKT/backend/app/modules/wallets/ton_proof/__init__.py) — exported `TonProofChallengeService`, `TonProofChallengeDTO`, `TonProofChallengeError`, `ChallengeErrorCode`.
- **Added:**
  - [`backend/app/modules/wallets/ton_proof/challenge.py`](file:///d:/MRKT/backend/app/modules/wallets/ton_proof/challenge.py)
  - [`backend/tests/test_ton_proof_challenge.py`](file:///d:/MRKT/backend/tests/test_ton_proof_challenge.py)
  - [`docs/PHASE-08-P8-T1.3-CHALLENGE-REPLAY-REPORT.md`](file:///d:/MRKT/docs/PHASE-08-P8-T1.3-CHALLENGE-REPLAY-REPORT.md)

---

## 2. Redis Key & Challenge Design
- **Key Namespace:** `ton_proof:nonce:{nonce}` (created with `SET ... EX ttl NX`, preventing overwrites of active challenges).
- **Nonce Entropy:** `secrets.token_urlsafe(32)` (256-bit CSPRNG, `>= 43` characters; never logged).
- **TTL:** Default `300s`, enforced `1 <= ttl_seconds <= 300`.
- **Stored JSON:** `{"user_id": <int>, "chain": "-239"|"-3", "issued_at": "<utc_iso>", "expires_at": "<utc_iso>"}`.

---

## 3. Atomic Lua Script & Replay Protection Flow
1. **Non-Destructive Read (`GET`):** Checks key existence (`CHALLENGE_NOT_FOUND`), `user_id` match (`CHALLENGE_USER_MISMATCH` — never deletes original challenge), and `expires_at` (`CHALLENGE_EXPIRED`).
2. **Full `TonProofVerifier.verify()`:** Executes all protocol, `StateInit`, `contractAddress`, `publicKey`, and `Ed25519` checks **before** deleting the challenge (`INVALID_TON_PROOF` leaves the challenge intact).
3. **Atomic Lua Consumption (`_CONSUME_CHALLENGE_LUA`):**
   ```lua
   local raw = redis.call("GET", KEYS[1])
   if not raw then
       return "NOT_FOUND"
   end
   local ok, data = pcall(cjson.decode, raw)
   if not ok or not data or tostring(data["user_id"]) ~= ARGV[1] then
       return "USER_MISMATCH"
   end
   redis.call("DEL", KEYS[1])
   return "OK"
   ```
   - On concurrent requests, only the first caller receives `"OK"`; the second receives `"NOT_FOUND"` -> `CHALLENGE_ALREADY_CONSUMED`.
   - On `RedisError`, fails closed with `REDIS_UNAVAILABLE`.

---

## 4. Test Results (Real Redis `mrkt-redis`)
- **`pytest tests/test_ton_proof_challenge.py -v`:** **`7 passed, 1 warning in 1.60s`**
  - `test_issue_challenge_entropy_ttl_and_user_binding`: PASSED
  - `test_verify_and_consume_success_and_replay_rejected`: PASSED
  - `test_challenge_not_found_and_expired`: PASSED (logical expiry + real Redis `TTL=1s` eviction)
  - `test_user_mismatch_does_not_delete_original_challenge`: PASSED
  - `test_failed_ton_proof_does_not_consume_challenge`: PASSED
  - `test_redis_unavailable_fails_closed`: PASSED
  - `test_concurrent_verify_allows_exactly_one_consumer`: PASSED (2-thread `ThreadPoolExecutor` against real Redis: 1 `OK`, 1 `ERR`)
- **Full Backend Suite (`pytest -q`):** **`95 passed, 1 warning in 29.17s`**

---

## 5. Git Status & Remaining Constraints
- **`git diff --check`:** Exit Code `0`.
- **Remaining Scope (`P8-T1.4+`):** Database model/migration (`linked_ton_wallets`), FastAPI endpoints, `SecurityAuditLog` wiring, and Angular `@tonconnect/ui` integration remain intentionally unimplemented until `P8-T1.3` is reviewed and approved.
