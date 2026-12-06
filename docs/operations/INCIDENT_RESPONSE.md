# DeadlineX — Incident Response & Operational Runbook (`P4-05`)

> **Local Docker Compose services:** `backend` (`deadlinex-backend`), `worker` (`deadlinex-worker`), `beat` (`deadlinex-beat`), `postgres` (`deadlinex-postgres`), `redis` (`deadlinex-redis`), `firebase-emulator` (`deadlinex-firebase-emulator`), `mailpit` (`deadlinex-mailpit`).  
> Replace `<service>` / `docker compose` commands with your host provider dashboard/CLI when operating in staging or production. Never paste real tokens, `.env` secrets, or credentials into incident tickets.

---

## 1. Backend Unavailable (`/healthz` failing or 502/503)

1. **Symptoms:** API unreachable, timeouts from frontend, `GET /healthz` non-200 or connection refused.
2. **Initial Checks:** Confirm container/process status, recent deploy logs, and OOM/config startup failures (`validate_runtime_settings` errors on missing `RESEND_API_KEY`, short `CURSOR_SIGNING_SECRET`, or invalid `CORS_ORIGINS`).
3. **Diagnostic Commands:**
   ```bash
   docker compose ps
   docker compose logs --tail=150 backend
   curl -i http://127.0.0.1:8000/healthz
   curl -i http://127.0.0.1:8000/readyz
   ```
4. **Safe Recovery Steps:** Restart backend (`docker compose restart backend` locally) or fix invalid startup environment variable / roll back to last healthy image tag. Do **not** relax production startup guards.
5. **Verification:** `GET /healthz` returns `{"status":"ok"}` (`200`) and `GET /readyz` returns `{"status":"ready"}` (`200`).
6. **Escalation Criteria:** Remains down after 1 restart + rollback, or repeated `ValueError` in `validate_runtime_settings` that cannot be resolved via env config.

---

## 2. PostgreSQL Unavailable

1. **Symptoms:** `GET /readyz` returns `503` with `"postgres": "error"`; API/worker logs show `psycopg.OperationalError`.
2. **Initial Checks:** Verify Neon project/branch status (or `deadlinex-postgres` locally), check if quota/compute suspended (Neon HTTP `402` / SQLSTATE `53000`) or network TLS issue occurred.
3. **Diagnostic Commands:**
   ```bash
   curl -s http://127.0.0.1:8000/readyz
   docker compose logs --tail=100 postgres backend worker
   ```
   (On direct DB host: verify `pg_isready` or Neon console compute status.)
4. **Safe Recovery Steps:** Pause Celery Beat if outage causes error storms, restore PostgreSQL connectivity / resume Neon compute, then allow pooled connections to recover automatically (`db_pool_recycle=300`, `pool_pre_ping`). If data corruption occurred, follow [BACKUP_RESTORE.md](BACKUP_RESTORE.md).
5. **Verification:** `GET /readyz` returns `"postgres":"ok"`; check `/v1/opportunities?limit=1` responds `200`.
6. **Escalation Criteria:** Compute cannot start, disk/quota exhausted, or suspected data corruption requiring PITR branch restore.

---

## 3. Redis Unavailable

1. **Symptoms:** `GET /readyz` returns `503` with `"redis":"error"`; Celery `worker` and `beat` log broker connection errors; rate-limited routes fail open cleanly (`enforce_rate_limit` local fallback) or log warnings.
2. **Initial Checks:** Check Redis container / managed Redis instance health, maxmemory usage, TLS (`rediss://`) certificate validity.
3. **Diagnostic Commands:**
   ```bash
   curl -s http://127.0.0.1:8000/readyz
   docker compose exec -T redis redis-cli ping
   docker compose logs --tail=100 redis worker beat
   ```
4. **Safe Recovery Steps:** Restart/restore Redis (`docker compose restart redis`), then restart `worker` and `beat` so Celery re-establishes clean broker connections and runs stale-state recovery (`recover_stale_state`).
5. **Verification:** `redis-cli ping` returns `PONG`, `/readyz` returns `{"status":"ready"}`, `celery inspect ping` replies `pong`.
6. **Escalation Criteria:** Managed Redis fails over repeatedly or persistent OOM (`OOM command not allowed`) blocks broker writes.

---

## 4. Celery Worker Stopped

1. **Symptoms:** Scheduled reminders fire late, pending emails stay `'pending'`, manual source runs queue without running; `celery inspect ping` times out with `No nodes replied`.
2. **Initial Checks:** Check `deadlinex-worker` process status and exit code / logs for OOM or unhandled exception.
3. **Diagnostic Commands:**
   ```bash
   docker compose ps worker
   docker compose logs --tail=150 worker
   docker compose exec -T worker celery -A app.workers.celery_app:celery_app inspect ping
   ```
4. **Safe Recovery Steps:** Restart worker (`docker compose up -d worker`). Stuck `'sending'` emails (>900s) and `'running'` source runs (>1200s) recover via Beat's `recover-stale-worker-state` task (`300s`).
5. **Verification:** `celery inspect ping` returns `pong` and `celery inspect registered` lists all `deadlinex.*` tasks cleanly.
6. **Escalation Criteria:** Crash loop immediately on startup or repeated OOM exits on a specific task payload.

---

## 5. Celery Beat Stopped (or Accidental Duplicate Beat)

1. **Symptoms:** Periodic tasks (`poll-due-sources`, `fire-due-reminders`, `dispatch-pending-emails`, `expire-due-opportunities`, `recover-stale-worker-state`) stop triggering on schedule; or duplicate ticks occur if two Beat processes run.
2. **Initial Checks:** Confirm **strictly one** Beat container/process is running; check Beat healthcheck & `/tmp/celerybeat-schedule` permissions.
3. **Diagnostic Commands:**
   ```bash
   docker compose ps beat
   docker compose logs --tail=100 beat
   ```
4. **Safe Recovery Steps:** Ensure duplicate Beats are stopped (`scale=1` strictly), remove stale corrupt schedule file if needed (`rm -f /tmp/celerybeat-schedule` on container restart), and start one Beat (`docker compose up -d --force-recreate beat`).
5. **Verification:** Beat logs show `Scheduler: Sending due task fire-due-reminders` within `60s` (`CELERY_BEAT_DUE_REMINDERS_SECONDS`).
6. **Escalation Criteria:** Beat exits repeatedly or Redis scheduler leases fail to expire cleanly.

---

## 6. Reminder Delivery Failures

1. **Symptoms:** Users report missing reminder alerts even though deadline is approaching; `reminders.status = 'scheduled'` stays past `fire_at`.
2. **Initial Checks:** Verify user `reminders_enabled`, `remind_saved_opportunities`/`remind_tracked_applications`, opportunity `verification_status IN ('verified','reported')`, and Beat + worker (`notify` queue) health.
3. **Diagnostic Commands:**
   ```bash
   docker compose exec -T worker celery -A app.workers.celery_app:celery_app inspect active -d celery@$(docker compose exec -T worker hostname)
   docker compose logs --tail=150 worker beat | grep -E "fire_due|reminder"
   ```
   (And SQL inspection on `reminders` & `notifications` per [MONITORING_CHECKLIST.md](MONITORING_CHECKLIST.md).)
4. **Safe Recovery Steps:** Ensure `worker` consumes queue `notify`, verify `fire-due-reminders` Beat schedule is ticking, and run manual idempotent fire check if needed:
   `python -c "from app.core.db import session_scope; from app.core.config import get_settings; from app.modules.reminders.service import fire_due_reminders; session_scope(get_settings()).__enter__"` (prefer invoking Celery task `deadlinex.reminders.fire_due`).
5. **Verification:** Due reminders transition `scheduled` -> `fired` and corresponding `in_app` / `email` notifications appear once per `dedupe_key`.
6. **Escalation Criteria:** Systemic timezone/offset calculation bug or repeated transaction rollbacks.

---

## 7. Email Provider Failures (`Resend` / `SMTP` / `skipped_quota`)

1. **Symptoms:** Notifications accumulate with `channel='email'` and `status IN ('failed','skipped_quota','sending')`.
2. **Initial Checks:** Verify `EMAIL_PROVIDER`, `RESEND_API_KEY` validity & Resend sending quota/domain DNS (`SPF`/`DKIM`), or local `mailpit` health. Check hourly quota setting.
3. **Diagnostic Commands:**
   ```sql
   SELECT status, COUNT(*), MAX(last_error) FROM notifications WHERE channel = 'email' GROUP BY status;
   ```
4. **Safe Recovery Steps:** Resolve upstream key/quota/DNS issue. Retryable errors automatically back off (`1m -> 5m -> 30m -> 3h`, max `5` attempts); permanently rejected rows set `next_retry_at = NULL` to prevent retry storms. Never switch `production` to `console` silently.
5. **Verification:** New and retryable notifications transition cleanly to `status = 'sent'` with `provider_message_id` populated.
6. **Escalation Criteria:** Domain suspended/blacklisted or `Resend` API key compromised (rotate immediately and update vault).

---

## 8. Ingestion Source Failures

1. **Symptoms:** `opportunity_sources.consecutive_failures > 0`, admin `/admin/analytics` flags failing sources, or `/admin/sources` shows repeated `failed` / `skipped_robots` runs.
2. **Initial Checks:** Inspect `opportunity_source_runs.error_message` and `http_status` via `/admin/sources` or SQL (`SSRFFetchError`, upstream `403/429/5xx`, parser selector drift, or changed `robots.txt`).
3. **Diagnostic Commands:**
   ```sql
   SELECT s.name, s.enabled, s.consecutive_failures, r.status, r.http_status, r.error_message
   FROM opportunity_sources s
   LEFT JOIN LATERAL (
     SELECT status, http_status, error_message
     FROM opportunity_source_runs WHERE source_id = s.id ORDER BY started_at DESC LIMIT 1
   ) r ON true
   WHERE s.consecutive_failures > 0;
   ```
4. **Safe Recovery Steps:** Use the immediate kill-switch in `/admin/sources` (or `PATCH /v1/admin/sources/{id}` -> `enabled: false`) to halt noisy retries while fixing CSS selectors/JSON paths/robots compliance. Keep SSRF guards intact.
5. **Verification:** Re-enable only after manual **Run Now** completes cleanly (`status = 'completed'`).
6. **Escalation Criteria:** Upstream site blocks crawling via `robots.txt` or ToS changes (keep `enabled=false` permanently and remove/archive source).

---

## 9. Unexpected Increase in 5xx Responses

1. **Symptoms:** Burst of HTTP `500` envelopes returned to clients (masked message `"An unexpected internal error occurred"` with `request_id`).
2. **Initial Checks:** Correlate client-reported `request_id` (`X-Request-ID`) with backend JSON logs; check recent deploys, DB pool saturation (`TimeoutError` / `QueuePool` limit), and `/readyz`.
3. **Diagnostic Commands:**
   ```bash
   docker compose logs --tail=200 backend | grep -E "\"level\": \"ERROR\"|500"
   curl -i http://127.0.0.1:8000/readyz
   ```
4. **Safe Recovery Steps:** Roll back latest release if correlated with a code deploy; inspect slow queries/locks in Neon console if DB contention; restart unhealthy workers/backends.
5. **Verification:** Error logs subside, `/readyz` passes, affected endpoint returns expected `2xx`/`4xx` responses.
6. **Escalation Criteria:** Unexplained data exception or persistent pool exhaustion under normal beta concurrency.

---

## 10. Suspected Account Compromise

1. **Symptoms:** User or admin reports unauthorized login, suspicious profile/application changes, or spam reporting (`10/day`).
2. **Initial Checks:** Check `audit_logs` via `/admin/audit-logs` (for admin accounts) and verify recent actions on the user's ID; inspect `users.status` and Firebase Console Auth user record.
3. **Diagnostic Commands:**
   - Query `/v1/admin/audit-logs?actor_user_id=<uuid>` (note sensitive tokens/IPs stay redacted in UI; check server access logs if host IP forensics are required).
4. **Safe Recovery Steps:**
   1. Immediately revoke Firebase refresh tokens in Firebase Console / Admin SDK (`auth.revoke_refresh_tokens(uid)` — enforced within `check_revoked=True` on every API request) and suspend/disable the user (`users.status = 'suspended'` or disable in Firebase).
   2. If an admin account was compromised, immediately demote `users.role = 'student'` directly in PostgreSQL, review all recent `audit_logs` by that `actor_user_id`, and rotate any exposed API secrets.
5. **Verification:** Requests presenting previously issued Firebase ID tokens fail immediately with `401 invalid_token`.
6. **Escalation Criteria:** Privileged admin compromise or suspected credential leak affecting multiple accounts.

---

## 11. Suspicious or Scam Opportunity Reports

1. **Symptoms:** Student submits `fake_or_scam` report (auto-hidden immediately pending review per `DEC-003`/`DEC-015`) or multiple distinct reporters flag an item (`verification_status = 'reported'`).
2. **Initial Checks:** Open `/admin/reports` (or `GET /v1/admin/reports?status=open&sort=priority`). Scam flags sort to the top automatically.
3. **Diagnostic Commands:** `GET /v1/admin/reports/{report_id}` returns full description, safe evidence link (`evidence_url`), opportunity snapshot, and verification history.
4. **Safe Recovery Steps:**
   - **If fraudulent/scam:** Click **Confirm Scam & Hide** (`POST /v1/admin/reports/{id}/resolve` with `resolution: "opportunity_hidden"`). This permanently sets `verification_status='rejected'`, cancels scheduled future reminders, deletes recommendations, preserves audit logs & users' existing history, and notifies reporters.
   - **If source compromises quality:** Disable the originating source (`enabled: false`).
   - **If false alarm / accurate:** Click **Dismiss Report** (`POST /v1/admin/reports/{id}/dismiss`) to clear temporary warnings.
5. **Verification:** Scam listing returns `404` on `GET /v1/opportunities/{id}` and stays excluded from `/v1/opportunities` feed and match lists.
6. **Escalation Criteria:** Coordinated spam attacks or malicious links persisting from an automated ingestion feed.

---

## 12. Database Migration Failure (`alembic upgrade head`)

1. **Symptoms:** `alembic upgrade head` fails mid-run, deployment aborts, or `alembic check` detects schema drift.
2. **Initial Checks:** Inspect exact PostgreSQL error and current revision (`alembic current`) via `DATABASE_DIRECT_URL` (unpooled — **never** run migrations through `-pooler` endpoints!).
3. **Diagnostic Commands:**
   ```bash
   cd backend
   DATABASE_DIRECT_URL="<direct-url>" alembic current
   DATABASE_DIRECT_URL="<direct-url>" alembic history --verbose | head -n 20
   ```
4. **Safe Recovery Steps:**
   - Neon PostgreSQL supports transactional DDL for standard Alembic revisions, so failed single revisions roll back automatically.
   - Never force-stamp `alembic_version` without confirming exact schema match.
   - Fix the migration script in git, validate on a clean Neon **preview/recovery branch** (`upgrade -> check -> downgrade -> upgrade`), and if production data was altered before failure, recover from PITR per [BACKUP_RESTORE.md](BACKUP_RESTORE.md).
5. **Verification:** `alembic current` shows expected head AND `alembic check` prints `No new upgrade operations detected.`
6. **Escalation Criteria:** Partial non-transactional state change leaving schema and `alembic_version` misaligned.

---

## 13. Failed Deployment & Rollback

1. **Symptoms:** New release fails health checks (`/healthz` / `/readyz`), crashes frontend bundle, or introduces severe API regressions.
2. **Initial Checks:** Check deployment logs (backend image / Cloudflare Pages or Vercel frontend build), verify whether a new Alembic migration ran.
3. **Diagnostic Commands:**
   ```bash
   curl -fsS https://<api-host>/healthz
   curl -fsS https://<api-host>/readyz
   ```
4. **Safe Recovery Steps:**
   1. Roll back backend container/service to the previous known-good git commit / image digest.
   2. Roll back frontend static deployment to previous deployment snapshot in host dashboard.
   3. If a migration ran and the old code is incompatible with the new schema, validate `alembic downgrade -1` first on a recovery/staging branch — or follow [BACKUP_RESTORE.md](BACKUP_RESTORE.md) PITR restoration if destructive DDL ran.
5. **Verification:** `/healthz`, `/readyz`, login, feed load, and `celery inspect ping` succeed against the rolled-back build.
6. **Escalation Criteria:** Irreversible forward migration requires PITR branch cutover.
