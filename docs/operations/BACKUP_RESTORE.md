# DeadlineX — Database & Redis Backup and Restore Runbook (`P4-05`)

> **Scope:** Operational recovery procedures for Neon PostgreSQL and Redis for DeadlineX invite-only beta and production operations.  
> **Safety Rule:** Never run destructive restore, downgrade, or wipe commands directly against the active production primary branch or database.

---

## 1. Neon PostgreSQL Capabilities & Prerequisites

- **Managed Storage Engine:** DeadlineX stores all authoritative state (`users`, `user_profiles`, `opportunities`, `saved_opportunities`, `applications`, `application_status_history`, `reminders`, `notifications`, `opportunity_sources`, `opportunity_source_runs`, `opportunity_reports`, `audit_logs`, `events`) in Neon PostgreSQL.
- **Neon Capabilities Used:**
  - Copy-on-write **database branches** for non-destructive staging/recovery testing.
  - **Point-in-Time Restore (PITR) / Snapshots** within the account's active plan retention window.
- **Items You MUST Confirm in Your Actual Neon Console Before Launch:**
  1. Exact PITR / restore history window and snapshot retention limits for the active Neon billing tier (do not assume Free/Launch/Scale quotas without checking **Project Settings → Restore**).
  2. Exact Neon Project ID, production branch name (`main` / `production`), pooled endpoint hostname (`-pooler.`), and direct unpooled endpoint hostname (required for `DATABASE_DIRECT_URL` / Alembic migrations).
  3. Storage of read/write vs migration credentials in hosting secret vaults (`Render` / secret manager), never committed to git.

---

## 2. Identifying Project & Branch Safely

Before performing any recovery operation:

1. Open the Neon Console (or authenticated `neon` CLI in a read-only operator session) and confirm:
   - Project name / ID (matching the hosted backend's `DATABASE_URL` project).
   - Target branch (e.g. `production` or `main`).
   - Exact UTC timestamp immediately **before** accidental deletion, bad migration, or corruption (`T_restore`), plus the current `alembic_version` recorded on the broken branch if reachable.
2. Pause automated writers first so ongoing jobs do not worsen drift:
   - Stop or scale down the Celery `beat` scheduler and `worker` process before switchover.
   - Optionally disable affected ingestion sources (`PATCH /v1/admin/sources/{id}` -> `enabled: false`).

---

## 3. Isolated Recovery Workflow (Never Restore In-Place First)

1. **Create an Isolated Recovery Branch / Snapshot Restore:**
   - In Neon Console: **Branches → Create Branch → From time / PITR (`T_restore`)** named e.g. `recovery-YYYYMMDD-HHMM`.
   - Record both endpoints for the new recovery branch:
     - Pooled URL -> `RECOVERY_DATABASE_URL`
     - Direct (unpooled) URL -> `RECOVERY_DATABASE_DIRECT_URL`
2. **Validate Schema & Alembic State on the Recovery Branch:**
   ```bash
   cd backend
   DATABASE_URL="$RECOVERY_DATABASE_URL" \
   DATABASE_DIRECT_URL="$RECOVERY_DATABASE_DIRECT_URL" \
   alembic current
   ```
   - Confirm `alembic current` matches the expected deployed code version (`0006_p4_01_reporting` or later).
   - If the incident was caused by a failed migration after `T_restore` and you are deploying a fixed migration/code revision:
     ```bash
     DATABASE_URL="$RECOVERY_DATABASE_URL" \
     DATABASE_DIRECT_URL="$RECOVERY_DATABASE_DIRECT_URL" \
     alembic upgrade head
     DATABASE_URL="$RECOVERY_DATABASE_URL" \
     DATABASE_DIRECT_URL="$RECOVERY_DATABASE_DIRECT_URL" \
     alembic check
     ```
3. **Validate Data Integrity (Read-Only Queries on Recovery Branch):**
   Run read-only spot checks via `psql "$RECOVERY_DATABASE_DIRECT_URL"`:
   ```sql
   SELECT COUNT(*) AS users_count FROM users;
   SELECT verification_status, COUNT(*) FROM opportunities GROUP BY 1 ORDER BY 1;
   SELECT status, COUNT(*) FROM reminders GROUP BY 1 ORDER BY 1;
   SELECT action, COUNT(*) FROM audit_logs GROUP BY 1 ORDER BY 2 DESC LIMIT 10;
   SELECT version_num FROM alembic_version;
   ```
   Also test booting a temporary staging backend instance or running `GET /v1/admin/analytics/overview` against `recovery-*` before touching production traffic.
4. **Cut Over Application Only After Validation:**
   - Put the production API in brief maintenance mode (or stop API + worker + Beat instances).
   - Either:
     - **Option A (Recommended):** Promote/repoint `DATABASE_URL` and `DATABASE_DIRECT_URL` in hosting secret settings to the validated Neon recovery branch endpoints (preserving the old broken branch intact as forensic evidence for 24–72 hours before deleting it), **OR**
     - **Option B:** Use Neon branch restore only if an explicit snapshot of the pre-restore state was already saved first.
   - Start **one** API instance and verify:
     ```bash
     curl -fsS https://<api-host>/healthz
     curl -fsS https://<api-host>/readyz
     ```
   - Restart **one** `worker` and **strictly one** `beat` instance.

---

## 4. Rollback & Data-Loss Considerations

- **Rollback:** If cutover (`Option A`) surfaces regressions immediately after switchover, repoint `DATABASE_URL` / `DATABASE_DIRECT_URL` back to the preserved prior Neon branch (and deploy the matching container tag) and restart services.
- **RPO / Data Loss Window:** Events occurring between `T_restore` and emergency stop (new sign-ups, saved opportunities, application status updates, newly fired email logs) are not present on the earlier PITR timestamp.
  - Because Firebase Authentication owns user login identities independently of Neon, users who signed up *after* `T_restore` will recreate cleanly on their next `POST /v1/auth/sync`, though their post-`T_restore` profile edits/saves are lost.
  - Users who called `DELETE /v1/me` after `T_restore` already had their Firebase account deleted, so restored DB rows for those users remain unreachable/orphanable — inspect `audit_logs` (`action = 'account_deleted'`) before cutover and remove any post-`T_restore` deleted user rows if needed for DPDP compliance.

---

## 5. Redis Recovery Expectations & Worker Restart

- **Role of Redis:** Redis is an **ephemeral** cache, rate-limit counter store, Celery task broker (`notify`, `default`, `ingest`), and short-lived scheduler lease store (`scheduler:lease:*`). **PostgreSQL holds the source of truth** for reminders (`reminders.status`), email delivery state (`notifications.status`, `dedupe_key`), and source run state (`opportunity_source_runs`).
- **What Can Be Lost on Redis Restart/Flush:**
  1. In-flight Celery queued messages not yet started (note: `task_acks_late=True` re-queues aborted worker tasks when Redis stays up, while a full Redis flush drops unstarted queued messages).
  2. Active fixed-window rate-limit counters (`deadlinex:rl:*`) — windows reset early cleanly without error.
  3. Temporary scheduler leases (`scheduler:lease:*`) and source locks (`ingestion:source_lock:*`).
- **Recovery After Redis Outage or Flush:**
  1. Verify Redis responds: `redis-cli -u "$REDIS_URL" ping` (`PONG`) and verify `/readyz` reports `"redis":"ok"`.
  2. Inspect hung DB states safely by triggering recovery (or waiting `CELERY_BEAT_RECOVERY_SECONDS` = `300s`):
     - `deadlinex.maintenance.recover_stale_state` resets `'sending'` notifications older than `900s` back to `'failed'` (with retry) and timed-out `'running'` ingestion runs older than `1200s` safely.
     - `deadlinex.reminders.fire_due` re-evaluates any remaining `status = 'scheduled'` due reminders cleanly (`FOR UPDATE SKIP LOCKED` + `dedupe_key` idempotency).
  3. Restart worker (`celery -A app.workers.celery_app:celery_app worker -Q notify,default,ingest --concurrency=2`) and **strictly one** Beat process (`celery -A app.workers.celery_app:celery_app beat --schedule=/tmp/celerybeat-schedule`).
  4. Verify worker connectivity and task registration:
     ```bash
     celery -A app.workers.celery_app:celery_app inspect ping
     celery -A app.workers.celery_app:celery_app inspect registered
     ```
