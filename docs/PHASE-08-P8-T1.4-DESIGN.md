# MRKT — Phase 08 / P8-T1.4-A: TON Wallet Linking — Architecture & API Design

**Project:** MRKT  
**Baseline Commit:** `4860729` (`feat: complete phase 07 authentication and authorization`)  
**Alembic Head:** `4e462d60c8f8`  
**Document Type:** Architecture & API Design (NO IMPLEMENTATION)  
**Date:** 2026-12-17  
**Status:** AWAITING FINAL REVIEW AND APPROVAL

**Official TON References:**
- `https://docs.ton.org/applications/ton-connect/how-to/ton-proof`
- `https://docs.ton.org/applications/ton-connect/get-started`

---

## 1. Approved Owner Decisions

1. **Multi-Wallet per User:** A single MRKT user **may** link multiple active TON wallets.
2. **Global Active Uniqueness:** The same active `(public_address, chain_id)` **cannot** be linked to more than one MRKT user simultaneously.
3. **Manifest Hosting:** Fixed **Staging HTTPS** URL for `tonconnect-manifest.json`.
4. **Balance Cache:** Redis balance cache with **15-second TTL**, keyed by `ton_balance:{chain_id}:{canonical_address}`.
5. **No Financial Operations:** Zero financial transactions, purchases, or transaction signing are approved.

---

## 2. Database Design: `linked_ton_wallets` (PostgreSQL 16)

- **Network Identifier (`chain_id: SmallInteger`):** Stores `-239` (Mainnet) or `-3` (Testnet) as the **declared linking-context network** (verified against the Challenge's `chain_id` and SDK `account.chain`, **not** a field proven by the `TON Proof` cryptographic signature).
- **Address Normalization:** Every incoming `account.address` is parsed via `pytoniq_core.Address` (`workchain in {0, -1}`, 32-byte hash) and normalized to canonical lowercase `{workchain}:{64_hex}` before indexing, uniqueness checks, DB storage, or RPC calls.
- **Internal Fields:** `public_key` and `state_init_hash` are DB-internal only and omitted from `LinkedWalletDTO`.

| Field | Decision | Type | Justification |
|---|---|---|---|
| `id` | **Required** | `BigInteger` PK | Primary key. |
| `user_id` | **Required** | `BigInteger` FK (`users.id`, `ON DELETE RESTRICT`) | Binds wallet ownership to MRKT user. |
| `public_address` | **Required** | `String(128)` `NOT NULL` | Normalized canonical raw `{workchain}:{64_hex}`. |
| `workchain` | **Required** | `SmallInteger` `NOT NULL` | `0` or `-1`. |
| `chain_id` | **Required** | `SmallInteger` `NOT NULL` | Declared linking-context network (`-239` Mainnet or `-3` Testnet). |
| `wallet_version` | **Required** | `String(32)` `NOT NULL` | `wallet_v3r2`, `wallet_v4r2`, or `wallet_v5r1`. |
| `wallet_app` | **Optional** | `String(64)` `NULL` | Informational UI label (untrusted metadata). |
| `public_key` | **Required (Internal)** | `String(64)` `NOT NULL` | Internal 32-byte Ed25519 hex; omitted from `LinkedWalletDTO`. |
| `state_init_hash` | **Optional (Internal)** | `String(64)` `NULL` | Internal `StateInit` root hash; omitted from `LinkedWalletDTO`. |
| `ton_proof_verified_at` | **Required** | `DateTime(timezone=True)` `NOT NULL` | UTC timestamp of verified `TON Proof`. |
| `is_active` | **Required** | `Boolean` `NOT NULL` default `True` | Soft-unlink flag; inactive rows are never treated as verified. |
| `created_at` | **Required** | `DateTime(timezone=True)` `NOT NULL` | Creation UTC timestamp. |
| `updated_at` | **Required** | `DateTime(timezone=True)` `NOT NULL` | Update UTC timestamp. |
| `unlinked_at` | **Required (Nullable)** | `DateTime(timezone=True)` `NULL` | Unlink UTC timestamp (`is_active=False`). |

- **Partial Unique Index:** `uq_linked_ton_wallets_active_address` on `(public_address, chain_id)` `WHERE is_active IS TRUE`.
- **CheckConstraints:** `chain_id IN (-239, -3)`, `workchain IN (0, -1)`, `wallet_version IN ('wallet_v3r2', 'wallet_v4r2', 'wallet_v5r1')`, `(is_active IS TRUE AND unlinked_at IS NULL) OR (is_active IS FALSE AND unlinked_at IS NOT NULL)`.
- **Index:** `ix_linked_ton_wallets_user_active` on `(user_id, is_active)`.
- **Migration:** New Alembic revision with `down_revision = "4e462d60c8f8"`.

---

## 3. TON Connect SDK Mapping & Network Security

### 3.1 Frontend SDK Preparation & Reply Handling (`@tonconnect/ui`)
Before opening the wallet connection modal (`tonConnectUI.openModal()`), Angular requests a fresh `nonce` from `POST /api/v1/wallets/ton/challenge` and configures the proof request using the official SDK signature:
```ts
tonConnectUI.setConnectRequestParameters({
  state: 'ready',
  value: { tonProof: nonce },
});
```
When the wallet responds (`onStatusChange(wallet)`), Angular inspects `wallet.connectItems?.tonProof`:
- If `tonProof` contains `'error' in tonProof` (connect-item error) or is missing, Angular aborts linking, displays a clear error, and requests a new challenge if retrying.
- If `tonProof.proof` is present, Angular maps the SDK reply into two **independent** network fields + proof fields for `POST /api/v1/wallets/ton/verify`:
  - `chain_id`: the MRKT-selected challenge network (`-239` | `-3`)
  - `account_chain_id`: `Number(wallet.account.chain)` (`-239` | `-3`, parsed from `account.chain`)
  - `address`: `wallet.account.address`
  - `account_public_key`: `wallet.account.publicKey ?? null`
  - `wallet_state_init`: `wallet.account.walletStateInit`
  - `timestamp`: `wallet.connectItems.tonProof.proof.timestamp`
  - `domain_length_bytes`: `wallet.connectItems.tonProof.proof.domain.lengthBytes`
  - `domain_value`: `wallet.connectItems.tonProof.proof.domain.value`
  - `payload`: `wallet.connectItems.tonProof.proof.payload`
  - `signature`: `wallet.connectItems.tonProof.proof.signature`

### 3.2 TON Proof & Network ID Security (Official Spec & Untrusted Client Context)
- Per `https://docs.ton.org/applications/ton-connect/how-to/ton-proof`, the `ton-proof-item-v2` signature binds `workchain`, `address_hash`, `domain`, `timestamp`, and `payload` — **`chain_id` is NOT included in the signed message**.
- **Client-Supplied Network Context Is Untrusted:** Both `chain_id` and `account_chain_id` arrive through the client HTTP request. Although `account_chain_id` is populated by Angular from TON Connect SDK's `account.chain`, a modified client can alter the HTTP request, so **both values must be treated as untrusted client-supplied context** (never as independent cryptographic evidence).
- Comparing `request.chain_id == redis_chain_id == request.account_chain_id` detects declared context mismatches, **but does NOT cryptographically prove the wallet's network**.
- The **single-use Redis `nonce`** prevents reusing the same challenge once consumed.
- `linked_ton_wallets.chain_id` is stored strictly as the **declared connection context** associated with the wallet link.
- RPC checks may verify account/contract state on the selected network, but must **not** be described as cryptographic proof of the `TON Proof` network.
- **Security Scope:** Wallet linking proves control of the wallet address through `TON Proof` under the verified domain, timestamp, and single-use payload — **it does not prove network identity cryptographically**. No financial transaction, purchase, transfer, or transaction signing may be enabled based on these network-context comparisons; any future requirement for stronger network assurance must undergo a separate technical security design and approval.

---

## 4. Linking Lifecycle & Audit Atomicity

```mermaid
sequenceDiagram
    participant U as MRKT User (Angular)
    participant UI as "@tonconnect/ui"
    participant W as Tonkeeper Wallet
    participant API as FastAPI Backend
    participant R as Redis (P8-T1.3)
    participant DB as PostgreSQL

    U->>API: POST /api/v1/wallets/ton/challenge { chain_id }
    API->>R: SET ton_proof:nonce:{nonce} (EX 300, NX, user_id, chain_id)
    API-->>U: 201 { nonce, chain_id, ttl_seconds, expires_at }
    U->>UI: tonConnectUI.setConnectRequestParameters({ state: 'ready', value: { tonProof: nonce } })
    UI->>W: openModal() -> Connect + ton_proof
    W-->>UI: Return account + connectItems.tonProof.proof (or error)
    UI->>API: POST /api/v1/wallets/ton/verify { chain_id, account_chain_id, ... }
    API->>R: GET nonce -> verify user_id & request.chain_id == redis.chain_id == request.account_chain_id
    API->>API: TonProofVerifier.verify(expected_domain=settings.tonconnect_expected_domain)
    API->>R: Atomic Lua GET + user_id + DEL
    alt Atomic consume OK
        API->>DB: BEGIN -> INSERT linked_ton_wallets + INSERT SecurityAuditLog(TON_WALLET_LINKED) -> COMMIT
        alt IntegrityError
            DB-->>API: ROLLBACK -> 409 WALLET_ALREADY_LINKED
        else OperationalError
            DB-->>API: ROLLBACK -> 503 DATABASE_UNAVAILABLE
        else Unexpected Error
            DB-->>API: ROLLBACK -> 500 INTERNAL_SERVER_ERROR
        end
    end
```

- `INSERT linked_ton_wallets` and `TON_WALLET_LINKED` succeed or roll back **together** inside one DB transaction. Failure of logging a failed attempt never turns an error into a success. Never log `nonce`, `signature`, or `walletStateInit`. Unified `401` (`CHALLENGE_NOT_FOUND`) is returned after Lua `DEL`.

---

## 5. API Contracts (`/api/v1/wallets/ton`)

All endpoints require `Authorization: Bearer <access_token>`. `user_id` is taken strictly from `current_user.id`.

| Endpoint | RBAC | Request DTO | Response DTO & Status Codes | Rate Limit & Audit |
|---|---|---|---|---|
| `POST /challenge` | `OPERATOR`, `ADMIN` | `{ chain_id: -239 \| -3 }` | `201`: `{ nonce, chain_id, ttl_seconds, expires_at }` · `400/422` · `401` · `403` · `429` · `503` (`REDIS_UNAVAILABLE`) | `10/min/user` · `TON_PROOF_CHALLENGE_ISSUED` |
| `POST /verify` | `OPERATOR`, `ADMIN` | `{ address: str, chain_id: -239 \| -3, account_chain_id: -239 \| -3, account_public_key?: str, wallet_state_init: str, timestamp: int, domain_value: str, domain_length_bytes: int, payload: str, signature: str, wallet_app?: str }` | `201`: `LinkedWalletDTO` · `400/422` (`INVALID_TON_PROOF` / `CHAIN_CONTEXT_MISMATCH`) · `401` (`CHALLENGE_NOT_FOUND`) · `403` (`CHALLENGE_USER_MISMATCH`) · `409` (`WALLET_ALREADY_LINKED`) · `503` (`REDIS_UNAVAILABLE`/`DATABASE_UNAVAILABLE`) · `500` (`INTERNAL_SERVER_ERROR`) | `10/min/user` · Atomic `TON_WALLET_LINKED` / `TON_WALLET_LINK_FAILED` |
| `GET /` | `OPERATOR` (own), `ADMIN` (own or `?user_id=`) | Query: `include_inactive: bool = False` | `200`: `{ items: list[LinkedWalletDTO] }` (`id, public_address, workchain, chain_id, wallet_version, wallet_app, ton_proof_verified_at, is_active, created_at, unlinked_at`) | `ADMIN` cross-user audit |
| `DELETE /{wallet_id}` | `OPERATOR` (own), `ADMIN` (any) | Path: `wallet_id: int` | `200`: `{ id, is_active: false, unlinked_at }` · `404` (missing or non-owned) | `TON_WALLET_UNLINKED` / `UNAUTHORIZED_WALLET_ACCESS` |
| `GET /{wallet_id}/balance` | `OPERATOR` (own), `ADMIN` (any) | Path: `wallet_id: int` | `200`: `{ wallet_id, public_address, chain_id, balance_ton: str, balance_nanotons: str, fetched_at, cached: bool, source }` · `404` · `503` (`RPC_UNAVAILABLE`) | `20/min/user` · 15s Redis cache (`ton_balance:{chain_id}:{canonical_address}`) |
