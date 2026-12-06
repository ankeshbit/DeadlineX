# DeadlineX — Operational Monitoring & Health Checklist (`P4-05`)

Zero-cost daily/pre-beta operator checklist using DeadlineX's built-in endpoints, structured JSON logs, PostgreSQL/Redis checks, Celery CLI inspection, and `/admin/*` consoles.

---

## 1. Automated Liveness & Readiness

| Check | Endpoint / Command | Expected Result |
|---|---|---|
| API Liveness | `GET /healthz` | `200 {"status":"ok","service":"deadlinex-api",...}` |
| Dependency Readiness | `GET /readyz` | `200 {"status":"ready","checks":{"postgres":"ok","redis":"ok"}}` |
| Security Headers | `curl -I <api>/v1/me` | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Cache-Control: no-store` |

---

## 2. Backend Structured Logs & Request Tracing

- Logs emit JSON containing `timestamp`, `level`, `logger`, `message`, and `request_id` (validated `X-Request-ID`, max 64 safe chars; regenerated cleanly if malformed).
- **Daily Log Sweep:**
  ```bash
  docker compose logs --since=24h backend worker beat | grep -E "\"level\": \"(ERROR|WARNING)\""
  ```
- Confirm zero secrets, Firebase tokens, database passwords, or email message bodies appear in application logs.

---

## 3. Celery Worker & Single-Beat Health

| Check | Command | Healthy Signal |
|---|---|---|
| Worker ping | `docker compose exec -T worker celery -A app.workers.celery_app:celery_app inspect ping` | `OK pong` (`1 node online` or active count) |
| Registered tasks | `docker compose exec -T worker celery -A app.workers.celery_app:celery_app inspect registered` | Includes `fire_due`, `dispatch_pending_emails`, `expire_due`, `poll_due_sources`, `recover_stale_state` |
| Queue backlogs | `docker compose exec -T redis redis-cli LLEN notify` / `LLEN ingest` / `LLEN default` | Near `0` when workers are healthy |
| Single Beat | `docker compose ps beat` / hosting dashboard | **Strictly 1** Beat instance running with recent tick logs |

---

## 4. Database, Email Retries & Ingestion Health (No Paid APM Needed)

- **Admin Analytics & Health UI (`/admin/analytics`):** Inspect current user/opportunity totals, open moderation reports (`open_scam_reports_count`), failing ingestion sources (`consecutive_failures > 0`), and recent run statuses.
- **Database Diagnostic Queries (read-only):**
  ```sql
  -- 1. Failed / retrying email notifications
  SELECT status, COUNT(*) AS count
  FROM notifications
  WHERE channel = 'email' AND status IN ('pending', 'sending', 'failed', 'skipped_quota')
  GROUP BY status;

  -- 2. Stale scheduled reminders overdue > 10 minutes (worker/Beat warning sign)
  SELECT COUNT(*) AS overdue_reminders
  FROM reminders
  WHERE status = 'scheduled' AND fire_at < NOW() - INTERVAL '10 minutes';

  -- 3. Active failing ingestion sources
  SELECT id, name, consecutive_failures, last_failure_at
  FROM opportunity_sources
  WHERE consecutive_failures > 0
  ORDER BY consecutive_failures DESC;

  -- 4. Open scam/high-priority user reports
  SELECT status, COUNT(*)
  FROM opportunity_reports
  WHERE status IN ('open', 'under_review')
  GROUP BY status;
  ```
- **Uptime Pinging (Recommended External Setup):** Configure any free uptime monitor (e.g., UptimeRobot / Better Stack free tier) on `GET https://<api-host>/readyz` every 5 minutes to catch Postgres, Redis, or backend outages immediately.
