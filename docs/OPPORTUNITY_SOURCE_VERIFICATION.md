# DeadlineX — Source Trustworthiness & Link Verification Report

**Audit Date:** 2026-12-13  
**Total Integrated Sources Evaluated:** **15**  

---

## 1. Source-by-Source Trust Matrix

| Source Name | Type | Trust | Classification | Records | HTTP / Latest Sync Status | Link Outcomes | Trust Rationale |
| --- | :---: | :---: | --- | ---: | --- | --- | --- |
| Devfolio Open Hackathons — Public API | `api` | `medium` | `established_aggregator` | 22 | `completed` (HTTP 304, 0 fails) | `{'verified_platform': 22}` | Permitted public aggregator API; individual organizer quality, fees, and copy vary and require item-level moderation. |
| Figma Careers — Greenhouse Job Board API | `api` | `high` | `official_ats` | 8 | `completed` (HTTP 304, 0 fails) | `{'redirected_valid': 7, 'requires_manual_review': 1}` | Official company Greenhouse/Lever ATS API; direct employer provenance verified via robots.txt. |
| Foundation For Excellence (FFE) — India Scholarships API | `api` | `high` | `official_website` | 13 | `completed` (HTTP 200, 0 fails) | `{'verified_official': 13}` | Official Foundation For Excellence (FFE) WordPress REST API; note 5 pages contain stale 2022-2024 copy. |
| GTM Hackathons — Open Contests API | `api` | `medium` | `established_aggregator` | 11 | `completed` (HTTP 200, 0 fails) | `{'verified_platform': 4, 'requires_manual_review': 7}` | Permitted public aggregator API; individual organizer quality, fees, and copy vary and require item-level moderation. |
| Groww Careers — Greenhouse Job Board API | `api` | `high` | `official_ats` | 1 | `completed` (HTTP 304, 0 fails) | `{'verified_official': 1}` | Official company Greenhouse/Lever ATS API; direct employer provenance verified via robots.txt. |
| HackerEarth Ongoing Challenges — Public API | `api` | `medium` | `established_aggregator` | 2 | `completed` (HTTP 200, 0 fails) | `{'redirected_valid': 2}` | Permitted public aggregator API; individual organizer quality, fees, and copy vary and require item-level moderation. |
| Meesho Careers — Lever Postings API | `api` | `high` | `official_ats` | 0 | `completed` (HTTP 304, 0 fails) | `{}` | Official Lever Postings API (`api.lever.co/v0/postings/meesho`); `0` open engineering intern requisitions currently active upstream. |
| MongoDB Careers — Greenhouse Job Board API | `api` | `high` | `official_ats` | 5 | `completed` (HTTP 200, 0 fails) | `{'redirected_valid': 5}` | Official company Greenhouse/Lever ATS API; direct employer provenance verified via robots.txt. |
| Paytm Careers — Lever Postings API | `api` | `high` | `official_ats` | 8 | `completed` (HTTP 304, 0 fails) | `{'verified_official': 8}` | Official company Greenhouse/Lever ATS API; direct employer provenance verified via robots.txt. |
| Rubrik Careers — Greenhouse Job Board API | `api` | `high` | `official_ats` | 7 | `completed` (HTTP 304, 0 fails) | `{'requires_manual_review': 7}` | Official company Greenhouse/Lever ATS API; direct employer provenance verified via robots.txt. |
| Scale AI Careers — Greenhouse Job Board API | `api` | `high` | `official_ats` | 3 | `completed` (HTTP 304, 0 fails) | `{'verified_official': 3}` | Official company Greenhouse/Lever ATS API; direct employer provenance verified via robots.txt. |
| Unstop Developer Internships — Public API | `api` | `medium` | `established_aggregator` | 24 | `completed` (HTTP 200, 0 fails) | `{'verified_platform': 24}` | Permitted public aggregator API; individual organizer quality, fees, and copy vary and require item-level moderation. |
| Unstop Open Hackathons — Public API | `api` | `medium` | `established_aggregator` | 24 | `completed` (HTTP 200, 0 fails) | `{'verified_platform': 24}` | Permitted public aggregator API; individual organizer quality, fees, and copy vary and require item-level moderation. |
| Unstop Open Scholarships — Public API | `api` | `medium` | `established_aggregator` | 4 | `completed` (HTTP 200, 0 fails) | `{'verified_platform': 4}` | Permitted public aggregator API; individual organizer quality, fees, and copy vary and require item-level moderation. |
| Unstop Software Internships — Public API | `api` | `medium` | `established_aggregator` | 22 | `completed` (HTTP 200, 0 fails) | `{'verified_platform': 22}` | Permitted public aggregator API; individual organizer quality, fees, and copy vary and require item-level moderation. |

---

## 2. External Application URL Check Summary (`SafeFetcher`, 154 Unique URLs)

- **HTTP `200` Confirmed:** `140 / 154` application URLs returned HTTP `200` cleanly (`25` `verified_official`, `14` `redirected_valid`, `100` `verified_platform` across Devfolio/Unstop/GTM/HackerEarth, plus `1` redirect to generic `/careers/` root).
- **Blocked by `robots.txt` (`7` Rubrik URLs):** `www.rubrik.com/robots.txt` disallows automated fetches -> classified **`requires_manual_review`** (`not` treated as expired; official Greenhouse ATS API confirmed active).
- **Blocked by Terms of Service (`7` Devpost URLs from GTM Hackathons):** `info.devpost.com/terms` prohibits automated crawling -> never fetched -> classified **`requires_manual_review`**.
- **Generic Redirect Flagged (`1` Figma URL):** `https://boards.greenhouse.io/figma/jobs/6219995004?gh_jid=6219995004` redirected to `https://www.figma.com/careers/` (`Careers at Figma`) while the other 7 Figma roles resolved cleanly to `job-boards.greenhouse.io` -> flagged **`potentially_withdrawn`** / **`requires_manual_review`**.
