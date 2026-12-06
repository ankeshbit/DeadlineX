# DeadlineX — Production Launch Readiness Checklist (`P3-02`)

**Status Legend:**
- **Implemented & Tested (Local / CI):** Code implemented and verified by automated unit/integration tests and local Docker checks.
- **Implemented (Unverified in Prod):** Implemented in code; requires real staging/production verification with live credentials/infrastructure.
- **Requires Manual Configuration:** Must be provisioned/configured by the operator before real-user launch.
- **Deferred (Phase 4):** Tracked in `docs/IMPLEMENTATION_PLAN.md` Phase 4 and not blocking closed college beta.

---

## Security
- [x] **Firebase token verification** — *Implemented & Tested (Local / CI):* `verify_id_token(..., check_revoked=True)` enforced on protected routes (`backend/app/core/security.py`); emulator forbidden in `staging`/`production`.
- [x] **Server-side admin authorization** — *Implemented & Tested (Local / CI):* `require_admin` checks PostgreSQL `users.role`; automated router scanner (`tests/test_router_security.py`) verifies every endpoint declares an explicit dependency.
- [x] **User data ownership** — *Implemented & Tested (Local / CI):* All `/v1/me/*` queries scope strictly by verified `user_id` and return `404` on cross-user access.
- [x] **Rate limiting** — *Implemented & Tested (Local / CI):* Atomic Lua Redis fixed-window rate limiter across auth sync, discovery/skills, match refresh, reminders mutations, admin source runs, account deletion, and outbound emails with `429` + `Retry-After` headers.
- [x] **SSRF safeguards** — *Implemented & Tested (Local / CI):* `SafeFetcher` validates schemes (`http`/`https`), web ports (`80, 443, 8080, 8443`), DNS records fail-closed, redirects (max 3), `trust_env=False`, and pins resolved public IPs inside `_SSRFPinnedNetworkBackend.connect_tcp()`. *Note:* Network-level egress firewall + `INGESTION_ALLOWED_DOMAINS` still recommended in production.
- [x] **CORS configuration** — *Implemented & Tested (Local / CI):* Explicit allowlist (`CORS_ORIGINS`); `validate_runtime_settings` rejects `*`, empty lists, and `localhost` origins in `production`.
- [ ] **Secret management** — *Requires Manual Configuration:* Generate >= 32-char `CURSOR_SIGNING_SECRET`, configure `FIREBASE_SERVICE_ACCOUNT_BASE64`, `DATABASE_URL` (Neon), `REDIS_URL`, and `RESEND_API_KEY` in hosting secret stores; never deploy `.env`.
- [x] **Account deletion & data export** — *Implemented & Tested (Local / CI):* Immediate hard delete (`DELETE /v1/me` per `DEC-007`) revoking Firebase refresh tokens, deleting Firebase user safely, cascading DB data, and keeping PII-free `account_deleted` audit logs, plus self-service versioned JSON export (`GET /v1/me/export` per `DEC-016`, rate-limited, PII-free `user.data_exported` audit entry, and Settings **Download My Data** UI).

## Infrastructure
- [ ] **Neon production database** — *Requires Manual Configuration:* Provision/verify Neon production branch, pooled `DATABASE_URL` + direct `DATABASE_DIRECT_URL`, run `alembic upgrade head`, and verify non-privileged runtime role.
- [ ] **Redis production configuration** — *Requires Manual Configuration:* Provision managed TLS Redis (`rediss://...`) with persistence/maxmemory policy for broker + rate-limit state.
- [ ] **Backend deployment** — *Requires Manual Configuration:* Deploy FastAPI API container (`backend/Dockerfile`, non-root `appuser`, no `--reload`) on Render/Cloud host behind HTTPS with `APP_ENV=production`.
- [ ] **Frontend deployment** — *Requires Manual Configuration:* Build/deploy Vite SPA (`frontend/`) on Cloudflare Pages / Vercel with `VITE_FIREBASE_USE_EMULATOR=false` and production Firebase Web config.
- [ ] **Celery worker** — *Implemented (Unverified in Prod):* Start standalone worker (`celery -A app.workers.celery_app:celery_app worker -Q notify,default,ingest --concurrency=2`) connected to managed Redis & Neon Postgres.
- [ ] **Single Celery Beat scheduler** — *Implemented (Unverified in Prod):* Ensure **strictly one** always-on Beat process (`celery -A app.workers.celery_app:celery_app beat`) runs in production (do not rely on sleeping free-tier web instances).
- [ ] **Production email provider** — *Requires Manual Configuration:* Configure verified sending domain (SPF/DKIM/DMARC), `EMAIL_PROVIDER=resend`, `RESEND_API_KEY`, and `EMAIL_FROM` (fails loudly if misconfigured in prod).
- [ ] **HTTPS and trusted origins** — *Requires Manual Configuration:* Configure TLS certificates on FE/BE domains and align `CORS_ORIGINS` + Firebase authorized domains.
- [ ] **Database backups** — *Requires Manual Configuration:* Enable and verify Neon branch snapshot / PITR retention before onboarding external beta users.

## Product
- [x] **Registration and login** — *Implemented & Tested (Local / CI):* Email/password, Google OAuth, password reset, email verification banner (`Firebase Auth Emulator` tested locally + Vitest).
- [x] **Onboarding** — *Implemented & Tested (Local / CI):* 4-step wizard validating 6 required fields, skills, and notification/deadline preferences.
- [x] **Opportunity discovery & details** — *Implemented & Tested (Local / CI):* Verified, non-archived feed + detail pages with `is_saved` and `my_application_status`.
- [x] **Search and filters** — *Implemented & Tested (Local / CI):* PostgreSQL FTS + `pg_trgm`, category/work-mode/deadline/eligibility/score filters, HMAC-signed keyset pagination.
- [x] **Eligibility matching** — *Implemented & Tested (Local / CI):* Deterministic `40/25/15/10/10` scoring with transparent explanations and missing-info badges.
- [x] **Saved opportunities** — *Implemented & Tested (Local / CI):* Idempotent save/unsave + dedicated bookmarks page.
- [x] **Application tracker** — *Implemented & Tested (Local / CI):* All 9 statuses, row-locked updates, chronological `application_status_history`, and dashboard summary.
- [x] **Calendar and reminders** — *Implemented & Tested (Local / CI):* `DEC-004` IST date-only + user-timezone scheduling, custom reminders, month/day calendar grid, automated Beat firing.
- [x] **Email notifications** — *Implemented & Tested (Local / CI):* Atomic `FOR UPDATE SKIP LOCKED` claims, verified-email gate (`DEC-001`), bounded retries (`1m -> 5m -> 30m -> 3h`), Mailpit verified locally / Resend in prod.
- [x] **Admin opportunity verification** — *Implemented & Tested (Local / CI):* Admin create/edit/approve/reject + ingestion source CRUD + candidate review queue.
- [x] **Reporting and moderation** — *Implemented & Tested (Local / CI — `P4-01`):* Verified student reporting (`POST /v1/opportunities/{id}/reports`, `GET /v1/me/reports`), `10/day` rate limiting, `DEC-003`/`DEC-015` immediate scam hiding & `>= 2` reporter warning state, admin `/admin/reports` queue, inline opportunity correction, confirmation-gated scam hide/dismissal, audit logging, and in-app reporter resolution notices. Duplicate merge UI remains deferred.
- [x] **Admin audit logs & analytics** — *Implemented & Tested (Local / CI — `P4-02`):* Immutable read-only `GET /v1/admin/audit-logs*` with server-side secret/PII redaction and SQL-aggregated `GET /v1/admin/analytics/overview`, surfaced in `/admin/analytics` and `/admin/audit-logs`.
- [ ] **Privacy Policy, Terms & Minimum Age (`P4-04`)** — *Draft UI & Config-Gated Threshold Implemented; Owner & Legal Approval Required:* Draft `/privacy` and `/terms` routes, `LegalFooter`/auth links, `MINIMUM_AGE` / `VITE_MINIMUM_AGE` registration gate (migration `0007_p4_04_age_confirmation`), and [docs/LEGAL_REVIEW_CHECKLIST.md](LEGAL_REVIEW_CHECKLIST.md) are implemented; **blocking launch items remain:** owner & legal counsel must resolve `17+` vs `18+` (`DEC-009` #5 / `DEC-019`), set `MINIMUM_AGE` + `VITE_MINIMUM_AGE`, fill entity/support/grievance/hosting/retention placeholders (`frontend/src/lib/legal.ts`), and approve final policy wording.

## Operations
- [x] **Structured logs** — *Implemented & Tested (Local / CI):* JSON logs with validated `X-Request-ID` correlation across FastAPI and Celery workers, free of secrets/email bodies.
- [x] **Health checks** — *Implemented & Tested (Local / CI):* `/healthz` (liveness) and `/readyz` (PostgreSQL + Redis readiness) returning minimal sanitized JSON.
- [x] **Worker recovery** — *Implemented & Tested (Local / CI):* Periodic `deadlinex.maintenance.recover_stale_state` (`300s`) resets hung `'sending'` emails and timed-out ingestion runs without deleting history.
- [ ] **Error monitoring** — *Deferred / Recommended:* Wire external error tracking (e.g. Sentry) + automated uptime alert on `/readyz` before expanding beyond controlled beta; zero-cost manual monitoring queries and health/Celery checks are documented in [docs/operations/MONITORING_CHECKLIST.md](operations/MONITORING_CHECKLIST.md).
- [ ] **Database restore procedure** — *Runbook Authored (`P4-05`); Production Drill Required:* Neon PITR/branch recovery, Alembic verification, and rollback procedures are documented in [docs/operations/BACKUP_RESTORE.md](operations/BACKUP_RESTORE.md); operators must execute a live staging/production Neon restore drill before public launch.
- [x] **Incident response playbooks** — *Documented (`P4-05`):* Structured playbooks (ingestion kill-switch `enabled=false`, Firebase token revocation, Celery/Beat/Redis recovery, high error rates, auth outages) authored in [docs/operations/INCIDENT_RESPONSE.md](operations/INCIDENT_RESPONSE.md); operator on-call contacts still require production team assignment.
- [x] **End-to-end & controlled load baseline** — *Verified Locally (`P4-05`):* Backend multi-module E2E (`backend/tests/test_e2e_workflows.py`), Playwright Chromium E2E (`frontend/e2e/student-journey.spec.ts`), CI `e2e` job, and 25-VU local k6 benchmark (`docs/operations/LOAD_TEST_REPORT.md`) pass; hosted staging load tests should still run against target production compute before high-volume marketing.
