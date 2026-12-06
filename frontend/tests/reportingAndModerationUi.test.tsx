import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { ReportOpportunityDialog } from "@/components/opportunities/ReportOpportunityDialog";
import { ApiError, createApiClient } from "@/lib/apiClient";
import type { AuthClient, AuthSessionUser } from "@/lib/firebase";
import { AdminReportsPage } from "@/pages/AdminReportsPage";
import { OpportunitiesPage } from "@/pages/OpportunitiesPage";
import { OpportunityDetailPage } from "@/pages/OpportunityDetailPage";
import { AuthProvider } from "@/providers/AuthProvider";
import { ThemeProvider } from "@/providers/ThemeProvider";
import { ToastProvider } from "@/providers/ToastProvider";
import type {
  AdminReportDetailOut,
  AdminReportSummaryOut,
  MeOut,
  OpportunityCardOut,
  OpportunityDetailOut,
  ReportCreateIn,
  ReportOut,
  UserRole,
} from "@/types/api";

function jsonResp(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeStubAuth(role: UserRole, emailVerified = true): AuthClient {
  const user: AuthSessionUser = {
    uid: role === "admin" ? "fb-admin-rep" : "fb-stu-rep",
    email: role === "admin" ? "admin@college.edu.in" : "student@college.edu.in",
    displayName: role === "admin" ? "Admin Mod" : "Student User",
    emailVerified,
  };
  return {
    onAuthStateChanged(cb) {
      cb(user);
      return () => undefined;
    },
    getIdToken: async () => "tok-test",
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

function buildMe(role: UserRole, emailVerified = true): MeOut {
  return {
    id:
      role === "admin"
        ? "00000000-0000-0000-0000-000000000001"
        : "00000000-0000-0000-0000-000000000002",
    email: role === "admin" ? "admin@college.edu.in" : "student@college.edu.in",
    email_verified: emailVerified,
    role,
    status: "active",
    onboarding_completed: true,
    profile: {
      full_name: role === "admin" ? "Admin Mod" : "Student User",
      college: "NIT Trichy",
      degree: "btech",
      branch: "cse",
      graduation_year: 2027,
      current_year: 3,
      timezone: "Asia/Kolkata",
      onboarding_step: 4,
      onboarding_completed_at: "2026-12-05T10:00:00Z",
    },
  };
}

function renderWithApp(fetchFn: typeof fetch, initialPath: string, role: UserRole = "student") {
  const client = createApiClient({
    baseUrl: "http://localhost:8000",
    fetchFn,
    getToken: async () => "tok-test",
  });
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <ThemeProvider>
        <ToastProvider>
          <AuthProvider authClient={makeStubAuth(role)} client={client}>
            <MemoryRouter initialEntries={[initialPath]}>
              <Routes>
                <Route path="/opportunities" element={<OpportunitiesPage />} />
                <Route path="/opportunities/:id" element={<OpportunityDetailPage />} />
                <Route path="/admin/reports" element={<AdminReportsPage />} />
              </Routes>
            </MemoryRouter>
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    </QueryClientProvider>,
  );
}

describe("P4-01 Reporting & Moderation UI workflows", () => {
  it("enforces email_verified, validates evidence_url, shows scam confirmation warning, and handles errors", async () => {
    const onClose = vi.fn();
    const onSubmit = vi.fn<(payload: ReportCreateIn) => Promise<ReportOut>>();

    // 1) Unverified email blocks Review Report
    const { rerender } = render(
      <ReportOpportunityDialog
        open
        opportunityTitle="Acme Cloud Internship"
        emailVerified={false}
        onClose={onClose}
        onSubmit={onSubmit}
      />,
    );
    expect(
      screen.getByText(/please verify your email address before submitting a report/i),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Review Report" })).toBeDisabled();

    // 2) Verified user: reject unsafe javascript: evidence_url, then confirm fake_or_scam
    const sampleOut: ReportOut = {
      id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
      opportunity_id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
      opportunity_title: "Acme Cloud Internship",
      opportunity_organization: "Acme Labs",
      opportunity_status: "reported",
      reason: "fake_or_scam",
      description: "Asks for INR 500 registration fee",
      evidence_url: "https://official.example.org/warning",
      status: "open",
      resolution: null,
      created_at: "2026-12-06T10:00:00Z",
      updated_at: "2026-12-06T10:00:00Z",
      resolved_at: null,
    };
    onSubmit.mockResolvedValueOnce(sampleOut);

    rerender(
      <ReportOpportunityDialog
        open
        opportunityTitle="Acme Cloud Internship"
        emailVerified
        onClose={onClose}
        onSubmit={onSubmit}
      />,
    );

    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "fake_or_scam" } });
    fireEvent.change(screen.getByLabelText(/supporting evidence url/i), {
      target: { value: "javascript:alert(1)" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Review Report" }));
    expect(
      screen.getByText(/evidence url must be a valid http:\/\/ or https:\/\/ link/i),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/supporting evidence url/i), {
      target: { value: "https://official.example.org/warning" },
    });
    fireEvent.change(screen.getByLabelText(/explanation/i), {
      target: { value: "Asks for INR 500 registration fee" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Review Report" }));

    expect(
      screen.getByText(/immediately hides this listing from public discovery/i),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /confirm & submit report/i }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledWith({
        reason: "fake_or_scam",
        description: "Asks for INR 500 registration fee",
        evidence_url: "https://official.example.org/warning",
      });
    });
    expect(
      await screen.findByText(/your report has been submitted to the deadlinex moderation team/i),
    ).toBeInTheDocument();

    // 3) Duplicate API conflict returns cleanly to form with error banner
    onSubmit.mockRejectedValueOnce(
      new ApiError(
        409,
        "duplicate_report",
        "You already have an active report for this reason on this opportunity",
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(onClose).toHaveBeenCalled();

    rerender(
      <ReportOpportunityDialog
        open
        opportunityTitle="Acme Cloud Internship"
        emailVerified
        onClose={onClose}
        onSubmit={onSubmit}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Review Report" }));
    fireEvent.click(screen.getByRole("button", { name: /confirm & submit report/i }));
    expect(
      await screen.findByText(/you already have an active report for this reason/i),
    ).toBeInTheDocument();
  });

  it("displays non-alarming reported warning on feed & detail and opens Report dialog", async () => {
    const oppId = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb";
    const card: OpportunityCardOut = {
      id: oppId,
      title: "Reported Research Fellowship",
      organization: "National Lab",
      category: { id: "cat-1", slug: "internships", name: "Internships" },
      summary: "Research internship summary.",
      deadline_at: "2026-12-20T18:29:59Z",
      deadline_has_time: false,
      days_remaining: 14,
      is_expired: false,
      is_rolling: false,
      location: "Hyderabad",
      work_mode: "onsite",
      eligibility_summary: "Open to B.Tech CS students.",
      verification_status: "reported",
      reported_warning: "Community flagged this listing — under review before applying.",
      last_verified_at: "2026-12-01T10:00:00Z",
      published_at: "2026-12-01T10:00:00Z",
      skills: [],
      match: null,
      is_saved: false,
      my_application_status: null,
    };
    const detail: OpportunityDetailOut = {
      ...card,
      opens_at: null,
      description: "Full fellowship description.",
      eligibility: {},
      compensation_text: "₹20,000/month",
      attributes: {},
      application_url: "https://example.org/fellowship",
      source_url: "https://example.org/source",
      link_status: "ok",
      version: 1,
      created_at: "2026-12-01T09:00:00Z",
      updated_at: "2026-12-01T10:00:00Z",
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.endsWith("/v1/auth/sync")) return jsonResp(buildMe("student", true));
      if (url.endsWith("/v1/me")) return jsonResp(buildMe("student", true));
      if (url.endsWith("/v1/me/notifications/unread-count")) return jsonResp({ unread_count: 0 });
      if (url.includes("/v1/filters/meta")) {
        return jsonResp({
          categories: [card.category],
          work_modes: ["onsite"],
        });
      }
      if (url.includes(`/v1/opportunities/${oppId}/reports`) && method === "POST") {
        return jsonResp(
          {
            id: "rep-1",
            opportunity_id: oppId,
            opportunity_title: card.title,
            opportunity_organization: card.organization,
            opportunity_status: "reported",
            reason: "incorrect_deadline",
            description: "Official portal closed.",
            evidence_url: null,
            status: "open",
            resolution: null,
            created_at: "2026-12-06T12:00:00Z",
            updated_at: "2026-12-06T12:00:00Z",
            resolved_at: null,
          },
          201,
        );
      }
      if (url.includes(`/v1/opportunities/${oppId}/match`)) {
        return jsonResp({ error: { code: "not_found", message: "No match" } }, 404);
      }
      if (url.includes(`/v1/opportunities/${oppId}`)) return jsonResp(detail);
      if (url.includes("/v1/opportunities")) {
        return jsonResp({ items: [card], next_cursor: null });
      }
      return jsonResp({ detail: "not mocked" }, 404);
    });

    const { unmount } = renderWithApp(fetchMock as unknown as typeof fetch, "/opportunities");
    expect(
      await screen.findByText("Community flagged this listing — under review before applying."),
    ).toBeInTheDocument();
    unmount();

    renderWithApp(fetchMock as unknown as typeof fetch, `/opportunities/${oppId}`);
    expect(await screen.findByRole("heading", { name: card.title })).toBeInTheDocument();
    expect(
      screen.getByText("Community flagged this listing — under review before applying."),
    ).toBeInTheDocument();

    fireEvent.click(await screen.findByRole("button", { name: /report issue/i }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Review Report" }));
    fireEvent.click(screen.getByRole("button", { name: /confirm & submit report/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining(`/v1/opportunities/${oppId}/reports`),
        expect.objectContaining({ method: "POST" }),
      );
    });
  });

  it("loads Admin Reports Queue, runs Mark Under Review, Correct Opportunity, Confirm Scam & Hide, and empty state", async () => {
    const repId = "cccccccc-cccc-cccc-cccc-cccccccccccc";
    const oppId = "dddddddd-dddd-dddd-dddd-dddddddddddd";
    let statusNow: "open" | "under_review" | "resolved" = "open";
    let oppStatus: "reported" | "verified" | "rejected" = "reported";
    let resolutionNow: string | null = null;
    let emptyQueue = false;

    const buildDetail = (): AdminReportDetailOut => ({
      id: repId,
      opportunity_id: oppId,
      reporter_id: "00000000-0000-0000-0000-000000000099",
      reporter_email: "reporter@nit.ac.in",
      reason: "incorrect_deadline",
      description: "Portal deadline moved to Jan 15.",
      evidence_url: "https://example.org/proof",
      status: statusNow,
      resolution: resolutionNow,
      admin_notes: statusNow === "under_review" ? "Checking official PDF" : null,
      assigned_admin_id: "00000000-0000-0000-0000-000000000001",
      resolved_by: statusNow === "resolved" ? "00000000-0000-0000-0000-000000000001" : null,
      resolved_at: statusNow === "resolved" ? "2026-12-06T12:30:00Z" : null,
      created_at: "2026-12-06T10:00:00Z",
      updated_at: "2026-12-06T10:00:00Z",
      distinct_active_reporters: 2,
      opportunity: {
        id: oppId,
        title: "Moderated Hackathon 2026",
        organization: "Tech Council",
        verification_status: oppStatus,
        deadline_at: "2026-12-20T18:29:59Z",
        application_url: "https://example.org/apply",
        version: 2,
      },
      opportunity_detail: {
        id: oppId,
        title: "Moderated Hackathon 2026",
        organization: "Tech Council",
        organization_normalized: "tech council",
        category: { id: "cat-1", slug: "hackathons", name: "Hackathons" },
        summary: "Coding hackathon.",
        description: "Annual coding hackathon.",
        eligibility_text: "All engineering undergraduates.",
        eligibility: {},
        opens_at: null,
        deadline_at: "2026-12-20T18:29:59Z",
        deadline_has_time: false,
        is_rolling: false,
        location: null,
        work_mode: "remote",
        compensation_text: "₹1,00,000",
        attributes: {},
        application_url: "https://example.org/apply",
        source_url: "https://example.org/source",
        canonical_url: "https://example.org/apply",
        verification_status: oppStatus,
        confidence_score: "0.90",
        link_status: "ok",
        published_at: "2026-12-01T10:00:00Z",
        last_checked_at: "2026-12-01T10:00:00Z",
        archived_at: null,
        duplicate_of_id: null,
        version: 2,
        created_by: "00000000-0000-0000-0000-000000000001",
        updated_by: "00000000-0000-0000-0000-000000000001",
        created_at: "2026-12-01T09:00:00Z",
        updated_at: "2026-12-01T10:00:00Z",
        skills: [],
        verifications: [
          {
            id: "ver-1",
            action: "approved",
            from_status: "pending_verification",
            to_status: "verified",
            reason: "Initial verification",
            changes: null,
            actor_user_id: "00000000-0000-0000-0000-000000000001",
            created_at: "2026-12-01T10:00:00Z",
          },
        ],
      },
      sibling_active_reports: [],
    });

    const summary: AdminReportSummaryOut = {
      open_count: 3,
      under_review_count: 1,
      resolved_count: 5,
      dismissed_count: 2,
      multi_reported_opportunities_count: 1,
      open_scam_count: 1,
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.endsWith("/v1/auth/sync")) return jsonResp(buildMe("admin", true));
      if (url.endsWith("/v1/me")) return jsonResp(buildMe("admin", true));
      if (url.endsWith("/v1/me/notifications/unread-count")) return jsonResp({ unread_count: 0 });
      if (url.endsWith("/v1/admin/reports/summary")) return jsonResp(summary);
      if (url.includes(`/v1/admin/reports/${repId}/status`) && method === "PATCH") {
        statusNow = "under_review";
        return jsonResp(buildDetail());
      }
      if (url.includes(`/v1/admin/reports/${repId}/resolve`) && method === "POST") {
        const parsed = JSON.parse(String(init?.body ?? "{}")) as { resolution: string };
        statusNow = "resolved";
        resolutionNow = parsed.resolution;
        if (parsed.resolution === "opportunity_hidden") {
          oppStatus = "rejected";
        }
        return jsonResp(buildDetail());
      }
      if (url.endsWith(`/v1/admin/reports/${repId}`)) return jsonResp(buildDetail());
      if (url.includes("/v1/admin/reports")) {
        if (emptyQueue || url.includes("reason=fake_or_scam")) {
          return jsonResp({ items: [], total: 0, limit: 20, offset: 0 });
        }
        return jsonResp({ items: [buildDetail()], total: 1, limit: 20, offset: 0 });
      }
      return jsonResp({ detail: "not mocked" }, 404);
    });

    renderWithApp(fetchMock as unknown as typeof fetch, "/admin/reports", "admin");

    expect(await screen.findByText("Reports & Moderation Queue")).toBeInTheDocument();
    expect(await screen.findByText("Open scam flags")).toBeInTheDocument();
    expect(await screen.findByText("Moderated Hackathon 2026")).toBeInTheDocument();

    // Open investigation pane
    fireEvent.click(screen.getByRole("button", { name: "Investigate" }));
    expect(await screen.findByText("Verification History")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /inspect supporting evidence link/i }),
    ).toHaveAttribute("href", "https://example.org/proof");

    // Mark Under Review
    fireEvent.click(screen.getByRole("button", { name: "Mark Under Review" }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining(`/v1/admin/reports/${repId}/status`),
        expect.objectContaining({ method: "PATCH" }),
      );
    });

    // Inline Correct Opportunity form opens cleanly
    fireEvent.click(screen.getByRole("button", { name: /correct opportunity/i }));
    expect(screen.getByText("Correct Opportunity & Resolve Reports")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Organization"), {
      target: { value: "Tech Council India" },
    });

    // Confirmation-gated Scam & Hide action
    fireEvent.click(screen.getByRole("button", { name: /confirm scam & hide/i }));
    expect(screen.getByText(/Confirm Moderation Action: Confirm Scam & Hide/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Confirm Confirm Scam & Hide/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining(`/v1/admin/reports/${repId}/resolve`),
        expect.objectContaining({ method: "POST" }),
      );
    });

    // Empty filtered queue state
    emptyQueue = true;
    fireEvent.change(screen.getByLabelText("Filter report reason"), {
      target: { value: "fake_or_scam" },
    });
    expect(await screen.findByText("No matching reports")).toBeInTheDocument();
  });
});
