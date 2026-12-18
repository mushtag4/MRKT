# MRKT — Phase 08 / P8-T1.2: TON Proof Verification Core Report

**Project:** MRKT  
**Baseline Commit:** `4860729` (`feat: complete phase 07 authentication and authorization`)  
**Design Reference:** `docs/PHASE-08-P8-T1.1-TON-CONNECT-DESIGN.md`  
**Date:** 2026-12-17  
**Status:** CORE IMPLEMENTED — PENDING OFFICIAL CAPTURED TEST VECTORS (NOT MARKED COMPLETE)

---

## 1. Dependencies Installed & Verified (`backend/.venv` + `requirements.txt`)
- **`pytoniq-core==0.2.1`** (`pytoniq-core>=0.2.1,<1.0.0`) — TON Cells, BOC (`Cell.one_from_boc`), `StateInit.deserialize`, `Address`, `Slice`.
- **`PyNaCl==1.6.2`** (`PyNaCl>=1.6.0,<2.0.0`) — Ed25519 signature verification via `libsodium` (`nacl.signing.VerifyKey`).
- `pip check`: `No broken requirements found.`

---

## 2. Files Added & Modified
- **Modified:** [`backend/requirements.txt`](file:///d:/MRKT/backend/requirements.txt)
- **Added:**
  - [`backend/app/modules/wallets/ton_proof/__init__.py`](file:///d:/MRKT/backend/app/modules/wallets/ton_proof/__init__.py)
  - [`backend/app/modules/wallets/ton_proof/exceptions.py`](file:///d:/MRKT/backend/app/modules/wallets/ton_proof/exceptions.py)
  - [`backend/app/modules/wallets/ton_proof/contracts.py`](file:///d:/MRKT/backend/app/modules/wallets/ton_proof/contracts.py)
  - [`backend/app/modules/wallets/ton_proof/verifier.py`](file:///d:/MRKT/backend/app/modules/wallets/ton_proof/verifier.py)
  - [`backend/tests/test_ton_proof_core.py`](file:///d:/MRKT/backend/tests/test_ton_proof_core.py)
  - [`docs/PHASE-08-P8-T1.2-TON-PROOF-CORE-REPORT.md`](file:///d:/MRKT/docs/PHASE-08-P8-T1.2-TON-PROOF-CORE-REPORT.md)

---

## 3. Implemented Responsibilities (`TonProofVerifier`)
1. **Protocol Limits (Fail-Fast):** `domain <= 128B`, `payload <= 128B`, `domain + payload <= 222B`, `domain.lengthBytes` match, dot check in domain, strict Base64 decoding, exact `64-byte` Ed25519 signature.
2. **Canonical Message & Digest:** `ton-proof-item-v2/` + `int32_be(workchain)` + `32B address_hash` + `uint32_le(domain_len)` + `domain` + `uint64_le(timestamp)` + `payload`; wrapped with `sha256(0xffff || "ton-connect" || sha256(message))`.
3. **Ed25519 Verification:** `nacl.signing.VerifyKey.verify(digest, signature)`.
4. **StateInit & Contract Verification (Fail-Closed):**
   - Derives `contractAddress` (`root_cell.hash == expected_hash_part`).
   - Matches `code_cell.hash` against `APPROVED_CODE_HASHES`:
     - `wallet_v3r2`: `84dafa449f98a6987789ba232358072bc0f76dc4524002a5d0918b9a75d2d599`
     - `wallet_v4r2`: `feb5ff6820e2ff0d9483e7e0d62c817d846789fb4ae580c878866d959dabd5c0`
     - `wallet_v5r1`: `20834b7b72b112147e1b2fb457b84e74d1a30f04f737d4f62a668e9552d2b72f`
   - Extracts public key at bit offset `64` (`v3r2`/`v4r2`) or `65` (`v5r1`).
   - Verifies `account.publicKey` match if supplied.
   - Rejects unknown code hashes and unsupported wallets (`TonProofUnsupportedContractError`).

---

## 4. Test Results & Honest Vector Status
- **`pytest tests/test_ton_proof_core.py -v`:** **`13 passed, 1 warning in 0.32s`**
- **Full Backend Suite (`pytest -q`):** **`85 passed, 1 warning in 28.65s`**
- **Important Blocker / Transparency Note:**
  - The 13 unit tests use **synthetic specification-derived vectors** (built via `pytoniq-core` + `PyNaCl` using `ton.org` Code Hashes and data-cell offsets, with `APPROVED_CODE_HASHES` patched in-test for synthetic dummy code cells).
  - Real compiled contract bytecode BOCs / official captured `ton_proof` JSON Test Vectors for `wallet_v3r2`, `wallet_v4r2`, and `wallet_v5r1` are **not yet verified** in this offline environment.
  - Accordingly, all 3 contracts remain **pending official captured Test Vectors** before `P8-T1.2` can be declared fully complete.
