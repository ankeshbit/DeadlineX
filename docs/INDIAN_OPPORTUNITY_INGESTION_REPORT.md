# DeadlineX — Real Indian Opportunity Coverage Report

**Report Date:** 2026-12-13  
**Milestone:** Improve Real Indian Opportunity Coverage (Phases 1–12)  
**Branch:** `main`

---

## 1. Executive Summary

DeadlineX transitioned from 5 baseline ATS sources (`27` internship-only listings, `0` hackathons, `0` scholarships) to **15 compliance-verified, enabled public sources** (`0` failing sources) spanning **Indian technology internships, Indian & global online hackathons, and Indian scholarships/fellowships**:

| Metric | Baseline (Phase 1 Audit) | Current (Post-Sync Verified) | Change |
| --- | ---: | ---: | ---: |
| **Total Curated Sources Enabled** | 5 | **15** (`0` failing) | +10 sources |
| **Total Real Opportunities Staged** | 27 | **154** (`0` demo rows) | +127 listings |
| **Pending Verification (`pending_verification`)** | 27 | **154** (`0` auto-published) | 100% admin-gated |
| **Internships** | 27 | **78** | +51 |
| **Hackathons** | 0 | **59** | +59 |
| **Scholarships** | 0 | **17** | +17 |
| **India (`geographic_scope='india'`)** | 11 (40.7%) | **91** (59.1%) | +80 India listings |
| **Global Online (`geographic_scope='global'`)** | 0 | **30** (19.5%) | +30 global online |
| **International (`geographic_scope='international'`)** | 16 (59.3%) | **19** (12.3%) | Preserved |
| **Unspecified (`unknown`)** | — | **14** (9.1%) | Honest nulls |
| **Missing Deadlines (`deadline_at IS NULL`)** | 27 / 27 (100%) | **45 / 154** (29.2%) | 109 explicit deadlines parsed |
| **Missing Eligibility** | 8 / 27 (29.6%) | **28 / 154** (18.2%) | 126 with extracted/filter rules |

All 27 baseline opportunities (`Figma=8`, `Paytm=8`, `Rubrik=7`, `Scale AI=3`, `Groww=1`) remain intact without overwrite, deletion, or auto-approval.

---

## 2. Verified Source Inventory & Live Sync Health (`15 / 15` Passing)

| Source Name | Category | Connector | Latest Status | HTTP | Records in DB | `consecutive_failures` |
| --- | --- | --- | --- | :---: | ---: | ---: |
| **Groww Careers — Greenhouse Job Board API** | Internships | `json_api_generic` | `completed` | 304 | 1 | 0 |
| **Rubrik Careers — Greenhouse Job Board API** | Internships | `json_api_generic` | `completed` | 304 | 7 | 0 |
| **Paytm Careers — Lever Postings API** | Internships | `json_api_generic` | `completed` | 304 | 8 | 0 |
| **Figma Careers — Greenhouse Job Board API** | Internships | `json_api_generic` | `completed` | 304 | 8 | 0 |
| **Scale AI Careers — Greenhouse Job Board API** | Internships | `json_api_generic` | `completed` | 304 | 3 | 0 |
| **Meesho Careers — Lever Postings API** | Internships | `json_api_generic` | `completed` | 304 | 0 | 0 |
| **MongoDB Careers — Greenhouse Job Board API** | Internships | `json_api_generic` | `completed` | 200 | 5 | 0 |
| **Unstop Software Internships — Public API** | Internships | `json_api_generic` | `completed` | 200 | 22 | 0 |
| **Unstop Developer Internships — Public API** | Internships | `json_api_generic` | `completed` | 200 | 24 | 0 |
| **Devfolio Open Hackathons — Public API** | Hackathons | `json_api_generic` | `completed` | 304 | 22 | 0 |
| **Unstop Open Hackathons — Public API** | Hackathons | `json_api_generic` | `completed` | 200 | 24 | 0 |
| **HackerEarth Ongoing Challenges — Public API** | Hackathons | `json_api_generic` | `completed` | 200 | 2 | 0 |
| **GTM Hackathons — Open Contests API** | Hackathons | `json_api_generic` | `completed` | 200 | 11 | 0 |
| **Foundation For Excellence (FFE) — India Scholarships API** | Scholarships | `json_api_generic` | `completed` | 200 | 13 | 0 |
| **Unstop Open Scholarships — Public API** | Scholarships | `json_api_generic` | `completed` | 200 | 4 | 0 |

Blocked, prohibited, or SPA-only sources (`SmartRecruiters`, `Ashby`, `Devpost` ToS prohibition, `AICTE NIP /api/` Disallow, `Infosys`/`MeitY`/`IAS main` HTTP 403, `Buddy4Study`/`Reliance`/`NCS`/`NSP`) remain excluded and documented in [INDIAN_OPPORTUNITY_SOURCE_CATALOG.md](INDIAN_OPPORTUNITY_SOURCE_CATALOG.md).

---

## 3. Data Quality, Pipeline & Product Improvements Implemented

1. **India Geography Normalization & Filtering (`0008_p4_06_geography_metadata`):**
   - Normalized Indian city variants (`Bangalore -> Bengaluru`, `Gurgaon -> Gurugram`, etc.) and classified `country` + indexed `geographic_scope` (`india | global | international`) in `backend/app/ingestion/normalizer.py`.
   - Added non-locking `geographic_scope` discovery filters (`india`, `india_or_global`, `global`, `international`) on `GET /v1/opportunities` and `OpportunitiesPage.tsx`.
2. **Connector Pagination, Date Separation & Compensation Parsing (`connectors/api.py`, `extractor.py`, `pipeline.py`):**
   - Added config-validated `pagination` (`max_pages <= 5`, per-source rate pacing), recursive list-of-dicts dot-path resolution (`required_skills.skill_name`, `filters.name`, `locations.city`, `themes.name`), declarative `url_templates` (`https://{value}.devfolio.co/`), `value_maps`, and structured compensation assembly (`₹15,000 - ₹20,000/month`).
   - Added IST/PST/UTC timestamp parsing in `parse_deadline_text`, `2027 batch` graduation year support, HTML-entity decoding in `clean_plain_text`, and `event_schedule` storage (`starts_at`/`ends_at`) separate from `deadline_at` (`reg_ends_at`).
   - Added `partial_snapshot` and `pagination_truncated` guards preventing `_reconcile_removed_source_opportunities` from expiring active listings on truncated or failed fetches.
3. **Location & Category-Aware Fuzzy Deduplication (`deduplicator.py`):**
   - Updated `detect_duplicate_opportunity` with `locations_compatible` and category matching so identical titles across distinct cities/countries (e.g., Austin vs London, Doha vs San Francisco) or categories are not falsely flagged as duplicates.
4. **Admin Review & Analytics Enhancements (`sources/`, `admin/analytics.py`, `AdminIngestionPage.tsx`, `AdminAnalyticsPage.tsx`):**
   - Added SQL-filtered `geographic_scope`, `category`, `missing_deadline`, `missing_eligibility`, and `duplicate_candidates` queue filters plus SQL `SubmissionSummaryOut` counts (`India`, `Global`, `International`, missing deadlines, duplicate candidates) and analytics totals (`missing_deadlines_count`, `by_geographic_scope`).

---

## 4. Verification Results

- **Backend Static Checks:** `ruff format --check` (`157 files`), `ruff check` (`0 errors`), `mypy app` (`120 files`, `0 errors`), `alembic upgrade head` & `alembic check` (`No new upgrade operations detected`).
- **Backend Test Suite (`pytest`):** `147 passed, 0 failed` (including new `tests/test_indian_opportunity_coverage.py` with mocked HTTP transports and real PostgreSQL/Redis).
- **Frontend Verification:** `npm run lint` (`0 errors`, 5 pre-existing fast-refresh warnings), `npm run typecheck` (`0 errors`), `vitest run --maxWorkers=1` (`13` files, `51 passed`), `npm run build` (`vite build` succeeded).
- **Infrastructure & Live Sync:** `docker compose config --quiet` valid; `/healthz` (`ok`) and `/readyz` (`ready`) healthy; controlled live `bootstrap-sources` + `sync-sources` succeeded across all `15` sources (`0` failing, `154` `pending_verification` opportunities).

---

## 5. Remaining Limitations & Recommendations

1. **Human Moderation Backlog:** `154` real ingested opportunities await manual admin review on `/admin/ingestion` before appearing on the student discovery feed (intentional trust safeguard — zero automated publishing).
2. **Dynamic/JS Portals Not Scraped:** Government portals (`NSP`, `AICTE NIP`, `NCS`), CSR portals (`Reliance Foundation`, `Buddy4Study`), and private company SPAs without public feeds remain unintegrated until official open feeds/partnerships exist; admins can publish key annual scholarships/drives manually.
3. **Evolving Candidate Quality Filtering:** Unstop keyword queries (`searchTerm=software`, `developer`) capture high-signal developer roles and exclude HR/sales/marketing/webinar noise, though periodic review of `exclude_patterns` in `app/db/real_sources.py` is recommended as new listing titles emerge.
