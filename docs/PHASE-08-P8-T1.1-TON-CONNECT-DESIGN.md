# MRKT — Phase 08 / P8-T1.1: TON Connect Proof Design & Implementation Readiness

**Project:** MRKT  
**Baseline Commit:** `4860729` (`feat: complete phase 07 authentication and authorization`)  
**Document Type:** Technical Design & Readiness (NO IMPLEMENTATION)  
**Date:** 2026-12-17  
**Status:** AWAITING REVIEW AND APPROVAL

---

## 1. Architecture & Strict Stage Separation

The Keeper / TON Connect integration is an **independent, non-custodial wallet track** with zero financial execution or transaction signing in Phase 08.

```mermaid
flowchart LR
    Auth["1. MRKT User Auth (JWT + RBAC)"] --> Challenge["2. POST /ton-connect/challenge (Redis Nonce)"]
    Challenge --> UI["3. Angular @tonconnect/ui + setConnectRequestParameters(tonProof)"]
    UI --> Wallet["4. Tonkeeper Signs ton_proof"]
    Wallet --> Verify["5. POST /ton-connect/verify (TON Proof Spec)"]
    Verify --> Link["6. Persist linked_ton_wallets (user_id + public_address)"]
    Link --> Balance["7. GET /{wallet_id}/balance (Network-Aware Public RPC)"]
```

### Three Strictly Separated Responsibilities
1. **Wallet Ownership Proof (`TON Proof`):** Cryptographic verification that the caller controls the private key of the claimed TON address, bound to a single-use server nonce.
2. **Wallet Linking (`linked_ton_wallets`):** Persisting `(user_id, public_address, chain)` in PostgreSQL only after full verification and atomic nonce consumption.
3. **Public Balance Retrieval (Network-Aware RPC):** Independent read-only on-chain query using the verified `public_address` (`TonConnectWalletAdapter.get_public_balance_ton()`). Balance reading never proves ownership, and RPC failure never invalidates wallet linking or proof state.

---

## 2. TON Proof Verification & Protocol Limits (Official TON Connect Spec)

### 2.1 Pre-Crypto Protocol & Input Validation (Fail-Fast)
Before executing any cryptographic verification, reject malformed inputs (`400`/`422`):
- **`domain`:** UTF-8 byte length `<= 128 bytes`; `domain.lengthBytes == len(utf8(domain.value))`; must be a valid dApp domain containing `.` (dot) per spec (or explicit dev allowlist) and match `TONCONNECT_EXPECTED_DOMAIN`.
- **`payload`:** UTF-8 byte length `<= 128 bytes`.
- **Combined length:** `len(utf8(domain.value)) + len(utf8(payload)) <= 222 bytes`.
- **`signature`:** Valid Base64 decoding; decoded Ed25519 signature length **must equal exactly `64 bytes`**.
- **`timestamp`:** Unix seconds within `now_utc - 300s <= timestamp <= now_utc + 30s`.
- **`account.address` & `account.chain`:** Valid TON address `(workchain, hash_part)` normalized to `{workchain}:{hex_hash}`; `chain` must match allowed networks (`-239` mainnet or `-3` testnet).

### 2.2 StateInit, Contract Address Derivation & Public Key Extraction
- **Address Derivation:** Compute `derived = contractAddress(workchain, stateInit)` (via `hash(stateInit)` root cell) and verify `derived == account.address` (both workchain and 32-byte hash part).
- **Approved Wallet Contracts Only (No Uniform `StateInit` Assumption):**
  Only contracts with a documented SHA-256 Code Hash and tested data-cell parser are supported in v1:
  - **`wallet_v3r2`:** `84dafa449f98a6987789ba232358072bc0f76dc4524002a5d0918b9a75d2d599` (per `ton.org` TON Connect reference)
  - **`wallet_v4r2`:** `feb5ff6820e2ff0d9483e7e0d62c817d846789fb4ae580c878866d959dabd5c0` (per `ton.org` TON Connect reference)
  - **`wallet_v5r1` (W5):** `20834b7b72b112147e1b2fb457b84e74d1a30f04f737d4f62a668e9552d2b72f` (per `ton.org` TON Connect reference)
- **Strict Rejection Policy:**
  - If `walletStateInit` is missing, its Code Hash is unknown, or no tested parser exists for that version -> **reject (`400`/`422`)**.
  - **Compatibility Constraints:** `WalletTg` (Telegram Wallet), multisig/custom smart-contract wallets, and other unlisted contracts are **explicitly unsupported** in v1; `get_public_key` RPC fallback is **not** implemented in this step.
- **Public Key Cross-Check:** If `account.publicKey` is provided in the payload, verify `extracted_public_key == account.publicKey`; reject (`401`) on mismatch.

### 2.3 Canonical Message, Digest & Ed25519 Verification
```text
message =
  utf8("ton-proof-item-v2/")
  || int32_be(address.workchain)
  || bytes32(address.hash_part)
  || uint32_le(len(utf8(domain.value)))
  || utf8(domain.value)
  || uint64_le(timestamp)
  || utf8(payload)

digest = sha256(0xffff || utf8("ton-connect") || sha256(message))
```
Verify the 64-byte Ed25519 signature over `digest` using the `public_key` extracted from the verified `walletStateInit`.

---

## 3. Nonce Security (Read-Verify-Atomic-Consume)

To prevent invalid-proof attacks from burning a valid nonce before verification while guaranteeing single-use under concurrency:

- **Generation & Storage:** `secrets.token_urlsafe(32)` stored in Redis at `ton_proof:nonce:{nonce}` with JSON `{"user_id": current_user.id, "chain": requested_chain, "issued_at": utc_iso}` and `EX=300` (`TTL <= 300s`).
- **Required 3-Step Verification Flow (NOT `GETDEL` before verification):**
  1. **Non-destructive Read (`GET`):** Read `ton_proof:nonce:{nonce}` without deleting it; verify it exists and `stored.user_id == current_user.id` (`401`/`403` + `SecurityAuditLog` on missing or user mismatch).
  2. **Full `TON Proof` Verification:** Execute all protocol, `StateInit`, `contractAddress`, `publicKey`, and Ed25519 signature checks (Section 2). If verification fails, return `401` without consuming the nonce via a premature delete.
  3. **Atomic Single-Use Consumption (Lua Script):** Only *after* `TON Proof` succeeds, execute an atomic Redis Lua script that checks `GET(key)` exists, verifies `user_id == current_user.id`, and calls `DEL(key)` in one atomic operation.
- **Concurrency & Replay Guarantee:** If two concurrent `verify` requests arrive with the same `nonce`, both may pass Step 2, but **only one** succeeds in Step 3's atomic Lua `GET+DEL`; the second receives `0` (already consumed) -> `401` + `SecurityAuditLog` (`TON_PROOF_REPLAY`). Another user cannot consume a `nonce` belonging to a different `user_id`.

---

## 4. Database Design (`linked_ton_wallets`)

Introduced **only** during `P8-T1` implementation via a dedicated Alembic migration:

| Column | Type | Constraints |
|---|---|---|
| `id` | `BigInteger` | PK, autoincrement |
| `user_id` | `BigInteger` | `ForeignKey("users.id", ondelete="RESTRICT")`, `NOT NULL`, indexed |
| `public_address` | `String(128)` | `NOT NULL` (canonical raw `workchain:hex`) |
| `chain` | `String(16)` | `NOT NULL`, `CheckConstraint("chain IN ('-239', '-3')")` |
| `wallet_app` | `String(64)` | `NOT NULL` |
| `ton_proof_verified_at` | `DateTime(timezone=True)` | `NOT NULL` |
| `is_active` | `Boolean` | `NOT NULL`, default `True` |
| `created_at` | `DateTime(timezone=True)` | `NOT NULL`, default UTC now |

- **Uniqueness Policy:** Partial Unique Index `uq_linked_ton_wallets_active_address` on `(public_address, chain)` `WHERE is_active IS TRUE` (`409 Conflict` if already actively linked to another account). Index `ix_linked_ton_wallets_user_active` on `(user_id, is_active)`.
- **Zero Custodial Secrets:** No `private_key`, `seed_phrase`, or `mnemonic` columns; enforced by Schema/Model/Migration tests and Static Audit.

---

## 5. API Design, RBAC & CSRF Alignment (Phase 07)

All endpoints live under `/api/v1/wallets/ton-connect` and require `Authorization: Bearer <access_token>` (Phase 07 JWT Bearer auth).

| Endpoint | Purpose | RBAC | Auth & CSRF Rule | Audit Log Event |
|---|---|---|---|---|
| `POST /challenge` | Issue Redis `ton_proof` nonce (`TTL <= 300s`) | `OPERATOR`, `ADMIN` | Bearer JWT (no CSRF required for Bearer-only) | `TON_PROOF_CHALLENGE_ISSUED` |
| `POST /verify` | Verify `TON Proof` & link wallet to `current_user.id` | `OPERATOR`, `ADMIN` | Bearer JWT; if Cookie-auth is ever enabled, enforce `verify_cookie_csrf_and_origin` | `TON_WALLET_LINKED` / `TON_PROOF_FAILED` |
| `GET /` | List active linked wallets (`OPERATOR`: own only; `ADMIN`: own or admin filter) | `OPERATOR`, `ADMIN` | Bearer JWT | — |
| `DELETE /{wallet_id}` | Deactivate (`is_active=False`) own wallet (`ADMIN` may unlink any) | `OPERATOR` (owner), `ADMIN` | Bearer JWT (+ `verify_cookie_csrf_and_origin` if Cookie-auth) | `TON_WALLET_UNLINKED` |
| `GET /{wallet_id}/balance` | Read public balance via network-aware RPC | `OPERATOR` (owner), `ADMIN` | Bearer JWT | — |

- **Bearer vs. Cookie Authentication:** Per Phase 07 (`auth.py`), `verify_cookie_csrf_and_origin` applies **only** to cookie-authenticated endpoints (`/auth/refresh`, `/auth/logout`). Do **not** require `X-CSRF-Token` on `Bearer`-only requests as a protocol requirement; apply `verify_cookie_csrf_and_origin` only if cookie authentication is used.
- **`ANALYST` & `VIEWER` Policy:** Explicitly **denied (`403`)** on all `/wallets/ton-connect` endpoints (matching Phase 07 RBAC where `ANALYST` is limited to read-only market/monitoring/own-opportunities and `wallets` management belongs strictly to `OPERATOR` [own] and `ADMIN` [all/audit]).
- **Owner Isolation:** `user_id` is always derived from `current_user.id`. Cross-user access by non-`ADMIN` returns `403` and logs `UNAUTHORIZED_WALLET_ACCESS` in `SecurityAuditLog`.

---

## 6. Frontend Design (`@tonconnect/ui`)

- **Manifest Reachability:** `tonconnect-manifest.json` must be hosted at a URL reachable by the wallet app (HTTPS staging/tunnel for mobile Tonkeeper; `localhost` only for same-machine browser extensions).
- **Flow:** Request `nonce` -> `tonConnectUI.setConnectRequestParameters({ state: 'ready', value: { tonProof: nonce } })` -> `openModal()` -> extract `wallet.connectItems?.tonProof` -> `POST /verify`.
- **UI States (Arabic RTL Dark Theme):** `UNVERIFIED` / `VERIFYING` / `VERIFIED` / `FAILED`, formatted address, network (`Mainnet -239` / `Testnet -3`), `Decimal` balance + `fetched_at` UTC, and clean error/cancel/disconnect handling.

---

## 7. Network-Aware Public Balance Retrieval

- **Network-to-RPC Routing (No Secrets in Code):**
  - `-239` (Mainnet) -> `settings.toncenter_mainnet_rpc_url` (e.g. `https://toncenter.com/api/v2`, optional API key from `.env` only).
  - `-3` (Testnet) -> `settings.toncenter_testnet_rpc_url` (e.g. `https://testnet.toncenter.com/api/v2`, optional API key from `.env` only).
  - Reject unknown `chain` (`400`). Never mix Mainnet and Testnet endpoints or balances.
- **Precision & Isolation:** `Decimal(str(nanotons)) / Decimal("1000000000")`; strict timeout (`<= 5s`). RPC failure (`503`) never alters `linked_ton_wallets` or `ton_proof_verified_at`.

---

## 8. Test Matrix (Planned Offline & Unit/Concurrency Tests — Not Yet Executed)

| Test ID | Scenario | Expected Result |
|---|---|---|
| `T-TON-01` | Valid `TON Proof` for approved `wallet_v3r2` / `v4r2` / `v5r1` | `200`, wallet linked to `current_user.id`, nonce deleted atomically |
| `T-TON-02` | `contractAddress(workchain, stateInit)` != `account.address` | `401` rejected |
| `T-TON-03` | `account.publicKey` != public key extracted from `stateInit` | `401` rejected |
| `T-TON-04` | Unknown `StateInit` Code Hash or unsupported contract (`WalletTg`) | `400`/`422` rejected |
| `T-TON-05` | `domain > 128B`, `payload > 128B`, `domain + payload > 222B`, `lengthBytes` mismatch, or domain without `.` | `400`/`422` rejected before crypto |
| `T-TON-06` | Malformed Base64 signature or decoded signature length != `64 bytes` | `400`/`422` rejected before crypto |
| `T-TON-07` | Expired `timestamp` or invalid Ed25519 signature | `401` rejected |
| `T-TON-08` | Two concurrent `POST /verify` requests with the same `nonce` | Exactly 1 succeeds (`200`), 1 fails (`401` replay) |
| `T-TON-09` | User B attempts to consume User A's `nonce` | `403` rejected + `SecurityAuditLog` recorded; User A's nonce not stolen |
| `T-TON-10` | Nonce reuse after failed `TON Proof` vs. after succeeded `TON Proof` | Failed proof does not silently leak/bypass; succeeded proof prevents replay (`401`) |
| `T-TON-11` | `ANALYST` / `VIEWER` access or `OPERATOR` accessing another user's `{wallet_id}` | `403` rejected + `SecurityAuditLog` |
| `T-TON-12` | RPC timeout/`5xx` on Mainnet (`-239`) and Testnet (`-3`) balance endpoints | `503` returned; `linked_ton_wallets` remains intact |
