# DeadlineX — Legal, Privacy & Terms Review Checklist (`P4-04`)

**Status:** Draft Implemented in Software; **Owner & Qualified Legal Review Required Before Public Launch**  
**Scope:** Covers `/privacy`, `/terms`, `MINIMUM_AGE` / `VITE_MINIMUM_AGE` configuration, user data export (`GET /v1/me/export`), hard account deletion (`DELETE /v1/me`), and third-party processor disclosures.

> [!IMPORTANT]
> Publishing `/privacy` and `/terms` routes in the application **does not** constitute legal advice or legal compliance certification under India's Digital Personal Data Protection Act, 2023 (DPDP Act) or any other jurisdiction. Every item marked **Pending Owner / Legal Approval** below must be reviewed and confirmed before opening DeadlineX to public external users.

---

## 1. Implementation vs. Pending Legal Approval Matrix

| Area | Software Implementation Status (`P4-04`) | Pending Owner & Legal Approval |
| :--- | :--- | :--- |
| **Privacy Policy Route (`/privacy`)** | **Implemented & Tested:** Draft reflects actual DB tables, logs, Redis, Neon, Firebase, Resend/SMTP, `deadlinex-theme` storage, export, and deletion limits. | Approve legal wording, jurisdiction-specific disclosures, and replace all placeholder values in `frontend/src/lib/legal.ts`. |
| **Terms of Service Route (`/terms`)** | **Implemented & Tested:** Covers acceptable use, third-party listing disclaimers, no guarantee of outcomes, moderation, and termination. | Legal counsel review of limitation of liability, disclaimers, dispute resolution, and governing law. |
| **Navigation & Auth Links** | **Implemented & Tested:** Linked in `LegalFooter` (landing, auth pages, app shell), `SignUpPage`, `LoginPage`, `OnboardingPage`, and `SettingsPage`. | None (review final copy alongside approved policy text). |
| **Minimum Age (`MINIMUM_AGE` / `VITE_MINIMUM_AGE`)** | **Implemented & Intentionally Disabled by Default:** `Settings.minimum_age` and `parseMinimumAge()` resolve unset/invalid values to `None`/`null` without choosing an arbitrary age. When enabled, both email/password and Google registration enforce explicit self-declaration and `users` stores `age_confirmed_at` + `age_confirmed_minimum` (never DOB). | **CRITICAL LAUNCH BLOCKER:** Owner & legal counsel must resolve `DEC-009` #5 (`17+` vs `18+` under DPDP Act 2023 minor-consent rules) and explicitly set `MINIMUM_AGE` + `VITE_MINIMUM_AGE` before public launch. |
| **Data Export & Account Deletion** | **Implemented & Tested:** `GET /v1/me/export` (`schema_version = 1.0.0`) and `DELETE /v1/me` (cascading deletion + Firebase deletion + `NULL` `actor_user_id` audit accountability trail). | Legal sign-off on `audit_logs` retention (`actor_user_id = NULL`) and anonymized report preservation (`reporter_id = NULL`). |

---

## 2. Business & Legal Placeholders Requiring Replacement

Defined in `frontend/src/lib/legal.ts` (`LEGAL_PLACEHOLDERS`) and `frontend/src/pages/PrivacyPolicyPage.tsx`:

1. **`operatorName`:** `[LEGAL_ENTITY_OR_OPERATOR_NAME — Pending Owner Confirmation]` — Specify sole proprietor, student organization, LLP, or private limited company operating DeadlineX.
2. **`registeredAddress`:** `[CONTACT_OR_REGISTERED_ADDRESS — Pending Owner Confirmation]` — Specify official correspondence/registered address.
3. **`supportEmail`:** `[SUPPORT_EMAIL — Pending Owner Confirmation]` — Dedicated monitored support/privacy request inbox (e.g., on the verified sending domain).
4. **`grievanceContact`:** `[GRIEVANCE_OFFICER_NAME_AND_EMAIL — Pending Owner Confirmation]` — Named grievance/DPO contact required before public scaling.
5. **`hostingProviders`:** `[BACKEND_AND_FRONTEND_HOSTING_PROVIDERS — Pending Deployment Configuration]` — Update with exact finalized production hosts (e.g., Cloudflare Pages, Render/Fly/VPS).
6. **`governingJurisdiction`:** `[GOVERNING_LAW_AND_JURISDICTION — Pending Legal Review]` — Confirm applicable Indian state courts / arbitration venue with counsel.
7. **`effectiveDate` & `policyVersion`:** Currently `"Draft — Pending Owner & Legal Approval Before Public Launch"` (`"0.1.0-draft"`). Update to concrete effective date upon approval.
8. **`[RETENTION_WINDOWS — Pending Owner Configuration]`:** Confirm exact Neon PITR backup retention days (depends on Neon plan), server log retention period, and third-party email provider (Resend/SMTP) log retention period.

---

## 3. Third-Party Provider & Transfer Review Checklist

Verify data processing terms, regions, and DPAs/policies with qualified counsel for every enabled provider:

- [ ] **Firebase Authentication (Google Identity Platform):** Confirm project region, privacy notice compatibility, and OAuth/Google sign-in consent disclosures.
- [ ] **Neon PostgreSQL:** Confirm primary database region, automated backup/PITR retention window, and backup purge behavior after user deletion (`DELETE /v1/me`).
- [ ] **Redis Host:** Confirm managed vs self-hosted Redis TLS, persistence/eviction configuration, and lack of long-term PII storage (`rate_limit` / Celery queues / revocation keys).
- [ ] **Email Provider (`Resend` or `SMTP`):** Confirm configured sending domain, SPF/DKIM/DMARC records, and provider log retention window for delivered reminder emails.
- [ ] **Frontend & Backend Hosts:** Confirm finalized hosting vendor names and add them to `LEGAL_PLACEHOLDERS.hostingProviders`.

---

## 4. Minimum-Age & DPDP Act 2023 Decisions Required Before Public Launch

1. **Resolve `17+` vs `18+` threshold (`DEC-009` #5 & `DEC-019`):**
   - PRD §17.4 references a draft `17+` audience, whereas India's DPDP Act 2023 defines a "child" as under 18 (requiring verifiable parental consent unless exemptions apply).
   - **Action Required:** Confirm `18` (strict adult threshold) or `17` with documented legal basis/verifiable parental consent design before public launch, then set both `MINIMUM_AGE` (backend) and `VITE_MINIMUM_AGE` (frontend) to the approved integer.
2. **Self-Declaration Scope:**
   - The implemented registration gate is a **self-declaration checkbox** recording `age_confirmed_at` and `age_confirmed_minimum` without collecting Date of Birth or government ID. Confirm with counsel whether self-declaration suffices for your target beta vs public launch stage.
3. **Final Sign-Off:**
   - [ ] Owner confirms business entity, address, support email, and grievance officer details.
   - [ ] Owner confirms exact hosting providers, email provider, and backup/log retention windows.
   - [ ] Legal counsel reviews & approves Privacy Policy (`/privacy`) and Terms of Service (`/terms`).
   - [ ] Owner configures `MINIMUM_AGE` and `VITE_MINIMUM_AGE` in staging/production environments and verifies E2E signup gate.
