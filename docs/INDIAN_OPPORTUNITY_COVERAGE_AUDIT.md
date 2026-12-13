# DeadlineX — Indian Opportunity Coverage Baseline Audit

**Date:** 2026-12-13  
**Database:** Local PostgreSQL (`deadlinex`)  
**Scope:** Phase 1 audit prior to adding Indian opportunity sources, extraction upgrades, and India-specific filtering.

---

## 1. Executive Baseline Summary

At the start of this milestone, DeadlineX has **5 configured and active ingestion sources** producing **27 ingested opportunities** (all in `pending_verification`). While ingestion plumbing, SSRF safeguards, ETag conditional fetching, and admin moderation work end-to-end, student-relevant Indian coverage is severely constrained:

- **Category coverage gap:** 100% (`27 / 27`) of opportunities are `internships`; **`0` hackathons** and **`0` scholarships** are represented.
- **Geographic gap:** Only `11 / 27` (`40.7%`) are located in India (`16 / 27` are US, UK, or Qatar roles).
- **Role-relevance gap:** Out of the `11` India-based internships, **`7` are Paytm HR/Talent Acquisition roles**, `1` is Groww Content, `1` is Paytm Product Design, and only **`2` are India-based technical/product engineering roles** (Rubrik Bangalore `Software Engineer (UI) - Winter Intern` and `Product Management Intern`).
- **Deadline completeness:** **`27 / 27` (`100%`) lack an explicit application deadline** (`deadline_at IS NULL`, `is_rolling = false`) because upstream Greenhouse/Lever ATS boards omit closing dates.
- **Eligibility completeness:** `8 / 27` (`29.6%`) have empty structured eligibility (`{}` and `eligibility_text IS NULL`). Remaining `19 / 27` extract degree/branch/year hints deterministically.
- **Duplicate false positives:** `6 / 27` records carry fuzzy `duplicate_candidate_id` flags, including **2 cross-region false positives** caused by title-only fuzzy matching ignoring distinct locations (`Rubrik Sales Engineering Intern` Austin vs London, and `Scale AI Software Engineering Intern` Doha vs San Francisco).

---

## 2. Configured Sources Baseline (`opportunity_sources`)

| Source Name | Type | Connector | Enabled | Poll (min) | Rate/min | Reliability | Failures | Last Success (UTC) |
|---|---|---|---|---|---|---|---|---|
| Figma Careers — Greenhouse Job Board API | `api` | `json_api_generic` | `true` | 360 | 10 | `1.000` | 0 | `2026-12-13 06:34:39` |
| Groww Careers — Greenhouse Job Board API | `api` | `json_api_generic` | `true` | 360 | 10 | `1.000` | 0 | `2026-12-13 06:34:40` |
| Paytm Careers — Lever Postings API | `api` | `json_api_generic` | `true` | 360 | 10 | `1.000` | 0 | `2026-12-13 06:34:42` |
| Rubrik Careers — Greenhouse Job Board API | `api` | `json_api_generic` | `true` | 360 | 10 | `1.000` | 0 | `2026-12-13 06:34:43` |
| Scale AI Careers — Greenhouse Job Board API | `api` | `json_api_generic` | `true` | 360 | 10 | `1.000` | 0 | `2026-12-13 06:34:44` |

All 5 sources support HTTP conditional caching via `ETag` (`304 Not Modified` verified on re-sync).

---

## 3. Categories & Record Counts

### Categories (`categories`)
| Slug | Display Name | Active | Total Records | Published (`verified`) | Pending Verification |
|---|---|---|---|---|---|
| `internships` | Internships | `true` | 27 | 0 | 27 |
| `hackathons` | Hackathons | `true` | 0 | 0 | 0 |
| `scholarships` | Scholarships | `true` | 0 | 0 | 0 |

### Opportunities by Organization & Geography
| Organization | Total | India-Based | International | Roles Summary |
|---|---|---|---|---|
| **Figma** | 8 | 0 | 8 | 5 PhD Intern (US), 1 Product Design (US), 2 SWE Intern (US & London) |
| **Groww** | 1 | 1 | 0 | Content - Intern (Bengaluru) |
| **Paytm** | 8 | 8 | 0 | 7 Talent Acquisition / HR Intern (Noida/Gurugram/Bangalore), 1 Product Design Intern (Noida) |
| **Rubrik** | 7 | 2 | 5 | Software Engineer UI Intern & PM Intern (Bangalore); 5 US/UK PM & Sales Eng |
| **Scale AI** | 3 | 0 | 3 | ML Research Intern (US), 2 SWE Intern (SF & Doha) |
| **Total** | **27** | **11 (40.7%)** | **16 (59.3%)** | Only 2 India tech/product roles; 0 India software internships outside Rubrik UI |

---

## 4. Quality & Normalization Gaps Identified in Existing Pipeline

1. **Geographic Metadata Absence**: Location is stored only as an unnormalized free-text string (`location`, e.g. `"Bangalore"` alongside `"Bengaluru, India"`, `"Gurugram, Haryana"`, `"San Francisco, CA • New York, NY"`), with no canonical city normalization or structured India vs international filtering on discovery/admin queues.
2. **Work Mode Inference**: `work_mode` is `NULL` on 19/27 records even when descriptions explicitly specify onsite requirements (e.g., Rubrik Bangalore UI Intern stating `"No remote options"` / `"onsite internship"`). Conversely, naive substring matching must not confuse `"No remote options"` with `"remote"`.
3. **Pagination Support Missing in Connectors**: `JsonApiConnector` parses a single HTTP response only (`SafeFetcher.fetch` called once per source run). Public ATS/hackathon APIs that paginate via query offsets/pages (e.g., SmartRecruiters, Devfolio, MLH JSON) or RSS/HTML follow-ups cannot fetch beyond page 1 without bounded pagination support.
4. **Cross-Location False Duplicate Flags**: `detect_duplicate_opportunity` compares organization, deadline proximity, and title similarity (`>= 0.80`) without checking location compatibility, producing false warnings across distinct city/country postings (e.g., Scale AI Doha vs SF, Rubrik Austin vs London).
5. **Removed-Listing Reconciliation Heuristic**: `_reconcile_removed_source_opportunities` currently expires absent `external_id`s whenever `not run_errors and len(entries) < max_items`. If a multi-page or filtered feed returns a partial snapshot or fails mid-pagination, incomplete snapshots must never expire valid listings.
6. **Admin Filtering Limitations**: `/admin/ingestion` only filters submissions by `status`, lacking category, Indian vs international, missing-deadline, missing-eligibility, and duplicate-candidate filters needed for efficient triage as catalog volume grows.

---

## 5. Preservation Baseline Verification

- Pre-existing orphaned test submissions (`22` synthetic `source_id IS NULL` rows) were previously cleaned in Phase 4 (`purge-orphaned-test-submissions`).
- Real `deadlinex` tables currently contain `27` opportunities, `27` linked submissions, `0` demo records, and `5` enabled official sources.
- No existing real opportunities, user accounts, bookmarks, applications, or audit history will be deleted or overwritten during this milestone.
