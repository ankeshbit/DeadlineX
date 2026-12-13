import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { RequireAdmin } from "@/components/auth/RouteGuards";
import { createApiClient } from "@/lib/apiClient";
import type { AuthClient, AuthSessionUser } from "@/lib/firebase";
import { AdminAnalyticsPage } from "@/pages/AdminAnalyticsPage";
import { AdminAuditLogsPage } from "@/pages/AdminAuditLogsPage";
import { AuthProvider } from "@/providers/AuthProvider";
import { ThemeProvider } from "@/providers/ThemeProvider";
import { ToastProvider } from "@/providers/ToastProvider";
import type {
  AdminAnalyticsOverviewOut,
  AdminAuditLogListOut,
  AdminAuditLogOut,
  MeOut,
  UserRole,
} from "@/types/api";

function jsonResp(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeStubAuth(role: UserRole): AuthClient {
  const user: AuthSessionUser = {
    uid: role === "admin" ? "fb-admin-402" : "fb-stu-402",
    email: role === "admin" ? "admin@college.edu.in" : "student@college.edu.in",
    displayName: role === "admin" ? "Admin Mod" : "Student User",
    emailVerified: true,
  };
  return {
    onAuthStateChanged(cb) {
      cb(user);
      return () => undefined;
    },
    getIdToken: async () => "tok-p402",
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

function buildMe(role: UserRole): MeOut {
  return {
    id:
      role === "admin"
        ? "00000000-0000-0000-0000-000000000001"
        : "00000000-0000-0000-0000-000000000002",
    email: role === "admin" ? "admin@college.edu.in" : "student@college.edu.in",
    email_verified: true,
    role,
    status: "active",
    onboarding_completed: true,
    profile: {
      full_name: role === "admin" ? "Admin Mod" : "Student User",
      college: "IIT Bombay",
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

function renderAdminRoutes(fetchFn: typeof fetch, initialPath: string, role: UserRole = "admin") {
  const client = createApiClient({
    baseUrl: "http://localhost:8000",
    fetchFn,
    getToken: async () => "tok-p402",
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
                <Route element={<RequireAdmin />}>
                  <Route path="/admin/analytics" element={<AdminAnalyticsPage />} />
                  <Route path="/admin/audit-logs" element={<AdminAuditLogsPage />} />
                </Route>
              </Routes>
            </MemoryRouter>
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    </QueryClientProvider>,
  );
}

describe("P4-02 Admin Audit Logs & Analytics UI", () => {
  it("blocks non-admin users from /admin/analytics and /admin/audit-logs", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/v1/auth/sync")) return jsonResp(buildMe("student"));
      if (url.endsWith("/v1/me")) return jsonResp(buildMe("student"));
      if (url.endsWith("/v1/me/notifications/unread-count")) return jsonResp({ unread_count: 0 });
      return jsonResp({ error: { code: "forbidden", message: "Forbidden" } }, 403);
    });

    const { unmount } = renderAdminRoutes(
      fetchMock as unknown as typeof fetch,
      "/admin/analytics",
      "student",
    );
    expect(await screen.findByText("Administrator access required")).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(([u]) => String(u).includes("/v1/admin/analytics")),
    ).toBe(false);
    unmount();

    renderAdminRoutes(fetchMock as unknown as typeof fetch, "/admin/audit-logs", "student");
    expect(await screen.findByText("Administrator access required")).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(([u]) => String(u).includes("/v1/admin/audit-logs")),
    ).toBe(false);
  });

  it("renders Analytics overview metrics, date-range filtering, empty registration state, and error retry", async () => {
    let failOnce = true;
    let trendMode: "populated" | "empty" = "populated";

    const buildOverview = (): AdminAnalyticsOverviewOut => ({
      generated_at: "2026-12-06T12:00:00Z",
      window: {
        date_from: "2026-11-07T00:00:00Z",
        date_to: "2026-12-06T23:59:59Z",
      },
      users: {
        total_users: 42,
        active_users: 41,
        verified_users: 35,
        onboarded_users: 28,
      },
      opportunities: {
        total_opportunities: 15,
        archived_opportunities: 2,
        active_opportunities: 11,
        expired_opportunities: 3,
        by_verification_status: [
          { key: "verified", count: 10 },
          { key: "pending_verification", count: 3 },
          { key: "reported", count: 1 },
          { key: "expired", count: 1 },
          { key: "rejected", count: 0 },
        ],
        by_category: [
          { category_id: "c1", slug: "internships", name: "Internships", count: 9 },
          { category_id: "c2", slug: "hackathons", name: "Hackathons", count: 6 },
        ],
      },
      engagement: {
        total_saved_opportunities: 64,
        total_applications: 29,
        applications_by_status: [
          { key: "interested", count: 8 },
          { key: "applied", count: 14 },
          { key: "selected", count: 2 },
        ],
      },
      moderation: {
        open_reports_count: 3,
        open_scam_reports_count: 1,
      },
      ingestion: {
        total_sources: 4,
        enabled_sources: 3,
        failing_sources: 1,
        pending_submissions_count: 7,
        items_found_in_window: 27,
        items_new_in_window: 14,
        items_changed_in_window: 3,
        duplicates_detected_in_window: 8,
        items_rejected_in_window: 2,
        runs_in_window_by_status: [
          { key: "completed", count: 12 },
          { key: "failed", count: 2 },
        ],
        sources: [
          {
            id: "src-1",
            name: "Unstop Hackathon Feed",
            source_type: "rss",
            enabled: true,
            consecutive_failures: 2,
            last_attempted_at: "2026-12-06T11:30:00Z",
            last_success_at: "2026-12-05T11:30:00Z",
            last_failure_at: "2026-12-06T11:30:00Z",
            last_run_status: "failed",
            last_error_message: "Upstream returned transient HTTP 503",
            last_run_items_found: 0,
            last_run_items_new: 0,
            last_run_items_changed: 0,
            last_run_duplicates_detected: 0,
            last_run_items_rejected: 0,
          },
        ],
      },
      activity_in_window: {
        new_users: trendMode === "empty" ? 0 : 12,
        new_opportunities: 4,
        new_applications: 9,
        new_reports: 2,
        registration_trend:
          trendMode === "empty" ? [] : [{ date: "2026-12-06", count: 12 }],
      },
    });

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/v1/auth/sync")) return jsonResp(buildMe("admin"));
      if (url.endsWith("/v1/me")) return jsonResp(buildMe("admin"));
      if (url.endsWith("/v1/me/notifications/unread-count")) return jsonResp({ unread_count: 0 });
      if (url.includes("/v1/admin/analytics/overview")) {
        if (failOnce) {
          failOnce = false;
          return jsonResp({ error: { code: "server_error", message: "Analytics temporary error" } }, 500);
        }
        if (url.includes("date_from=2025-01-01")) {
          trendMode = "empty";
        }
        return jsonResp(buildOverview());
      }
      return jsonResp({ detail: "not mocked" }, 404);
    });

    renderAdminRoutes(fetchMock as unknown as typeof fetch, "/admin/analytics", "admin");

    expect(await screen.findByText("Could not load analytics overview")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    expect(await screen.findByText("Platform Analytics & Health")).toBeInTheDocument();
    expect(screen.getByText("42")).toBeInTheDocument();
    expect(screen.getByText("35 verified · 28 onboarded")).toBeInTheDocument();
    expect(screen.getByText("Internships")).toBeInTheDocument();
    expect(screen.getByText("Unstop Hackathon Feed")).toBeInTheDocument();
    expect(screen.getByText(/7 pending verification/i)).toBeInTheDocument();
    expect(screen.getByText(/Latest error: Upstream returned transient HTTP 503/i)).toBeInTheDocument();
    expect(screen.getByText("2026-12-06")).toBeInTheDocument();

    // Filter window with zero stored registrations triggers explicit empty state
    fireEvent.change(screen.getByLabelText("Analytics from date"), {
      target: { value: "2025-01-01" },
    });
    fireEvent.change(screen.getByLabelText("Analytics to date"), {
      target: { value: "2025-01-07" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Apply Range" }));

    expect(await screen.findByText("No registrations in window")).toBeInTheDocument();
  });

  it("renders Audit Logs, supports filters & pagination, and displays redacted event detail", async () => {
    const entry1: AdminAuditLogOut = {
      id: "11111111-1111-1111-1111-111111111111",
      created_at: "2026-12-06T11:00:00Z",
      actor_user_id: "00000000-0000-0000-0000-000000000001",
      actor_role: "admin",
      actor_label: "ad***@college.edu.in (admin)",
      action: "opportunity.approved",
      entity_type: "opportunity",
      entity_id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
      before: { verification_status: "pending_verification", secret_token: "[REDACTED]" },
      after: { verification_status: "verified" },
    };
    const entries: AdminAuditLogOut[] = Array.from({ length: 20 }, (_, i) =>
      i === 0
        ? entry1
        : {
            ...entry1,
            id: `11111111-1111-1111-1111-1111111111${String(i + 20).padStart(2, "0")}`,
          },
    );
    const entryPage2: AdminAuditLogOut = {
      id: "22222222-2222-2222-2222-222222222222",
      created_at: "2026-12-05T10:00:00Z",
      actor_user_id: null,
      actor_role: null,
      actor_label: "System / Deleted account",
      action: "account_deleted",
      entity_type: "user",
      entity_id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
      before: null,
      after: { deletion_mode: "immediate_hard_delete" },
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/v1/auth/sync")) return jsonResp(buildMe("admin"));
      if (url.endsWith("/v1/me")) return jsonResp(buildMe("admin"));
      if (url.endsWith("/v1/me/notifications/unread-count")) return jsonResp({ unread_count: 0 });
      if (url.endsWith(`/v1/admin/audit-logs/${entry1.id}`)) return jsonResp(entry1);
      if (url.endsWith(`/v1/admin/audit-logs/${entryPage2.id}`)) return jsonResp(entryPage2);
      if (url.includes("/v1/admin/audit-logs")) {
        if (url.includes("q=nonexistent")) {
          const empty: AdminAuditLogListOut = {
            items: [],
            total: 0,
            limit: 20,
            offset: 0,
            available_actions: ["opportunity.approved", "account_deleted"],
            available_entity_types: ["opportunity", "user"],
          };
          return jsonResp(empty);
        }
        if (url.includes("offset=20")) {
          const page2: AdminAuditLogListOut = {
            items: [entryPage2],
            total: 21,
            limit: 20,
            offset: 20,
            available_actions: ["opportunity.approved", "account_deleted"],
            available_entity_types: ["opportunity", "user"],
          };
          return jsonResp(page2);
        }
        const page1: AdminAuditLogListOut = {
          items: entries,
          total: 21,
          limit: 20,
          offset: 0,
          available_actions: ["opportunity.approved", "account_deleted"],
          available_entity_types: ["opportunity", "user"],
        };
        return jsonResp(page1);
      }
      return jsonResp({ detail: "not mocked" }, 404);
    });

    renderAdminRoutes(fetchMock as unknown as typeof fetch, "/admin/audit-logs", "admin");

    expect(await screen.findByText("Immutable Audit Logs")).toBeInTheDocument();
    expect(await screen.findByText("Redacted Audit Event Detail")).toBeInTheDocument();
    expect(screen.getAllByText(/ad\*\*\*@college\.edu\.in/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/\[REDACTED\]/)).toBeInTheDocument();

    // Pagination Next loads page 2
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText(/System \/ Deleted account/i)).toBeInTheDocument();
    expect(screen.getByText("Showing 21-21 of 21")).toBeInTheDocument();

    // Search filter updating result set -> empty state
    fireEvent.change(screen.getByLabelText("Search audit logs"), {
      target: { value: "nonexistent" },
    });
    fireEvent.submit(screen.getByLabelText("Search audit logs").closest("form")!);
    expect(await screen.findByText("No matching audit events")).toBeInTheDocument();
  });
});
