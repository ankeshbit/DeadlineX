DeadlineX — Product Requirements Document
Version 1.0 · Status: Draft for implementation · Audience: solo developer + AI coding IDE
1. Executive Summary
DeadlineX is a SaaS platform that helps Indian college students discover relevant opportunities (internships, hackathons, scholarships), understand whether they are eligible, track their applications, and never miss a deadline.
Core promise: Discover the right opportunities. Track every application. Never miss a deadline.
Differentiator. DeadlineX is not a listing board. Value comes from the combination of: (1) permitted, automated discovery; (2) deterministic extraction with human verification; (3) transparent rule-based eligibility matching; (4) application tracking; (5) reliable, deduplicated reminders.
Product principle: trust over volume. A few hundred verified opportunities beat thousands of unverified ones. Missing data stays NULL; the system never invents a deadline, eligibility rule, reward or organization, and never tells a student they are eligible when data is missing.
MVP strategy. Modular monolith (FastAPI + React), Neon Postgres, Firebase Auth (authentication only), Redis + Celery for scheduled work, no LLM dependency. Every auto-discovered opportunity needs admin approval before publishing. Launch with 20–30 testers from one college, then target 100 active users as the validation milestone.
Key assumptions (explicit)
#
Assumption
Risk if wrong
A1
Students will repeatedly return if deadlines/reminders are reliable and the feed is relevant
Low retention; mitigate with weekly digest + reminders
A2
30–60 well-curated sources can seed a useful catalogue
Thin feed; mitigate with admin/community submissions
A3
A solo developer can curate ~20–40 listings/week in admin
Backlog; mitigate with confidence-ranked queue
A4
Free tiers (Neon, Render, Vercel, Firebase Auth) suffice for <500 users
Cold starts, limits; see §24
A5
Most opportunity pages publish deadlines as machine-readable or regex-parseable dates
Lower auto-extraction; manual review absorbs it
Unresolved decisions (flagged for the owner)
1.  Email provider (Resend vs SMTP) — recommendation in §24, final choice depends on a verified sending domain.
2.  Redis hosting (self-hosted vs free managed) — depends on chosen backend host; see §24.
3.  PyMuPDF is AGPL/commercial dual-licensed; see §16 for the decision gate (default: pypdf/pdfminer.six fallback unless the AGPL is acceptable).
4.  Whether to launch dark mode in MVP (recommended: yes, via CSS variables, ~0.5 day).
2. Problem Statement
Students find opportunities through LinkedIn, WhatsApp/Telegram groups, company career pages, hackathon platforms, scholarship sites, university notices and social media. Consequences:
• Missed opportunities: posts are ephemeral; groups are noisy.
• Missed deadlines: deadlines live in screenshots, chats, and memory.
• Stale/incorrect information: forwarded posts outlive the opportunity or misquote it.
• Unclear eligibility: students waste time applying where they do not qualify, or skip where they do.
• No single record of what they applied to and what happened.
Who has the problem: second- to final-year undergraduates (B.Tech/BE, BCA, B.Sc, MCA, etc.) in India, especially outside top-tier campuses where placement-cell support is thin.
3. Product Vision and Goals
Vision. The default place where an Indian student learns what they can apply to, by when, and where they stand on every application.
Goals (MVP)
Goal
Measurable target (first 90 days post-launch)
Reduce search time
Median session to first save < 5 min
Relevance
≥ 40% of saves come from the personalized feed
Never miss deadlines
≥ 95% of scheduled reminders delivered on time; 0 duplicates
Trust
≥ 98% of published listings have a correct deadline (audited sample of 30/month)
Validation
100 weekly-active students; ≥ 30% week-4 retention among onboarded users
Non-goals (MVP)
Payments, mobile apps, browser extension, Google Calendar sync, LLM features, community submissions at scale, resume tools, employer-facing posting portal.
Extensible category model
Categories are rows in a categories table (not an enum). Each category may carry a JSON schema of category-specific attributes (e.g., stipend for internships, prize_pool for hackathons, award_amount for scholarships). Adding "Coding competitions" is a database insert plus optional attribute schema, not a code change. Seeded: Internships, Hackathons, Scholarships.
4. Target Audience and Personas
Persona A — Aarav, College Student
• Profile: 3rd-year B.Tech CSE, tier-2/3 college, mid CGPA, 6–8 skills, busy with coursework.
• Problems: discovers deals late via WhatsApp; unsure if branch/year restrictions apply; forgets deadlines.
• Motivation: land a summer internship; win a hackathon for the resume; fund education.
• Journey: sign up → verify email → 2-min onboarding → sees ranked feed with "Eligible / Possibly / Unknown" badges → saves 5 items → gets reminder 3 days before → marks "Applied" → later "Interviewing".
• Outcome: applies to more relevant opportunities, on time, with a record of status.
Persona B — Meera, Opportunity Explorer
• Profile: 2nd-year, highly active, hunts coding contests, hackathons and technical programs.
• Problems: hops between 10+ sites; wants skill-based filtering and quick apply links.
• Motivation: build portfolio, win prizes, network.
• Journey: lands on discovery page → filters Hackathons + Remote + skill=Python → sorts by deadline → saves → opens official link.
• Outcome: one place to browse everything, with deadline visibility.
Persona C — Rohan, Admin / Moderator
• Profile: the founder or a trusted senior student.
• Problems: noisy discovered data, duplicate/expired/fraudulent listings, broken links.
• Motivation: protect platform credibility.
• Journey: opens review queue sorted by confidence → sees extracted fields beside the source snapshot → edits → approves/rejects → merges duplicates → handles user reports → reviews failing sources.
• Outcome: a clean, current catalogue with auditable decisions.
5. Product Scope
Area
In MVP (P0)
Post-MVP (P1)
Future (P2)
Auth
Email/password, Google, verification, reset
—
—
Profile
Progressive onboarding, edit
Profile completeness nudges
Resume import
Discovery
Feed, search, filters, detail page
Better ranking, saved searches
Browser extension
Ingestion
RSS/API/HTML connectors (3–6 sources), admin approval
More connectors, PDF, OCR
Community at scale
Matching
Rule-based eligibility + weighted score
Tuned weights from feedback
Learned ranking models
Tracker
9 statuses, notes, history
Analytics
—
Deadlines
Calendar, default reminders, custom reminders
Deadline-change detection
Google Calendar sync
Notifications
In-app + email
Weekly digest, Telegram
Push
Admin
Verification, sources, reports, audit
Analytics, merges UI polish
College dashboards
Monetization
None
—
Premium, B2B
6. User Stories
ID
As a…
I want…
So that…
Priority
US-01
Student
to sign up with Google or email
I can start quickly
P0
US-02
Student
to verify my email
my account is trustworthy and reminders reach me
P0
US-03
Student
to complete onboarding in under 2 minutes
recommendations are personalized
P0
US-04
Student
to see a feed ranked by relevance
I find what fits me
P0
US-05
Student
to filter by category, deadline, mode, location, skill
I narrow quickly
P0
US-06
Student
to see why I am eligible, possibly eligible, not eligible, or unknown
I trust the label
P0
US-07
Student
to save/unsave opportunities
I shortlist
P0
US-08
Student
to track application status with notes
I know where I stand
P0
US-09
Student
to see deadlines on a calendar
I plan my week
P0
US-10
Student
default reminders at 7/3/1 days and on the day
I never miss a deadline
P0
US-11
Student
to customize reminders and channels
alerts match my habits
P0
US-12
Student
to be notified when a deadline changes
I act on correct info
P1
US-13
Student
a weekly digest of new matches
I stay informed without visiting
P1
US-14
Student
to report a wrong or expired listing
the catalogue stays accurate
P0
US-15
Student
to delete my account and data
I control my data
P0
US-16
Admin
a review queue sorted by confidence
I verify quickly
P0
US-17
Admin
to edit, approve, reject, archive, merge
I maintain quality
P0
US-18
Admin
to manage sources and see failures
ingestion stays healthy
P0
US-19
Admin
an audit log of my actions
decisions are traceable
P0
US-20
Student
to submit an opportunity
I help peers
P1
7. Functional Requirements
Requirement IDs are referenced by tests and the roadmap. "MUST" = required for MVP.
7.1 Authentication and user management (FR-AUTH)
• FR-AUTH-1: MUST support email/password and Google Sign-In via Firebase Client SDK.
• FR-AUTH-2: MUST send Firebase verification email; unverified email/password users may browse but MUST NOT receive email notifications or access onboarding-gated features until verified.
• FR-AUTH-3: MUST support password reset via Firebase.
• FR-AUTH-4: Backend MUST verify the Firebase ID token on every private request (Admin SDK verify_id_token, check_revoked on sensitive routes), extract uid, and map to users.firebase_uid.
• FR-AUTH-5: First authenticated call MUST upsert a users row (POST /v1/auth/sync), idempotent on firebase_uid.
• FR-AUTH-6: Backend MUST never accept a user ID from the client for identity; ownership is derived from the token.
• FR-AUTH-7: Admin role MUST live in PostgreSQL (users.role), not in client-controlled claims. Optional: mirror as a Firebase custom claim for UI hints only; backend always checks the DB.
• FR-AUTH-8: Passwords MUST never be stored in Neon.
Responsibilities.
Concern
Frontend
Backend
Credential entry, Google popup
Firebase Client SDK
—
Token acquisition/refresh
getIdToken() attached as Authorization: Bearer
Verifies signature, expiry, audience, issuer
User record
Calls /auth/sync after login
Upserts users, returns profile + onboarding state
Route protection
React Router guards (UX only)
FastAPI dependencies (authoritative)
Roles
Hides admin nav
require_admin dependency enforces
7.2 Student onboarding (FR-ONB)
• FR-ONB-1: Progressive 4-step wizard: (1) Education: college, degree, branch, current year, graduation year; (2) Skills (typeahead from skills, max 30); (3) Interests + preferred categories; (4) Location + work-mode preference + timezone (auto-detected, editable, default Asia/Kolkata).
• FR-ONB-2: Each step saves independently (resume later). Only full name, college, degree, branch, current year, and graduation year are required to unlock the matched feed; everything else is optional.
• FR-ONB-3: MUST NOT collect phone, DOB, address, CGPA, or caste/category in MVP. (CGPA/category may be added later strictly as optional eligibility inputs.)
• FR-ONB-4: Profile editable anytime; changes trigger match recomputation for that user.
7.3 Automated opportunity discovery (FR-DISC)
• FR-DISC-1: Each source is a row in opportunity_sources with: name, base URL, type (rss, api, html, pdf_feed, manual), fetch method config (JSON), fetch_interval_minutes, enabled, last_success_at, last_failure_at, consecutive_failures, rate_limit_per_minute, reliability_score, robots_policy, terms_reviewed_at, terms_notes.
• FR-DISC-2: A connector MUST implement the interface fetch() -> list[RawItem] and declare source_type. Connectors live in app/ingestion/connectors/ and register in a registry keyed by connector_key.
• FR-DISC-3 (compliance): Before a source can be enabled, the admin MUST record that robots.txt and Terms were reviewed (terms_reviewed_at non-null). The fetcher MUST check robots.txt (cached 24 h) for HTML sources, send an honest User-Agent with a contact URL, honor Retry-After and per-source rate limits, and use conditional requests (ETag/If-Modified-Since).
• FR-DISC-4: MUST NOT bypass logins, CAPTCHAs, paywalls or IP blocks. A 401/403/429 triggers backoff and auto-disable after N consecutive failures.
• FR-DISC-5: Every raw item stores provenance: source_id, source_url, fetched_at, content_hash, and raw payload snapshot (HTML text trimmed, capped at 500 KB).
• FR-DISC-6: Prefer official APIs and feeds. HTML scraping is allowed only for sources whose terms and robots permit it, one connector per source, with fixtures for tests.
7.4 Extraction and processing (FR-EXT)
Pipeline (each stage is an idempotent step recorded on extraction_jobs):
1.  Fetch — connector returns RawItem (stored).
2.  Identify content type — by Content-Type + magic bytes (%PDF, PNG/JPEG headers); never trust the file extension alone.
3.  Extract text — HTML → BeautifulSoup (lxml parser; strip script/style/nav/footer); PDF → text extractor; image → OCR (P1).
4.  Normalize — Unicode NFKC, collapse whitespace, strip zero-width characters, preserve line structure.
5.  Identify fields — per-connector selectors/JSON paths first; generic regex/keyword extractors as fallback.
6.  Parse dates and eligibility — dateparser with settings={'TIMEZONE':'Asia/Kolkata','RETURN_AS_TIMEZONE_AWARE':True,'PREFER_DATES_FROM':'future'}, day-first parsing for Indian formats; eligibility via rule dictionaries (see §9.3).
7.  Validate URLs — scheme allowlist (https, http), SSRF checks, HEAD/GET status check, final redirect target stored.
8.  Detect duplicates — see §12.4.
9.  Confidence — per-field and overall; see §9.4.
10.  Route — all auto-discovered records enter pending_verification; the confidence score orders the review queue and pre-highlights uncertain fields.
11.  Publish — only after admin approval (MVP).
Rules: missing → NULL; uncertain → field flagged unverified in field_confidence; ambiguous multiple dates are never guessed (e.g., "Registration closes 10 Dec; submission 15 Dec" produces both candidates for the admin to choose).
7.5 Verification (FR-VER)
• FR-VER-1: Status set: pending_verification, verified, rejected, expired, reported, plus archived (soft-removed). Transitions are enforced by a state machine in the service layer (table in §9.5).
• FR-VER-2: Every status change inserts an opportunity_verifications row (who, from, to, reason, field diff, timestamp).
• FR-VER-3: Each opportunity retains source URL, discovered_at, last_checked_at, verification_status, and full history.
• FR-VER-4 (P1): A recheck job re-fetches verified listings nearing deadlines to detect deadline changes and broken links.
• FR-VER-5: Path to automation: after ≥ 200 admin decisions per source, sources with ≥ 98% approve-unchanged rate may be flagged auto_publish_candidate for review; the owner enables auto-publish per source manually. Never global.
7.6 Discovery feed (FR-FEED)
• FR-FEED-1: Listing card shows: title, organization, category, 2-line description, deadline (absolute + relative "5 days left"), location/work mode, eligibility badge + one-line summary, verification badge, match score (if profile complete).
• FR-FEED-2: Search via Postgres full-text (tsvector on title, organization, description, skills) plus pg_trgm for typo tolerance on title/organization.
• FR-FEED-3: Filters: category (multi), deadline window (7/14/30 days, custom, "no deadline"), location (text/city), work mode, skills (multi), eligibility (eligible, possibly, unknown, hide not_eligible default on).
• FR-FEED-4: Sorts: relevance (default if profile complete), deadline soonest, newest.
• FR-FEED-5: Cursor-based pagination (keyset on (sort_key, id)), page size 20.
• FR-FEED-6: States: skeleton loading, empty (with "clear filters" CTA), error with retry, partial-profile banner.
• FR-FEED-7: Expired and non-published opportunities never appear in the feed.
7.7 Eligibility matching (FR-ELIG) — see §9.3 for the full algorithm
• Output per (user, opportunity): eligibility_status ∈ {eligible, possibly_eligible, not_eligible, unknown}, score 0–100, and a list of reasons (each: criterion, result, explanation).
• Hard restrictions override preferences: a not_eligible item never outranks an eligible one regardless of score.
• Missing opportunity data → unknown for that criterion; missing user data → possibly_eligible/unknown, never eligible.
7.8 Saved opportunities (FR-SAVE)
• Save/unsave; list with filters (category, deadline, status); unique (user_id, opportunity_id). Saving optionally creates a tracker entry with status saved (single action, one transaction).
7.9 Application tracker (FR-APP)
• Statuses: interested, saved, preparing, applied, shortlisted, interviewing, selected, rejected, expired.
• Any-to-any manual transitions allowed (people mis-click and reality is messy), each logged in application_status_history. Auto-transition to expired only for interested/saved/preparing after the deadline passes.
• Fields: status, applied_at, notes (≤ 5,000 chars), application URL (defaults to the opportunity's). Custom fields are excluded from MVP (justification: notes cover 90% of needs; custom fields add schema and UI weight without validated demand).
• Private by ownership: every query filters by user_id from the token.
7.10 Deadline management (FR-DL)
• Countdown on cards; dashboard widgets: Due this week, Overdue (tracked but not applied); calendar (month/agenda view) of saved/tracked deadlines.
• Default reminder offsets: 7d, 3d, 1d, 0d (deadline day at 09:00 user-local). Users can toggle defaults and add custom reminders (offset or exact datetime) per tracked opportunity.
• All timestamps TIMESTAMPTZ in UTC; user timezone in user_profiles.timezone (IANA name). Date-only deadlines (no time) are stored as end-of-day 23:59:59 in Asia/Kolkata with deadline_has_time = false, and displayed date-only.
• Reminder uniqueness: `uq_reminders_active_default_user_opp_offset` enforces unique active scheduled reminders per `(user_id, opportunity_id, kind, offset_minutes) WHERE kind = 'default' AND offset_minutes IS NOT NULL AND status = 'scheduled'`, alongside a deterministic SHA-256 `dedupe_key` across all reminders.
• Deadline change (P1 detection; the update path is P0 for admin edits): on verified deadline change → cancel pending reminders for the old deadline → recompute → notify affected users (those who saved/tracked and have not applied).
7.11 Notifications (FR-NOTIF)
• Channels: in-app (P0), email (P0); Telegram (P1, optional).
• Types: deadline_reminder, deadline_changed, application_reminder, new_matching_opportunity, weekly_digest.
• Preferences per type × channel; quiet hours optional (P1).
• Delivery rows record status (pending, sent, failed, skipped), attempts and error; retries with backoff; dedupe_key unique.
• In-app: unread count badge, mark read/all read, 90-day history.
7.12 Admin dashboard (FR-ADM)
• Overview: pending count, oldest pending age, sources failing, reports open, published this week.
• Review queue, side-by-side source vs extracted fields, edit, approve, reject (reason required), archive/delete (soft by default), merge duplicates, source CRUD with enable/disable, extraction failures list, reported listings, categories CRUD, basic analytics, audit log viewer.
• All admin routes enforce require_admin on the backend; sensitive actions write to audit_logs.
8. Non-Functional Requirements
Category
Requirement
Performance
p95 API latency < 500 ms for feed/search at ≤ 5,000 published opportunities; first contentful paint < 2.5 s on 4G; feed page ≤ 50 KB JSON
Availability
Best-effort 99% (free tier); the reminder pipeline is monitored and has a dead-man's-switch alert
Scalability
Stateless API; horizontal scaling later; Postgres indexes sized for ≤ 100k opportunities and ≤ 50k users
Reliability
Idempotent tasks; at-least-once delivery with dedupe keys → effectively-once notifications
Accuracy
Zero auto-published unverified listings; deadline audit target ≥ 98%
Security
See §17
Accessibility
WCAG 2.1 AA: keyboard navigation, focus rings, contrast ≥ 4.5:1, labels, aria-live for toasts
Responsiveness
Mobile-first (≥ 360 px); 80%+ of student traffic is expected on phones
Observability
Structured JSON logs with request ID; Sentry free tier (optional); Celery task logs; /healthz and /readyz
Maintainability
Modular monolith, type hints everywhere, ruff + mypy (backend), ESLint + tsc strict (frontend)
Data retention
See §17.7
Browser support
Last 2 versions of Chrome, Edge, Safari, Firefox; Android Chrome; iOS Safari
i18n
English only in MVP; strings centralized to permit later Hindi
9. Detailed Feature Specifications
9.1 Source connector architecture
class SourceConnector(Protocol):
    connector_key: str            # e.g. "rss_generic", "json_api_generic"
    source_type: Literal["rss","api","html","pdf_feed"]
    def fetch(self, source: OpportunitySource, ctx: FetchContext) -> list[RawItem]: ...
    def parse(self, raw: RawItem) -> ExtractedOpportunity: ...   # connector-specific selectors
• FetchContext provides the rate-limited HTTP client (httpx), robots checker, conditional-request cache and logger. Connectors never call httpx directly, so compliance is enforced in one place.
• MVP connectors (3–6): rss_generic (any approved RSS/Atom feed via feedparser), json_api_generic (config-driven JSON path mapping for sources with official public APIs), manual_admin (admin form), html_selector (config-driven CSS selectors for one approved page per source). Add named connectors only for sources that justify them.
• Source onboarding checklist (admin UI enforces): official page identified; robots.txt checked; Terms reviewed and noted; feed/API preferred over HTML; fetch interval set (default 6 h, minimum 1 h); rate limit set; fixture saved for tests.
• Auto-disable: 5 consecutive failures, or any 401/403 on a non-API source → enabled=false, admin alert.
• Reliability score (0–1): rolling 30-day mean of (approved-unchanged / total reviewed) blended with fetch success rate; displayed to admins and used as one input to confidence.
9.2 Deterministic extraction details
Field
Method
Notes
Title
Feed title / selector / <h1>, fallback <title>
Strip site suffixes via per-source rule
Organization
Source default org, structured data (JSON-LD hiringOrganization), selector
Never guessed from the domain alone
Category
Source default category, keyword rules ("hackathon", "internship", "scholarship", "fellowship")
Ambiguous → NULL, admin picks
Description
Cleaned main text, truncated to 5,000 chars; plain text only
HTML sanitized, no scripts
Deadline
Labeled-date regexes near keywords (deadline, last date, apply by, closes on, applications close), JSON-LD validThrough, feed fields
See ambiguity handling
Opening date
Same method with opens, starts, from
Optional
Eligibility
Phrase dictionaries (below)
Stored as structured JSON + original sentence
Skills
Match against skills table (RapidFuzz token_set_ratio ≥ 90) within the description
Only whole-word / alias hits
Location & mode
Keywords (remote, work from home, on-site, hybrid), city list
Default NULL
Compensation
Regex for ₹/INR/stipend/prize patterns
Keep original text; numeric parsing optional
Application URL
Selector/feed link; must pass URL validation
Falls back to the official source URL, flagged
Date ambiguity rules. (1) Prefer labeled dates; (2) if multiple labeled candidates exist, store all in extraction_raw.deadline_candidates, pick none, set deadline NULL with needs_review; (3) numeric 03/04/2026 parsed day-first, flagged ambiguous_format unless the source locale is known; (4) a deadline in the past at ingestion time → record as expired candidate, not published; (5) relative expressions ("in 2 weeks") are discarded, never converted.
Eligibility phrase dictionaries (YAML in app/ingestion/rules/, versioned and unit-tested):
• Year: "2nd year", "third-year students", "pre-final year", "final year", "1st to 3rd year" → allowed_years: [..].
• Graduation year: "2026 batch", "graduating in 2027", "passout 2025".
• Degree: B.Tech/B.E., M.Tech, BCA, MCA, B.Sc, M.Sc, MBA, "any degree".
• Branch: CSE, IT, ECE, EEE, Mech, Civil, "all branches", with aliases ("computer science" → CSE).
• Other: citizenship (Indian nationals), gender-specific scholarships, minimum CGPA/percentage (stored; matched only if the user provided it later), income caps (stored as text, never auto-matched in MVP).
Original sentences are stored beside parsed values so the admin and students can read the source wording.
9.3 Eligibility matching algorithm
Inputs: user_profiles (degree, branch, year, graduation year, skills, location, work-mode, categories) and the opportunity's structured eligibility (eligibility JSONB) with NULL for unspecified.
Step 1 — Hard criteria (determine status).
Criterion
Opportunity value
User value
Result
Degree
NULL
any
unknown for this criterion
Degree
list
missing
unknown (profile gap)
Degree
list
in list
pass
Degree
list
not in list
fail
Branch
"all"/NULL
any
pass/unknown
Branch
list
in list (via alias map)
pass
Branch
list
not in list
fail
Academic year
list
in list
pass; else fail
Graduation year
list
in list
pass; else fail
Step 2 — Aggregate status.
1.  Any hard criterion fails → `not_eligible`.
2.  Else if any requirement is uncertain/ambiguous, a required student profile field (`degree`, `branch`, `current_year`, `graduation_year`) is missing when evaluated, or unmapped requirements exist in structured `eligibility` JSONB (`min_cgpa`, `gender`, `citizenship`, etc.) or `eligibility_text` → `possibly_eligible` (with explicit `missing_info[]` / uncertainty explanation).
3.  Else if every structured hard criterion passes and at least one structured criterion was evaluated (`open_to_all` requires core student degree & branch populated) → `eligible`.
4.  Else (no structured eligibility criteria specified) → `unknown` ("Eligibility requirements are not specified in structured form — check the official page").
Note: "eligible" means "meets the restrictions we could verify". The UI wording is "Meets listed requirements" with a tooltip: "Based on the criteria we could verify. Always confirm on the official page." The enum remains `eligible`. Missing student data never satisfies a requirement, and missing opportunity data never receives fabricated positive points.
Step 3 — Weighted preference score (0–100; `MATCHING_ALGORITHM_VERSION = "1.0.0"`), persisted alongside eligibility classification (DEC-011):
Component
Weight
Rule
Skills match
40
Required & optional skill overlap (`32` required / `8` optional when both present; `40` if required-only; `20–40` if optional-only); `0` if opportunity lists no skills (no fabricated points)
Academic / profile relevance
25
Structured academic alignment (`0–15`, `0` on hard fail or absent structured criteria) + student interests overlap (`0–10`; neutral `5` if interests omitted on described opportunity)
Category preference
15
`15` if in active `preferred_category_ids`, `0` if outside explicit preferences, neutral `8` if omitted
Location / work-mode preference
10
Remote/mode compatibility + normalized Indian city aliases (`5` neutral if optional preferences omitted; `0` if opportunity specifies neither location nor work_mode)
Completeness & freshness
10
Opportunity metadata completeness (`0–6`) + publish recency (`0–4`)
Ranking order (`sort=relevance`): `eligible` > `possibly_eligible` > `unknown` > `not_eligible`; within each tier, by `score DESC`, `deadline_at ASC NULLS LAST`, `published_at DESC`, `id DESC`. A hard eligibility failure always sets `eligibility_status = "not_eligible"` and never ranks ahead of eligible opportunities regardless of skill score.
Explanations & versioning. Responses include `reasons: [{criterion, result, text}]`, `missing_info: [{source, field, message}]`, `score_breakdown`, `algorithm_version`, `profile_version`, `opportunity_version`, and `is_stale`.
Computation strategy. Matches are computed by pure deterministic module `app/modules/matching/engine.py` (with centralized rules/aliases in `rules.py`) and persisted in `user_opportunity_matches` via bounded batch `ON CONFLICT` upserts (`200` items/batch) synchronously on profile/skill changes, admin publish/edit/reject, and rate-limited `POST /v1/me/matches/refresh`. `GET /v1/opportunities` joins persisted `user_opportunity_matches` without recomputing the full catalog on read.
9.4 Confidence scoring and calibration
Per-field confidence ∈ [0,1], combined into an overall score.
Signal
Contribution
Extraction method (structured API/JSON-LD = 0.95; labeled regex = 0.8; unlabeled heuristic = 0.5)
Base per field
Single unambiguous candidate
+0.0; multiple candidates → field confidence capped at 0.3
URL validated (2xx, same registrable domain as source or allowlisted)
Application URL: 0.9; else 0.4
Date sanity (future, within 18 months)
Pass: no change; fail: −0.5
Source reliability score
Multiplier 0.8–1.0
Overall = 0.6 × min(critical fields) + 0.4 × mean(all fields), where critical = title, organization, deadline-or-explicit-NULL, application URL.
Calibration (MVP, no ML required). Each admin review records, per field, whether the admin changed it. Monthly, bucket records by predicted confidence (0–0.5, 0.5–0.7, 0.7–0.9, 0.9–1.0) and compute the observed accuracy per bucket. If a bucket's observed accuracy deviates by more than 10 points, adjust base weights in config. After ~500 reviewed items, optionally fit a logistic regression (scikit-learn) on the same features only if it beats the hand-tuned scores on a held-out set by a clear margin; otherwise keep the rules.
9.5 Opportunity lifecycle state machine
stateDiagram-v2
    [*] --> pending_verification: ingested / submitted
    pending_verification --> verified: admin approves
    pending_verification --> rejected: admin rejects (reason)
    verified --> reported: user report threshold
    reported --> verified: admin dismisses report
    reported --> rejected: admin confirms problem
    verified --> expired: deadline passed (job)
    verified --> pending_verification: critical field changed by recheck
    rejected --> pending_verification: admin reopens
    expired --> archived: after 90 days (job)
    verified --> archived: admin
    archived --> [*]
Only verified (and not past deadline) listings are public. A reported listing stays visible with a "Reported — under review" badge unless the report reason is fraud/scam, in which case it is hidden immediately pending review.
9.6 Duplicate prevention (runtime)
(1) exact canonical_url match; (2) exact content_hash match; (3) fuzzy: RapidFuzz.token_set_ratio(title) ≥ 90 AND normalized organization match (ratio ≥ 90) AND deadline within ±1 day (or both NULL) → candidate duplicate. (1)–(2) link to the existing record automatically; (3) creates a duplicate_of suggestion for the admin, never an automatic merge. Schema support is in §12.
9.7 Reminders and deadline-change handling
• A reminder is a row (reminders) with fire_at (UTC), kind, offset_minutes, dedupe_key = sha256(user_id|opportunity_id|kind|offset|deadline_snapshot|custom_tag).
• Worker task / service entrypoint fire_due_reminders claims due scheduled reminders via SELECT ... WHERE status='scheduled' AND fire_at <= now() FOR UPDATE SKIP LOCKED LIMIT 100, creates notifications idempotently, and marks eligible reminders fired in the same transaction; dispatch_pending_email_notifications claims pending/retryable emails separately via atomic UPDATE ... RETURNING before calling EmailProvider.
• On a deadline change, reconcile_reminders_for_opportunity (called inside the admin-edit transaction) marks obsolete scheduled reminders cancelled, creates new ones when still future, and enqueues deadline_changed notifications once per active user.
• Reminders already in the past at creation time are not created (a user who saves an item 2 days before the deadline gets only the 1-day and day-of reminders).
• Reminders are suppressed whenever the user's application is in a terminal state (selected, rejected, or expired).
10. User Flows
10.1 Sign-up and onboarding
flowchart TD
    A[Landing page] --> B{Sign up method}
    B -->|Email + password| C[Firebase createUser + send verification]
    B -->|Google| D[Firebase Google popup]
    C --> E[Verify email prompt]
    E --> F[POST /v1/auth/sync]
    D --> F
    F --> G{Onboarding complete?}
    G -->|No| H[Onboarding wizard steps 1-4]
    G -->|Yes| I[Dashboard]
    H --> I
10.2 Discover, save, track
flowchart LR
    A[Feed] --> B[Filter / search]
    B --> C[Opportunity detail]
    C --> D{Action}
    D -->|Save| E[Saved + tracker entry: saved]
    D -->|Apply externally| F[Open official URL]
    F --> G[Return: mark Applied]
    E --> H[Reminders scheduled]
    G --> H2[Pending reminders cancelled]
10.3 Admin verification
flowchart TD
    A[Source run creates raw item] --> B[Extraction + dedupe + confidence]
    B --> C[Pending queue sorted by confidence/deadline]
    C --> D[Admin opens review view]
    D --> E{Decision}
    E -->|Fix fields + Approve| F[Verified + audit log + match job]
    E -->|Reject with reason| G[Rejected]
    E -->|Duplicate| H[Merge into existing]
    F --> I[Reminders for existing savers recomputed]
10.4 Deadline notification
sequenceDiagram
    participant Beat as Celery Beat
    participant W as Worker
    participant DB as Postgres
    participant N as Notification service
    participant U as User
    Beat->>W: dispatch_due_reminders (every minute)
    W->>DB: SELECT due reminders FOR UPDATE SKIP LOCKED
    W->>DB: INSERT notification (dedupe_key), mark reminder fired
    W->>N: enqueue send_email(notification_id)
    N->>U: Email (Resend/SMTP)
    N->>DB: UPDATE delivery status / attempts
11. UI/UX Specifications
11.1 Design system
Token
Specification
Typography
Inter (variable) for UI; JetBrains Mono for tabular/ID text. Scale: 12/14/16/18/20/24/30/36. Body 14–16 px, line-height 1.5; headings 600 weight, tight tracking
Color (light)
Background #FFFFFF, surface #FAFAFA, border #E5E7EB, text #0F172A, muted #64748B, primary indigo #4F46E5, success #16A34A, warning #D97706, danger #DC2626
Color (dark)
Background #0B0D12, surface #12151C, border #232733, text #E6E8EE, muted #8A91A5, primary #818CF8 (CSS variables / shadcn theme tokens)
Semantic badges
Eligibility: eligible=green, possibly=amber, unknown=gray, not_eligible=red/muted. Deadline: ≤3d red, ≤7d amber, else neutral. Verification: verified check icon; pending/reported labeled text
Spacing
4 px base: 4/8/12/16/24/32/48; page max width 1200 px; gutters 16 (mobile) / 24 (desktop)
Radius
6 (inputs/buttons), 10 (cards), 999 (badges)
Shadows
Minimal: cards use 1 px borders; popovers 0 8px 24px rgba(0,0,0,.08); no heavy gradients
Buttons
shadcn variants: primary, secondary, ghost, destructive; 36 px height (44 px touch target on mobile)
Forms
React Hook Form + Zod; inline errors beneath fields; labels always visible; autosave on onboarding steps
Cards
Opportunity card: title (2-line clamp), org + category chip, deadline pill, eligibility badge, save toggle
Tables
Admin only; sticky header, sortable columns, row actions menu, keyboard-navigable
Navigation
Desktop: left sidebar (Dashboard, Discover, Saved, Tracker, Calendar, Notifications) + top bar (search, avatar). Mobile: bottom tab bar (5 items) + sheet menu
Motion
150 ms ease for hover/focus; respects prefers-reduced-motion
Dark mode
In MVP via CSS variables (class="dark" on <html>, system default, toggle in settings)
11.2 Page specifications
All pages share: skeleton loaders (not spinners) for lists, a global toast system, an error boundary per route, and retry buttons on query errors (TanStack Query refetch).
#
Page
Layout & components
Main actions
Data
Empty state
Error state
Mobile
1
Landing
Hero (promise), 3-step how-it-works, sample verified cards (static), trust section, FAQ, CTA
Sign up, Log in
Static
n/a
Static fallback
Single column, sticky CTA
2
Sign-up
Centered card: Google button, email, password (strength meter), terms checkbox
Create account
Firebase
n/a
Firebase errors mapped to friendly text
Full width
3
Login
Google, email/password, forgot link
Log in
Firebase
n/a
Wrong credentials; unverified prompt
Full width
4
Forgot password
Email field; success message does not reveal whether the email exists
Send reset
Firebase
n/a
Rate-limit message
Full width
5
Onboarding
4-step wizard, progress bar, back/skip, autosave
Next, Skip optional, Finish
GET/PATCH /me/profile, skills search
n/a
Save-failure banner with retry
One field group per screen
6
Dashboard
Greeting, "Due this week", "Recommended for you" (top 5), tracker summary, profile-completeness nudge
Open item, quick save, mark applied
/me/dashboard aggregate
"Nothing due — explore opportunities"
Per-widget error + retry
Widgets stack
7
Discover
Search bar, filter bar (chips + drawer), sort select, result list, "Load more"
Search, filter, save, open
GET /opportunities (cursor)
"No matches — clear filters"
Retry card
Filters in bottom sheet
8
Opportunity detail
Header (title, org, badges), key facts (deadline countdown, location, mode, compensation), eligibility panel with reasons, description, source link + "Last verified", Report, sticky action bar (Save, Apply ↗, Track)
Save, Apply, Track, Report
GET /opportunities/{id}
404 page
Retry
Sticky bottom action bar
9
Saved
List/grid, filters (category, deadline), sort
Unsave, open, move to tracker
GET /me/saved
"Save opportunities to see them here"
Retry
List
10
Tracker
Status-grouped board (desktop) + table toggle; detail drawer with notes and timeline
Change status, edit notes, set applied date
GET /me/applications
"Track your first application"
Optimistic-update rollback toast
List with status select
11
Calendar & deadlines
Month grid + agenda list, color by urgency; overdue section
Open item, add custom reminder
GET /me/calendar?from&to
"No deadlines in this period"
Retry
Agenda default
12
Notifications
Reverse-chron list, unread dot, All/Unread filter, mark all read
Mark read, open target
GET /me/notifications (cursor)
"You're all caught up"
Retry
List
13
Profile
Sections mirror onboarding, completeness meter
Edit & save
/me/profile
n/a
Field errors
Stacked
14
Account settings
Notification preference matrix, reminder defaults, timezone, theme, export data, delete account (typed confirmation)
Save, delete
/me/settings
n/a
Retry
Stacked
15
Admin dashboard
KPI cards (pending, oldest age, failing sources, open reports), recent audit entries, source health table
Navigate to queues
/admin/overview
"Queue is clear"
Retry
Read-only responsive
16
Verification interface
Split view: sanitized source snapshot + link (left), editable form with per-field confidence chips and duplicate suggestions (right); shortcuts A approve, R reject, N next
Edit, approve, reject, merge, archive
GET /admin/opportunities/{id}/review
n/a
Conflict warning via optimistic version check
Stacked (admin is desktop-first)
11.3 Accessibility checklist
Semantic landmarks; visible focus; color never the only status signal (icons + text); aria-live for toasts and save confirmations; form errors linked via aria-describedby; board drag-and-drop optional with a keyboard-accessible status select as the primary control; automated axe checks in Playwright.
12. Database Schema
12.1 Conventions
• PostgreSQL 16 (Neon). Extensions: pgcrypto (or gen_random_uuid() built-in), pg_trgm, citext.
• All primary keys: id UUID PRIMARY KEY DEFAULT gen_random_uuid() (UUIDv7 can be adopted later for index locality).
• All timestamps: TIMESTAMPTZ, stored UTC. Every table has created_at TIMESTAMPTZ NOT NULL DEFAULT now(); mutable tables also have updated_at (maintained by SQLAlchemy onupdate or a trigger).
• Enumerations are TEXT + CHECK constraints (easier migrations than native ENUM), except categories, which is a table.
• Soft deletion only where history matters (opportunities.archived_at). User-owned data is hard-deleted on account deletion.
• Neon connection: use the pooled endpoint (PgBouncer, transaction mode) for the API and workers, the direct endpoint for Alembic migrations. With psycopg 3 behind PgBouncer transaction mode, disable prepared statements (prepare_threshold=None).
12.2 Tables
users
Purpose: application identity linked to Firebase. Deletion: hard delete cascades to all user-owned tables.
Column
Type
Constraints
id
UUID
PK
firebase_uid
TEXT
NOT NULL, UNIQUE
email
CITEXT
NOT NULL, UNIQUE
email_verified
BOOLEAN
NOT NULL DEFAULT false
role
TEXT
NOT NULL DEFAULT 'student', CHECK in ('student','admin')
status
TEXT
NOT NULL DEFAULT 'active', CHECK in ('active','suspended','deleted')
last_login_at
TIMESTAMPTZ

created_at, updated_at
TIMESTAMPTZ

Indexes: unique on firebase_uid, unique on email.
user_profiles (1:1 with users)
Column
Type
Constraints
user_id
UUID
PK, FK → users(id) ON DELETE CASCADE
full_name
TEXT
NOT NULL, length 1–120
college
TEXT

degree
TEXT
CHECK in controlled list or NULL (btech, be, bca, mca, bsc, msc, mba, other)
branch
TEXT
normalized key (cse, it, ece, …)
current_year
SMALLINT
CHECK BETWEEN 1 AND 6
graduation_year
SMALLINT
CHECK BETWEEN 2020 AND 2040
interests
TEXT[]
DEFAULT '{}'
preferred_category_ids
UUID[]
(denormalized for simplicity; validated in service)
preferred_locations
TEXT[]

work_mode_pref
TEXT
CHECK in ('remote','onsite','hybrid','any')
timezone
TEXT
NOT NULL DEFAULT 'Asia/Kolkata' (validated against IANA list)
onboarding_step
SMALLINT
NOT NULL DEFAULT 0
onboarding_completed_at
TIMESTAMPTZ

skills / user_skills
skills: id, name CITEXT UNIQUE NOT NULL, slug UNIQUE, aliases TEXT[], created_at. user_skills: user_id FK CASCADE, skill_id FK RESTRICT, PK (user_id, skill_id); index on skill_id.
categories
Column
Type
Constraints
id
UUID
PK
slug
TEXT
UNIQUE NOT NULL
name
TEXT
NOT NULL
attribute_schema
JSONB
NULL: JSON-Schema for category-specific attributes
sort_order
INT

is_active
BOOLEAN
DEFAULT true
opportunity_sources
Column
Type
Constraints
id
UUID
PK
name
TEXT
UNIQUE NOT NULL
base_url
TEXT
NOT NULL
source_type
TEXT
CHECK in ('rss','api','html','pdf_feed','manual','submission')
connector_key
TEXT
NOT NULL
config
JSONB
NOT NULL DEFAULT '{}' (selectors, JSON paths, default category/org)
fetch_interval_minutes
INT
CHECK >= 60
rate_limit_per_minute
INT
DEFAULT 10, CHECK > 0
enabled
BOOLEAN
DEFAULT false
robots_checked_at, terms_reviewed_at
TIMESTAMPTZ
enabling requires terms_reviewed_at NOT NULL (CHECK NOT enabled OR terms_reviewed_at IS NOT NULL)
terms_notes
TEXT

reliability_score
NUMERIC(4,3)
CHECK 0..1
last_success_at, last_failure_at
TIMESTAMPTZ

consecutive_failures
INT
DEFAULT 0
etag, last_modified
TEXT
conditional fetch cache
opportunity_source_runs
id, source_id FK CASCADE, started_at, finished_at, status CHECK in ('running','success','partial','failed','skipped_robots','rate_limited'), items_found, items_new, items_changed, http_status, error_message, task_id. Index (source_id, started_at DESC). Retention: 90 days.
opportunities
Column
Type
Constraints
id
UUID
PK
category_id
UUID
FK → categories(id) RESTRICT
title
TEXT
NOT NULL
organization
TEXT
NOT NULL
organization_normalized
TEXT
generated/maintained: lowercase, punctuation-stripped
description
TEXT

summary
TEXT
≤ 280 chars, admin-edited or truncated description
eligibility_text
TEXT
original source wording
eligibility
JSONB
structured: {degrees:[], branches:[], years:[], graduation_years:[], min_cgpa, other:[]}; absent key = unspecified
skills_required
UUID[] / via join table opportunity_skills(opportunity_id, skill_id, is_required)
use the join table
opens_at
TIMESTAMPTZ

deadline_at
TIMESTAMPTZ
NULL = unknown/rolling
deadline_has_time
BOOLEAN
DEFAULT false
is_rolling
BOOLEAN
DEFAULT false
location
TEXT

work_mode
TEXT
CHECK in ('remote','onsite','hybrid') or NULL
compensation_text
TEXT

attributes
JSONB
validated against category schema
application_url
TEXT
CHECK starts with http(s)
source_url
TEXT
NOT NULL (official source page)
canonical_url
TEXT
normalized for dedupe (lowercase host, strip tracking params/fragment)
primary_source_id
UUID
FK → opportunity_sources(id) SET NULL
content_hash
TEXT
SHA-256 of normalized key fields
verification_status
TEXT
NOT NULL DEFAULT 'pending_verification', CHECK in ('pending_verification','verified','rejected','expired','reported')
confidence_score
NUMERIC(4,3)

field_confidence
JSONB
per-field {field: {score, method, verified: bool}}
discovered_at
TIMESTAMPTZ
NOT NULL
published_at
TIMESTAMPTZ
set at first verification
last_checked_at
TIMESTAMPTZ

link_status
TEXT
CHECK in ('ok','broken','unchecked'), DEFAULT 'unchecked'
archived_at
TIMESTAMPTZ
soft delete
duplicate_of_id
UUID
FK self, SET NULL
version
INT
NOT NULL DEFAULT 1 (optimistic concurrency)
search_vector
TSVECTOR
GENERATED ALWAYS AS (weighted title 'A', organization 'B', summary/description 'C') STORED
created_by / updated_by
UUID
FK users SET NULL
Check constraints: deadline_at IS NULL OR opens_at IS NULL OR deadline_at >= opens_at; verification_status <> 'verified' OR (published_at IS NOT NULL).
Indexes: GIN on search_vector; GIN trigram on title and organization_normalized; partial B-tree (deadline_at) WHERE verification_status='verified' AND archived_at IS NULL; (category_id, published_at DESC) partial on verified; unique partial (canonical_url) WHERE archived_at IS NULL AND duplicate_of_id IS NULL; (verification_status, confidence_score) for the admin queue; (content_hash).
Deletion policy: never hard-deleted by normal admin actions (archive instead); hard delete only through a maintenance command. FKs from user data use ON DELETE RESTRICT/CASCADE as listed per table.
opportunity_skills
opportunity_id FK CASCADE, skill_id FK RESTRICT, is_required BOOLEAN DEFAULT true, PK (opportunity_id, skill_id).
opportunity_raw_items (staging; merge into extraction_jobs payload if you prefer fewer tables)
id, source_id FK CASCADE, external_id TEXT, source_url, fetched_at, content_type, raw_payload TEXT (capped 500 KB, sanitized), content_hash, opportunity_id FK SET NULL. Unique (source_id, external_id) when external_id is present, else unique (source_id, content_hash). Retention: 30 days for payloads (keep hash).
extraction_jobs
id, raw_item_id FK CASCADE, status CHECK in ('queued','running','succeeded','needs_review','failed'), stage TEXT (fetch/parse/extract/validate/dedupe/score), extracted JSONB, errors JSONB, attempts INT, started_at, finished_at, idempotency_key UNIQUE. Index (status, created_at).
opportunity_submissions (user/community submissions, P1 UI; table in MVP)
id, submitted_by FK users SET NULL, url TEXT NOT NULL, title, notes, status CHECK in ('pending','accepted','rejected','duplicate'), opportunity_id FK SET NULL, reviewed_by, reviewed_at, created_at. Rate-limited to 5/day/user.
opportunity_verifications (append-only history)
id, opportunity_id FK CASCADE, actor_user_id FK SET NULL (NULL = system), action CHECK in ('created','approved','rejected','edited','expired','reported','report_dismissed','reopened','archived','merged','recheck_changed'), from_status, to_status, changes JSONB ({field: {old, new}}), reason TEXT, created_at. Index (opportunity_id, created_at DESC). Never updated or deleted.
opportunity_reports
id, opportunity_id FK CASCADE, reporter_id FK users SET NULL, reason CHECK in ('fake_or_scam','expired_or_closed','incorrect_deadline','incorrect_eligibility','misleading_information','broken_application_link','duplicate_opportunity','suspicious_organization','other','scam','expired','wrong_deadline','broken_link','duplicate'), details TEXT (≤ 1,000), evidence_url TEXT (≤ 2,048), status CHECK in ('open','under_review','resolved','dismissed','confirmed'), resolution CHECK in ('opportunity_corrected','opportunity_expired','opportunity_rejected','opportunity_hidden','duplicate_confirmed','no_issue_found','insufficient_evidence','other'), admin_notes TEXT (≤ 2,000), assigned_admin_id FK users SET NULL, resolved_by, resolved_at. Partial unique `(opportunity_id, reporter_id, reason)` while `status IN ('open','under_review')` (see DEC-015).
saved_opportunities
id, user_id FK CASCADE, opportunity_id FK CASCADE, created_at. UNIQUE (user_id, opportunity_id); index (user_id, created_at DESC).
applications
Column
Type
Constraints
id
UUID
PK
user_id
UUID
FK CASCADE, NOT NULL
opportunity_id
UUID
FK → opportunities RESTRICT, NOT NULL
status
TEXT
CHECK in ('interested','saved','preparing','applied','shortlisted','interviewing','selected','rejected','expired')
applied_at
TIMESTAMPTZ
CHECK: NULL unless status in later stages (soft; enforced in service)
notes
TEXT
length ≤ 5000
application_url
TEXT
optional override
created_at, updated_at
TIMESTAMPTZ

UNIQUE (user_id, opportunity_id); indexes (user_id, status), (user_id, updated_at DESC), (user_id, applied_at DESC), (opportunity_id). A saved opportunity and its tracker row are separate concepts (see DEC-012): save is a bookmark (saved_opportunities), track is an application record. Saving never auto-creates an application, and unsaving does not delete the application.
application_status_history
id, application_id FK CASCADE, actor_user_id FK SET NULL, from_status, to_status, note, changed_at. Index (application_id, changed_at), (actor_user_id).
reminders
Column
Type
Constraints
id
UUID
PK
user_id
UUID
FK CASCADE
opportunity_id
UUID
FK CASCADE
kind
TEXT
CHECK in ('default','custom')
offset_minutes
INT
minutes before deadline (NULL for absolute custom)
deadline_snapshot
TIMESTAMPTZ
the deadline the reminder was computed from
fire_at
TIMESTAMPTZ
NOT NULL
status
TEXT
CHECK in ('scheduled','fired','cancelled','skipped')
dedupe_key
TEXT
UNIQUE NOT NULL
Index: partial (fire_at) WHERE status='scheduled' (drives the dispatcher).
notifications
Column
Type
Constraints
id
UUID
PK
user_id
UUID
FK CASCADE
type
TEXT
CHECK in ('deadline_reminder','deadline_changed','application_reminder','new_matching_opportunity','weekly_digest','system')
title, body
TEXT

data
JSONB
links/ids (opportunity_id, etc.)
channel
TEXT
CHECK in ('in_app','email','telegram')
status
TEXT
CHECK in ('pending','sent','failed','skipped'), DEFAULT 'pending'
attempts
INT
DEFAULT 0
last_error
TEXT

scheduled_for, sent_at
TIMESTAMPTZ

read_at
TIMESTAMPTZ
in-app read state
dedupe_key
TEXT
UNIQUE NOT NULL (includes channel)
Indexes: (user_id, created_at DESC), partial (user_id) WHERE read_at IS NULL AND channel='in_app', partial (status, scheduled_for) WHERE status IN ('pending','failed'). Retention: 90 days.
notification_preferences
user_id FK CASCADE, type, channel, enabled BOOLEAN; PK (user_id, type, channel). Also reminder_defaults JSONB on user_profiles (e.g., [10080, 4320, 1440, 0]), email_digest_day SMALLINT.
user_opportunity_matches
user_id FK CASCADE, opportunity_id FK CASCADE, eligibility_status CHECK in (4 values), score SMALLINT 0..100, reasons JSONB, score_breakdown JSONB, missing_info JSONB, algorithm_version TEXT, profile_version INT, opportunity_version INT, computed_at TIMESTAMPTZ. PK (user_id, opportunity_id); indexes: (user_id, eligibility_status, score DESC), (user_id, score DESC), (opportunity_id). (Extended via Alembic migration 0002_p1_07_matching.)
audit_logs (append-only)
id, actor_user_id FK SET NULL, action TEXT, entity_type, entity_id UUID, before JSONB, after JSONB, ip INET, user_agent TEXT, created_at. Index (entity_type, entity_id), (actor_user_id, created_at DESC). The app DB role has INSERT/SELECT only on this table (no UPDATE/DELETE grants).
12.3 Tracking updates without losing history
Current state lives in opportunities; every meaningful change is recorded as an opportunity_verifications row holding a field-level diff, so the full lifecycle of a deadline (e.g., "Dec 10 → Dec 15, changed by admin X, reason: organizer extended") is reconstructable. version supports optimistic locking in the admin UI. Raw source snapshots are retained briefly for debugging; hashes persist.
12.4 Duplicate prevention (schema level)
• Unique partial index on canonical_url (non-archived, non-duplicate).
• UNIQUE (source_id, external_id) or (source_id, content_hash) on raw items prevents re-ingesting the same payload.
• Fuzzy matching (§9.6) uses the trigram indexes; merges set duplicate_of_id, move saved_opportunities/applications/reminders to the survivor in one transaction (conflicts on (user_id, opportunity_id) resolved by keeping the more advanced application status), and log a merged verification event.
13. ER Diagram
erDiagram
    users ||--|| user_profiles : has
    users ||--o{ user_skills : has
    skills ||--o{ user_skills : tagged
    users ||--o{ saved_opportunities : saves
    users ||--o{ applications : tracks
    users ||--o{ reminders : owns
    users ||--o{ notifications : receives
    users ||--o{ notification_preferences : sets
    users ||--o{ user_opportunity_matches : scored
    users ||--o{ opportunity_reports : files
    users ||--o{ audit_logs : acts
    users ||--o{ opportunity_submissions : submits
    categories ||--o{ opportunities : classifies
    opportunity_sources ||--o{ opportunity_source_runs : runs
    opportunity_sources ||--o{ opportunity_raw_items : yields
    opportunity_raw_items ||--o{ extraction_jobs : processed_by
    opportunity_sources ||--o{ opportunities : primary_source
    opportunities ||--o{ opportunity_skills : requires
    skills ||--o{ opportunity_skills : used_in
    opportunities ||--o{ opportunity_verifications : history
    opportunities ||--o{ opportunity_reports : reported
    opportunities ||--o{ saved_opportunities : saved_as
    opportunities ||--o{ applications : applied_as
    opportunities ||--o{ reminders : triggers
    opportunities ||--o{ user_opportunity_matches : matched
    opportunities ||--o| opportunities : duplicate_of
    applications ||--o{ application_status_history : timeline
    users {
        uuid id PK
        text firebase_uid UK
        citext email UK
        text role
    }
    opportunities {
        uuid id PK
        text title
        text organization
        timestamptz deadline_at
        text verification_status
        text canonical_url
        tsvector search_vector
    }
    applications {
        uuid id PK
        uuid user_id FK
        uuid opportunity_id FK
        text status
    }
    reminders {
        uuid id PK
        timestamptz fire_at
        text dedupe_key UK
    }
14. API Specifications
14.1 Conventions
• Base path /v1; JSON only; Content-Type: application/json; times in ISO 8601 UTC (2026-12-15T18:29:59Z); IDs are UUID strings.
• Auth levels: Public (no token), User (valid Firebase ID token + active user), Verified (User + email_verified), Admin (User + users.role='admin' read from DB).
• Authorization header: Authorization: Bearer <Firebase ID token>. Failure → 401 invalid_token. Valid token but forbidden → 403.
• Ownership: user-scoped routes live under /me/...; the user ID is never in the URL or body. Accessing another user's record returns 404 (not 403) to avoid leaking existence.
• Error envelope (all non-2xx):
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed",
    "details": [{"field": "current_year", "issue": "must be between 1 and 6"}],
    "request_id": "01J..."
  }
}
Status
code
When
400
bad_request
Malformed request
401
invalid_token / token_expired
Missing, invalid, expired or revoked token
403
forbidden / email_not_verified
Not allowed
404
not_found
Missing or not owned
409
conflict / version_conflict
Duplicates, optimistic-lock failure
422
validation_error
Pydantic validation
429
rate_limited
Includes Retry-After
500
internal_error
Unhandled (never leaks stack traces)
• Cursor pagination: ?limit=20&cursor=<opaque>; max limit 50. Response: {"items": [...], "next_cursor": "eyJ..." | null}. Cursors are base64url-encoded keyset values (sort_value, id) and signed (HMAC) to prevent tampering.
• Rate limits (SlowAPI or Redis-backed limiter, per user/IP): general 120 req/min; search 60/min; submissions 5/day; reports 10/day; auth sync 30/min; admin 300/min.
• Idempotency & Conflict Semantics: DELETE and saved-bookmark creation (`POST /v1/me/saved-opportunities/{id}`) are idempotent (returning `200` on repeated save); `POST /v1/me/applications` creates a new tracker record (`201`) and returns `409 conflict` if `(user_id, opportunity_id)` is already tracked (see DEC-012).
14.2 Endpoint catalogue
Authentication and user
Method
URL
Purpose
Auth
Request
Response
Errors
POST
/v1/auth/sync
Verify token, upsert user, return state
User
none (token only)
UserOut {id, email, email_verified, role, onboarding_completed}
401
GET
/v1/me
Current user + profile summary
User
—
MeOut
401
DELETE
/v1/me
Delete account and data (also deletes Firebase user via Admin SDK)
User
{confirm: "DELETE"}
204
400, 401
GET
/v1/me/export
Export own data as versioned JSON attachment (`schema_version: "1.0.0"`; rate-limited 5/hour)
User
—
Versioned JSON download
401, 429
Student profile
Method
URL
Purpose
Auth
Request
Response
Errors
GET
/v1/me/profile
Read profile
User
—
ProfileOut
401
PATCH
/v1/me/profile
Partial update (onboarding steps and edits)
User
ProfilePatch (all optional)
ProfileOut
422
PUT
/v1/me/skills
Replace skill set (max 30)
User
{skill_ids: [uuid]}
{skills: [...]}
422 (unknown skill)
GET
/v1/skills?q=py&limit=10
Skill typeahead
User
query
{items:[{id,name}]}
—
GET
/v1/me/settings
Notification prefs, reminder defaults, timezone
User
—
SettingsOut
401
PATCH
/v1/me/settings
Update settings
User
SettingsPatch
SettingsOut
422
Validation: full_name 1–120; current_year 1–6; graduation_year 2020–2040 and ≥ current calendar year − 1; timezone in IANA list; arrays ≤ 30 items; reminder_defaults each in {0..43200 minutes}, ≤ 6 entries.
Opportunities, categories, search
Method
URL
Purpose
Auth
Request (query)
Response
Errors
GET
/v1/opportunities
Feed with search, filters, sort
Public (match data only if token present)
q, category[], deadline_from, deadline_to, deadline_within_days, no_deadline, location, work_mode[], skill[], eligibility[], min_score, sort=relevance|deadline|newest, limit, cursor
Page[OpportunityCard]
422
GET
/v1/opportunities/{id}
Detail + (if authed) match, saved/tracked flags
Public/User
—
OpportunityDetail
404
POST
/v1/opportunities/{id}/report
Report a listing
Verified
{reason, details?}
201 {id}
409 duplicate, 429
POST
/v1/opportunity-submissions
Submit a URL
Verified
{url, title?, notes?}
201
422 (SSRF/URL invalid), 429
GET
/v1/categories
Active categories
Public
—
{items:[...]}
—
GET
/v1/filters/meta
Filter option counts (categories, work modes, top skills)
Public
—
FilterMeta
—
Public endpoints only return verified, non-expired, non-archived (and non-scam reported) items. `sort=relevance` ranks persisted matches by eligibility tier + score when authenticated and falls back to `newest` when anonymous; filtering by `eligibility[]` or `min_score` requires authentication.
Eligibility matching
Method
URL
Purpose
Auth
Response
GET
/v1/me/matches
Paginated persisted matches (`eligibility_status[]`, `min_score`, `sort=score|relevance|newest|deadline`, `cursor`)
User
UserMatchesPageOut
POST
/v1/me/matches/refresh
Rate-limited synchronous bounded-batch match recalculation for current user
User
MatchRefreshOut
GET
/v1/opportunities/{opportunity_id}/match
Full eligibility status, breakdown, reasons, and missing info warnings for one opportunity
User
MatchResultOut
GET
/v1/me/matches/{opportunity_id}
Student-scoped alias returning MatchResultOut
User
MatchResultOut
Saved opportunities
Method
URL
Purpose
Auth
Request
Response
Errors
POST
/v1/me/saved-opportunities/{opportunity_id}
Save (idempotent; /v1/me/saved/{opportunity_id} alias)
User
—
200 SavedStatusOut
404
DELETE
/v1/me/saved-opportunities/{opportunity_id}
Unsave (idempotent; /v1/me/saved/{opportunity_id} alias)
User
—
204
—
GET
/v1/me/saved-opportunities
List with filters (category[], deadline_within_days, no_deadline, q, sort; /v1/me/saved alias)
User
query
SavedOpportunityPageOut
—
Applications (tracker)
Method
URL
Purpose
Auth
Request
Response
Errors
POST
/v1/me/applications
Start tracking
User
ApplicationCreateIn {opportunity_id, status?, applied_at?, notes?, application_url?}
201 ApplicationDetailOut
404, 409, 422
GET
/v1/me/applications
List (status[], category[], q, sort, cursor)
User
query
ApplicationPageOut
—
GET
/v1/me/applications/{id}
Detail + chronological history
User
—
ApplicationDetailOut
404
PATCH
/v1/me/applications/{id}
Update status/notes/applied_at/url
User
ApplicationUpdateIn
ApplicationDetailOut
404, 422
DELETE
/v1/me/applications/{id}
Stop tracking
User
—
204
404
GET
/v1/me/tracker-summary
Dashboard counts, upcoming deadlines, recent updates
User
—
TrackerSummaryOut
—
Reminders and calendar
Method
URL
Purpose
Auth
Request
Response
GET
/v1/me/reminders?opportunity_id=
List reminders
User
query
{items:[ReminderOut]}
POST
/v1/me/reminders
Create custom reminder
User
{opportunity_id, offset_minutes? , fire_at?} (exactly one)
201 ReminderOut
DELETE
/v1/me/reminders/{id}
Cancel reminder
User
—
204
GET
/v1/me/calendar?from=2026-12-01&to=2026-12-31
Deadlines of saved/tracked items in range (max 92 days)
User
query
{items:[{opportunity_id,title,deadline_at,has_time,application_status}]}
GET
/v1/me/dashboard
Aggregates: due this week, overdue, tracker counts, top recs
User
—
DashboardOut
Notifications
Method
URL
Purpose
Auth
Response
GET
/v1/me/notifications?unread=true&cursor=
In-app notifications
User
Page[NotificationOut]
GET
/v1/me/notifications/unread-count
Badge count
User
{count}
POST
/v1/me/notifications/{id}/read
Mark read
User
204
POST
/v1/me/notifications/read-all
Mark all read
User
204
Admin (all Admin; every mutating route writes audit_logs)
Method
URL
Purpose
GET
/v1/admin/overview
KPIs: pending count, oldest pending, failing sources, open reports
GET
/v1/admin/opportunities?status=&source_id=&q=&sort=confidence
Review/queue listing
POST
/v1/admin/opportunities
Create manually (source manual)
GET
/v1/admin/opportunities/{id}/review
Full record + raw snapshot + confidences + duplicate suggestions + history
PATCH
/v1/admin/opportunities/{id}
Edit fields (version required → 409 on conflict)
POST
/v1/admin/opportunities/{id}/approve
Verify and publish
POST
/v1/admin/opportunities/{id}/reject
Reject (reason required)
POST
/v1/admin/opportunities/{id}/archive
Soft-remove
POST
/v1/admin/opportunities/{id}/merge
{into_id} merge duplicates
GET
/v1/admin/reports?status=open
Reported listings
POST
/v1/admin/reports/{id}/resolve
{decision: dismiss|confirm, note}
GET/POST/PATCH
/v1/admin/categories[/{id}]
Manage categories
GET
/v1/admin/extraction-failures
Failed/needs-review jobs
GET
/v1/admin/submissions / POST .../{id}/accept|reject
Submission queue
GET
/v1/admin/audit-logs
Immutable audit viewer (filters, sort, server-redacted; `GET /v1/admin/audit-logs/{id}` detail)
Admin
GET
/v1/admin/analytics/overview?date_from=&date_to=
SQL-aggregated platform totals, breakdowns, ingestion health, and window trends (`DEC-017`)
Source management (Admin)
Method
URL
Purpose
GET
/v1/admin/sources
List with health fields
POST
/v1/admin/sources
Create (starts enabled=false)
PATCH
/v1/admin/sources/{id}
Update config; enabling requires terms_reviewed_at
POST
/v1/admin/sources/{id}/run
Trigger an immediate run (rate-limited to 1/10 min)
GET
/v1/admin/sources/{id}/runs
Run history
POST
/v1/admin/sources/{id}/test
Dry-run fetch+parse, nothing persisted
Health: GET /healthz (liveness) and GET /readyz (DB + Redis check), Public.
14.3 Example payloads
GET /v1/opportunities?category=hackathons&work_mode=remote&sort=relevance&limit=2 (authenticated)
{
  "items": [
    {
      "id": "0f3c9c3e-5a52-4a2f-9e33-7c1c5c2f0a11",
      "title": "Example Open Hackathon 2027",
      "organization": "Example Org",
      "category": {"slug": "hackathons", "name": "Hackathons"},
      "summary": "48-hour online hackathon for students.",
      "deadline_at": "2026-12-20T18:29:59Z",
      "deadline_has_time": false,
      "days_remaining": 15,
      "location": null,
      "work_mode": "remote",
      "eligibility_summary": "Open to all college students",
      "verification_status": "verified",
      "last_verified_at": "2026-12-03T10:12:00Z",
      "match": {"status": "eligible", "score": 82},
      "is_saved": false
    }
  ],
  "next_cursor": "eyJrIjoiODIiLCJpZCI6IjBmM2M..."
}
PATCH /v1/me/profile request / response
{ "degree": "btech", "branch": "cse", "current_year": 3, "graduation_year": 2027 }
{ "full_name": "Aarav Sharma", "degree": "btech", "branch": "cse", "current_year": 3,
  "graduation_year": 2027, "timezone": "Asia/Kolkata", "onboarding_completed": false }
GET /v1/me/matches/{id}
{
  "status": "possibly_eligible",
  "score": 64,
  "reasons": [
    {"criterion": "degree", "result": "pass", "text": "Open to B.Tech/B.E.; you selected B.Tech"},
    {"criterion": "graduation_year", "result": "unknown", "text": "Your graduation year is not set"},
    {"criterion": "skills", "result": "partial", "text": "You have 2 of 3 required skills (missing: Docker)"}
  ]
}
PATCH /v1/me/applications/{id}
{ "status": "applied", "applied_at": "2026-12-04T09:00:00Z", "notes": "Submitted via portal; resume v3" }
POST /v1/admin/opportunities/{id}/approve
{ "version": 4, "note": "Deadline confirmed on official page" }
{ "id": "0f3c...", "verification_status": "verified", "published_at": "2026-12-05T08:30:00Z", "version": 5 }
Error example (409): {"error":{"code":"version_conflict","message":"Opportunity was modified by another admin","details":{"current_version":5},"request_id":"..."}}
15. System Architecture
15.1 High-level architecture
flowchart LR
    subgraph Client
        FE[React SPA\nVite + TS]
        FB[Firebase Client SDK]
    end
    subgraph Backend[Backend modular monolith]
        API[FastAPI API]
        W[Celery workers]
        B[Celery Beat]
    end
    FE --> FB
    FB -->|ID token| FE
    FE -->|HTTPS + Bearer token| API
    API -->|verify token| FA[Firebase Admin SDK]
    API --> PG[(Neon Postgres)]
    API --> R[(Redis)]
    B --> R
    R --> W
    W --> PG
    W -->|permitted fetches| SRC[Public sources: RSS, APIs, official pages]
    W --> EM[Email provider]
15.2 Backend architecture (modular monolith)
Layers per module: router (HTTP) → service (business rules, transactions) → repository (SQLAlchemy queries) → models. Pydantic schemas live in each module. Cross-module calls go through service interfaces, not direct model access, so a module can be extracted later if ever needed.
• Modules: auth, users, profiles, catalog (categories, skills), opportunities, ingestion (connectors, extraction pipeline), matching, saved, applications, reminders, notifications, admin, analytics.
• Cross-cutting: core/config.py (pydantic-settings), core/security.py (token verification, dependencies), core/db.py (engine, session), core/errors.py, core/logging.py, core/rate_limit.py.
• Sessions: SQLAlchemy 2.0 sync sessions with psycopg 3 are acceptable and simpler for Celery sharing; async API sessions are optional. Decision: sync SQLAlchemy in both API and workers for MVP (one code path, easier testing; FastAPI runs sync endpoints in a threadpool). Revisit if concurrency demands.
• Transactions: one session per request (dependency); services commit; workers open a session per task and commit per unit of work.
15.3 Frontend architecture
• Vite + React + TS strict. Routing: React Router (data router) with RequireAuth, RequireOnboarded, RequireAdmin guards (UX only).
• Server state: TanStack Query (query keys per resource, optimistic updates for save/status changes, retry with backoff for GETs only). Client state: minimal (auth context, theme).
• Forms: React Hook Form + Zod (schemas shared in src/schemas, mirrored with backend validation rules).
• API layer: a typed apiClient that injects a fresh ID token (auth.currentUser.getIdToken()), maps the error envelope, and on 401 forces a token refresh once then signs out. Types generated from FastAPI OpenAPI (openapi-typescript) to prevent drift.
• UI: shadcn/ui components, Tailwind tokens, Lucide icons; feature folders (features/opportunities, features/tracker, …).
15.4 Authentication flow
sequenceDiagram
    participant U as User
    participant FE as React App
    participant FB as Firebase Auth
    participant API as FastAPI
    participant DB as Neon Postgres
    U->>FE: Sign in (Google or email/password)
    FE->>FB: signInWith...
    FB-->>FE: ID token (1h) + refresh token
    FE->>API: POST /v1/auth/sync (Bearer ID token)
    API->>FB: verify_id_token (Admin SDK, certs cached)
    API->>DB: UPSERT users ON CONFLICT (firebase_uid)
    API-->>FE: user + onboarding state
    FE->>API: Subsequent requests with fresh token
    Note over API: role read from DB on every request (cached max 60s)
Details: the verifier checks signature, exp, aud (project ID), iss; rejects tokens for disabled users; uses check_revoked=True on account deletion, email change and admin routes. email_verified is read from the token claim and mirrored to users. Email/password users with email_verified=false can browse and onboard but cannot report, submit, or receive emails.
15.5 Opportunity ingestion flow
flowchart TD
    A[Beat: schedule_due_sources every 15 min] --> B[Select enabled sources due for fetch]
    B --> C[fetch_source task per source]
    C --> D{robots + rate limit OK?}
    D -->|No| X[Record skipped run]
    D -->|Yes| E[Fetch with conditional headers]
    E --> F{Changed?}
    F -->|No 304 / same hash| Y[Update last_checked only]
    F -->|Yes| G[Store raw items]
    G --> H[extract_item task]
    H --> I[Normalize + parse fields + eligibility]
    I --> J[validate_urls task]
    J --> K[Duplicate detection]
    K --> L[Confidence score]
    L --> M[Opportunity pending_verification]
    M --> N[Admin review queue]
15.6 Deployment architecture
flowchart LR
    Dev[GitHub repo] -->|Actions: test + build| CI[CI]
    CI -->|deploy| V[Vercel / Cloudflare Pages: frontend]
    CI -->|deploy| BE[Render: API web service]
    CI -->|deploy| WK[Render or VM: Celery worker + Beat]
    BE --> N[(Neon Postgres)]
    WK --> N
    BE --> RD[(Redis)]
    WK --> RD
    V -->|HTTPS| BE
See §24 for the environment matrix (local, free-tier, production).
16. Background Processing Architecture
16.1 Setup
• Broker: Redis (db 0). Result backend: none (results are not needed; state lives in Postgres). Beat: a single instance (never scale Beat past 1; use a Redis lock or celery-redbeat if you ever need failover).
• Queues: ingest (fetch/extract/OCR, slow, low concurrency), default (matching, validation), notify (reminders, email; highest priority, isolated so ingestion backlogs never delay reminders).
• Worker config: acks_late=True, task_reject_on_worker_lost=True, worker_prefetch_multiplier=1, soft/hard time limits per task, broker_connection_retry_on_startup=True. Free-tier memory (512 MB) → run one worker process with --concurrency=2 for ingest, and a second with --concurrency=2 for default,notify; or a single worker consuming all queues at the start.
• Idempotency rule: every task takes IDs (not payloads), re-reads current state, and checks a natural idempotency key or unique constraint before side effects. Tasks may run twice safely.
• Logging: structured JSON with task_name, task_id, entity_id, duration_ms, outcome. A job_events-style summary is stored on opportunity_source_runs / extraction_jobs for admin visibility.
• Redis-free fallback (documented): if no free Redis is available, run Celery with a Postgres/SQLAlchemy broker only in local dev. Production keeps Redis; Upstash-like HTTP-metered Redis is not recommended for Celery because polling consumes the request quota.
16.2 Beat schedule
Schedule
Task
Queue
every 15 min
schedule_due_sources
ingest
every 1 min
dispatch_due_reminders
notify
every 5 min
send_pending_notifications (emails; retries)
notify
every 15 min
retry_failed_notifications
notify
hourly
detect_expired_opportunities
default
every 6 h
recheck_upcoming_deadlines (P1)
ingest
daily 02:00 IST
schedule_reminders_backfill (safety net)
default
daily 03:00 IST
cleanup_old_data (raw payloads, runs, old notifications)
default
weekly Sun 18:00 IST
generate_weekly_digests (P1)
notify
every 10 min
heartbeat (writes timestamp to Redis; alert if stale)
default
16.3 Task specifications
#
Task
Trigger
Input
Processing
Output / DB changes
Retry & failure
Logging
1
schedule_due_sources
Beat
none
Select enabled sources where now() - last_success_at >= interval (and no run running); enqueue fetch_source with a jitter
Enqueues tasks
None (re-runs next tick)
Count enqueued
2
fetch_source(source_id)
#1 or admin
source id
Create opportunity_source_runs row (status running); robots check; rate-limited fetch with ETag; connector fetch(); upsert raw items by (source_id, external_id/content_hash); enqueue extract_item for new/changed
Run row finalised; opportunity_raw_items; source health fields
autoretry_for=(httpx.TransportError, 5xx), exponential backoff 1–30 min, max 3; 4xx → no retry, increment consecutive_failures; ≥ 5 → disable + alert
Run summary
3
extract_item(raw_item_id)
#2
raw item id
Content-type detection; dispatch to HTML / PDF / OCR extractor (tasks 4–6); normalise; field extraction; eligibility parse; date parse
extraction_jobs row updated with extracted JSON
Retry 2× on transient errors; parse errors → job failed, visible in admin
Per-field results
4
process_html (sync function within #3)
#3
HTML
BeautifulSoup/lxml, remove boilerplate, apply connector selectors, JSON-LD
Text + candidates
n/a
—
5
process_pdf(raw_item_id)
#3 for PDFs
PDF bytes (≤ 10 MB, ≤ 30 pages)
Text extraction in a subprocess with timeout 30 s and memory limit; if text < 200 chars, flag needs_ocr
Text
Timeout → failed job
Pages, chars
6
process_ocr(raw_item_id) (P1)
#5/images
Image or scanned PDF pages
Tesseract (eng, optional hin) with preprocessing; confidence from OCR engine; OCR-derived fields capped at 0.6 confidence and always routed to manual review
Text + OCR confidence
1 retry; failure → needs_review
Avg conf
7
validate_urls(opportunity_id)
After #3 and on recheck
opportunity id
SSRF-safe HEAD/GET (redirects ≤ 3, timeout 8 s, size cap); record final URL and status
link_status, application_url canonicalised
Retry on timeout × 2; persistent failure → broken
Status code
8
detect_duplicates(opportunity_id)
After #7
id
Exact + fuzzy rules (§9.6)
duplicate_of_id suggestion or link; verification event
Idempotent
Candidates
9
score_and_route(opportunity_id)
After #8
id
Compute confidence (§9.4); create/refresh Opportunity as pending_verification
opportunities row, verification event created
Idempotent upsert on canonical_url
Score
10
detect_expired_opportunities
Beat hourly
none
UPDATE ... SET verification_status='expired' WHERE verified AND deadline_at < now(); mark applications of interested/saved/preparing as expired; cancel reminders
Status updates + history rows
Bulk idempotent
Rows affected
11
recheck_upcoming_deadlines (P1)
Beat
none
For verified items with deadline within 14 days and last_checked_at older than 24 h and a source that permits it: re-fetch and compare deadline/URL
If changed: set to pending_verification with diff, flag admin; broken link → link_status
Per-source backoff
Diffs
12
detect_deadline_change (called from admin edit & #11)
Event
opportunity id, old/new deadline
Cancel reminders for old deadline_snapshot; create new; enqueue notify_deadline_changed for affected users (saved/tracked, not applied/rejected)
reminders, notifications
Idempotent via dedupe keys
Users affected
13
schedule_reminders(user_id, opportunity_id)
Save/track action, profile change, deadline change
ids
Compute fire_at = deadline - offset in UTC (day-of reminder at 09:00 in user TZ); skip past times; INSERT ... ON CONFLICT (dedupe_key) DO NOTHING
reminders
Idempotent
Count
14
dispatch_due_reminders
Beat 1 min
none
Lock due rows (FOR UPDATE SKIP LOCKED, batch 200); skip if application acted; create notifications per enabled channel (dedupe_key unique); mark fired
notifications, reminders
A crash mid-batch rolls back, retried next minute
Batch size, lag
15
send_email(notification_id)
#14, digests
id
Load notification + user; check email_verified and preference; render template; send through EmailProvider; update status
notifications.status/attempts/sent_at/last_error
Retries: 1 min, 5 min, 30 min, 3 h (max 5); permanent errors (hard bounce, invalid address) → failed, no retry; provider quota exhausted → defer (skipped_quota, retry next day)
Provider message ID
16
retry_failed_notifications
Beat
none
Re-enqueue failed with attempts < max and non-permanent error
—
—
Count
17
match_user(user_id) / match_opportunity(opportunity_id)
Profile change / publish
id
Recompute user_opportunity_matches; for newly published, find newly eligible/possibly users who opted in and enqueue new_matching_opportunity (max 3/day/user)
user_opportunity_matches, notifications
Idempotent; chunked in batches of 500
Count
18
generate_weekly_digests (P1)
Beat weekly
none
Per user in chunks: top 5 new matches + upcoming deadlines; dedupe_key = digest:{user}:{iso_week}
notifications → email
Per-user failures isolated
Sent/failed
19
cleanup_old_data
Beat daily
none
Purge raw payloads > 30 d, source runs > 90 d, notifications > 90 d, expired reports
Deletes
Safe to re-run
Counts
16.4 Reducing unnecessary requests
Conditional GET (ETag/Last-Modified), content-hash short-circuit (no extraction if the hash is unchanged), per-source minimum interval of 1 h (default 6 h), jitter, per-domain concurrency of 1, robots.txt cached 24 h, no re-validation of URLs checked within 24 h, and adaptive backoff (interval doubles after unchanged runs, up to 24 h; resets on a change).
17. Security and Privacy
17.1 Requirements matrix
Area
Requirement
Firebase token verification
Verify signature/exp/aud/iss on every private request; cache Google public certs; reject on any failure; constant error messages; clock-skew tolerance ≤ 10 s
Authorization
Central dependencies get_current_user, require_verified, require_admin; admin check against DB role; deny by default (routes without a dependency fail an automated test that scans the router)
Resource ownership
Every user-owned query includes WHERE user_id = :current_user_id; repositories for user data require a user_id argument; cross-user access tests are mandatory (§18)
Input validation
Pydantic strict models, length caps, enums, URL schemes allowlist; reject unknown fields (extra='forbid') on write models
SQL injection
SQLAlchemy parameterized queries only; no string-built SQL; full-text queries via websearch_to_tsquery with bound parameters
XSS
React escapes by default; never use dangerouslySetInnerHTML for fetched content; opportunity descriptions are stored and rendered as plain text (newlines → paragraphs); links rendered with rel="noopener noreferrer nofollow ugc" and target="_blank"; strict CSP (default-src 'self'; allow Firebase and API origins)
CSRF
API uses Bearer tokens in headers (not cookies), so classic CSRF does not apply; do not introduce cookie sessions. CORS restricted to known origins; no wildcard with credentials
SSRF (submitted/fetched URLs)
Allow only http/https on ports 80/443; resolve DNS and reject private, loopback, link-local, CGNAT and metadata ranges (127/8, 10/8, 172.16/12, 192.168/16, 169.254/16, ::1, fc00::/7); re-validate every redirect hop (max 3); pin the resolved IP for the connection; timeouts (connect 5 s, read 10 s); response size cap 5 MB (HTML) / 10 MB (PDF); no file://, gopher://; fetch only from workers, never from the API request path
Malicious files
Content sniffing by magic bytes; size and page limits; parse PDFs/images in a sandboxed subprocess with CPU/memory/time limits; never execute or serve fetched files to users; store extracted text only; strip HTML to text before storage
File uploads
None in MVP (no avatars, no resume uploads) — explicitly out of scope to reduce attack surface
Rate limiting
Redis-backed per-IP and per-user limits (§14.1); stricter on /auth/sync, reports, submissions; Firebase handles its own auth throttling
Secrets
Environment variables in the host's secret store; .env git-ignored; .env.example committed with placeholders; Firebase service-account JSON supplied as a base64 env var, never committed; rotate on exposure; separate secrets per environment; GitHub secret scanning enabled
Transport
HTTPS everywhere (HSTS), TLS to Neon (sslmode=require), Redis TLS if managed
CORS
Allowlist: production frontend origin, preview origin pattern (explicit), localhost in dev only
Database access
Least-privilege DB roles: app_rw (CRUD), migrator (DDL), audit table INSERT/SELECT only; no superuser in the app; Neon IP allow-list if available; connection pooling via Neon pooler
Audit logging
All admin mutations, role changes, source enable/disable, merges, deletions, account deletions; append-only; includes actor, IP, before/after
Headers
X-Content-Type-Options: nosniff, Referrer-Policy: strict-origin-when-cross-origin, Permissions-Policy minimal, X-Frame-Options: DENY
Dependency hygiene
Dependabot, pip-audit and npm audit in CI
Logging privacy
Never log tokens, emails in plaintext at INFO, or request bodies
Never exposed
Firebase service account, DB URL, SMTP/Resend keys, Redis URL, signing secrets — server-side only; the frontend contains only the public Firebase web config
17.2 Treating third-party content as hostile
Fetched content is untrusted data: it is never interpreted as instructions, templates or code; it is length-limited, text-sanitized, stored in parameterized columns, and displayed as plain text. Submitted opportunity data passes validation, SSRF checks, domain sanity checks (e.g., flags for URL shorteners, mismatched domains, phrases like "registration fee" or "pay to apply" common in scams), and always requires admin approval.
17.3 Scam and fraud controls
Flag-on-ingest heuristics: payment/fee language, shortened URLs, mismatch between organization and domain, WhatsApp/Telegram-only apply links. Flagged items display a warning to the admin and are never auto-published. Public pages show "Never pay to apply. Report suspicious listings."
17.4 Account deletion and data retention
Data
Retention
Account, profile, skills, saves, applications, reminders, notifications, matches
Deleted immediately on account deletion (hard delete via cascade), after a 7-day optional grace period during which the account is status='deleted' and inaccessible, then purged by a job
Firebase user
Deleted via Admin SDK in the same flow
Audit logs
Retained 12 months; actor ID set to NULL on user deletion, entries retained for admin accountability
Opportunity reports/submissions by the user
reporter_id/submitted_by set NULL; content retained as non-personal
Raw source payloads
30 days; run history 90 days; notifications 90 days
Backups
Neon point-in-time restore window per plan; deleted data may persist in backups until the window passes (documented in the privacy policy)
Data export
GET /v1/me/export returns a versioned read-only JSON download (`schema_version`, `generated_at`, `user`, `profile`, `preferences`, `skills`, `saved_opportunities`, `applications`, `reminders`, in-app `notifications`, and user-submitted `reports`), excluding Firebase UID/tokens, email diagnostics, moderation notes, and other users' data (see DEC-016).
Privacy posture: minimum data (name, email, academic info, preferences). No sale of data. A privacy policy and terms must be published before the first external tester. India's DPDP Act 2023 considerations: obtain clear consent at sign-up, allow withdrawal/deletion, name a grievance contact, and avoid collecting data of children (the audience is 17+; require age confirmation at sign-up). This is not legal advice — confirm obligations with a qualified professional before scaling.
18. Testing Strategy
18.1 Pyramid and tooling
Layer
Tooling
Scope
Target
Backend unit
pytest
Matching engine, date parsing, extractors, confidence scoring, state machine, SSRF validator
90% for matching, ingestion/extract, core/security
Backend integration
pytest + real Postgres (docker service / Neon branch), transactional fixtures, httpx.AsyncClient/TestClient
API + DB constraints, ownership, pagination, full-text search
All endpoints covered
Auth tests
Firebase Auth emulator or a stubbed verifier injected via dependency override
Valid/invalid/expired/revoked tokens, unverified email, admin vs student
Required
Celery tests
task_always_eager for logic; one real-worker smoke test in CI with Redis service
Idempotency, retries, dedupe
Critical tasks
Extraction fixtures
Saved HTML/PDF/RSS samples under tests/fixtures/ with expected JSON (golden files)
Per-connector regression when sites change
1+ fixture per connector, plus malformed ones
Frontend unit/component
Vitest + React Testing Library + MSW
Forms, badges, filters, hooks
Key components
E2E
Playwright against local stack with Firebase emulator and seeded DB
Critical journeys
See below
Accessibility
axe via Playwright
Main pages
No critical violations
Security
bandit, pip-audit, npm audit, ZAP baseline scan (pre-launch)
—
No high findings
Load (light)
Locust/k6
Feed + search at 50 concurrent users
p95 < 500 ms
18.2 Critical test cases
Area
Cases
Auth
Invalid signature, expired, wrong audience, revoked, missing header → 401; unverified email blocked from report/submit; forged user_id in body ignored; admin routes → 403 for students; role changes picked up within cache TTL
Ownership
User B reads/patches/deletes user A's application, reminder, notification → 404; /me/saved never leaks other users' rows
Duplicates
Same canonical URL ingested twice → one row; trailing-slash/UTM variants normalised; fuzzy duplicate flagged not auto-merged; merge preserves saves/applications and resolves conflicts
Missing deadline
Opportunity with NULL deadline: shown as "No deadline listed", excluded from calendar, no reminders, never labelled expired
Changed deadline
Edit deadline: old reminders cancelled, new scheduled once, affected users notified once, applied users not notified, history row with diff
Expiry
Hourly job expires past-deadline items; idempotent; applications moved to expired only for non-acted statuses
Time zones
Date-only deadline 2026-12-15 stored 23:59:59 IST; user in America/New_York sees correct local date semantics; DST edge cases for reminders; leap-day; midnight boundaries
Notifications
Dispatcher run twice concurrently → one notification per dedupe key; email provider failure → status failed + retry schedule; permanent bounce → no retry; quota exhaustion deferral; unverified email skipped
Eligibility
Table-driven tests for every cell of §9.3 (pass/fail/unknown × each criterion), missing profile data never yields eligible, hard fail outranks high score, alias mapping ("Computer Science" → CSE)
Extraction
Date formats (15th Dec 2026, 15/12/2026, Dec 15, 2026 11:59 PM IST), multiple-date ambiguity, relative dates discarded, empty page, huge page, wrong encoding, injected <script>, malicious PDF (size/page bomb), OCR garbage text → needs_review
Malformed source
RSS with missing fields, invalid XML, 500/403/429 handling, redirect loops, SSRF attempts (http://169.254.169.254, DNS rebinding)
Frontend
Form validation parity with backend; optimistic update rollback; empty/error/retry states; route guards; keyboard navigation
18.3 E2E journeys (Playwright)
1.  Sign up → verify (emulator) → onboarding → dashboard shows recommendations.
2.  Discover → filter/search → open detail → save → appears in Saved and Calendar.
3.  Track → change status to Applied → pending reminders cancelled.
4.  Admin approves a pending item → appears in the public feed.
5.  Admin changes deadline → tracked user sees a notification.
6.  Delete account → data gone, login blocked.
18.4 CI (GitHub Actions)
On every PR: lint (ruff, mypy, ESLint, tsc), backend tests with Postgres + Redis services, frontend unit tests, build; Playwright on main and release branches. Nightly: dependency audit, fixture-based extraction regression.
19. Analytics and KPIs
19.1 Principle
Measure whether students get value (find, save, apply, on time), not traffic. Instrument server-side events into a lightweight events table (or PostHog free tier / self-hosted Plausible if added later). MVP: Postgres-derived metrics + one events table (id, user_id, name, properties JSONB, created_at) for client-side actions that are not already represented in domain tables (search performed, filter used, detail viewed, reminder clicked).
19.2 Metrics
Metric
Definition
Why it matters
Target
WAU / MAU
Distinct users with ≥ 1 authenticated API action (excluding sync) per week / 30 days
Baseline engagement
100 WAU at validation milestone
Activation rate
% of signups who complete onboarding and save/track ≥ 1 item within 7 days
The real signal of value
≥ 50%
Search-to-save conversion
Sessions with ≥ 1 save / sessions with ≥ 1 search or feed view
Feed relevance
≥ 25%
Saves per active user / week
Mean
Depth
≥ 2
Applications tracked
Count and % that reach applied
Outcome
≥ 30% of tracked reach applied
Deadline-driven engagement
% of reminder emails/notifications clicked within 24 h; % of tracked items marked applied within 48 h of a reminder
Core promise
≥ 35% click-through
Reminder delivery success
sent / (sent+failed) per channel; on-time rate = sent within 5 min of fire_at
Reliability
≥ 98% / ≥ 99%
Retention
D7, D30, W4 cohorts (return visit after signup)
Repeat use
W4 ≥ 30%
Opportunities discovered / published
Per week, per source
Supply
Published ≥ 40/week
Verification throughput
Median time from discovery to decision; backlog size
Operational health
Median < 48 h
Freshness
% of published listings with last_checked_at < 7 days and not expired
Trust
≥ 90%
Extraction success
% of raw items producing a candidate with all critical fields; admin-edit rate per field
Pipeline quality
≥ 70% critical-field completeness; edit rate trending down
Data accuracy
Monthly manual audit of 30 random published listings vs official pages
Trust
≥ 98% correct deadline
User reports
Reports per 100 listings; median time to resolve
Quality signal
< 3 per 100; < 48 h
Eligibility false positives / negatives
Reports of "you said eligible but I wasn't" (feedback button on the eligibility panel) / sampled audits of not_eligible items
Match quality
FP < 2%, FN < 5% on audited sample
NPS / qualitative
1-question survey after 3rd week; 5 interviews/month
Why/why not
≥ 30
Vanity metrics (page views, raw signups without activation) are tracked but not used for decisions.
19.3 Eligibility feedback loop
The eligibility panel includes "Was this wrong?" (writes to events and creates an admin review item). Weekly review of mismatches updates rule dictionaries and test fixtures.
20. Monetization Strategy
Position: no monetization in the MVP. Revenue before trust and retention are proven would undermine the core promise. Students are price-sensitive; the first goal is a product people return to.
Tier
Contents
Notes
Free (always)
Discovery, search and basic filters, eligibility explanations, saving, application tracker, default deadline reminders (email + in-app), weekly digest
Reminders and tracking are the habit loop and must stay free
Premium (candidate)
Custom alert rules ("notify me for any remote Python internship"), unlimited custom reminders, multi-channel (Telegram/WhatsApp-style) alerts if feasible, calendar sync, application analytics, priority early access to new listings, resume-to-opportunity matching
Price band to test: ₹49–₹149/month or ₹299–₹499/year
Institutional / B2B
College dashboards for placement cells (cohort deadlines, engagement), branded opportunity feeds, bulk onboarding, organizer listings with a verified badge
Likely the stronger revenue path in India; sales cycle is long
Organizer-paid (careful)
Promoted placement for legitimate hackathons/programs, clearly labeled
Only after trust is established; sponsored items must still pass verification and be labeled
Will students pay? Many will not, and the evidence should decide, not hope. Students pay for outcomes (an internship or scholarship won). Expect low individual conversion (typically low single-digit %); B2B and organizers are likelier payers.
When to introduce. Only after (1) ≥ 100 weekly-active students, (2) W4 retention ≥ 30%, (3) ≥ 2 colleges using it, (4) ≥ 3 organic referrals mentioning reminders as the reason.
Validating willingness to pay (before building billing):
1.  Interview 15–20 active users: "What would you pay for? What did you almost miss?"
2.  A fake-door "Upgrade" button listing 3–4 premium features; measure clicks and email captures (no charge).
3.  A manual pilot: charge 10 users ₹99 via UPI link for one month of a concierge feature (custom alerts).
4.  Pitch 3 training-and-placement cells with a free pilot and ask for a paid term after 60 days.
Payments (Razorpay or similar) are explicitly out of scope for the MVP.
21. Growth Strategy
Phase 1 — Seed (weeks 0–8 after alpha). Recruit 20–30 testers from one college through classmates, technical clubs and the placement cell. Run a weekly 20-minute feedback call or form; track activation, reminders delivered, and "what did you apply to because of DeadlineX?". Fix data quality first: each week verify the top sources manually and publish at least 40 correct listings. Success: 20 students use it weekly; at least 10 report applying to something they found through it.
Phase 2 — Expand (months 3–6). Student ambassadors (1–2 per college, incentive: early features, certificate, LinkedIn recommendation); partner with coding clubs, GDSC/MLH-style communities and hackathon organizers; a referral link ("invite a friend, both get priority alerts") without monetary incentives initially. Shareable "deadline cards" for WhatsApp groups (public opportunity link with an Open Graph preview) drive discovery where students already are. Success: 100 weekly-active students across ≥ 3 colleges.
Phase 3 — Scale (months 6–12). SEO-friendly public opportunity pages (server-rendered or pre-rendered, JSON-LD JobPosting/Event where applicable), a weekly email digest, a public "closing this week" page, partnerships with training-and-placement cells, and content around deadlines. Note: the Vite SPA is not SEO-friendly by default; for Phase 3 add pre-rendering for public pages (e.g., a small prerender step or a separate Astro/Next public site reading the same API). This is deliberately deferred from the MVP.
Validation milestone: first 100 active users = 100 students with ≥ 1 session per week for 3 consecutive weeks.
22. MVP Prioritization
Priority
Features
Rule
P0 — Essential
Firebase auth + user sync; onboarding; Postgres schema + migrations; opportunity listing and detail; FTS search + basic filters; save; rule-based eligibility with explanations; application tracker; deadline calendar; default + custom reminders; email + in-app notifications; admin verification (approve/reject/edit/merge/archive); sources CRUD; ingestion for RSS/API + 1–3 permitted HTML pages + manual entry; report listing; account deletion; audit logs; dark mode
Nothing ships to testers without every P0 item
P1 — Post-MVP
More connectors; PDF extraction; OCR; deadline-change detection (admin-initiated change handling is P0); weekly digest; new-match alerts; Telegram; richer analytics; user submissions UI; saved searches
Start only after P0 is stable with real users
P2 — Future
Google Calendar sync; browser extension; community submissions at scale; college dashboards; premium plan; learned ranking; optional LLM integration; Hindi UI; public SEO pages
Roadmap only
Challenges to scope (what I deliberately cut or deferred and why):
• OCR and PDF in the MVP: low accuracy, heavy memory use on free tiers, and a licensing decision (see §24). Admin manual entry covers posters and PDFs initially.
• Telegram: extra integration surface for marginal early value.
• Custom application fields: notes are enough.
• user_opportunity_matches persistence: compute-on-read is enough at 100 users; persist only when notifications for new matches ship (P1). The table is created now, populated lazily.
• Automatic deadline-change detection: needs stable re-fetching per source; start by letting admins and user reports surface changes.
• Public SEO pages and referrals: growth work after the product works.
The highest risk to the MVP is supply quality, not code. Budget as much time for sources and verification as for features.
23. Development Roadmap
Assumptions: one developer using an AI coding IDE; estimates in calendar weeks of full-time work (~35 productive hours/week); double them for part-time (15–20 h/week). Estimates include debugging and review, which AI-generated code still needs. Realistic total: 16–20 weeks full-time (about 8–10 months part-time) to a tester-ready MVP.
Phase
Tasks
Deliverables
Depends on
Acceptance criteria
Est.
Key risks
1. Setup & architecture
Monorepo, Docker Compose (Postgres, Redis, Firebase emulator), lint/format/type tooling, CI skeleton, config management, .env.example, logging, error envelope
Running "hello" API + SPA locally; CI green
None
docker compose up yields working stack; CI runs lint + tests
1 wk
Over-tooling; stick to the plan
2. Database & auth
Alembic baseline; models for users/profiles/skills/categories; Firebase token verification; /auth/sync; role dependency; account deletion
Auth round-trip works; migrations applied to Neon
1
Invalid tokens rejected; user upsert idempotent; admin gate tested
1.5–2 wks
Firebase emulator setup; PgBouncer + psycopg quirks
3. Frontend foundation & onboarding
Design tokens, shadcn setup, layouts, route guards, login/signup/reset, onboarding wizard, profile edit, dark mode
Authenticated shell + onboarding
2
A new user can sign up, verify, onboard and edit profile
2 wks
Scope creep in design; keep to the system
4. Opportunity management (+ minimal admin)
Opportunity model + FTS + trigram indexes; admin create/edit/approve/reject (minimal verification UI first, so data can be entered and published); feed, filters, detail; cursor pagination; seed 50–100 manual opportunities
Public feed with real data
2, 3
Search and filters correct; only verified items public; keyset pagination stable
2–2.5 wks
Query performance; filter combinations
5. Discovery & ingestion
Connector interface; fetch/robots/rate-limit client; RSS + JSON-API + HTML-selector connectors; extraction + date/eligibility parsers; URL validation (SSRF-safe); dedupe; confidence; Celery/Beat wiring; source admin UI
3–6 live sources feeding the review queue
4
Sources run on schedule, failures isolated, duplicates linked, fixtures pass
3 wks
Site changes; ToS limits; parsing edge cases
6. Eligibility & recommendations
Matching engine, explanations, score, feed ranking, dashboard recommendations, "Was this wrong?" feedback
Transparent eligibility UI
3, 4
All §9.3 test-table cases pass; missing data never gives eligible
1–1.5 wks
Eligibility data sparse in sources
7. Application tracker
Saves, tracker CRUD, status history, notes, tracker page, save/track flows
Working tracker
4
Ownership tests pass; duplicates prevented; history recorded
1–1.5 wks
UX sprawl
8. Deadlines & notifications
Reminder generation, dispatcher, calendar page, in-app notifications, email abstraction + provider, preferences, retries, deadline-edit handling, expiry job
End-to-end reminders
5, 7
No duplicates under concurrent runs; correct timezone handling; failed email retried; edits reschedule
2–2.5 wks
Email deliverability (domain setup/SPF/DKIM/DMARC); always-on worker hosting
9. Admin dashboard (full)
Review UI polish (split view, shortcuts), merge, reports, extraction failures, audit viewer, basic analytics, category management
Complete admin
5, 8
All admin routes enforce role; audits written
2 wks
Admin UX time sink
10. Testing & deployment
E2E suite, security checks, accessibility pass, load check, privacy policy/terms, production environments, monitoring/alerts, backup/restore drill, tester onboarding
Deployed MVP + runbook
All
§26 acceptance criteria met
2–2.5 wks
Free-tier surprises; last-minute bugs
Buffer: add 2 weeks of contingency. If time runs short, cut in this order: dark mode polish → admin analytics → calendar month view (keep agenda) → HTML-selector connector (keep RSS/API + manual).
24. Cost and Infrastructure Plan
Important caveat: free-tier terms, limits and eligibility change often. Every figure below is a starting assumption to verify on the provider's pricing page before relying on it. No service here is guaranteed free permanently.
24.1 Environments
Environment
Purpose
Stack
Cost
Local development
Daily work
Docker Compose: Postgres 16, Redis, Firebase Auth emulator, API, worker, Beat, Vite dev server, Mailpit (fake SMTP)
$0
Free-tier deployment (alpha / testers ≤ ~100)
Validate with real users
Frontend on Cloudflare Pages (commercial use permitted on its free plan; Vercel's Hobby plan is for non-commercial use — check its terms before using it for a product you intend to monetize); API on Render free web service or similar; Neon free Postgres; Redis free-tier; Resend or SMTP; Firebase Auth free plan
Potentially $0, with reliability trade-offs below
Production (real traffic, reminders must be dependable)
Public launch
Always-on API + worker + Beat on a small paid instance (typically ~$5–15/month), Neon paid or free as usage dictates, managed Redis small plan or self-hosted on the same VM, transactional email on a verified domain
Roughly low tens of USD/month at first; scales with usage
24.2 Critical free-tier constraint: reminders need an always-on process
Many free web services sleep after inactivity, and some platforms do not offer free background workers. Celery Beat only fires while its process is running, so on a sleeping instance reminders can be delayed or missed — which breaks the core promise. Options, in order of recommendation:
1.  Alpha: run API + Celery worker + Beat in a single container (supervisor or celery -A app worker -B), keep it awake with an external uptime monitor ping to /healthz (verify the host's policy allows this), and clearly tell testers reminders are "best effort" during alpha.
2.  Better: an always-on free VM if you can get one reliably (some cloud providers offer limited always-free instances; availability and account verification vary), running worker + Beat + Redis via Docker Compose.
3.  Before public launch: pay for a small always-on instance. Treat this as the first unavoidable cost.
Add a dead-man's-switch: the heartbeat task pings an external monitor (Healthchecks.io free tier or similar); if reminders stop, you are alerted.
24.3 Third-party services
Service
Purpose
Free-tier availability (verify)
Key limits to watch
Payment method needed?
Commercial-use notes
Alternative if outgrown
Firebase Authentication
Email/password, Google sign-in
Free tier (Spark plan) for these methods
Email-sending quotas for verification/reset; SMS auth is not free (not used); custom email templates/domain require setup
Not for the free plan; upgrading to Blaze needs one
Allowed under Firebase terms
Supabase Auth, Auth0 free, self-hosted Keycloak
Neon Postgres
Primary DB
Free plan
Storage and compute-hour caps; autosuspend after inactivity causes cold-start latency (hundreds of ms to seconds); limited PITR window; connection limits (use pooler)
Not required initially
Allowed
Paid Neon plan; Supabase; self-hosted Postgres on the VM
Redis (broker + rate limits)
Celery broker, limiter, caches
Self-host on the VM (best for Celery), or a provider free tier
Request-metered Redis is a poor fit for Celery polling; memory cap ~25–30 MB on free managed plans; some free tiers evict or lack persistence
Varies
Check eviction/persistence terms
Self-hosted Redis/Valkey; small paid plan
Render (API)
Hosting
Free web service
Sleeps when idle; limited RAM/CPU; monthly instance-hours; no free persistent background workers
Might be required to verify
Allowed (check current terms)
Railway/Fly.io (verify free credits), small VPS
Cloudflare Pages / Vercel
Frontend hosting
Both have free plans
Build minutes, bandwidth; Vercel Hobby is non-commercial
Not required
See note above
Netlify, self-host static files behind Caddy/Nginx
Email: Resend
Transactional email
Free plan with daily and monthly caps (roughly a few thousand/month — verify)
Requires a verified sending domain for production deliverability (a domain costs ~₹500–1,000/year — a non-zero cost); daily caps constrain digests
Not required
Transactional use allowed; marketing-style bulk may have extra rules
Brevo, AWS SES (very low per-email cost), Mailjet
Email: SMTP (e.g. Gmail/Outlook)
Dev/very small alpha only
Free consumer accounts
Low daily send caps, spam-folder risk, provider may suspend automated sending; not appropriate for production
No
Consumer terms usually discourage bulk automated mail
Resend/SES/Brevo
GitHub / Actions
Source control, CI
Free for public repos; limited minutes for private
Minutes cap on private repos
No
Allowed
GitLab CI, self-hosted runner
Sentry (optional)
Error tracking
Free developer tier
Event quotas
No
Allowed
GlitchTip (self-hosted), logs only
Domain
Deliverability + branding
Not free
~₹500–1,500/year
Yes
—
Subdomain of an existing domain
Monitoring (UptimeRobot / Healthchecks.io)
Uptime + dead-man's-switch
Free tiers
Check interval limits
No
Allowed
Better Stack, self-hosted Uptime Kuma
Tesseract OCR (P1)
OCR
Open-source (Apache-2.0)
CPU/RAM per page; accuracy on posters is mediocre
n/a
Permissive
PaddleOCR (heavier, needs more RAM)
Email recommendation: use Mailpit locally, Resend (free plan) for alpha with a verified domain and SPF/DKIM/DMARC, behind an EmailProvider interface so SES/Brevo/SMTP can be swapped by configuration. Decide after checking the current daily cap against projected volume: 100 users × ~3 reminder emails/week is well under typical free caps; weekly digests for thousands of users may not be.
24.4 Library licensing decision gate (PyMuPDF)
PyMuPDF is distributed under AGPL-3.0 (or a commercial license from Artifex). Using it in a network-served SaaS can trigger AGPL source-disclosure obligations for the combined work. Default decision for the MVP: avoid PyMuPDF; use pdfminer.six (MIT) or pypdf (BSD-3) for text extraction, and pdfplumber for tables if needed. Revisit only if extraction quality demands it and you either accept AGPL for the backend (open-sourcing it) or buy a commercial license. Because PDF extraction is P1, this decision is deferred but recorded. Not legal advice.
24.5 Costs that appear with real traffic
Always-on compute for API + worker (≈ $5–15/month), database growth beyond free storage/compute, email volume beyond free caps, domain, monitoring, and, later, a managed Redis. A rough planning figure for ~500–2,000 active users is ≈ $20–60/month all-in; verify against live pricing.
25. Risks and Mitigation
#
Risk
Likelihood
Impact
Mitigation
Fallback
1
Websites change structure; connectors break
High
Medium
Prefer RSS/API; fixture-based regression tests; auto-disable after 5 failures; admin alerts; per-source health dashboard
Manual entry for that source
2
Scraping restricted by ToS/robots
Medium
High
Compliance checklist before enabling; honor robots; official feeds first; contact organizers for permission/feeds; store provenance
Link-out only listings entered manually; request partner feeds
3
Incorrect deadline extraction
Medium
Very high
Labeled-date regexes, ambiguity → NULL, mandatory admin approval, monthly accuracy audit, "Last verified" shown to users, report button
Display "Check official page" and no reminder if unverified
4
OCR errors
High
Medium
OCR (P1) fields capped at 0.6 confidence and always reviewed; never auto-publish
Admin keys data manually
5
Duplicate listings
High
Medium
Canonical URL + hash + fuzzy rules + merge tool + unique indexes
Admin merge
6
Stale/expired opportunities shown
Medium
High
Hourly expiry job; freshness KPI; rechecks near deadlines; user reports
Hide listings with last_checked_at > 14 days unless rolling
7
Broken application links
Medium
Medium
URL validation on ingest and recheck; link_status; report flow
Fallback to official source URL
8
Background job failures / sleeping worker
High on free tier
High
Idempotent tasks, retries, acks_late, heartbeat + external monitor, §24.2 hosting plan, reminder backfill job
Move to paid always-on host; email admin on stale heartbeat
9
Email deliverability
Medium
High
Verified domain, SPF/DKIM/DMARC, plain transactional templates, unsubscribe link in digests, bounce handling, in-app channel as primary fallback
Switch provider via EmailProvider
10
Free-tier changes/limits
Medium
Medium
Provider abstraction, no vendor-specific features beyond Firebase Auth, documented migration path (§24.3)
Migrate to alternates / small VPS
11
Database scaling / Neon cold starts
Low–Medium
Medium
Indexes, keyset pagination, pooler, /readyz warmup, retention jobs
Paid Neon plan / VPS Postgres
12
False eligibility matches
Medium
High
Hard rules with unknown instead of guessing, "Meets listed requirements" wording, source sentence shown, feedback button, tests
Hide badge; show raw eligibility text only
13
Unauthorized or malicious submissions
Medium
Medium
Verified-email only, rate limits, SSRF defenses, scam heuristics, admin approval
Disable submissions
14
Low user retention
Medium
Very high
Reminders as the habit loop, weekly digest, close tester feedback loop, activation metric
Narrow to a niche (e.g., hackathons) and iterate
15
Admin bottleneck (solo curation)
High
High
Confidence-sorted queue, keyboard shortcuts, trusted-source auto-publish later, recruit 2–3 student moderators with limited permissions
Reduce sources; publish fewer, better listings
16
Legal/privacy compliance (DPDP Act, scraping law)
Low–Medium
High
Consent, deletion, minimal data, policy pages, counsel review before scaling
Pause features until reviewed
17
Solo-developer burnout / scope creep
High
High
Strict P0 list, phase acceptance criteria, cut order in §23
Ship smaller (drop calendar view, connectors)
Guiding rule: a smaller number of verified opportunities beats a larger number of inaccurate ones. When in doubt, don't publish, and show "unknown" rather than a guess.
26. MVP Acceptance Criteria
The MVP is ready for testers when all of the following hold:
#
Criterion
Verification
AC-1
Users can register (email + Google), verify email, reset password, log in and log out; invalid/expired/revoked tokens receive 401
Auth tests + E2E
AC-2
/auth/sync creates exactly one user per Firebase UID, even under concurrent calls
Integration test
AC-3
Onboarding completes in ≤ 2 minutes; required fields limited to full name, college, degree, branch, current year, and graduation year; profile editable
E2E, usability check with 3 testers
AC-4
No private endpoint is reachable without authentication; every /me/* and /admin/* route has an automated auth/ownership/role test; cross-user access returns 404
Router-scan test + tests
AC-5
Only verified, non-expired, non-archived opportunities appear to students; automatically discovered items never publish without admin approval
Integration test
AC-6
Search and filters (category, deadline, location, mode, skill, eligibility) work and combine; sorting by newest/deadline/relevance; cursor pagination is stable with no duplicates/skips
Integration tests; p95 < 500 ms on 1,000 listings
AC-7
Eligibility returns the four states; missing data never yields eligible; hard failures outrank preference scores; every result shows reasons
Table-driven tests (§18.2)
AC-8
Save/unsave is idempotent; no duplicate saved or application rows possible
DB constraint + API tests
AC-9
Tracker supports all 9 statuses, notes, applied date, history; data private to the owner
Tests
AC-10
Calendar shows deadlines for saved/tracked items; countdown correct across time zones; date-only deadlines behave per spec
Timezone tests
AC-11
Default reminders (7/3/1/0 days) are created on save/track; users can change defaults and add custom reminders; no reminder is created for past times
Task tests
AC-12
Under a forced double-run of the dispatcher, each reminder produces exactly one notification and one email
Concurrency test
AC-13
Admin editing a deadline cancels obsolete reminders, schedules new ones, and notifies affected users once
Integration test
AC-14
Failed email deliveries are retried with backoff and visible in status; permanent failures are not retried
Task tests with fake provider
AC-15
≥ 3 sources (RSS/API/manual) run on schedule with robots/rate-limit compliance, failures isolated and surfaced in admin; auto-disable works
Integration + fixture tests
AC-16
Extraction never invents missing fields (NULL preserved); ambiguous dates produce NULL + review flag
Golden-file tests
AC-17
URL validation blocks private/loopback/metadata addresses and non-HTTP schemes, including via redirects
SSRF test suite
AC-18
Admin can review, edit, approve, reject, archive, merge, manage sources and categories, and view reports; every sensitive action is audited
E2E + audit tests
AC-19
Users can report a listing and delete their account; deletion removes all personal data and the Firebase user
E2E
AC-20
No secrets in the repo or frontend bundle; HTTPS and CORS allowlist configured; security headers present
Secret scan + header check
AC-21
Responsive at 360 px; axe scan shows no critical violations; light and dark themes work
Playwright + axe
AC-22
CI green (lint, types, unit, integration, E2E); deployment and rollback documented; backup restore tested once
CI + runbook
AC-23
≥ 100 verified listings live; manual audit of 30 listings shows ≥ 98% correct deadlines and URLs
Audit sheet
AC-24
Privacy policy and terms published; age confirmation present
Manual
AC-25
No feature requires a hosted LLM or paid AI API
Dependency review
27. Future Roadmap
Horizon
Items
Next (P1, months 3–6)
More connectors (priority by user demand); PDF text extraction (license-safe library); OCR for posters with mandatory review; automated deadline-change detection and rechecks; weekly digest; new-match alerts; Telegram bot; user submission UI; saved searches and alert rules; richer analytics and admin automation (trusted-source auto-publish per source)
Later (P2, months 6–12)
Google Calendar/ICS export and sync; browser extension ("add this page to DeadlineX"); community submissions with reputation; college dashboards for placement cells; premium plan; improved ranking via logistic regression/learning-to-rank using real save/apply data; Hindi and regional-language UI; public SEO pages with pre-rendering; PWA push notifications
Optional LLM layer (only after the deterministic baseline is measured)
Behind an Extractor/Summarizer interface: LLM-assisted field extraction for hard pages, summaries, and eligibility normalization. Guardrails: never auto-publish LLM output; show provenance; confidence calibration against the deterministic baseline; budget caps; the product must keep working with the LLM disabled
Platform
Multi-country support, additional categories (coding competitions, fellowships, research, workshops, conferences, graduate programs, jobs, ambassador programs, competitions, training, entrepreneurship) via categories rows + attribute_schema and new connectors
Appendix A. Repository and Project Structure
A modular monolith in one repository. No microservices.
DeadlineX/
├─ frontend/
│  ├─ src/
│  │  ├─ app/                  # router, providers (QueryClient, Auth, Theme), guards
│  │  ├─ components/ui/        # shadcn components
│  │  ├─ components/           # shared (OpportunityCard, Badge variants, EmptyState, ErrorRetry)
│  │  ├─ features/
│  │  │  ├─ auth/  onboarding/  profile/  opportunities/  matching/
│  │  │  ├─ saved/  tracker/  calendar/  notifications/  settings/
│  │  │  └─ admin/               # queue, review, sources, reports, audit, analytics
│  │  ├─ lib/                  # apiClient, firebase.ts, formatters (dates/tz), utils
│  │  ├─ schemas/              # Zod schemas
│  │  ├─ types/api.ts          # generated from OpenAPI
│  │  └─ styles/               # tailwind + CSS variables (light/dark)
│  ├─ tests/ (vitest)   e2e/ (playwright)
│  └─ vite.config.ts  tailwind.config.ts  package.json
├─ backend/
│  ├─ app/
│  │  ├─ main.py               # FastAPI app factory, middleware, routers
│  │  ├─ core/                 # config, security, db, errors, logging, rate_limit, time utils
│  │  ├─ modules/
│  │  │  ├─ auth/  users/  profiles/  catalog/  opportunities/
│  │  │  ├─ saved/  applications/  reminders/  notifications/
│  │  │  ├─ matching/            # engine.py (pure), service.py, router.py
│  │  │  └─ admin/  analytics/
│  │  ├─ ingestion/
│  │  │  ├─ connectors/          # base.py, rss_generic.py, json_api_generic.py, html_selector.py
│  │  │  ├─ extract/             # html.py, pdf.py, ocr.py, dates.py, eligibility.py, fields.py
│  │  │  ├─ rules/               # YAML phrase dictionaries, alias maps
│  │  │  ├─ fetcher.py           # robots, rate limit, SSRF-safe HTTP
│  │  │  ├─ dedupe.py  confidence.py  pipeline.py
│  │  ├─ notifications_providers/ # base.py (EmailProvider), resend.py, smtp.py, console.py
│  │  ├─ workers/              # celery_app.py, schedules.py, tasks_*.py
│  │  └─ models/ (SQLAlchemy)  schemas/ (Pydantic shared types)
│  ├─ alembic/ (versions/)   alembic.ini
│  ├─ tests/ (unit/ integration/ fixtures/ e2e_support/)
│  └─ pyproject.toml  Dockerfile
├─ docs/                       # PRD, ADRs, runbook, privacy/terms drafts, source onboarding guide
├─ .github/workflows/          # ci.yml, nightly.yml, deploy.yml
├─ docker-compose.yml  .env.example  .gitignore  README.md
Rules for the AI coding IDE: one module = one folder with models, schemas, repository, service, router; routers contain no business logic; repositories are the only place that builds queries; user-data repositories require user_id; every new endpoint ships with an auth test and an ownership test; every extraction rule ships with a fixture.
Appendix B. Consistency Review
Check
Result
Technologies compatible
Yes. Sync SQLAlchemy 2.0 + psycopg 3 serves API and Celery; Neon pooler requires disabling prepared statements (noted); Firebase Admin SDK is Python-native
Auth vs database responsibilities clear
Yes. Firebase = identity only; PostgreSQL = user record, role, all data; role never trusted from the client
Every major feature has DB support
Yes. Mapping: auth → users; onboarding → user_profiles, user_skills; discovery → opportunity_*; verification → opportunity_verifications, opportunity_reports; eligibility → user_opportunity_matches; saves → saved_opportunities; tracker → applications, application_status_history; reminders → reminders; notifications → notifications, notification_preferences; admin → audit_logs, categories; analytics → events (added in §19.1; add to the Alembic baseline)
Every scheduled feature has a background design
Yes (§16.2–16.3)
User data ownership
Yes (§14.1, §17.1)
Every API has an auth requirement
Yes (§14.2)
No critical feature depends on an LLM
Yes (AC-25)
MVP realistic for one developer
Yes with stated cut order and 2-week buffer; the largest uncertainty is source supply and admin curation time
Free-tier limitations acknowledged
Yes (§24), including the sleeping-worker problem
Architecture supports expansion
Yes: categories as data, connector registry, provider interfaces, module boundaries
Repeat-use reason
Reminders + tracker + weekly digest + fresh verified feed
Open decisions for the owner: (1) final email provider and sending domain; (2) where the always-on worker runs; (3) first 3–6 sources and their permission status; (4) whether PDF extraction waits until a license-safe library is chosen (recommended); (5) who besides the owner moderates; (6) the age policy wording (17+ vs 18+) in the terms.
Next step, when you are ready: generate the implementation plan phase by phase (Phase 1 first) as IDE-ready task lists. No application code has been produced, per your instruction.