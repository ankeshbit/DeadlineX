# DeadlineX — Phase 5 Opportunity Audit Baseline

**Captured At:** 2026-12-13T13:35+05:30 (PostgreSQL `deadlinex` live query)
**Git Branch:** `main` (`fe25c3f` + uncommitted Indian Coverage milestone work preserved)
**Alembic Revision:** `0008_p4_06_geography_metadata`

---

## 1. Database Table Row Counts Baseline

| Table / Metric | Count | Notes |
| --- | ---: | --- |
| `opportunities` | 154 | Preserved 100% intact (`0` archived, `0` deleted) |
| `opportunity_submissions` | 154 | 1:1 staged attribution (`154` `pending`) |
| `opportunity_sources` | 15 | All 15 curated sources enabled |
| `opportunity_source_runs` | 60 | Historical sync telemetry |
| `opportunity_raw_items` | 156 | Raw ingested provenance snapshots |
| `extraction_jobs` | 236 | Extraction run history |
| `opportunity_verifications` | 197 | `154` `created` + `43` automatic source re-sync `edited` (`0` manual admin edits) |
| `opportunity_reports` | 0 | No user reports filed yet |
| `users` | 1 | Preserved intact |
| `saved_opportunities` | 0 | Preserved intact |
| `applications` | 0 | Preserved intact |
| `reminders` | 0 | Preserved intact |
| `notifications` | 0 | Preserved intact |
| `audit_logs` | 79 | Immutable audit trail preserved |

---

## 2. Opportunity Distribution Baseline (`154` Records)

- **Verification Status:** `pending_verification = 154`, `verified = 0`, `rejected = 0`, `expired = 0`
- **Category:** `internships = 78`, `hackathons = 59`, `scholarships = 17`
- **Geographic Scope:** `india = 91`, `global = 30`, `international = 19`, `unknown (NULL) = 14`
- **Missing Deadlines (`deadline_at IS NULL`):** 45
- **Missing Eligibility (`eligibility == {}` and `eligibility_text` empty):** 28
- **Pre-existing `duplicate_candidate_id` Links:** 7

### Records by Primary Source

| Source Name | Type | Records | Enabled | Reliability | Consecutive Failures | Last Success |
| --- | :---: | ---: | :---: | ---: | ---: | --- |
| Devfolio Open Hackathons — Public API | `api` | 22 | `True` | 1.000 | 0 | `2026-12-13 07:49:57` |
| Figma Careers — Greenhouse Job Board API | `api` | 8 | `True` | 1.000 | 0 | `2026-12-13 07:49:58` |
| Foundation For Excellence (FFE) — India Scholarships API | `api` | 13 | `True` | 1.000 | 0 | `2026-12-13 07:50:02` |
| GTM Hackathons — Open Contests API | `api` | 11 | `True` | 1.000 | 0 | `2026-12-13 07:50:03` |
| Groww Careers — Greenhouse Job Board API | `api` | 1 | `True` | 1.000 | 0 | `2026-12-13 07:50:04` |
| HackerEarth Ongoing Challenges — Public API | `api` | 2 | `True` | 1.000 | 0 | `2026-12-13 07:50:05` |
| Meesho Careers — Lever Postings API | `api` | 0 | `True` | 1.000 | 0 | `2026-12-13 07:50:08` |
| MongoDB Careers — Greenhouse Job Board API | `api` | 5 | `True` | 0.333 | 0 | `2026-12-13 07:50:09` |
| Paytm Careers — Lever Postings API | `api` | 8 | `True` | 1.000 | 0 | `2026-12-13 07:50:13` |
| Rubrik Careers — Greenhouse Job Board API | `api` | 7 | `True` | 1.000 | 0 | `2026-12-13 07:50:15` |
| Scale AI Careers — Greenhouse Job Board API | `api` | 3 | `True` | 1.000 | 0 | `2026-12-13 07:50:16` |
| Unstop Developer Internships — Public API | `api` | 24 | `True` | 1.000 | 0 | `2026-12-13 07:50:18` |
| Unstop Open Hackathons — Public API | `api` | 24 | `True` | 1.000 | 0 | `2026-12-13 07:50:20` |
| Unstop Open Scholarships — Public API | `api` | 4 | `True` | 1.000 | 0 | `2026-12-13 07:50:21` |
| Unstop Software Internships — Public API | `api` | 22 | `True` | 1.000 | 0 | `2026-12-13 07:50:24` |

---

## 3. Complete Baseline Snapshot Index (All 154 IDs Preserved)

| # | Opportunity ID | Category | Status | Geo Scope | Country | Deadline (UTC) | Organization | Title | Source |
| ---: | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `741d1e22-c00d-4995-a612-d5ae85b3d6a4` | `internships` | `pending_verification` | `international` | `United States` | `NULL` | Figma | Product Design Intern (2027) | Figma Careers — Greenhouse Job Board API |
| 2 | `7a083930-e1fc-4266-81c1-08f22ba26b35` | `internships` | `pending_verification` | `international` | `United Kingdom` | `NULL` | Figma | Software Engineer Intern (London, United Kingdom) (Summer 2027) | Figma Careers — Greenhouse Job Board API |
| 3 | `8548d717-77aa-4f52-8908-1dbe326240bd` | `internships` | `pending_verification` | `international` | `United States` | `NULL` | Figma | Software Engineer Intern (Summer 2027) | Figma Careers — Greenhouse Job Board API |
| 4 | `90ad4489-063e-4226-b739-365676d9073a` | `internships` | `pending_verification` | `international` | `United States` | `NULL` | Figma | PhD Intern, AI Applied Scientist (2027) | Figma Careers — Greenhouse Job Board API |
| 5 | `a2dce4f8-32e9-4bcb-a428-51757a14bb54` | `internships` | `pending_verification` | `international` | `United States` | `NULL` | Figma | PhD Intern, Security Engineer (2027) | Figma Careers — Greenhouse Job Board API |
| 6 | `baff3570-1cbe-411f-92b6-f2f51a2702a6` | `internships` | `pending_verification` | `international` | `United States` | `NULL` | Figma | PhD Intern, Software Engineer - Interaction Design (2027) | Figma Careers — Greenhouse Job Board API |
| 7 | `ed19e9bd-b1a9-4748-b2e6-cb255ac3a09f` | `internships` | `pending_verification` | `international` | `United States` | `NULL` | Figma | PhD Intern, Data Science (2027) | Figma Careers — Greenhouse Job Board API |
| 8 | `feef2bca-f821-4302-91a7-08a83f5617f8` | `internships` | `pending_verification` | `international` | `United States` | `NULL` | Figma | PhD Intern, Software Engineer - Graphics (2027) | Figma Careers — Greenhouse Job Board API |
| 9 | `3464d88f-d1f3-4aa2-a76f-9513ec89c1bb` | `internships` | `pending_verification` | `india` | `India` | `NULL` | Groww | Content - Intern | Groww Careers — Greenhouse Job Board API |
| 10 | `0571e051-516e-49b3-bb7a-edd65272e3b5` | `internships` | `pending_verification` | `india` | `India` | `NULL` | Paytm | Talent Acquisition Intern | Paytm Careers — Lever Postings API |
| 11 | `0608ead6-0b10-4923-af19-24b32d62a2ba` | `internships` | `pending_verification` | `india` | `India` | `NULL` | Paytm | Talent Acquisition Intern - Bangalore | Paytm Careers — Lever Postings API |
| 12 | `18c85e68-361c-419d-b81e-489951dcbede` | `internships` | `pending_verification` | `india` | `India` | `NULL` | Paytm | Talent Acquisition Intern | Paytm Careers — Lever Postings API |
| 13 | `44236f88-ce15-4f77-8a2d-ab6f62e7a3a8` | `internships` | `pending_verification` | `india` | `India` | `NULL` | Paytm | Talent Acquisition Intern - IT Recruitment | Paytm Careers — Lever Postings API |
| 14 | `56116600-fdb8-4903-b68a-42244e8d110f` | `internships` | `pending_verification` | `india` | `India` | `NULL` | Paytm | Talent Acquisition Intern - Noida | Paytm Careers — Lever Postings API |
| 15 | `59cec96e-36d8-4ecc-9397-1c173cb032be` | `internships` | `pending_verification` | `india` | `India` | `NULL` | Paytm | Intern - Talent Acquisition | Paytm Careers — Lever Postings API |
| 16 | `696b9926-42d8-4161-80ed-f6edb683010b` | `internships` | `pending_verification` | `india` | `India` | `NULL` | Paytm | Talent Acquisition Internship | Paytm Careers — Lever Postings API |
| 17 | `7de53f49-d25d-46d0-b7b0-02f00044d72c` | `internships` | `pending_verification` | `india` | `India` | `NULL` | Paytm | Product Design Intern - Growth & Communication | Paytm Careers — Lever Postings API |
| 18 | `2c7e7645-6b68-4a80-9bba-24e2dd00260a` | `internships` | `pending_verification` | `global` | `Global` | `NULL` | Rubrik | Product Growth Intern (MBA), Summer 2027 | Rubrik Careers — Greenhouse Job Board API |
| 19 | `49802d4d-b6b3-4356-9978-af66c6c8a60f` | `internships` | `pending_verification` | `global` | `Global` | `NULL` | Rubrik | Product Management Intern (MSP), Winter 2027 | Rubrik Careers — Greenhouse Job Board API |
| 20 | `54f8bfe7-835d-4e0c-bbb9-52628cb6f667` | `internships` | `pending_verification` | `india` | `India` | `NULL` | Rubrik | Software Engineer (UI) - Winter Intern | Rubrik Careers — Greenhouse Job Board API |
| 21 | `69b02e2a-b476-4146-8f39-bccf5f87a338` | `internships` | `pending_verification` | `global` | `Global` | `NULL` | Rubrik | Product Management Intern (RCV), Summer 2027 | Rubrik Careers — Greenhouse Job Board API |
| 22 | `9aa5d8ea-0f68-415f-8136-6cdf995fae44` | `internships` | `pending_verification` | `international` | `United Kingdom` | `NULL` | Rubrik | Sales Engineering Intern (London), Summer 2027 | Rubrik Careers — Greenhouse Job Board API |
| 23 | `b755593f-cce8-4f6c-8724-8d4c552a085a` | `internships` | `pending_verification` | `international` | `United States` | `NULL` | Rubrik | Sales Engineering Intern, Summer 2027 | Rubrik Careers — Greenhouse Job Board API |
| 24 | `f24dbc2a-e510-455c-bda0-03bf159a1517` | `internships` | `pending_verification` | `india` | `India` | `NULL` | Rubrik | Product Management Intern | Rubrik Careers — Greenhouse Job Board API |
| 25 | `2e6c64bf-d5fc-4448-90d9-06f701002424` | `internships` | `pending_verification` | `international` | `United States` | `NULL` | Scale AI | Software Engineering Intern (Summer 2027) | Scale AI Careers — Greenhouse Job Board API |
| 26 | `470fc0ad-bec2-436c-ae39-822987cd7ff1` | `internships` | `pending_verification` | `international` | `United States` | `NULL` | Scale AI | Machine Learning Research Intern (Summer 2027) | Scale AI Careers — Greenhouse Job Board API |
| 27 | `a33d7a6b-247c-409f-b265-ed57f0a6d28c` | `internships` | `pending_verification` | `international` | `Qatar` | `NULL` | Scale AI | Software Engineering Intern (Summer 2027) | Scale AI Careers — Greenhouse Job Board API |
| 28 | `0f466013-531a-41ed-a956-d2fa8a3765f5` | `hackathons` | `pending_verification` | `global` | `Global` | `2026-12-22 20:00` | Atlassian | Codegeist 2026: Build with context. Ship with confidence. | GTM Hackathons — Open Contests API |
| 29 | `2922a725-94a9-4d57-a66d-ed36a3f72f0a` | `hackathons` | `pending_verification` | `global` | `Global` | `2027-01-11 16:00` | Cognizant | Open Agentic Web Challenge | GTM Hackathons — Open Contests API |
| 30 | `70b27087-3030-4cfe-aa9a-70a0b45b8216` | `hackathons` | `pending_verification` | `global` | `Global` | `2027-02-12 17:30` | Innovation Hacks | AGENTRA 2K26 | GTM Hackathons — Open Contests API |
| 31 | `7800543d-06ba-4a3b-9bab-2d7a56cc2fad` | `hackathons` | `pending_verification` | `global` | `Global` | `2027-01-26 01:00` | Twilio | Twilio Voice AI Hackathon | GTM Hackathons — Open Contests API |
| 32 | `801e8e60-6d9a-4e3c-a2cf-1027449a3906` | `hackathons` | `pending_verification` | `global` | `Global` | `2027-01-12 19:00` | Cloud9 | Cloud9 x JetBrains: Sky's The Limit Hackathon 2026 | GTM Hackathons — Open Contests API |
| 33 | `9eb016d3-e3db-42fa-9b1b-032ac4a9fcfc` | `hackathons` | `pending_verification` | `global` | `Global` | `2027-01-18 07:59` | Yugabyte | ContextCon: Remember Everything | GTM Hackathons — Open Contests API |
| 34 | `a7666f60-eb17-4ed5-80ce-0c377b3398b9` | `hackathons` | `pending_verification` | `global` | `Global` | `2026-12-21 17:00` | Starfield Labs & BAND | Dark Factory Hackathon | GTM Hackathons — Open Contests API |
| 35 | `bdf25042-1c35-4efd-9fea-fa5caa7353e4` | `hackathons` | `pending_verification` | `global` | `Global` | `2026-12-13 16:00` | lablab | Agent Stack 48: AI Agents & Tools Hackathon | GTM Hackathons — Open Contests API |
| 36 | `d86316ff-4be2-4d68-8de8-8a10ef9dcd00` | `hackathons` | `pending_verification` | `global` | `Global` | `2026-12-18 22:00` | HETIC | AI Agents for Founders Challenge — HETIC 2026 | GTM Hackathons — Open Contests API |
| 37 | `ed331d0d-6bff-4f7d-89c9-2bc397d87699` | `hackathons` | `pending_verification` | `global` | `Global` | `2026-12-31 15:15` | Zyrelyx | Zyrelyx Global AI Hackathon | GTM Hackathons — Open Contests API |
| 38 | `fa8ceffa-9a3c-45c3-a942-1c43584f28fd` | `hackathons` | `pending_verification` | `null` | `null` | `2026-12-19 09:00` | Codex Community Events | Codex for GTM Engineering Hackathon - Warsaw | GTM Hackathons — Open Contests API |
| 39 | `11968311-93f7-4d34-bc1e-7e32ee1ac780` | `scholarships` | `pending_verification` | `india` | `India` | `NULL` | Foundation For Excellence (FFE) | FFE – GlobalLogic Scholarship Program | Foundation For Excellence (FFE) — India Scholarships API |
| 40 | `12bb5eb8-1f1a-4f8c-88c6-f7335f844980` | `scholarships` | `pending_verification` | `india` | `India` | `NULL` | Foundation For Excellence (FFE) | FFE-KLA Foundation Scholarship Program | Foundation For Excellence (FFE) — India Scholarships API |
| 41 | `12c46b35-523a-4cf0-8af0-b802bb128794` | `scholarships` | `pending_verification` | `india` | `India` | `NULL` | Foundation For Excellence (FFE) | FFE – Indus Scholarship Program | Foundation For Excellence (FFE) — India Scholarships API |
| 42 | `461da35f-ba3b-4d7a-a1d4-9e59ad559e03` | `scholarships` | `pending_verification` | `india` | `India` | `NULL` | Foundation For Excellence (FFE) | FFE-SG GSC Scholarship | Foundation For Excellence (FFE) — India Scholarships API |
| 43 | `6e078b89-a03b-4cc2-a89b-e3dcff1da8f3` | `scholarships` | `pending_verification` | `india` | `India` | `NULL` | Foundation For Excellence (FFE) | FFE – Synopsys Scholarship Program | Foundation For Excellence (FFE) — India Scholarships API |
| 44 | `70c3628c-70c4-4a84-ab10-43f7354f04ac` | `scholarships` | `pending_verification` | `india` | `India` | `NULL` | Foundation For Excellence (FFE) | FFE Tesco Scholarship | Foundation For Excellence (FFE) — India Scholarships API |
| 45 | `7238b5f8-4455-45d9-82f5-117d1a731091` | `scholarships` | `pending_verification` | `india` | `India` | `NULL` | Foundation For Excellence (FFE) | FFE SUN Mehta Education Foundation (USA) Scholarship program | Foundation For Excellence (FFE) — India Scholarships API |
| 46 | `c1ef6e81-acbb-4754-88ae-eda1b7e17cf5` | `scholarships` | `pending_verification` | `india` | `India` | `NULL` | Foundation For Excellence (FFE) | FFE – Info Edge Scholarship Program | Foundation For Excellence (FFE) — India Scholarships API |
| 47 | `d26ba3d6-1657-4670-a4b1-262b53ececa4` | `scholarships` | `pending_verification` | `india` | `India` | `NULL` | Foundation For Excellence (FFE) | FFE-ACTAA Scholarship Program | Foundation For Excellence (FFE) — India Scholarships API |
| 48 | `e2d065d7-33bb-4eef-9fca-edd8f4850c18` | `scholarships` | `pending_verification` | `india` | `India` | `NULL` | Foundation For Excellence (FFE) | FFE WSP Scholarship Program | Foundation For Excellence (FFE) — India Scholarships API |
| 49 | `ea038de8-2792-4444-a369-f043f96ba18f` | `scholarships` | `pending_verification` | `india` | `India` | `NULL` | Foundation For Excellence (FFE) | FFE-GSK Scholarship Program | Foundation For Excellence (FFE) — India Scholarships API |
| 50 | `f4a32fd2-557e-41a7-adbb-eadf0e006d5b` | `scholarships` | `pending_verification` | `india` | `India` | `NULL` | Foundation For Excellence (FFE) | FFE Shraman Scholarship Program | Foundation For Excellence (FFE) — India Scholarships API |
| 51 | `fb87f329-bc43-4738-a7f2-447c3a91e559` | `scholarships` | `pending_verification` | `india` | `India` | `NULL` | Foundation For Excellence (FFE) | FFE-Collins Aerospace Scholarship Program | Foundation For Excellence (FFE) — India Scholarships API |
| 52 | `9e65c5ef-b122-4c94-85c2-039ba405486a` | `scholarships` | `pending_verification` | `india` | `India` | `2026-12-22 18:30` | Cornixe Edutech Pvt. Ltd. | Student Career Development Program | Unstop Open Scholarships — Public API |
| 53 | `b20c7fa4-1792-4f07-8ee6-56b7b02ca8fd` | `scholarships` | `pending_verification` | `india` | `India` | `2026-12-30 18:30` | Indian Institute of Science Education and Research (IISER) Berhampur | IISER Berhampur Post-Doctoral Research Fellowship (PDRF) 2025-26 | Unstop Open Scholarships — Public API |
| 54 | `b99f9e61-00c1-49ea-9dbc-8a58a7609b66` | `scholarships` | `pending_verification` | `india` | `India` | `2026-12-24 18:30` | DHANVEE MARKET INTELLIGENCE | Dhanvee National Data Analytics & FinTech Scholarship Program 2027 | Unstop Open Scholarships — Public API |
| 55 | `edc98032-e778-4fbd-a45b-59d506378aa3` | `scholarships` | `pending_verification` | `india` | `India` | `2026-12-13 18:30` | ICFAI Business School (IBS) | Scholarships for MBA aspirants | Unstop Open Scholarships — Public API |
| 56 | `064d2879-e24f-471c-9f7d-44dc4569e2b2` | `internships` | `pending_verification` | `india` | `India` | `2026-12-14 18:30` | Raytrace | Software Engineering Internship (AI & Open Source) | Unstop Software Internships — Public API |
| 57 | `06857fc7-b202-4871-bb32-5dfc1d3b5c67` | `internships` | `pending_verification` | `india` | `India` | `2026-12-24 18:29` | RIMS Bizzserve Pvt. Ltd. | Software Engineering Internship | Unstop Software Internships — Public API |
| 58 | `0920fe4c-e809-43a6-913b-313cf4db5247` | `internships` | `pending_verification` | `india` | `India` | `2026-12-13 18:30` | Maa Software Solutions | Campus Growth Internship | Unstop Software Internships — Public API |
| 59 | `14ed5913-bc45-413d-baa8-676f45a79894` | `internships` | `pending_verification` | `india` | `India` | `2026-12-13 18:30` | Maa Software Solutions | Marketing Internship | Unstop Software Internships — Public API |
| 60 | `1d7df6c7-8049-422f-9cd9-5c7c1e7dfb1e` | `internships` | `pending_verification` | `india` | `India` | `2027-01-10 12:47` | BuildUForward | Software Development Internship | Unstop Software Internships — Public API |
| 61 | `22c5e28c-de56-484d-a7ed-28f8aebdf9a8` | `internships` | `pending_verification` | `india` | `India` | `2026-12-18 18:30` | Revvity | Software developer internship | Unstop Software Internships — Public API |
| 62 | `2881f1f8-aca8-4813-8e56-e66fe0bcd29c` | `internships` | `pending_verification` | `india` | `India` | `2026-12-16 18:30` | Digital Back Office | Software Engineer Internship (AI) | Unstop Software Internships — Public API |
| 63 | `397ca629-f09e-4f48-892c-3d144ef05eff` | `internships` | `pending_verification` | `india` | `India` | `2026-12-19 01:49` | Tringflow Private Limited | Software Internship (Unified Platform) | Unstop Software Internships — Public API |
| 64 | `3afd91b3-ba66-408b-90ec-eb0b9430dcb5` | `internships` | `pending_verification` | `india` | `India` | `2026-12-17 18:30` | Confluent Solutions | Software Development Engineer Internship | Unstop Software Internships — Public API |
| 65 | `5217b09e-c0cb-4a28-be99-4c189835fc49` | `internships` | `pending_verification` | `india` | `India` | `2026-12-15 18:30` | Maa Software Solutions | Campus Marketing Internship | Unstop Software Internships — Public API |
| 66 | `614433e7-cbbb-42fe-bb99-9227348baf37` | `internships` | `pending_verification` | `india` | `India` | `2026-12-15 18:30` | Kareers Pvt. Ltd. | Software Engineer Internship | Unstop Software Internships — Public API |
| 67 | `701e1198-adec-4ad4-8f7e-1978c35760b0` | `internships` | `pending_verification` | `india` | `India` | `2026-12-24 18:30` | Salesduo | Software Engineer Internship | Unstop Software Internships — Public API |
| 68 | `8c137ef9-746b-4f0a-97dd-aa01abcbbb67` | `internships` | `pending_verification` | `india` | `India` | `2026-12-26 12:01` | Rubrik | Software Engineer (UI) - Winter Internship | Unstop Software Internships — Public API |
| 69 | `9ba922f5-b7c6-4c47-a191-3b94f3241520` | `internships` | `pending_verification` | `india` | `India` | `2026-12-13 18:30` | Maa Software Solutions | Campus Representative | Unstop Software Internships — Public API |
| 70 | `b5932f81-83b9-491e-ae8f-7c9632526831` | `internships` | `pending_verification` | `india` | `India` | `2026-12-18 18:30` | Visa Inc. | Software Engineering Internship | Unstop Software Internships — Public API |
| 71 | `b938579c-386a-4b88-8bd4-613b3574ff70` | `internships` | `pending_verification` | `india` | `India` | `2026-12-15 18:30` | Maa Software Solutions | Campus Advocate | Unstop Software Internships — Public API |
| 72 | `c29d6838-f025-4f15-942a-fe5d9121c871` | `internships` | `pending_verification` | `india` | `India` | `2026-12-15 18:30` | Maa Software Solutions | Social Media Internship | Unstop Software Internships — Public API |
| 73 | `d19ee3ca-f6e9-4ff3-8392-363b79b87330` | `internships` | `pending_verification` | `india` | `India` | `2026-12-15 18:30` | Maa Software Solutions | Student Marketing Internship | Unstop Software Internships — Public API |
| 74 | `d5f272be-570d-48c8-9924-14ab1da5c368` | `internships` | `pending_verification` | `india` | `India` | `2026-12-17 18:30` | BestQ Software Private Limited | Sales Development Representative | Unstop Software Internships — Public API |
| 75 | `e164a619-a213-4a14-98dd-b0f6401fb6d1` | `internships` | `pending_verification` | `india` | `India` | `2026-12-22 18:30` | Alteryx Software India Private Limited | Vulnerability Management Internship | Unstop Software Internships — Public API |
| 76 | `eeb07af2-3fd5-4ad6-bbd0-3eba2d880cba` | `internships` | `pending_verification` | `india` | `India` | `2026-12-19 18:30` | SkillMe | Software Development Internship | Unstop Software Internships — Public API |
| 77 | `fdcdb081-3c66-467c-a6d3-05d016a85a9b` | `internships` | `pending_verification` | `india` | `India` | `2026-12-18 18:30` | Innovynex Solutions Private Limited | Software Development Engineer Internship | Unstop Software Internships — Public API |
| 78 | `05afaa90-97ba-4e82-87af-e97afc071e29` | `internships` | `pending_verification` | `india` | `India` | `2026-12-19 18:30` | FlashAI Technologies | Full Stack Developer Internship | Unstop Developer Internships — Public API |
| 79 | `1368aef3-bb87-4aa8-a319-907a77723afb` | `internships` | `pending_verification` | `india` | `India` | `2026-12-25 18:30` | FinArc | Frontend Developer Internship | Unstop Developer Internships — Public API |
| 80 | `150750c1-075c-4ce4-8eaf-8d7a92d8dae2` | `internships` | `pending_verification` | `india` | `India` | `2026-12-23 06:37` | BTOW Pvt. Ltd. | Full Stack Developer Internship | Unstop Developer Internships — Public API |
| 81 | `20654c98-9212-4cb7-800f-79be451f5e18` | `internships` | `pending_verification` | `india` | `India` | `2026-12-18 18:30` | Kuberzo | Mobile Application Developer Internship | Unstop Developer Internships — Public API |
| 82 | `2e1deac9-4372-4684-86c7-081f5638a25f` | `internships` | `pending_verification` | `india` | `India` | `2026-12-24 18:30` | Dxtrlab Private Limited | Full Stack Developer Internship | Unstop Developer Internships — Public API |
| 83 | `34c3d850-4956-4908-b6ca-e4ee04499fb8` | `internships` | `pending_verification` | `india` | `India` | `2027-01-01 18:23` | Confluent Solutions | Full Stack Developer Internship | Unstop Developer Internships — Public API |
| 84 | `382967da-dfd8-4649-a17a-2dbaec05dbeb` | `internships` | `pending_verification` | `india` | `India` | `2027-01-09 17:45` | Codeatrix | Java Developer Internship | Unstop Developer Internships — Public API |
| 85 | `3f1a16e2-50cd-43a6-ac38-4149af1d4944` | `internships` | `pending_verification` | `india` | `India` | `2026-12-21 18:30` | Smaran AI | React & DB Developer Internship | Unstop Developer Internships — Public API |
| 86 | `474dfb01-b1c2-4bb6-8221-978315c1ffd1` | `internships` | `pending_verification` | `india` | `India` | `2026-12-15 18:20` | Am Developer | Junior Web Developer Internship | Unstop Developer Internships — Public API |
| 87 | `788f4a1c-f7fd-4b5c-bad6-02b268fb2853` | `internships` | `pending_verification` | `india` | `India` | `2026-12-18 18:30` | Softius Technologies | Full Stack Developer Internship | Unstop Developer Internships — Public API |
| 88 | `7ecd2c6b-f255-4b25-a4f2-498b37c19680` | `internships` | `pending_verification` | `india` | `India` | `2026-12-20 18:30` | Sclaria | Web Developer Internship | Unstop Developer Internships — Public API |
| 89 | `7ef37376-0fee-4393-a9b1-1fbd0447ba45` | `internships` | `pending_verification` | `india` | `India` | `2026-12-24 18:30` | Ignix Social | Web Developer Internship | Unstop Developer Internships — Public API |
| 90 | `85f56e27-1360-4407-84e3-7f3ffb91af1f` | `internships` | `pending_verification` | `india` | `India` | `2026-12-23 22:40` | Acemagick | AI Software Developer Internship | Unstop Developer Internships — Public API |
| 91 | `93c7bd90-454f-4a69-ae82-385afb4c8746` | `internships` | `pending_verification` | `india` | `India` | `2026-12-20 18:30` | Codeprogen Innovations | Full Stack Developer Internship | Unstop Developer Internships — Public API |
| 92 | `9cc084dc-1c1e-4c31-bd07-6c6612d32071` | `internships` | `pending_verification` | `india` | `India` | `2027-01-11 23:52` | Codeatrix | AI Developer Internship | Unstop Developer Internships — Public API |
| 93 | `9f325028-9212-46d7-bc4d-dd7d7b499278` | `internships` | `pending_verification` | `india` | `India` | `2026-12-16 18:30` | Light For Volunteer | Full Stack Developer Internship | Unstop Developer Internships — Public API |
| 94 | `a7e4f3fb-e243-4f54-b333-360a39842cfa` | `internships` | `pending_verification` | `india` | `India` | `2026-12-22 18:30` | B2World | Full Stack Developer Internship | Unstop Developer Internships — Public API |
| 95 | `ad52a920-d514-4ead-8a85-43bc25c8ac50` | `internships` | `pending_verification` | `india` | `India` | `2026-12-18 18:25` | Scalora Academy Private Limited | Frontend Developer Internship | Unstop Developer Internships — Public API |
| 96 | `c477caef-1caf-4008-a0f8-42160a58975a` | `internships` | `pending_verification` | `india` | `India` | `2026-12-17 18:30` | Kookfresh | Platform App Developer Internship | Unstop Developer Internships — Public API |
| 97 | `cb26c243-76de-44b6-92f4-687e379019bf` | `internships` | `pending_verification` | `india` | `India` | `2026-12-14 18:30` | ValidRaise | Backend Developer Internship | Unstop Developer Internships — Public API |
| 98 | `d14bd728-41d4-4f6c-9ba1-17e7b6f136b7` | `internships` | `pending_verification` | `india` | `India` | `2026-12-16 18:30` | Immverse Innovations Pvt. Ltd. | Mobile App Developer Internship | Unstop Developer Internships — Public API |
| 99 | `dc0673e2-cce6-4ce6-a6a0-9aaa712a84cc` | `internships` | `pending_verification` | `india` | `India` | `2026-12-22 18:30` | Klanvision | Full Stack Developer Internship | Unstop Developer Internships — Public API |
| 100 | `ee6cde5b-06a1-499c-b02f-1ba60ff12d0c` | `internships` | `pending_verification` | `india` | `India` | `2026-12-23 18:30` | Toadster Technologies Pvt Ltd. | Python AI Developer Trainee Internship | Unstop Developer Internships — Public API |
| 101 | `f0ea1081-3889-4c50-b250-ecb84c669dc3` | `internships` | `pending_verification` | `india` | `India` | `2026-12-20 18:30` | Aalteon | Software Developer Internship | Unstop Developer Internships — Public API |
| 102 | `05c36e11-13a6-44a4-941d-d5012cf4b8c8` | `hackathons` | `pending_verification` | `india` | `India` | `2027-01-05 18:29` | Devfolio Community | Makeathon 9.0 | Devfolio Open Hackathons — Public API |
| 103 | `1049521b-dfc2-48c3-995b-75f563f8e23b` | `hackathons` | `pending_verification` | `india` | `India` | `2026-12-31 18:29` | Devfolio Community | HACK WITH GDG S4 | Devfolio Open Hackathons — Public API |
| 104 | `10a827fd-0dbb-4220-8a0a-2670c85916a5` | `hackathons` | `pending_verification` | `india` | `India` | `2027-01-18 18:29` | Devfolio Community | HackTU 8.0 | Devfolio Open Hackathons — Public API |
| 105 | `1335144f-dede-4de1-a8ca-205050e32a98` | `hackathons` | `pending_verification` | `india` | `India` | `2027-02-10 18:29` | Devfolio Community | Diversion 2k27 | Devfolio Open Hackathons — Public API |
| 106 | `15fd9939-ddb6-4557-904e-5bde0e82dbcd` | `hackathons` | `pending_verification` | `global` | `Global` | `2026-12-14 06:30` | Devfolio Community | Hackerz-Ember | Devfolio Open Hackathons — Public API |
| 107 | `269bc519-cd99-4d7f-9882-04f4412304ff` | `hackathons` | `pending_verification` | `india` | `India` | `2026-12-30 18:29` | Devfolio Community | Hack Nexus 2027 | Devfolio Open Hackathons — Public API |
| 108 | `31ac19f5-8bd7-4ba6-8c49-f61c3ab46704` | `hackathons` | `pending_verification` | `india` | `India` | `2026-12-30 18:29` | Devfolio Community | Innerve 11.0 | Devfolio Open Hackathons — Public API |
| 109 | `3a48aabf-c368-406a-a281-eac47f709d63` | `hackathons` | `pending_verification` | `india` | `India` | `2027-01-10 18:29` | Devfolio Community | PeakHacks 2027 | Devfolio Open Hackathons — Public API |
| 110 | `4198cd30-56bc-4e07-9f27-9636cd0f639c` | `hackathons` | `pending_verification` | `india` | `India` | `2027-01-10 18:29` | Devfolio Community | haxfinity | Devfolio Open Hackathons — Public API |
| 111 | `56aee665-588d-4627-9a2c-8122d106fff7` | `hackathons` | `pending_verification` | `null` | `null` | `2026-12-30 18:30` | Devfolio Community | Winter of Code 6.0 | Devfolio Open Hackathons — Public API |
| 112 | `7226653a-8e84-4c6a-8628-4c65f8931b58` | `hackathons` | `pending_verification` | `india` | `India` | `2027-03-27 18:29` | Devfolio Community | Touch Some Grass | Devfolio Open Hackathons — Public API |
| 113 | `73c23706-bec9-410f-8400-837c78ecc428` | `hackathons` | `pending_verification` | `india` | `India` | `2027-01-19 18:30` | Devfolio Community | HACK2027 | Devfolio Open Hackathons — Public API |
| 114 | `779c4439-37d0-430c-ab2e-817009a830fd` | `hackathons` | `pending_verification` | `india` | `India` | `2026-12-31 18:29` | Devfolio Community | GOA BUILDATHON 27 | Devfolio Open Hackathons — Public API |
| 115 | `7a109cf4-9f3d-4fd3-8621-f4d94383d435` | `hackathons` | `pending_verification` | `null` | `null` | `2026-12-28 18:29` | Devfolio Community | Hacksprint 3.0 | Devfolio Open Hackathons — Public API |
| 116 | `8a15e54c-26a3-4105-98a0-499d636c21bb` | `hackathons` | `pending_verification` | `india` | `India` | `2026-12-13 18:29` | Devfolio Community | HackNorth: Polar Edition | Devfolio Open Hackathons — Public API |
| 117 | `8ca017ee-5e0b-4094-b312-8d4ec50bde91` | `hackathons` | `pending_verification` | `global` | `Global` | `2026-12-14 18:30` | Devfolio Community | Hackfinity27 | Devfolio Open Hackathons — Public API |
| 118 | `92b94855-6d57-4da7-bd46-75cfc0f53ea5` | `hackathons` | `pending_verification` | `india` | `India` | `2027-01-03 18:29` | Devfolio Community | HACK 6.0 | Devfolio Open Hackathons — Public API |
| 119 | `aa827d0c-952a-43ec-9854-d218f09dfdbc` | `hackathons` | `pending_verification` | `india` | `India` | `2027-01-15 18:29` | Devfolio Community | Minefesto 2K27 | Devfolio Open Hackathons — Public API |
| 120 | `b1ad3d24-8f19-4ea2-8ebd-ab5492e89fcc` | `hackathons` | `pending_verification` | `international` | `Thailand` | `2026-12-19 17:00` | Devfolio Community | ETHChiangmai & Longevity Hackathon 2026 | Devfolio Open Hackathons — Public API |
| 121 | `dc465d2b-31ee-4f69-89d6-e8a9fd70a392` | `hackathons` | `pending_verification` | `india` | `India` | `2027-01-24 18:30` | Devfolio Community | Texus 2027 | Devfolio Open Hackathons — Public API |
| 122 | `e183b2d2-9f85-4336-8206-32dd635eaf6f` | `hackathons` | `pending_verification` | `india` | `India` | `2026-12-31 18:29` | Devfolio Community | Techacks 5.0 | Devfolio Open Hackathons — Public API |
| 123 | `eed68943-e983-4b3e-ad08-ebbdeceb6f91` | `hackathons` | `pending_verification` | `india` | `India` | `2027-01-15 18:29` | Devfolio Community | doubleSlash 5.0 | Devfolio Open Hackathons — Public API |
| 124 | `15bf4df3-27c6-487b-bc7c-092333721d94` | `hackathons` | `pending_verification` | `global` | `Global` | `2026-12-27 18:30` | Baloon | Baloon National Hackathon 2.0 | Unstop Open Hackathons — Public API |
| 125 | `1ad8169f-ff0c-4c20-9109-4b8b83cee1cc` | `hackathons` | `pending_verification` | `global` | `Global` | `2026-12-24 14:36` | Birla Institute of Technology & Science, Pilani Campus | Digital Safety Hackathon 2026 (Sample Listing) | Unstop Open Hackathons — Public API |
| 126 | `1af603a2-f57a-4bd7-96fe-7d9c3d99e0f1` | `hackathons` | `pending_verification` | `global` | `Global` | `2026-12-23 18:30` | Bridgeye | Build With Nova 2.0 | Unstop Open Hackathons — Public API |
| 127 | `2d2e8c93-e3bc-4be1-a67c-72215d44a5ed` | `hackathons` | `pending_verification` | `null` | `null` | `2027-01-10 11:30` | Vijaybhoomi University | Neural Nexus AI/ML Hackathon \| Elevate 3.0 | Unstop Open Hackathons — Public API |
| 128 | `3c06cb25-8f96-4d6f-93d9-bf90acd2e262` | `hackathons` | `pending_verification` | `global` | `Global` | `2027-01-10 14:30` | Pepper Build | SPICE 01 | Unstop Open Hackathons — Public API |
| 129 | `4575c5f3-57a1-465a-a4e3-344285f94c18` | `hackathons` | `pending_verification` | `null` | `null` | `2027-01-13 18:30` | National Institute of Technology (NIT), Rourkela | HackNITR 8.0 | Unstop Open Hackathons — Public API |
| 130 | `55f71252-e748-4a2e-8749-d90949dd1b6e` | `hackathons` | `pending_verification` | `global` | `Global` | `2027-01-08 16:01` | Pragati university | EBHIGNA 2K27 Bug2Gold | Unstop Open Hackathons — Public API |
| 131 | `5aee46c6-a93a-479a-85b0-29e0fcb53c19` | `hackathons` | `pending_verification` | `global` | `Global` | `2027-02-20 18:29` | Indian Institute of Technology (IIT), Jodhpur | Cryptic Hunt | Unstop Open Hackathons — Public API |
| 132 | `a7a7b264-4159-455a-870e-a641c2d850b3` | `hackathons` | `pending_verification` | `null` | `null` | `2026-12-31 03:30` | Vishnu Institute of Technology (VIT), Kovvada, Andhra Pradesh | ABHINAVA - 2K26 | Unstop Open Hackathons — Public API |
| 133 | `ad056b39-359e-414d-8d3b-b33386235a9d` | `hackathons` | `pending_verification` | `null` | `null` | `2027-02-12 12:30` | S.P. Mandali's, Prin. L. N. Welingkar Institute of Management Development & Research, Mumbai (WeSchool) | We4Tech 6.5 | Unstop Open Hackathons — Public API |
| 134 | `b026b9c6-3498-4b3d-a317-438bcf3784ee` | `hackathons` | `pending_verification` | `global` | `Global` | `2027-01-30 18:29` | R.V. College of Engineering (RVCE), Bangalore | Sherlock'D : A Detective-Themed CTF Challenge | Unstop Open Hackathons — Public API |
| 135 | `b798d7f9-ec80-463b-9251-fcf603aa93a6` | `hackathons` | `pending_verification` | `global` | `Global` | `2026-12-26 15:00` | IBM User Group Jalandhar | DevSprint 2027 - National Online Hackathon | Unstop Open Hackathons — Public API |
| 136 | `bb7a558c-6afa-4a8b-8e10-c4022912a00c` | `hackathons` | `pending_verification` | `global` | `Global` | `2027-02-07 11:00` | International Institute of Information Technology (IIIT), Bhubaneswar | Code Kombat | Unstop Open Hackathons — Public API |
| 137 | `bf5ae60c-2fd1-43f6-9b34-74f2578eece7` | `hackathons` | `pending_verification` | `null` | `null` | `2027-01-01 18:30` | Kakaraparti Bhavanarayana (KBN) College, Kothapet, Vijayawada | CodeSpark India 2027 – National-Level Hackathon + 3 LAPTOPS & 3 Lakhs Cash Awards | Unstop Open Hackathons — Public API |
| 138 | `c44f1766-710f-4006-8f0f-76febbc35ef6` | `hackathons` | `pending_verification` | `global` | `Global` | `2026-12-29 18:29` | AI Charge labs | First Orbit — Build using Kepler | Unstop Open Hackathons — Public API |
| 139 | `cb1326f7-f604-420c-bd63-535bb69ee5f9` | `hackathons` | `pending_verification` | `global` | `Global` | `2027-02-25 18:29` | Indian Institute of Technology (IIT), Jodhpur | Big'O'Battle | Unstop Open Hackathons — Public API |
| 140 | `d4f7390a-c188-4e0a-9b0a-5bd0e751fa09` | `hackathons` | `pending_verification` | `global` | `Global` | `2027-01-06 18:30` | Ofpeople Foundation | 30-Day AI Agent Challenge – Build a Working AI Agent, Get It Verified \| OfEd Professionals | Unstop Open Hackathons — Public API |
| 141 | `d6b0afb0-9755-4ed5-946c-c6a230c9b3be` | `hackathons` | `pending_verification` | `global` | `Global` | `2027-01-02 18:30` | DevHarbour | ASIA Hackathon | Unstop Open Hackathons — Public API |
| 142 | `e5116074-f101-4504-b490-0e45033ef4ca` | `hackathons` | `pending_verification` | `global` | `Global` | `2027-02-28 05:30` | Hack On-Line | Hack On-Line | Unstop Open Hackathons — Public API |
| 143 | `e644be1a-505e-431e-936e-b664155b5de3` | `hackathons` | `pending_verification` | `null` | `null` | `2027-01-23 18:29` | Indian Institute of Technology (IIT), Guwahati | EnCode 2027: Code To Innovate | Unstop Open Hackathons — Public API |
| 144 | `e64db45e-21b9-4810-b2ba-525dabd1e7b3` | `hackathons` | `pending_verification` | `null` | `null` | `2027-02-27 06:29` | Indian Institute of Technology (IIT), Jodhpur | Ideathon | Unstop Open Hackathons — Public API |
| 145 | `e90a9c5c-6224-43e3-bc94-3f061c96ba62` | `hackathons` | `pending_verification` | `null` | `null` | `2027-01-13 12:00` | Keshav Mahavidyalaya (KMV), University of Delhi (DU), Delhi | Singularity | Unstop Open Hackathons — Public API |
| 146 | `f83abfdb-723b-46ad-9bf1-e426dd25af2f` | `hackathons` | `pending_verification` | `null` | `null` | `2027-02-25 18:29` | Indian Institute of Technology (IIT), Jodhpur | Hack'A'Day | Unstop Open Hackathons — Public API |
| 147 | `fb101998-0719-48ce-99f9-d1a65ed2bc94` | `hackathons` | `pending_verification` | `global` | `Global` | `2026-12-21 18:30` | Pragati Engineering College (PEC), Surampalem | BUG2GOLD | Unstop Open Hackathons — Public API |
| 148 | `5a6f3605-a4f7-4892-b4f4-35b01290477c` | `hackathons` | `pending_verification` | `null` | `null` | `2027-01-17 17:30` | HackerEarth | ContextCon: Remember Everything | HackerEarth Ongoing Challenges — Public API |
| 149 | `eaecda4d-34c4-4b14-b67f-a0fa3f23a27a` | `hackathons` | `pending_verification` | `null` | `null` | `2026-12-13 18:29` | HackerEarth | Hurix AI Builder Challenge 2026 | HackerEarth Ongoing Challenges — Public API |
| 150 | `5e7deba7-88af-4a2a-a20a-af1a5d4a6537` | `internships` | `pending_verification` | `international` | `United States` | `NULL` | MongoDB | 2027 - Software Engineering Intern, AMER | MongoDB Careers — Greenhouse Job Board API |
| 151 | `a3e54a71-6ab9-452d-96c8-e8a63286c9df` | `internships` | `pending_verification` | `international` | `United States` | `NULL` | MongoDB | 2027 - Finance Intern, San Francisco | MongoDB Careers — Greenhouse Job Board API |
| 152 | `cce42775-6ef0-4479-80e9-1cad31d3c947` | `internships` | `pending_verification` | `international` | `United States` | `NULL` | MongoDB | 2027 - AI and People Transformation Intern, NYC | MongoDB Careers — Greenhouse Job Board API |
| 153 | `ce4fefab-ab1b-44e7-a0da-d1a38caa02f3` | `internships` | `pending_verification` | `international` | `Ireland` | `NULL` | MongoDB | 2027 - Summer Software Engineer Intern, Dublin | MongoDB Careers — Greenhouse Job Board API |
| 154 | `f96feddd-95c5-4618-8773-dc6a2997056b` | `internships` | `pending_verification` | `international` | `United States` | `NULL` | MongoDB | 2027 - Tax Intern, New York City | MongoDB Careers — Greenhouse Job Board API |
