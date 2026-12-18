# DeadlineX

Opportunity discovery, transparent eligibility matching, application tracking, and reliable deadline reminders for Indian college students.

> **Current status:** Phase 3–6 Complete (`P4-01` Reporting & Moderation, `P4-02` Admin Audit Logs & Analytics, `P4-03` User Data Export & Privacy Controls, `P4-04` Legal & Age Confirmation, Phase 5/6 Quality Audit & Controlled Publication) — Local Beta Readiness (`Phase 7`) validated on `main`.

---

## Repository Layout

```text
DeadlineX/
├─ backend/             # FastAPI modular monolith (Python, SQLAlchemy, psycopg 3)
├─ frontend/            # React + TypeScript + Vite + Tailwind CSS SPA
├─ docker/              # Local dev container configs (Firebase Auth Emulator)
├─ docs/                # PRD, audit, architecture, decisions, implementation plan
├─ .github/workflows/   # CI pipeline
├─ docker-compose.yml   # Local Postgres 16, Redis 7, Firebase Emulator, Mailpit, Backend
└─ .env.example         # Environment variable template
```

---

## Prerequisites (Windows 11)

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (running)
- Python 3.10+ (`python --version`)
- Node.js 20+ & npm (`node --version`)

---

## Quick Start (Windows 11 PowerShell)

Start the entire local environment (Docker Compose stack, PostgreSQL migrations, catalog & source bootstrap via `python -m app.cli bootstrap-sources`, and Vite dev server; pass `-WithDemoSeed` if you also want optional fictional `[DEMO]` listings) with **one command**:

```powershell
.\scripts\dev-start.ps1
```

Additional local lifecycle scripts:
- `.\scripts\dev-status.ps1` — Check Docker container health, HTTP probes, Mailpit, Emulator, and Celery worker ping
- `.\scripts\dev-stop.ps1` — Stop frontend + Docker services cleanly without deleting local data
- `.\scripts\dev-reset.ps1` — Destructive local reset (prompts `RESET` before wiping volumes, re-migrating, and re-seeding)

See [docs/LOCAL_TESTING_GUIDE.md](docs/LOCAL_TESTING_GUIDE.md) for complete Windows 11 setup, student/admin account creation (`promote-admin`), Firebase Emulator email verification, Mailpit inbox usage, and troubleshooting.

### Manual Step-by-Step Alternative

#### 1. Create `.env`

```powershell
Copy-Item .env.example .env
```

### 2. Start infrastructure & backend via Docker Compose

```powershell
docker compose up -d --build
docker compose ps
```

Services started:

| Service | Purpose | Local URL / Port |
|---|---|---|
| `postgres` | PostgreSQL 16 | `localhost:5432` |
| `redis` | Redis 7 | `localhost:6379` |
| `firebase-emulator` | Firebase Auth Emulator (API + UI) | `localhost:9099` / `http://localhost:4000` |
| `mailpit` | Local SMTP & Webmail | `localhost:1025` / `http://localhost:8025` |
| `backend` | FastAPI API | `http://localhost:8000` |

Verify backend health & readiness:

```powershell
Invoke-RestMethod http://localhost:8000/healthz
Invoke-RestMethod http://localhost:8000/readyz
```

### 3. Run Frontend locally (Vite dev server)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

---

## Running Backend Locally Without Containerizing the API (Optional)

If you prefer running FastAPI directly on Windows while keeping Postgres/Redis/Firebase/Mailpit in Docker:

```powershell
docker compose up -d postgres redis firebase-emulator mailpit
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
```

---

## Lint, Typecheck & Tests

### Backend

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
ruff check .
ruff format --check .
mypy app
pytest
```

### Frontend

```powershell
cd frontend
npm run lint
npm run typecheck
npm test
npm run build
```

---

## Authentication & Firebase Auth Emulator (P1-03)

DeadlineX uses **Firebase Authentication** purely for identity (`firebase_uid`) and **PostgreSQL** (`users.role`, `users.status`, `user_profiles`) as the authoritative store for user records, roles, and profiles.

### Environment Variables

| Variable | Local / Emulator Default | Production |
|---|---|---|
| `FIREBASE_PROJECT_ID` | `deadlinex-local` | Your Firebase project ID |
| `FIREBASE_AUTH_EMULATOR_HOST` | `localhost:9099` (`firebase-emulator:9099` inside Docker) | *Unset / empty* |
| `FIREBASE_SERVICE_ACCOUNT_BASE64` | *Unset / empty* | Base64-encoded Firebase Admin service account JSON |

### Email Verification Policy (DEC-001)

- **Unverified accounts (`email_verified = false`)** may call `POST /v1/auth/sync`, `GET /v1/me`, and complete onboarding/browsing/saving/tracking.
- **Verified email (`require_verified`)** is enforced on email delivery, listing reports, and future user submissions (`403 email_not_verified`).
- Google sign-in users are never assumed verified unless the verified Firebase token reports `email_verified: true`.

### Testing Authenticated Endpoints Locally (PowerShell)

With Docker Compose running (`firebase-emulator` on `localhost:9099` and `backend` on `localhost:8000`):

```powershell
# 1. Create a test user in the Firebase Auth Emulator and obtain an ID token
$body = @{ email = "student@example.edu.in"; password = "StrongPassword123!"; displayName = "Aarav"; returnSecureToken = $true } | ConvertTo-Json
$auth = Invoke-RestMethod -Method Post -Uri "http://localhost:9099/identitytoolkit.googleapis.com/v1/accounts:signUp?key=demo-api-key" -ContentType "application/json" -Body $body
$token = $auth.idToken

# 2. Synchronize the user + initial profile into PostgreSQL
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/v1/auth/sync" -Headers @{ Authorization = "Bearer $token" }

# 3. Fetch the current user profile
Invoke-RestMethod -Method Get -Uri "http://localhost:8000/v1/me" -Headers @{ Authorization = "Bearer $token" }
```

### Promoting the Initial Administrator

Admin privileges live strictly in PostgreSQL (`users.role = 'admin'`) and cannot be set via HTTP. After the user has synced at least once via `POST /v1/auth/sync`, promote them using the backend CLI:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.cli promote-admin student@example.edu.in
```

---

## Student Profile, Skills, Onboarding & Catalog APIs (P1-04)

| Method & Path | Auth | Purpose |
|---|---|---|
| `GET /v1/me/profile` | User | Read profile, assigned skills, and server-computed onboarding status |
| `PATCH /v1/me/profile` | User | Partial update for academic details, preferences, and onboarding step |
| `GET /v1/me/onboarding` | User | Deterministic onboarding completion status (`completed_required_fields`, `missing_required_fields`, `completion_percentage`) |
| `PUT /v1/me/skills` | User | Replace student skill set (deduplicated, max 30, supports `skill_ids` and/or case-insensitive `skill_names`) |
| `DELETE /v1/me/skills/{skill_id}` | User | Remove a single skill assignment from the student's profile (`404` if not owned/assigned) |
| `GET /v1/me/settings` | User | Read `timezone`, `reminder_defaults`, `email_digest_day`, and `notification_preferences` |
| `PATCH /v1/me/settings` | User | Partially update settings and notification preference overrides |
| `GET /v1/skills?q=py&limit=10&offset=0` | User | Case-insensitive typeahead search across skill names, slugs, and aliases |
| `GET /v1/categories` | Public | List active opportunity categories |
| `GET /v1/filters/meta` | Public | Active category, work-mode, and top-skill counts for verified non-expired opportunities |

Example partial profile update (`PATCH /v1/me/profile`):

```json
{
  "full_name": "Aarav Sharma",
  "college": "NIT Surathkal",
  "degree": "btech",
  "branch": "cse",
  "current_year": 3,
  "graduation_year": 2027,
  "preferred_locations": ["Bengaluru", "Hyderabad"],
  "work_mode_pref": "any",
  "onboarding_step": 4
}
```

Example response excerpt:

```json
{
  "user_id": "00000000-0000-0000-0000-000000000001",
  "full_name": "Aarav Sharma",
  "college": "NIT Surathkal",
  "degree": "btech",
  "branch": "cse",
  "current_year": 3,
  "graduation_year": 2027,
  "onboarding_completed": true,
  "onboarding_status": {
    "is_complete": true,
    "completed_required_fields": ["full_name", "college", "degree", "branch", "current_year", "graduation_year"],
    "missing_required_fields": [],
    "completion_percentage": 100
  }
}
```

---

## Eligibility Matching & Personalized Recommendations (P1-07)

DeadlineX evaluates active opportunities against each student's profile deterministically using `app/modules/matching/engine.py` (`MATCHING_ALGORITHM_VERSION = "1.0.0"`):

- **Eligibility Classifications:** `eligible` (*Meets listed requirements*), `possibly_eligible`, `unknown`, `not_eligible`. Missing student data never satisfies requirements, missing opportunity data yields `unknown` (zero fabricated points), and hard conflicts override preference scores.
- **Score Weights (`0–100`):** Skills (`40`), Academic & profile relevance (`25`), Category preference (`15`), Location & work-mode preference (`10`), Completeness & freshness (`10`).
- **Persistence & Refresh Triggers:** Stored in `user_opportunity_matches` (migration `0002_p1_07_matching` adds `score_breakdown`, `missing_info`, `algorithm_version`, `opportunity_version`, and indexes). Refreshed synchronously in bounded batches (`200` items/batch) on `PATCH /v1/me/profile`, `PUT/DELETE /v1/me/skills`, admin opportunity publish/edit/reject, and rate-limited `POST /v1/me/matches/refresh`.

| Method & Path | Auth | Purpose |
|---|---|---|
| `GET /v1/me/matches` | User | List persisted active matches (`eligibility_status[]`, `min_score`, `sort=score\|relevance\|newest\|deadline`, signed cursor) |
| `POST /v1/me/matches/refresh` | User | Rate-limited match recalculation (`429 rate_limited` on abuse) |
| `GET /v1/opportunities/{opportunity_id}/match` | User | Full match breakdown, reasons, matched/missing skills, and warnings |
| `GET /v1/me/matches/{opportunity_id}` | User | Student-scoped alias returning single-opportunity match details |
| `GET /v1/opportunities` | Optional User | Public feed enriched with persisted `match` summary, `is_saved`, `eligibility[]`, `min_score`, and keyset `sort=relevance` |

---

## Saved Opportunities & Application Tracker (P1-08)

Students can bookmark opportunities and manage full application progress separately (`migration 0003_p1_08_tracker`):

- **Saved Bookmarks (`saved`):** Bookmarking (`POST /v1/me/saved-opportunities/{id}`) is idempotent (`200`) and strictly separate from `applications` (saving never creates an application, and unsaving preserves existing applications).
- **Application Tracker (`applications`):** Tracks all 9 statuses (`interested`, `saved`, `preparing`, `applied`, `shortlisted`, `interviewing`, `selected`, `rejected`, `expired`), enforces `(user_id, opportunity_id)` uniqueness with `409 conflict`, acquires row locks on updates, and records chronological `application_status_history` entries (`from_status`, `to_status`, `changed_at`, `note`, `actor_user_id`) only on initial creation and real status changes.

| Method & Path | Auth | Purpose |
|---|---|---|
| `POST /v1/me/saved-opportunities/{opportunity_id}` | User | Bookmark an active opportunity (idempotent `200`; `/v1/me/saved/{id}` alias) |
| `DELETE /v1/me/saved-opportunities/{opportunity_id}` | User | Remove bookmark (`204`; `/v1/me/saved/{id}` alias) |
| `GET /v1/me/saved-opportunities` | User | List saved items with category, deadline, search, sort, and cursor pagination (`/v1/me/saved` alias) |
| `POST /v1/me/applications` | User | Create a tracked application (`201`; `409 conflict` on duplicate, `404` if unavailable) |
| `GET /v1/me/applications` | User | Filter by multi-status `status[]`, `category[]`, `q`, `sort`, and cursor pagination |
| `GET /v1/me/applications/{application_id}` | User | Get owned application details and chronological status history |
| `PATCH /v1/me/applications/{application_id}` | User | Update status (appends history on real change), `applied_at`, `notes`, or `application_url` |
| `DELETE /v1/me/applications/{application_id}` | User | Delete owned tracked application (`204`, cascades history) |
| `GET /v1/me/tracker-summary` | User | Dashboard counts (`saved_count`, active/total/by-status counts), upcoming deadlines, and recent updates |

---

## Automated Opportunity Ingestion (P1-09)

DeadlineX supports configurable, deterministic discovery of public opportunities from **RSS/Atom**, **JSON API**, and **HTML selector** sources (`migration 0004_p1_09_ingestion`) without LLM calls or auto-publishing:

- **SSRF-Safe Fetcher (`app/ingestion/fetcher.py`):** Validates scheme (`http`/`https`), rejects embedded credentials, resolves DNS fail-closed before connecting, blocks loopback, private, link-local (`169.254.169.254`), CGNAT, reserved, and IPv4-mapped IPv6 ranges, re-validates up to `INGESTION_MAX_REDIRECTS` (`3`) redirects, checks `robots.txt` (24-hour cache), enforces byte caps (`INGESTION_MAX_RESPONSE_BYTES`), and uses conditional `ETag`/`Last-Modified` requests.
- **Deterministic Pipeline (`app/ingestion/pipeline.py`):** Stages items via `SafeFetcher -> SourceConnector (rss_generic / json_api_generic / html_selector) -> Extractor -> Validator -> Deduplicator -> Confidence Scorer -> Admin Review Queue` (`opportunity_raw_items`, `extraction_jobs`, `opportunity_submissions`, and `opportunities` in `pending_verification` when valid).
- **Concurrency & Safety:** Protects manual source runs via Redis distributed lock (process-local fallback when Redis is unavailable) backed by a PostgreSQL partial unique index on active `opportunity_source_runs`, redacts secrets (`***REDACTED***`) in API responses, auto-disables sources after 5 consecutive fetch failures, and routes approvals/rejections through `admin_service` + `audit_logs`.
- **Environment Variables:** `INGESTION_ALLOWED_DOMAINS` (optional comma-separated domain allowlist), `INGESTION_CONNECT_TIMEOUT_SECONDS` (`5`), `INGESTION_READ_TIMEOUT_SECONDS` (`15`), `INGESTION_MAX_RESPONSE_BYTES` (`2000000`), `INGESTION_MAX_REDIRECTS` (`3`), `INGESTION_USER_AGENT` (`DeadlineXBot/0.1 (+https://deadlinex.local)`).

| Method & Path | Auth | Purpose |
|---|---|---|
| `GET /v1/admin/sources` | Admin | List configured ingestion sources with latest run summaries (secrets redacted) |
| `POST /v1/admin/sources` | Admin | Create RSS, API, or HTML source after SSRF & connector config validation |
| `GET /v1/admin/sources/{source_id}` | Admin | Inspect source configuration (redacted) and recent run history |
| `PATCH /v1/admin/sources/{source_id}` | Admin | Update config (preserving echoed `***REDACTED***` secrets), terms review, or enable/disable |
| `POST /v1/admin/sources/{source_id}/run` | Admin | Trigger a lock-protected bounded manual ingestion run |
| `GET /v1/admin/sources/{source_id}/runs` | Admin | List paginated ingestion run logs for a source |
| `GET /v1/admin/ingestion/submissions` | Admin | List staged ingestion submissions filtered by status (`pending`, `accepted`, `rejected`, `duplicate`) |
| `GET /v1/admin/ingestion/submissions/{submission_id}` | Admin | Inspect submission provenance, extraction trace, confidence reasons, and duplicate candidate |
| `POST /v1/admin/ingestion/submissions/{submission_id}/approve` | Admin | Edit/complete and approve & publish candidate via `admin_service` + `audit_logs` |
| `POST /v1/admin/ingestion/submissions/{submission_id}/reject` | Admin | Reject staged submission and linked pending opportunity with required reason |
| `POST /v1/admin/ingestion/submissions/{submission_id}/mark-duplicate` | Admin | Link candidate as duplicate of canonical listing without mutating verified targets |

---

## Calendar, Deadlines & Reminders (P1-10)

DeadlineX provides a personal deadline dashboard, monthly calendar grid, deterministic reminder scheduling, and transactional notification delivery (`migration 0005_p1_10_reminders_preferences`):

- **DEC-004 Deadline Semantics:** Date-only deadlines (`deadline_has_time = false`) stay pinned to their canonical `Asia/Kolkata` calendar date (`23:59:59 IST` EOD) across all timezones and fire whole-day reminders (`7d`, `3d`, `1d`, `0d`) at **`09:00` in the user's local timezone**. Exact-time deadlines (`deadline_has_time = true`) compare and fire relative to UTC, with a **`deadline_at - 2h` fallback** when a day-of `09:00` local reminder would occur after the deadline.
- **Reminder Lifecycle & Deduplication:** `reminders` stores `scheduled`, `fired`, `cancelled`, and `skipped` rows with provenance (`source_type`, `schedule_reason`, `cancel_reason`, `cancelled_at`, `fired_at`), SHA-256 `dedupe_key` uniqueness, and active partial uniqueness `uq_reminders_active_default_user_opp_offset`. Saving or tracking schedules reminders automatically without duplicates; terminal applications (`rejected`, `expired`, `selected`), expired/rejected/archived listings, and explicit user cancellations suppress future reminders while preserving delivery history. Admin deadline edits reschedule future reminders atomically and emit one `deadline_changed` alert per affected active user.
- **Delivery & Retries (DEC-005):** `fire_due_reminders` claims due triggers via `FOR UPDATE SKIP LOCKED`, creates idempotent `in_app` (`sent`) and `email` (`pending`, or `skipped` when unverified) notifications, and `dispatch_pending_email_notifications` atomically claims due emails before calling `EmailProvider` (`smtp` / Mailpit, `resend`, or `console`). Failed transient deliveries retry with exponential backoff (`1m -> 5m -> 30m -> 3h`, capped at `5` attempts); permanent 4xx errors halt retries; hourly quota breaches defer cleanly as `skipped_quota`.
- **Local Email Testing:** Start Docker Compose (`mailpit` listens on SMTP port `1025`, web UI on `http://localhost:8025`) with `EMAIL_PROVIDER=smtp` (`SMTP_HOST=localhost`, `SMTP_PORT=1025`). Automated tests run cleanly against mocked `EmailProvider` instances.

| Method & Path | Auth | Purpose |
|---|---|---|
| `GET /v1/me/deadlines` | User | Nearest-first deadlines across saved and tracked opportunities with category, status, source, and text filters |
| `GET /v1/me/deadlines/upcoming` | User | Dashboard upcoming deadline rollup (due today, 7d, total, scheduled reminders) |
| `GET /v1/me/calendar` | User | Month/date-grouped calendar (`YYYY-MM`) preserving DEC-004 date-only IST dates |
| `GET /v1/me/reminders` | User | Filterable scheduled/fired/cancelled/skipped reminders with channel delivery status |
| `POST /v1/me/reminders` | User | Create custom reminder (`offset_minutes` or tz-aware `fire_at`) for an active opportunity |
| `GET/PATCH /v1/me/reminders/preferences` | User | Read/update global, email/in-app, saved/tracked toggles, offsets, and timezone (reconciles schedules) |
| `POST /v1/me/reminders/{reminder_id}/cancel` | User | Cancel an owned `scheduled` reminder cleanly (`404` cross-user, `409` if already fired) |
| `POST /v1/me/reminders/reconcile` | User | Reconcile all saved/tracked reminder schedules for the authenticated user |
| `GET /v1/me/notifications` | User | Paginated owned notifications (`unread_only`, `channel`) + `unread_count` |
| `GET /v1/me/notifications/unread-count` | User | Unread in-app notification count |
| `POST /v1/me/notifications/{id}/read` & `/read-all` | User | Mark one or all owned in-app notifications read |

---

## Background Workers & Automated Scheduling (P3-01)

DeadlineX runs automated periodic workflows via **Celery** (`app/workers/celery_app.py` and `app/workers/tasks.py`) and **Celery Beat** backed by **Redis** (broker) and **PostgreSQL** (persistent task state, locks, and retries; no separate result backend by default):

- **Start Services (Docker Compose):**
  - `docker compose up -d --build` runs `backend`, `worker` (`deadlinex-worker`), and a single `beat` scheduler (`deadlinex-beat`) alongside `postgres`, `redis`, `firebase-emulator`, and `mailpit`.
  - Run manually inside `backend/`:
    - Worker: `celery -A app.workers.celery_app:celery_app worker --loglevel=info -Q notify,default,ingest --concurrency=2`
    - Beat: `celery -A app.workers.celery_app:celery_app beat --loglevel=info --schedule=/tmp/celerybeat-schedule`
- **Registered Tasks & Default Beat Intervals (UTC, JSON serialization):**
  - `deadlinex.ingestion.poll_due_sources` (`ingest`, every `300s`): identifies enabled RSS/API/HTML sources whose `fetch_interval_minutes` elapsed and enqueues `deadlinex.ingestion.ingest_source` per source.
  - `deadlinex.reminders.fire_due` (`notify`, every `60s`): claims due reminders via `FOR UPDATE SKIP LOCKED` and creates idempotent notifications.
  - `deadlinex.notifications.dispatch_pending_emails` (`notify`, every `60s`): atomically claims pending/retryable emails before calling `EmailProvider`.
  - `deadlinex.reminders.expire_due` (`default`, every `900s`): marks past-deadline verified opportunities/applications `expired` and cancels future reminders.
  - `deadlinex.maintenance.recover_stale_state` (`default`, every `300s`): resets stuck `'sending'` notifications and hung `'running'` ingestion runs safely without deleting history.
- **Single-Beat Discipline & Recovery:** Only one Celery Beat process should normally run to avoid redundant scheduling ticks; temporary Redis leases (`scheduler:lease:*`) plus PostgreSQL `FOR UPDATE SKIP LOCKED`, `uq_opportunity_source_runs_single_active`, and `dedupe_key` uniqueness protect against overlapping Beat ticks or worker restarts. Inspect logs via `docker compose logs -f worker beat` and run worker tests via `pytest -v tests/test_celery_workers_and_scheduling.py`.
- **Configuration (`.env.example`):** `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `CELERY_WORKER_CONCURRENCY`, `CELERY_WORKER_PREFETCH_MULTIPLIER`, `CELERY_TASK_TIME_LIMIT_SECONDS`, `CELERY_TASK_SOFT_TIME_LIMIT_SECONDS`, and `CELERY_BEAT_*_SECONDS`.

---

## Security & Production Hardening (`P3-02`)

See [docs/PRODUCTION_READINESS_AUDIT.md](docs/PRODUCTION_READINESS_AUDIT.md) and [docs/LAUNCH_CHECKLIST.md](docs/LAUNCH_CHECKLIST.md):

- **Startup Guards & Headers:** `validate_runtime_settings` enforces non-wildcard `CORS_ORIGINS`, strong `CURSOR_SIGNING_SECRET` (`>= 32` chars), disabled `FIREBASE_AUTH_EMULATOR_HOST`, and configured `RESEND_API_KEY` when `APP_ENV` is `staging`/`production`, and warns if `FORWARDED_ALLOW_IPS` is unset behind a reverse proxy. Configure `FORWARDED_ALLOW_IPS` in `.env` / [backend/Dockerfile](backend/Dockerfile) / [docker-compose.yml](docker-compose.yml) to trusted proxy IPs/CIDRs (defaults to `127.0.0.1,::1`, never `*`). API responses attach `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store` on sensitive paths, and `Strict-Transport-Security` in staging/production, while stream-limiting request bodies (`MAX_REQUEST_BODY_BYTES`, default `1 MiB`).
- **Rate Limiting (`RATE_LIMIT_*`):** Atomic Lua Redis fixed-window limits with `429` + `Retry-After` protect `POST /v1/auth/sync`, discovery (`GET /v1/opportunities`, `GET /v1/skills`), `POST /v1/opportunities/{id}/reports`, `GET /v1/me/export`, `POST /v1/me/matches/refresh`, reminder writes, `POST /v1/admin/sources/{id}/run`, and `DELETE /v1/me`.
- **SSRF Connect-Time IP Pinning:** `SafeFetcher` disables proxy env inheritance (`trust_env=False`), restricts web ports (`80, 443, 8080, 8443`), fails closed if `_SSRFPinnedNetworkBackend` cannot be installed, and pins resolved public IP literals inside `_SSRFPinnedNetworkBackend.connect_tcp()` while keeping TLS SNI validation intact.
- **Account Deletion (`DELETE /v1/me`):** Implements `DEC-007` immediate hard erasure (explicit `"DELETE"` confirmation, `check_revoked=True`, commits `users.status='deleted'` + PII-free `account_deleted` audit entry first, runs idempotent Firebase revocation & deletion, then commits DB cascade cleanly).
- **Non-Root Production Image:** [backend/Dockerfile](backend/Dockerfile) runs as non-root `appuser` without `--reload` (kept only in local dev [docker-compose.yml](docker-compose.yml)).

---

## Documentation

- [docs/prd.md](docs/prd.md) — Product Requirements Document
- [docs/PRD_AUDIT.md](docs/PRD_AUDIT.md) — PRD contradictions, risks, and resolutions
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — System architecture & module boundaries
- [docs/DECISIONS.md](docs/DECISIONS.md) — Key technical & product decisions
- [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md) — Phased implementation plan
- [docs/PRODUCTION_READINESS_AUDIT.md](docs/PRODUCTION_READINESS_AUDIT.md) — Security & readiness audit (`P3-02`)
- [docs/INDIAN_OPPORTUNITY_COVERAGE_AUDIT.md](docs/INDIAN_OPPORTUNITY_COVERAGE_AUDIT.md) — Baseline 27-opportunity & source coverage audit
- [docs/INDIAN_OPPORTUNITY_SOURCE_CATALOG.md](docs/INDIAN_OPPORTUNITY_SOURCE_CATALOG.md) — Verified Indian source research & compliance catalog
- [docs/INDIAN_OPPORTUNITY_INGESTION_REPORT.md](docs/INDIAN_OPPORTUNITY_INGESTION_REPORT.md) — Final Indian coverage implementation & validation report
- [docs/LAUNCH_CHECKLIST.md](docs/LAUNCH_CHECKLIST.md) — Pre-launch verification checklist (`P3-02`, updated `P4-05` / `P4-04`)
- [docs/LEGAL_REVIEW_CHECKLIST.md](docs/LEGAL_REVIEW_CHECKLIST.md) — Legal, Privacy Policy (`/privacy`), Terms (`/terms`), & `MINIMUM_AGE` sign-off checklist (`P4-04`)
- [docs/LOCAL_TESTING_GUIDE.md](docs/LOCAL_TESTING_GUIDE.md) — Windows 11 PowerShell local founder testing & demo-seed guide
- [docs/operations/BACKUP_RESTORE.md](docs/operations/BACKUP_RESTORE.md) — Neon PITR, Redis, and Celery backup/restore runbook (`P4-05`)
- [docs/operations/INCIDENT_RESPONSE.md](docs/operations/INCIDENT_RESPONSE.md) — Production incident playbooks (`P4-05`)
- [docs/operations/MONITORING_CHECKLIST.md](docs/operations/MONITORING_CHECKLIST.md) — Health, Celery worker, and SQL diagnostics checklist (`P4-05`)
- [docs/operations/LOAD_TEST_REPORT.md](docs/operations/LOAD_TEST_REPORT.md) — Controlled local k6 benchmark (`scripts/load/`) (`P4-05`)

### End-to-End & Load Verification (`P4-05`)

- **Backend E2E (Postgres + Redis + Firebase Emulator + Mailpit):** stop Docker `worker`/`beat` first so Beat does not consume test queue items, then run:
  ```powershell
  docker compose stop worker beat
  cd backend; .\.venv\Scripts\python.exe -m pytest -v tests/test_e2e_workflows.py
  ```
- **Browser E2E (Playwright Chromium against live Docker stack):**
  ```powershell
  docker compose up -d --wait
  cd frontend; npm run test:e2e
  ```
- **Controlled k6 Load Benchmark (25 VUs, seeded synthetic data + cleanup):**
  ```powershell
  backend\.venv\Scripts\python.exe scripts\load\seed_load_data.py
  & "C:\Program Files\k6\k6.exe" run --summary-trend-stats="avg,min,med,max,p(90),p(95),p(99)" scripts/load/beta_load_test.js
  backend\.venv\Scripts\python.exe scripts\load\seed_load_data.py --cleanup
  ```
