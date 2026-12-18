# DeadlineX — Phase 11: First Student Beta Preparation Plan

**Repository:** `https://github.com/ankeshbit/DeadlineX.git`  
**Local Workspace:** `C:\Users\ankes\OneDrive\Desktop\DeadlineX`  
**Branch:** `main` (head commit `f10c1c5`; local uncommitted work preserved, zero commits/pushes)  
**Verified Local Snapshot:** `2026-12-14 16:31 IST`

---

## 1. Final Beta Readiness Verdict

**Verdict:** **`NOT READY FOR STUDENT TESTING`**

### Why DeadlineX Is Currently `NOT READY FOR STUDENT TESTING`
Technical validation in [PHASE_10_FOUNDER_ACCEPTANCE_AND_BETA_READINESS.md](./PHASE_10_FOUNDER_ACCEPTANCE_AND_BETA_READINESS.md) is treated as historical baseline only. Live local inspection on `2026-12-14 16:31 IST` confirms that four hard blockers prevent any student testing right now:

1. **Zero approved opportunities (`0` published):** All `158` active opportunities in `deadlinex` remain `pending_verification` (`3` are `expired`). Any student logging in right now hits the empty discovery state (`"No verified opportunities published yet"`).
2. **Zero founder admin accounts (`0` admins in `deadlinex`):** Only `1` unverified `student` row exists in PostgreSQL. No admin account exists yet to inspect, edit, and approve the initial curated batch.
3. **Authentication & external reachability limited to `localhost`:** Live Firebase project credentials (`FIREBASE_SERVICE_ACCOUNT_BASE64`, real `VITE_FIREBASE_API_KEY`, real `authDomain`) and real Google OAuth consent remain unconfigured; local auth runs strictly on Firebase Auth Emulator (`localhost:9099`), email runs strictly on Mailpit (`localhost:8025`), and the app binds strictly to `localhost` (`:5173` / `:8000`). External students cannot register, verify emails via inbox, or access the app until deployed/configured.
4. **Unresolved Privacy/Legal & Age Gate Decisions:** `/privacy` (`0.1.0-draft`) and `/terms` carry unreplaced `LEGAL_PLACEHOLDERS`, and `MINIMUM_AGE` / `VITE_MINIMUM_AGE` remains disabled (`None`) pending owner/legal decision on `17+` vs `18+` under India's DPDP Act, 2023.

**Transition Path:**
- **To `READY FOR INTERNAL STUDENT TESTING` (on founder laptop):** Complete Prerequisites 1–3 in Section 6 (start Vite, create & promote founder admin account, curate & explicitly approve `10–15` verified opportunities).
- **To `READY FOR CONTROLLED 20–30 STUDENT BETA` (external students):** Additionally deploy backend/worker/single-Beat/frontend behind HTTPS, configure live Firebase Auth + Google OAuth + Resend email + Neon PITR backups, and complete legal/DPDP sign-off (Section 10).

---

## 2. Current Verified System Status (`2026-12-14 16:31 IST`)

### A. Repository & Infrastructure (`.\scripts\dev-status.ps1`)
- **Git state:** Branch `main` at `f10c1c5`; Phase 8–10 local edits and `docs/PHASE_8_FOUNDER_TESTING.md`, `docs/PHASE_9_BETA_LAUNCH_READINESS.md`, `docs/PHASE_10_FOUNDER_ACCEPTANCE_AND_BETA_READINESS.md` present cleanly (not committed/pushed).
- **Docker Compose (`7/7` Up & Healthy):** `deadlinex-postgres`, `deadlinex-redis`, `deadlinex-firebase-emulator`, `deadlinex-mailpit`, `deadlinex-backend`, `deadlinex-worker`, `deadlinex-beat`.
- **Live Probes:** `/healthz` (`HTTP 200`), `/readyz` (`HTTP 200`, `postgres: ok, redis: ok`), `/docs` (`HTTP 200`), Firebase Auth Emulator (`:9099` & UI `:4000`, `HTTP 200`), Mailpit UI (`:8025`, `HTTP 200`), Celery worker ping (`celery@dd258cdf2af3: OK pong, 1 node online`).
- **Frontend Vite (`:5173`):** Currently **`DOWN`** (`.\scripts\dev-start.ps1` has not been left running interactively in this session; needed whenever founder opens browser).

### B. Live `deadlinex` Database Counts (Verified Directly)

| Table / Metric | Live Count | Notes |
|---|---:|---|
| `opportunities` (Total / Non-archived) | `161` | `158` `pending_verification`, `3` `expired`, **`0` approved/published** |
| `opportunity_audits` | `161` | **`0` unaudited active opportunities** (`100%` audit coverage) |
| `opportunity_sources` | `15` | `15` enabled, **`0` failing** (`consecutive_failures = 0`) |
| `opportunity_source_runs` | `81` | All latest runs completed |
| `opportunity_verifications` | `211` | Historical ingestion/verification audit events |
| `users` | `1` | `1` `student` (`email_verified = f`), **`0` `admin`** |
| `saved_opportunities` | `0` | Clean pre-pilot state |
| `applications` | `0` | Clean pre-pilot state |
| `reminders` | `0` | Clean pre-pilot state |
| `notifications` | `0` | Clean pre-pilot state |
| `opportunity_reports` | `0` | Clean pre-pilot state |
| `audit_logs` | `79` | Append-only event history |

---

## 3. Opportunity Inventory Readiness Evaluation (Without Auto-Publishing)

Live SQL breakdown across `opportunities` joined with `opportunity_audits` in `deadlinex`:

| Category | Total | `ready_for_approval` | `ready_for_approval` (India/Global) | Active India/Global w/ Future Deadline | `needs_corrections` | `needs_review` | Flagged / Expired | Missing Deadline |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Internships** | `80` | `43` | `33` | `32` (`+1` rolling/unannounced) | `13` | `17` | `7` | `32` |
| **Hackathons** | `64` | `25` | `22` | `22` | `25` | `8` | `6` | `0` |
| **Scholarships** | `17` | `5` | `5` | `0` | `4` | `0` | `8` | `13` |
| **Total** | `161` | `73` | `60` | `54` | `42` | `25` | `21` | `45` |

### Inventory Sufficiency Assessment
1. **Student-Visible Inventory Right Now:** **Insufficient (`0` published listings).** Nothing can be shown to students until manual admin curation approves listings.
2. **Candidate Pool Sufficiency (Once Curated):**
   - **Internships & Hackathons — SUFFICIENT:** `54` India/Global `ready_for_approval` candidates with future deadlines (`32` internships + `22` hackathons) provide strong technical variety (AI/ML, Software Engineering, Cyber/Vulnerability Management, Product Design, IIT/college/national hackathons) for a 20–30 student pilot once the founder reviews and approves `10–15` listings. *(Note: during Phase 10, `Alteryx` needed `'it'` & `min_cgpa: 7.0`, while `Toadster` targeted 2023+ graduates and `Figma` narrowed `branches` — inspect individual eligibility tags carefully before approving.)*
   - **Scholarships — THIN / CYCLE-SENSITIVE:** Only `5` `ready_for_approval` India scholarships exist and **`0` have parsed future deadlines** (`ffe.org` WordPress pages omit machine deadlines and occasionally carry 2025 cycle wording like `FFE Tesco`). **Do not force-approve unverified scholarships just to pad counts**; approve scholarships only after confirming an open 2026–27 cohort URL on `ffe.org`.

---

## 4. Authentication & Remaining Blockers Summary

| Area | Current Verified State | Blocker Severity |
|---|---|---|
| Email + Password Auth | Implemented & E2E-verified on Firebase Auth Emulator (`localhost:9099`); password reset & email verification tested via Emulator OOB + Mailpit. | Clear for local internal testing; requires live Firebase project for remote beta. |
| Google OAuth (`Continue with Google`) | Client wiring verified; local `VITE_FIREBASE_USE_EMULATOR=true` & unset `FIREBASE_SERVICE_ACCOUNT_BASE64` restrict it to Emulator IDP widget only. | **Blocker for external beta** until configured & manually verified on real Firebase project. |
| Founder Admin Account | `0` admin users exist in `deadlinex`. | **Immediate blocker** for curating & approving initial listings. |
| Approved Student Opportunities | `0` verified listings (`158` pending, `3` expired). | **Immediate blocker** for both internal and external testing. |
| Hosting, Mailpit vs Resend, DPDP/Age Policy | Bound to `localhost`; Mailpit captures email locally; `MINIMUM_AGE` disabled (`None`) & `LEGAL_PLACEHOLDERS` unreplaced. | **Blocker for external remote student beta** (does not block local single-machine founder walkthrough). |

---

## 5. Exact Founder Actions & Commands Required

Execute these steps **in order** (not run automatically per strict Phase 11 safety rules):

### Step 1 — Start Local App (Docker + Vite)
```powershell
.\scripts\dev-start.ps1
```
Verify Vite opens at `http://localhost:5173`.

### Step 2 — Register & Promote Founder Admin Account
1. Open `http://localhost:5173/signup` and register with your chosen founder email & strong password (min 8 chars).
2. Complete the 6 required onboarding fields.
3. Open Firebase Emulator UI (`http://localhost:4000/auth`), select your user row, and mark **Email verified** (or visit the verification `oobLink`).
4. Run the promotion command with your actual founder email:
   ```powershell
   docker compose exec -T backend python -m app.cli promote-admin <founder-email>
   ```
5. Refresh `http://localhost:5173` (or log out and log back in). Confirm **Admin** appears in the navigation.

### Step 3 — Manually Review & Approve Initial `10–15` Curated Listings
1. Navigate to `http://localhost:5173/admin/audit` (and review [PHASE_6_PUBLICATION_CHECKLIST.md](./PHASE_6_PUBLICATION_CHECKLIST.md) + Section 7 of [PHASE_10_FOUNDER_ACCEPTANCE_AND_BETA_READINESS.md](./PHASE_10_FOUNDER_ACCEPTANCE_AND_BETA_READINESS.md)).
2. Inspect and approve individually (never bulk-approve):
   - Safe immediate candidates to verify in browser & approve: *ASIA Hackathon* (`d6b0afb0`), *SPICE 01* (`3c06cb25`), *Big'O'Battle* (`cb1326f7`), *HACK WITH GDG S4* (`1049521b`), *Paytm Product Design Intern* (`7de53f49`), plus ~5–8 other active India internships/hackathons from `Ready for Approval`.
   - Edit before approving: *Alteryx Vulnerability Management Internship* (`e164a619`: add `'it'` branch + `min_cgpa: 7.0`), *Figma Software Engineer Intern* (`8548d717`: review `'cse'` branch narrowing), *FFE – Info Edge Scholarship* (`c1ef6e81`: verify 2026–27 cohort & add `current_years: [1]`).
   - Do **not** approve without confirming open cycle/audience: *FFE Tesco Scholarship* (`70c3628c` references 2025/Jan 2026 dates & wrongly has `'diploma'`), *Toadster* (`ee6cde5b` specifies 2023+ graduates), and the `14` `expired_or_closed` / `2` `duplicate_candidate` / `1` `reject_recommended` rows.
3. Verify as a student test account on `/opportunities` that ONLY approved items appear.

### Step 4 — External Beta Hosting, Live OAuth, Email & Legal Gate *(Required Before External Invites)*
1. Provision hosted PostgreSQL (Neon branch + PITR verified), managed TLS Redis, FastAPI API + Celery worker + **strictly one** Celery Beat + Vite static frontend behind HTTPS (`CORS_ORIGINS` exact allowlist).
2. Configure live Firebase Auth (`FIREBASE_PROJECT_ID`, `FIREBASE_SERVICE_ACCOUNT_BASE64`, `VITE_FIREBASE_USE_EMULATOR=false`), add authorized domain(s), and manually test **Continue with Google** end-to-end.
3. Configure verified sending domain + `EMAIL_PROVIDER=resend` + `RESEND_API_KEY` + `EMAIL_FROM`.
4. Confirm `17+` vs `18+` DPDP age threshold (`MINIMUM_AGE` + `VITE_MINIMUM_AGE`) and replace `LEGAL_PLACEHOLDERS` in [legal.ts](../frontend/src/lib/legal.ts) with legal counsel review.

---

## 6. Founder Readiness Checklist

- [ ] **Local startup verified:** `.\scripts\dev-start.ps1` and `.\scripts\dev-status.ps1` pass with `:5173` reachable.
- [ ] **Founder admin created:** Account synced, email verified, promoted via `promote-admin`, and `/admin/audit` accessible.
- [ ] **Initial beta feed curated:** At least `10–15` genuine, active Indian/Global opportunities (internships + hackathons + any verified-cycle scholarships) manually reviewed and approved; expired/duplicate/sample items triaged.
- [ ] **External staging/prod ready (for remote students):** HTTPS URL live, real Firebase Email + Google OAuth tested manually, real Resend email delivery confirmed, Neon PITR snapshot verified.
- [ ] **Legal & Age policy finalized:** Entity/support/grievance placeholders populated in `legal.ts`, counsel sign-off recorded, `MINIMUM_AGE`/`VITE_MINIMUM_AGE` explicitly configured.
- [ ] **Feedback channel live:** Google Form / Tally link created from Section 9 below and monitored daily.

---

## 7. Student Onboarding Guide & Testing Instructions *(Ready for Pilot Packet)*

### A. Student Onboarding Guide
Welcome to the **DeadlineX Controlled Beta**! DeadlineX helps Indian college students track verified internships, hackathons, and scholarships with transparent eligibility checks and deadline reminders.

1. **Create Your Account:** Visit `<BETA_APP_URL>/signup`, sign up with your college or personal email (min 8-character password), and verify your email using the verification link (required to receive email deadline reminders and submit listing issue reports).
2. **Complete Onboarding (~2 minutes):** Fill in all **6 required academic details** so eligibility matching works accurately:
   - Full name, College/Institute name, Degree (e.g., `B.Tech`), Branch (e.g., `CSE`, `ECE`, `IT`), Current Year, and Expected Graduation Year.
   - Optionally add technical **Skills** (e.g., `Python`, `React`, `SQL`), preferred categories, locations (`Bengaluru`, `Remote`, etc.), and work mode.
3. **Understand Eligibility Badges (Honest by Design):**
   - **Meets listed requirements:** Every parsed rule matches your profile.
   - **Possibly eligible:** Matches main criteria, but an optional field (e.g., CGPA) wasn't filled in your profile or needs checking on the official page.
   - **Eligibility unknown:** The organizer did not publish structured requirements — **always verify eligibility on the official link**.
   - **Not eligible:** Conflicts with a published rule (e.g., wrong degree or year).
4. **Save, Track & Set Reminders:**
   - **Save** opportunities you want to revisit.
   - Click **Track Application** on listings you apply to and move statuses (`Interested` → `Preparing` → `Applied` → `Interviewing` / `Selected`) inside **Tracker (`/tracker`)**.
   - Visit **Deadlines Calendar (`/calendar`)** and **Reminders (`/reminders`)** to choose reminder timing (`7d`, `3d`, `1d`, `same-day`) and in-app/email delivery (`Asia/Kolkata` for date-only deadlines, your local timezone for exact timestamps).
   - **Important Beta Notice:** Always double-check the final deadline and eligibility rules on the official company/organizer link before applying. Use **Report issue** on any listing if a link is broken or a deadline moved.

### B. Specific Beta Testing Tasks for First-Cohort Students
Please complete these `7` actions during your first week:
1. Register, verify your email, and complete all 6 onboarding fields + at least `3` skills.
2. Browse **Opportunities**, test at least `2` filters (e.g., Category + Location or Search), and open at least `3` detail pages.
3. Inspect your **Eligibility explanation** on at least `1` listing and note whether it felt accurate.
4. **Save** at least `2` opportunities and verify they appear on `/saved`.
5. Track at least `1` opportunity on `/tracker`, update its status once, and add a personal note.
6. Verify your **Reminder preferences** on `/reminders` and check `/calendar` for upcoming dates.
7. If anything looks wrong, stale, or broken, click **Report issue** once (or note it in the feedback form).

---

## 8. Invitation Drafts *(DRAFT ONLY — Do NOT Send Until Section 6 Is Checked)*

### A. WhatsApp Invitation Draft (Short & Direct)
> Hey [Name]! I'm building **DeadlineX**, a clean dashboard for Indian college students to discover verified internships, hackathons & scholarships with transparent eligibility checks and deadline reminders (no spam or shady Telegram forwards).
>
> I'm inviting **20–30 students** to test the very first controlled beta over the next 2 weeks.
>
> **How to join (takes ~3 mins):**
> 1. Sign up & verify your email here: `<BETA_APP_URL>/signup`
> 2. Complete your 6 academic details + skills so eligibility matching works
> 3. Save 2 opportunities, track 1 application, and check your calendar/reminders
>
> **Honest heads-up:** This is an early beta — always confirm final deadlines on the official application page, and hit **"Report issue"** inside the app if you spot a broken link or stale date.
>
> After trying it, please drop 2-minute feedback here: `<FEEDBACK_FORM_URL>`
> Reply here if anything breaks! Thanks for helping shape it.

### B. Professional Email Invitation Draft
**Subject:** Invitation: Early Beta Access to DeadlineX (Verified Internships, Hackathons & Reminders)  

**Body:**
> Hi [First Name],
>
> You’re invited to join the first controlled student beta of **DeadlineX**, an opportunity discovery and application-tracking platform built specifically for Indian college students.
>
> **What you can test right now:**
> - **Manually reviewed opportunities:** Verified internships, hackathons, and select scholarships (no automated publishing of unverified links).
> - **Transparent eligibility matching:** Rule-based explanations showing why you match, might match, don't qualify, or where criteria weren't announced upstream.
> - **Application Tracker & Calendar:** Track stages from *Interested* to *Selected* with status history and timezone-aware deadline reminders.
>
> **Getting started (~3 minutes):**
> 1. Register at `<BETA_APP_URL>/signup` and confirm your email address.
> 2. Complete onboarding (name, college, degree, branch, year, graduation year + optional skills/locations).
> 3. Explore `/opportunities`, save 1–2 targets, track 1 application in `/tracker`, and configure reminder timing in `/reminders`.
>
> **Beta expectations:**
> Because this is a controlled early pilot, please treat official external organizer links as the final source of truth for deadlines and eligibility. If you find an inaccurate deadline, broken URL, or UI bug, please click **Report issue** on the listing or submit it in our 2-minute feedback form: `<FEEDBACK_FORM_URL>`.
>
> You can also export (`Download My Data`) or delete your account anytime under **Settings (`/settings`)**.
>
> Reply directly to this email (`<FOUNDER_SUPPORT_EMAIL>`) if you hit any snag logging in or using the tracker.
>
> Best regards,  
> `<FOUNDER_NAME>`  
> DeadlineX

---

## 9. Short Student Beta Feedback Questionnaire (~2 Minutes)

Create as a Google Form / Tally form using these 9 questions:
1. **Onboarding Experience (1–5):** How easy was registration, email verification, and completing your 6 profile fields? *(1 = Very difficult, 5 = Effortless)*
2. **Email / Auth Friction:** Did you encounter any issues verifying your email, logging in, or resetting your password? *(Short text / No issue)*
3. **Eligibility Accuracy (1–5):** On the opportunities you inspected, did the eligibility badge (*Meets requirements / Possibly eligible / Unknown / Not eligible*) match reality? *(1–5 + optional comment)*
4. **Opportunity Relevance:** Which categories or roles did you look for that were missing or underrepresented? *(Internships / Hackathons / Scholarships / Non-tech / Core branches — text)*
5. **Data Quality & Links:** Did you encounter any expired deadline, misleading stipend, or broken application URL? *(Yes/No + listing title)*
6. **Most Useful Feature:** Which feature was most useful to you? *(Discovery & Search / Eligibility Explanations / Saved / Application Tracker / Calendar & Reminders)*
7. **Confusion or Bugs:** Describe the single biggest annoyance, confusing screen, or bug you hit. *(Long text)*
8. **Usefulness Rating (1–10):** How likely are you to keep using DeadlineX weekly alongside existing internship channels? *(1–10)*
9. **Permission to Follow Up:** May we contact you on WhatsApp/email for a 5-minute walkthrough? *(Yes/No + contact)*

---

## 10. Two-Week Controlled Pilot Plan (20–30 Students)

*Assumes Section 6 Prerequisites (hosted URL, verified admin, `10–15` curated opportunities, live auth/email, legal notice finalized) are complete **before** Day 1.*

| Phase & Days | Cohort Size | Goals & Founder Activities | Exit / Safety Gate |
|---|---|---|---|
| **Day 0 (Pre-Pilot Gate)** | `0` external students | Complete hosted deployment checks, confirm Neon PITR snapshot, test Google OAuth & email delivery end-to-end, approve initial `10–15` diverse listings, confirm legal notice & `MINIMUM_AGE`. | Zero `5xx` errors on `/readyz`; verified feed shows `>= 10` live opportunities. |
| **Week 1: Days 1–3 (Soft Cohort #1)** | `8–10` close peers | Send invites to first 8–10 students (mixed branches/years). Watch `/admin/analytics`, `/admin/reports`, and structured backend logs closely for auth, CORS, email verification, or mobile layout friction. | Auth & onboarding completion `>= 80%`; zero critical/security bugs. |
| **Week 1: Days 4–7 (Daily Curation & First Reminder Firing)** | `8–10` active | Approve `5–10` fresh verified opportunities mid-week; expire closed listings promptly; confirm scheduled Beat reminders & Resend emails deliver on time; review Week 1 survey responses. | User-reported broken-link rate `< 10%`; reminder delivery failures `0`. |
| **Week 2: Days 8–11 (Expand Cohort #2)** | Expand to `20–30` students | Invite remaining `12–20` college students after fixing Week 1 usability or ingestion rule quirks. Monitor Postgres/Redis connections, API latencies, and daily new registrations. | No DB exhaustion or unhandled 5xx; all new reports triaged `< 24h`. |
| **Week 2: Days 12–14 (Retention & Go/No-Go Review)** | `20–30` students | Check returning usage, tracker updates, reminder firing, and final questionnaire scores. Decide whether to expand to `100` campus users (Phase 12) or fix prioritized gaps first. | Written post-pilot summary comparing targets vs real DB metrics. |

---

## 11. Measurable Pilot Metrics (Target Definitions — Zero Fabricated Data)

DeadlineX exposes core aggregates directly via `GET /v1/admin/analytics/overview` ([analytics.py](../backend/app/modules/admin/analytics.py)), supplemented by SQL queries where dedicated analytics widgets do not exist yet:

| Metric | Exact Source (`Deadlinex` API / Read-Only SQL) | Target (End of 2-Week Pilot, `20–30` Invited) |
|---|---|---|
| **Registered Users & Verified Rate** | `/admin/analytics` → `users.total_users`, `users.verified_users` (`users` table) | `>= 20` registered students; `>= 85%` email-verified |
| **Completed Onboarding Profiles** | `/admin/analytics` → `users.onboarded_users` (6 required fields populated) | `>= 80%` of registered users onboarded |
| **Active Users (Meaningful Actions)** | Users with `>= 1` saved, application, reminder, or report (`UNION` across user engagement tables) | `>= 65%` of onboarded users take `>= 1` core action |
| **Saved Opportunities** | `/admin/analytics` → `engagement.total_saved_opportunities` | `>= 40` total bookmarks (`~2+` per active user) |
| **Tracked Applications** | `/admin/analytics` → `engagement.total_applications` & `applications_by_status` | `>= 15` tracked applications (`>= 1` for `50%+` active users) |
| **Reminders Configured & Fired** | SQL `SELECT status, count(*) FROM reminders GROUP BY 1;` & `notifications` delivery rate | `>= 10` active/fired user reminders; `0` silent delivery drops |
| **Returning Users** | **Schema limitation noted:** `users.last_login_at` tracks only latest login, not login history — measure via users whose engagement (`saved`/`applications`/`reminders`) spans `>= 2` distinct UTC dates (`created_at::date` vs `updated_at::date`) or `last_login_at::date > created_at::date` | `>= 35%` return across `>= 2` separate days in 14 days |
| **Content Trust / Report Backlog** | `/admin/analytics` → `moderation.open_reports_count` & `ingestion.failing_sources` | `0` unresolved scam reports `> 24h`; `0` failing sources unattended |

---

## 12. Privacy, Legal & Operational Limitations (Observed in Code & Docs)

1. **Legal & Privacy Policy Draft Status ([LEGAL_REVIEW_CHECKLIST.md](./LEGAL_REVIEW_CHECKLIST.md), [legal.ts](../frontend/src/lib/legal.ts)):**
   - `/privacy` (`policyVersion = "0.1.0-draft"`) and `/terms` accurately describe the actual system (`Firebase Auth`, `Neon PostgreSQL`, `Redis`, `Resend/SMTP`, `deadlinex-theme` theme storage, `GET /v1/me/export`, `DELETE /v1/me`), **but** all `LEGAL_PLACEHOLDERS` (`operatorName`, `registeredAddress`, `supportEmail`, `grievanceContact`, `hostingProviders`, `governingJurisdiction`, `effectiveDate`) remain unconfirmed placeholders.
2. **Minimum Age Policy Disabled by Default ([config.py](../backend/app/core/config.py#L57), [env.ts](../frontend/src/lib/env.ts#L20-L36)):**
   - Both `Settings.minimum_age` and `VITE_MINIMUM_AGE` are `None`/`unset`, disabling the signup age-confirmation checkbox until the owner + legal counsel resolve `17+` vs `18+` under India's DPDP Act, 2023.
3. **Audit Accountability & Anonymized Retention Limits ([PrivacyPolicyPage.tsx](../frontend/src/pages/PrivacyPolicyPage.tsx)):**
   - `DELETE /v1/me` hard-deletes Firebase & profile/saved/application/reminder data, while immutable `audit_logs` (`actor_user_id = NULL`) and anonymized report records remain preserved; backups in Neon follow plan retention until PITR ages out.
4. **Local vs Remote Operational Limits:**
   - Local Docker setup runs `uvicorn --reload`, Firebase Emulator (`deadlinex-local`), and Mailpit SMTP (`:1025`); external students cannot access `localhost`.
   - External pilot requires standalone API + worker + **strictly one** Celery Beat instance (`docker-compose`/managed worker — never multiple Beat instances, and never sleeping web processes for Beat), `RESEND_API_KEY` + verified domain DNS (`SPF/DKIM/DMARC`), and live Neon PITR restore drill ([BACKUP_RESTORE.md](./operations/BACKUP_RESTORE.md)).
5. **Known Operational Nuances:**
   - Up to `5` consecutive ingestion failures auto-disable a source cleanly (`_AUTO_DISABLE_FAILURE_THRESHOLD = 5`); sources returning `0` items temporarily keep older pending listings intact (`seen_ext_ids` safeguard); returning-user login history is not stored as an event stream (`last_login_at` only).

---

## 13. Founder Troubleshooting Guide (Beta Operations)

| Symptom | Likely Cause | Exact Diagnosis & Fix |
|---|---|---|
| **`http://localhost:5173` unreachable locally** | Vite dev server not running (Docker only starts backend/DB/Redis/Emulator/Mailpit). | Run `.\scripts\dev-start.ps1` (clears stale `:5173` listeners and starts Vite cleanly). |
| **Student sees `"No verified opportunities published yet"`** | `0` listings have `verification_status IN ('verified', 'reported')`, or all approved deadlines expired. | Log in as admin → `/admin/audit` → filter `Ready for Approval` → verify & explicitly approve `10–15` active opportunities. |
| **Founder gets `403 Forbidden` or no Admin nav link** | User wasn't synced via `/v1/auth/sync` yet or `users.role` is still `'student'`. | Ensure login succeeded first, then run `docker compose exec -T backend python -m app.cli promote-admin <founder-email>` and refresh browser. |
| **Student sees email verification lock banner (`403 email_not_verified`)** | Account email not yet verified in Firebase (required for email reminders & reports per `DEC-001`). | Locally: verify inside `http://localhost:4000/auth` then click **`I've verified — refresh`**. Hosted: click verification email link and refresh. |
| **`.env DATABASE_URL points off-machine` warning on `dev-start.ps1`** | Root `.env` contains a remote Neon URL while Docker Compose containers use local `postgres:5432/deadlinex`. | Keep using `docker compose exec -T backend ...` for CLI commands so you never run host scripts unintentionally against Neon. |
| **Reminders not firing or emails stuck in `pending`** | Celery worker or Beat stopped, or user email unverified. | Run `.\scripts\dev-status.ps1` / `docker compose ps`; inspect `docker compose logs --tail=100 worker beat`; verify `CELERY_BEAT_DUE_REMINDERS_SECONDS` (`60s`); locally inspect `http://localhost:8025`. |
| **Google Sign-in opens Emulator widget with `"No Google.com accounts"`** | Expected locally because `VITE_FIREBASE_USE_EMULATOR=true`. | Use email/password locally or add synthetic emulator test user inside widget; configure live Firebase credentials + authorized domains for real Google OAuth. |
| **Ingestion source auto-disabled or failing** | Upstream API/site changed, rate-limited (`429`), or failed `>= 5` consecutive times. | Check `/admin/sources` run error details; re-enable only after confirming upstream availability (`PATCH` or toggle in UI). |
| **Accidentally published a stale/broken/scam listing** | Deadline passed upstream or report submitted. | Immediately click **Expire** or **Reject** on `/admin/audit` (or **Confirm Scam & Hide** on `/admin/reports`) — removes listing from student discovery instantaneously while preserving user tracker history (`DEC-015`). |
