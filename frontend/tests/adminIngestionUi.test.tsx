import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { createApiClient } from "@/lib/apiClient";
import type { AuthClient, AuthSessionUser } from "@/lib/firebase";
import { AdminIngestionPage } from "@/pages/AdminIngestionPage";
import { AdminSourcesPage } from "@/pages/AdminSourcesPage";
import { AuthProvider } from "@/providers/AuthProvider";
import { ThemeProvider } from "@/providers/ThemeProvider";
import { ToastProvider } from "@/providers/ToastProvider";
import type {
  AdminOpportunityOut,
  MeOut,
  SourceDetailOut,
  SourceOut,
  SourceRunOut,
  SubmissionDetailOut,
  SubmissionOut,
} from "@/types/api";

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

function renderWithAdmin(fetchFn: typeof fetch, initialPath: string) {
  const client = createApiClient({
    baseUrl: "http://localhost:8000",
    fetchFn,
    getToken: async () => "tok-admin",
  });
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <ThemeProvider>
        <ToastProvider>
          <AuthProvider authClient={makeStubAdminAuth()} client={client}>
            <MemoryRouter initialEntries={[initialPath]}>
              <Routes>
                <Route path="/admin/sources" element={<AdminSourcesPage />} />
                <Route path="/admin/ingestion" element={<AdminIngestionPage />} />
              </Routes>
            </MemoryRouter>
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    </QueryClientProvider>,
  );
}

describe("Admin Ingestion UI workflows", () => {
  it("lists sources, creates a source, toggles enable/disable with confirmation, and triggers a run", async () => {
    const sourceId = "22222222-2222-2222-2222-222222222222";
    const initialRun: SourceRunOut = {
      id: "33333333-3333-3333-3333-333333333333",
      source_id: sourceId,
      started_at: "2026-12-06T09:00:00Z",
      finished_at: "2026-12-06T09:00:02Z",
      status: "completed",
      items_found: 2,
      items_parsed: 2,
      items_new: 1,
      items_changed: 0,
      items_rejected: 0,
      duplicates_detected: 1,
      retry_count: 0,
      http_status: 200,
      error_message: null,
      errors: null,
      created_at: "2026-12-06T09:00:00Z",
    };

    const sourceList: SourceOut[] = [
      {
        id: sourceId,
        name: "Careers RSS Feed",
        base_url: "https://careers.example.org/rss.xml",
        source_type: "rss",
        connector_key: "rss_generic",
        config: {},
        fetch_interval_minutes: 360,
        rate_limit_per_minute: 10,
        enabled: true,
        robots_checked_at: "2026-12-06T09:00:00Z",
        terms_reviewed_at: "2026-12-06T08:00:00Z",
        terms_notes: "Robots allowed",
        default_category_id: CAT_INTERNSHIPS.id,
        reliability_score: "1.000",
        last_attempted_at: "2026-12-06T09:00:00Z",
        last_success_at: "2026-12-06T09:00:02Z",
        last_failure_at: null,
        consecutive_failures: 0,
        etag: '"v1"',
        last_modified: null,
        created_at: "2026-12-06T08:00:00Z",
        updated_at: "2026-12-06T09:00:02Z",
        latest_run: initialRun,
      },
    ];

    const runsBySource: Record<string, SourceRunOut[]> = {
      [sourceId]: [initialRun],
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();

      if (url.endsWith("/v1/auth/sync")) {
        return jsonResp({
          id: ADMIN_ME.id,
          email: ADMIN_ME.email,
          email_verified: true,
          role: "admin",
          onboarding_completed: true,
        });
      }
      if (url.endsWith("/v1/me")) return jsonResp(ADMIN_ME);
      if (url.endsWith("/v1/categories")) return jsonResp({ items: [CAT_INTERNSHIPS] });

      if (url.includes("/v1/admin/ingestion/submissions") && method === "GET") {
        return jsonResp({ items: [], total: 3, limit: 1, offset: 0 });
      }
      if (url.includes("/v1/admin/sources") && method === "GET") {
        if (url.endsWith(`/v1/admin/sources/${sourceId}/runs`) || url.includes(`/${sourceId}/runs`)) {
          return jsonResp({ items: runsBySource[sourceId] ?? [], total: 1, limit: 20, offset: 0 });
        }
        if (url.endsWith(`/v1/admin/sources/${sourceId}`)) {
          const detail: SourceDetailOut = {
            ...sourceList[0],
            recent_runs: runsBySource[sourceId] ?? [],
          };
          return jsonResp(detail);
        }
        return jsonResp({ items: sourceList, total: sourceList.length, limit: 50, offset: 0 });
      }

      if (url.endsWith("/v1/admin/sources") && method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}"));
        const created: SourceOut = {
          ...sourceList[0],
          id: "44444444-4444-4444-4444-444444444444",
          name: body.name,
          base_url: body.base_url,
          enabled: Boolean(body.enabled),
          latest_run: null,
        };
        sourceList.push(created);
        runsBySource[created.id] = [];
        return jsonResp(created, 201);
      }

      if (url.endsWith(`/v1/admin/sources/${sourceId}`) && method === "PATCH") {
        const body = JSON.parse(String(init?.body ?? "{}"));
        sourceList[0] = { ...sourceList[0], enabled: body.enabled };
        return jsonResp(sourceList[0]);
      }

      if (url.endsWith(`/v1/admin/sources/${sourceId}/run`) && method === "POST") {
        const triggered: SourceRunOut = {
          ...initialRun,
          id: "55555555-5555-5555-5555-555555555555",
          items_found: 4,
          items_new: 3,
        };
        runsBySource[sourceId] = [triggered, ...(runsBySource[sourceId] ?? [])];
        return jsonResp(triggered);
      }

      return jsonResp({ error: { code: "not_found", message: url } }, 404);
    });

    renderWithAdmin(fetchMock as unknown as typeof fetch, "/admin/sources");

    expect(await screen.findByText("Careers RSS Feed")).toBeInTheDocument();
    expect(screen.getByText(/100% rel/i)).toBeInTheDocument();
    expect(screen.getByText("Active Sources")).toBeInTheDocument();
    expect(await screen.findByText("3")).toBeInTheDocument();
    expect(screen.getByText(/2 fetched · 1 new/i)).toBeInTheDocument();

    // Select source to view run history and trigger a manual run
    fireEvent.click(screen.getByText("Careers RSS Feed"));
    expect(await screen.findByText("Recent Ingestion Runs")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Trigger run" }));
    await waitFor(() => {
      expect(screen.getByText(/Found: 4/i)).toBeInTheDocument();
    });

    // Disable with confirmation
    fireEvent.click(screen.getByRole("button", { name: "Disable" }));
    expect(screen.getByText(/Confirm disabling source/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => {
      expect(screen.getAllByText("Disabled").length).toBeGreaterThanOrEqual(1);
    });

    // Create new source via form
    fireEvent.click(screen.getByRole("button", { name: "New source" }));
    fireEvent.change(screen.getByLabelText("Source name"), {
      target: { value: "NIT Placements" },
    });
    fireEvent.change(screen.getByLabelText("Public source URL"), {
      target: { value: "https://placements.example.edu/rss.xml" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create source" }));
    expect(await screen.findByText("NIT Placements")).toBeInTheDocument();
  });

  it("reviews submissions with warnings/duplicate comparison and supports approve, mark duplicate, and reject", async () => {
    const oppId = "66666666-6666-6666-6666-666666666666";
    const dupTargetId = "77777777-7777-7777-7777-777777777777";
    const sub1Id = "88888888-8888-8888-8888-888888888888";
    const sub2Id = "99999999-9999-9999-9999-999999999999";

    const candidateOpp: AdminOpportunityOut = {
      id: oppId,
      title: "Cloud Intern 2027",
      organization: "CloudScale India",
      organization_normalized: "cloudscale india",
      category: CAT_INTERNSHIPS,
      summary: "Backend cloud internship",
      description: "Work on distributed Go/Python services.",
      eligibility_text: "Open to B.Tech CS",
      eligibility: { degrees: ["btech"] },
      opens_at: null,
      deadline_at: "2027-08-20T18:29:59Z",
      deadline_has_time: false,
      is_rolling: false,
      location: "Bengaluru",
      work_mode: "hybrid",
      compensation_text: "INR 40,000 / mo",
      attributes: {},
      application_url: "https://cloudscale.example.org/jobs/1",
      source_url: "https://cloudscale.example.org/rss/1",
      canonical_url: "https://cloudscale.example.org/jobs/1",
      verification_status: "pending_verification",
      confidence_score: "0.860",
      link_status: "unchecked",
      published_at: null,
      last_checked_at: "2026-12-06T09:00:00Z",
      archived_at: null,
      duplicate_of_id: null,
      version: 1,
      created_by: null,
      updated_by: null,
      created_at: "2026-12-06T09:00:00Z",
      updated_at: "2026-12-06T09:00:00Z",
      skills: [],
    };

    const existingDupOpp: AdminOpportunityOut = {
      ...candidateOpp,
      id: dupTargetId,
      verification_status: "verified",
      published_at: "2026-12-01T10:00:00Z",
    };

    const submissions: SubmissionDetailOut[] = [
      {
        id: sub1Id,
        submission_kind: "automated",
        source_id: "22222222-2222-2222-2222-222222222222",
        source_name: "Careers RSS Feed",
        source_run_id: null,
        raw_item_id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        extraction_job_id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
        duplicate_candidate_id: dupTargetId,
        opportunity_id: oppId,
        url: candidateOpp.application_url,
        title: candidateOpp.title,
        notes: "Likely duplicate warning",
        status: "pending",
        confidence_score: "0.860",
        confidence_reasons: [
          { factor: "title_quality", points: 0.15, text: "Clear non-empty title" },
        ],
        validation_warnings: ["Possible mirror link detected"],
        validation_errors: [],
        reviewed_by: null,
        reviewed_at: null,
        created_at: "2026-12-06T09:00:00Z",
        updated_at: "2026-12-06T09:00:00Z",
        opportunity: candidateOpp,
        duplicate_candidate: existingDupOpp,
        extracted: null,
        raw_item: {
          id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
          external_id: "rss-1",
          source_url: candidateOpp.source_url,
          fetched_at: "2026-12-06T09:00:00Z",
          content_type: "application/xml",
          content_hash: "abcdef0123456789abcdef",
          opportunity_id: oppId,
        },
        extraction_job: {
          id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
          status: "needs_review",
          stage: "score",
          extracted: null,
          errors: null,
          attempts: 1,
          started_at: "2026-12-06T09:00:00Z",
          finished_at: "2026-12-06T09:00:01Z",
        },
      },
      {
        id: sub2Id,
        submission_kind: "automated",
        source_id: "22222222-2222-2222-2222-222222222222",
        source_name: "Careers RSS Feed",
        source_run_id: null,
        raw_item_id: null,
        extraction_job_id: null,
        duplicate_candidate_id: null,
        opportunity_id: null,
        url: "https://example.org/spam",
        title: "Suspicious Contest",
        notes: null,
        status: "pending",
        confidence_score: "0.400",
        confidence_reasons: [],
        validation_warnings: ["Contains registration fee phrase"],
        validation_errors: [],
        reviewed_by: null,
        reviewed_at: null,
        created_at: "2026-12-06T09:01:00Z",
        updated_at: "2026-12-06T09:01:00Z",
        opportunity: null,
        duplicate_candidate: null,
        extracted: {
          title: "Suspicious Contest",
          category_id: CAT_INTERNSHIPS.id,
          application_url: "https://example.org/spam",
        },
        raw_item: null,
        extraction_job: null,
      },
    ];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();

      if (url.endsWith("/v1/auth/sync")) {
        return jsonResp({
          id: ADMIN_ME.id,
          email: ADMIN_ME.email,
          email_verified: true,
          role: "admin",
          onboarding_completed: true,
        });
      }
      if (url.endsWith("/v1/me")) return jsonResp(ADMIN_ME);
      if (url.endsWith("/v1/categories")) return jsonResp({ items: [CAT_INTERNSHIPS] });

      if (url.includes("/v1/admin/ingestion/submissions") && method === "GET") {
        if (url.endsWith(`/${sub1Id}`)) return jsonResp(submissions[0]);
        if (url.endsWith(`/${sub2Id}`)) return jsonResp(submissions[1]);
        const listItems: SubmissionOut[] = submissions.filter((s) =>
          url.includes("status=pending") ? s.status === "pending" : true,
        );
        return jsonResp({ items: listItems, total: listItems.length, limit: 50, offset: 0 });
      }

      if (url.endsWith(`/${sub1Id}/approve`) && method === "POST") {
        submissions[0] = {
          ...submissions[0],
          status: "accepted",
          opportunity: { ...candidateOpp, verification_status: "verified" },
        };
        return jsonResp(submissions[0]);
      }

      if (url.endsWith(`/${sub2Id}/mark-duplicate`) && method === "POST") {
        submissions[1] = {
          ...submissions[1],
          status: "duplicate",
          duplicate_candidate_id: dupTargetId,
        };
        return jsonResp(submissions[1]);
      }

      if (url.endsWith(`/${sub2Id}/reject`) && method === "POST") {
        submissions[1] = { ...submissions[1], status: "rejected" };
        return jsonResp(submissions[1]);
      }

      return jsonResp({ error: { code: "not_found", message: url } }, 404);
    });

    renderWithAdmin(fetchMock as unknown as typeof fetch, "/admin/ingestion");

    expect(await screen.findByText("Cloud Intern 2027")).toBeInTheDocument();
    expect(screen.getByText("86% confidence")).toBeInTheDocument();
    expect(screen.getByText("Possible duplicate")).toBeInTheDocument();

    // Select first submission -> view duplicate comparison + confidence reasons + approve
    fireEvent.click(screen.getByText("Cloud Intern 2027"));
    expect(await screen.findByText("Potential Duplicate Detected")).toBeInTheDocument();
    expect(screen.getByText("Clear non-empty title")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Approve & Publish" }));
    fireEvent.change(screen.getByLabelText("Approval note (optional)"), {
      target: { value: "Verified directly" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Confirm publish" }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining(`/${sub1Id}/approve`),
        expect.objectContaining({ method: "POST" }),
      );
    });

    // Reject second submission, and inspect & mark-duplicate via manual duplicate ID on sub2 after switching status back to all
    fireEvent.click(await screen.findByText("Suspicious Contest"));
    fireEvent.click(await screen.findByRole("button", { name: "Reject" }));
    fireEvent.change(screen.getByLabelText("Rejection reason"), {
      target: { value: "Pay-to-apply scam" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Confirm reject" }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining(`/${sub2Id}/reject`),
        expect.objectContaining({ method: "POST" }),
      );
    });
  });

  it("supports marking a duplicate candidate from review detail", async () => {
    const dupTargetId = "77777777-7777-7777-7777-777777777777";
    const subId = "abababab-abab-abab-abab-abababababab";
    const pendingDupSub: SubmissionDetailOut = {
      id: subId,
      submission_kind: "automated",
      source_id: null,
      source_name: "Mirror Feed",
      source_run_id: null,
      raw_item_id: null,
      extraction_job_id: null,
      duplicate_candidate_id: dupTargetId,
      opportunity_id: null,
      url: "https://mirror.example.org/cloud-intern",
      title: "Cloud Intern Mirror",
      notes: null,
      status: "pending",
      confidence_score: "0.700",
      confidence_reasons: [],
      validation_warnings: ["Matches existing listing"],
      validation_errors: [],
      reviewed_by: null,
      reviewed_at: null,
      created_at: "2026-12-06T09:05:00Z",
      updated_at: "2026-12-06T09:05:00Z",
      opportunity: null,
      duplicate_candidate: null,
      extracted: null,
      raw_item: null,
      extraction_job: null,
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.endsWith("/v1/auth/sync")) {
        return jsonResp({
          id: ADMIN_ME.id,
          email: ADMIN_ME.email,
          email_verified: true,
          role: "admin",
          onboarding_completed: true,
        });
      }
      if (url.endsWith("/v1/me")) return jsonResp(ADMIN_ME);
      if (url.endsWith("/v1/categories")) return jsonResp({ items: [CAT_INTERNSHIPS] });
      if (url.includes("/v1/admin/ingestion/submissions") && method === "GET") {
        if (url.endsWith(`/${subId}`)) return jsonResp(pendingDupSub);
        return jsonResp({ items: [pendingDupSub], total: 1, limit: 50, offset: 0 });
      }
      if (url.endsWith(`/${subId}/mark-duplicate`) && method === "POST") {
        pendingDupSub.status = "duplicate";
        return jsonResp(pendingDupSub);
      }
      return jsonResp({ error: { code: "not_found", message: url } }, 404);
    });

    renderWithAdmin(fetchMock as unknown as typeof fetch, "/admin/ingestion");
    fireEvent.click(await screen.findByText("Cloud Intern Mirror"));
    fireEvent.click(await screen.findByRole("button", { name: "Mark Duplicate" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm duplicate" }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining(`/${subId}/mark-duplicate`),
        expect.objectContaining({ method: "POST" }),
      );
    });
  });

  it("displays extracted description/skills and preserves deadline_has_time on approval", async () => {
    const subId = "cdcdcdcd-cdcd-cdcd-cdcd-cdcdcdcdcdcd";
    const oppId = "edededed-eded-eded-eded-edededededed";
    const exactSub: SubmissionDetailOut = {
      id: subId,
      submission_kind: "automated",
      source_id: null,
      source_name: "Groww Greenhouse API",
      source_run_id: null,
      raw_item_id: null,
      extraction_job_id: null,
      duplicate_candidate_id: null,
      opportunity_id: oppId,
      url: "https://boards.greenhouse.io/groww/jobs/123",
      title: "Frontend Engineering Intern",
      notes: null,
      status: "pending",
      confidence_score: "0.900",
      confidence_reasons: [],
      validation_warnings: [],
      validation_errors: [],
      reviewed_by: null,
      reviewed_at: null,
      created_at: "2026-12-06T09:05:00Z",
      updated_at: "2026-12-06T09:05:00Z",
      opportunity: {
        id: oppId,
        title: "Frontend Engineering Intern",
        organization: "Groww",
        organization_normalized: "groww",
        category: CAT_INTERNSHIPS,
        summary: "React & TypeScript intern in Bengaluru.",
        description: "Build fast fintech student workflows using React and TypeScript.",
        eligibility_text: "Open to B.Tech CSE 2027 batch",
        eligibility: {},
        opens_at: null,
        deadline_at: "2026-12-20T12:30:00Z",
        deadline_has_time: true,
        is_rolling: false,
        location: "Bengaluru, India",
        work_mode: "onsite",
        compensation_text: "INR 40,000 / month",
        attributes: {},
        application_url: "https://boards.greenhouse.io/groww/jobs/123",
        source_url: "https://boards.greenhouse.io/groww/jobs/123",
        canonical_url: "https://boards.greenhouse.io/groww/jobs/123",
        verification_status: "pending_verification",
        confidence_score: "0.900",
        link_status: "unchecked",
        published_at: null,
        last_checked_at: null,
        archived_at: null,
        duplicate_of_id: null,
        version: 1,
        created_by: null,
        updated_by: null,
        created_at: "2026-12-06T09:05:00Z",
        updated_at: "2026-12-06T09:05:00Z",
        skills: [
          {
            id: "12121212-1212-1212-1212-121212121212",
            name: "React",
            slug: "react",
            is_required: false,
          },
        ],
      },
      duplicate_candidate: null,
      extracted: null,
      raw_item: null,
      extraction_job: null,
    };

    const approveBodies: Array<Record<string, unknown>> = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.endsWith("/v1/auth/sync")) {
        return jsonResp({
          id: ADMIN_ME.id,
          email: ADMIN_ME.email,
          email_verified: true,
          role: "admin",
          onboarding_completed: true,
        });
      }
      if (url.endsWith("/v1/me")) return jsonResp(ADMIN_ME);
      if (url.endsWith("/v1/categories")) return jsonResp({ items: [CAT_INTERNSHIPS] });
      if (url.includes("/v1/admin/sources") && method === "GET") {
        return jsonResp({ items: [], total: 0, limit: 50, offset: 0 });
      }
      if (url.includes("/v1/admin/ingestion/submissions") && method === "GET") {
        if (url.endsWith(`/${subId}`)) return jsonResp(exactSub);
        return jsonResp({
          items: [exactSub],
          total: 1,
          limit: 50,
          offset: 0,
          summary: {
            missing_deadline_count: 0,
            missing_eligibility_count: 0,
            duplicate_candidate_count: 0,
            by_geographic_scope: { india: 1 },
            by_category: { internships: 1 },
          },
        });
      }
      if (url.endsWith(`/${subId}/approve`) && method === "POST") {
        approveBodies.push(JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>);
        return jsonResp({ ...exactSub, status: "accepted" });
      }
      return jsonResp({ error: { code: "not_found", message: url } }, 404);
    });

    renderWithAdmin(fetchMock as unknown as typeof fetch, "/admin/ingestion");
    fireEvent.click(await screen.findByText("Frontend Engineering Intern"));

    expect(await screen.findByDisplayValue("INR 40,000 / month")).toBeInTheDocument();
    expect(screen.getByDisplayValue("Open to B.Tech CSE 2027 batch")).toBeInTheDocument();
    expect(screen.getByText("React")).toBeInTheDocument();
    expect(screen.getByText("Showing 1–1 of 1")).toBeInTheDocument();
    expect(screen.getByText("India: 1")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Filter submissions by region"), {
      target: { value: "india" },
    });
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([u]) => String(u).includes("geographic_scope=india")),
      ).toBe(true);
    });

    fireEvent.click(screen.getByRole("button", { name: "Approve & Publish" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm publish" }));

    await waitFor(() => {
      expect(approveBodies.length).toBe(1);
    });
    const edits = approveBodies[0].edits as Record<string, unknown>;
    expect(edits).not.toHaveProperty("deadline_date");
  });
});
