import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { createApiClient } from "@/lib/apiClient";
import type { AuthClient, AuthSessionUser } from "@/lib/firebase";
import { AdminAuditPage } from "@/pages/AdminAuditPage";
import { AuthProvider } from "@/providers/AuthProvider";
import { ThemeProvider } from "@/providers/ThemeProvider";
import { ToastProvider } from "@/providers/ToastProvider";
import type { AuditOpportunityRowOut, MeOut } from "@/types/api";

function jsonResp(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeStubAdminAuth(): AuthClient {
  const user: AuthSessionUser = {
    uid: "fb-admin",
    email: "admin@college.edu.in",
    displayName: "Admin User",
    emailVerified: true,
  };
  return {
    onAuthStateChanged(cb) {
      cb(user);
      return () => undefined;
    },
    getIdToken: async () => "tok-admin",
    signUpWithEmail: vi.fn(),
    signInWithEmail: vi.fn(),
    signInWithGoogle: vi.fn(),
    sendPasswordReset: vi.fn(),
    verifyPasswordResetCode: vi.fn(),
    confirmPasswordReset: vi.fn(),
    resendVerificationEmail: vi.fn(),
    reloadCurrentUser: vi.fn(),
    signOut: vi.fn(),
  };
}

const ADMIN_ME: MeOut = {
  id: "00000000-0000-0000-0000-000000000001",
  email: "admin@college.edu.in",
  email_verified: true,
  role: "admin",
  status: "active",
  onboarding_completed: true,
  profile: {
    full_name: "Admin User",
    college: "IIT Madras",
    degree: "btech",
    branch: "cse",
    graduation_year: 2027,
    current_year: 3,
    timezone: "Asia/Kolkata",
    onboarding_step: 4,
    onboarding_completed_at: "2026-12-05T10:00:00Z",
  },
};

const CAT_INTERNSHIPS = {
  id: "11111111-1111-1111-1111-111111111111",
  slug: "internships",
  name: "Internships",
  attribute_schema: null,
  sort_order: 1,
};

const AUDIT_ROW: AuditOpportunityRowOut = {
  id: "aaaa1111-1111-1111-1111-111111111111",
  opportunity_id: "bbbb2222-2222-2222-2222-222222222222",
  audit_version: "1.0.0",
  audit_status: "needs_corrections",
  source_trust: "high",
  source_classification: "official_ats",
  source_trust_reason: "Official Greenhouse board",
  opportunity_status: "deadline_not_announced",
  link_status: "verified_official",
  link_http_status: 200,
  link_redirect_url: null,
  link_checked_at: "2026-12-13T08:00:00Z",
  link_evidence: "HTTP 200 official host",
  category_assessment: "accurate",
  audience_relevance: "undergraduate",
  geographic_accuracy: "needs_correction",
  eligibility_quality: "verified",
  deadline_quality: "not_announced",
  duplicate_status: "unique",
  duplicate_group_key: null,
  duplicate_recommendation: null,
  risk_level: "low",
  risk_indicators: [],
  quality_score: 86,
  score_band: "admin_review_recommended",
  score_breakdown: {
    source_trustworthiness: 20,
    opportunity_authenticity: 15,
    application_link_validity: 15,
    eligibility_accuracy: 15,
    deadline_accuracy: 5,
    category_and_relevance: 10,
    geographic_accuracy: 1,
    duplicate_confidence: 5,
  },
  recommended_action: "edit_and_approve",
  evidence: { source_name: "Rubrik Greenhouse" },
  warnings: ["Normalize Bangalore -> Bengaluru"],
  correction_proposals: [
    {
      field: "location",
      existing_value: "Bangalore",
      proposed_value: "Bengaluru",
      reason: "Canonical Indian city spelling",
      evidence_url: "https://www.rubrik.com/company/careers/departments/job.8413157",
      evidence_timestamp: "2026-12-13T08:00:00Z",
      confidence: "high",
      manual_approval_required: true,
    },
  ],
  audited_at: "2026-12-13T08:00:00Z",
  source_name: "Rubrik Careers — Greenhouse Job Board API",
  submission_id: "cccc3333-3333-3333-3333-333333333333",
  duplicate_candidate_id: null,
  opportunity: {
    id: "bbbb2222-2222-2222-2222-222222222222",
    title: "Software Engineer (UI) - Winter Intern",
    organization: "Rubrik",
    organization_normalized: "rubrik",
    category: CAT_INTERNSHIPS,
    summary: "UI engineering intern",
    description: "UI engineering intern in Bangalore",
    eligibility_text: null,
    eligibility: { branches: ["cse"] },
    opens_at: null,
    deadline_at: null,
    deadline_has_time: false,
    is_rolling: false,
    location: "Bangalore",
    country: "India",
    geographic_scope: "india",
    work_mode: null,
    compensation_text: null,
    attributes: {},
    application_url: "https://www.rubrik.com/company/careers/departments/job.8413157",
    source_url: "https://www.rubrik.com/company/careers/departments/job.8413157",
    canonical_url: "https://www.rubrik.com/company/careers/departments/job.8413157",
    verification_status: "pending_verification",
    confidence_score: "0.750",
    link_status: "unchecked",
    published_at: null,
    last_checked_at: null,
    archived_at: null,
    duplicate_of_id: null,
    version: 1,
    created_by: null,
    updated_by: null,
    created_at: "2026-12-13T06:00:00Z",
    updated_at: "2026-12-13T06:00:00Z",
    skills: [],
  },
};

function renderAuditPage(fetchFn: typeof fetch) {
  const client = createApiClient({
    baseUrl: "http://localhost:8000",
    fetchFn,
    getToken: async () => "tok-admin",
  });
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ThemeProvider>
        <ToastProvider>
          <AuthProvider authClient={makeStubAdminAuth()} client={client}>
            <MemoryRouter initialEntries={["/admin/audit"]}>
              <Routes>
                <Route path="/admin/audit" element={<AdminAuditPage />} />
              </Routes>
            </MemoryRouter>
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    </QueryClientProvider>,
  );
}

describe("AdminAuditPage UI", () => {
  it("renders filters, quality score, evidence, correction proposals, and applies corrections", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/v1/auth/sync") && init?.method === "POST") return jsonResp(ADMIN_ME);
      if (url.endsWith("/v1/me")) return jsonResp(ADMIN_ME);
      if (url.endsWith("/v1/categories")) return jsonResp({ items: [CAT_INTERNSHIPS] });
      if (url.includes("/v1/admin/audit/opportunities/bbbb2222-2222-2222-2222-222222222222/apply-corrections")) {
        return jsonResp({
          ...AUDIT_ROW,
          audit_status: "ready_for_approval",
          quality_score: 90,
          correction_proposals: [],
          opportunity: { ...AUDIT_ROW.opportunity, location: "Bengaluru", version: 2 },
        });
      }
      if (url.includes("/v1/admin/audit/opportunities/bbbb2222-2222-2222-2222-222222222222")) {
        return jsonResp(AUDIT_ROW);
      }
      if (url.includes("/v1/admin/audit/opportunities")) {
        return jsonResp({
          items: [AUDIT_ROW],
          total: 1,
          limit: 50,
          offset: 0,
          summary: {
            total_audited: 1,
            by_audit_status: { needs_corrections: 1 },
            by_recommended_action: { edit_and_approve: 1 },
            by_risk_level: { low: 1 },
            by_source_trust: { high: 1 },
            by_link_status: { verified_official: 1 },
            by_deadline_quality: { not_announced: 1 },
            by_eligibility_quality: { verified: 1 },
            by_geographic_scope: { india: 1 },
            with_correction_proposals: 1,
            average_quality_score: 86,
          },
        });
      }
      return jsonResp({});
    }) as unknown as typeof fetch;

    renderAuditPage(fetchMock);

    await waitFor(() => {
      expect(screen.getByText("Software Engineer (UI) - Winter Intern")).toBeInTheDocument();
    });
    expect(screen.getByText("86/100")).toBeInTheDocument();

    // Filter controls render
    expect(screen.getByLabelText("Filter audit by category")).toBeInTheDocument();
    expect(screen.getByLabelText("Filter audit by risk level")).toBeInTheDocument();
    expect(screen.getByLabelText("Filter audit by source trust")).toBeInTheDocument();
    expect(screen.getByLabelText("Filter audit by deadline quality")).toBeInTheDocument();

    // Open detail panel
    fireEvent.click(screen.getByText("Software Engineer (UI) - Winter Intern"));
    await waitFor(() => {
      expect(screen.getByText("Suggested Corrections (1)")).toBeInTheDocument();
    });
    expect(screen.getByText("Quality Score Breakdown")).toBeInTheDocument();

    // Apply corrections
    fireEvent.click(screen.getByRole("button", { name: "Apply Selected Corrections" }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/apply-corrections"),
        expect.objectContaining({ method: "POST" }),
      );
    });
  });

  it("renders error state cleanly when audit endpoint fails", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/v1/auth/sync") && init?.method === "POST") return jsonResp(ADMIN_ME);
      if (url.endsWith("/v1/me")) return jsonResp(ADMIN_ME);
      if (url.endsWith("/v1/categories")) return jsonResp({ items: [CAT_INTERNSHIPS] });
      if (url.includes("/v1/admin/audit/opportunities")) {
        return jsonResp({ error: { code: "server_error", message: "Audit DB down" } }, 500);
      }
      return jsonResp({});
    }) as unknown as typeof fetch;

    renderAuditPage(fetchMock);

    await waitFor(() => {
      expect(screen.getByText("Unable to load audit results")).toBeInTheDocument();
    });
  });

  it("supports per-proposal edit/reject decisions, pre-publication confirmation, blocker safeguards, and empty state", async () => {
    const blockedRow: AuditOpportunityRowOut = {
      ...AUDIT_ROW,
      id: "aaaa2222-2222-2222-2222-222222222222",
      opportunity_id: "bbbb3333-3333-3333-3333-333333333333",
      audit_status: "hold",
      recommended_action: "keep_pending",
      risk_level: "high",
      risk_indicators: ["performance_gated_unpaid_risk"],
      quality_score: 62,
      correction_proposals: [],
      publication_blockers: ["Opportunity is on hold due to high risk or safety warnings."],
      publication_warnings: [],
      verifications: [
        {
          id: "vvvv1111-1111-1111-1111-111111111111",
          actor_user_id: null,
          action: "created",
          from_status: null,
          to_status: "pending_verification",
          changes: null,
          reason: null,
          created_at: "2026-12-13T06:00:00Z",
        },
      ],
      opportunity: {
        ...AUDIT_ROW.opportunity,
        id: "bbbb3333-3333-3333-3333-333333333333",
        title: "Risky Unpaid Intern",
        organization: "SkillMe",
      },
    };
    const postedPayloads: Array<{ url: string; body: Record<string, unknown> }> = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/v1/auth/sync") && init?.method === "POST") return jsonResp(ADMIN_ME);
      if (url.endsWith("/v1/me")) return jsonResp(ADMIN_ME);
      if (url.endsWith("/v1/categories")) return jsonResp({ items: [CAT_INTERNSHIPS] });
      if (url.includes("/v1/admin/sources")) return jsonResp({ items: [], total: 0, limit: 50, offset: 0 });
      if (url.includes("/apply-corrections")) {
        const body = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
        postedPayloads.push({ url, body });
        return jsonResp({
          ...AUDIT_ROW,
          audit_status: "ready_for_approval",
          correction_proposals: [],
          publication_warnings: ["Deadline is not announced; students will see 'Not announced'."],
          opportunity: { ...AUDIT_ROW.opportunity, location: "Bengaluru, India", version: 2 },
        });
      }
      if (url.endsWith(`/v1/admin/audit/opportunities/${AUDIT_ROW.opportunity_id}`)) {
        return jsonResp({
          ...AUDIT_ROW,
          publication_warnings: ["Deadline is not announced; students will see 'Not announced'."],
          original_extracted: { title: "Software Engineer (UI)", location: "Bangalore" },
        });
      }
      if (url.endsWith(`/v1/admin/audit/opportunities/${blockedRow.opportunity_id}`)) {
        return jsonResp(blockedRow);
      }
      if (url.includes("missing_deadline=true")) {
        return jsonResp({
          items: [],
          total: 0,
          limit: 50,
          offset: 0,
          summary: {
            total_audited: 0,
            by_audit_status: {},
            by_recommended_action: {},
            by_verification_status: { pending_verification: 2, verified: 0 },
            published_count: 0,
            pending_verification_count: 2,
            by_risk_level: {},
            by_source_trust: {},
            by_link_status: {},
            by_deadline_quality: {},
            by_eligibility_quality: {},
            by_geographic_scope: {},
            with_correction_proposals: 0,
            average_quality_score: 0,
          },
        });
      }
      if (url.includes("/v1/admin/audit/opportunities")) {
        return jsonResp({
          items: [AUDIT_ROW, blockedRow],
          total: 2,
          limit: 50,
          offset: 0,
          summary: {
            total_audited: 2,
            by_audit_status: { needs_corrections: 1, hold: 1 },
            by_recommended_action: { edit_and_approve: 1, keep_pending: 1 },
            by_verification_status: { pending_verification: 2, verified: 0 },
            published_count: 0,
            pending_verification_count: 2,
            by_risk_level: { low: 1, high: 1 },
            by_source_trust: { high: 2 },
            by_link_status: { verified_official: 2 },
            by_deadline_quality: { not_announced: 2 },
            by_eligibility_quality: { verified: 2 },
            by_geographic_scope: { india: 2 },
            with_correction_proposals: 1,
            average_quality_score: 74,
          },
        });
      }
      return jsonResp({});
    }) as unknown as typeof fetch;

    renderAuditPage(fetchMock);

    expect(await screen.findByText("Published (Student-Visible)")).toBeInTheDocument();
    expect(screen.getByText("Risky Unpaid Intern")).toBeInTheDocument();

    // Open blocked high-risk listing and verify Approve button is disabled and blocker banner shown
    fireEvent.click(screen.getByText("Risky Unpaid Intern"));
    await waitFor(() => {
      expect(
        screen.getByText(/Opportunity is on hold due to high risk or safety warnings/i),
      ).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /^Approve$/i })).toBeDisabled();
    expect(screen.getByText(/Verification History \(1\)/i)).toBeInTheDocument();

    // Open fixable listing, switch proposal decision to 'edit', and apply
    fireEvent.click(screen.getByText("Software Engineer (UI) - Winter Intern"));
    await waitFor(() => {
      expect(screen.getByLabelText("Decision for location")).toBeInTheDocument();
    });
    expect(screen.getByText("Original Extracted Snapshot")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Decision for location"), { target: { value: "edit" } });
    fireEvent.change(screen.getByLabelText("Edited value for location"), {
      target: { value: "Bengaluru, India" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Apply Selected Corrections" }));
    await waitFor(() => {
      expect(postedPayloads.length).toBe(1);
    });
    expect(postedPayloads[0]?.body.decisions).toEqual([
      { field: "location", decision: "edit", edited_value: "Bengaluru, India" },
    ]);

    // Check Pre-Publication Confirmation panel
    fireEvent.click(screen.getByRole("button", { name: /^Approve$/i }));
    expect(await screen.findByText("Pre-Publication Confirmation")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Confirm Approve" })).toBeEnabled();

    // Check filter -> empty state
    fireEvent.click(screen.getByLabelText("Missing deadline"));
    expect(
      await screen.findByText("No audited opportunities match these filters"),
    ).toBeInTheDocument();
  });
});
