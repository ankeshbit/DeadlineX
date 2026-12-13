# DeadlineX — Phase 6: Controlled Publication & Admin Review Workflow

## 1. Architecture Overview

Phase 6 turns DeadlineX's quality-audit layer (`opportunity_audits`, migration `0009_p5_opportunity_audits`) into an enforceable, human-controlled publication gate while leaving all **154** existing local opportunities untouched in `pending_verification` until an authorized administrator acts individually.

- **Separation of Concerns:** Audit recommendations (`OpportunityAudit.audit_status`, `recommended_action`) never publish or modify an `Opportunity`. Only explicit admin actions (`approve`, `reject`, `expire`, `mark-duplicate`, `apply-corrections`, or `submission` moderation) change `Opportunity` state.
- **Zero Bulk Publication:** No automatic or bulk-approval endpoint or UI control exists. Every publication requires individual inspection, optional correction review, and confirmation.
- **No Uncontrolled Syncs:** External scraping/fetching is decoupled from review; existing source provenance (`primary_source_id`, `source_url`, `attributes.provenance`, `ExtractionJob.extracted`) and `opportunity_verifications` remain immutable and preserved.

---

## 2. Audit Recommendation Discrepancy Findings (37 vs 36 & Related Rules)

Inspection of the live `deadlinex` PostgreSQL baseline confirmed why `37` opportunities had `correction_proposals` while `36` had `recommended_action = "edit_and_approve"`:

- **Exact Discrepancy Record:** `bf5ae60c-2fd1-43f6-9b34-74f2578eece7` (*CodeSpark India 2027 – National-Level Hackathon + 3 LAPTOPS & 3 Lakhs Cash Awards*).
- **Root Cause:** `bf5ae60c` genuinely required **3 metadata fixes** (`location -> "Vijayawada, Andhra Pradesh, India"`, `eligibility -> {"open_to_all": true}`, `compensation_text` replacing mis-parsed `"₹600"` entry fee with `"3 Lakhs Cash Awards + 3 Laptops"`). At the same time, its description discloses a real ₹600 registration fee, raising `risk_level = "medium"` (`disclosed_registration_fee`). In `backend/app/modules/audit/evaluator.py` Step 9, `needs_corrections` routes to `edit_and_approve` **only** when `quality_score >= 65 and risk_level == "low"`, and routes to `keep_pending` otherwise so an admin does not skip verifying the disclosed fee warning.
- **Resolution & Classification Fixes in `evaluator.py`:**
  1. Added an explicit warning when `audit_status == "needs_corrections"` pairs with `recommended_action == "keep_pending"` explaining that metadata fixes should be saved first before keeping pending for manual risk verification.
  2. Expanded `_PAID_FEE_RE` so fee-before-phrase strings (e.g., `"will have to pay ₹ 400 as a registration fee"` on `b026b9c6` *Sherlock'D*) trigger `disclosed_registration_fee` and compensation-cleanup proposals consistently.
  3. Expanded `_NON_TECH_INTERN_TITLE_RE` with `intern(?:ship)?` so titles like *Marketing Internship* (`14ed5913`) and *Social Media Internship* (`c29d6838`) enter `non_technical` / `needs_review` instead of `ready_for_approval`.
  4. Added `dismissed_proposals_by_opp` filtering from `OpportunityAudit.evidence["dismissed_corrections"]` so admin-rejected proposals stay dismissed across future audit recomputations.

Note: In compliance with Phase 6 database safety rules, the live local `deadlinex` tables were **not** auto-recomputed or modified during automated implementation/testing; clicking **Recompute Audit** in `/admin/audit` reflects the updated evaluator on demand.

---

## 3. Server-Side Publication Safeguards

Enforced inside `backend/app/modules/opportunities/safeguards.py` (`evaluate_publication_blockers` & `evaluate_publication_warnings`) and executed transactionally inside `approve_opportunity_by_admin`:

### Blocking Rules (HTTP `422 publication_safeguard_blocked`)
An opportunity **cannot** be approved/published when any of the following hold:
1. Empty/invalid `title`, `organization`, or non-HTTP(S) `application_url`.
2. Contradictory schedule (`deadline_at < opens_at`) or already-expired `deadline_at <= now`.
3. Confirmed duplicate (`duplicate_of_id IS NOT NULL`, `audit.duplicate_status == "true_duplicate"`, or `audit.audit_status == "duplicate_candidate"`).
4. Expired or closed upstream (`verification_status == "expired"`, `audit.audit_status == "expired_or_closed"`, or `audit.opportunity_status in {"registration_closed", "event_completed"}`).
5. Broken link or withdrawn careers redirect (`opp.link_status == "broken"`, `audit.link_status == "broken"`, or `audit.opportunity_status == "potentially_withdrawn"`).
6. High/critical risk, `hold`, or `reject_recommended` (`audit.risk_level in {"high", "critical"}` or `audit.audit_status in {"hold", "reject_recommended"}`).
7. Demonstrably incorrect category (`audit.category_assessment == "mismatch"`).
8. Contradictory critical deadline (`audit.deadline_quality == "incorrect"`).

### Non-Blocking Honest Notices (Allowed After Explicit Admin Confirmation)
- Missing/unannounced deadline (`deadline_at IS NULL` -> surfaced cleanly as `"Not announced"` or `"Rolling"`).
- Missing eligibility (`eligibility == {}` & blank `eligibility_text` -> stays `"Eligibility unknown"`).
- Automated URL fetch restriction (`requires_manual_review` from `robots.txt`, HTTP `403`, or Devpost ToS).
- Medium-risk or non-technical notices once confirmed by an administrator.

---

## 4. Prioritized Review Plan for the Existing 154 Records

### Priority 1 — Potentially Unsafe, Duplicate, Expired, or Invalid (`17` baseline records)
- **Reject (`1`):** `1ad8169f` (*Digital Safety Hackathon 2026 (Sample Listing)*) -> verify & confirm Reject (`sample_test_listing`).
- **Mark Duplicate (`2`):** `8c137ef9` -> canonical `54f8bfe7` (Rubrik Greenhouse UI Intern); `5a6f3605` -> canonical `9eb016d3` (ContextCon).
- **Mark Expired / Hold Pending Cycle Check (`5`):** FFE legacy pages showing 2022–2024 dates (`11968311`, `12bb5eb8`, `12c46b35`, `d26ba3d6`, `fb87f329`) -> verify live FFE cycle or mark expired.
- **High-Risk Hold (`1`):** `eeb07af2` (SkillMe — performance-gated stipend & external apply domain `skill-me-intern.in`) -> keep pending or reject; server-side safeguards block publication.
- **Generic Careers Redirect / Medium-Risk Hold (`8`):** `feef2bca` (Figma PhD Graphics redirecting to `/careers/`), `9e65c5ef` (Cornixe commercial course upsell under scholarships), `b20c7fa4` (IISER Berhampur Post-Doctoral fellowship under scholarships), `d5f272be` (BestQ SDR full-time title), plus the 5 WhatsApp/campus outreach items (`5217b09e`, `b938579c`, `d19ee3ca`, `0920fe4c`, `9ba922f5`) and `bf5ae60c` (`₹600` fee) -> inspect evidence manually before any moderation decision.

### Priority 2 — Incorrect or Incomplete Metadata (`37` baseline correction records + category/fee flags)
- **Apply only evidence-backed fixes** via the per-proposal **Accept / Edit / Reject** selector in `/admin/audit` while preserving distinct schedule semantics (`opens_at` event/open dates vs `deadline_at` application/registration closing dates):
  - `ea038de8` (FFE-GSK Scholarship): apply `deadline_date = 2026-12-31` and fix `eligibility` (`be`/`btech`).
  - `bf5ae60c` (CodeSpark) & `b026b9c6` (Sherlock'D): remove registration fees (`₹600`, `₹ 400`) mistakenly captured in `compensation_text` and confirm Round 1 vs Round 2 closing date before publishing.
  - Geographic corrections (`17` items): Palo Alto (`international`), Warsaw (`international`), Bengaluru Indian college venues, and city spelling normalization.
  - False branch/degree restrictions on Unstop / Devfolio / non-engineering listings: review and set `open_to_all` or `{}` only where source page supports it.
  - Non-technical internships (`16`+ including Paytm Talent Acquisition, Groww Content Intern, MongoDB Finance/Tax/People, Maa Software Marketing/Social Media): decide platform policy (keep pending or publish with accurate non-technical summary).

### Priority 3 — Approval Candidates (`79` baseline `ready_for_approval` records)
- Inspect each candidate individually in `/admin/audit`:
  - Check **Original Extracted Snapshot** vs **Normalized DB Record**.
  - Open **Source URL** / **Application URL** in a browser when `link_status == "requires_manual_review"` (`robots.txt` / Devpost ToS).
  - Verify whether `deadline_at` is an application closing deadline rather than an event end date.
  - Review warnings in the **Pre-Publication Confirmation** panel and approve one listing at a time.

---

## 5. Correction Proposal Lifecycle & Accountability

- **Endpoint:** `POST /v1/admin/audit/opportunities/{opportunity_id}/apply-corrections`
- **Payload (`ApplyCorrectionsIn`):** Supports legacy `fields: string[]` OR structured per-field `decisions`:
  - `accept`: applies `proposed_value` from the persisted `OpportunityAudit`.
  - `edit`: applies admin-edited `edited_value` (validated against allowed editable fields + `OpportunityUpdateIn`).
  - `reject`: records `{reason, rejected_at, existing_value, proposed_value}` in `OpportunityAudit.evidence["dismissed_corrections"]` without modifying the opportunity field.
- **Atomic Execution:** Field updates, `AuditLog` entries (`opportunity.edited`, `opportunity.corrections_reviewed`), target `OpportunityAudit` recomputation, and optional `approve_after` publication safeguards run in a single SQLAlchemy transaction (`SELECT ... FOR UPDATE` + optimistic `version`). If `approve_after=True` hits a publication blocker (`422`), the transaction rolls back cleanly.
- **Queue Sync:** Direct admin actions on `/v1/admin/opportunities/*` and `/v1/admin/ingestion/submissions/*` also synchronize linked pending submissions and refresh the target `OpportunityAudit` row in the same transaction.

---

## 6. Student-Facing Discovery & Matching Honesty

- `_public_feed_visibility_filter` and `_public_detail_visibility_filter` strictly restrict public/student endpoints (`GET /v1/opportunities`, `/v1/opportunities/{id}`, `/v1/filters/meta`, `/v1/me/matches/*`) to `verification_status IN ('verified', 'reported')` excluding active scam reports. Pending, rejected, archived, and expired listings remain excluded from public discovery feeds.
- **Honest UI Labels (`frontend/src/lib/dates.ts`, `OpportunitiesPage.tsx`, `OpportunityDetailPage.tsx`):**
  - `deadline_at === null && !is_rolling` displays **"Not announced"** (instead of implying rolling deadlines).
  - Missing `eligibility_summary` displays **"Eligibility information unavailable — confirm criteria on the official application page."**
  - Verification shows **"Link not independently verified"** when `last_checked_at === null` instead of claiming link verification from `published_at`.
  - Matching (`backend/app/modules/matching/engine.py`) never coerces missing/unstructured eligibility into `eligible`; missing criteria stay `unknown`, and hard conflicts override preference scores (`disqualified_by_eligibility = true`).

---

## 7. API & Database Changes

- **Database Schema:** No destructive changes; reuses existing `0009_p5_opportunity_audits` (`opportunity_audits.evidence` JSONB holds `dismissed_corrections`), `audit_logs`, and `opportunity_verifications`.
- **New/Extended Endpoint Capabilities:**
  - `GET /v1/admin/audit/opportunities`: added `organization`, `source_id`, `missing_deadline`, `missing_eligibility`, `expired_only`, `sort=updated_desc|newest`; `summary` adds `by_verification_status`, `published_count`, `pending_verification_count`; detail rows include `publication_blockers`, `publication_warnings`, `original_extracted`, `verifications`, `source_last_success_at`, `source_last_run_status`.
  - `POST /v1/admin/audit/opportunities/{opportunity_id}/apply-corrections`: supports `decisions` (`accept` / `edit` / `reject`) in a single atomic transaction.
  - `POST /v1/admin/opportunities/{opportunity_id}/approve` (and submission approval): enforces server-side publication safeguards (`422 publication_safeguard_blocked`).

---

## 8. Security & Limitations

- All admin endpoints enforce server-side `require_admin`, `SELECT ... FOR UPDATE`, and optimistic `version` concurrency (`409` on concurrent/repeated approval).
- Field corrections validate against `_ALLOWED_CORRECTION_FIELDS` and Pydantic `OpportunityUpdateIn`; status/audit columns cannot be mass-assigned.
- Audit logs record `actor_user_id`, `action`, `entity_id`, `before`, `after`, and timestamps without leaking tokens/PII.
- **Known Limitation:** Automated URL checks respect `robots.txt` and Devpost ToS, leaving ~14–15 links (`www.rubrik.com`, `*.devpost.com`, generic redirects) requiring manual browser click-through verification by an administrator.

---

## 9. Manual Verification Instructions

1. Start local services via `.\scripts\dev-start.ps1` (do not run against production/Neon `.env` directly).
2. Log in as a promoted admin user and navigate to `/admin/audit`.
3. Optionally click **Recompute Audit** to refresh `opportunity_audits` in local `deadlinex` with the updated Phase 6 evaluator rules (`_PAID_FEE_RE`, `_NON_TECH_INTERN_TITLE_RE`, warning notes).
4. Use [PHASE_6_PUBLICATION_CHECKLIST.md](./PHASE_6_PUBLICATION_CHECKLIST.md) to triage Priority 1 blockers, review Priority 2 corrections individually (`Accept` / `Edit` / `Reject`), and publish selected Priority 3 opportunities one by one via the **Pre-Publication Confirmation** panel.
5. Verify published items appear cleanly under `/opportunities` with honest `"Not announced"` / `"Eligibility information unavailable"` labels, while remaining `pending_verification` items stay invisible to students.
