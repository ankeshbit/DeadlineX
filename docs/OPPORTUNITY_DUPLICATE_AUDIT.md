# DeadlineX — Opportunity Duplicate Audit Report

**Audit Date:** 2026-12-13  
**Total Records Analyzed:** **154**  

---

## 1. Confirmed Cross-Source True Duplicates (Recommend `mark_duplicate`)

| Duplicate Record | Duplicate Source | Canonical Record | Canonical Source | Evidence | Recommended Action |
| --- | --- | --- | --- | --- | --- |
| `8c137ef9-746b-4f0a-97dd-aa01abcbbb67` — Software Engineer (UI) - Winter Internship | Unstop Software Internships — Public API | `54f8bfe7-835d-4e0c-bbb9-52628cb6f667` — Software Engineer (UI) - Winter Intern | Rubrik Careers — Greenhouse Job Board API | Source allows 'related field' / equivalent degrees — avoid treating extracted branches as exhaustive; True cross-source duplicate of 'Software Engineer (UI) - Winter Intern' (54f8bfe7-835d-4e0c-bbb9-52628cb6f667) | **`mark_duplicate`** (link to `54f8bfe7-835d-4e0c-bbb9-52628cb6f667`, preserve provenance) |
| `5a6f3605-a4f7-4892-b4f4-35b01290477c` — ContextCon: Remember Everything | HackerEarth Ongoing Challenges — Public API | `9eb016d3-e3db-42fa-9b1b-032ac4a9fcfc` — ContextCon: Remember Everything | GTM Hackathons — Open Contests API | True cross-source duplicate of 'ContextCon: Remember Everything' (9eb016d3-e3db-42fa-9b1b-032ac4a9fcfc) | **`mark_duplicate`** (link to `9eb016d3-e3db-42fa-9b1b-032ac4a9fcfc`, preserve provenance) |

---

## 2. Same-Organization / Same-City Candidates Needing Manual Requisition Check (`needs_review`)

| Opportunity ID | Title | Organization | Location | Evidence | Recommended Action |
| --- | --- | --- | --- | --- | --- |
| `0571e051-516e-49b3-bb7a-edd65272e3b5` | Talent Acquisition Intern | Paytm | Gurugram, Haryana | Valid non-technical role (HR/Finance/Tax/Content); verify non-technical tagging; Similar posting in same city with 'Intern - Talent Acquisition' (59cec96e-36d8-4ecc-9397-1c173cb032be); verify distinct requisition ID | **`needs_review`** (verify Lever req IDs on official board before merging or keeping separate) |
| `59cec96e-36d8-4ecc-9397-1c173cb032be` | Intern - Talent Acquisition | Paytm | Gurugram, Haryana | Valid non-technical role (HR/Finance/Tax/Content); verify non-technical tagging; Source allows 'related field' / equivalent degrees — avoid treating extracted branches as exhaustive; Similar posting in same city with 'Talent Acquisition Intern' (0571e051-516e-49b3-bb7a-edd65272e3b5); verify distinct requisition ID | **`needs_review`** (verify Lever req IDs on official board before merging or keeping separate) |
| `18c85e68-361c-419d-b81e-489951dcbede` | Talent Acquisition Intern | Paytm | Noida, Uttar Pradesh | Valid non-technical role (HR/Finance/Tax/Content); verify non-technical tagging; Similar posting in same city with 'Talent Acquisition Intern - Noida' (56116600-fdb8-4903-b68a-42244e8d110f); verify distinct requisition ID | **`needs_review`** (verify Lever req IDs on official board before merging or keeping separate) |
| `56116600-fdb8-4903-b68a-42244e8d110f` | Talent Acquisition Intern - Noida | Paytm | Noida, Uttar Pradesh | Valid non-technical role (HR/Finance/Tax/Content); verify non-technical tagging; Similar posting in same city with 'Talent Acquisition Intern' (18c85e68-361c-419d-b81e-489951dcbede); verify distinct requisition ID | **`needs_review`** (verify Lever req IDs on official board before merging or keeping separate) |

---

## 3. False-Positive Fuzzy Candidates Verified as Distinct Opportunities (`keep_separate`)

1. **Scale AI Software Engineering Intern (Summer 2027):** `2e6c64bf` (`San Francisco, CA`) vs `a33d7a6b` (`Doha, Qatar`) — distinct country offices -> **`keep_separate`**.
2. **Rubrik Sales Engineering Intern, Summer 2027:** `9aa5d8ea` (`London, England, UK`) vs `b755593f` (`Austin, TX`) — distinct country offices -> **`keep_separate`**.
3. **Paytm Talent Acquisition Intern across Cities:** `0608ead6` (`Bengaluru`) vs `Gurugram` (`0571e051`/`59cec96e`/`696b9926`) vs `Noida` (`18c85e68`/`44236f88`/`56116600`) — distinct city/hybrid requisitions -> **`keep_separate`** across cities.
4. **Foundation For Excellence (FFE) Scholarships (`13` programs):** Distinct corporate CSR partner tracks (GlobalLogic, KLA, Indus, SG GSC, Synopsys, Tesco, SUN Mehta, Info Edge, ACTAA, WSP, GSK, Shraman, Collins Aerospace) -> **`keep_separate`**.
5. **Devfolio Campus Hackathons (`haxfinity` vs `Hackfinity27`, `HackTU 8.0` vs `HackNITR 8.0`):** Distinct college events and cities -> **`keep_separate`**.
