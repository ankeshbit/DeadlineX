# DeadlineX — Phased Implementation Plan

**Workflow:** Incremental, test-first per task. No phase begins until the previous phase's acceptance criteria pass. Features marked P1/P2 in `docs/DECISIONS.md` are excluded unless explicitly approved.

---

## Phase 1 — Foundation and Core Product

**Goal:** A student can register, authenticate, complete onboarding, discover verified opportunities, inspect transparent eligibility matches, save opportunities, and track applications. An administrator can create, edit, and publish verified opportunities.

### Phase 1 Task Breakdown & Dependencies

| Task ID | Task | Depends On | Key Outputs & Tests |
|---|---|---|---|
| **P1-01** | **Monorepo & Dev Environment Setup** | — | Repo skeleton (`frontend/`, `backend/`, `docs/`, `.github/workflows/`), `docker-compose.yml` (Postgres 16, Redis 7, Firebase Auth Emulator, Mailpit), `.env.example`, `.gitignore`, `pyproject.toml` (ruff, mypy, pytest), `package.json` (strict TS, ESLint, Vitest). `GET /healthz` and `GET /readyz`. CI lint+test workflow. |
| **P1-02** | **Core Backend Infrastructure & Schema Baseline** | P1-01 | `app/core/{config,db,errors,logging,pagination,time}.py`, Neon-compatible sync SQLAlchemy 2.0 (`prepare_threshold=None`), Alembic baseline migration covering all §12 tables + `events` + `profile_version` + `next_retry_at` + corrected `canonical_url` unique partial index. Seed script for `categories` (Internships, Hackathons, Scholarships) and curated `skills`. Unit tests for time/pagination/errors. |
| **P1-03** | **Firebase Auth Integration & User Sync** | P1-02 | `app/core/security.py` (`get_current_user`, `get_optional_current_user`, `require_verified`, `require_admin`, `allow_public`), `auth` module (`POST /v1/auth/sync` idempotent upsert + `user_profiles` init), `users` module (`GET /v1/me`), CLI command to promote initial admin. Router-scan security test + integration tests (invalid/expired/revoked tokens, role check, concurrent `/auth/sync`). |
| **P1-04** | **Student Profile, Skills & Onboarding API** *(Completed)* | P1-03 | `profiles` & `catalog` modules: `GET/PATCH /v1/me/profile`, `GET /v1/me/onboarding`, `PUT /v1/me/skills`, `DELETE /v1/me/skills/{skill_id}`, `GET /v1/skills?q=`, `GET/PATCH /v1/me/settings`, `GET /v1/categories`, `GET /v1/filters/meta`. Validation, DEC-010 category checks, and ownership tests. |
| **P1-05** | **Frontend Foundation, Auth & Onboarding UI** *(Completed)* | P1-03, P1-04 | Vite + Tailwind + shadcn/ui theme tokens (light/dark CSS variables), React Router + guards (`RequireAuth`, `RequireOnboarded`, `RequireAdmin`), `apiClient` with token refresh, Firebase Client SDK (emulator-aware), Sign Up / Login / Forgot Password pages, email verification banner, 4-step Onboarding Wizard, Profile & Settings pages. Vitest component/form tests. |
| **P1-06** | **Opportunities Domain & Minimal Admin Publishing** *(Completed)* | P1-04 | `opportunities` & minimal `admin` modules: lifecycle state machine, `POST /v1/admin/opportunities`, `GET/PATCH /v1/admin/opportunities/{id}` (optimistic `version` lock), `POST .../approve`, `POST .../reject`, `GET /v1/opportunities` (FTS + `pg_trgm` + filters + signed keyset cursor), `GET /v1/opportunities/{id}`. Minimal Admin Create/Queue UI & student opportunities list/detail views. Auth, state-machine, FTS, and pagination integration tests. |
| **P1-07** | **Rule-Based Eligibility Matching Engine** *(Completed)* | P1-04, P1-06 | `matching` module (`rules.py`, pure `engine.py`, `schemas.py`, `repository.py`, `service.py`, `router.py`), reversible migration `0002_p1_07_matching` (`score_breakdown`, `missing_info`, `algorithm_version`, `opportunity_version`, user score & opportunity indexes), `40/25/15/10/10` scoring weights, synchronous bounded batch refresh on `PATCH /v1/me/profile`, `PUT/DELETE /v1/me/skills`, admin approve/edit/reject, and rate-limited `POST /v1/me/matches/refresh`, `GET /v1/me/matches`, `GET /v1/opportunities/{id}/match`, `GET /v1/me/matches/{id}`, `GET /v1/opportunities` (`sort=relevance`, `eligibility[]`, `min_score`), and React UI cards/detail breakdown/filters. Unit, integration, concurrency, and Vitest suites. |
| **P1-08** | **Saved Opportunities & Application Tracker (BE + FE)** *(Completed)* | P1-05, P1-06, P1-07 | Reversible migration `0003_p1_08_tracker` (`actor_user_id` + tracker indexes), `saved` module (`POST/DELETE/GET /v1/me/saved-opportunities` + `/v1/me/saved` aliases), `applications` module (`POST/GET/PATCH/DELETE /v1/me/applications`, `GET /v1/me/tracker-summary`, 9 statuses, row-locked transitions, `application_status_history`, `409` duplicate prevention), opportunity `is_saved` & `my_application_id`/`my_application_status` integration, and React UI (`SavedOpportunitiesPage`, `TrackerPage`, `ApplicationDetailPage`, `OpportunityDetailPage` save/track controls, `AppHomePage` summary widgets). Cross-user `404`, concurrency, and Vitest tests. |

### Phase 1 Acceptance Gate
- All AC-1 through AC-9 core criteria verified in automated tests.
- Student can register/login (Firebase Emulator), onboard, browse/filter/search verified opportunities, see explainable eligibility badges, save items, and track applications across all 9 statuses.
- Admin can create, edit, approve, and reject opportunities; unapproved/expired items never appear in public feeds; cross-user access returns `404`.

---

## Phase 2 — Opportunity Automation

**Goal:** Automated discovery from 3–6 permitted sources producing structured, deduplicated, confidence-scored candidates routed strictly to the admin verification queue (zero auto-publishing).

### Phase 2 Task Breakdown & Dependencies

| Task ID | Task | Depends On | Key Outputs & Tests |
|---|---|---|---|
| **P2-01** | **SSRF-Safe Fetcher & Source Management** | P1-06 | `app/ingestion/fetcher.py` (`FetchContext`, DNS pre-resolution IP blocklist, redirect re-validation max 3 hops, `robots.txt` 24 h cache, per-source rate limit, `ETag`/`If-Modified-Since`), `opportunity_sources` CRUD (`GET/POST/PATCH /v1/admin/sources`, `terms_reviewed_at` enforcement, auto-disable after 5 failures or 401/403). SSRF & compliance unit tests. |
| **P2-02** | **Connectors (`rss_generic`, `json_api_generic`, `html_selector`)** | P2-01 | `SourceConnector` protocol + registry, `rss_generic.py` (`feedparser`), `json_api_generic.py`, `html_selector.py` (1–2 permitted HTML sources), `POST /v1/admin/sources/{id}/test` dry-run endpoint. Fixture-based connector tests with malformed/valid samples. |
| **P2-03** | **Deterministic Extraction, Normalization & Confidence** | P2-02 | `extract/html.py` (BeautifulSoup `lxml`, 500 KB cap, NFKC normalize), `dates.py` (`dateparser` IST day-first + ambiguity → NULL + candidate list), `eligibility.py` (YAML phrase dictionaries), `fields.py` (RapidFuzz skills ≥ 90, scam heuristics), `confidence.py`, URL validator. Golden-file extraction tests. |
| **P2-04** | **Deduplication, Ingestion Pipeline & Celery Wiring** | P2-03 | `dedupe.py` (canonical URL, `content_hash`, RapidFuzz fuzzy `duplicate_of_id` suggestion), `pipeline.py` (idempotent `opportunity_raw_items` + `extraction_jobs`), Celery `ingest` tasks (`schedule_due_sources`, `fetch_source`, `extract_item`, `validate_urls`, `detect_duplicates`, `score_and_route`). Concurrent & idempotency tests. |
| **P2-05** | **Admin Verification Queue & Source Health UI** | P2-04 | `GET /v1/admin/opportunities` (confidence-sorted), `GET /v1/admin/opportunities/{id}/review` (raw snapshot + field confidence + duplicate suggestions + diff history), `GET /v1/admin/sources/{id}/runs`, `POST /v1/admin/sources/{id}/run`, `GET /v1/admin/extraction-failures`. Split-view Admin Review UI + Source Management UI. |

### Phase 2 Acceptance Gate
- AC-15, AC-16, AC-17 verified.
- 3–6 configured sources run on schedule respecting `robots.txt` and rate limits; malformed payloads and SSRF URLs are safely rejected; duplicates are linked/flagged; every extracted listing enters `pending_verification` and never auto-publishes.

---

## Phase 3 — Deadlines and Notifications

**Goal:** Reliable, deduplicated deadline reminders (in-app and email), deadline calendar, admin deadline-change notifications, automatic expiration, and user notification preferences.

### Phase 3 Task Breakdown & Dependencies

| Task ID | Task | Depends On | Key Outputs & Tests |
|---|---|---|---|
| **P3-01** | **Celery Beat, Queues & Email Provider Abstraction** | P2-04 | Multi-queue Celery config (`notify`, `default`, `ingest`), Beat schedule, `EmailProvider` base + `mailpit`/`smtp` + `resend` + `console` providers, `heartbeat` task. Real-worker Redis smoke test. |
| **P3-02** | **Reminder Scheduling, Calendar & Dashboard Aggregates** | P1-08, P3-01 | `reminders` service (7d/3d/1d/0d defaults + custom reminders, timezone-aware `fire_at`, past-time skip, `dedupe_key`), hooks in `saved` and `applications` (cancel on terminal status), `GET/POST/DELETE /v1/me/reminders`, `GET /v1/me/calendar`, `GET /v1/me/dashboard`, `schedule_reminders_backfill`. Timezone/DST/leap-day tests. |
| **P3-03** | **Dispatcher, In-App Notifications & Email Retries** | P3-02 | `dispatch_due_reminders` (`FOR UPDATE SKIP LOCKED`, post-commit enqueue), atomic `send_email` claim + exponential backoff (`1m, 5m, 30m, 3h`), `send_pending_notifications`, `retry_failed_notifications`, `notifications` API (`GET`, `unread-count`, `read`, `read-all`), `notification_preferences` wiring. Forced double-run concurrency test + fake-provider failure/quota tests. |
| **P3-04** | **Deadline-Change Rescheduling & Expiry Processing** | P3-03 | Admin deadline-edit handler (cancels old `deadline_snapshot` reminders, creates new ones, enqueues `deadline_changed` notification once for non-applied savers/trackers), `detect_expired_opportunities` hourly job (expires verified items + updates non-acted applications + cancels reminders). Integration tests for AC-13. |
| **P3-05** | **Calendar, Notifications & Preferences Frontend** | P3-02, P3-03 | Calendar page (month grid + agenda view, mobile agenda default, custom reminder modal), Notifications center + topbar unread badge, Account Settings notification matrix & reminder defaults UI. Vitest + E2E tests. |

### Phase 3 Acceptance Gate
- AC-10 through AC-14 verified.
- Concurrent dispatcher runs produce zero duplicate notifications/emails; failed emails retry with backoff; permanent errors halt retries; admin deadline edits reschedule reminders and notify affected users once; timezone conversions and date-only rules pass across IST and non-IST timezones.

---

## Phase 4 — Launch Readiness

**Goal:** Complete admin moderation, auditability, account deletion, security hardening, accessibility, performance, full automated testing, deployment config, and operational runbooks.

### Phase 4 Task Breakdown & Dependencies

| Task ID | Task | Depends On | Key Outputs & Tests |
|---|---|---|---|
| **P4-01** | **Reporting, Moderation & Duplicate Merge** | P1-08, P2-05 | `POST /v1/opportunities/{id}/report` (`require_verified`, rate-limited 10/day, immediate hide on `scam`, threshold >= 2 for non-scam), `GET /v1/admin/reports`, `POST /v1/admin/reports/{id}/resolve`, `POST /v1/admin/opportunities/{id}/archive`, `POST /v1/admin/opportunities/{id}/merge` (transactional migration of saves/apps/reminders with status conflict resolution), Admin Categories CRUD. |
| **P4-02** | **Audit Logs, Basic Analytics & Eligibility Feedback** | P4-01 | `audit_logs` middleware/service on all admin mutations + role changes + deletions, `GET /v1/admin/audit-logs`, `GET /v1/admin/overview`, `GET /v1/admin/analytics`, `"Was this wrong?"` feedback button (`events` table). Audit immutability & coverage tests. |
| **P4-03** | **Account Deletion & Data Export** | P3-03, P4-02 | `GET /v1/me/export` (JSON export of profile, skills, saved, applications, reminders), `DELETE /v1/me` (`check_revoked=True`, `"DELETE"` confirm, revoke Firebase tokens → PII-free audit log → cascade delete → delete Firebase user). E2E deletion + login-blocked test. |
| **P4-04** | **Security Hardening, Responsive Polish & Accessibility** | P4-03 | Security headers (`CSP`, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`), CORS allowlist, Redis rate limits verified on all sensitive routes, `bandit`/`pip-audit`/`npm audit`, 360 px mobile polish, WCAG 2.1 AA keyboard navigation + `axe` Playwright checks, Privacy Policy & Terms static pages + age confirmation checkbox at sign-up. |
| **P4-05** | **Full Test Suite, Performance, Deployment & Docs** | P4-04 | Complete Playwright E2E suite (6 §18.3 journeys), Locust/k6 feed+search load test (p95 < 500 ms at 1,000+ opportunities), production `Dockerfile` / Render / Cloudflare Pages / Neon / Redis deployment configs, `cleanup_old_data` job, `docs/RUNBOOK.md` (dead-man's switch, backup/restore drill, admin curation guide), seed ≥ 100 verified opportunities. |

### Phase 4 Acceptance Gate
- All AC-1 through AC-25 satisfied.
- CI green across lint, typecheck, unit, integration, security scans, and Playwright + axe E2E.
- ≥ 100 verified opportunities seeded/curated; manual 30-item accuracy audit ≥ 98%; deployment runbook and backup/restore verified.

## Progress Notes
- **P1-09 (Automated Opportunity Ingestion — Implemented on `main`):** Built modular RSS/JSON API/HTML ingestion pipeline, SSRF-safe fetcher (`SafeFetcher`), deterministic extractor/validator/confidence scorer/deduplicator, migration `0004_p1_09_ingestion`, admin `/v1/admin/sources*` and `/v1/admin/ingestion/submissions*` endpoints, and Admin Sources + Ingestion Review UI routes (`/admin/sources`, `/admin/ingestion`). Celery worker offload remains scheduled cleanly for Phase 3 (`P3-01`) reusing `pipeline.run_source_ingestion`.
- **P1-10 (Calendar, Deadlines & Reminders — Implemented on `main`):** Added reversible migration `0005_p1_10_reminders_preferences`, `EmailProvider` abstraction (`smtp`/`resend`/`console`), idempotent DEC-004 reminder scheduling + firing + bounded retry notifications service, lifecycle hooks across `saved`/`applications`/`profiles`/`admin`/`sources`, `/v1/me/deadlines*`, `/v1/me/calendar`, `/v1/me/reminders*`, and `/v1/me/notifications*` endpoints, plus React `CalendarPage`, `RemindersPage`, and `AppHomePage` upcoming deadlines dashboard.
- **P3-01 (Background Workers & Automated Scheduling — Implemented on `main`):** Added Celery (`>=5.4.0`) + Redis broker app in `app/workers/celery_app.py`, multi-queue workers (`notify`, `default`, `ingest`), Beat periodic schedules (`poll_due_sources`, `fire_due_reminders`, `dispatch_pending_emails`, `expire_due_opportunities`, `recover_stale_worker_state`), Docker Compose `worker` + single `beat` services, bounded retries, scheduler leases, and automated unit + PostgreSQL/Redis integration tests.
- **P3-02 (Production Readiness, Security Hardening & Launch Audit — Implemented on `main`):** Authored `docs/PRODUCTION_READINESS_AUDIT.md` and `docs/LAUNCH_CHECKLIST.md`; added `SafeFetcher` connect-time IP pinning (`_SSRFPinnedNetworkBackend`) and `trust_env=False`, production startup guards (`validate_runtime_settings`), security headers + 1 MiB body limit, atomic Redis rate limiting with `Retry-After`, `DELETE /v1/me` hard account erasure (`DEC-007`), `DISTINCT ON` latest-run optimization, non-root `backend/Dockerfile`, React `ErrorBoundary` + `toSafeExternalUrl()`, CI Docker checks, and security regression suites (`test_production_hardening.py`, `securityHardening.test.tsx`).
- **P4-01 (User Reporting, Opportunity Moderation & Trust System — Implemented on `main`):** Extended `opportunity_reports` via reversible migration `0006_p4_01_reporting` (`evidence_url`, `resolution`, `admin_notes`, `assigned_admin_id`, active-only `(opportunity_id, reporter_id)` uniqueness), built `backend/app/modules/reports/` (`POST /v1/opportunities/{id}/reports` + `/report` alias, `GET /v1/me/reports`, admin queue/summary/detail/status/resolve/dismiss APIs), enforced `DEC-001` verified-email + `10/day` Redis rate limits and `DEC-003` / `DEC-015` scam hiding & >= 2 non-scam `reported` trust transitions under row locks, unified scam-exclusion expressions in `opportunities.models`, added `ReportOpportunityDialog` + non-alarming warning badges and `/admin/reports` moderation workspace, and verified backend + Vitest test suites. (Duplicate opportunity merge & Admin Categories CRUD remain tracked post-P4-01.)
- **P4-03 (User Data Export & Privacy Controls — Implemented on `main`):** Built synchronous versioned JSON data export (`GET /v1/me/export`, `schema_version = "1.0.0"`) in `backend/app/modules/users/export.py` (`DEC-016`) alongside existing immediate hard deletion (`DELETE /v1/me`, `DEC-007`), enforced strict `user_id` DB scoping, Redis fixed-window rate limits (`RATE_LIMIT_DATA_EXPORT_MAX_REQUESTS=5` / `3600s`), `no-store` attachment headers, PII-free `user.data_exported` audit events, frontend `ApiClient.downloadFile` + **Download My Data** card on `SettingsPage`, and comprehensive BE + Vitest coverage.
- **P4-02 (Admin Audit Log & Analytics Dashboard — Implemented on `main`):** Added `backend/app/modules/admin/audit.py` and `analytics.py` (`GET /v1/admin/audit-logs`, `GET /v1/admin/audit-logs/{audit_id}`, `GET /v1/admin/analytics/overview` per `DEC-017`) strictly guarded by `require_admin` with read-only immutability, recursive payload redaction, masked actor attribution, SQL-only aggregate metrics, React `/admin/analytics` + `/admin/audit-logs` pages in `AdminSubnav`, and full BE + Vitest suites. (`"Was this wrong?"` eligibility feedback events remain tracked separately.)
- **P4-05 (End-to-End Testing, Load Testing & Operational Runbook — Implemented on `main`):** Added real-stack backend E2E (`backend/tests/test_e2e_workflows.py`), Playwright Chromium E2E (`frontend/e2e/student-journey.spec.ts`, fixing async `SettingsPage` export blob revocation discovered during real browser testing), reproducible 25-VU k6 load benchmark (`scripts/load/seed_load_data.py` + `scripts/load/beta_load_test.js`), operational runbooks in `docs/operations/` (`BACKUP_RESTORE.md`, `INCIDENT_RESPONSE.md`, `MONITORING_CHECKLIST.md`, `LOAD_TEST_REPORT.md`), CI `e2e` job (`.github/workflows/ci.yml`), and manual load workflow (`.github/workflows/load-test.yml`).
- **P4-04 (Privacy Policy, Terms of Service & Age Confirmation — Implemented on `main`; Legal Review Pending):** Published `/privacy` and `/terms` draft pages grounded in actual code & infrastructure with `LEGAL_PLACEHOLDERS` and footer/auth/settings/onboarding links, implemented strict `MINIMUM_AGE` / `VITE_MINIMUM_AGE` gating (`DEC-019`, disabled by default until `17+` vs `18+` is confirmed) with reversible migration `0007_p4_04_age_confirmation` (`age_confirmed_at`, `age_confirmed_minimum`, zero DOB), added `docs/LEGAL_REVIEW_CHECKLIST.md`, and verified backend + Vitest coverage.
