# MRKT — Phase 08 / P8-T1.2 Completion Audit: Official TON Wallet Test Vectors

**Project:** MRKT  
**Baseline Commit:** `4860729` (`feat: complete phase 07 authentication and authorization`)  
**Date:** 2026-12-17  
**Status:** COMPLETED (ALL 3 APPROVED CONTRACTS VERIFIED WITH OFFICIAL CODE BOCS)

---

## 1. Official Fixture Sources & Verified Code Hashes

All three compiled wallet code BOCs and data-cell layouts were retrieved directly from the official **`ton-org/ton` (`@ton/ton` v16.3.0)** repository and verified locally via `pytoniq_core.Cell.one_from_boc(...).hash.hex()`:

| Contract | Official Source (`@ton/ton v16.3.0`) | Verified SHA-256 Code Hash | Verified Data-Cell Public Key Bit Offset |
|---|---|---|---|
| **Wallet V3 R2** | `github.com/ton-org/ton/blob/master/src/wallets/v3/r2.ts` | `84dafa449f98a6987789ba232358072bc0f76dc4524002a5d0918b9a75d2d599` | **Bit 64** (`seqno:32` + `walletId:32` + `publicKey:256`) |
| **Wallet V4 R2** | `github.com/ton-org/ton/blob/master/src/wallets/v4/WalletContractV4.ts` | `feb5ff6820e2ff0d9483e7e0d62c817d846789fb4ae580c878866d959dabd5c0` | **Bit 64** (`seqno:32` + `walletId:32` + `publicKey:256` + `plugins:1`) |
| **Wallet V5 R1** | `github.com/ton-org/ton/blob/master/src/wallets/v5r1/WalletContractV5R1.ts` (from `ton-blockchain/wallet-contract-v5` commit `4fab977f4fae3a37c1aac216ed2b7e611a9bc2af`) | `20834b7b72b112147e1b2fb457b84e74d1a30f04f737d4f62a668e9552d2b72f` | **Bit 65** (`is_signature_allowed:1` + `seqno:32` + `walletId:32` + `publicKey:256` + `extensions:1`) |

- **Fixture File:** [`backend/tests/fixtures/ton_wallet_fixtures.py`](file:///d:/MRKT/backend/tests/fixtures/ton_wallet_fixtures.py)
- **Test File:** [`backend/tests/test_ton_proof_core.py`](file:///d:/MRKT/backend/tests/test_ton_proof_core.py)

---

## 2. Per-Contract Verification Results (No Mocking)

Each contract was tested end-to-end in `test_official_compiled_wallet_code_boc_end_to_end` using the real compiled Code BOC (without patching `APPROVED_CODE_HASHES`), real `StateInit` serialization, `contractAddress` derivation, bit-offset key extraction, `ton-proof-item-v2` canonical message, `SHA-256` digest, and `Ed25519` signature verification:

| Contract | BOC Parsing | Code Hash Match | StateInit & Address Derivation | Public Key Extraction | TON Proof Verification |
|---|---|---|---|---|---|
| **Wallet V3 R2** | PASS | PASS | PASS | PASS (offset 64) | **PASSED** |
| **Wallet V4 R2** | PASS | PASS | PASS | PASS (offset 64) | **PASSED** |
| **Wallet V5 R1** | PASS | PASS | PASS | PASS (offset 65) | **PASSED** |

---

## 3. What Was Proven vs. What Remains Unproven

### Proven in Code & Tests
- Exact Code Hash matching and fail-closed rejection for unknown Code Hashes / unsupported contracts (`WalletTg`, etc.).
- Exact `StateInit` parsing, `contractAddress` derivation, `account.publicKey` cross-check, and bit offsets `64` (`V3R2`/`V4R2`) and `65` (`V5R1`) against official `@ton/ton v16.3.0` contract code and data-cell builders.
- Full protocol bounds (`domain <= 128B`, `payload <= 128B`, `combined <= 222B`, dot check, `lengthBytes`), strict Base64 + `64-byte` Ed25519 signature check, timestamp freshness, and fail-closed error handling.

### Not Yet Proven (Belongs to `P8-T1.3+`)
- Live Tonkeeper browser/mobile `ton_proof` interoperability (intentionally excluded from `P8-T1.2`).
- Redis Lua single-use nonce consumption, PostgreSQL `linked_ton_wallets` persistence, FastAPI endpoints, and Angular `@tonconnect/ui` integration (deferred to `P8-T1.3+`).

---

## 4. Full Pytest & Git Verification
- **`pytest tests/test_ton_proof_core.py -v`:** **`16 passed, 1 warning in 0.30s`**
- **Full Backend Suite (`pytest -q`):** **`88 passed, 1 warning in 27.98s`**
- **`git diff --check`:** Exit Code `0` (clean).
