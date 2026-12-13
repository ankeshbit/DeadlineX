# DeadlineX — System Architecture

**Pattern:** Modular Monolith (single repository, single FastAPI backend + Celery workers, single React SPA). No microservices.

---

## 1. High-Level Topology

```
┌────────────────────────┐         HTTPS + Bearer JWT         ┌──────────────────────────────┐
│  React SPA (Vite/TS)   │ ─────────────────────────────────► │       FastAPI API (/v1)      │
│  + Firebase Client SDK │                                    │   (Sync SQLAlchemy + psycopg3)│
└───────────┬────────────┘                                    └───────┬──────────────┬───────┘
            │                                                         │              │
            ▼                                                         ▼              ▼
┌────────────────────────┐                                    ┌──────────────┐ ┌───────────┐
│ Firebase Auth / Emul.  │ ◄── ID Token Verification ──────── │ Neon Postgres│ │   Redis   │
└────────────────────────┘      (Firebase Admin SDK)          │ (PgBouncer)  │ │ (Broker + │
                                                              └───────▲──────┘ │ RateLimit)│
                                                                      │        └─────▲─────┘
┌────────────────────────┐         ┌─────────────────────────┐        │              │
│  Public Sources        │ ◄────── │  Celery Workers         │ ───────┴──────────────┤
│  (RSS / API / HTML)    │         │  (ingest/default/notify)│                       │
└────────────────────────┘         └────────────┬────────────┘                       │
                                                │             ┌──────────────────────┴─────┐
                                                ▼             │       Celery Beat          │
                                   ┌─────────────────────────┐│  (Single scheduler inst.)  │
                                   │ EmailProvider           │└────────────────────────────┘
                                   │ (Mailpit / Resend / SMTP)│
                                   └─────────────────────────┘
```

---

## 2. Backend Architecture (`backend/app/`)

### Layering Rule (Strict)
Every domain module follows:
`router.py` (HTTP, request/response schemas, auth dependencies)
→ `service.py` (business logic, state machines, transaction boundaries, cross-module coordination)
→ `repository.py` (SQLAlchemy 2.0 queries, mandatory `user_id` parameter for user-owned data)
→ `models.py` (ORM models) & `schemas.py` (Pydantic v2 models with `extra='forbid'` on write inputs).

**Rules:**
- Routers contain zero business logic and zero raw SQLAlchemy queries.
- Cross-module communication goes through service functions/interfaces, never direct imports of another module's repository.
- Sync SQLAlchemy 2.0 (`psycopg` 3) is used across both FastAPI (threadpool) and Celery workers so repositories and services share one code path.
- PgBouncer transaction pooling requires `prepare_threshold=None` for the runtime engine; Alembic uses `DATABASE_DIRECT_URL`.

### Core Cross-Cutting Package (`app/core/`)
| File | Responsibility |
|---|---|
| `config.py` | `pydantic-settings` typed config (DB pooled/direct URLs, Redis URL, Firebase project/credentials/emulator host, cursor HMAC secret, email provider config, CORS origins) |
| `db.py` | SQLAlchemy engine (`prepare_threshold=None`), `SessionLocal`, `get_db()` dependency |
| `security.py` | Firebase Admin SDK init (supports `FIREBASE_AUTH_EMULATOR_HOST`), token verification, dependencies: `get_current_user`, `get_optional_current_user`, `require_verified`, `require_admin`, `allow_public` |
| `errors.py` | Canonical JSON error envelope `{error: {code, message, details, request_id}}` and exception handlers |
| `logging.py` | Structured JSON logging with `request_id` correlation, redacting tokens/emails/bodies |
| `rate_limit.py` | Redis-backed fixed-window rate limiter with process-local fallback for isolated tests |
| `pagination.py` | HMAC-SHA256 signed base64url keyset cursors (`sort_value`, `id`) |
| `time.py` | UTC normalization, `Asia/Kolkata` date-only EOD (`23:59:59 IST`), IANA timezone validation, DST-safe reminder calculation |

### Domain Modules (`app/modules/`)
| Module | Phase | Responsibilities |
|---|---|---|
| `auth` | P1 | `POST /v1/auth/sync` (idempotent `firebase_uid` upsert + initial `user_profiles` creation), token claim sync |
| `users` | P1 / P4 | `GET /v1/me`; P4: `GET /v1/me/export` (JSON export), `DELETE /v1/me` (token-revoked hard cascade + Firebase delete + audit) |
| `profiles` | P1 | `GET/PATCH /v1/me/profile`, `GET /v1/me/onboarding`, `PUT /v1/me/skills`, `DELETE /v1/me/skills/{skill_id}`, `GET/PATCH /v1/me/settings`, onboarding completion tracking, increments `profile_version` |
| `catalog` | P1 | `categories` (extensible JSON schema attributes), `skills` typeahead (`GET /v1/skills`), `GET /v1/categories`, `GET /v1/filters/meta` |
| `opportunities` | P1 / P4 | Public feed (`GET /v1/opportunities` with FTS `tsvector`, `pg_trgm`, filters, keyset pagination), detail (`GET /v1/opportunities/{id}`), lifecycle state machine; P4: user reporting (`POST /v1/opportunities/{id}/report`) |
| `matching` | P1 | `rules.py` (centralized weights `40/25/15/10/10`, aliases, `MATCHING_ALGORITHM_VERSION`), pure `engine.py` (4 hard statuses, 0–100 breakdown, `missing_info[]`, `reasons[]`), bounded batch `service.py` + `repository.py` (`user_opportunity_matches` sync upsert on profile/skill/opportunity changes), `GET /v1/me/matches`, `POST /v1/me/matches/refresh`, `GET /v1/opportunities/{id}/match`, `GET /v1/me/matches/{id}`, and `GET /v1/opportunities?sort=relevance` LEFT JOIN |
| `saved` | P1 / P3 | `POST/DELETE/GET /v1/me/saved-opportunities` (plus `/v1/me/saved` aliases), idempotent bookmarking strictly separate from applications; P3 hook to schedule/cancel default reminders |
| `applications` | P1 / P3 | Tracker CRUD (`POST/GET/PATCH/DELETE /v1/me/applications`, `GET /v1/me/tracker-summary`), 9 statuses, row-locked transitions, `application_status_history` with `actor_user_id` (`0003_p1_08_tracker`), `409` duplicate prevention; P3 hook to cancel reminders on terminal statuses |
| `reminders` | P1 / P3 | `GET /v1/me/deadlines`, `deadlines/upcoming`, `GET /v1/me/calendar`, `GET/POST /v1/me/reminders`, `cancel`, `reconcile`, `GET/PATCH /v1/me/reminders/preferences`, reconciliation hooks, DEC-004 `fire_at`, `dedupe_key`; P3-01 Beat scheduling |
| `notifications` | P1 / P3 | `GET /v1/me/notifications`, `unread-count`, `read`, `read-all`, atomic `FOR UPDATE SKIP LOCKED` claim, backoff (`1m/5m/30m/3h`), `skipped_quota`, `EmailProvider` (`smtp`/`resend`/`console`) |
| `admin` | P1–P4 | P1: manual opportunity create/edit/approve/reject; P2: review queue, source CRUD/run/test, extraction failure views; P4: merge duplicates, reports resolution, categories CRUD, audit-log viewer, basic analytics, `audit_logs` writer |
| `analytics` | P4 | Lightweight `events` ingestion (e.g., `"Was this wrong?"` eligibility feedback) & aggregate queries for `/v1/admin/analytics` |

### Ingestion Subsystem (`app/ingestion/` — Phase 2)
- `fetcher.py`: Centralized `FetchContext` wrapping `httpx` with DNS-pre-validated SSRF guard (IPv4/IPv6 private/loopback/link-local/CGNAT/metadata blocklist, max 3 hops re-validated, port 80/443 only, size cap 5 MB HTML), `robots.txt` 24 h cache, per-source token bucket rate limiting, conditional `ETag`/`If-Modified-Since`. Never called from API request handlers.
- `connectors/`: `SourceConnector` protocol + registry (`rss_generic.py`, `json_api_generic.py`, `html_selector.py`, `manual_admin.py`).
- `extract/`: BeautifulSoup `lxml` text sanitizer, Unicode NFKC normalizer, `dates.py` (`dateparser` IST day-first + ambiguity detection), `eligibility.py` (YAML phrase dictionaries + alias maps in `rules/`), `fields.py` (skills RapidFuzz ≥ 90, compensation, mode, scam heuristics).
- `dedupe.py`: Canonical URL normalization (strip UTM/fragments/trailing slash), `content_hash`, RapidFuzz title+org+deadline fuzzy duplicate flagging.
- `confidence.py`: Per-field and weighted overall confidence scoring (`0.6 * min(critical) + 0.4 * mean(all)`).
- `pipeline.py`: Orchestrates idempotent stages recorded in `opportunity_raw_items` and `extraction_jobs`, routing all discoveries to `pending_verification`.

### Background Workers (`app/workers/` — P3-01 Implemented)
- Queues: `notify` (`deadlinex.reminders.fire_due`, `deadlinex.notifications.dispatch_pending_emails`), `default` (`deadlinex.reminders.expire_due`, `deadlinex.maintenance.recover_stale_state`), `ingest` (`deadlinex.ingestion.poll_due_sources`, `deadlinex.ingestion.ingest_source`).
- Config (`app/workers/celery_app.py`): JSON serialization only (`task_serializer="json"`), UTC timezone, `acks_late=True`, `task_reject_on_worker_lost=True`, configurable concurrency/prefetch/timeouts, optional `CELERY_RESULT_BACKEND` (disabled by default; state lives in PostgreSQL), structured JSON worker logging, and clean SQLAlchemy pool disposal on prefork init/shutdown.
- Scheduling & Safety (`app/workers/service.py`, `app/workers/tasks.py`): Only one Beat scheduler (`deadlinex-beat` in Docker Compose) should run; Redis `scheduler:lease:*` leases reduce overlapping Beat ticks while Postgres `FOR UPDATE SKIP LOCKED`, `uq_opportunity_source_runs_single_active`, and SHA-256 `dedupe_key` uniqueness prevent duplicate logical work. Bounded jittered retries run for transient infrastructure failures; permanent validation/state errors never retry infinitely.

---

## 3. Frontend Architecture (`frontend/src/`)

- **Stack:** React 18+, TypeScript (`strict: true`), Vite, Tailwind CSS, shadcn/ui, React Router (data router), TanStack Query, React Hook Form + Zod, Firebase Client SDK.
- **State split:**
  - Server state: TanStack Query (`queryKeys` factory per resource, targeted query invalidation on save/tracker/match mutations).
  - Auth/Theme state: lightweight React Contexts (`AuthProvider` tracking Firebase user + `/v1/auth/sync` state; `ThemeProvider` toggling `class="dark"` on `<html>` + `localStorage`).
- **API Client (`src/lib/apiClient.ts`):** Injects fresh `getIdToken()`, unwraps `{error}` envelope, handles 401 by forcing one token refresh then signing out cleanly. Types generated from FastAPI OpenAPI (`openapi-typescript`).
- **Route Guards:** `RequireAuth`, `RequireOnboarded`, `RequireAdmin` (UX guards only; backend enforces authoritatively).
- **Responsive Layout:** Desktop left sidebar + top bar; mobile bottom tab bar (`<= 5` items) + filter/detail sheets, tested down to `360 px` width.

---

## 4. Security & Data Boundaries

- **Auth Policy Enforcement:** Automated router-scan test verifies every registered FastAPI route declares an explicit security dependency (`get_current_user`, `get_optional_current_user`, `require_verified`, `require_admin`, `require_firebase_claims` for `/v1/auth/sync`, or `allow_public`), and `DELETE /v1/me` implements `DEC-007` immediate hard erasure with rollback on identity-provider failure.
- **Production Runtime Guards & Rate Limiting (`P3-02`):** `validate_runtime_settings` fails closed in `staging`/`production` for insecure secrets, emulator hosts, wildcard/localhost CORS, and unconfigured email providers; responses enforce baseline security headers, `MAX_REQUEST_BODY_BYTES` (`1 MiB`), and atomic Lua Redis fixed-window limits returning `429` + `Retry-After`.
- **Ownership Enforcement:** Every `/v1/me/*` repository requires `user_id` from verified token and returns `404` (never `403`) on missing or non-owned IDs.
- **XSS Prevention:** All scraped/external text stored and rendered as plain text (no `dangerouslySetInnerHTML`); React renders inside a top-level `ErrorBoundary`; external links pass `toSafeExternalUrl()` (`http(s)` only) and carry `rel="noopener noreferrer nofollow ugc"` and `target="_blank"`.
- **Audit Immutability:** App DB role (`app_rw`) granted `INSERT, SELECT` only on `audit_logs`.

## 6. Automated Ingestion Architecture (P1-09)
- **Modular Pipeline (`backend/app/ingestion/`):** `fetcher.py` -> `connectors/{base,rss,api,html}.py` -> `normalizer.py` -> `extractor.py` -> `validator.py` -> `deduplicator.py` -> `confidence.py` -> `pipeline.py`.
- **Execution & Concurrency Boundary:** `sources` router/service (`backend/app/modules/sources/`) triggers `run_source_ingestion` synchronously using a non-blocking Redis lock (`ingestion:source_lock:{source_id}`, local mutex fallback) plus PostgreSQL partial unique active-run index `uq_opportunity_source_runs_single_active`. Celery background workers remain deferred to P3-01 without adding a redundant queue system.
- **Security & Trust Boundaries:** SSRF validation blocks non-HTTP(S) schemes, credentials in URLs, private/loopback/link-local/CGNAT/reserved/IPv4-mapped IPv6 targets, `.internal`/`.local`/`.localhost`/`.arpa` suffixes, and failed DNS lookups across initial URLs and up to 3 redirects; known limitation: socket-level IP pinning against ultra-fast DNS-rebinding TOCTOU is deferred unless a custom transport connector is added later. Secrets inside `config` dicts are redacted to `***REDACTED***` on read and preserved on echoed `PATCH`.
- **Human-in-the-Loop Publishing:** Automated items enter `opportunity_submissions` (`pending`) and `opportunities` (`pending_verification` when organization is extracted; deferred until admin completion otherwise). Approvals, rejections, and duplicate resolutions delegate atomically to `opportunities/service.py` + `audit_logs` and never mutate existing `verified` opportunities.

## 7. Calendar, Deadlines & Reminder Delivery Architecture (P1-10)
- **Scheduling & Hooks (`backend/app/modules/reminders/`):** `engine.py` evaluates source eligibility (`verified`/`reported`, fixed non-past deadline, `reminders_enabled`, non-terminal application) and delegates timestamps strictly to DEC-004 `compute_reminder_fire_at`. `reconcile_user_opportunity_reminders` acquires a `UserProfile` row lock (`FOR UPDATE`) and upserts idempotently via SHA-256 `dedupe_key` + `uq_reminders_active_default_user_opp_offset`. Lifecycle hooks run inside existing DB transactions across `saved/service.py`, `applications/service.py`, `profiles/service.py`, `admin/service.py`, and `sources/service.py`.
- **Delivery & Guarantees (`backend/app/modules/notifications/`):** `fire_due_reminders` claims due triggers via `FOR UPDATE SKIP LOCKED`, cancels past-deadline/ineligible rows before firing, marks eligible rows `fired`, and creates `in_app` (`sent`) and `email` (`pending`, or `skipped` when unverified) rows via `ON CONFLICT (dedupe_key) DO NOTHING`. `dispatch_pending_email_notifications` commits claims (`status = 'sending'`) prior to calling `EmailProvider` (`smtp`/`resend`/`console`), enforces Redis fixed-window hourly quotas (`skipped_quota`), and schedules bounded retries (`1m, 5m, 30m, 3h`, max 5 attempts). Delivery provides at-least-once semantics with `dedupe_key` idempotency and optional provider `Idempotency-Key` headers.

---

## Reporting & Moderation Module (`P4-01`)

- **Backend Module (`backend/app/modules/reports/`):**
  - Student endpoints require `require_verified` (`DEC-001`): `POST /v1/opportunities/{opportunity_id}/reports` (plus `/report` alias, Redis fixed-window rate limit `RATE_LIMIT_REPORT_SUBMIT_MAX` / `10` per day), and `GET /v1/me/reports` (strictly scoped to `reporter_id`, stripped of `admin_notes` and other reporters' PII).
  - Admin endpoints require `require_admin` and mutate under `SELECT ... FOR UPDATE` row locks on the target `Opportunity`: `GET /v1/admin/reports/summary`, `GET /v1/admin/reports`, `GET /v1/admin/reports/{report_id}`, `PATCH /v1/admin/reports/{report_id}/status`, `POST /v1/admin/reports/{report_id}/resolve`, and `POST /v1/admin/reports/{report_id}/dismiss`.
  - **Trust-State & Lifecycle Integration:** `reconcile_opportunity_trust_state_in_tx` delegates scam/multi-report transitions (`DEC-003`, `DEC-015`) using the shared predicate in `opportunities.models` (`active_scam_report_exists_expr()`, `ACTIVE_REPORT_STATUSES`, `SCAM_REPORT_REASONS`) consumed consistently across feed, search, matching, saved bookmarks, and application tracker queries. Atomic field corrections inside `resolve_report` delegate directly to `opp_service.update_opportunity_by_admin`, refresh matches, reconcile deadline reminders, write immutable `audit_logs` + `opportunity_verifications`, and issue best-effort `system` in-app notifications.
- **Frontend UI (`frontend/src/components/opportunities/ReportOpportunityDialog.tsx`, `frontend/src/pages/AdminReportsPage.tsx`):**
  - Opportunity cards and detail pages display non-alarming warning notices (`reported_warning`) when `verification_status === "reported"`; verified students can submit confirmation-gated reports via modal on `/opportunities/:id`.
  - Admin `/admin/reports` workspace exposes summary KPI counters, multi-filter queue + priority/newest/oldest sort, split detail investigation pane, inline listing correction form, and confirmation-gated `Confirm Expired`, `Confirm Duplicate`, `Confirm Scam & Hide`, and `Dismiss Report` actions.

---

## User Data Export & Privacy Controls (`P4-03`)

- **Backend Module (`backend/app/modules/users/export.py`, `router.py`):**
  - `GET /v1/me/export` requires `get_current_user` (`check_revoked=True`), enforces Redis fixed-window rate limiting (`RATE_LIMIT_DATA_EXPORT_MAX_REQUESTS`), reads strictly user-owned rows across `users`, `user_profiles`, `user_skills`, `notification_preferences`, `saved_opportunities`, `applications` + `application_status_history`, `reminders`, in-app `notifications`, and own `opportunity_reports` via bounded eager queries without mutating product state.
  - Serializes `UserDataExportOut` (`schema_version = "1.0.0"`, UTC ISO 8601 timestamps, explicit `null` for unset fields) as an attachment (`Content-Disposition: attachment; filename="deadlinex-data-export-YYYY-MM-DD.json"`, `Cache-Control: no-store`) and appends a single PII-free `audit_logs` record (`user.data_exported`).
- **Frontend UI (`frontend/src/pages/SettingsPage.tsx`, `frontend/src/lib/apiClient.ts`):**
  - Adds `ApiClient.downloadFile` reusing token refresh and session-expiry (`401`) handling cleanly, paired with a **Privacy & Data Export** (`Download My Data`) card on `SettingsPage` featuring loading states, duplicate-click guards, error/rate-limit banners, and toast confirmation.

---

## Admin Audit Logs & Analytics Overview (`P4-02`)

- **Backend Module (`backend/app/modules/admin/audit.py`, `analytics.py`, `router.py`):**
  - Read-only `GET /v1/admin/audit-logs` and `GET /v1/admin/audit-logs/{audit_id}` (strict `require_admin`, no write/delete routes) filter by `action`, `actor_user_id`, `entity_type`, `entity_id`, validated UTC `date_from`/`date_to` window, and safe escaped search (`q`), while stripping raw `ip`, `user_agent`, and raw actor emails (`mask_actor_email`) and recursively redacting secrets/credentials inside `before`/`after` JSONB payloads (`redact_audit_payload`).
  - `GET /v1/admin/analytics/overview` computes all user, catalog, engagement, moderation, ingestion health, and stored window-activity metrics strictly via SQL aggregate queries (`GROUP BY`, conditional `COUNT`, UTC `date_trunc`) without loading tables into memory or fabricating unstored days.
- **Frontend UI (`frontend/src/pages/AdminAnalyticsPage.tsx`, `AdminAuditLogsPage.tsx`, `AdminSubnav.tsx`):**
  - Protected inside `<RequireAdmin />` at `/admin/analytics` and `/admin/audit-logs`, displaying separated Current Totals vs Selected Window Activity, category/status/application distributions, ingestion health, and filterable/paginated redacted audit event inspection.

---

## End-to-End Verification, Benchmarking & Operations (`P4-05`)

- **Backend & Browser E2E Coverage:**
  - `backend/tests/test_e2e_workflows.py` executes the full backend journey (Firebase Emulator OOB verification, onboarding, discovery/matching/bookmarks, application tracking + history, reminder firing + SMTP retry via Mailpit + deduplication, report moderation, data export, and hard account deletion) against live Postgres and Redis.
  - `frontend/e2e/student-journey.spec.ts` drives real headless Chromium via Playwright (`npm run test:e2e`) across signup, 4-step onboarding, re-login, discovery/save/track, report submission modal, `SettingsPage` JSON download, and `/admin/reports`, `/admin/analytics`, and `/admin/audit-logs` flows.
- **Load Benchmarking & Operational Runbooks (`scripts/load/`, `docs/operations/`):**
  - Reproducible 25-VU k6 benchmark (`scripts/load/seed_load_data.py` + `scripts/load/beta_load_test.js`) documented in `docs/operations/LOAD_TEST_REPORT.md`.
  - Production launch runbooks covering Neon PITR/branch restoration (`BACKUP_RESTORE.md`), 13 incident playbooks (`INCIDENT_RESPONSE.md`), and zero-cost health/Celery/SQL diagnostics (`MONITORING_CHECKLIST.md`), paired with CI E2E execution in `.github/workflows/ci.yml` and manual load workflow `.github/workflows/load-test.yml`.

---

## Real Indian Opportunity Coverage & Geography Classification (`0008_p4_06_geography_metadata`)

- **Geography Normalization (`app/ingestion/normalizer.py`, `app/modules/opportunities/`):** `classify_and_normalize_geography` canonicalizes Indian city names (`Bangalore -> Bengaluru`, `Gurgaon -> Gurugram`) and assigns optional `opportunities.country` and indexed `opportunities.geographic_scope` (`india`, `global`, `international`), preserving international listings alongside India-first discovery (`geographic_scope=india_or_global|india|global|international`).
- **Source Expansion (`app/db/real_sources.py`, `docs/INDIAN_OPPORTUNITY_SOURCE_CATALOG.md`):** Expands `CURATED_REAL_SOURCES` to 15 compliance-verified feeds spanning Indian/tech internships (`Groww`, `Rubrik`, `Paytm`, `Figma`, `Scale AI`, `Meesho`, `MongoDB`, `Unstop Software`, `Unstop Developer`), hackathons (`Devfolio`, `Unstop Hackathons`, `HackerEarth`, `GTM Hackathons`), and scholarships (`Foundation For Excellence (FFE)`, `Unstop Scholarships`), keeping all newly ingested listings in `pending_verification`.
- **Pipeline Safety (`app/ingestion/connectors/api.py`, `pipeline.py`, `deduplicator.py`, `extractor.py`):** Adds bounded multi-page pagination (`max_pages <= 5`), snapshot-completeness guards (`partial_snapshot` and `pagination_truncated` block `_reconcile_removed_source_opportunities`), IST/PST timestamp parsing, `event_schedule` separation from `deadline_at`, location/category-compatible fuzzy deduplication, and SQL-aggregated geography/deadline filtering on `/v1/admin/ingestion/submissions` and `/v1/admin/analytics/overview`.


