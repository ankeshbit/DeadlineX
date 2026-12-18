# DeadlineX — Authentication Debugging, Root Cause Analysis & Complete Fix Report

**Date:** 2026-12-18  
**Branch:** `main`  
**Scope:** End-to-end authentication audit, root-cause diagnosis, targeted fixes, and automated/browser verification across React/Vite Firebase Client SDK, FastAPI Firebase Admin SDK (`check_revoked=True`), Firebase Auth Emulator, and Mailpit.  
**Environment Boundary:** Local Docker + Vite development and isolated test databases (`deadlinex_pytest`, `deadlinex_e2e`). Production Neon databases and live Firebase credentials were not modified or queried.

---

## 1. Executive Summary

Authentication across DeadlineX's core architecture (Firebase Authentication Client SDK + FastAPI `FirebaseAdminTokenVerifier` with `check_revoked=True` + PostgreSQL user synchronization) was structurally sound on the backend, but **five concrete frontend lifecycle and routing defects** degraded real user flows:

1. **Stale `authError` leaking across auth routes (`/login` → `/signup`)** *(reproduced live in Playwright before fixes)*.
2. **Missing Firebase default email-action routes (`/__/auth/action`, `/auth/action`)** returning `404 Page not found` *(reproduced live in Playwright before fixes)*.
3. **Stale unverified session restoration on refresh and tab switch** because `onAuthStateChanged` trusted cached Firebase session state without refreshing unverified users.
4. **Partial auth-sync failure leaving Firebase SDK signed in** inside IndexedDB if `POST /v1/auth/sync` failed after Firebase login/signup/Google sign-in.
5. **Post-logout sticky `suppressRedirectState`, missing invalid-code lockdown on `/reset-password`, missing `<h1>` landmark heading on `AuthLayout`, and incomplete `FIREBASE_ERROR_MESSAGES` coverage.**

All five issues have been fixed without changing Firebase Authentication architecture, weakening backend `check_revoked=True` verification, or touching the local `deadlinex` development database user/admin state.

---

## 2. Environment & Architecture Audit

| Layer | Verified Implementation |
|---|---|
| Frontend Firebase SDK | `frontend/src/lib/firebase.ts`: Connects to Firebase Auth Emulator (`connectAuthEmulator`) when `VITE_FIREBASE_USE_EMULATOR=true` and configures `GoogleAuthProvider` (`select_account`). |
| Frontend Session & API Client | `frontend/src/providers/AuthProvider.tsx` & `frontend/src/lib/apiClient.ts`: Attaches `Authorization: Bearer <idToken>`, retries once on `401` with `getIdToken(true)`, invokes `onUnauthorized` on persistent `401`. |
| Backend Token Verification | `backend/app/core/security.py`: `FirebaseAdminTokenVerifier` always verifies tokens with `check_revoked=True`, blocks revoked/expired/malformed tokens (`401 invalid_token`), enforces active `User.status`, `require_verified` (`403 email_not_verified`), and `require_admin` (`403 forbidden`). |
| Account Sync & Lifecycle | `backend/app/modules/auth/service.py` & `backend/app/modules/users/service.py`: Idempotent `POST /v1/auth/sync` with transactional user + initial profile upsert; `DELETE /v1/me` deletes Firebase identity and user data with token revocation. |
| Local Emulator & CORS Config | Backend uses `FIREBASE_PROJECT_ID=deadlinex-local` and `FIREBASE_AUTH_EMULATOR_HOST=firebase-emulator:9099` (`127.0.0.1:9099` from host); `CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173`. |

**Confirmed External Blocker (Unchanged):** Live Google OAuth (`accounts.google.com`) requires real Firebase Console project credentials (`VITE_FIREBASE_USE_EMULATOR=false`, live `VITE_FIREBASE_API_KEY`, authorized domain, Google provider secret, and `FIREBASE_SERVICE_ACCOUNT_BASE64`). Only the Firebase Auth Emulator sign-in/popup flow could be exercised locally.

---

## 3. Root Causes Identified

### Defect 1 — Stale `authError` Bleeds Between `/login` and `/signup` *(Reproduced Live)*
- **Root Cause:** `AuthProvider` stored `authError` in context state across routes. Navigating from `/login` (after a failed login attempt) to `/signup` via `"Create an account"` left `FormErrorBanner` (`message={submitError ?? authError}`) rendering `"Invalid email or password."` on `/signup`.
- **Evidence:** Pre-fix Playwright diagnostic showed `SIGNUP ALERT AFTER NAV FROM FAILED LOGIN: [ 'Invalid email or password.' ]`.
- **Fix:** Added a route-change guard in `PublicOnlyRoute` (`frontend/src/components/auth/RouteGuards.tsx`) that invokes `clearAuthError()` whenever navigating between `/login` and `/signup` (preserving incoming `"Your session expired..."` banners when redirected from a protected route, and avoiding React StrictMode double-mount false clears). Also attached `onClick={clearAuthError}` to the `"Forgot password?"` link in `frontend/src/pages/LoginPage.tsx`.

### Defect 2 — Missing Firebase Action Link Handler Routes (`/__/auth/action`, `/auth/action`) *(Reproduced Live)*
- **Root Cause:** `AppRoutes` (`frontend/src/App.tsx`) only registered `/reset-password` and had no handler for Firebase's default `/__/auth/action` or `/auth/action` URLs (`mode=verifyEmail`, `mode=resetPassword`).
- **Evidence:** Pre-fix Playwright navigation to `/__/auth/action?mode=resetPassword&oobCode=test` rendered `404 Page not found`.
- **Fix:** Created `frontend/src/pages/AuthActionPage.tsx` and registered both `/auth/action` and `/__/auth/action` in `frontend/src/App.tsx`. Added `applyActionCode` to `firebaseAuthClient` (`frontend/src/lib/firebase.ts`).
  - `mode=resetPassword` forwards query parameters cleanly to `/reset-password`.
  - `mode=verifyEmail` applies `applyActionCode(oobCode)` (deduplicated per `oobCode` against React 18 StrictMode double-effects) and calls `refreshVerification()` if signed in.
  - Unsupported or missing modes show clear feedback and recovery navigation links.

### Defect 3 — Cached Unverified Session State Stale Across Refresh / Tab Switch
- **Root Cause:** When restoring an existing unverified session (`!nextUser.emailVerified`), `onAuthStateChanged` (`frontend/src/providers/AuthProvider.tsx`) synced the stale cached user without reloading from Firebase or forcing an ID token refresh.
- **Fix:**
  - On initial session restore for `!nextUser.emailVerified`, `onAuthStateChanged` calls `authClient.reloadCurrentUser()` and, if `emailVerified` flipped `true`, forces `authClient.getIdToken(true)` before calling `syncUserSession`.
  - Added a throttled (`>= 5s`) `focus` / `visibilitychange` listener while `status === "authenticated" && account && !account.email_verified` so verifying in another tab updates the UI and backend automatically without a manual click.

### Defect 4 — Orphaned Firebase Session After Failed Backend `/v1/auth/sync`
- **Root Cause:** In `loginWithEmail`, `signupWithEmail`, and `loginWithGoogle` (`frontend/src/providers/AuthProvider.tsx`), if Firebase authentication succeeded and backend `syncUserSession` subsequently rejected (e.g. `503`), the user remained signed into Firebase IndexedDB while `AuthProvider` reported `unauthenticated`.
- **Fix:** Extracted `syncAfterFirebaseAuth` helper in `AuthProvider.tsx` that awaits `authClient.signOut()` and resets `firebaseUser`, `account`, and `status = "unauthenticated"` whenever `getIdToken(true)` or `syncUserSession` fails after Firebase auth succeeded.

### Defect 5 — Guard / Reset / Accessibility / Error-Mapping Polish
- **`handleUnauthorized` race (`AuthProvider.tsx`):** Guarded `authClient.signOut()` with `suppressListenerSyncRef.current = true` inside `try/finally` so `onAuthStateChanged(null)` cannot prematurely wipe the `"Your session expired or was revoked. Please log in again."` message before `resetSession` sets it.
- **Sticky `suppressRedirectState` (`AuthProvider.tsx`, `RouteGuards.tsx`):** Cleared `suppressRedirectState` via `clearRedirectSuppression()` once unauthenticated `/login` renders in `PublicOnlyRoute`, restoring `{ from }` redirect preservation on future protected-route navigations after logout.
- **Invalid/expired reset link state (`ResetPasswordPage.tsx`):** Added `codeStatus` tracking (`"idle" | "checking" | "valid" | "invalid"`). When `?oobCode=` fails `verifyPasswordResetCode`, the form is hidden and a `"Request a new reset link"` action is shown.
- **Auth semantic heading (`AuthLayout.tsx`) & Firebase error codes (`firebase.ts`):** Rendered `<h1 className="text-xl font-semibold leading-tight tracking-tight">` inside `AuthLayout`; added clear messages for `auth/popup-blocked`, `auth/unauthorized-domain`, `auth/operation-not-allowed`, `auth/account-exists-with-different-credential`, `auth/user-token-expired`, and `auth/requires-recent-login`, using `satisfies AuthClient` on `firebaseAuthClient`.

---

## 4. Modified & Created Files

- `frontend/src/lib/firebase.ts` — Added `applyActionCode`, expanded `FIREBASE_ERROR_MESSAGES`, typed `firebaseAuthClient` with `satisfies AuthClient`.
- `frontend/src/providers/AuthProvider.tsx` — Added `syncAfterFirebaseAuth` rollback, `reloadCurrentUser` + `getIdToken(true)` on unverified restore, throttled `focus`/`visibilitychange` verification refresh, `handleUnauthorized` listener suppression, and `clearRedirectSuppression`.
- `frontend/src/components/auth/RouteGuards.tsx` — Added path-transition `clearAuthError()` and post-logout `clearRedirectSuppression()` reset in `PublicOnlyRoute`.
- `frontend/src/components/auth/AuthLayout.tsx` — Replaced auth card `<h2>` with semantic `<h1>` preserving styling.
- `frontend/src/pages/LoginPage.tsx` — Cleared `authError` when clicking `"Forgot password?"`.
- `frontend/src/pages/ResetPasswordPage.tsx` — Added `codeStatus` validation/invalid-code guard for `?oobCode=`.
- `frontend/src/pages/AuthActionPage.tsx` — New handler for `/auth/action` and `/__/auth/action` (`verifyEmail` and `resetPassword`).
- `frontend/src/App.tsx` — Registered `/auth/action` and `/__/auth/action` routes.
- `backend/tests/test_security_and_auth.py` — Added `test_firebase_auth_emulator_verification_and_password_reset`.
- `frontend/tests/authAndGuards.test.tsx` — Added 4 new tests covering `/login` → `/signup` error clearing, backend sync failure rollback, external verification auto-reload, invalid `ResetPasswordPage` `?oobCode=`, and `/__/auth/action?mode=verifyEmail`.
- `frontend/e2e/phase8-walkthrough.spec.ts` — Expanded auth coverage to test `/__/auth/action?mode=verifyEmail`, `/__/auth/action?mode=resetPassword`, `/login` → `/signup` stale error clearance, reload verification persistence, and `390x844` mobile responsive auth layout.

---

## 5. Scenario Coverage Matrix (A–H)

| Scenario | Result | Verification Source |
|---|---|---|
| A. Email Registration & Sync Rollback | Verified | Vitest (`authAndGuards.test.tsx`), `pytest` (`test_security_and_auth.py`), Playwright (`phase8-walkthrough.spec.ts`) |
| B. Login / Invalid Credentials / Logout / Emulator Google Sign-In | Verified (Emulator) / Blocked (Live Google OAuth) | Vitest (`authAndGuards.test.tsx`), Playwright (`phase8-walkthrough.spec.ts`). Live `accounts.google.com` blocked until live Firebase config. |
| C. Email Verification (`403`, `/__/auth/action`, Auto-Reload) | Verified | `pytest` (`test_firebase_auth_emulator_verification_and_password_reset`), Vitest (`authAndGuards.test.tsx`), Playwright (`phase8-walkthrough.spec.ts`) |
| D. Password Reset (`/forgot-password`, `/__/auth/action`, Old Password Rejected) | Verified | `pytest` (`test_firebase_auth_emulator_verification_and_password_reset`), Vitest (`authAndGuards.test.tsx`), Playwright (`phase8-walkthrough.spec.ts`) |
| E. Persistence Across Reload & Multi-Tab State | Verified | Playwright (`phase8-walkthrough.spec.ts`, `student-journey.spec.ts`) |
| F. Protected Routes, RBAC & IDOR | Verified | Vitest (`authAndGuards.test.tsx`), `pytest` (`test_security_and_auth.py`), Playwright (`admin-audit.spec.ts`, `phase8-walkthrough.spec.ts`) |
| G. Token Revocation (`check_revoked=True`), Expired/Malformed, Suspended | Verified | `pytest` (`test_firebase_auth_emulator_end_to_end_sync_and_revocation`) |
| H. Mobile Viewport (`390x844`) & `<h1>` Landmark | Verified | Playwright (`phase8-walkthrough.spec.ts`: `scrollWidth <= innerWidth` clean) |

---

## 6. Post-Final-Edit Verification Results

All checks ran cleanly **after the final code and test edits**:

| Check | Command | Result |
|---|---|---|
| Backend Formatting | `.\.venv\Scripts\python.exe -m ruff format --check .` | Passed (167 files formatted) |
| Backend Lint | `.\.venv\Scripts\python.exe -m ruff check .` | Passed (All checks passed) |
| Backend Type Check | `.\.venv\Scripts\python.exe -m mypy app` | Passed (0 issues in 128 source files) |
| Backend Full Pytest | Isolated `deadlinex_pytest`, `alembic upgrade head`, `pytest -q` | Passed (**157 passed, 0 failed**; includes 10/10 in `tests/test_security_and_auth.py` with live Firebase Auth Emulator) |
| Frontend Lint | `npm run lint` (`eslint .`) | Passed (0 errors, 5 pre-existing `react-refresh/only-export-components` warnings) |
| Frontend Type Check | `npm run typecheck` (`tsc -b --noEmit`) | Passed (0 errors) |
| Frontend Unit Tests | `npx vitest run --maxWorkers=2 --testTimeout=15000` | Passed (**14 test files, 60 tests passed**; 10/10 in `tests/authAndGuards.test.tsx`) |
| Frontend Production Build | `npm run build` | Passed (`tsc -b && vite build` clean) |
| Playwright E2E Suite | `npm run test:e2e` (isolated `deadlinex_e2e` + live Emulator + Mailpit) | Passed (**4/4 E2E specs passed in 5.3m**: `admin-audit.spec.ts`, `phase8-walkthrough.spec.ts`, `responsive-audit.spec.ts`, `student-journey.spec.ts`) |

---

## 7. Local Database Safety Verification

Verified directly against local Docker PostgreSQL database `deadlinex` after all tests completed:
- `users`: `1` (untouched)
- `opportunities`: `225` (real ingested records; `0` auto-approved, `0` demo/E2E test rows)
- Isolated `deadlinex_pytest` was dropped cleanly after `pytest`; `deadlinex_e2e` remained strictly isolated from `deadlinex`.

---

## 8. Remaining Manual Prerequisite for Production Google OAuth

1. Create/configure a live Firebase project with **Email/Password** and **Google** providers enabled and authorized frontend domains (`localhost`, production domain).
2. Populate real frontend Firebase Web SDK env variables (`VITE_FIREBASE_USE_EMULATOR=false`, `VITE_FIREBASE_API_KEY`, `VITE_FIREBASE_AUTH_DOMAIN`, `VITE_FIREBASE_PROJECT_ID`, etc.) and backend `FIREBASE_SERVICE_ACCOUNT_BASE64`.
3. Re-test live `Continue with Google` (`accounts.google.com`) and live verification/reset emails outside the Emulator.
