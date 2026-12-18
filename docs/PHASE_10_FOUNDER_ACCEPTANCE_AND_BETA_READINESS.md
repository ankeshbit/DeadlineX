# DeadlineX — Phase 10: Founder Acceptance Testing & Controlled Beta Launch Readiness

**Repository:** `https://github.com/ankeshbit/DeadlineX.git`  
**Local Path:** `C:\Users\ankes\OneDrive\Desktop\DeadlineX`  
**Branch:** `main` (base commit `f10c1c5`; uncommitted/unpushed per strict Phase 10 safety rules)

---

## 1. Executive Summary & Final Launch Recommendation

**Verdict:** **`READY AFTER MANUAL APPROVAL`**

Every technical, architectural, security, ingestion-audit (`161 = 161`, `0` unaudited), safeguard, UI/responsive, and end-to-end workflow check passed after final edits across isolated databases (`deadlinex_pytest`, `deadlinex_e2e`) without touching Neon, production credentials, external email, or `deadlinex` user/opportunity states.

The platform cannot be declared `READY FOR CONTROLLED 20–30 STUDENT BETA` *yet* solely because three **mandatory human-gated actions** remain:
1. **No founder admin account exists yet in `deadlinex`** (`1` student row, `0` admin rows — zero arbitrary promotions performed).
2. **All `158` active opportunities remain `pending_verification`** (`3` expired, `0` approved), awaiting explicit founder approval (plus specific pre-approval edits surfaced on `4` of the 10 curated candidates below).
3. **Real Google OAuth provider consent is blocked locally** by missing live Firebase project credentials (local environment runs against Firebase Auth Emulator `deadlinex-local`).

---

## 2. Initial Repository State

- **Branch & Commit:** `main` at `f10c1c5 feat(opportunities): add real ingestion, quality audit, publication safeguards, and Phase 7 validation`.
- **Preserved Working Tree:** Uncommitted Phase 8–10 improvements across backend ingestion/audit/safeguards, frontend empty-feed & accessible report-modal fixes, unit/integration/E2E tests, and Phase 8/9 reports remain cleanly intact (`0` unintended edits, `0` commits pushed).

---

## 3. Infrastructure Verification (Local Docker & Operational Readiness)

| Check | Evidence Observed | Classification |
|---|---|---|
| Docker Compose (`7/7` services) | `deadlinex-postgres`, `deadlinex-redis`, `deadlinex-firebase-emulator`, `deadlinex-mailpit`, `deadlinex-backend`, `deadlinex-worker`, `deadlinex-beat` all `Up (healthy)` | Manually verified |
| `.\scripts\dev-status.ps1` | Backend `/healthz` (`200`, `{"status":"ok","service":"deadlinex-api","env":"local"}`), `/readyz` (`200`, `{"postgres":"ok","redis":"ok"}`), `/docs` (`200`), Emulator Auth (`:9099` `200`), Emulator UI (`:4000` `200`), Mailpit (`:8025` `200`); note Vite (`:5173`) is down until `.\scripts\dev-start.ps1` runs for interactive browsing | Manually verified |
| Celery Worker & Beat | `celery inspect ping` → `celery@dd258cdf2af3: OK pong (1 node online)`; Beat logs actively scheduling `fire-due-reminders`, `dispatch-pending-emails`, `poll-due-sources`, `recover-stale-worker-state` | Manually verified |
| Alembic Migrations | `alembic upgrade head` (`0001_initial` → `0009_p5_opportunity_audits`) & `alembic check` (`No new upgrade operations detected.`) | Automated (`deadlinex_pytest`) |
| Ops Runbooks Present | Verified [BACKUP_RESTORE.md](./operations/BACKUP_RESTORE.md) & [INCIDENT_RESPONSE.md](./operations/INCIDENT_RESPONSE.md) & [LOCAL_TESTING_GUIDE.md](./LOCAL_TESTING_GUIDE.md) | Manually inspected |

---

## 4. Admin Account Verification (`Phase 10A`)

- **Current `deadlinex` Accounts:** `users_total = 1` (`role = 'student'`, `status = 'active'`, `email_verified = false`), **`0` admin accounts exist**. No arbitrary existing user was promoted, and no fake founder email was invented.
- **CLI Safeguards Verified:** Running `docker compose exec -T backend python -m app.cli promote-admin nonexistent-founder-check@example.invalid` returned `No user found with email: ...` with exit code `1`. Idempotent promotion & RBAC admin enforcement are verified in isolated backend pytest (`cli` / `audit` / `production_hardening`) and Playwright (`admin-audit.spec.ts`, `student-journey.spec.ts`).
- **Exact Founder Signup & Promotion Procedure (Human Action Required):**
  1. Run `.\scripts\dev-start.ps1` so Vite starts at `http://localhost:5173`.
  2. Sign up at `http://localhost:5173/signup` using your chosen founder email, then verify email in Firebase Emulator UI (`http://localhost:4000/auth`).
  3. Complete onboarding, then promote via:
     ```powershell
     docker compose exec -T backend python -m app.cli promote-admin <founder-email>
     ```
  4. Refresh browser / re-login to unlock `/admin` and `/admin/audit`.

---

## 5. Founder Acceptance (Admin Workflow) Results

| Admin Capability | Verification Method & Result | Classification |
|---|---|---|
| Admin login, dashboard (`/admin`), Quality Audit (`/admin/audit`), filters & recomputation | Covered end-to-end in [admin-audit.spec.ts](file:///c:/Users/ankes/OneDrive/Desktop/DeadlineX/frontend/e2e/admin-audit.spec.ts) (`6.3s`) + [test_opportunity_audit.py](file:///c:/Users/ankes/OneDrive/Desktop/DeadlineX/backend/tests/test_opportunity_audit.py) | Automated E2E + Backend |
| Evidence inspection, source trust, URL check handling, duplicate candidate handling | Tested against real DB schema & `SafeFetcher` mocks in `admin-audit.spec.ts` & `test_opportunity_audit.py`; live 10-listing upstream checks run against `deadlinex` | Automated + Manual live check |
| Expired opportunity & broken-link sync | Verified in `test_phase9_auto_audit_on_ingestion_creation_expiry_idempotency_and_preservation` + verified `eaecda4d`, `bdf25042`, `feef2bca` in `deadlinex` show `expired_or_closed` / `mark_expired` / `broken` | Automated + Reconciled DB |
| Manual rejection, dismissed correction preservation & explicit approval safeguard | Verified across two idempotent `/v1/admin/audit/run` cycles and per-proposal reject/accept/edit in `test_opportunity_audit.py` + `admin-audit.spec.ts`; `0` auto-approvals performed | Automated |
| Immutable Audit Logs (`/admin/audit-logs`) | Verified `opportunity.rejected`, `opportunity.approved`, `opportunity.corrections_reviewed`, PII redaction, and read-only enforcement in `admin-audit.spec.ts` & `test_admin_audit_and_analytics.py` | Automated E2E + Backend |
| Founder manual review inside live `:5173` session | Requires founder signup + promotion in Section 4 | **Human approval required** |

---

## 6. Student Journey & Responsive Workflow Results

| Student Capability | Verification Method & Result | Classification |
|---|---|---|
| Registration, validation, duplicate-email guard, email verification OOB, password reset (`oobCode`), wrong-password rejection | Passed in Playwright Chromium ([phase8-walkthrough.spec.ts](file:///c:/Users/ankes/OneDrive/Desktop/DeadlineX/frontend/e2e/phase8-walkthrough.spec.ts), `24.4s`) | Automated E2E |
| 6-field onboarding (`college`, `degree`, `branch`, `current_year`, `graduation_year`, `timezone`) + skills + preferences | Passed across reload in `phase8-walkthrough.spec.ts` + Vitest (`onboardingProfileSettings.test.tsx`) | Automated E2E + Unit |
| Empty discovery state (0 published -> `"No verified opportunities published yet"`), pending/rejected isolation (`404`), 4 match tiers (`eligible`, `possibly_eligible`, `not_eligible`, `unknown`) | Passed in `phase8-walkthrough.spec.ts` + `admin-audit.spec.ts` + live `GET /v1/opportunities` returning `0` items when `approved = 0` | Automated E2E + Live API |
| Saved opportunities, Application Tracker, status updates, `409` duplicate, `422` invalid status, peer IDOR (`403`/`404`) | Passed in `phase8-walkthrough.spec.ts` + `student-journey.spec.ts` | Automated E2E |
| Calendar, personal reminders, `fire_due_reminders` / `dispatch_pending_email_notifications` idempotency, Mailpit SMTP receipt, `/v1/me/notifications` receipt | Passed in `phase8-walkthrough.spec.ts` (`fire2=0`, `disp2=0`, `1` Mailpit email, `notifications >= 1`) | Automated E2E + Container CLI |
| Logout & subsequent login (`Log out` -> `/login` -> re-login returns cleanly to protected route `/calendar` & `/tracker` data intact) | Verified in `phase8-walkthrough.spec.ts` (`RequireAuth` redirect preservation verified) | Automated E2E |
| Responsive layout (`1440px`, `1366px`, `768px`, `390px`), loading/error states, zero overflow & console errors | Passed across 23 routes in [responsive-audit.spec.ts](file:///c:/Users/ankes/OneDrive/Desktop/DeadlineX/frontend/e2e/responsive-audit.spec.ts) (`32.6s`) | Automated E2E |

---

## 7. Initial 10 Curated Opportunities Review (`Phase 10C`)

Inspected all `10` candidates individually against `deadlinex` (`opportunities` + `opportunity_audits`) **and** live upstream URLs/APIs (`SafeFetcher`, `respect_robots=True`). All `10` remain **`pending_verification`** (`0` automatically approved):

| # | Title | Organization | Category | Source | Application URL (Live Check) | Deadline (IST) | Eligibility Requirements (DB vs Upstream Check) | Duplicate Status | Audit Status | Founder Review Action |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Python AI Developer Trainee Internship | Toadster Technologies Pvt Ltd. | internships | Unstop Developer Internships — Public API | HTTP `200` ([Unstop](https://unstop.com/internships/python-ai-developer-trainee-internship-toadster-technologies-pvt-ltd-1853613)) | `2026-12-24 00:00` | **Issue spotted:** DB `{'branches': ['it']}` narrowed from prose; copy specifies *"graduates from 2023 or earlier, 0–2 yrs exp"* (Noida, ₹8k–₹10k) | `unique` | `ready_for_approval` | **Hold or edit before approve:** Targets 2023-or-earlier grads; clear `branches: ['it']` if approved |
| 2 | Vulnerability Management Internship | Alteryx Software India Private Limited | internships | Unstop Software Internships — Public API | HTTP `200` ([Unstop](https://unstop.com/internships/vulnerability-management-internship-alteryx-software-india-private-limited-1852016)) | `2026-12-23 00:00` | **Edit needed:** Text requires *B.Tech/M.Tech in CSE, IT, IS, or ECE, min CGPA 7.0* (Bengaluru, ₹70k–₹85k); DB has `degrees:['btech','mtech'], branches:['cse','ece']` (missing `'it'`, `min_cgpa: 7.0`) | `unique` | `ready_for_approval` | Add `'it'` branch & `min_cgpa: 7.0` in admin editor, confirm still open on Unstop, then **Approve** |
| 3 | Product Design Intern - Growth & Communication | Paytm | internships | Paytm Careers — Lever Postings API | HTTP `200` official title ([Lever](https://jobs.lever.co/paytm/c8082bf7-3201-492a-ac9e-dee0d1af7ed7/apply)) | `Not announced` | `{}` (`not_available` — keep `Eligibility unknown`) | `unique` | `ready_for_approval` | Confirm Lever form still accepting applications (recent Lever snapshot returned `0` items), then **Approve** |
| 4 | Software Engineer Intern (Summer 2027) | Figma | internships | Figma Careers — Greenhouse Job Board API | HTTP `200` official title ([Greenhouse](https://boards.greenhouse.io/figma/jobs/6143238004?gh_jid=6143238004)) | `Not announced` | **Minor check:** DB has `{'branches': ['cse']}` (`international` SF/NY, $55/hr); text welcomes CS & related problem-solvers | `unique` | `ready_for_approval` | Review `branches: ['cse']` vs broader CS/related criteria & confirm SF/NY relocation context, then **Approve** |
| 5 | ASIA Hackathon | DevHarbour | hackathons | Unstop Open Hackathons — Public API | HTTP `200` live `STARTED` ([Unstop](https://unstop.com/hackathons/asia-hackathon-2027-devharbour-1859609)) | `2027-01-03 00:00` | `{'open_to_all': true}` (`verified`) | `unique` | `ready_for_approval` | **Ready for explicit Approve** |
| 6 | SPICE 01 | Pepper Build | hackathons | Unstop Open Hackathons — Public API | HTTP `200` live `STARTED` ([Unstop](https://unstop.com/hackathons/spice-01-spice-01-pepper-build-1856934)) | `2027-01-10 20:00` | `{'open_to_all': true}` (`verified`) | `unique` | `ready_for_approval` | **Ready for explicit Approve** |
| 7 | Big'O'Battle | IIT Jodhpur | hackathons | Unstop Open Hackathons — Public API | HTTP `200` ([Unstop](https://unstop.com/hackathons/bigobattle-prometeo-70-indian-institute-of-technology-iit-jodhpur-1854313)) | `2027-02-25 23:59` | `{'open_to_all': true}` (`partially_verified`, engineering + non-engineering college students) | `unique` | `ready_for_approval` | Confirm round dates on Unstop, then **Ready for explicit Approve** |
| 8 | HACK WITH GDG S4 | Devfolio Community | hackathons | Devfolio Open Hackathons — Public API | HTTP `200` ([Devfolio](https://hack-with-gdg-s4.devfolio.co/)) | `2026-12-31 23:59` | `{}` (`not_available` — keep `Eligibility unknown`) | `unique` | `ready_for_approval` | Verify event tracks/rules in browser on Devfolio, then **Approve** |
| 9 | FFE Tesco Scholarship | Foundation For Excellence (FFE) | scholarships | FFE India Scholarships API | HTTP `200` ([FFE](https://ffe.org/ffe-tesco-scholarship/)) | `Not announced` | **Critical cycle + criteria check:** DB has `['be','btech','diploma']`, but copy says *1st-yr B.E/B.Tech, Diploma lateral Not Eligible, studies beginning 2025 / notified Jan 31, 2026* | `unique` | `ready_for_approval` | **Keep Pending / Mark Expired** unless FFE confirms an active 2026–27 cohort; remove `'diploma'` if active |
| 10 | FFE – Info Edge Scholarship Program | Foundation For Excellence (FFE) | scholarships | FFE India Scholarships API | HTTP `200` ([FFE](https://ffe.org/ffe-info-edge-scholarship-program/)) | `Not announced` | `{'degrees': ['be', 'btech']}` (official copy specifies 1st-year B.E./B.Tech, family income < ₹4 LPA, award ₹50,000/yr) | `unique` | `ready_for_approval` | Confirm active cohort on `ffe.org`, add `current_years: [1]` & award details, then **Approve** |

---

## 8. Google OAuth Verification (`Phase 10D`)

- **Status:** **`BLOCKED BY MISSING LIVE FIREBASE CREDENTIALS`** (emulator wiring verified; real `accounts.google.com` provider flow **unverified locally**).
- **Observed Architecture & Config:**
  - Frontend ([firebase.ts](file:///c:/Users/ankes/OneDrive/Desktop/DeadlineX/frontend/src/lib/firebase.ts#L120-L126)) configures `GoogleAuthProvider` (`prompt: "select_account"`) with `signInWithPopup`.
  - Root `.env` configures `VITE_FIREBASE_USE_EMULATOR=true`, `VITE_FIREBASE_API_KEY=<demo>`, `VITE_FIREBASE_AUTH_DOMAIN=deadlinex-local.firebaseapp.com`, `VITE_FIREBASE_PROJECT_ID=deadlinex-local`.
  - Backend container (`deadlinex-backend`) runs `app_env=local`, `firebase_auth_emulator_host=firebase-emulator:9099`, `firebase_service_account_base64` unset (`False`), and enforces `check_revoked=True` ([security.py](file:///c:/Users/ankes/OneDrive/Desktop/DeadlineX/backend/app/core/security.py#L193-L212)).
  - In live Chromium (`phase8` observation), clicking `Continue with Google` launches the emulator IDP widget popup (`http://localhost:9099/emulator/auth/handler?...providerId=google.com`) with no real Google accounts.
- **Required Live Setup Checklist (Before Production / Staging Google Sign-In):**
  1. Provision a real Firebase project and enable **Google** under **Authentication → Sign-in method**.
  2. Add staging/production frontend domain(s) (and `localhost` if testing pre-prod) under **Authentication → Settings → Authorized domains** and verify Google Cloud OAuth authorized redirect URI (`https://<project-auth-domain>/__/auth/handler`).
  3. Set real `VITE_FIREBASE_API_KEY`, `VITE_FIREBASE_AUTH_DOMAIN`, `VITE_FIREBASE_PROJECT_ID`, `VITE_FIREBASE_USE_EMULATOR=false` in frontend build env, and real `FIREBASE_PROJECT_ID` + `FIREBASE_SERVICE_ACCOUNT_BASE64` (empty `FIREBASE_AUTH_EMULATOR_HOST`) in backend env.
  4. Manually click **Continue with Google**, complete real Google account consent, verify `POST /v1/auth/sync` returns `200`, verify session refresh persistence, revoke token / sign out, and confirm `401` on revoked token.

---

## 9. Security & Data Integrity Review (`Phase 10E`)

- **All `71` OpenAPI Routes Audited (`test_router_security.py`):** `find_unprotected_routes(app) == []` (`0` unmarked endpoints across the entire FastAPI app).
- **Live HTTP Unauthenticated Probes (`http://127.0.0.1:8000`):** `/v1/me`, `/v1/me/profile`, `/v1/me/saved`, `/v1/me/applications`, `/v1/admin/opportunities`, `/v1/admin/audit/opportunities`, `/v1/admin/audit-logs` all return `401`.
- **Live CORS & Security Headers:** `Origin: http://localhost:5173` allowed (`Access-Control-Allow-Origin: http://localhost:5173`); `Origin: https://evil.example` blocked (`None`); responses include `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`.
- **Public Feed Isolation:** `GET /v1/opportunities` returns `0` items when `0` approved (`158` pending & `3` expired remain hidden).
- **Role Isolation, IDOR & Rate Limits:** Verified in `test_production_hardening.py` + `test_opportunity_audit.py` + `phase8-walkthrough.spec.ts` (role escalation rejected, peer tracker read/update rejected `403`/`404`, `429` rate limiting active, SSRF host blocking active, PII-free redacted audit logs).

---

## 10. Full Test Results (`Phase 10` After Final Edit)

### Backend (`deadlinex_pytest` + Redis DB `1`, dropped cleanly afterward)
- `ruff format --check .` → `167 files already formatted`
- `ruff check --no-cache .` → `All checks passed!`
- `mypy app` → `Success: no issues found in 128 source files`
- `alembic upgrade head` & `alembic check` → `No new upgrade operations detected.`
- `pytest` → **`156 passed, 0 failed, 0 skipped` (`62.96s`)**

### Frontend & Playwright E2E (`deadlinex_e2e` + Emulator + Mailpit, dropped cleanly afterward)
- `npm run lint` → **`0` errors** (`5` pre-existing `react-refresh/only-export-components` warnings)
- `npm run typecheck` (`tsc -b --noEmit`) → **Passed (`0` errors)**
- `npx vitest run --maxWorkers=2 --testTimeout=15000` → **14 test files passed, 56 tests passed (`33.52s`)**
- `npm run build` (`vite build`) → **Succeeded (`built in 11.70s`)**
- `npm run test:e2e` (Chromium, **`4 passed (2.7m)`**):
  - `e2e/admin-audit.spec.ts` (`6.3s`)
  - `e2e/phase8-walkthrough.spec.ts` (`24.4s`)
  - `e2e/responsive-audit.spec.ts` (`32.6s`)
  - `e2e/student-journey.spec.ts` (`7.4s`)

---

## 11. Database Integrity, Known Issues & Rollback Procedure

- **Post-Testing `deadlinex` Integrity:** Only `deadlinex` and `postgres` exist in PostgreSQL. Counts: `opportunities_total = 161` (`pending_verification = 158`, `expired = 3`, `approved = 0`), `opportunity_audits = 161`, `unaudited_active = 0`, `opportunity_sources = 15`, `opportunity_source_runs = 81`, `opportunity_verifications = 211`, `users_total = 1` (`users_student = 1`), `applications = 0`, `saved_opportunities = 0`, `reminders = 0`, `notifications = 0`, `opportunity_reports = 0`, `audit_logs = 79`, `demo_or_e2e_rows = 0`.
- **Known Issues:**
  1. Prose extractor narrowing (`Toadster`, `Figma`) and older FFE cycle descriptions (`FFE Tesco` 2025 dates & `'diploma'` substring) require admin audit review before approval.
  2. Real Google OAuth consent cannot be exercised against the local emulator.
  3. Production hosting credentials (`Neon` PITR verification, `RESEND_API_KEY`, `CORS_ORIGINS`, live Firebase) remain unconfigured locally by design.
- **Rollback & Incident Response:**
  - **Local rollback/stop:** `.\scripts\dev-stop.ps1` stops containers cleanly without losing DB state; unapproved opportunities stay hidden automatically (`verification_status != 'verified'`); bad approvals can be reverted immediately via **Expire** / **Reject** in `/admin/audit`.
  - **Database/Redis incident procedures:** Follow [BACKUP_RESTORE.md](./operations/BACKUP_RESTORE.md) (isolated Neon branch restore via `T_restore` PITR, never in-place first) and [INCIDENT_RESPONSE.md](./operations/INCIDENT_RESPONSE.md) (`/readyz` checks, `recover_stale_state`, single Beat enforcement).

---

## 12. Controlled 20–30 Student Beta Launch Checklist (Human Approval Gated)

### Founder Manual Prerequisites
- [ ] Run `.\scripts\dev-start.ps1` to launch Docker + Vite (`http://localhost:5173`).
- [ ] Sign up founder account, verify email (`http://localhost:4000/auth`), complete onboarding, and promote via `docker compose exec -T backend python -m app.cli promote-admin <founder-email>`.
- [ ] Review all 10 curated candidates on `/admin/audit` (approve `d6b0afb0`, `3c06cb25`, `cb1326f7`, `1049521b`, `7de53f49`; apply edits then approve `e164a619`, `c1ef6e81`, `8548d717`; hold/verify cycle on `70c3628c` and `ee6cde5b`).
- [ ] Triage remaining `14` `expired_or_closed`, `2` `duplicate_candidate`, and `1` `reject_recommended` (`Sample Listing`) rows.
- [ ] Configure real Firebase project & complete manual Google OAuth consent check before any hosted beta beyond localhost.

### Beta Student Onboarding & Feedback Process
- [ ] Share controlled invite link with first 20–30 college students (`email + password` verified, or verified Google OAuth in hosted beta).
- [ ] Ask students to complete the **6 required academic onboarding fields**, save `>= 2` opportunities, track `>= 1` application, enable reminder preferences on `/reminders`, and test **Report issue** on any outdated listing.
- [ ] Review `/admin/reports`, `/admin/analytics`, and `/admin/audit-logs` daily during Week 1 of beta.
