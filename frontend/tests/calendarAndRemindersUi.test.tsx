import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { createApiClient } from "@/lib/apiClient";
import type { AuthClient, AuthSessionUser } from "@/lib/firebase";
import { AppHomePage } from "@/pages/AppHomePage";
import { CalendarPage } from "@/pages/CalendarPage";
import { RemindersPage } from "@/pages/RemindersPage";
import { AuthProvider } from "@/providers/AuthProvider";
import { ThemeProvider } from "@/providers/ThemeProvider";
import { ToastProvider } from "@/providers/ToastProvider";
import type {
  CalendarResponseOut,
  DeadlineItemOut,
  MeOut,
  NotificationListOut,
  ReminderOut,
  ReminderPreferencesOut,
  TrackerSummaryOut,
  UpcomingDeadlinesSummaryOut,
} from "@/types/api";

function jsonResp(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeStubStudentAuth(): AuthClient {
  const user: AuthSessionUser = {
    uid: "fb-student-p110",
    email: "student@college.edu.in",
    displayName: "Student User",
    emailVerified: true,
  };
  return {
    onAuthStateChanged(cb) {
      cb(user);
      return () => undefined;
    },
    getIdToken: async () => "tok-student",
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

const STUDENT_ME: MeOut = {
  id: "00000000-0000-0000-0000-000000000099",
  email: "student@college.edu.in",
  email_verified: true,
  role: "student",
  status: "active",
  onboarding_completed: true,
  profile: {
    full_name: "Aarav Sharma",
    college: "NIT Surathkal",
    degree: "btech",
    branch: "cse",
    current_year: 3,
    graduation_year: 2027,
    timezone: "Asia/Tokyo",
    onboarding_step: 4,
    onboarding_completed_at: "2026-12-05T10:00:00Z",
  },
};

const CAT_INTERN = {
  id: "11111111-1111-1111-1111-111111111111",
  slug: "internships",
  name: "Internships",
  attribute_schema: null,
  sort_order: 1,
};

const CAT_HACK = {
  id: "22222222-2222-2222-2222-222222222222",
  slug: "hackathons",
  name: "Hackathons",
  attribute_schema: null,
  sort_order: 2,
};

function renderPage(fetchFn: typeof fetch, initialPath: string) {
  const client = createApiClient({
    baseUrl: "http://localhost:8000",
    fetchFn,
    getToken: async () => "tok-student",
  });
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <ThemeProvider>
        <ToastProvider>
          <AuthProvider authClient={makeStubStudentAuth()} client={client}>
            <MemoryRouter initialEntries={[initialPath]}>
              <Routes>
                <Route path="/app" element={<AppHomePage />} />
                <Route path="/calendar" element={<CalendarPage />} />
                <Route path="/reminders" element={<RemindersPage />} />
              </Routes>
            </MemoryRouter>
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    </QueryClientProvider>,
  );
}

const DATE_ONLY_ITEM: DeadlineItemOut = {
  opportunity_id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  title: "Summer Cloud Internship",
  organization: "Nimbus Systems",
  category: CAT_INTERN,
  deadline_at: "2026-12-20T18:29:59Z",
  deadline_has_time: false,
  canonical_date: "2026-12-20",
  local_date: "2026-12-20",
  is_rolling: false,
  is_expired: false,
  days_remaining: 14,
  seconds_remaining: 14 * 86400,
  location: "Bengaluru",
  work_mode: "hybrid",
  verification_status: "verified",
  is_saved: true,
  application_id: "cccccccc-cccc-cccc-cccc-cccccccccccc",
  application_status: "preparing",
  application_url: "https://nimbus.example.org/apply",
  reminder_summary: {
    scheduled_count: 3,
    fired_count: 0,
    cancelled_count: 0,
    next_fire_at: "2026-12-13T00:00:00Z",
    status: "scheduled",
  },
};

const EXACT_TIME_ITEM: DeadlineItemOut = {
  opportunity_id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
  title: "National AI Hackathon",
  organization: "DevSprint India",
  category: CAT_HACK,
  deadline_at: "2026-12-22T12:00:00Z",
  deadline_has_time: true,
  canonical_date: "2026-12-22",
  local_date: "2026-12-22",
  is_rolling: false,
  is_expired: false,
  days_remaining: 16,
  seconds_remaining: 16 * 86400,
  location: "Remote",
  work_mode: "remote",
  verification_status: "verified",
  is_saved: true,
  application_id: null,
  application_status: null,
  application_url: "https://devsprint.example.org/apply",
  reminder_summary: {
    scheduled_count: 0,
    fired_count: 1,
    cancelled_count: 0,
    next_fire_at: null,
    status: "fired",
  },
};

describe("Calendar, Deadlines & Reminders UI", () => {
  it("renders dashboard upcoming deadlines with reminder badges and empty state fallback", async () => {
    const emptyMode = { current: false };
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/v1/auth/sync")) {
        return jsonResp({
          id: STUDENT_ME.id,
          email: STUDENT_ME.email,
          email_verified: true,
          role: "student",
          onboarding_completed: true,
        });
      }
      if (url.endsWith("/v1/me")) return jsonResp(STUDENT_ME);
      if (url.endsWith("/v1/me/profile")) {
        return jsonResp({
          ...STUDENT_ME.profile,
          user_id: STUDENT_ME.id,
          interests: [],
          preferred_category_ids: [],
          preferred_locations: [],
          work_mode_pref: "any",
          profile_version: 1,
          onboarding_completed: true,
          onboarding_status: {
            is_complete: true,
            completed_required_fields: [],
            missing_required_fields: [],
            completion_percentage: 100,
          },
          skills: [],
          updated_at: "2026-12-06T00:00:00Z",
        });
      }
      if (url.includes("/v1/me/matches")) return jsonResp({ items: [], next_cursor: null });
      if (url.endsWith("/v1/me/tracker-summary")) {
        const summary: TrackerSummaryOut = {
          saved_count: emptyMode.current ? 0 : 2,
          active_applications_count: emptyMode.current ? 0 : 1,
          total_applications_count: emptyMode.current ? 0 : 1,
          counts_by_status: {},
          upcoming_deadlines: [],
          recently_updated: [],
        };
        return jsonResp(summary);
      }
      if (url.includes("/v1/me/deadlines/upcoming")) {
        const up: UpcomingDeadlinesSummaryOut = {
          due_today_count: 0,
          due_in_7_days_count: 0,
          total_upcoming_count: emptyMode.current ? 0 : 2,
          scheduled_reminders_count: emptyMode.current ? 0 : 3,
          timezone: "Asia/Tokyo",
          items: emptyMode.current ? [] : [DATE_ONLY_ITEM],
        };
        return jsonResp(up);
      }
      return jsonResp({ error: { code: "not_found", message: url } }, 404);
    });

    const { unmount } = renderPage(fetchMock as unknown as typeof fetch, "/app");
    expect(await screen.findByText("Summer Cloud Internship")).toBeInTheDocument();
    expect(screen.getByText("Nimbus Systems")).toBeInTheDocument();
    expect(screen.getByText("3 reminders")).toBeInTheDocument();
    expect(screen.getByText(/20 Dec 2026 \(EOD IST\)/i)).toBeInTheDocument();
    unmount();

    emptyMode.current = true;
    renderPage(fetchMock as unknown as typeof fetch, "/app");
    expect(await screen.findByText(/No upcoming deadlines yet/i)).toBeInTheDocument();
  });

  it("navigates calendar months, selects days, and distinguishes date-only vs exact-time deadlines", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/v1/auth/sync")) {
        return jsonResp({
          id: STUDENT_ME.id,
          email: STUDENT_ME.email,
          email_verified: true,
          role: "student",
          onboarding_completed: true,
        });
      }
      if (url.endsWith("/v1/me")) return jsonResp(STUDENT_ME);
      if (url.endsWith("/v1/categories")) {
        return jsonResp({ items: [CAT_INTERN, CAT_HACK] });
      }
      if (url.includes("/v1/me/calendar")) {
        const isJan = url.includes("month=2027-01");
        const cal: CalendarResponseOut = isJan
          ? {
              month: "2027-01",
              from_date: "2027-01-01",
              to_date: "2027-01-31",
              timezone: "Asia/Tokyo",
              days: [],
              items: [],
            }
          : {
              month: "2026-12",
              from_date: "2026-12-01",
              to_date: "2026-12-31",
              timezone: "Asia/Tokyo",
              days: [
                { date: "2026-12-20", items: [DATE_ONLY_ITEM] },
                { date: "2026-12-22", items: [EXACT_TIME_ITEM] },
              ],
              items: [DATE_ONLY_ITEM, EXACT_TIME_ITEM],
            };
        return jsonResp(cal);
      }
      return jsonResp({ error: { code: "not_found", message: url } }, 404);
    });

    renderPage(fetchMock as unknown as typeof fetch, "/calendar");

    // Date-only item auto-selected or clicked renders canonical IST date + badge
    fireEvent.click(await screen.findByRole("button", { name: "Select 2026-12-20" }));
    expect(
      (await screen.findAllByText("Summer Cloud Internship")).length,
    ).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("Date-only (IST)")).toBeInTheDocument();
    expect(screen.getByText(/20 Dec 2026 \(EOD IST\)/i)).toBeInTheDocument();

    // Selecting exact-time deadline day displays exact timestamp indicator
    fireEvent.click(screen.getByRole("button", { name: "Select 2026-12-22" }));
    expect(
      (await screen.findAllByText("National AI Hackathon")).length,
    ).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("Exact timestamp")).toBeInTheDocument();

    // Month navigation switches to next month empty state
    fireEvent.click(screen.getByRole("button", { name: "Next month" }));
    expect(await screen.findByText("Clear date")).toBeInTheDocument();
  });

  it("displays reminder history, cancels pending reminder, saves preferences, and handles errors", async () => {
    const remScheduled: ReminderOut = {
      id: "dddddddd-dddd-dddd-dddd-dddddddddddd",
      opportunity_id: DATE_ONLY_ITEM.opportunity_id,
      kind: "default",
      source_type: "application",
      offset_minutes: 1440,
      deadline_snapshot: "2026-12-20T18:29:59Z",
      fire_at: "2026-12-19T00:00:00Z",
      status: "scheduled",
      schedule_reason: "Active tracked application (preparing)",
      cancel_reason: null,
      cancelled_at: null,
      fired_at: null,
      created_at: "2026-12-06T00:00:00Z",
      updated_at: "2026-12-06T00:00:00Z",
      opportunity: {
        id: DATE_ONLY_ITEM.opportunity_id,
        title: DATE_ONLY_ITEM.title,
        organization: DATE_ONLY_ITEM.organization,
        category: CAT_INTERN,
        deadline_at: DATE_ONLY_ITEM.deadline_at,
        deadline_has_time: false,
        is_rolling: false,
        verification_status: "verified",
        application_url: DATE_ONLY_ITEM.application_url,
      },
      deliveries: [],
    };
    const remSent: ReminderOut = {
      ...remScheduled,
      id: "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee",
      opportunity_id: EXACT_TIME_ITEM.opportunity_id,
      status: "fired",
      fired_at: "2026-12-06T09:00:00Z",
      opportunity: {
        ...remScheduled.opportunity!,
        id: EXACT_TIME_ITEM.opportunity_id,
        title: EXACT_TIME_ITEM.title,
        deadline_has_time: true,
      },
      deliveries: [
        { channel: "email", status: "failed", attempts: 2, sent_at: null, last_error: "503 Busy" },
        {
          channel: "in_app",
          status: "sent",
          attempts: 1,
          sent_at: "2026-12-06T09:00:00Z",
          last_error: null,
        },
      ],
    };

    const prefs: ReminderPreferencesOut = {
      reminders_enabled: true,
      email_enabled: true,
      in_app_enabled: true,
      deadline_changed_email_enabled: true,
      deadline_changed_in_app_enabled: true,
      timezone: "Asia/Tokyo",
      reminder_defaults: [10080, 4320, 1440, 0],
      remind_saved_opportunities: true,
      remind_tracked_applications: true,
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.endsWith("/v1/auth/sync")) {
        return jsonResp({
          id: STUDENT_ME.id,
          email: STUDENT_ME.email,
          email_verified: true,
          role: "student",
          onboarding_completed: true,
        });
      }
      if (url.endsWith("/v1/me")) return jsonResp(STUDENT_ME);
      if (url.endsWith("/v1/me/reminders/preferences") && method === "GET") return jsonResp(prefs);
      if (url.endsWith("/v1/me/reminders/preferences") && method === "PATCH") {
        const body = JSON.parse(String(init?.body ?? "{}"));
        Object.assign(prefs, body);
        return jsonResp(prefs);
      }
      if (url.includes("/v1/me/reminders") && method === "GET") {
        return jsonResp({ items: [remScheduled, remSent], total: 2, limit: 50, offset: 0 });
      }
      if (url.endsWith(`/${remScheduled.id}/cancel`) && method === "POST") {
        remScheduled.status = "cancelled";
        remScheduled.cancel_reason = "Cancelled by user";
        return jsonResp(remScheduled);
      }
      if (url.includes("/v1/me/deadlines") && method === "GET") {
        return jsonResp({ items: [DATE_ONLY_ITEM], total: 1, limit: 50, offset: 0, timezone: "Asia/Tokyo" });
      }
      if (url.includes("/v1/me/notifications") && method === "GET") {
        const notifs: NotificationListOut = { items: [], total: 0, unread_count: 0, limit: 20, offset: 0 };
        return jsonResp(notifs);
      }
      return jsonResp({ error: { code: "not_found", message: url } }, 404);
    });

    renderPage(fetchMock as unknown as typeof fetch, "/reminders");

    expect(await screen.findByText("Summer Cloud Internship")).toBeInTheDocument();
    expect(screen.getByText("Date-only (IST)")).toBeInTheDocument();
    expect(screen.getByText("Exact time")).toBeInTheDocument();
    expect(screen.getByText(/email: failed \(503 Busy\)/i)).toBeInTheDocument();

    // Cancel scheduled reminder
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining(`/${remScheduled.id}/cancel`),
        expect.objectContaining({ method: "POST" }),
      );
    });

    // Update preferences
    fireEvent.click(screen.getByLabelText("Enable email reminders"));
    fireEvent.click(screen.getByRole("button", { name: "Save preferences" }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/v1/me/reminders/preferences"),
        expect.objectContaining({ method: "PATCH" }),
      );
    });
  });

  it("renders error banner with retry when calendar API fails", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/v1/auth/sync")) {
        return jsonResp({
          id: STUDENT_ME.id,
          email: STUDENT_ME.email,
          email_verified: true,
          role: "student",
          onboarding_completed: true,
        });
      }
      if (url.endsWith("/v1/me")) return jsonResp(STUDENT_ME);
      if (url.endsWith("/v1/categories")) return jsonResp({ items: [CAT_INTERN] });
      if (url.includes("/v1/me/calendar")) {
        return jsonResp({ error: { code: "internal", message: "Calendar backend error" } }, 500);
      }
      return jsonResp({ error: { code: "not_found", message: url } }, 404);
    });

    renderPage(fetchMock as unknown as typeof fetch, "/calendar");
    expect(await screen.findByText("Unable to load calendar")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Retry|Try again/i })).toBeInTheDocument();
  });

  it("preserves non-preset timezone in RemindersPage and shows error when mark-all-read fails", async () => {
    const prefs: ReminderPreferencesOut = {
      reminders_enabled: true,
      email_enabled: true,
      in_app_enabled: true,
      deadline_changed_email_enabled: true,
      deadline_changed_in_app_enabled: true,
      timezone: "America/Los_Angeles",
      reminder_defaults: [1440],
      remind_saved_opportunities: true,
      remind_tracked_applications: true,
    };
    const notifs: NotificationListOut = {
      items: [
        {
          id: "ffffffff-ffff-ffff-ffff-ffffffffffff",
          type: "deadline_reminder",
          title: "Reminder Alert",
          body: "Check deadline today.",
          data: { opportunity_id: DATE_ONLY_ITEM.opportunity_id },
          channel: "in_app",
          status: "sent",
          attempts: 1,
          next_retry_at: null,
          provider_message_id: null,
          last_error: null,
          scheduled_for: "2026-12-06T09:00:00Z",
          read_at: null,
          sent_at: "2026-12-06T09:00:00Z",
          created_at: "2026-12-06T09:00:00Z",
        },
      ],
      total: 1,
      unread_count: 1,
      limit: 20,
      offset: 0,
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.endsWith("/v1/auth/sync")) {
        return jsonResp({
          id: STUDENT_ME.id,
          email: STUDENT_ME.email,
          email_verified: true,
          role: "student",
          onboarding_completed: true,
        });
      }
      if (url.endsWith("/v1/me")) return jsonResp(STUDENT_ME);
      if (url.endsWith("/v1/me/reminders/preferences")) return jsonResp(prefs);
      if (url.includes("/v1/me/reminders")) {
        return jsonResp({ items: [], total: 0, limit: 50, offset: 0 });
      }
      if (url.includes("/v1/me/deadlines")) {
        return jsonResp({ items: [], total: 0, limit: 50, offset: 0, timezone: "America/Los_Angeles" });
      }
      if (url.endsWith("/v1/me/notifications/read-all") && method === "POST") {
        return jsonResp({ error: { code: "internal", message: "Could not mark notifications read" } }, 500);
      }
      if (url.includes("/v1/me/notifications")) {
        return jsonResp(notifs);
      }
      return jsonResp({ error: { code: "not_found", message: url } }, 404);
    });

    renderPage(fetchMock as unknown as typeof fetch, "/reminders");
    const tzSelect = (await screen.findByLabelText("Timezone")) as HTMLSelectElement;
    await waitFor(() => {
      expect(tzSelect.value).toBe("America/Los_Angeles");
    });

    fireEvent.click(screen.getByRole("button", { name: "Mark all read" }));
    expect(await screen.findByText("Could not mark notifications read")).toBeInTheDocument();
  });
});
