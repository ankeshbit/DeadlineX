# DeadlineX — Phase 7: Local Beta Readiness & Product Validation Report

**Repository:** `ankeshbit/DeadlineX` (`main`)  
**Objective:** Validate the complete DeadlineX application locally across infrastructure, data integrity, security, matching, reminders/notifications, admin moderation/publication, performance, and responsive UI so the founder can safely evaluate and invite initial local/controlled beta users.

---

## 1. Local Beta Readiness Verdict

**Verdict:** **READY FOR FOUNDER & CONTROLLED LOCAL BETA TESTING** (with zero automatic publication of the 154 real opportunities; admin curation remains required before students see verified listings).

All 7 local Docker services (`postgres`, `redis`, `firebase-emulator`, `mailpit`, `backend`, `worker`, `beat`), `/healthz`, `/readyz`, Alembic migrations (`0001_initial` through `0009_p5_opportunity_audits`), backend static/integration checks (`153` pytest tests), frontend static/unit/build checks (`55` Vitest tests across `14` files), and Playwright Chromium E2E tests (`3` specs including a full `1440px` / `1366px` / `768px` / `390px` responsive & console audit across `23` routes) passed after the final Phase 7 edits on isolated test databases (`deadlinex_pytest`, `deadlinex_e2e`) without contaminating the local development database (`deadlinex`).

---

## 2. Infrastructure & Service Health Verification

Verified on Windows 11 + Docker Compose (`docker compose config --quiet` exited `0`):

| Component | Endpoint / Check | Result |
|---|---|---|
| PostgreSQL 16 (`deadlinex-postgres`) | `5432` healthy container + `alembic check` | Healthy; `No new upgrade operations detected.` |
| Redis 7 (`deadlinex-redis`) | `6379` healthy container | Healthy |
| FastAPI API (`deadlinex-backend`) | `http://127.0.0.1:8000/healthz` & `/readyz` & `/docs` | HTTP `200` (`ok` / `postgres: ok`, `redis: ok`) |
| Celery Worker (`deadlinex-worker`) | `celery -A app.workers.celery_app:celery_app inspect ping` | `celery@dd258cdf2af3: OK pong (1 node online)` |
| Celery Beat (`deadlinex-beat`) | Container logs + healthy status | Periodic tasks firing (`fire-due-reminders`, `dispatch-pending-emails`, `expire-due-opportunities`, `recover-stale-worker-state`, `poll-due-sources`) |
| Firebase Auth Emulator (`deadlinex-firebase-emulator`) | `:9099` Auth & `:4000` UI | Healthy; password signup, email verification OOB, password reset OOB verified |
| Mailpit (`deadlinex-mailpit`) | `:1025` SMTP & `:8025` Web UI | Healthy; E2E SMTP email dispatch verified cleanly |

**Environment safeguard verified:** Root host `.env` contains a non-local `DATABASE_URL`; Docker Compose containers (`backend`, `worker`, `beat`) isolate to `postgres:5432/deadlinex`, and `scripts/dev-start.ps1` / `scripts/dev-status.ps1` emit explicit warnings whenever `.env` points off-machine. All automated tests during Phase 7 explicitly targeted ephemeral isolated databases (`deadlinex_pytest` and `deadlinex_e2e`) and Redis DB `1` so `deadlinex` remained protected.

---

## 3. Local `deadlinex` Database Reconciliation & Audit Recomputation

### A. Investigation of Verification History Shift (`197 -> 198`)
- Root cause confirmed in `opportunity_verifications` + `opportunity_source_runs`: a legitimate scheduled Celery Beat ingestion run (`5a703b36-b419-4f4c-bc79-fc9163970910`) for **`Devfolio Open Hackathons — Public API`** at `2026-12-13 13:58:35–13:58:38 UTC` detected an upstream description update on **`Hack Nexus 2027`** (`269bc519-cd99-4d7f-9882-04f412304ff`), recording verification event `4805c7e4-6c25-46a6-af14-3b4cf00c64d1` (`action='edited'`, `pending_verification -> pending_verification`, `reason="Automatically updated from source 'Devfolio Open Hackathons — Public API'"`).
- No unintended duplicates or moderation state changes occurred.

### B. Safe Offline Audit Recomputation (`run_opportunity_audit(check_live_urls=False)`)
- Confirmed before running that offline recomputation preserves `dismissed_corrections`, reuses cached URL check evidence (`urls_checked: 0`), and never edits, approves, rejects, or deletes `opportunities`.
- Recomputed across all `154` opportunities cleanly (`total_audited: 154`):

| Metric | Count |
|---|---:|
| Total Opportunities | `154` (`pending_verification: 154`) |
| Persisted Audit Records (`opportunity_audits`) | `154` |
| `audit_status = ready_for_approval` | `76` |
| `audit_status = needs_corrections` | `38` |
| `audit_status = needs_review` | `27` |
| `audit_status = hold` | `5` |
| `audit_status = expired_or_closed` | `5` |
| `audit_status = duplicate_candidate` | `2` |
| `audit_status = reject_recommended` | `1` |
| `recommended_action = approve` | `76` |
| `recommended_action = edit_and_approve` | `36` |
| `recommended_action = keep_pending` | `34` |
| `recommended_action = mark_expired` | `5` |
| `recommended_action = mark_duplicate` | `2` |
| `recommended_action = reject` | `1` |

**Spot-checked Phase 6 flagged IDs post-recomputation:**
- `bf5ae60c`: `audit_status=needs_corrections`, `recommended_action=keep_pending`, `risk_level=medium`, `disclosed_registration_fee`, `quality_score=74`.
- `b026b9c6` (*Sherlock'D*): `audit_status=needs_corrections`, `recommended_action=keep_pending`, `risk_level=medium`, `disclosed_registration_fee`, `quality_score=82`.
- `14ed5913` (*Marketing Internship*): `audit_status=needs_review`, `recommended_action=keep_pending`, `category_assessment=non_technical`, `risk_level=low`, `quality_score=76`.
- `c29d6838` (*Social Media Internship*): `audit_status=needs_review`, `recommended_action=keep_pending`, `category_assessment=non_technical`, `risk_level=low`, `quality_score=78`.

**Final `deadlinex` post-validation counts:** `opportunities=154` (all `pending_verification`), `opportunity_audits=154`, `opportunity_sources=15`, `opportunity_source_runs=66`, `opportunity_verifications=198`, `users=1`, `applications=0`, `saved_opportunities=0`, `reminders=0`, `notifications=0`, `opportunity_reports=0`, `audit_logs=79`, `demo_or_e2e_rows=0`.

---

## 4. Product, Security & Responsive Defect Audit and Fixes

| Item / Finding | Status Classification | Details |
|---|---|---|
| Mobile accessible name missing on header Logout button (`frontend/src/components/common/AppShell.tsx`) | **Fixed and tested** | `<span className="hidden sm:inline">Log out</span>` left `<Button>` without an accessible label below `640px`. Added `aria-label="Log out"`. Verified via Playwright E2E at `390px`. |
| Mobile horizontal overflow on `/calendar` (`frontend/src/pages/CalendarPage.tsx`) | **Fixed and tested** | Unwrapped month navigation row + missing `min-w-0` caused `scrollWidth=411 > innerWidth=390`. Added `flex-wrap`, `min-w-[116px] sm:min-w-[140px]`, and `min-w-0` on calendar card. |
| Laptop (`1366px`) horizontal overflow on `/admin/reports` (`frontend/src/pages/AdminReportsPage.tsx`) | **Fixed and tested** | Two side-by-side `<input type="date">` controls in a `lg:grid-cols-6` column overflowed `1366px` (`scrollWidth=1374`). Adjusted filter grid to `lg:grid-cols-4` with `min-w-0` date inputs. |
| Mobile horizontal overflow on `/admin/audit-logs` (`frontend/src/pages/AdminAuditLogsPage.tsx`) | **Fixed and tested** | Long UUIDs (`Entity ID` / `Audit ID`) and unwrapped sort/reset row caused `scrollWidth=402 > innerWidth=390`. Added `break-all`, `min-w-0`, and `flex-wrap sm:flex-nowrap`. |
| Test-order dependency in `backend/tests/test_production_hardening.py` | **Fixed and tested** | `test_rate_limits_429_headers_account_deletion_and_admin_isolation` failed on an unseeded DB if executed before catalog-seeding tests. Added conditional `seed_catalog(db)` fallback and verified isolated run passes. |
| Misleading local setup instructions (`docs/LOCAL_TESTING_GUIDE.md`, `README.md`) | **Fixed and tested** | Corrected `-WithDemoSeed` vs `-SkipSeed` documentation and updated test instructions to isolate `pytest` against `deadlinex_pytest` instead of `deadlinex`. |
| Added 4-viewport Playwright UI & console error suite (`frontend/e2e/responsive-audit.spec.ts`) | **Fixed and tested** | Audits 23 public, student, and admin routes across `1440px`, `1366px`, `768px`, and `390px` with zero horizontal overflow, console errors, page errors, or `>= 500` responses. |
| Public/student auth, security hardening, RBAC, Mailpit email & Celery idempotency | **Fixed and tested** (validated end-to-end) | Router security scan (`find_unprotected_routes`), revoked/expired/invalid tokens (`401`), student-vs-admin RBAC (`403`), PII-free audit redaction, unpublished/pending `404` isolation, DEC-004 timezone/date-only reminders, and Mailpit SMTP delivery verified across `153` backend tests + `3` Playwright E2E specs. |
| Interactive Google OAuth popup flow in real browser (`LoginPage` / `SignUpPage` + Emulator UI) | **Requires my manual testing** | Verified frontend Google sign-in button, error mapping, and `vitest` mock flow; live Firebase Emulator interactive popup flow should be sanity-checked manually in browser by the founder. |
| `MINIMUM_AGE` / `VITE_MINIMUM_AGE` age confirmation policy | **Known limitation** | Intentionally left unset (`None`) until founder/legal decision confirms `17+` vs `18+` under DPDP Act 2023. |
| Production frontend JS chunk (`index-*.js`, `931.28 kB` raw / `242.15 kB` gzip) triggers Vite >500 kB chunk warning | **Known limitation** | Route-level dynamic code splitting was not added in Phase 7 to keep changes minimal; acceptable for local beta and straightforward to split before public launch. |
| Windows multi-worker Vitest CPU contention when running unbounded threads alongside Docker/pytest | **Known limitation** | Observed timeouts in `1000ms` `findByText`/`waitFor` assertions when running full Vitest parallel workers under heavy CPU load; passes cleanly (`14/14` files, `55/55` tests) with `--maxWorkers=2 --testTimeout=15000`. |

---

## 5. Bounded Local Performance & Database Index Review

Measured against local Docker backend (`http://127.0.0.1:8000` for public/unauthenticated checks and isolated `http://127.0.0.1:8001` for authenticated student/admin checks; never production):

| Endpoint | Iterations | Status | p50 | p95 / Max |
|---|---:|---:|---:|---:|
| `GET /healthz` | 15 | `200` | `13.81 ms` | `p95 33.14 ms` (`max 34.22 ms`) |
| `GET /readyz` | 15 | `200` | `29.26 ms` | `p95 54.97 ms` (`max 120.40 ms`) |
| `GET /v1/categories` | 15 | `200` | `22.81 ms` | `p95 42.24 ms` (`warmup max 1179.24 ms`) |
| `GET /v1/filters/meta` | 15 | `200` | `30.97 ms` | `p95 49.37 ms` (`max 146.07 ms`) |
| `GET /v1/opportunities?limit=20` | 15 | `200` | `25.15 ms` | `p95 42.16 ms` (`max 161.52 ms`) |
| `GET /v1/opportunities?q=intern&category=internships` | 15 | `200` | `26.20 ms` | `p95 47.72 ms` (`max 50.58 ms`) |
| `GET /v1/opportunities/{pending_id}` | 15 | `404` | `32.38 ms` | `p95 42.67 ms` (`max 64.66 ms`) |
| `GET /v1/me/matches?limit=20` | 8 | `200` | `32.4 ms` | `max 63.4 ms` |
| `GET /v1/admin/opportunities?limit=20` | 8 | `200` | `31.2 ms` | `max 36.9 ms` |
| `GET /v1/admin/audit/opportunities?limit=20` | 8 | `200` | `50.9 ms` | `max 62.8 ms` |
| `GET /v1/admin/analytics/overview` | 8 | `200` | `52.1 ms` | `max 61.0 ms` |
| `GET /v1/admin/audit-logs?limit=20` | 8 | `200` | `31.0 ms` | `max 37.9 ms` |

Read-only `EXPLAIN (ANALYZE, BUFFERS)` checks on `deadlinex` confirmed indexed access on `opportunities` (`ix_opportunities_queue_status_confidence`, execution `1.680 ms`) and `opportunity_audits` join (`1.373 ms`), alongside existing GIN FTS (`search_vector`), GIN trigram (`title`, `organization_normalized`), partial verified-feed indexes, and batch `selectinload` hydration (no N+1 query loops observed).

---

## 6. Verification Summary (All Runs Executed After Final Edits)

- **Backend formatting & lint:** `ruff format --check .` (`167 files already formatted`), `ruff check --no-cache .` (`All checks passed!`)
- **Backend typecheck:** `mypy app` (`Success: no issues found in 128 source files`)
- **Database migrations (isolated `deadlinex_pytest`):** `alembic upgrade head` (`0001` → `0009`) + `alembic check` (`No new upgrade operations detected.`)
- **Backend integration & unit suite (isolated `deadlinex_pytest` + Redis DB `1`):** `153 passed` (`pytest -q`, 0 failed, 0 skipped)
- **Frontend lint & typecheck:** `npm run lint` (`0 errors`, `5` pre-existing `react-refresh/only-export-components` warnings) + `npm run typecheck` (`tsc -b --noEmit` exit `0`)
- **Frontend unit tests:** `npx vitest run --maxWorkers=2 --testTimeout=15000` (`14/14` files, `55/55` tests passed)
- **Frontend production build:** `npm run build` (`vite build` exit `0`)
- **Playwright Chromium E2E suite (isolated `deadlinex_e2e`):** `npm run test:e2e` (`3/3` specs passed: `admin-audit.spec.ts`, `responsive-audit.spec.ts`, `student-journey.spec.ts`)

---

## 7. Exact Founder Walkthrough for Local Beta Testing

1. **Start everything cleanly (Docker services + migrations + source catalog + Vite frontend):**
   ```powershell
   .\scripts\dev-start.ps1
   ```
   *(Do **not** pass `-WithDemoSeed` when evaluating real curated opportunities so `[DEMO]` rows stay out of `deadlinex`.)*
2. **Verify service URLs:**
   - App: `http://localhost:5173`
   - API & Docs: `http://localhost:8000/docs` and `http://localhost:8000/readyz`
   - Firebase Auth Emulator UI: `http://localhost:4000/auth`
   - Mailpit Inbox UI: `http://localhost:8025`
3. **Create & promote an Admin account (`founder-admin@example.edu.in`):**
   - Sign up on `http://localhost:5173/signup`, verify email in `http://localhost:4000/auth`, complete onboarding, then run:
     ```powershell
     docker compose exec -T backend python -m app.cli promote-admin founder-admin@example.edu.in
     ```
   - Refresh the browser, open **Admin → Quality Audit (`/admin/audit`)**, filter by **`Ready for Approval`** (`76` candidates), review links/eligibility, and manually approve an initial curated batch so students see real verified listings.
4. **Test the full Student workflow (`founder-student@example.edu.in`):**
   - Sign up in a separate browser/incognito session, verify email via Emulator UI (`http://localhost:4000/auth`), complete onboarding (6 academic fields + skills + preferences), explore `/app`, `/opportunities`, `/saved`, `/tracker`, `/calendar`, `/reminders`, `/settings` (`Download My Data`), and verify deadline emails in Mailpit (`http://localhost:8025`).
5. **Stop cleanly when done (preserves local Postgres & Redis data):**
   ```powershell
   .\scripts\dev-stop.ps1
   ```
