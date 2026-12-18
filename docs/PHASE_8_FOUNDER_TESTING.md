# DeadlineX — Phase 8: Founder Testing & First Student Beta Preparation

**Repository:** `https://github.com/ankeshbit/DeadlineX.git`  
**Local Project:** `C:\Users\ankes\OneDrive\Desktop\DeadlineX`  
**Branch:** `main` (starting commit `f10c1c5`; changes intentionally uncommitted/unpushed per Phase 8 constraints)

---

## 1. Readiness Verdict for First 20–30 Student Controlled Beta

**Verdict:** **CONDITIONALLY READY FOR CONTROLLED 20–30 STUDENT BETA**

The full application stack, authentication flows, onboarding, 4-tier eligibility matching, saved opportunities, application tracker, reminders/Mailpit email delivery, admin safeguards, privacy controls, responsive UI across 4 viewports, and automated test suites are working reliably without cross-user leakage or test-data contamination.

**Why it is conditional (founder action required before student invites go out):**
1. **Zero approved listings in `deadlinex`:** All `158` active opportunities remain `pending_verification` (`3` are `expired`). Students logging in right now see the `"No verified opportunities published yet"` empty state until the founder promotes an admin account and explicitly approves curated opportunities.
2. **7 newly ingested opportunities have no persisted audit row yet:** Automated Celery Beat ingestion (`2026-12-14 08:16:16–08:16:29 UTC`) added 7 new records (`154 -> 161`), so `opportunities=161` while `opportunity_audits=154`. Because the Quality Audit repository joins `opportunities` with `opportunity_audits`, admins must trigger **Recompute Audit** on `/admin/audit` (or inspect `/admin` / `/admin/ingestion`) to see newly synced records in the Quality Audit queue.
3. **Live Google OAuth consent screen (`accounts.google.com`) cannot run against the Firebase Auth Emulator:** The emulator opens its synthetic IDP widget (`http://localhost:9099/emulator/auth/handler?...providerId=google.com`) with no real Google accounts preloaded, so actual Google OAuth consent & token exchange must be verified manually once configured with a real Firebase project.

---

## 2. Baseline vs. Final Database State (`deadlinex`)

### A. Infrastructure Baseline & Health
- **Docker Compose services (`7/7` Up & Healthy):** `deadlinex-postgres`, `deadlinex-redis`, `deadlinex-firebase-emulator`, `deadlinex-mailpit`, `deadlinex-backend`, `deadlinex-worker`, `deadlinex-beat`.
- **Startup & Alembic:** `.\scripts\dev-start.ps1 -NoFrontend` (without `-WithDemoSeed`) and `.\scripts\dev-status.ps1` succeeded; `alembic upgrade head` and `alembic check` (`No new upgrade operations detected.`) succeeded; Celery worker ping returned `celery@dd258cdf2af3: OK pong (1 node online)`; HTTP `200` on `/healthz`, `/readyz`, `/docs`, Emulator (`:9099` / `:4000`), and Mailpit (`:8025`).

### B. Investigation of Baseline Shift from Phase 7 (`154` → `161` opportunities)
Phase 7 ended with `154` opportunities and `198` verification events. During Phase 8 local startup, scheduled Celery Beat polling (`2026-12-14 08:16:16–08:16:29 UTC`) legitimately ingested real upstream updates without auto-publishing anything:
- `+7` new `pending_verification` records from `Unstop Developer Internships` (`30214183`, `7009120d`) and `Unstop Open Hackathons` (`095712c9`, `dac10140`, `15a8881c`, `8c1928cf`, `1ec239e4`).
- `3` records transitioned to `expired` (`eaecda4d` Hurix AI, `bdf25042` Agent Stack 48, `feef2bca` Figma PhD Graphics removed upstream).
- `3` `edited` updates (`50d7ea15`, `dcfbf468`, `7304fd25`).

### C. Final Post-Testing `deadlinex` Counts & Database Isolation
- **PostgreSQL Databases Present:** `deadlinex`, `postgres` (`deadlinex_pytest` and `deadlinex_e2e` were created strictly for isolated runs and dropped cleanly afterward).
- **Exact `deadlinex` Counts After All Testing:**
  - `opportunities`: `161` (`pending_verification: 158`, `expired: 3`, `approved: 0`)
  - `opportunity_audits`: `154`
  - `opportunity_sources`: `15`
  - `opportunity_source_runs`: `81`
  - `opportunity_verifications`: `211`
  - `users`: `1` (`427f9a81-8d69-488a-b584-636c482a3aa9`, `student`, `email_verified=f`)
  - `saved_opportunities`: `0`
  - `applications`: `0`
  - `reminders`: `0`
  - `notifications`: `0`
  - `opportunity_reports`: `0`
  - `audit_logs`: `79`
  - `demo_or_e2e_rows`: `0`

---

## 3. Authentication, Onboarding & Student Walkthrough Verification

All browser E2E authentication and student workflows below ran against isolated database `deadlinex_e2e` and Firebase Auth Emulator (`http://127.0.0.1:9099`) via `frontend/e2e/phase8-walkthrough.spec.ts` and live Chromium checks:

1. **Registration, Validation & Verification (Playwright E2E):**
   - Verified signup form validation, duplicate email rejection, Firebase Auth Emulator email verification OOB flow, and `/login` redirect when navigating unauthenticated to `/opportunities`.
2. **Login, Password Reset & Session Persistence (Playwright E2E):**
   - Tested `/forgot-password` → Emulator OOB `oobCode` extraction → `/reset-password` password update → rejection of old/wrong password → login with new password → session persistence across `page.reload()` → `/admin` access denial for student accounts.
3. **Google OAuth Wiring & Emulator Check (Live Chromium Browser):**
   - Clicking `Continue with Google` on `/login` opens the Firebase Emulator IDP popup (`http://localhost:9099/emulator/auth/handler?...providerId=google.com` showing `Auth Emulator IDP Login Widget` → `Sign-in with Google.com` → `No Google.com accounts exist in the Auth Emulator. add Add new account`).
   - **Verified:** UI popup trigger, Firebase client wiring, and backend sync path work.
   - **Limitation (Not Tested Live):** Real Google OAuth consent screen and production provider tokens require a live Firebase project and manual founder verification prior to deployment.
4. **6-Field Onboarding & Profile Editing (Playwright E2E):**
   - Tested 6-field onboarding validation (rejecting invalid graduation year), adding skills (`+ Python`), preferences, and persistence across reload.
5. **Empty Discovery Feed UX (Playwright E2E + Unit Test):**
   - Verified zero-published student feed shows `"No verified opportunities published yet"` with `"Review profile"` and `"Check again"` actions rather than a misleading `"Clear filters"` button.
6. **4-Tier Eligibility Matching (Playwright E2E):**
   - Verified all 4 match badges render accurately against controlled test listings:
     - `Meets listed requirements`
     - `Possibly eligible` (missing optional CGPA criterion)
     - `Not eligible` (hard degree conflict overriding preferences)
     - `Eligibility unknown` (empty structured eligibility)
7. **Saved Opportunities, Application Tracker & IDOR Isolation (Playwright E2E):**
   - Tested saving/unsaving, creating a tracked application, duplicate application rejection (`HTTP 409`), invalid status update rejection (`HTTP 422`), and cross-student IDOR isolation (`HTTP 403` / `HTTP 404` when a peer user attempts to read/mutate another student's application).
8. **Calendar, Reminders, Idempotency & Mailpit Email Delivery (Playwright E2E):**
   - Created a personal reminder, triggered `fire_due_reminders` + `dispatch_pending_email_notifications` twice, verified idempotency (`fire2 == 0`, `disp2 == 0` on second pass), confirmed exactly 1 SMTP message delivered in Mailpit (`/api/v1/messages`), and verified `/reminders` and `/calendar` UI rendering.

---

## 4. Live Official-Source Audit of Sample Real Opportunities (`deadlinex`)

Inspected `11` real ingested listings in `deadlinex` against their official upstream pages/APIs using `SafeFetcher(..., respect_robots=True)` without modifying or auto-approving any `deadlinex` rows:

| ID Prefix | Title / Organization | Official Upstream Verification Result | Recommended Admin Action |
|---|---|---|---|
| `d6b0afb0` | *ASIA Hackathon* (DevHarbour, Unstop `1859609`) | Live & consistent (`LIVE`, `STARTED`, exact IST deadline, `open_to_all: True`, compensation matches) | **Ready for founder approval** |
| `3c06cb25` | *SPICE 01* (Pepper Build, Unstop `1856934`) | Live & consistent (`LIVE`, `STARTED`, exact IST deadline, `open_to_all: True`, compensation matches) | **Ready for founder approval** |
| `7009120d` | *Web Developer Internship* (Accesco Living) | Consistent with Unstop (`LIVE`, `STARTED`, `2026-12-27T00:00:00+05:30`, `eligibility={}`); newly synced so no audit row yet | Run **Recompute Audit**, then review/approve |
| `ce4fefab` | *2027 - Summer Software Engineer Intern, Dublin* (MongoDB) | Official URL returns HTTP `200` with matching `<title>`, missing description/deadline (`needs_review`) | Hold / clarify details before approval |
| `e2d065d7` | *FFE WSP Scholarship Program* | Confirmed **2 extraction bugs** vs `https://ffe.org/ffe-wsp-scholarship-program/`: DB captured family income limit (`INR 4,00,000`) as `compensation_text` and extracted `current_years: [2]` from negated text (`"applicants already in their 2nd year or above are not eligible"`) | Fix fields manually in admin editor (root cause fixed in code for future ingestion/audit) |
| `c1ef6e81` | *FFE – Info Edge Scholarship Program* | Official `ffe.org` page specifies `B.E/B.Tech` first-year Indian citizens, income `< INR 4 LPA`, `INR 50,000/year`; DB missed `current_years: [1]` & award amount | Edit eligibility & award manually before approval |
| `d14bd728` | *Mobile App Developer Internship* (Immverse) | Description states `Btech CSE or IT`; DB stored only `branches: ['cse']` | Edit branches to include `it` before approval |
| `7ecd2c6b` | *Web Developer Internship* (Sclaria) | Unstop filters are broad (`Fresher, Undergraduate, Postgraduate, Engineering Students`), while prose mentions `"Information Technology domain"`, causing over-restricted `branches: ['it']` | Clear/broaden branch filter before approval |
| `1d7df6c7` | *BuildUForward* | Upstream Unstop deadline moved earlier (`2026-12-19` vs DB `2027-01-10`) | Sync/update deadline before approval |
| `15bf4df3` | *Baloon National Hackathon 2.0* | Upstream Unstop deadline moved earlier (`2026-12-26` vs DB `2026-12-28`) | Sync/update deadline before approval |
| `30214183` | *UKCoSA* | Stipend (`₹10,000–₹20,000/month`) is conditional after 1-month unpaid training | Disclose condition clearly or hold |
| `bf5ae60c` | *CodeSpark India 2027* | Already flagged `needs_corrections` / `keep_pending` (`medium` risk, ₹600 fee) | Keep pending / verify fee disclosure |

**Zero auto-approvals performed:** `0` listings were approved in `deadlinex`; publication end-to-end (`approve` endpoint + audit logging + student isolation) was tested solely in isolated `deadlinex_e2e` runs (`admin-audit.spec.ts` & `phase8-walkthrough.spec.ts`).

---

## 5. Defects Found, Fixed & Verified in Phase 8

| # | Area & File | Confirmed Defect | Fix Applied & Verification |
|---|---|---|---|
| 1 | Student Empty Discovery (`frontend/src/pages/OpportunitiesPage.tsx`) | Zero-published database state showed `"No matching opportunities"` alongside a dead `"Clear filters"` button. | Split `hasActiveFilters` vs empty published feed (`"No verified opportunities published yet"` with `"Review profile"` and `"Check again"`). Updated & verified via Vitest (`opportunitiesAndAdmin.test.tsx`) and Playwright (`phase8-walkthrough.spec.ts`). |
| 2 | Report Modal Accessibility (`frontend/src/components/opportunities/ReportOpportunityDialog.tsx`) | Pressing `Escape` did not close the custom modal dialog. | Added `keydown` `Escape` handler to close dialog cleanly unless `submitting`. Verified in Playwright (`phase8-walkthrough.spec.ts`). |
| 3 | Ingestion Extractor (`backend/app/ingestion/extractor.py`) | Negated study-year phrases (e.g., `"2nd year or above are not eligible"`) extracted `current_years: [2]`; family income caps (e.g., `"Combined gross annual family income should be INR 4,00,000 or less"`) extracted as `compensation_text`; also removed a duplicate `tz_time_match` line. | Added negation context guard around `_YEAR_OF_STUDY_RE` and income-cap exclusions (`family income`, `annual income`, `gross income`, `income limit`, `income should`) in `_COMPENSATION_SNIPPET_RE`. Added unit test `test_extractor_skips_negated_study_years_and_family_income_caps` in `backend/tests/test_indian_opportunity_coverage.py`. Verified via `pytest` (`154 passed`). |
| 4 | Quality Audit Evaluator (`backend/app/modules/audit/evaluator.py`) | FFE-style negated study-year contradictions and family-income-cap compensation strings could pass `ready_for_approval`. | Added `_FFE_NEGATED_YEAR_RE` and `_INCOME_CAP_COMP_RE` checks so affected records flag `needs_corrections` / proposals instead of `ready_for_approval`. Verified via `pytest` (`154 passed`). |

---

## 6. Known UX & Operational Limitations (Deferred / Documented)

1. **Newly ingested records missing from `/admin/audit` until Recompute Audit runs:** Because `audit/repository.py` performs an `INNER JOIN` on `opportunity_audits`, Beat-synced opportunities remain visible in `/admin` and `/admin/ingestion` but do not appear in `/admin/audit` until an admin clicks **Recompute Audit** (or `run_opportunity_audit` runs after sync).
2. **Upstream deadline changes between polls (`BuildUForward`, `Baloon National Hackathon 2.0`):** Periodic sync picks up changes per source polling schedule, so admins should confirm live upstream deadlines immediately before hitting Approve.
3. **Prose heuristic narrowing (`Sclaria`, `Immverse`):** Deterministic keyword rules can occasionally narrow `branches` from descriptive prose; keep human review mandatory before approval.
4. **Google OAuth real provider consent:** Requires production Firebase credentials for true live manual verification.

---

## 7. Automated Verification Results (All Run After Final Relevant Edits)

### Backend (`deadlinex_pytest` — isolated ephemeral PostgreSQL DB, later dropped)
- `.\.venv\Scripts\python.exe -m ruff format --check .` → `167 files already formatted` (`0` errors)
- `.\.venv\Scripts\python.exe -m ruff check --no-cache .` → `All checks passed!` (`0` errors)
- `.\.venv\Scripts\python.exe -m mypy app` → `Success: no issues found in 128 source files`
- `alembic upgrade head` & `alembic check` on fresh `deadlinex_pytest` → `No new upgrade operations detected.`
- `.\.venv\Scripts\python.exe -m pytest -q` → **154 passed, 0 failed, 0 skipped**

### Frontend & Playwright E2E (`deadlinex_e2e` — isolated ephemeral PostgreSQL DB + Emulator + Mailpit, later dropped)
- `npm run lint` (`eslint .`) → **`0` errors** (`5` pre-existing `react-refresh/only-export-components` warnings)
- `npm run typecheck` (`tsc -b --noEmit`) → **Passed (`0` errors)**
- `npx vitest run --maxWorkers=2 --testTimeout=15000` → **14 test files passed, 56 tests passed (`0` failed, `0` skipped)**
- `npm run build` (`vite build`) → **Succeeded (`built in 19.46s`)**
- `npm run test:e2e` (Chromium, `4 passed (4.0m)`):
  - `e2e/admin-audit.spec.ts` (`16.2s`) — Admin Quality Audit evidence, filter, correction proposal, approval safeguard, audit log, and student isolation
  - `e2e/phase8-walkthrough.spec.ts` (`37.0s`) — Full signup/reset/login/reload/admin-guard, 6-field onboarding, empty discovery state, 4 eligibility tiers, Escape modal close, save + tracker IDOR, reminder + `fire_due_reminders` / `dispatch_pending_email_notifications` idempotency, Mailpit SMTP receipt, `/calendar` & `/reminders`
  - `e2e/responsive-audit.spec.ts` (`39.6s`) — Zero horizontal overflow (`scrollWidth <= innerWidth`) and clean console/network behavior across `1440px`, `1366px`, `768px`, and `390px` viewports across public, student, and admin routes
  - `e2e/student-journey.spec.ts` (`7.5s`) — Complete student journey, privacy JSON export, account deletion, and admin moderation/analytics/audit

---

## 8. Commands to Run & Inspect Locally

```powershell
# Start local Docker services + frontend dev server
.\scripts\dev-start.ps1

# Check health of all 7 containers, backend endpoints, and local DB status
.\scripts\dev-status.ps1

# Stop services cleanly without deleting data
.\scripts\dev-stop.ps1
```

**Uncommitted working tree changes remaining intentionally for founder review (`git status --short`):**
- `M backend/app/ingestion/extractor.py`
- `M backend/app/modules/audit/evaluator.py`
- `M backend/tests/test_indian_opportunity_coverage.py`
- `M frontend/src/components/opportunities/ReportOpportunityDialog.tsx`
- `M frontend/src/pages/OpportunitiesPage.tsx`
- `M frontend/tests/opportunitiesAndAdmin.test.tsx`
- `?? frontend/e2e/phase8-walkthrough.spec.ts`
- `?? docs/PHASE_8_FOUNDER_TESTING.md`
