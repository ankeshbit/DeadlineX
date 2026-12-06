import { LegalDocumentLayout } from "@/components/legal/LegalDocumentLayout";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { getFrontendEnv } from "@/lib/env";
import { formatMinimumAgeNotice, LEGAL_PLACEHOLDERS } from "@/lib/legal";

export function PrivacyPolicyPage() {
  const { minimumAge } = getFrontendEnv();

  return (
    <LegalDocumentLayout
      title="Privacy Policy"
      subtitle="How DeadlineX collects, uses, stores, exports, and deletes information based on the current platform implementation."
    >
      <Card>
        <CardHeader>
          <CardTitle className="text-lg">1. Operator &amp; Draft Notice</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-muted-foreground">
          <p>
            DeadlineX is operated by{" "}
            <span className="font-medium text-foreground">{LEGAL_PLACEHOLDERS.operatorName}</span>{" "}
            (<span className="font-medium text-foreground">{LEGAL_PLACEHOLDERS.registeredAddress}</span>
            ).
          </p>
          <p>
            This Privacy Policy is a software-aligned draft prepared for pre-launch review. It does
            not constitute legal advice or a legal compliance certification under India&apos;s
            Digital Personal Data Protection Act, 2023 (DPDP Act) or any other law. Unresolved
            contact, retention, and age-policy items require owner and legal sign-off before public
            launch.
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">2. Information We Collect</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-muted-foreground">
          <ul className="list-disc space-y-2 pl-5">
            <li>
              <strong className="text-foreground">Account &amp; Authentication Information:</strong>{" "}
              Firebase UID, email address, email verification status, role (student or admin),
              account status, login timestamp, and—only when a minimum age threshold is confirmed
              and enabled (<code className="text-xs">MINIMUM_AGE</code>)—the confirmation timestamp
              and confirmed threshold. DeadlineX does not store plaintext passwords or collect dates
              of birth.
            </li>
            <li>
              <strong className="text-foreground">Required Onboarding Profile Fields:</strong> Full
              name, college name, degree, academic branch/specialization, current academic year, and
              expected graduation year.
            </li>
            <li>
              <strong className="text-foreground">Optional Profile &amp; Preference Fields:</strong>{" "}
              Skills, interests, preferred opportunity categories, preferred locations, work-mode
              preference, and timezone/reminder preferences (including offsets and weekly email digest
              day preferences). These fields are optional and can be omitted or modified at any
              time.
            </li>
            <li>
              <strong className="text-foreground">Saved Opportunities &amp; Application Tracker:</strong>{" "}
              Bookmarked opportunities, tracked application statuses, optional personal notes,
              optional personal application links, applied timestamps, and chronological status
              transition history.
            </li>
            <li>
              <strong className="text-foreground">Reminders &amp; Notifications:</strong> Scheduled,
              fired, cancelled, or skipped reminder records along with in-app notification records
              and email delivery attempt metadata (status, timestamps, retry counts, and provider
              delivery identifiers or error summaries).
            </li>
            <li>
              <strong className="text-foreground">User-Submitted Reports:</strong> Reason codes,
              optional explanation text, optional supporting evidence URLs, and moderation resolution
              state for inaccurate or suspicious opportunity reports you submit.
            </li>
            <li>
              <strong className="text-foreground">Technical &amp; Operational Logs:</strong>{" "}
              Structured server logs containing request IDs (<code className="text-xs">X-Request-ID</code>),
              HTTP method, request path, response status, latency, and diagnostic errors for
              reliability and troubleshooting. Request bodies and authentication tokens are excluded
              from structured request logs.
            </li>
            <li>
              <strong className="text-foreground">Security &amp; Audit Records:</strong>{" "}
              Append-only <code className="text-xs">audit_logs</code> recording sensitive account and
              administrative actions (such as role changes, moderation actions, data exports, and
              account deletion events), including IP address and truncated user agent captured on
              audited mutations. Admin audit viewers display masked actor emails and redact secrets
              and raw IP/user-agent strings on read.
            </li>
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">3. How We Use Information</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-muted-foreground">
          <ul className="list-disc space-y-1.5 pl-5">
            <li>Create, authenticate, and maintain your student account and session security.</li>
            <li>
              Compute deterministic rule-based eligibility checks, match scores, and category/mode
              recommendations against verified opportunity criteria.
            </li>
            <li>
              Power personal bookmarks, application tracking histories, calendar views, and
              timezone-aware deadline reminders across in-app and email channels.
            </li>
            <li>Investigate user-submitted reports, remove fraudulent listings, and prevent abuse.</li>
            <li>
              Enforce rate limits, diagnose system errors, monitor service health, and generate
              aggregated platform analytics for administrators.
            </li>
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">4. Third-Party Services &amp; Data Sharing</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-muted-foreground">
          <p>
            DeadlineX does not sell personal data or integrate third-party advertising trackers. The
            following service providers process data as required to operate the platform depending on
            environment configuration:
          </p>
          <ul className="list-disc space-y-1.5 pl-5">
            <li>
              <strong className="text-foreground">Firebase Authentication:</strong> Manages identity
              credentials, OAuth/Google sign-in, email verification links, password resets, and
              token revocation.
            </li>
            <li>
              <strong className="text-foreground">Neon PostgreSQL:</strong> Stores authoritative
              application data (profiles, bookmarks, applications, reminders, notifications,
              reports, and audit logs) and maintains infrastructure backups according to the
              configured database plan.
            </li>
            <li>
              <strong className="text-foreground">Redis:</strong> Stores ephemeral background job
              queues (Celery), rate-limit counters, and temporary token-revocation cache state.
            </li>
            <li>
              <strong className="text-foreground">Email Delivery Provider (Resend or SMTP):</strong>{" "}
              Processes recipient email addresses and reminder notification subjects/bodies to
              deliver requested deadline emails (Mailpit is used solely in local development).
            </li>
            <li>
              <strong className="text-foreground">Hosting &amp; Infrastructure Providers:</strong>{" "}
              <span className="font-medium text-foreground">
                {LEGAL_PLACEHOLDERS.hostingProviders}
              </span>
              .
            </li>
          </ul>
          <p>
            Opportunity listings contain external links to third-party organizer websites. Leaving
            DeadlineX to visit an external site subjects your visit to that organizer&apos;s own
            privacy practices.
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">5. Cookies &amp; Browser Local Storage</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-muted-foreground">
          <p>
            DeadlineX uses minimal client-side browser storage strictly required for user experience
            and authentication:
          </p>
          <ul className="list-disc space-y-1.5 pl-5">
            <li>
              <strong className="text-foreground">Theme Preference:</strong>{" "}
              <code className="text-xs">localStorage</code> key{" "}
              <code className="text-xs">deadlinex-theme</code> stores your light, dark, or system
              theme choice.
            </li>
            <li>
              <strong className="text-foreground">Authentication Session Storage:</strong> The
              Firebase Authentication Web SDK persists your active sign-in session in browser
              storage (<code className="text-xs">IndexedDB</code> /{" "}
              <code className="text-xs">localStorage</code>) so you stay logged in across page
              reloads.
            </li>
          </ul>
          <p>No third-party marketing or behavioral tracking cookies are implemented.</p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">6. Data Export, Retention &amp; Deletion</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-muted-foreground">
          <ul className="list-disc space-y-2 pl-5">
            <li>
              <strong className="text-foreground">Self-Service Data Export:</strong> You can
              download a portable JSON archive (<code className="text-xs">GET /v1/me/export</code>,
              available in Settings) containing your user summary, profile, preferences, skills,
              saved opportunities, applications, history, reminders, in-app notifications, and
              reports—excluding internal tokens, moderation notes, and other users&apos; records.
            </li>
            <li>
              <strong className="text-foreground">Account Deletion:</strong> Calling{" "}
              <code className="text-xs">DELETE /v1/me</code> revokes active sessions, deletes your
              Firebase Auth account, and immediately hard-deletes your core PostgreSQL account and
              cascade-owned profile, bookmark, application, match, reminder, and notification rows.
            </li>
            <li>
              <strong className="text-foreground">Exceptions &amp; Technical Limitations:</strong>{" "}
              Audit logs retain a non-personal accountability trail (<code className="text-xs">actor_user_id</code>{" "}
              set to <code className="text-xs">NULL</code> alongside an{" "}
              <code className="text-xs">account_deleted</code> event). Opportunity reports lose your{" "}
              <code className="text-xs">reporter_id</code> reference (<code className="text-xs">NULL</code>)
              while non-personal moderation context remains. Deleted records cannot be
              instantaneously purged from prior infrastructure snapshots (such as Neon point-in-time
              recovery windows), server log rotation files, or already-dispatched emails stored by
              third-party email providers; exact backup and log retention periods are{" "}
              <span className="font-medium text-foreground">
                [RETENTION_WINDOWS — Pending Owner Configuration]
              </span>
              .
            </li>
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">7. Age Policy &amp; Children&apos;s Data</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-muted-foreground">
          <p>
            <strong className="text-foreground">Minimum Age Configuration:</strong>{" "}
            {formatMinimumAgeNotice(minimumAge)}.
          </p>
          <p>
            DeadlineX does not intend to knowingly collect personal data from children below the
            confirmed legal threshold. Where enabled, age confirmation relies solely on user
            self-declaration during registration and does not perform identity or document
            verification.
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">8. Security Practices &amp; Limitations</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-muted-foreground">
          <p>
            The platform implements server-side Firebase JWT verification, token revocation checks
            on sensitive routes, SSRF-pinned outbound source fetching, HTTP security headers, rate
            limiting, and audit redaction. However, no software system or internet transmission can
            be guaranteed 100% secure, and regional data-residency guarantees depend on finalized
            cloud/database deployment selections.
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">
            9. User Rights, Contact &amp; Grievance Redressal
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-muted-foreground">
          <p>
            You may inspect and edit your profile and preferences in your workspace, export your
            data via Settings, or request deletion directly through your account controls. For
            privacy inquiries, corrections, or grievances prior to or after launch, contact:
          </p>
          <ul className="list-disc space-y-1 pl-5">
            <li>
              <strong className="text-foreground">Support Contact:</strong>{" "}
              {LEGAL_PLACEHOLDERS.supportEmail}
            </li>
            <li>
              <strong className="text-foreground">Grievance Contact:</strong>{" "}
              {LEGAL_PLACEHOLDERS.grievanceContact}
            </li>
            <li>
              <strong className="text-foreground">Policy Updates:</strong> Material updates will be
              posted on this page with an updated effective date and version identifier.
            </li>
          </ul>
        </CardContent>
      </Card>
    </LegalDocumentLayout>
  );
}
