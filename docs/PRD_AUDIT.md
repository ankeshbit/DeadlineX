# DeadlineX — PRD Audit

**Audited document:** `prd.md` (Version 1.0, 2,687 lines)
**Audit scope:** Complete specification including features, state machines, database schema, API contracts, background processing, security, testing, roadmap, and infrastructure.

---

## 1. Executive Assessment

The PRD is unusually thorough and coherent for an MVP specification. The core architecture (FastAPI + SQLAlchemy 2.0 sync + psycopg 3 + Neon Postgres + Firebase Auth + Celery/Redis + React/TS/Vite) is internally compatible, the security posture is strong, and the "trust over volume" principle is consistently applied.

However, the audit identified **14 contradictions, ambiguities, and missing specifications** that would cause bugs, schema mismatches, or blocked work if left unresolved before Phase 1.

---

## 2. Contradictions & Ambiguities Resolved

### Issue 1: Firebase Email Verification & Onboarding Flow
- **PRD Conflict:**
  - Flow §10.1 places `"Verify email prompt"` *before* `POST /v1/auth/sync` and the onboarding wizard.
  - §7.1 `FR-AUTH-2` states unverified email/password users *"may browse but MUST NOT receive email notifications or access onboarding-gated features until verified."*
  - §15.4 explicitly states: *"Email/password users with `email_verified=false` can browse and onboard but cannot report, submit, or receive emails."*
  - §14.2 marks `/v1/me/profile`, `/v1/me/saved`, `/v1/me/applications`, and `/v1/me/reminders` as `User` (not `Verified`), and only `/report` and `/opportunity-submissions` as `Verified`.
- **Additional Gap (`user_profiles` creation):**
  - `user_profiles.full_name` is `NOT NULL` (§12.2), yet `POST /v1/auth/sync` runs *before* onboarding step 1, and `PATCH /v1/me/profile` example (§14.3) updates `{degree, branch, current_year, graduation_year}` expecting `full_name` to already exist. Meanwhile `GET /v1/me/settings` reads `timezone` and `reminder_defaults` from `user_profiles`.
- **Resolution:**
  1. Allow email/password users with `email_verified = false` to complete `POST /v1/auth/sync`, complete the 4-step onboarding wizard, browse, save, track, and create reminders (`User` auth level), matching §15.4 and §14.2.
  2. Enforce `require_verified` (`email_verified == true`) strictly on: email notification delivery, `POST /v1/opportunities/{id}/report`, and (in P1) `POST /v1/opportunity-submissions`.
  3. Show a persistent non-blocking banner in the app when `email_verified == false` with **"Resend verification email"** and **"I've verified — refresh"** (which calls `user.reload()`, `user.getIdToken(true)`, and `POST /v1/auth/sync`).
  4. Make `user_profiles.full_name` nullable (`TEXT NULL` with `CHECK (full_name IS NULL OR char_length(full_name) BETWEEN 1 AND 120)`) and initialize the `user_profiles` row automatically inside `POST /v1/auth/sync` (pre-populating `full_name` from the Firebase `name` claim when available, e.g., Google Sign-In). `onboarding_completed_at` is set when all 5 required fields (`full_name`, `degree`, `branch`, `current_year`, `graduation_year`) are populated.

---

### Issue 2: Opportunity Verification, Reporting, Expiration, and Archiving Lifecycle
- **PRD Conflict:**
  1. **Archived state vs column:** §9.5 state diagram depicts `archived` as a state in `verification_status`, while §12.2 schema defines `verification_status CHECK in ('pending_verification','verified','rejected','expired','reported')` and models archiving via a separate `archived_at TIMESTAMPTZ` column.
  2. **Reported listing visibility:** §9.5 line 517 first states *"Only verified (and not past deadline) listings are public"*, then immediately states *"A reported listing stays visible with a 'Reported — under review' badge unless the report reason is fraud/scam, in which case it is hidden immediately pending review."* §14.2 also says *"Public endpoints only return verified, non-archived, non-expired items."*
  3. **Undefined report threshold:** §9.5 refers to `"user report threshold"` without a number, and refers to `"fraud/scam"` whereas the schema enum is `'scam'`.
  4. **Report resolution path:** §9.5 only shows `reported --> verified` (dismiss) and `reported --> rejected` (confirm). If a user reports `wrong_deadline` and the admin confirms and fixes the deadline, the listing should return to `verified`, not `rejected`.
  5. **User tracker / saved access to expired items:** If `GET /v1/opportunities/{id}` strictly hides `expired` items with 404, clicking an expired item from a student's Tracker or Calendar breaks.
- **Resolution:**
  1. Keep `archived_at TIMESTAMPTZ` orthogonal to `verification_status` (as in §12.2). Any item with `archived_at IS NOT NULL` is excluded from public feeds, detail pages, reminders, and expiry jobs. Admins may archive from `pending_verification`, `verified`, `rejected`, or `expired`.
  2. Report thresholds:
     - Any `scam` report (threshold = 1 verified user) immediately sets `verification_status = 'reported'` and hides the listing from public discovery/detail.
     - Non-scam reports (`expired`, `wrong_deadline`, `broken_link`, `duplicate`, `other`): 1 report immediately opens an `opportunity_reports` record in the admin queue; `>= 2` distinct reporters sets `verification_status = 'reported'` while remaining visible in public feeds with a `"Reported — under review"` badge.
  3. Public feed query (`GET /v1/opportunities`) filters: `archived_at IS NULL AND (deadline_at IS NULL OR deadline_at > now()) AND (verification_status = 'verified' OR (verification_status = 'reported' AND NOT EXISTS (open scam report)))`.
  4. Public detail query (`GET /v1/opportunities/{id}`) returns `verified`, non-scam `reported`, AND `expired` (non-archived) items (showing an `"Expired"` banner when past deadline) so Tracker/Calendar/shared links do not 404.
  5. On report confirmation, admin can choose: `reject`, `expire`, or `edit_and_verify` (updates fields, logs diff, sets `verified`).

---

### Issue 3: Date-Only Deadlines vs Exact Timestamps & Timezone Handling
- **PRD Ambiguity / Risk:**
  - Date-only deadlines (`deadline_has_time = false`) are stored as `23:59:59` in `Asia/Kolkata` (`18:29:59 UTC`).
  - §7.10 and §16.3 specify day-of reminders (`offset_minutes = 0`) fire at `09:00` in the user's timezone, whereas `7d/3d/1d` compute `deadline_at - offset`.
  - **Problem 1:** For a date-only deadline (`23:59:59 IST`), `deadline_at - 1 day` is `23:59:59 IST` the night before (nearly midnight!), which is poor UX for students.
  - **Problem 2:** For an exact-time deadline (`deadline_has_time = true`) occurring before `09:00` user-local (e.g., `08:00 IST`), a `09:00` day-of reminder would fire *after* the deadline!
  - **Problem 3:** Displaying `2026-12-20T18:29:59Z` converted to `Asia/Tokyo` (`UTC+9`) shifts the calendar date to `2026-12-21`, whereas `deadline_has_time = false` means the date is a date-only deadline in IST.
- **Resolution (Flagged for Owner Confirmation — see `DECISIONS.md`):**
  1. Store `deadline_at` in UTC; when `deadline_has_time = false`, store `23:59:59 Asia/Kolkata`.
  2. Display: when `deadline_has_time = false`, render the canonical `Asia/Kolkata` date (e.g., `"20 Dec 2026 (EOD IST)"`) so dates never shift unexpectedly across timezones, while computing `days_remaining` from exact `deadline_at - now()`. When `deadline_has_time = true`, render date + time in `user_profiles.timezone`.
  3. Reminder `fire_at` computation:
     - `offset_minutes == 0` (day-of): `09:00:00` in `user_tz` on the deadline's local date. If `deadline_has_time = true` and `09:00` user-local `>= deadline_at`, shift to `deadline_at - 2 hours` (and skip if `< now()`).
     - `offset_minutes > 0` with `deadline_has_time = false` and `offset_minutes % 1440 == 0` (whole-day defaults like `7d`, `3d`, `1d`): fire at `09:00:00` in `user_tz` on `(deadline_local_date - N days)` instead of `23:59:59`.
     - Exact-time deadlines or custom minute offsets: `deadline_at - timedelta(minutes=offset_minutes)`.
  4. Calendar endpoint `GET /v1/me/calendar?from=YYYY-MM-DD&to=YYYY-MM-DD`: interpret `from 00:00:00` and `to 23:59:59` in the user's `timezone` before converting to UTC.

---

### Issue 4: Reminder Scheduling & Notification Delivery Guarantees
- **PRD Gaps / Contradictions:**
  1. §16.3 Task 15 specifies deferring email on provider quota exhaustion as `status = 'skipped_quota'`, but §12.2 `notifications.status` CHECK constraint only permits `('pending','sent','failed','skipped')`.
  2. Task 15 specifies exponential retry delays (`1 min, 5 min, 30 min, 3 h`, max 5 attempts), but `notifications` lacks a `next_retry_at` column to enforce backoff intervals when `retry_failed_notifications` runs every 15 min.
  3. Without a `'sending'` lock/transition, `dispatch_due_reminders` (1 min) and `send_pending_notifications` (5 min) could enqueue duplicate `send_email` jobs for the same `'pending'` row.
  4. §9.7 uses `sha1` for `dedupe_key`; `sha256` avoids security-linter (`bandit`) warnings.
  5. Default `notification_preferences` when no rows exist for a user are unspecified.
  6. Unsave vs Untrack reminder lifecycle: unsaving should NOT cancel reminders if the user still has an active `application` row.
- **Resolution:**
  1. Extend `notifications.status` CHECK constraint to `('pending','sending','sent','failed','skipped','skipped_quota')`, and add `next_retry_at TIMESTAMPTZ` and `provider_message_id TEXT`.
  2. Use an atomic DB claim (`UPDATE notifications SET status='sending', attempts=attempts+1 WHERE id=:id AND status IN ('pending','failed','skipped_quota') AND (next_retry_at IS NULL OR next_retry_at <= now()) RETURNING *`) committed *before* invoking `EmailProvider.send()`.
  3. Always enqueue Celery `send_email` *after* `db.commit()` in `dispatch_due_reminders`.
  4. Mark `in_app` notifications `status='sent', sent_at=now()` at creation time.
  5. Default preferences when absent: `deadline_reminder` and `deadline_changed` enabled for both `in_app` and `email`; `application_reminder` enabled for `in_app`; `system` enabled for `in_app`.
  6. Unsaving cancels scheduled reminders only when no active `applications` row exists (or `applications.status` is terminal: `applied`, `selected`, `rejected`, `expired`).

---

### Issue 5: Account Deletion, Foreign Keys, and Audit-Log Retention
- **PRD Conflict:**
  - §17.4 simultaneously says *"Deleted immediately on account deletion (hard delete via cascade), after a 7-day optional grace period..."*, while §14.2 (`DELETE /v1/me -> 204`) and §18.3 E2E #6 expect immediate deletion.
  - §12.2 says `audit_logs.actor_user_id FK SET NULL` AND *"The app DB role has INSERT/SELECT only on this table (no UPDATE/DELETE grants)."* If an app attempts to enforce immutability with a `BEFORE UPDATE` trigger, Postgres will fail `DELETE FROM users` when `ON DELETE SET NULL` attempts to update `audit_logs`.
- **Resolution:**
  1. Implement **immediate hard delete** in MVP (no 7-day grace period; matches AC-19).
  2. Execution order for `DELETE /v1/me`:
     - Verify Firebase token with `check_revoked=True` and body `{"confirm": "DELETE"}`.
     - Revoke Firebase refresh tokens (`revoke_refresh_tokens`).
     - In a DB transaction: insert `account_deleted` entry in `audit_logs` (`actor_user_id=NULL`, `entity_type='user'`, `entity_id=user.id`, zero PII in `before`/`after`), then `DELETE FROM users WHERE id = :id` (cascading `user_profiles`, `user_skills`, `saved_opportunities`, `applications`, `reminders`, `notifications`, `notification_preferences`, `user_opportunity_matches`, `events`; nullifying `actor_user_id`, `reporter_id`, `submitted_by`, `created_by`, `updated_by`).
     - Call Firebase `delete_user(firebase_uid)` (treat `UserNotFoundError` as success; log critical alert if Firebase fails so ops can retry, while local data is already erased and tokens revoked).
  3. Do NOT put a `BEFORE UPDATE` trigger on `audit_logs` that blocks `SET NULL`; enforce immutability via DB role privileges (`REVOKE UPDATE, DELETE ON audit_logs FROM app_rw`).

---

### Issue 6: Compute-on-Read vs Persisted Eligibility Matching
- **PRD Conflict:**
  - §9.3 states *"Compute on read for the feed (cheap pure functions, 20 items per page) and persist to `user_opportunity_matches`... Recompute when the user profile changes or an opportunity is published/edited."*
  - §22 states *"user_opportunity_matches persistence: compute-on-read is enough at 100 users; persist only when notifications for new matches ship (P1). The table is created now, populated lazily."*
  - **Why this matters:** `GET /v1/opportunities` supports `sort=relevance` (tier + score + deadline), `eligibility[]=...` filter, and **keyset cursor pagination** (`LIMIT 20`). True SQL keyset pagination + eligibility filtering cannot work if scores only exist in Python after fetching 20 rows!
- **Resolution:**
  - Persist `user_opportunity_matches` starting in **Phase 1** using the pure `app/matching/engine.py` module:
    - Recompute synchronously on profile save (`PATCH /v1/me/profile`, `PUT /v1/me/skills`) and on opportunity publish/edit (fast for MVP scale: 1,000 items takes < 20 ms in Python + single bulk upsert).
    - In Phase 3, offload large fan-outs (`match_opportunity`, `match_user`) to Celery `default` queue.
    - If a user's `profile_version` is newer than stored matches (or rows are missing), fall back lazily or compute before query so `GET /v1/opportunities` can execute true SQL keyset pagination over `LEFT JOIN user_opportunity_matches`.

---

### Issue 7: P0 / P1 / P2 Feature Classification Consistency
- **Inconsistencies found:**
  1. **Deadline change:** Admin-initiated deadline edit rescheduling/notifications is **P0** (AC-13); automated periodic upstream re-checking (`recheck_upcoming_deadlines`) is **P1**.
  2. **User submissions (`opportunity_submissions`):** Table is in baseline schema (§12.2), but UI and API endpoints (`POST /v1/opportunity-submissions`, `/v1/admin/submissions`) are **P1** (§22, US-20).
  3. **PDF & OCR extraction:** Both PDF extraction (Task 5) and OCR (Task 6) are **P1** (§22 explicitly cuts both from MVP). Avoid PyMuPDF (AGPL) completely in MVP.
  4. **Notifications:** `weekly_digest`, `new_matching_opportunity`, `telegram` channel, and `quiet_hours` are **P1** (§22); schema constraints keep their names for forward compatibility.
  5. **HTML connectors:** MVP builds `rss_generic`, `json_api_generic`, `html_selector` (1–2 permitted HTML sources) + `manual_admin`, yielding 3–6 total sources.
  6. **Dark mode:** Included in MVP via CSS variables and settings toggle (per §11.1, §22, AC-21).
  7. **Basic analytics & eligibility feedback:** Include `events` table in baseline schema; implement basic counts (`GET /v1/admin/analytics`) and `"Was this wrong?"` feedback event in Phase 4; defer cohort/funnel analytics to P1.

---

### Issue 8: Ingestion, Canonical URL Uniqueness, and SSRF Pinning
- **Gaps found:**
  1. **Partial unique index on `canonical_url`:** §12.2 specifies `WHERE archived_at IS NULL AND duplicate_of_id IS NULL`. If an opportunity is `rejected`, that partial index would block re-ingesting or manually re-creating a legitimate listing at the same URL later. **Fix:** Add `AND verification_status <> 'rejected'` to the partial unique index.
  2. **Manual opportunity `source_url`:** `source_url` is `NOT NULL`. For admin-created `manual` opportunities, if `source_url` is omitted, default `source_url = application_url` (or require it in the admin form).
  3. **`schedule_due_sources` polling failing sources:** Selecting `now() - last_success_at >= interval` would re-try a failing source every 15 minutes instead of respecting its interval. **Fix:** Compare against `COALESCE(GREATEST(last_success_at, last_failure_at), to_timestamp(0))`.
  4. **SSRF IP pinning with HTTPS:** Directly replacing the URL host with an IP breaks TLS certificate validation and SNI. **Fix:** Resolve DNS first via `socket.getaddrinfo`, validate every returned IP against private/loopback/link-local/CGNAT/reserved ranges, connect using a custom `httpx`/`httpcore` socket/resolver hook (or `trust_env=False`, disabled auto-redirects, and custom `AsyncHTTPTransport`/`HTTPTransport` DNS override) so TLS SNI stays intact while DNS rebinding is impossible.
  5. **Missing `updated_at` / `created_at` on shorthand tables & `events` table:** Ensure every table in baseline migration explicitly includes `created_at` (and `updated_at` where mutable), plus `events` table (`id`, `user_id FK CASCADE`, `name`, `properties JSONB`, `created_at`) and `user_profiles.profile_version INT NOT NULL DEFAULT 1` (referenced in `user_opportunity_matches`!).

---

### Issue 9: Phase Mapping Alignment (4 Prompt Phases vs 10 PRD Phases)
- **Observation:** The prompt structures implementation into 4 high-level phases (Foundation & Core, Opportunity Automation, Deadlines & Notifications, Launch Readiness), whereas PRD §23 uses 10 granular phases. Furthermore, the prompt places Account Deletion in Phase 4, whereas PRD §23 placed it in Phase 2.
- **Resolution:** Follow the prompt's **4-Phase roadmap** as the authoritative execution plan, mapping all 10 PRD §23 sub-phases cleanly into those 4 phases, with `DELETE /v1/me` and `GET /v1/me/export` built and verified in Phase 4.

---

## 3. Top Implementation Risks

| Risk | Severity | Mitigation |
|---|---|---|
| **Always-on worker constraint on free tier** (Beat sleeps on free web hosts) | High | Use Docker Compose locally; for alpha deployment, document supervisor/combined container + uptime ping + dead-man's switch (`heartbeat`), and treat a ~$5–15/mo always-on worker VM as the first required paid upgrade before public launch. |
| **Neon PgBouncer + psycopg 3 prepared statement errors** | High | Set `prepare_threshold=None` on pooled engine; use direct non-pooled URL solely for Alembic migrations. Test against Neon early. |
| **Supply quality & admin curation bottleneck** | High | Keep Phase 1 admin create/publish ergonomic; prioritize 3–6 high-signal RSS/API sources in Phase 2 with confidence sorting. |
| **Email deliverability (SPF/DKIM/DMARC)** | High | Use Mailpit in local dev behind `EmailProvider` protocol; require verified sending domain + Resend/SMTP before enabling production emails. |
| **SSRF / hostile scraped content** | High | Strict DNS/IP validation on all hops in worker-only fetcher; store plain text only; React escaping; strict CSP headers. |
