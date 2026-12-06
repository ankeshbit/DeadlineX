import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { createApiClient } from "@/lib/apiClient";
import type { AuthClient, AuthSessionUser } from "@/lib/firebase";
import { AppHomePage } from "@/pages/AppHomePage";
import { ApplicationDetailPage } from "@/pages/ApplicationDetailPage";
import { OpportunitiesPage } from "@/pages/OpportunitiesPage";
import { OpportunityDetailPage } from "@/pages/OpportunityDetailPage";
import { SavedOpportunitiesPage } from "@/pages/SavedOpportunitiesPage";
import { TrackerPage } from "@/pages/TrackerPage";
import { AuthProvider } from "@/providers/AuthProvider";
import { ThemeProvider } from "@/providers/ThemeProvider";
import { ToastProvider } from "@/providers/ToastProvider";
import type {
  ApplicationDetailOut,
  MeOut,
  OpportunityCardOut,
  OpportunityDetailOut,
  ProfileOut,
  SavedOpportunityItemOut,
  TrackerSummaryOut,
} from "@/types/api";

function jsonResp(body: unknown, status = 200): Response {
  if (status === 204) {
    return new Response(null, { status: 204 });
  }
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeStubAuth(authenticated = true): AuthClient {
  const user: AuthSessionUser | null = authenticated
    ? {
        uid: "fb-student",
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
    getIdToken: async () => (authenticated ? "tok-student" : null),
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

const CAT_HACKATHONS = {
  id: "11111111-1111-1111-1111-111111111111",
  slug: "hackathons",
  name: "Hackathons",
  sort_order: 1,
  attribute_schema: null,
};

const ME_STUDENT: MeOut = {
  id: "99999999-9999-9999-9999-999999999999",
  email: "student@college.edu.in",
  email_verified: true,
  role: "student",
  status: "active",
  onboarding_completed: true,
  profile: {
    full_name: "Ankesh",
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

const PROFILE_STUDENT: ProfileOut = {
  user_id: ME_STUDENT.id,
  full_name: "Ankesh",
  college: "NIT Surathkal",
  degree: "btech",
  branch: "cse",
  current_year: 3,
  graduation_year: 2027,
  interests: ["AI"],
  preferred_category_ids: [],
  preferred_locations: ["Bengaluru"],
  work_mode_pref: "remote",
  timezone: "Asia/Kolkata",
  profile_version: 2,
  onboarding_step: 4,
  onboarding_completed: true,
  onboarding_completed_at: "2026-12-05T10:00:00Z",
  onboarding_status: {
    is_complete: true,
    completed_required_fields: [
      "full_name",
      "college",
      "degree",
      "branch",
      "current_year",
      "graduation_year",
    ],
    missing_required_fields: [],
    completion_percentage: 100,
    onboarding_step: 4,
    onboarding_completed_at: "2026-12-05T10:00:00Z",
  },
  skills: [],
  updated_at: "2026-12-05T10:00:00Z",
};

const OPP_ID = "22222222-2222-2222-2222-222222222222";
const APP_ID = "33333333-3333-3333-3333-333333333333";

function makeOppCard(isSaved = false): OpportunityCardOut {
  return {
    id: OPP_ID,
    title: "National AI Hackathon 2027",
    organization: "OpenTech Labs",
    category: { id: CAT_HACKATHONS.id, slug: "hackathons", name: "Hackathons" },
    summary: "Build innovative developer tools.",
    deadline_at: "2026-12-25T18:29:59Z",
    deadline_has_time: false,
    days_remaining: 15,
    is_expired: false,
    is_rolling: false,
    location: "Remote",
    work_mode: "remote",
    eligibility_summary: "Open to B.Tech students",
    verification_status: "verified",
    last_verified_at: "2026-12-05T10:00:00Z",
    published_at: "2026-12-05T10:00:00Z",
    skills: [],
    match: {
      status: "eligible",
      eligibility_status: "eligible",
      score: 88,
      match_score: 88,
      summary_reason: "Meets listed criteria",
      missing_info: [],
      is_stale: false,
    },
    is_matched: true,
    is_saved: isSaved,
  };
}

function makeOppDetail(
  isSaved = false,
  myApplicationId: string | null = null,
  myApplicationStatus: ApplicationDetailOut["status"] | null = null,
): OpportunityDetailOut {
  return {
    ...makeOppCard(isSaved),
    description: "Full hackathon rules.",
    eligibility: {},
    opens_at: null,
    compensation_text: "INR 1,00,000 prize",
    attributes: {},
    application_url: "https://example.org/hack-apply",
    source_url: "https://example.org/hack-source",
    link_status: "ok",
    version: 1,
    created_at: "2026-12-05T10:00:00Z",
    updated_at: "2026-12-05T10:00:00Z",
    my_application_id: myApplicationId,
    my_application_status: myApplicationStatus,
  };
}

function makeApplicationDetail(
  status: ApplicationDetailOut["status"] = "preparing",
): ApplicationDetailOut {
  return {
    id: APP_ID,
    opportunity_id: OPP_ID,
    status,
    applied_at: null,
    notes: "Drafting project pitch deck.",
    application_url: "https://my-portal.example.org/submission",
    effective_application_url: "https://my-portal.example.org/submission",
    created_at: "2026-12-06T08:00:00Z",
    updated_at: "2026-12-06T08:00:00Z",
    opportunity: {
      id: OPP_ID,
      title: "National AI Hackathon 2027",
      organization: "OpenTech Labs",
      category: { id: CAT_HACKATHONS.id, slug: "hackathons", name: "Hackathons" },
      deadline_at: "2026-12-25T18:29:59Z",
      deadline_has_time: false,
      days_remaining: 15,
      is_expired: false,
      is_rolling: false,
      location: "Remote",
      work_mode: "remote",
      verification_status: "verified",
      application_url: "https://example.org/hack-apply",
    },
    match: makeOppCard(false).match,
    history: [
      {
        id: "hist-1",
        application_id: APP_ID,
        actor_user_id: ME_STUDENT.id,
        from_status: null,
        to_status: "preparing",
        note: null,
        changed_at: "2026-12-06T08:00:00Z",
      },
    ],
  };
}

function renderWithRouter(
  initialEntries: string[],
  fetchMock: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>,
  authenticated = true,
) {
  const client = createApiClient({
    baseUrl: "http://localhost:8000",
    fetchFn: fetchMock,
    getToken: async () => (authenticated ? "tok-student" : null),
  });

  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ThemeProvider>
        <ToastProvider>
          <AuthProvider authClient={makeStubAuth(authenticated)} client={client}>
            <MemoryRouter initialEntries={initialEntries}>
              <Routes>
                <Route path="/app" element={<AppHomePage />} />
                <Route path="/opportunities" element={<OpportunitiesPage />} />
                <Route path="/opportunities/:id" element={<OpportunityDetailPage />} />
                <Route path="/saved" element={<SavedOpportunitiesPage />} />
                <Route path="/tracker" element={<TrackerPage />} />
                <Route path="/tracker/:id" element={<ApplicationDetailPage />} />
              </Routes>
            </MemoryRouter>
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    </QueryClientProvider>,
  );
}

describe("Saved Opportunities & Application Tracker UI", () => {
  it("supports saving, unsaving, and starting tracking on detail and saved pages", async () => {
    let saved = false;
    let trackedApp: ApplicationDetailOut | null = null;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();

      if (url.endsWith("/v1/auth/sync")) {
        return jsonResp({
          id: ME_STUDENT.id,
          email: ME_STUDENT.email,
          email_verified: true,
          role: "student",
          onboarding_completed: true,
        });
      }
      if (url.endsWith("/v1/me")) return jsonResp(ME_STUDENT);
      if (url.endsWith("/v1/categories")) return jsonResp({ items: [CAT_HACKATHONS] });

      if (url.endsWith(`/v1/me/saved-opportunities/${OPP_ID}`) && method === "POST") {
        saved = true;
        return jsonResp({
          opportunity_id: OPP_ID,
          saved: true,
          saved_at: "2026-12-06T08:00:00Z",
        });
      }
      if (url.endsWith(`/v1/me/saved-opportunities/${OPP_ID}`) && method === "DELETE") {
        saved = false;
        return jsonResp(null, 204);
      }
      if (url.includes("/v1/me/saved-opportunities") && method === "GET") {
        const items: SavedOpportunityItemOut[] = saved
          ? [
              {
                saved_id: "save-1",
                saved_at: "2026-12-06T08:00:00Z",
                opportunity: makeOppCard(true),
              },
            ]
          : [];
        return jsonResp({ items, next_cursor: null });
      }
      if (url.endsWith("/v1/me/applications") && method === "POST") {
        trackedApp = makeApplicationDetail("preparing");
        return jsonResp(trackedApp, 201);
      }
      if (url.endsWith("/v1/me/tracker-summary")) {
        const summary: TrackerSummaryOut = {
          saved_count: saved ? 1 : 0,
          active_applications_count: trackedApp ? 1 : 0,
          total_applications_count: trackedApp ? 1 : 0,
          counts_by_status: trackedApp ? { preparing: 1 } : {},
          upcoming_deadlines: trackedApp ? [trackedApp] : [],
          recently_updated: trackedApp ? [trackedApp] : [],
        };
        return jsonResp(summary);
      }
      if (url.endsWith(`/v1/opportunities/${OPP_ID}/match`)) {
        return jsonResp({
          opportunity_id: OPP_ID,
          eligibility_status: "eligible",
          match_score: 88,
          score: 88,
          summary_reason: "Meets listed criteria",
          reasons: [],
          missing_info: [],
          score_breakdown: {
            algorithm_version: "1.0.0",
            total_score: 88,
            disqualified_by_eligibility: false,
            weights: {},
            components: [],
            matched_skills: [],
            missing_required_skills: [],
            missing_optional_skills: [],
          },
          algorithm_version: "1.0.0",
          profile_version: 2,
          opportunity_version: 1,
          computed_at: "2026-12-05T10:00:00Z",
          is_stale: false,
        });
      }
      if (url.endsWith(`/v1/opportunities/${OPP_ID}`)) {
        return jsonResp(
          makeOppDetail(saved, trackedApp?.id ?? null, trackedApp?.status ?? null),
        );
      }
      return jsonResp({ error: { code: "not_found", message: url } }, 404);
    });

    renderWithRouter([`/opportunities/${OPP_ID}`], fetchMock, true);

    expect(await screen.findByText("National AI Hackathon 2027")).toBeInTheDocument();

    const saveBtn = await screen.findByRole("button", { name: /^Save$/i });
    fireEvent.click(saveBtn);
    expect(await screen.findByRole("button", { name: /^Saved$/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Track Application/i }));
    fireEvent.change(screen.getByLabelText(/Initial status/i), {
      target: { value: "preparing" },
    });
    fireEvent.change(screen.getByLabelText(/Notes/i), {
      target: { value: "Drafting project pitch deck." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Start tracking/i }));

    expect(await screen.findByRole("link", { name: /View in Tracker/i })).toBeInTheDocument();

    // Verify Saved page displays the bookmarked opportunity and unsaves cleanly
    renderWithRouter(["/saved"], fetchMock, true);
    expect(await screen.findByRole("button", { name: /Unsave/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Unsave/i }));
    expect(await screen.findByText(/No saved opportunities/i)).toBeInTheDocument();
  });

  it("supports Save and Track quick actions directly on opportunity feed cards", async () => {
    let saved = false;
    let tracked = false;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();

      if (url.endsWith("/v1/auth/sync")) {
        return jsonResp({
          id: ME_STUDENT.id,
          email: ME_STUDENT.email,
          email_verified: true,
          role: "student",
          onboarding_completed: true,
        });
      }
      if (url.endsWith("/v1/me")) return jsonResp(ME_STUDENT);
      if (url.endsWith("/v1/categories")) return jsonResp({ items: [CAT_HACKATHONS] });
      if (url.endsWith(`/v1/me/saved-opportunities/${OPP_ID}`) && method === "POST") {
        saved = true;
        return jsonResp({ opportunity_id: OPP_ID, saved: true, saved_at: "2026-12-06T08:00:00Z" });
      }
      if (url.endsWith("/v1/me/applications") && method === "POST") {
        tracked = true;
        return jsonResp(makeApplicationDetail("interested"), 201);
      }
      if (url.includes("/v1/opportunities")) {
        return jsonResp({
          items: [
            {
              ...makeOppCard(saved),
              my_application_id: tracked ? APP_ID : null,
              my_application_status: tracked ? "interested" : null,
            },
          ],
          next_cursor: null,
        });
      }
      return jsonResp({ error: { code: "not_found", message: url } }, 404);
    });

    renderWithRouter(["/opportunities"], fetchMock, true);
    expect(await screen.findByText("National AI Hackathon 2027")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Save National AI Hackathon 2027/i }));
    await waitFor(() => expect(saved).toBe(true));

    fireEvent.click(screen.getByRole("button", { name: /Track National AI Hackathon 2027/i }));
    expect(await screen.findByRole("link", { name: /View in Tracker/i })).toBeInTheDocument();
  });

  it("supports Tracker quick status changes, Application Detail edits/history, delete, and Dashboard summary", async () => {
    let app = makeApplicationDetail("preparing");
    let deleted = false;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();

      if (url.endsWith("/v1/auth/sync")) {
        return jsonResp({
          id: ME_STUDENT.id,
          email: ME_STUDENT.email,
          email_verified: true,
          role: "student",
          onboarding_completed: true,
        });
      }
      if (url.endsWith("/v1/me")) return jsonResp(ME_STUDENT);
      if (url.endsWith("/v1/me/profile")) return jsonResp(PROFILE_STUDENT);
      if (url.includes("/v1/me/matches")) return jsonResp({ items: [], next_cursor: null });
      if (url.endsWith("/v1/categories")) return jsonResp({ items: [CAT_HACKATHONS] });

      if (url.endsWith("/v1/me/tracker-summary")) {
        return jsonResp({
          saved_count: 2,
          active_applications_count: deleted ? 0 : 1,
          total_applications_count: deleted ? 0 : 1,
          counts_by_status: deleted ? {} : { [app.status]: 1 },
          upcoming_deadlines: deleted ? [] : [app],
          recently_updated: deleted ? [] : [app],
        } satisfies TrackerSummaryOut);
      }

      if (url.endsWith(`/v1/me/applications/${APP_ID}`) && method === "GET") {
        if (deleted) return jsonResp({ error: { code: "not_found", message: "missing" } }, 404);
        return jsonResp(app);
      }
      if (url.endsWith(`/v1/me/applications/${APP_ID}`) && method === "PATCH") {
        const body = JSON.parse(String(init?.body ?? "{}")) as {
          status?: ApplicationDetailOut["status"];
          transition_note?: string | null;
          notes?: string | null;
        };
        const prevStatus = app.status;
        const nextStatus = body.status ?? app.status;
        app = {
          ...app,
          status: nextStatus,
          notes: body.notes !== undefined ? body.notes : app.notes,
          updated_at: "2026-12-06T09:00:00Z",
          history:
            nextStatus !== prevStatus
              ? [
                  ...app.history,
                  {
                    id: `hist-${app.history.length + 1}`,
                    application_id: APP_ID,
                    actor_user_id: ME_STUDENT.id,
                    from_status: prevStatus,
                    to_status: nextStatus,
                    note: body.transition_note ?? null,
                    changed_at: "2026-12-06T09:00:00Z",
                  },
                ]
              : app.history,
        };
        return jsonResp(app);
      }
      if (url.endsWith(`/v1/me/applications/${APP_ID}`) && method === "DELETE") {
        deleted = true;
        return jsonResp(null, 204);
      }
      if (url.includes("/v1/me/applications") && method === "GET") {
        return jsonResp({ items: deleted ? [] : [app], next_cursor: null });
      }
      return jsonResp({ error: { code: "not_found", message: url } }, 404);
    });

    // 1. Dashboard summary
    renderWithRouter(["/app"], fetchMock, true);
    expect(await screen.findByText(/Upcoming Tracked Deadlines/i)).toBeInTheDocument();
    expect(await screen.findAllByText("National AI Hackathon 2027")).not.toHaveLength(0);

    // 2. Tracker list & inline quick status transition
    renderWithRouter(["/tracker"], fetchMock, true);
    const quickSelect = await screen.findByLabelText(/Status for National AI Hackathon 2027/i);
    fireEvent.change(quickSelect, { target: { value: "applied" } });
    await waitFor(() => expect(app.status).toBe("applied"));

    // 3. Application Detail timeline, form save, and delete
    renderWithRouter([`/tracker/${APP_ID}`], fetchMock, true);
    expect(await screen.findByText(/Preparing -> Applied/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Current status/i), {
      target: { value: "interviewing" },
    });
    fireEvent.change(await screen.findByLabelText(/Transition note/i), {
      target: { value: "Scheduled round 1" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save changes/i }));
    expect(await screen.findByText(/Applied -> Interviewing/i)).toBeInTheDocument();
    expect(await screen.findByText("Scheduled round 1")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Delete application/i }));
    fireEvent.click(screen.getByRole("button", { name: /Confirm delete/i }));
    await waitFor(() => expect(deleted).toBe(true));
  });

  it("preserves anonymous browsing without requiring saved or tracker endpoints", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/v1/categories")) return jsonResp({ items: [CAT_HACKATHONS] });
      if (url.endsWith(`/v1/opportunities/${OPP_ID}`)) {
        return jsonResp(makeOppDetail(false, null, null));
      }
      return jsonResp({ error: { code: "unexpected", message: url } }, 500);
    });

    renderWithRouter([`/opportunities/${OPP_ID}`], fetchMock, false);
    expect(await screen.findByText("National AI Hackathon 2027")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Sign in to save or track/i })).toBeInTheDocument();
  });
});
