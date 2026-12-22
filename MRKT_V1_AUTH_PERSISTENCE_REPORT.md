# MRKT V1 — Authentication Persistence Report (`F5` Session Fix)

**Date:** 2026-12-20  
**Status:** `VERIFIED_PASS`

---

## 1. Root Cause Analysis

When refreshing the browser (`F5`) on `http://localhost:4200`, users were redirected to `/login` even though their refresh session in the database was still valid.

### Evidence & Mechanism
1. **In-Memory Access & CSRF Tokens:** `AuthService` stores the access token and CSRF token in memory (`_accessToken`, `_csrfToken`), and refreshes on bootstrap via `restoreSession()` -> `POST /api/v1/auth/refresh`.
2. **Origin / Cookie Domain Mismatch:**
   - The Angular frontend was served on `http://localhost:4200`.
   - `PreferencesService` (`DEFAULT_PREFERENCES.apiBaseUrl`) defaulted to `http://127.0.0.1:8000/api/v1`.
   - Browsers treat `localhost` and `127.0.0.1` as distinct cookie domains.
   - During login (`POST http://127.0.0.1:8000/api/v1/auth/login`), the backend set `mrkt_refresh_token` (`HttpOnly`, `SameSite=Lax`, `Path=/api/v1/auth`) and `mrkt_csrf_token` (`httponly=False`, `SameSite=Lax`, `Path=/`) on `127.0.0.1`.
   - On `http://localhost:4200`, `document.cookie` could not read `mrkt_csrf_token` from `127.0.0.1`.
3. **403 Forbidden on Refresh:**
   - After `F5`, `_csrfToken()` was `null` in memory and `readCsrfFromCookie()` returned `null`.
   - `POST /api/v1/auth/refresh` was sent without the `X-CSRF-Token` header.
   - `verify_cookie_csrf_and_origin` (`backend/app/modules/auth/dependencies.py`) rejected the request with `403 Forbidden ("CSRF validation failed.")`, causing `AuthService.restoreSession()` to clear auth state and redirect to `/login`.

---

## 2. Implemented Fix (Unified Same-Origin API Path)

Instead of weakening CSRF, `HttpOnly`, or `SameSite=Lax` protections, or storing tokens/passwords in `localStorage`, the frontend now communicates with the backend through a unified same-origin `/api/v1` path:

1. **Angular Dev Proxy (`frontend/proxy.conf.json` & `frontend/angular.json`):**
   - Added `/api` proxy targeting `http://127.0.0.1:8000` with `changeOrigin: false` (preserving `Origin: http://localhost:4200` and setting cookies on `localhost:4200`).
   - Wired `"proxyConfig": "proxy.conf.json"` into `projects.mrkt-frontend.architect.serve.options`.
2. **Same-Origin Default API Base URL (`frontend/src/app/core/services/preferences.service.ts`):**
   - Changed `DEFAULT_PREFERENCES.apiBaseUrl` from `'http://127.0.0.1:8000/api/v1'` to `'/api/v1'`.
   - Added automatic migration in `PreferencesService.load()` to upgrade any previously saved `http://127.0.0.1:8000/api/v1` or `http://localhost:8000/api/v1` in `localStorage` to `'/api/v1'`.
3. **UI & Test Alignment:**
   - Updated placeholder in `frontend/src/app/features/settings/settings.component.ts` to `'/api/v1'`.
   - Updated API URL expectations in `frontend/src/app/app.spec.ts` and `frontend/src/app/auth.spec.ts`.
4. **Backend Regression Tests (`backend/tests/test_auth_persistence.py`):**
   - Added automated tests covering both `ADMIN` and `OPERATOR` roles:
     - `HttpOnly` refresh cookie + readable `mrkt_csrf_token` cookie on login.
     - `403` rejection when `X-CSRF-Token` is missing on `/auth/refresh`.
     - `200` token rotation when `X-CSRF-Token` matches `mrkt_csrf_token`.
     - `200` on `/auth/me` with the rotated access token.
     - `204` on `/auth/logout` and `401/403` rejection on subsequent refresh attempts.

---

## 3. Security Verification

- **Refresh Token:** Remains `HttpOnly`, `SameSite=Lax`, `Path=/api/v1/auth` (never stored in `localStorage` or accessible to JS).
- **Access Token:** Kept in memory only; re-acquired silently on `F5` via `/api/v1/auth/refresh`.
- **CSRF Protection:** `verify_cookie_csrf_and_origin` remains fully enforced (double-submit `mrkt_csrf_token` cookie == `X-CSRF-Token` header + `Origin` validation against `cors_origins`).
- **Telegram Isolation:** Zero changes to Telegram sessions, `telegram_accounts`, or monitoring configuration.

---

## 4. Verification & Test Results

### Automated Tests
- **Backend (`pytest tests/test_auth_persistence.py tests/test_phase_07_step4_rbac_isolation.py -v`):** `5 passed, 0 failed` (covers `ADMIN` and `OPERATOR` cookie/CSRF refresh persistence, rotation, logout revocation, and RBAC isolation).
- **Frontend (`npx ng test --watch=false`):** `4 test files passed, 25 tests passed, 0 failed`.
- **Frontend Build (`npm run build`):** `EXIT 0`.

### Live Chrome E2E Verification (`http://localhost:4200`)
1. **Login & CSRF Cookie (`mushtag` / `ADMIN`):**
   - `document.cookie.includes('mrkt_csrf_token=')` -> `true` on `http://localhost:4200`.
2. **Hard Reload (`F5`) on `/telegram-accounts`:**
   - `POST http://localhost:4200/api/v1/auth/refresh` -> `200 OK`
   - `GET http://localhost:4200/api/v1/telegram-accounts` -> `200 OK`
   - User remained logged in as `mushtag (ADMIN)`, `tg_5794681526` (`CONNECTED`) remained displayed, zero MRKT console errors.
3. **Navigation & Second `F5` on `/opportunities`:**
   - Navigated `/dashboard` -> `/opportunities` -> `/telegram-accounts` -> `/opportunities`.
   - `F5` on `/opportunities`: `POST http://localhost:4200/api/v1/auth/refresh` -> `200 OK`, all opportunity/catalog API calls returned `200 OK`, zero JS errors.
4. **Logout & Session Revocation:**
   - Clicked `تسجيل الخروج` -> `POST http://localhost:4200/api/v1/auth/logout` -> `204 No Content`, redirected to `/login`.
   - `F5` on `/login` -> `POST http://localhost:4200/api/v1/auth/refresh` -> `403 Forbidden`, stayed on `/login`.
