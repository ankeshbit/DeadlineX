import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { createApiClient } from "@/lib/apiClient";
import type { AuthClient, AuthSessionUser } from "@/lib/firebase";
import { OpportunitiesPage } from "@/pages/OpportunitiesPage";
import { OpportunityDetailPage } from "@/pages/OpportunityDetailPage";
import { AuthProvider } from "@/providers/AuthProvider";
import { ThemeProvider } from "@/providers/ThemeProvider";
import { ToastProvider } from "@/providers/ToastProvider";
import type { MatchResultOut, MeOut, OpportunityCardOut, OpportunityDetailOut } from "@/types/api";

function jsonResp(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeAuth(signedIn: boolean): AuthClient {
  const user: AuthSessionUser | null = signedIn
    ? {
        uid: "fb-student-match",
        email: "student@college.edu.in",
        displayName: "Student User",
        emailVerified: true,
      }
    : null;
  return {
    onAuthStateChanged(cb) {
      cb(user);
      return () => undefined;
    },
    getIdToken: async () => (signedIn ? "tok-student" : null),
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

const ME_STUDENT: MeOut = {
  id: "00000000-0000-0000-0000-000000000099",
  email: "student@college.edu.in",
  email_verified: true,
  role: "student",
  status: "active",
  onboarding_completed: true,
  profile: {
    full_name: "Aarav",
    college: "NITK",
    degree: "btech",
    branch: "cse",
    current_year: 3,
    graduation_year: 2027,
    timezone: "Asia/Kolkata",
    onboarding_step: 4,
    onboarding_completed_at: "2026-12-05T10:00:00Z",
  },
};

const CAT = {
  id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  slug: "internships",
  name: "Internships",
  sort_order: 1,
  attribute_schema: null,
};

function makeCards(): OpportunityCardOut[] {
  return [
    {
      id: "11111111-1111-1111-1111-111111111111",
      title: "Backend Python Intern",
      organization: "Acme Cloud",
      category: { id: CAT.id, slug: CAT.slug, name: CAT.name },
      summary: "Build FastAPI APIs.",
      deadline_at: "2026-12-25T18:29:59Z",
      deadline_has_time: false,
      days_remaining: 19,
      is_expired: false,
      is_rolling: false,
      location: "Bengaluru",
      work_mode: "remote",
      eligibility_summary: "B.Tech CSE/IT",
      verification_status: "verified",
      last_verified_at: "2026-12-05T10:00:00Z",
      published_at: "2026-12-05T10:00:00Z",
      skills: [{ id: "s1", name: "Python", slug: "python", is_required: true }],
      match: {
        status: "eligible",
        eligibility_status: "eligible",
        score: 88,
        match_score: 88,
        summary_reason: "Open to BTECH — matches your BTECH degree.",
        missing_info: [],
        is_stale: false,
      },
      is_matched: true,
      is_saved: false,
    },
    {
      id: "22222222-2222-2222-2222-222222222222",
      title: "Merit Research Grant",
      organization: "National Foundation",
      category: { id: CAT.id, slug: CAT.slug, name: CAT.name },
      summary: "Research grant with CGPA check.",
      deadline_at: "2026-12-28T18:29:59Z",
      deadline_has_time: false,
      days_remaining: 22,
      is_expired: false,
      is_rolling: false,
      location: "Delhi",
      work_mode: "hybrid",
      eligibility_summary: "Min CGPA 8.0",
      verification_status: "verified",
      last_verified_at: "2026-12-05T10:00:00Z",
      published_at: "2026-12-05T10:00:00Z",
      skills: [],
      match: {
        status: "possibly_eligible",
        eligibility_status: "possibly_eligible",
        score: 62,
        match_score: 62,
        summary_reason: "Listing includes minimum CGPA (8.0) — confirm manually.",
        missing_info: [
          {
            source: "profile",
            field: "skills",
            message: "Add skills to your profile to improve skill match accuracy.",
          },
        ],
        is_stale: true,
      },
      is_matched: true,
      is_saved: false,
    },
    {
      id: "33333333-3333-3333-3333-333333333333",
      title: "ECE Embedded Intern",
      organization: "Silicon Corp",
      category: { id: CAT.id, slug: CAT.slug, name: CAT.name },
      summary: "Embedded systems.",
      deadline_at: "2026-12-30T18:29:59Z",
      deadline_has_time: false,
      days_remaining: 24,
      is_expired: false,
      is_rolling: false,
      location: "Bengaluru",
      work_mode: "remote",
      eligibility_summary: "Open to ECE only",
      verification_status: "verified",
      last_verified_at: "2026-12-05T10:00:00Z",
      published_at: "2026-12-05T10:00:00Z",
      skills: [{ id: "s1", name: "Python", slug: "python", is_required: true }],
      match: {
        status: "not_eligible",
        eligibility_status: "not_eligible",
        score: 75,
        match_score: 75,
        summary_reason: "Restricted to ECE, whereas your branch is CSE.",
        missing_info: [],
        is_stale: false,
      },
      is_matched: true,
      is_saved: false,
    },
  ];
}

function renderWithRouter(initialEntry: string, signedIn: boolean, fetchMock: typeof fetch) {
  const client = createApiClient({
    baseUrl: "http://localhost:8000",
    fetchFn: fetchMock,
    getToken: async () => (signedIn ? "tok-student" : null),
  });
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ThemeProvider>
        <ToastProvider>
          <AuthProvider authClient={makeAuth(signedIn)} client={client}>
            <MemoryRouter initialEntries={[initialEntry]}>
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
}

describe("P1-07 Eligibility Matching UI", () => {
  it("renders match percentages, eligibility badges, filters, sort, stale warning, and refresh states", async () => {
    const cards = makeCards();
    let refreshCount = 0;

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = new URL(String(input));
      const method = (init?.method ?? "GET").toUpperCase();

      if (url.pathname === "/v1/auth/sync") {
        return jsonResp({
          id: ME_STUDENT.id,
          email: ME_STUDENT.email,
          email_verified: true,
          role: "student",
          onboarding_completed: true,
        });
      }
      if (url.pathname === "/v1/me") return jsonResp(ME_STUDENT);
      if (url.pathname === "/v1/categories") return jsonResp({ items: [CAT] });
      if (url.pathname === "/v1/me/matches/refresh" && method === "POST") {
        refreshCount += 1;
        if (refreshCount === 2) {
          return jsonResp(
            {
              error: {
                code: "rate_limited",
                message: "Too many refresh requests. Please retry after 45 seconds.",
              },
            },
            429,
          );
        }
        return jsonResp({
          evaluated_count: 3,
          eligible_count: 1,
          possibly_eligible_count: 1,
          not_eligible_count: 1,
          unknown_count: 0,
          removed_stale_count: 0,
          profile_version: 2,
          algorithm_version: "1.0.0",
          refreshed_at: "2026-12-06T10:00:00Z",
        });
      }
      if (url.pathname === "/v1/opportunities") {
        const eligFilters = url.searchParams.getAll("eligibility");
        const minScoreParam = url.searchParams.get("min_score");
        const filtered = cards.filter((card) => {
          const st = card.match?.eligibility_status ?? "";
          if (eligFilters.length > 0 && !eligFilters.includes(st)) return false;
          if (minScoreParam && (card.match?.match_score ?? 0) < Number(minScoreParam)) return false;
          return true;
        });
        return jsonResp({ items: filtered, next_cursor: null });
      }
      return jsonResp({ error: { code: "not_found", message: url.pathname } }, 404);
    });

    renderWithRouter("/opportunities", true, fetchMock);

    // Default relevance sort, badges, percentages, missing profile warning, and stale banner render
    expect(
      await screen.findByText("Backend Python Intern", {}, { timeout: 3000 }),
    ).toBeInTheDocument();
    expect(screen.getByText("88% match")).toBeInTheDocument();
    expect(screen.getByText("62% match")).toBeInTheDocument();
    expect(screen.getByText("Preference score 75%")).toBeInTheDocument();
    expect(screen.getByText("Meets listed requirements")).toBeInTheDocument();
    expect(screen.getAllByText("Possibly eligible").length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText("Not eligible").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/Your profile or listing eligibility details changed/i)).toBeInTheDocument();

    // Verify relevance sort was requested for authenticated student
    await waitFor(() => {
      const feedCalls = fetchMock.mock.calls.filter(([u]) => String(u).includes("/v1/opportunities?"));
      expect(feedCalls.some(([u]) => String(u).includes("sort=relevance"))).toBe(true);
    });

    // Eligibility checkbox filter narrows feed to Eligible only
    fireEvent.click(screen.getByLabelText("Filter eligibility Eligible"));
    await waitFor(() => {
      expect(screen.getByText("Backend Python Intern")).toBeInTheDocument();
      expect(screen.queryByText("ECE Embedded Intern")).not.toBeInTheDocument();
    });

    // Trigger refresh success, then rate-limit error banner
    fireEvent.click(screen.getByRole("button", { name: /Refresh matches/i }));
    expect(await screen.findByText(/Matches updated/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Refresh matches/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Too many refresh requests/i);
  });

  it("renders full match breakdown and skill/academic reasons on OpportunityDetailPage", async () => {
    const opp = makeCards()[0];
    const detail: OpportunityDetailOut = {
      ...opp,
      description: "Full backend role details.",
      eligibility: { allowed_degrees: ["btech"], allowed_branches: ["cse"] },
      opens_at: null,
      compensation_text: "INR 40,000/month",
      attributes: {},
      application_url: "https://example.org/apply",
      source_url: "https://example.org/src",
      link_status: "ok",
      version: 1,
      created_at: "2026-12-05T10:00:00Z",
      updated_at: "2026-12-05T10:00:00Z",
    };
    const matchOut: MatchResultOut = {
      opportunity_id: opp.id,
      eligibility_status: "eligible",
      match_score: 88,
      score: 88,
      summary_reason: "Open to BTECH — matches your BTECH degree.",
      reasons: [
        { criterion: "degree", result: "pass", text: "Open to BTECH — matches your BTECH degree." },
        { criterion: "branch", result: "pass", text: "Open to CSE — matches your CSE branch." },
      ],
      missing_info: [
        { source: "profile", field: "skills", message: "Add Docker skill if known." },
      ],
      score_breakdown: {
        algorithm_version: "1.0.0",
        total_score: 88,
        disqualified_by_eligibility: false,
        weights: {
          skills: 40,
          academic_relevance: 25,
          category_preference: 15,
          location_work_mode: 10,
          completeness_freshness: 10,
        },
        components: [
          { key: "skills", label: "Skills match", score: 32, max_score: 40, explanation: "Matched 1/1 required." },
          {
            key: "academic_relevance",
            label: "Academic & profile relevance",
            score: 25,
            max_score: 25,
            explanation: "Academic 15/15; Interests 10/10.",
          },
          { key: "category_preference", label: "Category preference", score: 15, max_score: 15, explanation: "Preferred category." },
          { key: "location_work_mode", label: "Location & work-mode preference", score: 10, max_score: 10, explanation: "Remote match." },
          { key: "completeness_freshness", label: "Opportunity completeness & freshness", score: 6, max_score: 10, explanation: "Complete & recent." },
        ],
        matched_skills: ["Python"],
        missing_required_skills: [],
        missing_optional_skills: ["Docker"],
      },
      algorithm_version: "1.0.0",
      profile_version: 1,
      opportunity_version: 1,
      computed_at: "2026-12-06T10:00:00Z",
      is_stale: false,
    };

    const fetchMock = vi.fn<typeof fetch>(async (input) => {
      const url = new URL(String(input));
      if (url.pathname === "/v1/auth/sync") {
        return jsonResp({
          id: ME_STUDENT.id,
          email: ME_STUDENT.email,
          email_verified: true,
          role: "student",
          onboarding_completed: true,
        });
      }
      if (url.pathname === "/v1/me") return jsonResp(ME_STUDENT);
      if (url.pathname === `/v1/opportunities/${opp.id}`) return jsonResp(detail);
      if (url.pathname === `/v1/opportunities/${opp.id}/match`) return jsonResp(matchOut);
      return jsonResp({ error: { code: "not_found", message: url.pathname } }, 404);
    });

    renderWithRouter(`/opportunities/${opp.id}`, true, fetchMock);

    expect(await screen.findByText("Your Eligibility & Match Explanation")).toBeInTheDocument();
    expect(screen.getByText("88% match score")).toBeInTheDocument();
    expect(screen.getByText("Open to BTECH — matches your BTECH degree.")).toBeInTheDocument();
    expect(screen.getByText("Matched Skills")).toBeInTheDocument();
    expect(screen.getByText("Docker (Optional)")).toBeInTheDocument();
    expect(screen.getByText("32 / 40")).toBeInTheDocument();
    expect(screen.getByText("Add Docker skill if known.")).toBeInTheDocument();
  });

  it("keeps anonymous browsing functional on Discovery and Detail pages without personalized API errors", async () => {
    const anonCard: OpportunityCardOut = {
      ...makeCards()[0],
      match: null,
      is_matched: false,
    };
    const detail: OpportunityDetailOut = {
      ...anonCard,
      description: "Public detail visible anonymously.",
      eligibility: {},
      opens_at: null,
      compensation_text: null,
      attributes: {},
      application_url: "https://example.org/apply",
      source_url: "https://example.org/src",
      link_status: "ok",
      version: 1,
      created_at: "2026-12-05T10:00:00Z",
      updated_at: "2026-12-05T10:00:00Z",
    };

    const fetchMock = vi.fn<typeof fetch>(async (input) => {
      const url = new URL(String(input));
      if (url.pathname === "/v1/categories") return jsonResp({ items: [CAT] });
      if (url.pathname === "/v1/opportunities") {
        return jsonResp({ items: [anonCard], next_cursor: null });
      }
      if (url.pathname === `/v1/opportunities/${anonCard.id}`) return jsonResp(detail);
      return jsonResp({ error: { code: "unauthorized", message: "unexpected auth call" } }, 401);
    });

    renderWithRouter("/opportunities", false, fetchMock);
    expect(await screen.findByText("Backend Python Intern")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Refresh matches/i })).not.toBeInTheDocument();
    expect(screen.queryByText(/Best match \(Relevance\)/i)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("link", { name: "Backend Python Intern" }));
    expect(await screen.findByText("Public detail visible anonymously.")).toBeInTheDocument();
    expect(screen.getByText("Check your eligibility")).toBeInTheDocument();
  });
});
