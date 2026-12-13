# DeadlineX — Administrator Pre-Publication Checklist (Phase 6)

Use this checklist on `/admin/audit` before clicking **Confirm Approve** on any listing. Never publish an item in bulk or on audit score alone.

---

## 1. Safety Blockers (Must All Clear)
- [ ] **No serious risk / hold flags:** `risk_level` is not `high` or `critical`, and `audit_status` is not `hold` or `reject_recommended` (no sample placeholders, unpaid performance-gated schemes, or disguised course ads).
- [ ] **Not a duplicate:** Confirm `duplicate_status` is `unique` or `distinct_similar` (different office/batch). If `true_duplicate`, use **Mark Duplicate** against the canonical ID instead of publishing.
- [ ] **Still open upstream:** Confirm `opportunity_status` is not `registration_closed` / `event_completed` and source copy does not reference closed 2022–2024 cycles (e.g., older FFE pages). Use **Mark Expired** if closed.
- [ ] **Working destination link:**
  - If `link_status` is `verified_official`, `redirected_valid`, or `verified_platform`, verify the destination title matches the role.
  - If redirected to a generic `/careers/` root (e.g., Figma PhD Graphics), treat as potentially withdrawn — keep pending unless you verify an active direct application link.
  - If `link_status` is `requires_manual_review` (`robots.txt` on `www.rubrik.com` or Devpost Terms), open **Application URL** manually in a browser tab before approving.

## 2. Classification & Student Relevance
- [ ] **Category accuracy:** Internships are real internships (not full-time SDR roles); scholarships are real financial aid/fellowships (not commercial discounts or post-doc-only fellowships unless clearly labeled).
- [ ] **Technical vs non-technical:** Non-engineering roles (HR/Talent Acquisition, Content, Tax, Marketing/Social Media, Campus Outreach) are excluded or explicitly labeled without misleading CS/Engineering branch tags.

## 3. Schedule, Deadline & Compensation Integrity
- [ ] **Deadline distinction preserved:** Verify `deadline_at` represents the **application or registration closing deadline** (or Round 1 cutoff), not an event end date or generic start date.
- [ ] **Missing deadlines left missing:** Do **not** invent a deadline. If not published upstream, verify `deadline_at` is empty (`Not announced` or `Rolling`).
- [ ] **Compensation vs fees:** Confirm `compensation_text` contains actual stipend/prize/award values — never an entry/registration fee (`₹400`, `₹600`). Flag fee-charging events honestly in the listing/notes.

## 4. Eligibility & Geographic Honesty
- [ ] **Structured eligibility matches source text:** Remove false branch locks caused by hackathon theme tags (e.g., AI tracks restricting arts/commerce or general college hackathons) or prose keywords (`"enterprise AI"`, `"IT Recruitment"`).
- [ ] **Unavailable eligibility stays unknown:** If the official site omits degree/branch/year requirements, leave structured `eligibility` empty (`{}`) and `eligibility_text` empty so matching honestly displays **Eligibility unknown**.
- [ ] **Geographic scope & location verified:** Confirm `india`, `global` (online/remote worldwide), or `international` (e.g., Palo Alto, Warsaw, AMER/Dublin) accurately reflects where the student can participate.

## 5. Individual Decision & Audit Trail
- [ ] Review every entry under **Suggested Corrections**: explicitly **Accept**, **Edit**, **Reject** (with note), or leave unchanged (`Save Selected Decisions (Keep Pending)` before deciding whether to publish).
- [ ] Inspect **Original Extracted Snapshot**, **Normalized Database Record**, **Audit Warnings**, and **Verification History**.
- [ ] Click **Approve**, review every warning inside **Pre-Publication Confirmation**, optionally add an inspection note, and confirm publication.
