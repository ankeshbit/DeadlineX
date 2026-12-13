# DeadlineX — Technical and Product Decisions

This log records all resolved ambiguities from `prd.md`, architectural defaults, and open decisions requiring owner confirmation.

---

## DEC-001: Unverified Email/Password Users May Browse & Onboard
- **Context:** PRD §10.1 shows email verification before `/auth/sync`, while §15.4 and §14.2 allow unverified users to onboard, save, and track, restricting only email notifications, reports, and submissions.
- **Decision:** Allow unverified users to call `/v1/auth/sync`, complete onboarding, browse, save, and track (`User` level). Gate `email_verified = true` (`require_verified`) on email delivery, listing reports, and (P1) submissions. Display an unobtrusive verification banner with resend + refresh controls.
- **Consequence:** Smooth activation flow without losing students before onboarding; email reminders do not fire until verified.

## DEC-002: Initialize `user_profiles` During `POST /v1/auth/sync`
- **Context:** `user_profiles` holds `timezone`, `reminder_defaults`, and `full_name`. If `user_profiles` didn't exist until onboarding finished, `/v1/me/settings` and `/v1/me/profile` would fail for new users.
- **Decision:** Make `user_profiles.full_name` nullable in DB (`CHECK (full_name IS NULL OR char_length(full_name) BETWEEN 1 AND 120)`) and upsert a `user_profiles` row atomically during `POST /v1/auth/sync` (pre-filling `full_name` from Firebase `name` claim if present). Onboarding completes (`onboarding_completed_at` set) only when all six required fields (`full_name`, `college`, `degree`, `branch`, `current_year`, and `graduation_year`) are populated.
- **Consequence:** Every authenticated user always has valid profile/settings rows from first login.

## DEC-003: Orthogonal `archived_at` + Explicit Reporting Thresholds
- **Context:** PRD §9.5 drew `archived` as a status while §12.2 modeled `archived_at TIMESTAMPTZ` separately; report visibility and thresholds were also ambiguous.
- **Decision:**
  - Keep `archived_at` as a timestamp column (`verification_status` stays in the 5-value enum). Any non-null `archived_at` hides the opportunity from public APIs and automated jobs.
  - Report thresholds: `1` verified `scam` report transitions `verification_status` to `'reported'` and hides the item immediately; `1` non-scam report opens an admin report item while staying `verified`; `>= 2` distinct non-scam open reports transitions `verification_status` to `'reported'` and stays visible with a `"Reported — under review"` badge.
  - `GET /v1/opportunities` (feed) returns non-archived, non-expired `verified` + non-scam `reported` items. `GET /v1/opportunities/{id}` also returns `expired` (non-archived) items with an expired indicator so Tracker/Calendar/shared links never 404.
- **Consequence:** Clean separation of archival vs verification history; scam listings are removed immediately without losing normal listings to single false reports.

## DEC-004: Date-Only Deadlines Display & Reminder Fire Time *(Approved)*
- **Context:** Date-only deadlines (`deadline_has_time = false`) are stored as `23:59:59 Asia/Kolkata` (`18:29:59 UTC`). Subtracting 1/3/7 days directly from `23:59:59 IST` would fire reminder emails at `23:59:59 IST` (midnight).
- **Decision (Approved):**
  1. When `deadline_has_time = false`, display the canonical `Asia/Kolkata` calendar date (e.g., `"20 Dec 2026 (EOD IST)"`) across all timezones while calculating `days_remaining` from exact `deadline_at - now()`.
  2. For date-only deadlines (`deadline_has_time = false`) and whole-day offsets (`offset_minutes % 1440 == 0`, including `0d`, `1d`, `3d`, `7d`), schedule `fire_at` at **`09:00` in the user's local timezone** on `(deadline_local_date - N days)`.
  3. For exact-time deadlines (`deadline_has_time = true`), compute `deadline_at - timedelta(minutes=offset_minutes)` for `offset > 0`, and `09:00` user-local for `offset == 0` (falling back to `deadline_at - 2 hours` if `deadline_at` is earlier than or equal to `09:00` user-local).
  4. Store and compare all timestamps consistently in UTC.
- **Consequence:** Students receive reminders at 09:00 local time instead of 11:59 PM; date-only listings never shift calendar day for users abroad.

## DEC-005: Atomic Claim & `next_retry_at` for Notification Delivery
- **Context:** PRD Task 15 requires exponential backoff (`1m, 5m, 30m, 3h`) and `skipped_quota` deferral, which were missing from the `notifications` table constraints and worker locking design.
- **Decision:** Add `'sending'` and `'skipped_quota'` to `notifications.status` CHECK constraint, plus `next_retry_at TIMESTAMPTZ` and `provider_message_id TEXT`. Workers atomically claim notifications via `UPDATE ... WHERE status IN ('pending','failed','skipped_quota') AND (next_retry_at IS NULL OR next_retry_at <= now())` before calling `EmailProvider`. Always enqueue `send_email` *after* `db.commit()`. Use `sha256` for `dedupe_key`.
- **Consequence:** Zero duplicate emails under concurrent Beat/worker runs, and DB connections are not held open during external SMTP/HTTP calls.

## DEC-006: Persisted `user_opportunity_matches` Starting in Phase 1
- **Context:** PRD §9.3 requires persisted matches for sorted feeds and notification targeting, while §22 suggested deferring persistence to P1. However, `GET /v1/opportunities?sort=relevance&eligibility=eligible` with keyset cursor pagination requires SQL-sortable scores.
- **Decision:** Persist `user_opportunity_matches` from Phase 1. Recompute synchronously on profile/skills update and opportunity publish while catalog/user counts are small; move large fan-out recomputations to Celery in Phase 3.
- **Consequence:** Fast SQL keyset pagination (< 50 ms) with exact eligibility filtering and no P1 schema/query rewrite.

## DEC-007: Immediate Hard Account Deletion & Audit Log Safety
- **Context:** PRD §17.4 mentioned both immediate hard delete and an optional 7-day grace period; `audit_logs` has `ON DELETE SET NULL` alongside an `INSERT/SELECT`-only app role.
- **Decision:** Perform immediate hard delete on `DELETE /v1/me` (revoke Firebase tokens → append PII-free `account_deleted` audit entry → delete `users` row cascading all owned tables including `events` → delete Firebase user). Enforce `audit_logs` immutability via PostgreSQL role privileges (`REVOKE UPDATE, DELETE`) rather than a `BEFORE UPDATE` trigger so `ON DELETE SET NULL` cascades cleanly.
- **Consequence:** Satisfies AC-19 and DPDP deletion expectations cleanly with zero orphaned PII.

## DEC-008: P0 vs P1 Boundary Enforcement
- **Decision:** Strictly keep in P1 (excluded from MVP phases 1–4): PDF text extraction (and PyMuPDF license gate), Tesseract OCR, automated periodic deadline-change recheck (`recheck_upcoming_deadlines`), user opportunity submissions API/UI (`opportunity_submissions` table created in baseline schema only), Telegram notifications, weekly digest emails, new-match push alerts, and quiet hours.
- **Kept in P0:** Admin-initiated deadline-change reminder rescheduling & notification (AC-13), basic admin analytics counts + `"Was this wrong?"` eligibility feedback event (`events` table), `rss_generic` + `json_api_generic` + `html_selector` (1–2 HTML sources) + `manual_admin`, dark mode via CSS variables.

## DEC-009: Open & Recently Approved Decisions
1. **Email Provider & Sending Domain (Needed in Phase 3):** Confirm **Resend** (free tier) vs **SMTP/Brevo** for alpha/production, and whether you have/will purchase a sending domain (~₹500–1,000/yr) for SPF/DKIM/DMARC. (Local dev uses **Mailpit** at `$0`.)
2. **Always-On Worker Hosting (Needed in Phase 4 Deployment):** Confirm target free-tier/alpha strategy for Celery Beat + Worker (e.g., single combined container + external healthcheck ping for alpha, vs small always-on VM ~$5–15/mo for launch).
3. **First 3–6 Discovery Sources (Needed in Phase 2):** Approve the specific initial Indian internship/hackathon/scholarship RSS feeds, public APIs, and 1–2 HTML pages whose `robots.txt` and Terms of Service permit indexing.
4. **Date-Only Reminder Fire Time (DEC-004):** *Approved* — whole-day offsets on date-only deadlines fire at `09:00` user-local, exact-time deadlines use `deadline_at - offset`, and day-of exact-time deadlines before `09:00` use the `deadline_at - 2h` fallback.
5. **Legal / Age Policy Wording (Needed in Phase 4 Launch):** Confirm `17+` vs `18+` age confirmation wording and grievance contact email for Privacy Policy & Terms (DPDP Act 2023 readiness).
6. **Admin Promotion Mechanism (Phase 1):** *Approved* — bootstrap the initial admin user via `python -m app.cli promote-admin <email>`, never via an HTTP endpoint.

## DEC-010: Keep `user_profiles.preferred_category_ids` as `UUID[]`
- **Context:** `UserProfile.preferred_category_ids` is stored as PostgreSQL `UUID[]` rather than a relational many-to-many join table (`user_preferred_categories`), which means PostgreSQL does not enforce a foreign-key constraint on array elements.
- **Decision:** Keep `preferred_category_ids UUID[]` per PRD §12.2 (`"denormalized for simplicity; validated in service"`). Do not introduce an extra join table in MVP.
- **Trade-off & Safeguards:** Categories are never hard-deleted (`opportunities.category_id` is `ON DELETE RESTRICT`; admins toggle `categories.is_active = false`). The profile service validates submitted UUIDs against active `categories` on write, and the matching engine ignores unknown or inactive category IDs on read. If reverse queries ("all users preferring category X") become necessary post-MVP, normalize into a join table in a dedicated migration.

## DEC-011: P1-07 Matching Scoring Weights, Migration `0002`, and Endpoint Consolidation
- **Context:** PRD §9.3 originally specified `35/20/15/15/10/5` weights referencing an unimplemented `opportunity.tags` column, while `user_opportunity_matches` lacked persisted `score_breakdown`, `missing_info`, `algorithm_version`, and `opportunity_version` columns. PRD §14.2 also listed `GET /v1/me/matches/{opportunity_id}` and `/v1/me/recommendations` rather than `GET /v1/me/matches`, `GET /v1/opportunities/{opportunity_id}/match`, and `POST /v1/me/matches/refresh`.
- **Decision:**
  1. Standardize matching score weights (`MATCHING_ALGORITHM_VERSION = "1.0.0"`) at **Skills (40)**, **Academic & profile relevance (25)**, **Category preference (15)**, **Location/work-mode preference (10)**, and **Completeness & freshness (10)** = **100**, aligning directly with existing PostgreSQL columns without fabricating positive points for missing opportunity fields or penalizing omitted optional student preferences.
  2. Extend `user_opportunity_matches` in reversible migration `0002_p1_07_matching` with `score_breakdown` (`JSONB`), `missing_info` (`JSONB`), `algorithm_version` (`TEXT`), `opportunity_version` (`INTEGER`), `ix_user_opportunity_matches_user_score`, and `ix_user_opportunity_matches_opportunity_id`.
  3. Expose `GET /v1/me/matches`, `POST /v1/me/matches/refresh` (rate-limited), `GET /v1/opportunities/{opportunity_id}/match`, and keep `GET /v1/me/matches/{opportunity_id}` as an equivalent student-scoped alias, while integrating `eligibility[]`, `min_score`, and keyset `sort=relevance` into `GET /v1/opportunities`.
- **Consequence:** Transparent, deterministic rule-based explanations are persisted in PostgreSQL, stale matches after profile/opportunity edits are detectable and refreshed synchronously in bounded batches (`200` rows/batch), and anonymous `GET /v1/opportunities?sort=relevance` falls back cleanly to `newest` (while anonymous `eligibility`/`min_score` filters require authentication).

## DEC-012: P1-08 Saved Opportunities & Application Tracker Separation, Migration `0003`, and Duplicate Conflict Semantics
- **Context:** While implementing P1-08 (`saved` and `applications`), two minor PRD ambiguities surfaced: (1) `application_status_history` lacked `actor_user_id` and `applications` lacked composite sort indexes `(user_id, updated_at DESC)` and `(user_id, applied_at DESC)`, (2) PRD §14.1/§14.2 conflicted on duplicate `POST /v1/me/applications` behavior (`200 existing` vs `409 conflict`), and (3) saved endpoints differed between `/v1/me/saved-opportunities` and `/v1/me/saved`.
- **Decision:**
  1. Keep `saved_opportunities` strictly separate from `applications`: bookmarking via `POST /v1/me/saved-opportunities/{opportunity_id}` is idempotent (`200`) and never creates an `applications` row, and tapping **Track Application** creates only the tracked application (without forcing a save or deleting applications when unsaved).
  2. Extend `application_status_history` in reversible migration `0003_p1_08_tracker` with `actor_user_id` (`UUID` FK `users.id ON DELETE SET NULL`, indexed) plus `ix_applications_user_updated` and `ix_applications_user_applied`. Initial creation records `from_status = NULL`, same-status updates or unrelated note/date/URL edits emit zero fake history rows, and `PATCH /v1/me/applications/{id}` acquires a `SELECT ... FOR UPDATE` row lock before computing transitions.
  3. Reject duplicate application creation on `(user_id, opportunity_id)` with `409 conflict` (`uq_applications_user_opp`), return `404 not_found` for cross-user or missing IDs, serve `/v1/me/saved-opportunities` as primary alongside `/v1/me/saved` aliases, and expose `GET /v1/me/tracker-summary` for dashboard counts and upcoming/recent lists without pre-computing notification/reminder queues.
- **Consequence:** Clear boundary between bookmarks and tracked applications, complete chronological transition provenance with actor attribution, race-safe updates and duplicate prevention, and zero premature Phase 3 reminder/calendar coupling.

## DEC-013: Retain Firebase Authentication for MVP and Defer Neon Managed Auth Migration Post-MVP
- **Context:** A read-only compatibility audit evaluated migrating from Firebase Authentication to Neon Managed Auth (Better Auth / `@neon/auth`). While Managed Auth provides native `neon_auth` storage and per-branch isolation, several blockers affect DeadlineX's standalone React + Vite SPA and FastAPI architecture: (1) Neon's official roadmap marks separated standalone frontend + backend deployments as "Coming soon" due to HTTP-only third-party cookie restrictions (including Safari ITP) requiring a shared-origin reverse proxy, (2) Managed Auth's 15-minute EdDSA JWTs are stateless and do not match DeadlineX's synchronous per-request revocation (`check_revoked=True`) without custom database session cutoff enforcement, (3) Managed Auth offers no offline local auth emulator comparable to the Docker Firebase Auth Emulator used in local development and CI, and (4) existing Firebase password hashes cannot transfer across auth providers.
- **Decision:** Keep the existing Firebase Authentication architecture (Firebase Client SDK, Firebase Admin SDK `check_revoked=True` verification, Docker Auth Emulator, and existing `users.firebase_uid` schema/migrations) as the sole authentication provider for MVP. Defer any migration to Neon Managed Auth for re-evaluation after the MVP launch once standalone FE/BE workflows and proxy/revocation strategies are prioritized.
- **Consequence:** Zero authentication regressions, full preservation of `check_revoked=True` enforcement, uninterrupted local emulator workflows, and uninterrupted Phase 1–4 delivery.

---

## DEC-008: Automated Ingestion Concurrency & Security Boundaries (P1-09)

- **Status:** Approved
- **Context:** DeadlineX does not yet run Celery workers (scheduled for Phase 3 `P3-01`), while P1-09 requires safe, idempotent, lock-protected opportunity discovery from RSS feeds, JSON APIs, and public HTML pages routed into the existing admin verification queue.
- **Decision:**
  1. Execute bounded ingestion runs synchronously from `POST /v1/admin/sources/{source_id}/run` inside `app/ingestion/pipeline.py`, protected by a non-blocking Redis lock (`ingestion:source_lock:{source_id}`, falling back to a process-local lock) and PostgreSQL partial unique index `uq_opportunity_source_runs_single_active`. Do not introduce an interim second job queue before `P3-01`.
  2. Enforce SSRF protections via fail-closed DNS pre-validation, IPv4/IPv6 non-public range checks, redirect re-validation, byte caps, timeouts, and `robots.txt` caching; document DNS-rebinding TOCTOU mitigation (socket IP pinning) as a future hardening step if untrusted arbitrary user-supplied URLs are introduced.
  3. Never invent missing required attributes (e.g., `organization`); stage incomplete-org candidates with `opportunity_id = NULL` on `opportunity_submissions` so admins must supply verified details before `admin_service` creates and publishes the opportunity. Keep Firebase Auth untouched.

---

## DEC-014: P1-10 Active-Only Default Reminder Uniqueness, Preferences Storage, and Worker Boundaries

- **Status:** Approved
- **Context:** While integrating P1-10 on top of the baseline `reminders` and `user_profiles` tables, three schema/runtime choices emerged: (1) the baseline `uq_reminders_default_user_opp_offset` index spanned all statuses (`scheduled`, `fired`, `cancelled`), which blocked creating a new scheduled reminder after an admin extended an opportunity's deadline while preserving historical `fired`/`cancelled` records; (2) users need explicit global (`reminders_enabled`) and source-scope (`remind_saved_opportunities`, `remind_tracked_applications`) toggles alongside channel preferences (`notification_preferences`) without rebuilding settings; (3) Celery workers remain deferred to P3-01 per plan.
- **Decision:**
  1. In reversible migration `0005_p1_10_reminders_preferences`, replace `uq_reminders_default_user_opp_offset` with active-only partial unique index `uq_reminders_active_default_user_opp_offset` (`WHERE kind = 'default' AND offset_minutes IS NOT NULL AND status = 'scheduled'`), retain existing status sets on `reminders` (`scheduled`/`fired`/`cancelled`/`skipped`) and `notifications` (`pending`/`sending`/`sent`/`failed`/`skipped`/`skipped_quota`), and record `source_type`, `schedule_reason`, `cancel_reason`, `cancelled_at`, and `fired_at` for auditability.
  2. Store `reminders_enabled`, `remind_saved_opportunities`, and `remind_tracked_applications` on `user_profiles` while keeping channel toggles in `notification_preferences`, exposing both via `/v1/me/reminders/preferences` and `/v1/me/settings`. Suppress future reminders when an application enters `rejected`, `expired`, or `selected`, and respect explicit `"Cancelled by user"` cancellations across subsequent reconciliations.
  3. Expose pure transaction-safe service entrypoints (`fire_due_reminders`, `dispatch_pending_email_notifications`, `expire_due_opportunities`) backed by `FOR UPDATE SKIP LOCKED` and pluggable `EmailProvider` (`smtp`/`resend`/`console`) so P3-01 Celery Beat/Workers invoke them directly without duplicating business logic or adding a second queue before P3-01.

---

## DEC-015: P4-01 Extended `opportunity_reports` Schema, Legacy Aliases, and Trust Threshold Semantics

- **Status:** Approved
- **Context:** The baseline `0001_initial_initial_schema` `opportunity_reports` table supported 6 reasons (`expired`, `wrong_deadline`, `broken_link`, `scam`, `duplicate`, `other`) and 3 statuses (`open`, `dismissed`, `confirmed`). P4-01 introduces more granular reporting categories (`fake_or_scam`, `expired_or_closed`, `incorrect_deadline`, `incorrect_eligibility`, `misleading_information`, `broken_application_link`, `duplicate_opportunity`, `suspicious_organization`, `other`), and an intermediate admin workflow status (`under_review`) plus `resolved` alongside `evidence_url`, `resolution`, `admin_notes`, and `assigned_admin_id`. Meanwhile, existing tests and baseline rows may still contain legacy aliases (`scam`, `expired`, `wrong_deadline`, `broken_link`, `duplicate`, `confirmed`).
- **Decision:**
  1. In reversible migration `0006_p4_01_reporting`, extend `opportunity_reports` rather than replacing it: add `evidence_url`, `resolution`, `admin_notes`, and `assigned_admin_id`, expand the CHECK constraints to accept both the canonical P4-01 reasons/statuses and legacy aliases (`scam`, `expired`, `wrong_deadline`, `broken_link`, `duplicate`, `confirmed`), and replace `uq_opportunity_reports_open_unique` with `uq_opportunity_reports_active_unique` (`(opportunity_id, reporter_id, reason)` `WHERE status IN ('open', 'under_review') AND reporter_id IS NOT NULL`). Because trust threshold evaluation counts distinct `reporter_id`s, multiple reasons from a single reporter cannot inflate the `>= 2` threshold.
  2. Centralize active scam/report visibility predicates in `opportunities.models.active_scam_report_exists_expr()`, `ACTIVE_REPORT_STATUSES`, and `SCAM_REPORT_REASONS` (`{'fake_or_scam', 'scam'}`), and apply DEC-003 deterministically under a row lock (`SELECT ... FOR UPDATE`): any active scam report (`fake_or_scam`/`scam`) immediately hides the listing (`verification_status='reported'`), `1` non-scam active report leaves a verified listing `verified` while queueing it for admin review, and `>= 2` distinct non-scam active reporters transition `verification_status` to `'reported'` while keeping it visible with a non-alarming `reported_warning` notice.
  3. On scam confirmation (`opportunity_hidden` or scam report confirmation), set `verification_status='rejected'`, cancel scheduled future reminders, remove `user_opportunity_matches` entries, preserve `saved_opportunities`, `applications`, `opportunity_verifications`, and `audit_logs`, and send a best-effort in-app `system` notification to reporters without failing moderation if notification delivery errors.
  4. Duplicate opportunity merge and Admin Categories CRUD remain tracked separately after P4-01 reporting/moderation.

---

## DEC-016: P4-03 Synchronous Versioned User Data Export (`GET /v1/me/export`)

- **Status:** Approved
- **Context:** PRD §14.2 and §17.4 require self-service JSON export of a student's own data via `GET /v1/me/export`. Considerations included whether to offload generation to Celery/S3 vs synchronous response, what notifications/reports fields are privacy-safe, and how missing optional profile values should serialize.
- **Decision:**
  1. Implement `GET /v1/me/export` synchronously inside `app/modules/users/export.py` returning a pretty-printed UTF-8 JSON attachment (`Content-Disposition: attachment; filename="deadlinex-data-export-YYYY-MM-DD.json"`, `Cache-Control: no-store`) adhering to `schema_version = "1.0.0"`, explicit UTC ISO 8601 timestamps, and explicit `null` values where optional database fields are unset (never inventing defaults for missing profile fields).
  2. Enforce strict database-level `user_id` ownership using bounded eager-loaded queries (zero N+1 queries and zero mutations to profiles, applications, reminders, or notifications), and append one minimal PII-free `audit_logs` record (`action="user.data_exported"`, `after={"schema_version": "1.0.0"}`).
  3. Exclude sensitive internals and third-party data: omit `firebase_uid`, tokens/secrets, email-channel diagnostic records (`last_error`, `provider_message_id`, `dedupe_key`), `applications.history.actor_user_id`, opportunity internal scoring/creator metadata, report moderation `admin_notes`/`assigned_admin_id`/`resolved_by`, and any other users' records. Protect the endpoint with Redis fixed-window rate limiting (`RATE_LIMIT_DATA_EXPORT_MAX_REQUESTS=5` per `3600` seconds).

---

## DEC-017: P4-02 Read-Side Audit Log Redaction, Overview Consolidation, and SQL Aggregation

- **Status:** Approved
- **Context:** PRD §14.2 listed `/v1/admin/audit-logs`, `/v1/admin/overview`, and `/v1/admin/analytics?from=&to=`, while `P4-02` specifies read-only redacted audit inspection (`/v1/admin/audit-logs`, `/v1/admin/audit-logs/{audit_id}`) and a combined SQL-aggregated overview (`/v1/admin/analytics/overview?date_from=&date_to=`) without adding unnecessary migrations or external analytics services.
- **Decision:**
  1. Reuse the existing append-only `audit_logs` table (`0001_initial_initial_schema`) with existing indexes (`ix_audit_logs_actor_created`, `ix_audit_logs_entity`) and expose strictly read-only `GET` endpoints (`PATCH`/`PUT`/`DELETE`/`POST` disallowed). Keep audit writers unchanged and apply recursive read-side redaction (`redact_audit_payload`) to mask secret keys, bearer tokens, URL credentials, and raw `ip`/`user_agent`/`email` fields (using masked actor labels `ab***@domain`).
  2. Consolidate platform KPIs, breakdown counts, ingestion source health/run outcomes, and stored daily registration trends (`date_trunc('day', timezone('UTC', users.created_at))`) inside `GET /v1/admin/analytics/overview`, executing SQL aggregates directly in PostgreSQL without loading full tables into Python or fabricating zero-activity historical rows outside stored DB timestamps.
  3. Product eligibility-mismatch `"Was this wrong?"` feedback (`events` table) and duplicate-merge remain tracked separately outside `P4-02`.

---

## DEC-018: P4-05 End-to-End Verification, Load Benchmarking, and Operational Runbooks

- **Status:** Approved
- **Context:** `P4-05` requires end-to-end backend/browser workflow verification, reproducible beta load testing, backup/restore & incident runbooks, and CI integration without modifying production infrastructure or introducing paid external APM SaaS dependencies for MVP.
- **Decision:**
  1. Keep Vitest scoped to `frontend/tests/**/*.test.{ts,tsx}` and run real Chromium browser E2E (`frontend/e2e/`, `@playwright/test`) against the live local Docker Compose stack + Firebase Auth Emulator (`npm run test:e2e`), while keeping backend multi-module integration workflow coverage in `backend/tests/test_e2e_workflows.py` using real Postgres + Redis + Firebase Emulator + Mailpit SMTP.
  2. Standardize controlled local benchmarking with `k6` (`scripts/load/seed_load_data.py` + `scripts/load/beta_load_test.js`) cleanly separating seeded fixtures from developer databases via `--cleanup` and reporting exact local Docker metrics in `docs/operations/LOAD_TEST_REPORT.md` without extrapolating to unmeasured production tiers.
  3. Organize zero-cost operational runbooks under `docs/operations/` (`BACKUP_RESTORE.md`, `INCIDENT_RESPONSE.md`, `MONITORING_CHECKLIST.md`, `LOAD_TEST_REPORT.md`) grounded exclusively in implemented endpoints (`/healthz`, `/readyz`), Celery inspection/recovery tasks, Neon PITR/branch isolation steps, and PostgreSQL diagnostics.

---

## DEC-019: P4-04 Draft Legal Routes & Configurable Unactivated `MINIMUM_AGE`

- **Status:** Approved (Software Implementation); Pending Owner/Legal Sign-Off Before Launch
- **Context:** `P4-04` requires `/privacy`, `/terms`, and an age-confirmation gate consistent with actual code behavior. While PRD §17.4 references a draft `17+` audience, both PRD §2701 (#6) and `DEC-009` (#5) explicitly keep `17+` vs `18+` unresolved pending owner & DPDP Act 2023 legal review. Silently hardcoding `17` or `18` violates product/legal safety rules.
- **Decision:**
  1. Publish draft `/privacy` and `/terms` pages transparently reflecting implemented data collection, optional vs required profile fields, Firebase/Neon/Redis/email providers, `deadlinex-theme` + Firebase browser storage, `GET /v1/me/export` / `DELETE /v1/me` (and backup/audit/report retention realities), conservative liability disclaimers, and explicit placeholder constants (`LEGAL_PLACEHOLDERS` in `frontend/src/lib/legal.ts`).
  2. Introduce `MINIMUM_AGE` (`Settings.minimum_age: int | None = None`) and `VITE_MINIMUM_AGE` (`parseMinimumAge()`), defaulting to `None`/`null` (**disabled**) so no arbitrary minimum age is activated until owner and legal counsel explicitly confirm `17+` vs `18+`. Invalid/unknown values never fall back to a guessed integer (`Settings` raises validation error; frontend `parseMinimumAge` returns `null`).
  3. Add reversible migration `0007_p4_04_age_confirmation` storing only `users.age_confirmed_at` (`TIMESTAMPTZ NULL`) and `users.age_confirmed_minimum` (`SMALLINT NULL`)—never Date of Birth—and enforcing self-declaration across email/password and Google registration (`POST /v1/auth/sync`) whenever `MINIMUM_AGE` is configured.

---

## DEC-020: Indian Opportunity Coverage, Bounded Pagination, and Snapshot Completeness Guards

- **Status:** Approved
- **Context:** Baseline ingestion produced 27 internship-only listings (11 India, 16 international, 0 hackathons, 0 scholarships), cross-city false-positive fuzzy duplicate flags (`Austin` vs `London`, `Doha` vs `San Francisco`), and lacked an explicit `geographic_scope` filter. Meanwhile, candidate Indian portals vary widely in compliance: some (`Unstop /api/public/*`, `Devfolio`, `HackerEarth`, `GTM Hackathons`, `FFE`, `Meesho`, `MongoDB`) permit public JSON reads, while others block automated access via `robots.txt` (`SmartRecruiters`, `AICTE NIP /api/`), ToS (`Devpost`), or HTTP 401/403 (`Ashby`, `Infosys`, `IAS main`).
- **Decision:**
  1. Integrate only compliance-verified sources (`docs/INDIAN_OPPORTUNITY_SOURCE_CATALOG.md`) across all three student categories (`internships`, `hackathons`, `scholarships`), routing every newly ingested listing exclusively into `pending_verification` (never auto-published).
  2. Add reversible migration `0008_p4_06_geography_metadata` introducing nullable indexed `opportunities.country` and `opportunities.geographic_scope` (`india | global | international`) without creating India-only lock-in, exposing optional `geographic_scope` filtering (`india`, `global`, `international`, `india_or_global`) on `GET /v1/opportunities` and `/v1/admin/ingestion/submissions`.
  3. Upgrade `JsonApiConnector` and `run_source_ingestion` with strict config-validated `url_templates`, `value_maps`, recursive list-of-dict extraction, bounded pagination (`max_pages <= 5`, per-source rate pacing), and `partial_snapshot` flags so `_reconcile_removed_source_opportunities` never retires active records from partial, truncated, or errored responses.
  4. Make fuzzy deduplication (`detect_duplicate_opportunity`) location-compatible and category-compatible (`locations_compatible`), preventing distinct regional offices or event formats from being merged, while preserving explicit admin field curations on re-sync.

---

## DEC-021: Phase 6 Server-Side Publication Safeguards & Correction Decision Lifecycle

- **Status:** Approved
- **Context:** Phase 5 added deterministic audit recommendations (`opportunity_audits`), leaving all 154 real opportunities in `pending_verification`. One record (`bf5ae60c`, *CodeSpark India 2027*) surfaced `needs_corrections` alongside `recommended_action = "keep_pending"` (`37` with proposals vs `36` `edit_and_approve`) because it also carries a disclosed registration fee (`risk_level = "medium"`). In addition, `approve_opportunity_by_admin` previously checked only past deadlines and moderation status without enforcing audit blockers, and `apply_audit_corrections` could not reject or customize individual proposals or wrap edit+approve in a single atomic transaction.
- **Decision:**
  1. Enforce explicit server-side publication guardrails (`evaluate_publication_blockers` in `app/modules/opportunities/safeguards.py`) inside `approve_opportunity_by_admin` so confirmed duplicates, expired/closed items, broken or generic-root redirects (`potentially_withdrawn`), high/critical risk holds, rejection candidates, category mismatches, and contradictory deadlines are blocked with HTTP `422 publication_safeguard_blocked` regardless of client UI state. Missing deadlines (`Not announced`), unavailable eligibility, and `robots.txt`/Devpost manual-check links remain permitted after explicit confirmation with surfaced warnings.
  2. Extend `POST /v1/admin/audit/opportunities/{id}/apply-corrections` to support per-field `decisions` (`accept` | `edit` | `reject`) alongside legacy `fields` in one atomic transaction (`FOR UPDATE` row lock + optimistic `version` + target `OpportunityAudit` refresh), persisting dismissed fields in `opportunity_audits.evidence["dismissed_corrections"]` and logging `opportunity.corrections_reviewed` in immutable `audit_logs` without adding a destructive or unnecessary schema migration.
  3. Standardize student UI formatting (`formatDeadlineDisplay(..., isRolling)`) so unannounced deadlines render `"Not announced"` instead of `"Rolling / No deadline"`, unavailable eligibility renders explicitly, and missing `last_checked_at` renders `"Link not independently verified"`.




