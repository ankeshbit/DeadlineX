import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { createApiClient } from "@/lib/apiClient";
import type { AuthClient, AuthSessionUser } from "@/lib/firebase";
import { AdminOpportunitiesPage } from "@/pages/AdminOpportunitiesPage";
import { OpportunitiesPage } from "@/pages/OpportunitiesPage";
import { OpportunityDetailPage } from "@/pages/OpportunityDetailPage";
import { AuthProvider } from "@/providers/AuthProvider";
import { ThemeProvider } from "@/providers/ThemeProvider";
import { ToastProvider } from "@/providers/ToastProvider";
import type {
  AdminOpportunityDetailOut,
  MeOut,
  OpportunityCardOut,
  OpportunityDetailOut,
} from "@/types/api";

function jsonResp(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeStubAuth(role: "student" | "admin"): AuthClient {
  const user: AuthSessionUser = {
    uid: `fb-${role}`,
    email: `${role}@college.edu.in`,
    displayName: role === "admin" ? "Admin User" : "Student User",
    emailVerified: true,
  };
  return {
    onAuthStateChanged(cb) {
      cb(user);
      return () => undefined;
    },
    getIdToken: async () => `tok-${role}`,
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

function makeMe(role: "student" | "admin"): MeOut {
  return {
    id: "00000000-0000-0000-0000-000000000099",
    email: `${role}@college.edu.in`,
    email_verified: true,
    role,
    status: "active",
    onboarding_completed: true,
    profile: {
      full_name: "Test User",
      college: "NIT Surathkal",
      degree: "btech",
      branch: "cse",
      current_year: 3,
      graduation_year: 2027,
      timezone: "Asia/Kolkata",
      onboarding_step: 4,
      onboarding_completed_at: "2026-12-05T10:00:00Z",
    },
  };
}

const CAT_INTERNSHIPS = {
  id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  slug: "internships",
  name: "Internships",
  sort_order: 1,
  attribute_schema: null,
};

function makeAdminOpp(overrides: Partial<AdminOpportunityDetailOut> = {}): AdminOpportunityDetailOut {
  return {
    id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
    title: "Backend Intern 2027",
    organization: "Acme Labs",
    organization_normalized: "acme labs",
    category: { id: CAT_INTERNSHIPS.id, slug: "internships", name: "Internships" },
    summary: "Build FastAPI services.",
    description: "Detailed backend internship description.",
    eligibility_text: "Open to B.Tech CSE",
    eligibility: {},
    opens_at: null,
    deadline_at: "2026-12-20T18:29:59Z",
    deadline_has_time: false,
    is_rolling: false,
    location: "Bengaluru",
    work_mode: "remote",
    compensation_text: "INR 40,000/month",
    attributes: {},
    application_url: "https://example.org/apply",
    source_url: "https://example.org/apply",
    canonical_url: "https://example.org/apply",
    verification_status: "pending_verification",
    confidence_score: null,
    link_status: "unchecked",
    published_at: null,
    last_checked_at: null,
    archived_at: null,
    duplicate_of_id: null,
    version: 1,
    created_by: null,
    updated_by: null,
    created_at: "2026-12-05T10:00:00Z",
    updated_at: "2026-12-05T10:00:00Z",
    skills: [],
    verifications: [
      {
        id: "cccccccc-cccc-cccc-cccc-cccccccccccc",
        actor_user_id: null,
        action: "created",
        from_status: null,
        to_status: "pending_verification",
        changes: null,
        reason: null,
        created_at: "2026-12-05T10:00:00Z",
      },
    ],
    ...overrides,
  };
}

describe("Opportunities student feed and Admin publishing UI", () => {
  it("supports admin create, edit, and approve flow", async () => {
    let storedOpp = makeAdminOpp();
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();

      if (url.endsWith("/v1/auth/sync")) {
        return jsonResp({
          id: "00000000-0000-0000-0000-000000000099",
          email: "admin@college.edu.in",
          email_verified: true,
          role: "admin",
          onboarding_completed: true,
        });
      }
      if (url.endsWith("/v1/me")) return jsonResp(makeMe("admin"));
      if (url.endsWith("/v1/categories")) return jsonResp({ items: [CAT_INTERNSHIPS] });
      if (url.includes("/v1/skills")) return jsonResp({ items: [], total: 0, limit: 12, offset: 0 });
      if (url.includes("/v1/admin/opportunities/") && url.endsWith("/approve") && method === "POST") {
        storedOpp = {
          ...storedOpp,
          verification_status: "verified",
          published_at: "2026-12-05T12:00:00Z",
          version: storedOpp.version + 1,
        };
        return jsonResp(storedOpp);
      }
      if (url.includes("/v1/admin/opportunities/") && method === "GET") {
        return jsonResp(storedOpp);
      }
      if (url.includes("/v1/admin/opportunities") && method === "GET") {
        return jsonResp({ items: [storedOpp], total: 1, limit: 50, offset: 0 });
      }
      if (url.endsWith("/v1/admin/opportunities") && method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}")) as { title: string; organization: string };
        storedOpp = makeAdminOpp({ title: body.title, organization: body.organization });
        return jsonResp(storedOpp, 201);
      }
      return jsonResp({ error: { code: "not_found", message: url } }, 404);
    });

    const client = createApiClient({
      baseUrl: "http://localhost:8000",
      fetchFn: fetchMock,
      getToken: async () => "tok-admin",
    });

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider authClient={makeStubAuth("admin")} client={client}>
              <MemoryRouter initialEntries={["/admin"]}>
                <Routes>
                  <Route path="/admin" element={<AdminOpportunitiesPage />} />
                </Routes>
              </MemoryRouter>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Backend Intern 2027")).toBeInTheDocument();

    // Open create form, create opportunity, then approve it.
    fireEvent.click(screen.getByRole("button", { name: /New opportunity/i }));
    fireEvent.change(screen.getByLabelText(/Title/i), { target: { value: "Cloud Intern 2027" } });
    fireEvent.change(screen.getByLabelText(/Organization/i), { target: { value: "Nimbus Labs" } });
    fireEvent.change(screen.getByLabelText(/Application URL/i), {
      target: { value: "https://example.org/nimbus" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create opportunity" }));

    await waitFor(() => {
      const postCall = fetchMock.mock.calls.find(
        ([url, init]) => String(url).endsWith("/v1/admin/opportunities") && init?.method === "POST",
      );
      expect(postCall).toBeDefined();
    });

    const approveBtn = await screen.findByRole("button", { name: /Approve & Publish/i });
    fireEvent.click(approveBtn);

    await waitFor(() => {
      const approveCall = fetchMock.mock.calls.find(([url]) => String(url).endsWith("/approve"));
      expect(approveCall).toBeDefined();
    });
  });

  it("renders student feed with cursor load-more and opportunity detail page", async () => {
    const page1Card = {
      id: "dddddddd-dddd-dddd-dddd-dddddddddddd",
      title: "Verified Hackathon 2027",
      organization: "OpenDev",
      category: { id: CAT_INTERNSHIPS.id, slug: "hackathons", name: "Hackathons" },
      summary: "48h coding event.",
      deadline_at: "2026-12-20T18:29:59Z",
      deadline_has_time: false,
      days_remaining: 15,
      is_expired: false,
      is_rolling: false,
      location: "Bengaluru",
      work_mode: "remote" as const,
      eligibility_summary: "All college students",
      verification_status: "verified" as const,
      last_verified_at: "2026-12-05T10:00:00Z",
      published_at: "2026-12-05T10:00:00Z",
      skills: [],
      match: null,
      is_saved: false,
    };
    const detailData: OpportunityDetailOut = {
      ...page1Card,
      description: "Full hackathon rules and timeline.",
      eligibility: {},
      opens_at: null,
      compensation_text: "INR 1,00,000 prize pool",
      attributes: {},
      application_url: "https://example.org/hack/apply",
      source_url: "https://example.org/hack",
      source_name: "Official Hackathons Feed",
      last_checked_at: "2026-12-05T11:00:00Z",
      link_status: "ok",
      version: 1,
      created_at: "2026-12-05T10:00:00Z",
      updated_at: "2026-12-05T10:00:00Z",
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/v1/auth/sync")) {
        return jsonResp({
          id: "00000000-0000-0000-0000-000000000099",
          email: "student@college.edu.in",
          email_verified: true,
          role: "student",
          onboarding_completed: true,
        });
      }
      if (url.endsWith("/v1/me")) return jsonResp(makeMe("student"));
      if (url.endsWith("/v1/categories")) return jsonResp({ items: [CAT_INTERNSHIPS] });
      if (url.endsWith(`/v1/opportunities/${page1Card.id}/match`)) {
        return jsonResp({
          opportunity_id: page1Card.id,
          eligibility_status: "eligible",
          match_score: 85,
          score: 85,
          summary_reason: "Listing is marked open to all college students.",
          reasons: [
            {
              criterion: "open_to_all",
              result: "pass",
              text: "Listing is marked open to all college students.",
            },
          ],
          missing_info: [],
          score_breakdown: {
            algorithm_version: "1.0.0",
            total_score: 85,
            disqualified_by_eligibility: false,
            weights: {
              skills: 40,
              academic_relevance: 25,
              category_preference: 15,
              location_work_mode: 10,
              completeness_freshness: 10,
            },
            components: [
              {
                key: "skills",
                label: "Skills match",
                score: 0,
                max_score: 40,
                explanation: "No skills listed.",
              },
            ],
            matched_skills: [],
            missing_required_skills: [],
            missing_optional_skills: [],
          },
          algorithm_version: "1.0.0",
          profile_version: 1,
          opportunity_version: 1,
          computed_at: "2026-12-05T10:00:00Z",
          is_stale: false,
        });
      }
      if (url.includes(`/v1/opportunities/${page1Card.id}`)) return jsonResp(detailData);
      if (url.includes("cursor=cur-2")) {
        return jsonResp({
          items: [{ ...page1Card, id: "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee", title: "Page 2 Opp" }],
          next_cursor: null,
        });
      }
      if (url.includes("/v1/opportunities")) {
        return jsonResp({ items: [page1Card], next_cursor: "cur-2" });
      }
      return jsonResp({ error: { code: "not_found", message: url } }, 404);
    });

    const client = createApiClient({
      baseUrl: "http://localhost:8000",
      fetchFn: fetchMock,
      getToken: async () => "tok-student",
    });

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider authClient={makeStubAuth("student")} client={client}>
              <MemoryRouter initialEntries={["/opportunities"]}>
                <Routes>
                  <Route path="/opportunities" element={<OpportunitiesPage />} />
                  <Route path="/opportunities/:id" element={<OpportunityDetailPage />} />
                </Routes>
              </MemoryRouter>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Verified Hackathon 2027")).toBeInTheDocument();
    expect(screen.getByText(/20 Dec 2026 \(EOD IST\)/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    expect(await screen.findByText("Page 2 Opp")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("link", { name: "Verified Hackathon 2027" }));
    expect(await screen.findByText("Full hackathon rules and timeline.")).toBeInTheDocument();
    expect(screen.getByText("Official Hackathons Feed")).toBeInTheDocument();
    const applyLink = screen.getByRole("link", { name: /Apply on official site/i });
    expect(applyLink).toHaveAttribute("rel", "noopener noreferrer nofollow ugc");
  });

  it("omits unmodified deadline_date when saving unrelated admin edits on exact-time opportunities", async () => {
    const exactOpp = makeAdminOpp({
      deadline_at: "2026-12-20T12:30:00Z",
      deadline_has_time: true,
    });
    const patchBodies: Array<Record<string, unknown>> = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.endsWith("/v1/auth/sync")) {
        return jsonResp({
          id: "00000000-0000-0000-0000-000000000099",
          email: "admin@college.edu.in",
          email_verified: true,
          role: "admin",
          onboarding_completed: true,
        });
      }
      if (url.endsWith("/v1/me")) return jsonResp(makeMe("admin"));
      if (url.endsWith("/v1/categories")) return jsonResp({ items: [CAT_INTERNSHIPS] });
      if (url.includes("/v1/skills")) return jsonResp({ items: [], total: 0, limit: 12, offset: 0 });
      if (url.includes(`/v1/admin/opportunities/${exactOpp.id}`) && method === "PATCH") {
        patchBodies.push(JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>);
        return jsonResp({ ...exactOpp, version: exactOpp.version + 1 });
      }
      if (url.includes(`/v1/admin/opportunities/${exactOpp.id}`) && method === "GET") {
        return jsonResp(exactOpp);
      }
      if (url.includes("/v1/admin/opportunities") && method === "GET") {
        return jsonResp({ items: [exactOpp], total: 1, limit: 50, offset: 0 });
      }
      return jsonResp({ error: { code: "not_found", message: url } }, 404);
    });

    const client = createApiClient({
      baseUrl: "http://localhost:8000",
      fetchFn: fetchMock,
      getToken: async () => "tok-admin",
    });

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider authClient={makeStubAuth("admin")} client={client}>
              <MemoryRouter initialEntries={["/admin"]}>
                <Routes>
                  <Route path="/admin" element={<AdminOpportunitiesPage />} />
                </Routes>
              </MemoryRouter>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    );

    fireEvent.click(await screen.findByRole("button", { name: /Inspect & Edit/i }));
    const summaryInput = await screen.findByLabelText(/Short summary/i);
    fireEvent.change(summaryInput, { target: { value: "Updated backend summary only" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => {
      expect(patchBodies.length).toBe(1);
    });
    expect(patchBodies[0]).not.toHaveProperty("deadline_date");
    expect(patchBodies[0].summary).toBe("Updated backend summary only");
  });

  it("filters opportunities by location and skill and resets filters cleanly", async () => {
    const requestedUrls: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      requestedUrls.push(url);
      if (url.endsWith("/v1/auth/sync")) {
        return jsonResp({
          id: "00000000-0000-0000-0000-000000000099",
          email: "student@college.edu.in",
          email_verified: true,
          role: "student",
          onboarding_completed: true,
        });
      }
      if (url.endsWith("/v1/me")) return jsonResp(makeMe("student"));
      if (url.endsWith("/v1/categories")) return jsonResp({ items: [CAT_INTERNSHIPS] });
      if (url.endsWith("/v1/filters/meta")) {
        return jsonResp({
          categories: [{ id: CAT_INTERNSHIPS.id, slug: "internships", name: "Internships", count: 2 }],
          work_modes: [{ work_mode: "onsite", count: 2 }],
          top_skills: [
            { id: "99999999-9999-9999-9999-999999999999", slug: "python", name: "Python", count: 2 },
          ],
        });
      }
      if (url.includes("/v1/opportunities")) {
        return jsonResp({ items: [], next_cursor: null });
      }
      return jsonResp({ error: { code: "not_found", message: url } }, 404);
    });

    const client = createApiClient({
      baseUrl: "http://localhost:8000",
      fetchFn: fetchMock,
      getToken: async () => "tok-student",
    });

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider authClient={makeStubAuth("student")} client={client}>
              <MemoryRouter initialEntries={["/opportunities"]}>
                <Routes>
                  <Route path="/opportunities" element={<OpportunitiesPage />} />
                </Routes>
              </MemoryRouter>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    );

    expect(await screen.findByText("No verified opportunities published yet")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Filter by location"), {
      target: { value: "Bengaluru" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    expect(await screen.findByText("No matching opportunities")).toBeInTheDocument();

    await waitFor(() => {
      expect(requestedUrls.some((u) => u.includes("location=Bengaluru"))).toBe(true);
    });

    const skillOption = await screen.findByRole("option", { name: "Python (2)" });
    expect(skillOption).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Filter by skill"), { target: { value: "python" } });

    await waitFor(() => {
      expect(requestedUrls.some((u) => u.includes("skill=python"))).toBe(true);
    });

    fireEvent.change(screen.getByLabelText("Filter by region"), {
      target: { value: "india" },
    });
    await waitFor(() => {
      expect(requestedUrls.some((u) => u.includes("geographic_scope=india"))).toBe(true);
    });

    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect((screen.getByLabelText("Filter by location") as HTMLInputElement).value).toBe("");
    expect((screen.getByLabelText("Filter by skill") as HTMLSelectElement).value).toBe("");
    expect((screen.getByLabelText("Filter by region") as HTMLSelectElement).value).toBe("");
  });

  it("displays honest 'Not announced', 'Rolling', and 'Eligibility information unavailable' labels on student pages", async () => {
    const unknownCard: OpportunityCardOut = {
      id: "ffffffff-ffff-ffff-ffff-ffffffffffff",
      title: "SWE Intern — Unknown Deadline",
      organization: "Honest Org",
      category: CAT_INTERNSHIPS,
      summary: "Transparent metadata card.",
      deadline_at: null,
      deadline_has_time: false,
      days_remaining: null,
      is_expired: false,
      is_rolling: false,
      location: null,
      country: "India",
      geographic_scope: "india",
      work_mode: null,
      eligibility_summary: null,
      verification_status: "verified",
      last_verified_at: "2026-12-05T10:00:00Z",
      published_at: "2026-12-05T10:00:00Z",
      skills: [],
      match: null,
      is_matched: false,
      is_saved: false,
    };
    const detailUnknown: OpportunityDetailOut = {
      ...unknownCard,
      description: "Official role without announced closing date.",
      eligibility: {},
      opens_at: null,
      compensation_text: null,
      attributes: {},
      application_url: "https://example.org/apply-honest",
      source_url: "https://example.org/src-honest",
      source_name: "Official Org Careers",
      last_checked_at: null,
      link_status: "unchecked",
      version: 1,
      created_at: "2026-12-05T10:00:00Z",
      updated_at: "2026-12-05T10:00:00Z",
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/v1/auth/sync")) {
        return jsonResp({
          id: "00000000-0000-0000-0000-000000000099",
          email: "student@college.edu.in",
          email_verified: true,
          role: "student",
          onboarding_completed: true,
        });
      }
      if (url.endsWith("/v1/me")) return jsonResp(makeMe("student"));
      if (url.endsWith("/v1/categories")) return jsonResp({ items: [CAT_INTERNSHIPS] });
      if (url.endsWith("/v1/filters/meta")) {
        return jsonResp({ categories: [], work_modes: [], top_skills: [] });
      }
      if (url.includes(`/v1/me/matches/${unknownCard.id}`)) {
        return jsonResp({
          opportunity_id: unknownCard.id,
          eligibility_status: "unknown",
          match_score: 25,
          score: 25,
          summary_reason: "Eligibility requirements are not specified in structured form.",
          reasons: [
            {
              criterion: "eligibility_data",
              result: "unknown",
              text: "Eligibility requirements are not specified in structured form — check the official page.",
            },
          ],
          missing_info: [
            {
              source: "opportunity",
              field: "eligibility",
              message: "Listing has no structured degree, branch, or year criteria.",
            },
          ],
          score_breakdown: {
            algorithm_version: "1.0.0",
            total_score: 25,
            disqualified_by_eligibility: false,
            weights: {
              skills: 40,
              academic_relevance: 25,
              category_preference: 15,
              location_work_mode: 10,
              completeness_freshness: 10,
            },
            components: [],
            matched_skills: [],
            missing_required_skills: [],
            missing_optional_skills: [],
          },
          algorithm_version: "1.0.0",
          profile_version: 1,
          opportunity_version: 1,
          computed_at: "2026-12-05T10:00:00Z",
          is_stale: false,
        });
      }
      if (url.includes(`/v1/opportunities/${unknownCard.id}`)) return jsonResp(detailUnknown);
      if (url.includes("/v1/opportunities")) {
        return jsonResp({ items: [unknownCard], next_cursor: null });
      }
      return jsonResp({ error: { code: "not_found", message: url } }, 404);
    });

    const client = createApiClient({
      baseUrl: "http://localhost:8000",
      fetchFn: fetchMock,
      getToken: async () => "tok-student",
    });

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider authClient={makeStubAuth("student")} client={client}>
              <MemoryRouter initialEntries={["/opportunities"]}>
                <Routes>
                  <Route path="/opportunities" element={<OpportunitiesPage />} />
                  <Route path="/opportunities/:id" element={<OpportunityDetailPage />} />
                </Routes>
              </MemoryRouter>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    );

    expect(await screen.findByText("SWE Intern — Unknown Deadline")).toBeInTheDocument();
    expect(screen.getByText(/Deadline:\s*Not announced/i)).toBeInTheDocument();
    expect(screen.getByText("Eligibility information unavailable")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("link", { name: "SWE Intern — Unknown Deadline" }));
    expect(await screen.findByText(/Official role without announced closing date/i)).toBeInTheDocument();
    expect(screen.getByText("Not announced")).toBeInTheDocument();
    expect(screen.getByText(/Link not independently verified/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Eligibility information unavailable — confirm criteria/i),
    ).toBeInTheDocument();
  });

  it("explains honestly when no verified opportunities are published yet", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/v1/auth/sync")) {
        return jsonResp({
          id: "00000000-0000-0000-0000-000000000099",
          email: "student@college.edu.in",
          email_verified: true,
          role: "student",
          onboarding_completed: true,
        });
      }
      if (url.endsWith("/v1/me")) return jsonResp(makeMe("student"));
      if (url.endsWith("/v1/categories")) return jsonResp({ items: [CAT_INTERNSHIPS] });
      if (url.endsWith("/v1/filters/meta")) {
        return jsonResp({ categories: [], work_modes: [], top_skills: [] });
      }
      if (url.includes("/v1/opportunities")) {
        return jsonResp({ items: [], next_cursor: null });
      }
      return jsonResp({ error: { code: "not_found", message: url } }, 404);
    });

    const client = createApiClient({
      baseUrl: "http://localhost:8000",
      fetchFn: fetchMock,
      getToken: async () => "tok-student",
    });

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider authClient={makeStubAuth("student")} client={client}>
              <MemoryRouter initialEntries={["/opportunities"]}>
                <Routes>
                  <Route path="/opportunities" element={<OpportunitiesPage />} />
                </Routes>
              </MemoryRouter>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    );

    expect(
      await screen.findByText("No verified opportunities published yet"),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Clear filters" })).not.toBeInTheDocument();
  });
});
