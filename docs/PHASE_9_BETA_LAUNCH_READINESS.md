# DeadlineX — Phase 9: Audit Reconciliation & Controlled Beta Launch Preparation

**Repository:** `https://github.com/ankeshbit/DeadlineX.git`  
**Local Path:** `C:\Users\ankes\OneDrive\Desktop\DeadlineX`  
**Branch:** `main` (starting commit `f10c1c5`; uncommitted/unpushed per Phase 9 safety rules)

---

## 1. Final Verdict

**Verdict:** **`READY FOR INTERNAL TESTING`**

- **Audit Reconciliation & Safeguards:** The `161` vs `154` audit coverage gap is **100% resolved** (`161` active opportunities = `161` persisted `opportunity_audits` rows, `0` unaudited), automated ingestion/creation/expiry now keep audits synchronized atomically inside PostgreSQL transactions, publication safeguards block every unsafe listing server-side, and all automated backend (`156` pytest), frontend (`56` Vitest), and Chromium E2E (`4` Playwright specs) suites passed on isolated databases (`deadlinex_pytest`, `deadlinex_e2e`).
- **Why not `READY FOR CONTROLLED 20–30 STUDENT BETA` yet (1 human gate remaining):** Zero opportunities in `deadlinex` are published yet (`158` `pending_verification`, `3` `expired`, `0` `verified`), and live Google OAuth provider consent (`accounts.google.com`) cannot be completed inside the Firebase Emulator. Once the founder promotes an admin account and explicitly approves the curated initial listings below (and tests live Google OAuth when deploying to real Firebase), the system transitions immediately to **`READY FOR CONTROLLED 20–30 STUDENT BETA`**.

---

## 2. Initial Database Baseline (`deadlinex`)

Inspected before Phase 9 edits on `deadlinex` (7/7 Docker containers Up & Healthy):

| Metric | Phase 9 Initial Count |
|---|---:|
| `opportunities` (Total / Non-archived) | `161` (`pending_verification: 158`, `expired: 3`) |
| `opportunity_audits` | `154` (**gap: `7` unaudited**) |
| `opportunity_sources` | `15` (all enabled) |
| `opportunity_source_runs` | `81` |
| `opportunity_verifications` | `211` |
| `users` | `1` |
| `applications` | `0` |
| `saved_opportunities` | `0` |
| `reminders` | `0` |
| `notifications` | `0` |
| `opportunity_reports` | `0` |
| `audit_logs` | `79` |

---

## 3. Audit Coverage Investigation & Root Cause

### A. Root Cause Findings
1. **Un-audited Ingestion Path (`backend/app/ingestion/pipeline.py`):** Scheduled Celery Beat polling (`2026-12-14 08:16 UTC`) ingested 7 new `pending_verification` items (`095712c9`, `dac10140`, `15a8881c`, `8c1928cf`, `1ec239e4`, `30214183`, `7009120d`) and expired 3 upstream-removed items (`eaecda4d`, `bdf25042`, `feef2bca`). `run_source_ingestion` never invoked audit generation, so new rows had no `opportunity_audits` row and two newly expired rows (`eaecda4d`, `bdf25042`) retained stale `ready_for_approval` audits.
2. **Early Return on Missing Audit (`backend/app/modules/audit/service.py`):** `refresh_single_opportunity_audit_in_tx` returned early whenever `existing_target is None`, failing to insert a missing `OpportunityAudit` row.
3. **Manual Admin Creation (`backend/app/modules/admin/service.py`) & Beat Expiry (`backend/app/modules/reminders/service.py`):** `create_opportunity` and `expire_due_opportunities` committed `Opportunity` rows without creating/refreshing their `OpportunityAudit` rows.
4. **Evaluator State Checks (`backend/app/modules/audit/evaluator.py`):** `_evaluate_link` did not treat `opp.link_status == "broken"` as `"broken"` when `url_check is None`; `_build_duplicate_map` did not check confirmed `opp.duplicate_of_id`; Step 5/Step 9 did not preserve explicit `expired` or `rejected` states across full recomputations.
5. **Inner Join Visibility (`backend/app/modules/audit/repository.py`):** `list_audited_opportunities` and `summarize_audited_opportunities` join `OpportunityAudit` with `Opportunity`, so keeping `1:1` invariant (`opportunities == opportunity_audits`) at write time keeps `/admin/audit` complete without changing query semantics.

### B. Solution Selected: **Option C (Both Reconcile Existing + Auto-Audit Future Writes)**
Smallest safe, transactional, idempotent implementation:
1. **`backend/app/modules/audit/service.py`:** Added `refresh_opportunities_audit_in_tx(db, opportunity_ids=...)` (with `refresh_single_opportunity_audit_in_tx` delegating to it). Locks target `OpportunityAudit` rows via `ORDER BY opportunity_id ... FOR UPDATE`, evaluates full-catalog duplicate signals cleanly while persisting **only** target rows (never disturbing unrelated audit rows), wraps concurrent inserts inside a `begin_nested()` savepoint catching `IntegrityError` to re-load and update cleanly, and preserves `dismissed_corrections` & `dismissed_correction_details`.
2. **`backend/app/ingestion/pipeline.py`:** Extended `PipelineStageOutcome` with `opportunity_id` and `_reconcile_removed_source_opportunities` to return retired UUIDs; `run_source_ingestion` now refreshes `OpportunityAudit` inside the same transaction for all newly created, updated, expired, or previously unaudited items before `db.commit()`.
3. **`backend/app/modules/admin/service.py` & `backend/app/modules/reminders/service.py`:** Added transactional `refresh_single_opportunity_audit_in_tx` on `create_opportunity` and `refresh_opportunities_audit_in_tx` on `expire_due_opportunities`.
4. **`backend/app/modules/audit/evaluator.py`:** Honored `opp.link_status == "broken"` (when `url_check is None`), `opp.duplicate_of_id is not None`, `opp.verification_status == "expired"` (`registration_closed` -> `expired_or_closed` / `mark_expired`), and `opp.verification_status == "rejected"` (`reject_recommended` / `reject`).

---

## 4. Final Reconciled `deadlinex` Database Counts & Preservation Check

Executed idempotent offline audit recomputation twice on `deadlinex` (`run_opportunity_audit(db, check_live_urls=False)`), preserving all `158` `pending_verification` items, all `3` `expired` items, cached URL check evidence (`urls_checked = 0`), and `0` automatic approvals:

- **Recomputation Run 1 & Run 2 Identical:** `total_audited = 161`, `urls_checked = 0`, `by_audit_status = {'ready_for_approval': 73, 'needs_corrections': 42, 'needs_review': 25, 'expired_or_closed': 14, 'hold': 4, 'duplicate_candidate': 2, 'reject_recommended': 1}`.
- **Post-Recomputation Breakdown (`recommended_action`):** `approve: 73`, `edit_and_approve: 39`, `keep_pending: 32` (`25 needs_review`, `4 hold`, `3 needs_corrections`), `mark_expired: 14`, `mark_duplicate: 2`, `reject: 1`.
- **Expired Rows Synchronized (`eaecda4d`, `bdf25042`, `feef2bca`):** All 3 now accurately report `audit_status = expired_or_closed`, `recommended_action = mark_expired`, `link_status = broken`.
- **Newly Audited Rows (`7` Unstop items):** `3c06cb25` / `d6b0afb0` were already audited; new items `dac10140`, `30214183`, `7009120d` -> `ready_for_approval`, `1ec239e4` -> `needs_review`, `15a8881c` / `8c1928cf` / `095712c9` -> `needs_corrections`.
- **Negated/Income FFE Guard Confirmed (`e2d065d7`):** Automatically moved to `needs_corrections` / `edit_and_approve` (`eligibility_quality = incorrect`).

| Final `deadlinex` Verification Metric | Value |
|---|---:|
| Active `opportunities` (`pending_verification: 158`, `expired: 3`, `approved: 0`) | `161` |
| `opportunity_audits` | `161` |
| Unaudited Active Opportunities (`unaudited_active`) | `0` |
| `opportunity_sources` / `opportunity_source_runs` | `15` / `81` |
| `opportunity_verifications` / `audit_logs` | `211` / `79` |
| `users` | `1` |
| `applications` / `saved_opportunities` / `reminders` / `notifications` / `opportunity_reports` | `0` across all |
| `demo_or_e2e_rows` | `0` |
| PostgreSQL Databases Present | `deadlinex`, `postgres` (`deadlinex_pytest` & `deadlinex_e2e` dropped cleanly) |

**Audit Preservation Verification (Isolated `deadlinex_pytest` via `test_phase9_auto_audit_on_ingestion_creation_expiry_idempotency_and_preservation`):**
- Verified automatic audit creation inside ingestion transaction and manual `POST /v1/admin/opportunities`, automatic audit expiry when upstream removes a listing, concurrent `IntegrityError` upsert safety, preservation of `dismissed_corrections` across repeated `POST /v1/admin/audit/run` calls, preservation of manual rejection state across recomputation, and strict `403`/`404` student isolation.

---

## 5. Publication Safeguard Verification Results

Validated both pure safeguard logic (`evaluate_publication_blockers` / `evaluate_publication_warnings` in `backend/app/modules/opportunities/safeguards.py`), PostgreSQL `CHECK` constraints, and API `POST /v1/admin/opportunities/{id}/approve` (`422`) in `test_phase9_publication_safeguards_complete_blocker_matrix` and `test_phase6_publication_safeguards_correction_decisions_concurrency_and_visibility`:

- **Verified Server-Side Blockers (`HTTP 422`):** Empty/blank title or organization, non-HTTP(S) application URL (`ftp://...` also blocked by `ck_opportunities_application_url_http`), expired `deadline_at`, contradictory `deadline_at < opens_at` (also blocked by `ck_opportunities_deadline_after_opens`), confirmed `duplicate_of_id`, audit `duplicate_status == "true_duplicate"` / `duplicate_candidate`, audit `expired_or_closed` / `registration_closed` / `event_completed`, broken link (`link_status == "broken"`), generic careers redirect (`opportunity_status == "potentially_withdrawn"`), `high`/`critical` risk / `hold`, `reject_recommended`, `category_assessment == "mismatch"`, and `deadline_quality == "incorrect"`.
- **Verified Non-Blocking Honest Behavior:** Empty `eligibility` (`{}`) and missing `eligibility_text` permit explicit admin approval with an honest pre-approval warning while matching (`engine.py`) keeps student eligibility strictly `"unknown"` (never coerced into `"eligible"`). Missing deadlines display `"Not announced"` or `"Rolling"`. Frontend pre-publication confirmation cannot bypass backend `evaluate_publication_blockers`.

---

## 6. Source Health & Initial 10 Priority Beta Opportunity Review

### A. All 15 Enabled Sources (`deadlinex`, Latest Run `2026-12-14 08:16 UTC`)
All **15/15** configured sources are enabled (`enabled = true`), `consecutive_failures = 0`, and completed their latest scheduled run cleanly:
- **Returning Active Postings (`12` sources):** `Devfolio Open Hackathons` (`20`), `Figma Careers — Greenhouse` (`7`), `FFE India Scholarships API` (`13`), `GTM Hackathons` (`10`), `HackerEarth Ongoing Challenges` (`1`), `MongoDB Careers — Greenhouse` (`5`; recovered from an earlier failure `2026-12-13 07:48 UTC`), `Rubrik Careers — Greenhouse` (`7`), `Scale AI Careers — Greenhouse` (`3`), `Unstop Developer Internships` (`24`, `+2 new`), `Unstop Open Hackathons` (`24`, `+5 new`), `Unstop Open Scholarships` (`3`), `Unstop Software Internships` (`20`).
- **Currently Empty Upstream Snapshots (`3` sources):** `Groww Careers — Greenhouse` (`0`), `Meesho Careers — Lever` (`0`), `Paytm Careers — Lever` (`0`) — zero current intern openings on those ATS feeds; pipeline safety guard (`and bool(seen_ext_ids)`) prevented destructive mass-expiration of historical records.
- **Note on Removed/Stale Upstream Items:** `3` items removed from upstream (`Hurix AI Builder Challenge`, `Agent Stack 48`, `Figma PhD Graphics`) are now marked `expired` / `expired_or_closed`.

### B. Initial 10 Priority Beta Opportunities (Curated Candidate Review Table — Pending Manual Admin Approval)

All `10` candidates below returned **HTTP `200`** when checked via `SafeFetcher(..., respect_robots=True)` across Phase 8/9 (`8` checked directly via application URL in Phase 9 + `2` checked via Unstop public API in Phase 8) and remain **`pending_verification`** pending explicit admin review:

| # | Title | Organization | Category | Geography | Deadline (IST) | Application URL | Source | Eligibility Completeness | Risk | Audit Status | Recommended Action |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Python AI Developer Trainee Internship | Toadster Technologies Pvt Ltd. | internships | india | `2026-12-24 00:00` | https://unstop.com/internships/python-ai-developer-trainee-internship-toadster-technologies-pvt-ltd-1853613 | Unstop Developer Internships — Public API | `verified` | `low` | `ready_for_approval` | Review details & confirm `approve` |
| 2 | Vulnerability Management Internship | Alteryx Software India Private Limited | internships | india | `2026-12-23 00:00` | https://unstop.com/internships/vulnerability-management-internship-alteryx-software-india-private-limited-1852016 | Unstop Software Internships — Public API | `verified` | `low` | `ready_for_approval` | Review details & confirm `approve` |
| 3 | Product Design Intern - Growth & Communication | Paytm | internships | india | `Not announced` | https://jobs.lever.co/paytm/c8082bf7-3201-492a-ac9e-dee0d1af7ed7/apply | Paytm Careers — Lever Postings API | `not_available` | `low` | `ready_for_approval` | Confirm Lever posting is still open, then `approve` |
| 4 | Software Engineer Intern (Summer 2027) | Figma | internships | international | `Not announced` | https://boards.greenhouse.io/figma/jobs/6143238004?gh_jid=6143238004 | Figma Careers — Greenhouse Job Board API | `verified` | `low` | `ready_for_approval` | Review global eligibility note & confirm `approve` |
| 5 | ASIA Hackathon | DevHarbour | hackathons | global | `2027-01-03 00:00` | https://unstop.com/hackathons/asia-hackathon-2027-devharbour-1859609 | Unstop Open Hackathons — Public API | `verified` | `low` | `ready_for_approval` | Ready for founder `approve` |
| 6 | SPICE 01 | Pepper Build | hackathons | global | `2027-01-10 20:00` | https://unstop.com/hackathons/spice-01-spice-01-pepper-build-1856934 | Unstop Open Hackathons — Public API | `verified` | `low` | `ready_for_approval` | Ready for founder `approve` |
| 7 | Big'O'Battle | Indian Institute of Technology (IIT), Jodhpur | hackathons | global | `2027-02-25 23:59` | https://unstop.com/hackathons/bigobattle-prometeo-70-indian-institute-of-technology-iit-jodhpur-1854313 | Unstop Open Hackathons — Public API | `partially_verified` | `low` | `ready_for_approval` | Inspect round schedule & confirm `approve` |
| 8 | HACK WITH GDG S4 | Devfolio Community | hackathons | india | `2026-12-31 23:59` | https://hack-with-gdg-s4.devfolio.co/ | Devfolio Open Hackathons — Public API | `not_available` | `low` | `ready_for_approval` | Verify eligibility on Devfolio page, then `approve` |
| 9 | FFE Tesco Scholarship | Foundation For Excellence (FFE) | scholarships | india | `Not announced` | https://ffe.org/ffe-tesco-scholarship/ | Foundation For Excellence (FFE) — India Scholarships API | `partially_verified` | `low` | `ready_for_approval` | Confirm active cycle dates on `ffe.org`, then `approve` |
| 10 | FFE – Info Edge Scholarship Program | Foundation For Excellence (FFE) | scholarships | india | `Not announced` | https://ffe.org/ffe-info-edge-scholarship-program/ | Foundation For Excellence (FFE) — India Scholarships API | `partially_verified` | `low` | `ready_for_approval` | Add `current_years: [1]` & `INR 50,000/yr` in admin editor, then `approve` |

---

## 7. Admin, Student & Operational Readiness Verification

- **Admin Workflow (Backend Integration + Chromium `admin-audit.spec.ts` & `student-journey.spec.ts`):** Verified access to `/admin/audit`, triggering audit recomputation, multi-filter queries, inspecting source/extraction evidence, per-field correction decisions (`accept` / `edit` / `reject` / dismiss preservation), server-enforced publication blockers, explicit approve/reject moderation, immutable `audit_logs`, and strict `403` isolation for student users.
- **Student Workflow (Chromium `phase8-walkthrough.spec.ts` + `student-journey.spec.ts` + `responsive-audit.spec.ts`):** Verified registration, email verification, 6-field onboarding, zero-published empty state (`"No verified opportunities published yet"`), discovery & filters exposing **only** approved listings (`pending`/`rejected` return `404`), 4-tier eligibility explanations, saved opportunities, application tracker + status history + IDOR `403`/`404` checks, `/calendar` & `/reminders`, Mailpit email receipt, profile settings & JSON data export, logout, and zero overflow/console errors across `1440px`, `1366px`, `768px`, and `390px`.
- **Operational Readiness:** Verified Docker startup/status (`7/7` healthy containers), `/healthz` (`ok`), `/readyz` (`postgres: ok, redis: ok`), Firebase Auth Emulator (`:9099` / `:4000`), Mailpit (`:1025` / `:8025`), Celery Worker (`OK pong`), Celery Beat periodic scheduling, Alembic `0009` consistency (`No new upgrade operations detected.`), and existing runbooks ([BACKUP_RESTORE.md](./operations/BACKUP_RESTORE.md), [INCIDENT_RESPONSE.md](./operations/INCIDENT_RESPONSE.md), [LOCAL_TESTING_GUIDE.md](./LOCAL_TESTING_GUIDE.md)).

---

## 8. Complete Automated Verification Results (Run After Final Phase 9 Edits)

### Backend (`deadlinex_pytest` + Redis DB `1`, dropped cleanly afterward)
- `.\.venv\Scripts\python.exe -m ruff format --check .` → `167 files already formatted`
- `.\.venv\Scripts\python.exe -m ruff check --no-cache .` → `All checks passed!`
- `.\.venv\Scripts\python.exe -m mypy app` → `Success: no issues found in 128 source files`
- `.\.venv\Scripts\python.exe -m alembic upgrade head` + `alembic check` → `No new upgrade operations detected.`
- `.\.venv\Scripts\python.exe -m pytest -q` → **156 passed, 0 failed, 0 skipped** (`72 + 72 + 12`)

### Frontend & Playwright E2E (`deadlinex_e2e` + Emulator + Mailpit, dropped cleanly afterward)
- `npm run lint` (`eslint .`) → **`0` errors** (`5` pre-existing `react-refresh/only-export-components` warnings)
- `npm run typecheck` (`tsc -b --noEmit`) → **Passed (`0` errors)**
- `npx vitest run --maxWorkers=2 --testTimeout=15000` → **14 test files passed, 56 tests passed**
- `npm run build` (`vite build`) → **Succeeded (`built in 24.26s`)**
- `npm run test:e2e` (Chromium, `4 passed (4.0m)`):
  - `e2e/admin-audit.spec.ts` (`19.4s`)
  - `e2e/phase8-walkthrough.spec.ts` (`38.9s`)
  - `e2e/responsive-audit.spec.ts` (`49.2s`)
  - `e2e/student-journey.spec.ts` (`17.1s`)

---

## 9. Known Limitations & Founder Manual Actions

1. **Zero approved listings in `deadlinex` right now:** Kept intentionally `pending_verification` (`158` pending, `3` expired, `0` approved) per safety rules.
2. **Real Google OAuth provider consent:** Verified up to the Firebase Emulator Google IDP widget in live Chromium; live Google OAuth consent must be manually tested when real Firebase project credentials are connected.
3. **FFE scholarship cycles & ATS zero-item snapshots:** 3 ATS boards (`Groww`, `Meesho`, `Paytm`) returned `0` live items in the latest run (older items kept pending rather than wiped); `FFE` pages may contain historical dates requiring founder confirmation on `ffe.org` before approval.

---

## 10. Founder & Controlled Beta Onboarding Checklist

### Pre-Beta Founder Steps
- [ ] Start stack locally: `.\scripts\dev-start.ps1` and verify `.\scripts\dev-status.ps1`.
- [ ] Sign up & verify founder account in Emulator UI (`http://localhost:4000/auth`), then promote to admin:
  ```powershell
  docker compose exec -T backend python -m app.cli promote-admin <founder-email>
  ```
- [ ] Open `/admin/audit`, verify `Total Audited = 161`, review the 10 curated candidates in Section 6B against [PHASE_6_PUBLICATION_CHECKLIST.md](./PHASE_6_PUBLICATION_CHECKLIST.md), apply any cycle/eligibility edits manually, and approve the initial beta batch individually.
- [ ] Verify the 14 `expired_or_closed` / 2 `duplicate_candidate` / 1 `reject_recommended` (`Sample Listing`) rows on `/admin/audit` and mark expired/duplicate/rejected as appropriate.

### 20–30 Student Beta Onboarding Steps
- [ ] Have each beta student register (`<student-email>`), verify email (Emulator `:4000/auth` locally or real link in staging/live Firebase), and complete all **6 required onboarding fields** (`college`, `degree`, `branch`, `current_year`, `graduation_year`, `timezone`) plus optional skills.
- [ ] Instruct students to review `/opportunities` eligibility explanations, save 1–2 targets, track 1 application on `/tracker`, and configure reminder timing preferences on `/reminders` / `/settings`.
- [ ] Collect feedback on relevance, broken links (via the **Report issue** flow), and deadline accuracy via `/admin/reports`.
