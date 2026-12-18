# MRKT — P8-T1.4-B Step 3.1: API Contracts & Schemas Design

**Project:** MRKT  
**Baseline Commit:** `4860729`  
**Alembic Head:** `5bc4e4648437` (`linked_ton_wallets`)  
**Document Type:** API Contracts & Schemas Design (Reconciled with Implementation)  
**Date:** 2026-12-18  
**Status:** APPROVED / CLOSED — OWNER APPROVAL  

> **Revision Note (2026-12-18 — Step 3.1 Reconciliation):** Reconciled contract error codes (`422`, `429`, `500`, `503`), fixed 9-decimal `balance_ton` JSON serialization, `Settings`-driven worker/fallback rate-limit fields, shared Redis pool lifecycle, and `TonConnectWalletAdapter.get_public_balance_nanotons()` reuse with the actual implementation. Owner-approved and closed.

---

## 1. Architectural Alignment & Existing Code Mapping

- **Router Prefix:** `APIRouter(prefix="/wallets/ton", tags=["ton-wallets"])` mounted under `settings.api_v1_prefix` (`/api/v1`) in `backend/app/api/v1/router.py`.
- **Auth & RBAC Dependencies (`backend/app/modules/auth/dependencies.py`):**
  - `require_roles("ADMIN", "OPERATOR")` (wraps `get_current_active_user` -> `401` for anonymous/inactive users, `403` + `RBAC_ACCESS_DENIED` for `ANALYST`/`VIEWER`).
  - `get_client_ip(request)` for `SecurityAuditLog`.
- **CSRF Rule (Phase 07 Alignment):**
  - All 5 endpoints use `Authorization: Bearer <access_token>` (`HTTPBearer`). Per Phase 07, **Bearer-only requests do not require `X-CSRF-Token`**; `verify_cookie_csrf_and_origin` applies only if Cookie authentication is ever enabled.
- **Strict Input & Privacy Rules:**
  - Request schemas use `ConfigDict(extra="forbid")` so client-supplied `user_id` or unknown fields are rejected with `422`.
  - `user_id` is **always** taken from `current_user.id`.
  - `public_key`, `state_init_hash`, `signature`, and `wallet_state_init` are **never** returned in any Response DTO or logged in `SecurityAuditLog`.
  - `chain_id` and `account_chain_id` are treated as **untrusted client-supplied context**; `TON Proof` does **not** cryptographically prove Network ID.
- **Shared Redis Pool Lifecycle (`backend/app/core/redis.py` & `backend/app/main.py`):** `get_redis_client()` returns clients backed by a shared thread-safe `ConnectionPool` (`auto_close_connection_pool=False`) with explicit `socket_connect_timeout` and `socket_timeout` (`2.0s` defaults). `borrow_redis_client()` leaves caller-injected test clients open while releasing temporary per-operation clients deterministically, and FastAPI `lifespan` calls `close_redis_pools()` on shutdown.

---

## 2. Endpoint Contracts

### 2.1 `POST /api/v1/wallets/ton/challenge`
- **Service Mapping:** Calls `TonProofChallengeService.issue_challenge(user_id=current_user.id, chain=str(body.chain_id))` + `AuditService.log_event(..., action="TON_PROOF_CHALLENGE_ISSUED")`, guarded by `enforce_ton_wallet_rate_limit("challenge")` (runs strictly after `require_roles("ADMIN", "OPERATOR")`).
- **Auth / RBAC / CSRF:** Bearer JWT (`ADMIN`, `OPERATOR`); no CSRF on Bearer-only.
- **Request Schema (`TonChallengeRequestSchema`, `extra="forbid"`):**
  - `chain_id: Literal[-239, -3]` (required; declared linking-context network).
- **Response Schema (`201 Created`, `TonChallengeResponseSchema`):**
  - `nonce: str` (issued once for `@tonconnect/ui` `tonProof`; never exposes internal Redis key/JSON)
  - `chain_id: Literal[-239, -3]`
  - `ttl_seconds: int` (`300`)
  - `expires_at: datetime` (UTC)
- **Status & Error Codes:** `201` · `401` (inactive/unauthenticated) · `403` (`ANALYST`/`VIEWER`) · `422` (invalid `chain_id`/extra fields) · `429` (`RATE_LIMITED`, `Retry-After >= 1`) · `503` (`REDIS_UNAVAILABLE` on challenge store outage, or `SERVICE_UNAVAILABLE` on fail-closed rate limiter error) · `500` (`INTERNAL_SERVER_ERROR` on DB/audit commit failure; rolls back DB and revokes issued Redis challenge).
- **Audit:** `TON_PROOF_CHALLENGE_ISSUED` (`actor_user_id=current_user.id`, `chain_id` only — never log `nonce`).

### 2.2 `POST /api/v1/wallets/ton/verify`
- **Service Mapping:** Maps request to `LinkWalletCommand` and calls `TonWalletLinkingService.verify_and_link_wallet(db, actor_user=current_user, command=cmd, ip_address=ip)`. Already implemented in Step 2/2.1!
- **Auth / RBAC / CSRF:** Bearer JWT (`ADMIN`, `OPERATOR`); no CSRF on Bearer-only.
- **Request Schema (`TonVerifyRequestSchema`, `extra="forbid"`):**
  - `address: str` (`min_length=1, max_length=128`)
  - `chain_id: Literal[-239, -3]` (declared MRKT request network)
  - `account_chain_id: Literal[-239, -3]` (`int(account.chain)` from TON Connect SDK; independent field, untrusted context)
  - `account_public_key: str | None = None` (`max_length=128`)
  - `wallet_state_init: str` (`min_length=1, max_length=65536`)
  - `timestamp: int` (`gt=0`)
  - `domain_value: str` (`min_length=1, max_length=128`)
  - `domain_length_bytes: int` (`ge=1, le=128`)
  - `payload: str` (`min_length=1, max_length=128`)
  - `signature: str` (`min_length=1, max_length=512`)
  - `wallet_app: str | None = None` (`max_length=64`)
- **Response Schema (`201 Created`, `LinkedWalletResponseSchema`):**
  - `id: int`
  - `public_address: str` (canonical `{workchain}:{64_hex}`)
  - `workchain: int` (`0` | `-1`)
  - `chain_id: int` (`-239` | `-3`, declared linking context)
  - `wallet_version: str` (`wallet_v3r2` | `wallet_v4r2` | `wallet_v5r1`)
  - `wallet_app: str | None`
  - `ton_proof_verified_at: datetime`
  - `is_active: bool` (`true`)
  - `created_at: datetime`
  - `unlinked_at: datetime | None` (`null`)
  - *(Strictly omits `public_key` and `state_init_hash`.)*
- **Status & Error Codes:** `201` · `401` (`CHALLENGE_NOT_FOUND` unified for missing/expired/consumed nonce) · `403` (`CHALLENGE_USER_MISMATCH` / role forbidden) · `409` (`WALLET_ALREADY_LINKED` without leaking other user's info) · `422` (`CHAIN_CONTEXT_MISMATCH` / `INVALID_TON_PROOF` / Pydantic validation) · `429` (`RATE_LIMITED`, `Retry-After >= 1`) · `503` (`REDIS_UNAVAILABLE` / `DATABASE_UNAVAILABLE` / `SERVICE_UNAVAILABLE`) · `500` (`INTERNAL_SERVER_ERROR`).
- **Audit:** `TON_WALLET_LINKED` atomic in same DB transaction; `TON_WALLET_LINK_FAILED` on error. Consumed nonce is **never** restored on DB failure.

### 2.3 `GET /api/v1/wallets/ton/`
- **Service Mapping:** Calls `TonWalletLinkingService.list_wallets(db, actor_user=current_user, target_user_id=user_id, include_inactive=include_inactive, ip_address=ip)`, guarded by `enforce_ton_wallet_rate_limit("list")`.
- **Auth / RBAC / Ownership:** Bearer JWT (`ADMIN`, `OPERATOR`); `OPERATOR` may only view own wallets (`target_user_id` != `current_user.id` -> `403`); `ADMIN` may pass `?user_id=` (triggers mandatory `ADMIN_WALLET_LIST` audit; if audit fails -> `500`).
- **Query Params:** `include_inactive: bool = False`, `user_id: int | None = Query(default=None, ge=1)`.
- **Response Schema (`200 OK`, `LinkedWalletListResponseSchema`):** `{ items: list[LinkedWalletResponseSchema] }`.
- **Status & Error Codes:** `200` · `401` · `403` · `422` (`user_id < 1` / invalid query type) · `429` (`RATE_LIMITED`, `Retry-After >= 1`) · `503` (`SERVICE_UNAVAILABLE` on fail-closed rate limiter error) · `500`.

### 2.4 `DELETE /api/v1/wallets/ton/{wallet_id}`
- **Service Mapping:** Calls `TonWalletLinkingService.unlink_wallet(db, actor_user=current_user, wallet_id=wallet_id, ip_address=ip)`, guarded by `enforce_ton_wallet_rate_limit("unlink")`.
- **Auth / RBAC / Ownership:** Bearer JWT (`ADMIN`, `OPERATOR`); non-owner `OPERATOR` receives **`404 Not Found`** (prevents IDOR enumeration) + internal `UNAUTHORIZED_WALLET_ACCESS` audit. Preserves historical row (`is_active=False`, `unlinked_at=utc_now`).
- **Path Params:** `wallet_id: int = Path(..., ge=1)`.
- **Response Schema (`200 OK`):** `LinkedWalletResponseSchema` (with `is_active=False`, `unlinked_at != null`).
- **Status & Error Codes:** `200` · `401` · `403` (`ANALYST`/`VIEWER`) · `404` (`WALLET_NOT_FOUND`) · `409` (`WALLET_ALREADY_UNLINKED`) · `422` (`wallet_id < 1`) · `429` (`RATE_LIMITED`, `Retry-After >= 1`) · `503` (`DATABASE_UNAVAILABLE` / `SERVICE_UNAVAILABLE`) · `500`.
- **Audit:** `TON_WALLET_UNLINKED` atomic in same DB transaction.

### 2.5 `GET /api/v1/wallets/ton/{wallet_id}/balance`
- **Service Mapping:**
  - `TonWalletBalanceService` reuses `TonConnectWalletAdapter.get_public_balance_nanotons()` (`wallets/adapters/ton_connect.py`) backed by shared `parse_non_negative_nanotons()` validation and explicit `min(ton_rpc_timeout_seconds, 5.0)` timeout (preserving strict `bool`/negative/non-integer guards rather than calling `get_public_balance_ton()` directly, which computes unquantized `Decimal`). Uses `Settings.toncenter_mainnet_rpc_url` / `toncenter_testnet_rpc_url` + Redis 15s cache (`ton_balance:{chain_id}:{canonical_address}`), guarded by `enforce_ton_wallet_rate_limit("balance")`.
- **Auth / RBAC / Ownership:** Bearer JWT (`ADMIN`, `OPERATOR`); non-owner `OPERATOR` or missing `wallet_id` -> **`404 Not Found`** (`WALLET_NOT_FOUND`, + `UNAUTHORIZED_WALLET_ACCESS` audit on non-owner access).
- **Inactive Wallet Policy (`is_active = false`):**
  - If the caller is authorized (`owner` or `ADMIN`) and the wallet exists with `is_active = false` -> immediately return **`409 Conflict`** (`WALLET_UNLINKED`) **without calling TON RPC** and without modifying the wallet record.
- **Redis Cache Failure Fallback Policy:**
  1. Do **not** fail the balance read if Redis is unavailable.
  2. Bypass Redis cache and query the network-specific TON RPC (`chain_id`) directly with strict timeout (`<= 5s`).
  3. Do **not** attempt to write the result back to Redis when Redis is unavailable.
  4. Log an operational warning without sensitive data (no `public_key`, `state_init_hash`, `nonce`, `signature`, or RPC API keys).
  5. **Rate Limiting Policy (Primary + Fallback + Proxy):**
     - **Primary (Redis Available):** Unified **Redis Sliding Window** keyed by `user_id` across all workers (`429 RATE_LIMITED`).
     - **Fallback (Redis Unavailable):** FastAPI switches to an **In-Process Per-Worker Limiter** keyed by `user_id`. Configured via `Settings` in `backend/app/core/config.py`: `ton_wallet_rl_worker_count` (`W: int | None`, default `None`, `ge=1`) and validated per-operation quotas (`ton_wallet_rl_fallback_challenge_limit=3`, `verify=3`, `list=10`, `unlink=3`, `balance=4`). Because local memory is per worker across $W$ workers, the aggregate ceiling is `per_worker_limit * W` when `W` is configured; when `W` is unset (`None`), conservative per-worker defaults apply directly without auto-raising quotas.
     - **Production Reverse Proxy (Nginx):** Applies an additional **IP-only** rate limit (`$binary_remote_addr`). Nginx must **never** trust client-supplied `user_id`/headers or parse unverified JWTs.
     - **No PostgreSQL Fallback:** PostgreSQL must **never** be used as a Rate Limiting store.
  6. If TON RPC fails or times out -> return **`503 Service Unavailable`** (`SERVICE_UNAVAILABLE`). Never unlink or alter wallet state on Redis or RPC failure.
- **Response Schema (`200 OK`, `TonWalletBalanceResponseSchema`):**
  - `wallet_id: int`
  - `public_address: str`
  - `chain_id: int` (`-239` | `-3`)
  - `balance_ton: Decimal` (quantized to `Decimal("0.000000001")` and JSON-serialized as fixed-point 9-decimal string, never `float` and never scientific notation e.g. `"0.000000000"`, `"0.000000001"`, `"1.500000000"`, `"12.500000000"`)
  - `balance_nanotons: str` (exact integer string)
  - `fetched_at: datetime` (UTC)
  - `cached: bool` (`false` when Redis bypassed)
  - `source: str` (`"toncenter"`)
- **Examples:**
  - `200 OK`: `{"wallet_id": 12, "public_address": "0:ab...cd", "chain_id": -239, "balance_ton": "12.500000000", "balance_nanotons": "12500000000", "fetched_at": "2026-12-17T23:45:00Z", "cached": false, "source": "toncenter"}`
  - `409 Conflict`: `{"detail": {"code": "WALLET_UNLINKED", "message": "Linked wallet is inactive."}}`
  - `503 Service Unavailable`: `{"detail": {"code": "SERVICE_UNAVAILABLE", "message": "TON RPC service is temporarily unavailable."}}`
- **Status & Error Codes:** `200` · `401` · `403` (`ANALYST`/`VIEWER`) · `404` (`WALLET_NOT_FOUND`) · `409` (`WALLET_UNLINKED`) · `422` (`wallet_id < 1`) · `429` (`RATE_LIMITED`, `Retry-After >= 1`) · `503` (`SERVICE_UNAVAILABLE`).
