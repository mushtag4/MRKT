# MRKT — Phase 08 / P8-T1: Frontend TON Connect Integration — Design & Implementation Plan

**Project:** MRKT  
**Phase / Track:** `PHASE-08 / P8-T1` (Keeper / TON Connect — Frontend Integration)  
**Post-Push Baseline Commit:** `6e3c26d` (`6e3c26d86ce968c4e4eadcac6a191a3a2dc13c31` on `master` & `origin/master`)  
**Historical Pre-Push Baseline:** `4860729` (`feat: complete phase 07 authentication and authorization`)  
**Alembic Head:** `5bc4e4648437` (`linked_ton_wallets`)  
**Document Type:** Engineering Design & Implementation Plan (NO CODE IMPLEMENTATION)  
**Date:** `2026-12-18`  
**Status:** PLAN CORRECTIONS COMPLETED — AWAITING FINAL OWNER REVIEW AND APPROVAL  

---

## 1. Executive Summary
With the **P8-T1 Backend** (`Step 3.1` & `Step 3.2`) committed and pushed to GitHub (`6e3c26d`, **APPROVED / CLOSED**), this document defines the engineering design and step-by-step implementation plan to integrate `@tonconnect/ui` into the **Angular 21** frontend (`frontend/`), connect it to the 5 closed `/api/v1/wallets/ton/*` endpoints, deliver an RTL Arabic Dark Premium wallet-linking & balance-viewing experience, and provide an **unsigned-only, non-executable** `TransactionSignRequestDTO` preview (`AC-TON-02`, `AC-TON-03`, `AC-TON-05`).

**Strict Safety Boundary:** Zero financial transfers, zero `sendTransaction` calls, zero backend/frontend transaction signing, and zero storage of private keys, mnemonics, or seed phrases.

---

## 2. Post-Push Git Baseline
Verified directly via read-only Git commands:
- **Historical Baseline:** `4860729` (`feat: complete phase 07 authentication and authorization`) — prior pre-push baseline.
- **Current Local HEAD:** `6e3c26d86ce968c4e4eadcac6a191a3a2dc13c31` (`6e3c26d`, `feat: complete phase 08 ton connect wallet linking backend and step 3.2 closure`).
- **GitHub Remote HEAD (`origin/master` / `@{u}`):** `6e3c26d86ce968c4e4eadcac6a191a3a2dc13c31` (`git@github.com:mushtag4/MRKT.git`).
- **Branch & Sync State:** `master...origin/master` — Local `master` is synchronized with `origin/master` (`0` ahead, `0` behind).
- **Current Working Tree:** `git diff --stat` is empty; `git status --short` contains **only** `?? docs/PHASE-08-P8-T1-FRONTEND-TON-CONNECT-IMPLEMENTATION-PLAN.md`.

---

## 3. Current Repository State
- **Backend (`APPROVED / CLOSED` at `6e3c26d`):**
  - `backend/app/api/v1/ton_wallets.py` exposes 5 endpoints under `/api/v1/wallets/ton`: `POST /challenge`, `POST /verify`, `GET /`, `DELETE /{wallet_id}`, `GET /{wallet_id}/balance`.
  - `TonProofVerifier` supports **only** `wallet_v3r2`, `wallet_v4r2`, and `wallet_v5r1` (`WalletTg` and unlisted contracts are rejected fail-closed).
  - `Settings.tonconnect_expected_domain` (`backend/app/core/config.py`) defaults to `None` and must match the dApp domain in `tonconnect-manifest.json`.
  - `Settings.cors_origins` defaults to `["http://localhost:4200", "http://127.0.0.1:4200"]`.
- **Frontend (`PLANNED / NOT STARTED`):**
  - `frontend/package.json` has **no** `@tonconnect/ui` dependency.
  - `frontend/src/app/` has **no** TON Connect service, models, manifest file, or `/wallets` route/component.

---

## 4. Existing Frontend Architecture
Verified directly from `frontend/`:
- **Framework & Tooling:** Angular `^21.1.0` (Standalone Components, Signals, `computed`, lazy `loadComponent` routes), TypeScript `~5.9.2`, RxJS `~7.8.0`, Vitest `^4.0.8` + `jsdom ^27.1.0` (`npm test` -> `ng test`), `@angular/build ^21.1.1`.
- **Bootstrap (`frontend/src/app/app.config.ts`):**
  - `provideRouter(routes)`
  - `provideHttpClient(withFetch(), withInterceptors([authInterceptor]))`
  - `provideAppInitializer(() => inject(AuthService).restoreSession())`
- **Actual `AuthService` API (`frontend/src/app/core/services/auth.service.ts`):**
  - Public signals: `user` (`Signal<AuthUser | null>` with `id`), `isAuthenticated` (`Signal<boolean>`), `initialized` (`Signal<boolean>`).
  - Public methods: `getAccessToken()`, `getCsrfToken()`, `hasAnyRole(allowed)`, `restoreSession()`, `login(payload)`, `refresh()`, `loadMe()`, `logout(redirectToLogin = true)`, `clearMemorySession()`.
  - *Note:* `AuthService` does **not** expose a `logout$` Observable; reactive user/logout detection must use Angular `effect()` on `authService.user()`.
- **RBAC & Interceptor:** `authInterceptor` attaches `Authorization: Bearer <token>` and `withCredentials: true` for requests starting with `prefs.apiBaseUrl` (`http://127.0.0.1:8000/api/v1`). `roleGuard(['ADMIN', 'OPERATOR'])` enforces route-level RBAC matching backend `require_roles("ADMIN", "OPERATOR")`.

---

## 5. Existing Backend API Contracts (Verified)
All 5 endpoints require `Authorization: Bearer <access_token>` (`ADMIN` or `OPERATOR`; `ANALYST`/`VIEWER` -> `403`; anonymous/inactive -> `401`). Request schemas use `ConfigDict(extra="forbid")` (`user_id` is never accepted from client):

| Endpoint | Request | Success Response | Key Error Codes |
|---|---|---|---|
| `POST /api/v1/wallets/ton/challenge` | `{ chain_id: -239 \| -3 }` | `201`: `{ nonce, chain_id, ttl_seconds: 300, expires_at }` | `422`, `429` (`Retry-After`), `503` (`REDIS_UNAVAILABLE`), `500` |
| `POST /api/v1/wallets/ton/verify` | `{ address, chain_id, account_chain_id, account_public_key?, wallet_state_init, timestamp, domain_value, domain_length_bytes, payload, signature, wallet_app? }` | `201`: `LinkedWalletResponseSchema` (omits `public_key` & `state_init_hash`) | `401` (`CHALLENGE_NOT_FOUND`), `403` (`CHALLENGE_USER_MISMATCH`), `409` (`WALLET_ALREADY_LINKED`), `422` (`CHAIN_CONTEXT_MISMATCH` / `INVALID_TON_PROOF`), `429`, `503`, `500` |
| `GET /api/v1/wallets/ton/` | Query: `include_inactive?: bool`, `user_id?: int` (`ADMIN` only) | `200`: `{ items: LinkedWalletResponseSchema[] }` | `403` (`OPERATOR` with `user_id`), `422`, `429`, `503`, `500` |
| `DELETE /api/v1/wallets/ton/{wallet_id}` | Path: `wallet_id >= 1` | `200`: `LinkedWalletResponseSchema` (`is_active: false`, `unlinked_at`) | `404` (`WALLET_NOT_FOUND` for missing/non-owner), `409` (`WALLET_ALREADY_UNLINKED`), `422`, `429`, `503` |
| `GET /api/v1/wallets/ton/{wallet_id}/balance` | Path: `wallet_id >= 1` | `200`: `{ wallet_id, public_address, chain_id, balance_ton: str(9dp), balance_nanotons, fetched_at, cached, source }` | `404` (`WALLET_NOT_FOUND`), `409` (`WALLET_UNLINKED`), `422`, `429`, `503` (`SERVICE_UNAVAILABLE`) |

---

## 6. TON Connect Integration Architecture & Compatibility Verification
- **Package Choice (`@tonconnect/ui`):** Pure TypeScript/browser ESM SDK with zero React dependency.
- **`UNVERIFIED ASSUMPTION` Requiring Verification During Step 1/2 Execution:**
  1. `@tonconnect/ui` ESM bundling & tree-shaking under Angular 21's `@angular/build` (Vite/esbuild) and Vitest `jsdom` environment.
  2. Exact behavior of `TonConnectUI` under Angular `provideAppInitializer` / SSR-disabled browser execution.
- **SDK Initialization & Loading (`VAL-04`):**
  - Single lazy initialization guard (`if (this.tonConnectUI) return this.tonConnectUI`) in browser context (`typeof window !== 'undefined'`) wrapped in `try/catch`. If `new TonConnectUI({ manifestUrl })` throws, set `sdkInitError` signal and display a clear error banner in `/wallets` without crashing the page or the rest of the application.
  - Before calling `POST /api/v1/wallets/ton/challenge`, call `tonConnectUI.setConnectRequestParameters({ state: 'loading' })`. Upon `201`, call `tonConnectUI.setConnectRequestParameters({ state: 'ready', value: { tonProof: challenge.nonce } })`. If `POST /challenge` fails, call `tonConnectUI.setConnectRequestParameters(null)` per official `@tonconnect/ui` documentation.
- **Service Placement & Signals (`frontend/src/app/core/services/ton-connect.service.ts`):**
  - `@Injectable({ providedIn: 'root' })`.
  - Exposes Angular Signals: `sdkConnected`, `sdkAccount`, `sdkInitError`, `linkingState` (`'idle' | 'challenging' | 'awaiting_wallet' | 'verifying' | 'linked' | 'error'`), `linkedWallets`, `selectedWalletId`, `selectedBalance`, `balanceError`, and `errorBanner`.

### Modal Lifecycle & Listener Cleanup (`VAL-02`)
- Subscribe once on SDK initialization to both:
  - `unsubscribeStatus = tonConnectUI.onStatusChange((wallet) => ...)`
  - `unsubscribeModal = tonConnectUI.onModalStateChange((state: WalletsModalState) => ...)`
- Store both unsubscribe functions and invoke them (plus clear `challengeTimerId`) inside Angular `DestroyRef.onDestroy(...)` so zero listeners or timers leak.
- When `state.status === 'closed'`:
  - If `state.closeReason === 'action-cancelled'` (user dismissed modal without selecting a wallet), or `state.closeReason === null` while not actively verifying a received proof: reset `inFlightLinking = false`, clear `challengeTimerId` & pending `nonce`, set `linkingState` to `'idle'` (never `'linked'`), and ignore any callback whose captured `modalEpoch !== this.sessionEpoch`.

### User, Wallet & Balance Session Isolation (`VAL-01`, `VAL-03`)
To prevent wallet state leakage, async `disconnect()` races, and late-response races:
- `private sessionEpoch = 0` (incremented on every logout, user switch, or disconnect).
- `private disconnectInFlight: Promise<void> | null = null` (serialized disconnect gate).
- `private inFlightLinking = false` (blocks duplicate Connect clicks and concurrent SDK modal launches).
- `private verifySubmittedNonces = new Set<string>()` (prevents duplicate `/verify` calls for the same `nonce`).
- `private balanceRequestEpoch = 0` & `selectedWalletId = signal<number | null>(null)` (isolates balance responses).
- `effect()` watching `authService.user()`: whenever `user()?.id` becomes `null` or changes to a different `id`, increment `sessionEpoch`, clear `challengeTimerId`, reset all wallet/balance signals, and enqueue a serialized `disconnectSdk()` if SDK is connected.
- **Serialized `disconnectSdk()` Protocol (`VAL-01`):**
  1. If `disconnectInFlight` is already running, `await disconnectInFlight`.
  2. Otherwise, assign `disconnectInFlight = (async () => { try { if (tonConnectUI?.connected) await tonConnectUI.disconnect(); } catch (err) { /* log non-sensitive warning only */ } finally { disconnectInFlight = null; } })()` and `await` it.
  3. Any `startLinking()` flow **must** `await disconnectInFlight` (if non-null) first, then re-verify `capturedEpoch === this.sessionEpoch` and `authService.user()?.id === capturedUserId` after **every** `await` before calling `setConnectRequestParameters`, `openModal()`, or updating any Signal.
- **Balance Request Isolation (`VAL-03`):**
  - `refreshBalance(walletId)` sets `selectedWalletId.set(walletId)`, increments `balanceRequestEpoch`, and captures `{ capturedBalanceEpoch, capturedWalletId, capturedSessionEpoch }`.
  - On response, if `capturedBalanceEpoch !== balanceRequestEpoch || capturedWalletId !== selectedWalletId() || capturedSessionEpoch !== sessionEpoch`, discard the response completely.
  - On error (`503`, `409`, `429`), set `balanceError` and **never** display a fallback `0` balance.

| Edge Case | Deterministic Handling |
|---|---|
| **Logout during Challenge** | `authService.user()` becomes `null` -> `sessionEpoch++`; when `POST /challenge` resolves later, `capturedEpoch !== sessionEpoch` discards result without opening modal or updating signals. |
| **Old `disconnect()` completing after new user connects** | `startLinking()` awaits `disconnectInFlight` before touching SDK parameters or opening modal, and re-checks `capturedEpoch === sessionEpoch` after `await`, preventing an old `disconnect()` from cancelling a newer user's session. |
| **User switch during Verify** | `capturedUserId !== authService.user()?.id` or `capturedEpoch !== sessionEpoch` -> discards response before updating `linkedWallets` or `linkingState`. |
| **Late HTTP response from previous user** | Every `challenge`, `verify`, `list`, `unlink`, and `balance` subscription captures `{ capturedEpoch, capturedUserId }` and ignores updates on mismatch. |
| **Wallet address switch mid-connection** | If `onStatusChange(wallet)` emits a different address than expected or while a prior link is active, abort pending challenge state, clear stale `nonce`, and require a fresh `POST /challenge` -> `POST /verify`. |
| **User cancels connection** | `onModalStateChange` (`status === 'closed'`, `closeReason === 'action-cancelled'`) resets `inFlightLinking = false`, clears timer, and sets `linkingState` to `'idle'` without marking wallet linked. |
| **Challenge expires while Tonkeeper is open** | Client `challengeTimerId` (`expires_at - now`) calls `setConnectRequestParameters(null)` and sets `linkingState` to `'error'`; backend `401 CHALLENGE_NOT_FOUND` triggers the same clean retry prompt. |
| **Duplicate Connect clicks** | `inFlightLinking === true` disables the Connect button and early-returns from `startLinking()`. |
| **Duplicate Verify calls for same flow** | `verifySubmittedNonces.has(nonce)` blocks any second `POST /verify` for the same `nonce`. |

---

## 7. Manifest Hosting Strategy (`tonconnect-manifest.json` — `VAL-06`)
A placeholder file (`https://<STAGING_OR_PROD_DOMAIN>`) **must never** be treated as a valid runtime manifest. Per official TON Connect specifications (`docs.ton.org`):
- **`url`:** Root dApp URL **without a trailing slash** (e.g., `"https://staging.example"`, never `"https://staging.example/"`).
- **`name`:** Display name (`"MRKT"`).
- **`iconUrl`:** Public URL to app icon in **PNG or ICO format only** (`180x180 px` PNG recommended; **SVG is NOT supported**).
- **Public Access & CORS:** Must be served over **HTTPS** for real wallets, publicly reachable via `GET` without authentication/API keys/WAF/CAPTCHA, and allow cross-origin wallet reads (`Access-Control-Allow-Origin: *`).

| Environment | Domain Source | Manifest Provisioning & Hosting Path | Verification (JSON / HTTPS / CORS) | What Can Be Tested |
|---|---|---|---|---|
| **Development (`localhost`)** | Local dev origin (`http://localhost:4200`) | Local dev manifest via Angular `public/tonconnect-manifest.json` + `public/assets/mrkt-ton-icon.png` **for local UI/mocked SDK testing only** (never used as proof of mobile Tonkeeper E2E). | Valid JSON schema (`url` no trailing slash, `name`, `iconUrl` PNG). | Steps 1–3 UI, signals, guards, `HttpTestingController` tests, `ng build`. |
| **Staging (External Dependency)** | Real Staging HTTPS hostname (provisioned by owner; not yet in repo) | Deployed/injected at `https://<staging-host>/tonconnect-manifest.json` (no hardcoded dummy domain). Backend `.env` sets `TONCONNECT_EXPECTED_DOMAIN=<staging-host>` and `CORS_ORIGINS` includes `https://<staging-host>`. | `GET https://<staging-host>/tonconnect-manifest.json` returns `200`, valid JSON, valid TLS cert, `Access-Control-Allow-Origin: *`. | **Required for Step 4:** Real Tonkeeper mobile/extension `ton_proof` & live E2E. |
| **Production** | Production HTTPS domain | Hosted at `https://<prod-host>/tonconnect-manifest.json` matching `TONCONNECT_EXPECTED_DOMAIN=<prod-host>`. | Automated smoke check verifying `200`, valid JSON, TLS, and CORS headers. | Production wallet linking & balance read. |

*Until a Staging HTTPS domain is provisioned, Steps 1–3 proceed and can be tested locally; Step 4 (Live Tonkeeper E2E) remains **DEFERRED / ENVIRONMENT-GATED**.*

---

## 8. Wallet Linking Flow & API Integration Mapping (`VAL-05`)
1. Authenticated `ADMIN`/`OPERATOR` selects network (`-239` or `-3`) and clicks **ربط محفظة TON**.
2. `TonConnectService` awaits any `disconnectInFlight`, sets `setConnectRequestParameters({ state: 'loading' })`, and calls `POST /api/v1/wallets/ton/challenge` `{ chain_id }`.
3. On `201`, sets `setConnectRequestParameters({ state: 'ready', value: { tonProof: challenge.nonce } })` and calls `tonConnectUI.openModal()`. (On failure, sets `setConnectRequestParameters(null)`.)
4. `onStatusChange(wallet)` inspects `wallet.connectItems?.tonProof`:
   - Missing `tonProof` or `'error' in tonProof`: abort cleanly, never mark linked.
   - **Pre-`/verify` Contract Validation (`VAL-05`):**
     - Reject locally (without calling `/verify`) if `wallet.account.walletStateInit`, `wallet.account.address`, `proof.payload`, `proof.signature`, or `proof.domain.value` is missing/empty, or `proof.timestamp <= 0`.
     - Parse `accountChainId = Number(wallet.account.chain)` and accept **only** `-239` or `-3` (reject anything else locally).
     - **Never** `slice()`, truncate, or mutate any signed proof field (`address`, `wallet_state_init`, `domain_value`, `domain_length_bytes`, `payload`, `signature`, `timestamp`, `account_public_key`).
     - For optional `wallet_app` (`wallet.device?.appName`): per `TonVerifyRequestSchema` (`max_length=64`), pass it only if non-empty and `<= 64` chars; if `> 64` chars, omit `wallet_app` (`null`) rather than truncating with `slice()`.
5. Only upon `201 Created` (verified against `capturedEpoch === sessionEpoch`) does UI add the wallet to `linkedWallets`.
6. **List / Balance / Unlink:**
   - `GET /api/v1/wallets/ton/` populates verified wallets.
   - `GET /api/v1/wallets/ton/{wallet_id}/balance` updates 9-decimal `balance_ton` + `cached` badge (`503` shows error banner, **never `0`**; guarded by `balanceRequestEpoch` & `selectedWalletId`).
   - `DELETE /api/v1/wallets/ton/{wallet_id}` marks wallet inactive (`is_active: false`) and triggers serialized `disconnectSdk()` if matching active SDK session.

---

## 9. UI/UX Specification
- **Route & Guard:** Lazy `/wallets` route with `canActivate: [authGuard, roleGuard(['ADMIN', 'OPERATOR'])]`; sidebar item `"محافظ TON"` visible only to `ADMIN`/`OPERATOR`.
- **States:** `Loading`, `Empty`, `Success`, and actionable `Error` banners (`429` shows `Retry-After`; `401 CHALLENGE_NOT_FOUND` offers one-click retry; `409 WALLET_ALREADY_LINKED` explains wallet is linked to another account).
- **Strict Rule:** Browser SDK state alone never renders a wallet as `Verified`.

---

## 10. Transaction Preview Design (`TransactionSignRequestDTO` — `AC-TON-05`)
- **Data Source:** Because no backend HTTP endpoint exposes `TransactionSignRequestDTO`, the `/wallets` page renders a **purely client-side, explicitly labeled Sample / Synthetic Preview** (`"معاينة تجريبية غير قابلة للتوقيع أو الإرسال — بيانات اختبارية فقط"`), strictly separated from live/production balance data.
- **Displayed Fields:** `valid_until`, `destination_address`, `amount_ton`, `payload_boc` (truncated read-only).
- **Hard Boundaries:**
  - Read-only, non-signable, non-submittable; **zero** `tonConnectUI.sendTransaction` calls or signing buttons.
  - Does **not** add any backend endpoint or modify backend contracts.
  - Does **not** execute, approve, or imply any real TON financial transaction.

---

## 11. Step-by-Step Implementation Plan
- **Step 1 — Dependencies, Manifest Template & Models/API Client:** Install `@tonconnect/ui`, add `public/tonconnect-manifest.json` (dev/template with explicit staging override docs) + PNG icon, create `ton-wallet.models.ts`, extend `MrktApiService`.
- **Step 2 — `TonConnectService` & Session Isolation:** Implement `TonConnectService` with `sessionEpoch`, `inFlightLinking`, `verifySubmittedNonces`, `challengeTimerId`, and `AuthService.user()` `effect()`.
- **Step 3 — `WalletsComponent`, Routing, RBAC & Synthetic Preview:** Build `/wallets` RTL UI, `roleGuard(['ADMIN', 'OPERATOR'])`, balance/unlink actions, and non-executable `TransactionSignRequestDTO` preview.
- **Step 4 — Staging HTTPS Manifest & Live Tonkeeper E2E (`ENVIRONMENT-GATED`):** Provision Staging HTTPS manifest + `TONCONNECT_EXPECTED_DOMAIN` + `CORS_ORIGINS`, verify HTTP `200` manifest fetch, and run real Tonkeeper `ton_proof` + balance E2E.

---

## 12. Testing Strategy & Test Matrix
*(Note: None of these frontend tests have been executed yet; this is the planned verification suite.)*

| Test ID | Scenario | Steps | Expected Result | Pass Criterion | Mode |
|---|---|---|---|---|---|
| `FE-TC-01` | Late HTTP response after logout | Start `challenge`/`verify`; call `logout()` before response returns | Response ignored; `linkedWallets` stays empty | `capturedEpoch !== sessionEpoch` drops update | **Automated (Vitest)** |
| `FE-TC-02` | User switch during verification | User A starts `verify`; `auth.user` switches to User B before `201` | User A's wallet not added to User B signals; SDK disconnected | `capturedUserId !== user()?.id` blocks signal write | **Automated (Vitest)** |
| `FE-TC-03` | Wallet address change mid-connection | `onStatusChange` emits Address 2 while Address 1 flow pending | Pending flow aborted; stale nonce cleared; requires fresh challenge | `linkingState` resets; no `/verify` with mismatched nonce | **Automated (Vitest)** |
| `FE-TC-04` | Duplicate Connect clicks | Click Connect twice rapidly before `challenge` finishes | Only 1 `POST /challenge` sent | `HttpTestingController.expectOne` passes | **Automated (Vitest)** |
| `FE-TC-05` | Expired challenge | Advance Vitest fake timer past `expires_at` or return `401 CHALLENGE_NOT_FOUND` | Error banner shown; retry button enabled; not marked linked | `linkingState === 'error'` | **Automated (Vitest)** |
| `FE-TC-06` | Missing `tonProof` in wallet reply | Mock `onStatusChange` with `connectItems: {}` | Aborts linking; shows error; zero `POST /verify` calls | `POST /verify` not called | **Automated (Vitest)** |
| `FE-TC-07` | `tonProof` error response | Mock `tonProof: { error: { code, message } }` | Displays clear error; zero `POST /verify` calls | `linkingState === 'error'` | **Automated (Vitest)** |
| `FE-TC-08` | Disconnect & reconnect | Unlink wallet (`DELETE`) then reconnect with new challenge | Old row `is_active: false`; new challenge issued cleanly | `GET /` & `DELETE` match state | **Automated (Vitest)** |
| `FE-TC-09` | API failure without stale UI state | `GET /balance` returns `503`; `POST /verify` returns `409`/`422` | Balance never shows `0`; error banner shown; `linkedWallets` uncorrupted | `selectedBalance` shows error, not `"0.000000000"` | **Automated (Vitest)** |
| `FE-TC-10` | No financial transaction execution | Static check on `frontend/src/` + component render | Zero `sendTransaction` references; preview has no sign/send action | Static assertion `0` matches | **Automated (Vitest)** |
| `FE-TC-11` | Live Tonkeeper E2E over Staging HTTPS | Fetch `tonconnect-manifest.json`, connect real Tonkeeper, link & read balance | Manifest `200`, `/verify` `201`, `/balance` `200`, `SecurityAuditLog` row | Real Tonkeeper proof verified by backend | **Environment-Gated (`DEFERRED`)** |
| `FE-TC-12` | Challenge expires while modal remains open | Open modal with `nonce`; advance fake timer past `expires_at` while modal stays open | Calls `setConnectRequestParameters(null)`, shows expiry banner, zero `/verify` calls | `linkingState === 'error'` & `setConnectRequestParameters(null)` spied | **Automated (Vitest)** |
| `FE-TC-13` | Late proof after challenge expiration | After `expires_at` passes, emit `onStatusChange` with late `tonProof` | Rejected locally (or `401 CHALLENGE_NOT_FOUND` handled cleanly); wallet not linked | `linkedWallets` unchanged & `linkingState === 'error'` | **Automated (Vitest)** |
| `FE-TC-14` | Old `disconnect()` completing after new user connects | Start slow `disconnect()` for User A; switch to User B and click Connect | User B awaits `disconnectInFlight` / checks `sessionEpoch` before opening modal; User B session intact | User B `openModal` runs only after User A `disconnect()` settles | **Automated (Vitest)** |
| `FE-TC-15` | Stale balance response after wallet selection changes | Request balance for Wallet 1 (delayed), then select Wallet 2 (fast) | Delayed Wallet 1 response discarded; Wallet 2 balance displayed | `balanceRequestEpoch` & `selectedWalletId` guard passes | **Automated (Vitest)** |
| `FE-TC-16` | Initial wallet list loading after page refresh | Mount `/wallets` with mocked `GET /api/v1/wallets/ton/` returning active wallets | Loading state transitions cleanly to verified wallet list | Rendered list matches DTO items | **Automated (Vitest)** |
| `FE-TC-17` | API failure while restoring wallet state | Mount `/wallets` with `GET /api/v1/wallets/ton/` returning `500`/`503` | Error banner shown; does not show misleading empty state or crash | `errorBanner` rendered cleanly | **Automated (Vitest)** |
| `FE-TC-18` | SDK initialization failure | Mock `TonConnectUI` constructor throwing error | Catches error, sets `sdkInitError`, keeps `/wallets` & app functional | `sdkInitError` banner visible, zero uncaught exceptions | **Automated (Vitest)** |
| `FE-TC-19` | Listener cleanup on service/component destruction | Destroy service/component (`TestBed.resetTestingModule()`) | Invokes both `unsubscribeStatus()` and `unsubscribeModal()` and clears timers | Spy assertions confirm `1` call each | **Automated (Vitest)** |

---

## 13. Acceptance Criteria & Phased Definition of Done
Closure is separated into 4 independent gates so local implementation & automated tests are never conflated with external-environment E2E:
- **A. Frontend Implementation Complete:** Steps 1–3 implemented cleanly in `frontend/`, `ng build` passes with `0` errors, zero backend edits.
- **B. Automated Tests Passed:** All `FE-TC-01` – `FE-TC-10` Vitest unit/service/component/static tests pass + backend `148 passed` remains green.
- **C. Live Tonkeeper E2E Verified (`FE-TC-11` / `AC-TON-02`, `AC-TON-03`, `AC-TON-04`):** Executed against real Staging HTTPS manifest & Tonkeeper with recorded HTTP/DB evidence. *(Never marked `PASS` without actual execution evidence.)*
- **D. Environment-Gated / Deferred:** If Staging HTTPS is not yet provisioned when Steps 1–3 complete, **Gate C (`Step 4` / `FE-TC-11`)** is explicitly classified **`DEFERRED — STAGING HTTPS INFRASTRUCTURE REQUIRED`**, allowing Gates A & B to be reviewed and closed independently without claiming full E2E completion.

---

## 14. Security Considerations & Out of Scope
- **Security:** Never store `nonce`, `signature`, `walletStateInit`, or private keys in `localStorage`/`sessionStorage`; never trust SDK `connected` state as MRKT verification; disconnect SDK on logout/user switch.
- **Out of Scope:** Backend changes, Alembic migrations, `sendTransaction`, financial transfers, live market ingestion (`P8-T2`–`P8-T4`), and Nginx config (`TC-API-30`).

---

## 15. Risk Register

| Risk ID | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| `R-FE-01` | `@tonconnect/ui` ESM/Vite bundle issue in Angular 21 | Low | Medium | Verify `npm run build` & Vitest in Step 1 (flagged as unverified assumption). |
| `R-FE-02` | `localhost` manifest unreachable by mobile Tonkeeper | High | High | Gate Step 4 (`Gate C`) on reachable HTTPS Staging URL; keep Gates A & B independent. |
| `R-FE-03` | Domain mismatch between manifest URL and `TONCONNECT_EXPECTED_DOMAIN` | Medium | High | Explicit `.env` alignment checklist in Section 7. |
| `R-FE-04` | Challenge `300s` TTL expires while user is in Tonkeeper modal | Medium | Low | Client timer + `401 CHALLENGE_NOT_FOUND` one-click retry (`FE-TC-05`). |
| `R-FE-05` | Cross-user session leak or late HTTP response race | Medium | High | `sessionEpoch` + `AuthService.user()` `effect()` + `tonConnectUI.disconnect()` (`FE-TC-01`, `FE-TC-02`). |
| `R-FE-06` | Accidental inclusion of `sendTransaction` | Low | Critical | Architectural ban + `FE-TC-10` static test. |

---

## 16. Review Findings and Remediation

| Finding ID | Severity | Issue Identified | Remediation Applied | Reference Evidence | Status |
|---|---|---|---|---|---|
| `REM-01` | `MAJOR` | Plan referenced pre-push `4860729` baseline instead of post-push `6e3c26d` on GitHub. | Added Section 2 `Post-Push Git Baseline` distinguishing `4860729`, local `6e3c26d`, `origin/master` `6e3c26d`, and clean working tree. | `git rev-parse HEAD`, `git rev-parse @{u}`, `git status -sb` | **CLOSED** |
| `REM-02` | `MAJOR` | Manifest section risked treating a placeholder manifest as runnable without separating Dev/Staging/Prod. | Split Section 7 into explicit Development, Staging, and Production strategies with HTTPS/CORS verification and Staging gating. | `backend/app/core/config.py:46` (`tonconnect_expected_domain = None`) | **CLOSED** |
| `REM-03` | `MAJOR` | Session isolation needed explicit handling for late HTTP responses, duplicate clicks/verify, logout/user-switch races, and actual `AuthService` APIs. | Verified `AuthService` (`user` signal, no `logout$` Observable) and added `sessionEpoch`, `inFlightLinking`, `verifySubmittedNonces`, and `effect()` isolation table in Section 6. | `frontend/src/app/core/services/auth.service.ts:28-153` | **CLOSED** |
| `REM-04` | `MINOR` | Transaction Preview (`AC-TON-05`) needed explicit separation as synthetic/sample UI data with no backend endpoint. | Updated Section 10 to mandate explicit synthetic/sample labeling, non-signable UI, and zero backend changes. | `backend/app/modules/wallets/contracts.py:22-29` | **CLOSED** |
| `REM-05` | `MINOR` | `Definition of Done` needed separation between local implementation/tests and Staging-gated live E2E. | Split Section 13 into Gates A, B, C, and D (`DEFERRED` when Staging HTTPS is absent) and added `FE-TC-01`–`FE-TC-11` test matrix in Section 12. | `docs/PHASE-08-INTEGRATION-ACCEPTANCE-MATRIX.md` | **CLOSED** |
| `REM-06` | `MINOR` | `@tonconnect/ui` + Angular 21 Vite/Vitest compatibility and SDK cleanup were stated without flagging as unverified runtime assumptions. | Flagged explicitly in Section 6 under "Assumptions Requiring Verification During Step 1/2 Execution". | `frontend/package.json:25-42` | **CLOSED** |
| `REM-07` | `ENV-DEPENDENCY` | Staging HTTPS domain hosting `tonconnect-manifest.json` is not provisioned in the repository. | Documented as external dependency gating Gate C (`Step 4` / `FE-TC-11`), non-blocking for Gates A & B. | `backend/app/core/config.py:25-27,46` | **OPEN (ENVIRONMENT-GATED)** |
| `VAL-01` | `MAJOR` | Async `disconnect()` race could cancel a newer user's connection flow. | Added serialized `disconnectInFlight` Promise gate and `sessionEpoch` checks after every `await` + `FE-TC-14`. | `docs.ton.org` (`disconnect(): Promise<void>`) | **CLOSED** |
| `VAL-02` | `MAJOR` | Modal dismissal without wallet selection does not trigger `onStatusChange`. | Added `onModalStateChange` (`status === 'closed'`, `closeReason === 'action-cancelled' \| null`) and `unsubscribeModal` cleanup + `FE-TC-19`. | `docs.ton.org` (`WalletsModalState`) | **CLOSED** |
| `VAL-03` | `MAJOR` | Rapid wallet switching could overwrite balance with a late response. | Added `balanceRequestEpoch` and `selectedWalletId` guard + `FE-TC-15`. | Section 6 (`Balance Request Isolation`) | **CLOSED** |
| `VAL-04` | `MINOR` | Missing `setConnectRequestParameters({ state: 'loading' })` / `null` reset and `TonConnectUI` init `try/catch`. | Documented loading/reset sequence and `try/catch` `sdkInitError` + `FE-TC-18`. | `docs.ton.org` (`setConnectRequestParameters`) | **CLOSED** |
| `VAL-05` | `MINOR` | Pre-`/verify` guards needed for `walletStateInit`, `account.chain`, and `wallet_app` without mutating signed fields. | Added pre-`/verify` validation (no `slice()` on signed fields; omit `wallet_app` if `> 64` chars). | `backend/app/api/v1/ton_wallets.py:54-70` | **CLOSED** |
| `VAL-06` | `MINOR` | Manifest spec requires `url` without trailing slash and `PNG/ICO` `iconUrl` only (no SVG). | Added explicit trailing-slash & PNG/ICO rules to Section 7. | `docs.ton.org` (`tonconnect-manifest.json`) | **CLOSED** |
