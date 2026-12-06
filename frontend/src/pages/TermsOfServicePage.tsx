import { LegalDocumentLayout } from "@/components/legal/LegalDocumentLayout";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { getFrontendEnv } from "@/lib/env";
import { formatMinimumAgeNotice, LEGAL_PLACEHOLDERS } from "@/lib/legal";

export function TermsOfServicePage() {
  const { minimumAge } = getFrontendEnv();

  return (
    <LegalDocumentLayout
      title="Terms of Service"
      subtitle="Rules, disclaimers, and responsibilities governing use of DeadlineX."
    >
      <Card>
        <CardHeader>
          <CardTitle className="text-lg">1. Draft Status, Acceptance &amp; Eligibility</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-muted-foreground">
          <p>
            These Terms of Service govern access to DeadlineX, provided by{" "}
            <span className="font-medium text-foreground">{LEGAL_PLACEHOLDERS.operatorName}</span>.
            By creating an account or accessing the platform, you agree to these Terms and our{" "}
            <span className="font-medium text-foreground">Privacy Policy</span>.
          </p>
          <p>
            <strong className="text-foreground">Age Eligibility Requirement:</strong>{" "}
            {formatMinimumAgeNotice(minimumAge)}. If a minimum-age confirmation is active, clicking
            the confirmation checkbox represents your self-declaration only; DeadlineX does not
            conduct formal identity or age verification.
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">2. Account Responsibilities &amp; Security</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-muted-foreground">
          <ul className="list-disc space-y-1.5 pl-5">
            <li>
              Provide accurate academic profile information if you rely on eligibility checks or
              personalized matching.
            </li>
            <li>
              Maintain the confidentiality of your login credentials and connected Google/Firebase
              account. You are responsible for activity carried out under your account.
            </li>
            <li>
              Certain trust actions, including email deadline alerts and inaccuracy reporting,
              require a verified email address.
            </li>
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">3. Acceptable Use &amp; Prohibited Activities</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-muted-foreground">
          <p>You agree not to:</p>
          <ul className="list-disc space-y-1.5 pl-5">
            <li>
              Scrape, overwhelm, or bypass rate limits, authentication checks, or access controls on
              DeadlineX APIs or background services.
            </li>
            <li>
              Submit knowingly false, abusive, or bad-faith reports intended to suppress legitimate
              opportunity listings.
            </li>
            <li>
              Use the platform to distribute spam, phishing, malware, misleading fee demands, or
              unauthorized automated traffic.
            </li>
            <li>Impersonate another person, college, company, or DeadlineX administrator.</li>
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">
            4. Opportunity Accuracy, Official Verification &amp; Outcomes
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-muted-foreground">
          <p>
            DeadlineX aggregates and curates opportunity information (internships, hackathons,
            scholarships, and related programs) from configured public feeds, APIs, and
            administrator entries. While verification workflows and automated checks reduce stale or
            suspicious listings, information can change rapidly on third-party sites without notice.
          </p>
          <ul className="list-disc space-y-1.5 pl-5">
            <li>
              <strong className="text-foreground">Verify on Official Pages:</strong> You are solely
              responsible for verifying eligibility rules, deadlines, timezones, and submission
              requirements directly on the official organizer&apos;s website before applying.
            </li>
            <li>
              <strong className="text-foreground">Fee &amp; Scam Caution:</strong> Never pay
              unverified registration fees. Use the report tool if a listing appears fraudulent or
              inaccurate.
            </li>
            <li>
              <strong className="text-foreground">No Guarantee of Outcomes:</strong> DeadlineX is an
              organizational discovery and tracking tool. We do not endorse third-party organizers
              and do not guarantee interviews, selection, employment, internships, scholarships,
              prizes, or admission outcomes.
            </li>
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">
            5. User Reports, Moderation &amp; Account Termination
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-muted-foreground">
          <ul className="list-disc space-y-1.5 pl-5">
            <li>
              When you submit a report or supporting evidence URL, you represent that the
              information is truthful to the best of your knowledge and free of malicious links.
            </li>
            <li>
              Administrators may review, edit, temporarily warn, reject, hide, or archive
              opportunity listings at their discretion—including immediately hiding listings
              reported as scams pending review.
            </li>
            <li>
              We may suspend or terminate access to accounts that violate these Terms, abuse
              reporting/rate-limited workflows, or compromise platform security. You may permanently
              delete your own account at any time via <code className="text-xs">DELETE /v1/me</code>{" "}
              controls.
            </li>
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">
            6. Intellectual Property &amp; Third-Party Websites
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-muted-foreground">
          <p>
            The DeadlineX codebase, UI design, matching engine, and original documentation remain
            the property of {LEGAL_PLACEHOLDERS.operatorName} (or its respective licensors). You are
            granted a limited, non-exclusive, revocable right to use the platform for personal,
            non-commercial student discovery and application tracking.
          </p>
          <p>
            Third-party organization names, program titles, and external application URLs belong to
            their respective owners. DeadlineX is not responsible for the content, availability, or
            practices of external websites.
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">
            7. Service Availability, Disclaimers &amp; Liability
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-muted-foreground">
          <p>
            DeadlineX is provided on an <strong>&ldquo;AS IS&rdquo;</strong> and{" "}
            <strong>&ldquo;AS AVAILABLE&rdquo;</strong> basis without warranties of any kind,
            express or implied, including uninterrupted availability, reminder delivery timing, or
            fitness for a particular purpose. Scheduled reminders depend on email providers,
            background workers, and accurate listing deadlines and must not be your sole safeguard
            for critical submissions.
          </p>
          <p>
            To the maximum extent permitted by applicable law,{" "}
            <span className="font-medium text-foreground">{LEGAL_PLACEHOLDERS.operatorName}</span>{" "}
            shall not be liable for indirect, incidental, consequential, or lost-opportunity damages
            (including missed deadlines or inaccurate third-party listings) arising out of use or
            inability to use the service.
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">8. Changes, Governing Law &amp; Contact</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-muted-foreground">
          <p>
            We may modify features, suspend parts of the service, or update these Terms from time to
            time. Continued use after updated Terms take effect constitutes acceptance of the revised
            Terms.
          </p>
          <ul className="list-disc space-y-1 pl-5">
            <li>
              <strong className="text-foreground">Governing Law &amp; Venue:</strong>{" "}
              {LEGAL_PLACEHOLDERS.governingJurisdiction}
            </li>
            <li>
              <strong className="text-foreground">Support &amp; Disputes Contact:</strong>{" "}
              {LEGAL_PLACEHOLDERS.supportEmail}
            </li>
          </ul>
        </CardContent>
      </Card>
    </LegalDocumentLayout>
  );
}
