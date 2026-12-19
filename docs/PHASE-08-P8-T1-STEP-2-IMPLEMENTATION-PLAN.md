# MRKT — Phase 08 / P8-T1 — Step 2: `TonConnectService` Technical Design & Implementation Plan

**Project:** MRKT  
**Phase / Step:** `PHASE-08 / P8-T1 / Step 2` (`TonConnectService` & Session Isolation)  
**Baseline Git Commit:** `6e3c26d` (`master...origin/master`)  
**Governing Plan:** `docs/PHASE-08-P8-T1-FRONTEND-TON-CONNECT-IMPLEMENTATION-PLAN.md`  
**Document Type:** Technical Design & Implementation Plan (PLAN ONLY — NO CODE IMPLEMENTATION)  
**Date:** `2026-12-18`  
**Status:** DRAFT — AWAITING OWNER REVIEW AND APPROVAL  

---

## 1. Executive Summary
Following the owner-approved closure of **Step 1** (`@tonconnect/ui@^6.2.1`, dev `tonconnect-manifest.json`, `ton-wallet.models.ts`, 5 `MrktApiService` methods, and 18/18 passing Vitest tests + `ng build`), **Step 2** designs `TonConnectService` (`frontend/src/app/core/services/ton-connect.service.ts`) to bridge:
1. Authenticated MRKT sessions (`AuthService`),
2. `@tonconnect/ui@6.2.1` browser SDK lifecycle, and
3. Backend TON wallet endpoints (`/api/v1/wallets/ton/*`).

**Core Invariant:** Backend `POST /verify` (`201`) and `GET /wallets/ton/` (`200`) are the **sole source of truth** for whether a wallet is linked and verified for the current MRKT user. SDK `connected` state never implies MRKT verification.

---

## 2. Verified Current Architecture
Verified directly from repository files:
- **Step 1 Deliverables (CLOSED — Do Not Modify):**
  - `frontend/package.json:32`: `"@tonconnect/ui": "^6.2.1"` (locked to `6.2.1` with `@tonconnect/sdk@5.1.2` in `frontend/package-lock.json:1949-1964`).
  - `frontend/public/tonconnect-manifest.json` & `frontend/public/assets/mrkt-ton-icon.png` (`180x180` PNG).
  - `frontend/src/app/core/models/ton-wallet.models.ts:1-64`: `TonChainId`, `SupportedTonWalletVersion`, `TonChallengeRequest/Response`, `TonVerifyRequest`, `LinkedTonWalletItem`, `LinkedTonWalletListResponse`, `TonWalletBalanceResponse`, `UnsignedTransactionPreview`.
  - `frontend/src/app/core/services/mrkt-api.service.ts:213-299`: `createTonChallenge`, `verifyTonWallet`, `listTonWallets`, `unlinkTonWallet`, `getTonWalletBalance`, and `handleError` extracting `detail.code`, `detail.message`, and `429 Retry-After`.
- **Auth & Interceptor:**
  - `frontend/src/app/core/services/auth.service.ts:26-160`: Exposes `user` (`Signal<AuthUser | null>`), `isAuthenticated` (`Signal<boolean>`), `initialized` (`Signal<boolean>`), `hasAnyRole()`, `logout()`, `clearMemorySession()`. **No `logout$` Observable exists.**
  - `frontend/src/app/core/interceptors/auth.interceptor.ts:10-58`: Automatically attaches `Authorization: Bearer <token>` and handles `401` refresh for URLs starting with `prefs.apiBaseUrl`.
- **Config & Build:**
  - `frontend/src/app/app.config.ts:9-16`: Standalone `ApplicationConfig` with `provideHttpClient(withFetch(), withInterceptors([authInterceptor]))` and `provideAppInitializer(() => inject(AuthService).restoreSession())`.
  - `frontend/angular.json:20-75`: `@angular/build:application` and `@angular/build:unit-test` (Vitest `4.x` + `jsdom ^27.1.0`).

---

## 3. SDK API Compatibility Findings (`@tonconnect/ui@6.2.1`)
Verified directly in `frontend/node_modules/@tonconnect/ui/lib/index.d.ts`:
- `constructor(options?: TonConnectUiCreateOptions)` (`line 717`), supporting `manifestUrl` and `restoreConnection?: boolean` (`@default true`, `line 384`).
- `connectionRestored: Promise<boolean>` (`line 695`): resolves after initial connection restoration finishes (fires after `onStatusChange`).
- `get connected(): boolean` (`line 703`), `get account(): Account | null` (`line 707`), `get wallet()` (`line 711`).
- `setConnectRequestParameters(params: Loadable<ConnectAdditionalRequest> | undefined | null): void` (`line 724`): accepts `{ state: 'loading' }`, `{ state: 'ready', value: { tonProof: nonce } }`, or `null`.
- `onStatusChange(callback: (wallet: ConnectedWallet | null) => void, errorsHandler?: (err: TonConnectError) => void): () => void` (`line 740`): returns unsubscribe function.
- `openModal(options?): Promise<void>` (`line 744`), `closeModal(reason?: WalletsModalCloseReason): void` (`line 749`).
- `onModalStateChange(onChange: (state: WalletsModalState) => void): () => void` (`line 755`): `state.status` is `'opened' | 'closed'`; when `'closed'`, `state.closeReason` is `'action-cancelled' | 'wallet-selected' | null` (`lines 539, 563, 571`).
- `disconnect(options?): Promise<void>` (`line 790`).
- *(Note: `connectWallet()` at `line 786` is `@deprecated`; `openModal()` + `onStatusChange` is the current official pattern.)*

---

## 4. Service Architecture & State Model (`TonConnectService`)
- **Location:** `frontend/src/app/core/services/ton-connect.service.ts` (`@Injectable({ providedIn: 'root' })`).
- **Injectable SDK Factory Token (Testability):** Provide an optional `InjectionToken` (`TON_CONNECT_UI_FACTORY`) defaulting to `(options) => new TonConnectUI(options)` so Vitest unit tests can inject a clean mock `TonConnectUI` without patching globals.
- **Browser-Only & SSR Safety:** Guard SDK construction with `typeof window !== 'undefined'` (and `document` check); never instantiate `TonConnectUI` in non-browser environments.
- **Public Readonly Signals:**
  - `sdkInitialized: Signal<boolean>`
  - `sdkInitError: Signal<string | null>`
  - `sdkConnected: Signal<boolean>`
  - `sdkAccountAddress: Signal<string | null>`
  - `linkingState: Signal<'idle' | 'challenging' | 'awaiting_wallet' | 'verifying' | 'linked' | 'error'>`
  - `linkingError: Signal<ApiErrorInfo | { message: string; code?: string } | null>`
  - `linkedWallets: Signal<LinkedTonWalletItem[]>`
  - `walletsLoading: Signal<boolean>`
  - `walletsError: Signal<ApiErrorInfo | null>`
  - `selectedWalletId: Signal<number | null>`
  - `selectedBalance: Signal<TonWalletBalanceResponse | null>`
  - `balanceLoading: Signal<boolean>`
  - `balanceError: Signal<ApiErrorInfo | null>`
- **Private Internal State:**
  - `private sdk: TonConnectUI | null = null`
  - `private unsubscribeStatus: (() => void) | null = null`
  - `private unsubscribeModal: (() => void) | null = null`
  - `private sessionEpoch = 0`
  - `private lastUserId: number | null = null`
  - `private disconnectInFlight: Promise<void> | null = null`
  - `private inFlightLinking = false`
  - `private pendingChallenge: TonChallengeResponse | null = null`
  - `private challengeTimerId: ReturnType<typeof setTimeout> | null = null`
  - `private verifySubmittedNonces = new Set<string>()`
  - `private balanceRequestEpoch = 0`
  - `private listRequestEpoch = 0`
  - `private activeSubscriptions = new Set<Subscription>()` (or RxJS `takeUntilDestroyed(destroyRef)`).
- **Destruction (`DestroyRef.onDestroy`):** Invoke `unsubscribeStatus?.()`, `unsubscribeModal?.()`, clear `challengeTimerId`, increment `sessionEpoch`, and unsubscribe all pending RxJS subscriptions.

---

## 5. Authentication & Session Isolation Design
- **Reactive Auth Monitoring (`effect()` on `authService.user()`):**
  - On service construction, register an Angular `effect()` reading `const currentUser = this.authService.user(); const currentUserId = currentUser?.id ?? null;`.
  - On initial `restoreSession()`, if `currentUserId !== null` and user has `ADMIN`/`OPERATOR` role, allow component-triggered `loadLinkedWallets()`; do **not** auto-link an SDK-restored wallet without an active MRKT `challenge -> verify` cycle.
  - Whenever `currentUserId !== this.lastUserId`:
    1. Update `this.lastUserId = currentUserId`.
    2. Increment `this.sessionEpoch++` (immediately invalidates all in-flight `challenge`, `verify`, `list`, `unlink`, and `balance` callbacks).
    3. Clear `challengeTimerId`, `pendingChallenge = null`, `inFlightLinking = false`, and reset all public wallet/balance signals (`linkedWallets = []`, `selectedWalletId = null`, `selectedBalance = null`, `linkingState = 'idle'`, `linkingError = null`, `balanceError = null`, `walletsError = null`).
    4. If `this.sdk?.connected`, trigger serialized `disconnectSdk()` so User A's browser TonConnect session cannot leak into User B's flow.
- **Serialized `disconnectSdk()`:**
  - If `disconnectInFlight` exists, `await disconnectInFlight`.
  - Otherwise create `disconnectInFlight = (async () => { try { if (this.sdk?.connected) await this.sdk.disconnect(); } catch { /* record non-sensitive error/warning; never block local reset */ } finally { this.disconnectInFlight = null; } })()` and `await` it.

---

## 6. Detailed Wallet-Linking Sequence
1. **Guard & Pre-Check:** User clicks Connect for `chainId` (`-239 | -3`). Reject if `inFlightLinking` is true or `!authService.user()` or `!authService.hasAnyRole(['ADMIN', 'OPERATOR'])`.
2. **Initialize SDK (Lazy, Once):** `ensureSdkInitialized()` inside `try/catch` (single instance guard). Abort cleanly with `sdkInitError` if construction throws.
3. **Await Pending Disconnect:** Capture `capturedEpoch = this.sessionEpoch` and `capturedUserId = authService.user()!.id`. If `disconnectInFlight` is active, `await disconnectInFlight`; re-check `capturedEpoch === this.sessionEpoch && authService.user()?.id === capturedUserId`.
4. **Loading State & Challenge Request:** Set `inFlightLinking = true`, `linkingState = 'challenging'`, `sdk.setConnectRequestParameters({ state: 'loading' })`, and call `api.createTonChallenge({ chain_id: chainId })`.
5. **Handle Challenge Failure:** On error (`429`, `503`, network), if `capturedEpoch === this.sessionEpoch`, call `sdk.setConnectRequestParameters(null)`, set `linkingState = 'error'`, `linkingError = err`, `inFlightLinking = false`.
6. **Set Ready & Open Modal:** On `201`, verify `capturedEpoch === this.sessionEpoch`. Store `pendingChallenge = res`, start `challengeTimerId` for `res.expires_at`, call `sdk.setConnectRequestParameters({ state: 'ready', value: { tonProof: res.nonce } })`, set `linkingState = 'awaiting_wallet'`, and call `await sdk.openModal()`.
7. **Receive Wallet & Proof (`onStatusChange`):**
   - If `!wallet` or `!this.inFlightLinking` or `capturedEpoch !== this.sessionEpoch`: ignore.
   - Check `wallet.connectItems?.tonProof`:
     - If missing or `'error' in tonProof`: abort, reset `inFlightLinking = false`, `pendingChallenge = null`, `linkingState = 'error'`, do **not** call `/verify`.
     - Validate non-empty `wallet.account.walletStateInit`, `wallet.account.address`, `proof.payload`, `proof.signature`, `proof.domain.value`, `proof.timestamp > 0`, and `Number(wallet.account.chain) ∈ {-239, -3}`.
     - Validate `proof.payload === pendingChallenge.nonce` and `Date.now() < Date.parse(pendingChallenge.expires_at)`.
     - Never `slice()` or mutate signed fields; for optional `wallet.device?.appName`, omit (`null`) if `> 64` chars.
8. **Submit Verification (`POST /verify`):** Check `!verifySubmittedNonces.has(nonce)`, add `nonce` to `verifySubmittedNonces`, set `linkingState = 'verifying'`, call `api.verifyTonWallet(dto)`.
9. **Authoritative Result:** On `201` (if `capturedEpoch === this.sessionEpoch && authService.user()?.id === capturedUserId`), clear `pendingChallenge` & timer, set `linkingState = 'linked'`, `inFlightLinking = false`, and call `loadLinkedWallets()` to refresh from backend.
10. **Verification Rejection:** On `401`/`403`/`409`/`422`/`429`/`503`, set `linkingState = 'error'`, `linkingError = err`, `inFlightLinking = false`, and call `disconnectSdk()` if SDK connected an unverified wallet.

---

## 7. Race-Condition & Failure Design Matrix

| Scenario | Trigger | Expected Behavior | State Transition | Prevention Mechanism | Test Case |
|---|---|---|---|---|---|
| **Duplicate connect requests** | User clicks Connect twice before challenge resolves | Second click ignored | Stays `'challenging'` | `inFlightLinking` boolean lock | `S2-TC-08` |
| **Duplicate challenge requests** | Rapid re-trigger during pending challenge | Only 1 `POST /challenge` sent | Stays `'challenging'` | `inFlightLinking` lock | `S2-TC-08` |
| **Challenge expires while modal open** | Timer passes `expires_at` before wallet replies | Clear params, prompt retry, zero `/verify` | `'awaiting_wallet' -> 'error'` | `challengeTimerId` + `setConnectRequestParameters(null)` | `S2-TC-13` |
| **Proof arriving after expiration** | `onStatusChange` fires after `expires_at` | Reject locally, zero `/verify` | `'awaiting_wallet' -> 'error'` | `Date.now() >= expires_at` check | `S2-TC-17` |
| **Disconnect completing after new user logs in** | User A `disconnect()` resolves after User B starts Connect | User B awaits `disconnectInFlight` first | User B connects cleanly | Serialized `disconnectInFlight` + `sessionEpoch` | `S2-TC-16` |
| **Stale connection callbacks** | Late `onStatusChange` from prior epoch | Callback ignored | No signal change | `capturedEpoch !== sessionEpoch` guard | `S2-TC-17` |
| **Stale backend verification responses** | User switches/logs out before `201` returns | Response discarded | Signals remain reset | `capturedEpoch` + `capturedUserId` check | `S2-TC-18` |
| **Initialization failure** | `new TonConnectUI(...)` throws | `sdkInitError` set, app intact | `'idle'`, `sdkInitialized=false` | `try/catch` in `ensureSdkInitialized()` | `S2-TC-02` |
| **Network failure** | `status === 0` on API call | Error banner, `inFlightLinking=false` | `-> 'error'` | `MrktApiService.handleError` | `S2-TC-09` |
| **Backend `429` responses** | Rate limit exceeded with `Retry-After` | Show `retryAfterSeconds` in `linkingError`/`balanceError` | `-> 'error'` | `ApiErrorInfo.retryAfterSeconds` | `S2-TC-09` |
| **User cancellation** | `onModalStateChange` `status==='closed'`, `closeReason==='action-cancelled'` | Reset lock & challenge, `linkingState='idle'` | `'awaiting_wallet' -> 'idle'` | `onModalStateChange` listener | `S2-TC-14` |
| **Repeated logout** | `logout()` / `clearMemorySession()` called twice | Idempotent reset, single `disconnect()` | Resets to `'idle'` | `lastUserId` equality check + `disconnectInFlight` | `S2-TC-05` |
| **Service destruction during pending requests** | `DestroyRef` fires mid-request | Unsubscribe listeners, clear timers, bump epoch | Destroyed cleanly | `DestroyRef.onDestroy` + `takeUntilDestroyed` | `S2-TC-19`, `S2-TC-20` |

---

## 8. Security Requirements
- Never store private keys, seed phrases, mnemonics, or raw `nonce`/`signature`/`walletStateInit` in `localStorage`/`sessionStorage` or logs.
- Never trust `sdk.connected` as backend verification.
- Never pass or accept client-supplied `user_id` on `/challenge` or `/verify`.
- Never call `sendTransaction`, sign transactions, or execute financial transfers.
- Never `slice()` or mutate signed proof fields.

---

## 9. Detailed Vitest Test Matrix (PLANNED — NOT YET EXECUTED)

| Test ID | Scenario | Preconditions | Mocked SDK Behavior | Actions | Expected Signals / State | Expected API Calls | Pass Criteria |
|---|---|---|---|---|---|---|---|
| `S2-TC-01` | Successful SDK initialization | Browser env, authenticated `OPERATOR` | Mock `TonConnectUI` factory succeeds | Call `ensureSdkInitialized()` | `sdkInitialized=true`, `sdkInitError=null` | `0` | Constructed once with manifest URL |
| `S2-TC-02` | Initialization failure | Authenticated `OPERATOR` | Mock `TonConnectUI` constructor throws | Call `startLinking(-239)` | `sdkInitialized=false`, `sdkInitError` non-null | `0` | Error captured without uncaught throw |
| `S2-TC-03` | Duplicate initialization prevention | Authenticated `OPERATOR` | Mock factory spy | Call `ensureSdkInitialized()` twice | `sdkInitialized=true` | `0` | Factory called `1` time |
| `S2-TC-04` | Auth restoration | `restoreSession()` sets `user` | `restoreConnection` mocked | Init service after auth | `lastUserId` synced; no auto-verify | `0` | Does not mark SDK wallet linked |
| `S2-TC-05` | User logout | User A has linked wallets & SDK connected | `disconnect()` resolves | `auth.clearMemorySession()` | `linkedWallets=[]`, `selectedBalance=null`, `linkingState='idle'` | `0` | `disconnect()` called; `sessionEpoch` bumped |
| `S2-TC-06` | User switching | User A logged in, SDK connected | `disconnect()` resolves | Switch `auth.user` to User B | User A signals cleared; `disconnect()` called | `0` | User B starts clean |
| `S2-TC-07` | Session invalidation on repeated logout | User logged out | `connected=false` | Clear session twice | Signals remain clean | `0` | `disconnect()` not called redundantly |
| `S2-TC-08` | Successful challenge & duplicate lock | Authenticated `OPERATOR` | `setConnectRequestParameters`, `openModal` | Click `startLinking(-239)` twice rapidly | `linkingState='awaiting_wallet'` | `1` `POST /challenge` | Loading -> ready params set; 1 API call |
| `S2-TC-09` | Challenge request failure (`429` / `503`) | Authenticated `OPERATOR` | `setConnectRequestParameters` spy | `startLinking(-239)` -> flush `429` (`Retry-After: 12`) | `linkingState='error'`, `linkingError.retryAfterSeconds=12` | `1` `POST /challenge` | `setConnectRequestParameters(null)` called |
| `S2-TC-10` | Successful proof verification | Challenge active | `onStatusChange` emits valid `V4R2` `tonProof` | Emit wallet -> flush `201` + `GET /` `200` | `linkingState='linked'`, `linkedWallets` updated | `POST /verify` + `GET /` | Exact proof fields preserved |
| `S2-TC-11` | Invalid or incomplete proof | Challenge active | `onStatusChange` emits missing `walletStateInit` or `'error' in tonProof` | Emit malformed wallet | `linkingState='error'`, `inFlightLinking=false` | `0` `POST /verify` | Rejected locally before backend call |
| `S2-TC-12` | Unsupported chain | Challenge active (`-239`) | `onStatusChange` emits `account.chain: '999'` | Emit unsupported chain | `linkingState='error'` | `0` `POST /verify` | Rejected locally |
| `S2-TC-13` | Challenge expiration while modal open | Modal open (`ttl=300`) | `setConnectRequestParameters` spy | Advance fake timer `301s` | `linkingState='error'` | `0` `POST /verify` | `setConnectRequestParameters(null)` called |
| `S2-TC-14` | User cancellation (`onModalStateChange`) | Modal open | `onModalStateChange` emits `{ status: 'closed', closeReason: 'action-cancelled' }` | Emit close event | `linkingState='idle'`, `inFlightLinking=false` | `0` `POST /verify` | Can immediately start new link |
| `S2-TC-15` | Disconnect failure recovery | User A connected | `disconnect()` rejects | Trigger logout | Local signals still cleared, `disconnectInFlight=null` | `0` | Error does not wedge future users |
| `S2-TC-16` | Disconnect/connect race | User A slow `disconnect()` pending | Deferred `disconnect()` promise | Switch to User B & call `startLinking(-239)` | User B waits for User A `disconnect()` | `1` `POST /challenge` after settle | `openModal` never cancelled by old `disconnect()` |
| `S2-TC-17` | Late proof callback | Challenge expired / epoch bumped | `onStatusChange` emits proof after expiry/logout | Emit late wallet | Ignored / error | `0` `POST /verify` | Signals unaffected |
| `S2-TC-18` | Late API response | `POST /verify` in flight for User A | Mock SDK | Switch to User B before `201` flushes | User A wallet discarded | `1` `POST /verify` | `linkedWallets` stays `[]` for User B |
| `S2-TC-19` | Listener cleanup | SDK initialized | `unsubscribeStatus` & `unsubscribeModal` spies | Destroy `TestBed` | Timers & listeners cleared | `0` | Both unsubscribe spies called `1` time |
| `S2-TC-20` | Service destruction during pending request | `POST /challenge` pending | Mock SDK | Destroy `TestBed` before flush | No signal writes after destroy | `1` aborted/ignored | Zero errors on destroy |

---

## 10. Substep Implementation Plan
1. **Substep 2.1 — SDK Initialization, Lifecycle Listeners & Auth Session Isolation:**
   - **Files:** `frontend/src/app/core/services/ton-connect.service.ts`, `frontend/src/app/ton-connect.service.spec.ts`.
   - **Scope:** `TON_CONNECT_UI_FACTORY`, lazy `try/catch` init, `onStatusChange`, `onModalStateChange`, `DestroyRef` cleanup, `AuthService.user()` `effect()`, `sessionEpoch`, serialized `disconnectSdk()`.
   - **Tests:** `S2-TC-01`–`S2-TC-07`, `S2-TC-14`–`S2-TC-16`, `S2-TC-19`, `S2-TC-20`.
2. **Substep 2.2 — Challenge, Proof Validation & Verify Flow:**
   - **Files:** `ton-connect.service.ts`, `ton-connect.service.spec.ts`.
   - **Scope:** `startLinking(chainId)`, `setConnectRequestParameters` loading/ready/null, `challengeTimerId`, pre-`/verify` contract guards (`VAL-05`), `verifySubmittedNonces`, `POST /verify` + epoch guards.
   - **Tests:** `S2-TC-08`–`S2-TC-13`, `S2-TC-17`, `S2-TC-18`.
3. **Substep 2.3 — Linked Wallets List, Unlink & Balance Epoch Isolation:**
   - **Files:** `ton-connect.service.ts`, `ton-connect.service.spec.ts`.
   - **Scope:** `loadLinkedWallets()`, `unlinkWallet(id)`, `refreshBalance(id)` with `balanceRequestEpoch` & `selectedWalletId` guard (never showing `0` on `503`).
   - **Tests:** `FE-TC-15`, `FE-TC-16`, `FE-TC-17` + full `ng test --watch=false` & `ng build`.

---

## 11. Acceptance Criteria
- All 20 planned Vitest tests (`S2-TC-01`–`S2-TC-20`) + existing 18 tests pass (`ng test --watch=false` exit `0`).
- `ng build` passes (`exit 0`).
- Zero `sendTransaction` calls, zero `localStorage` auth/proof secret writes, zero backend/Step 1 regressions.

---

## 12. Risks & Unresolved Assumptions
- **`UNVERIFIED ASSUMPTION`:** Runtime behavior of `TonConnectUI` constructor and `onStatusChange` inside Vitest `jsdom` when not mocked (mitigated by `TON_CONNECT_UI_FACTORY` injection token for unit tests, and `ng build` verification for real bundle).
- **Manifest URL Source:** Step 2 reads `manifestUrl` via config/origin helper (`window.location.origin + '/tonconnect-manifest.json'` in dev); Staging HTTPS remains external to Step 2.

---

## 13. Explicit Exclusions
- No `/wallets` UI component, routing, or sidebar changes (belongs to Step 3).
- No `TransactionSignRequestDTO` preview UI (belongs to Step 3).
- No Staging HTTPS provisioning or live Tonkeeper E2E (belongs to Step 4).
- No backend, DB, migration, or `.env` changes.

---

## 14. Dependencies on Step 3 & Step 4
- **Step 3 (`WalletsComponent` & `/wallets`):** Consumes `TonConnectService` signals and methods directly (`startLinking`, `loadLinkedWallets`, `unlinkWallet`, `refreshBalance`, `disconnectSdk`).
- **Step 4 (Staging HTTPS & Live Tonkeeper):** Uses `TonConnectService` with live HTTPS `tonconnect-manifest.json` and matching `TONCONNECT_EXPECTED_DOMAIN`.
