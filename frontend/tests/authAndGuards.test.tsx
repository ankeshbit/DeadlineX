import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "@/App";
import {
  RequireAdmin,
  RequireAuth,
  RequireOnboarded,
  resolvePostAuthDestination,
} from "@/components/auth/RouteGuards";
import { createApiClient } from "@/lib/apiClient";
import { firebaseAuthClient, type AuthClient, type AuthSessionUser } from "@/lib/firebase";
import { ForgotPasswordPage } from "@/pages/ForgotPasswordPage";
import { AuthProvider } from "@/providers/AuthProvider";
import { ThemeProvider, useTheme } from "@/providers/ThemeProvider";
import { ToastProvider } from "@/providers/ToastProvider";
import type { MeOut } from "@/types/api";

function makeAccount(overrides: Partial<MeOut> = {}): MeOut {
  return {
    id: "00000000-0000-0000-0000-000000000010",
    email: "aarav@college.edu.in",
    email_verified: true,
    role: "student",
    status: "active",
    onboarding_completed: true,
    profile: null,
    ...overrides,
  };
}

function createStubAuthClient(initialUser: AuthSessionUser | null = null): AuthClient {
  let listener: ((user: AuthSessionUser | null) => void) | null = null;
  const user: AuthSessionUser = {
    uid: "fb-uid-1",
    email: "aarav@college.edu.in",
    displayName: "Aarav Sharma",
    emailVerified: true,
  };
  return {
    onAuthStateChanged(cb) {
      listener = cb;
      cb(initialUser);
      return () => {
        listener = null;
      };
    },
    getIdToken: vi.fn(async () => (initialUser ? "tok-valid" : "tok-valid")),
    signUpWithEmail: vi.fn(async (email, _pw, displayName) => {
      const created = { uid: "fb-new", email, displayName: displayName ?? null, emailVerified: false };
      listener?.(created);
      return created;
    }),
    signInWithEmail: vi.fn(async (email) => {
      const signed = { ...user, email };
      listener?.(signed);
      return signed;
    }),
    signInWithGoogle: vi.fn(async () => {
      listener?.(user);
      return user;
    }),
    sendPasswordReset: vi.fn(async () => undefined),
    verifyPasswordResetCode: vi.fn(async () => "aarav@college.edu.in"),
    confirmPasswordReset: vi.fn(async () => undefined),
    resendVerificationEmail: vi.fn(async () => undefined),
    reloadCurrentUser: vi.fn(async () => user),
    signOut: vi.fn(async () => {
      listener?.(null);
    }),
  };
}

function renderWithAuth({
  initialEntries,
  authClient,
  fetchFn,
}: {
  initialEntries: string[];
  authClient: AuthClient;
  fetchFn?: typeof fetch;
}) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const client = createApiClient({
    baseUrl: "http://localhost:8000",
    fetchFn:
      fetchFn ??
      (async () =>
        new Response(JSON.stringify(makeAccount()), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })),
    getToken: async () => "tok-valid",
  });

  return render(
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <ToastProvider>
          <AuthProvider authClient={authClient} client={client}>
            <MemoryRouter initialEntries={initialEntries}>
              <AppRoutes />
            </MemoryRouter>
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    </QueryClientProvider>,
  );
}

describe("Authentication pages and RouteGuards", () => {
  beforeEach(() => {
    window.localStorage.clear();
    document.documentElement.classList.remove("dark");
  });

  it("validates login inputs, toggles password visibility, and deduplicates auth sync", async () => {
    const authClient = createStubAuthClient(null);
    const syncAccount = makeAccount({ onboarding_completed: true });
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/v1/auth/sync")) {
        return new Response(
          JSON.stringify({
            id: syncAccount.id,
            email: syncAccount.email,
            email_verified: true,
            role: "student",
            onboarding_completed: true,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/v1/me")) {
        return new Response(JSON.stringify(syncAccount), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(
        JSON.stringify({
          user_id: syncAccount.id,
          full_name: "Aarav Sharma",
          college: "NIT Surathkal",
          degree: "btech",
          branch: "cse",
          current_year: 3,
          graduation_year: 2027,
          interests: [],
          preferred_category_ids: [],
          preferred_locations: [],
          work_mode_pref: "remote",
          timezone: "Asia/Kolkata",
          profile_version: 1,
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
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });

    renderWithAuth({
      initialEntries: ["/login"],
      authClient,
      fetchFn: fetchMock,
    });

    // Empty submission triggers inline validation errors.
    fireEvent.click(screen.getByRole("button", { name: "Log in" }));
    expect(await screen.findByText("Enter a valid email address.")).toBeInTheDocument();
    expect(screen.getByText("Password is required.")).toBeInTheDocument();

    // Password toggle works cleanly.
    const passwordInput = screen.getByLabelText(/Password/i, { selector: "input" });
    expect(passwordInput).toHaveAttribute("type", "password");
    fireEvent.click(screen.getByRole("button", { name: "Show password" }));
    expect(passwordInput).toHaveAttribute("type", "text");

    fireEvent.change(screen.getByLabelText(/Email address/i), {
      target: { value: "aarav@college.edu.in" },
    });
    fireEvent.change(passwordInput, { target: { value: "StrongPass123!" } });
    fireEvent.click(screen.getByRole("button", { name: "Log in" }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /Welcome/i })).toBeInTheDocument();
    });

    const syncCalls = fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/v1/auth/sync"));
    expect(syncCalls).toHaveLength(1);
  });

  it("validates sign-up form and supports Google sign-in", async () => {
    const authClient = createStubAuthClient(null);
    const incompleteAccount = makeAccount({ onboarding_completed: false });
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/v1/me/profile")) {
        return new Response(
          JSON.stringify({
            user_id: incompleteAccount.id,
            full_name: "Aarav Sharma",
            college: null,
            degree: null,
            branch: null,
            current_year: null,
            graduation_year: null,
            interests: [],
            preferred_category_ids: [],
            preferred_locations: [],
            work_mode_pref: null,
            timezone: "Asia/Kolkata",
            profile_version: 1,
            onboarding_step: 0,
            onboarding_completed: false,
            onboarding_completed_at: null,
            onboarding_status: {
              is_complete: false,
              completed_required_fields: ["full_name"],
              missing_required_fields: [
                "college",
                "degree",
                "branch",
                "current_year",
                "graduation_year",
              ],
              completion_percentage: 17,
              onboarding_step: 0,
              onboarding_completed_at: null,
            },
            skills: [],
            updated_at: "2026-12-05T10:00:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/v1/categories")) {
        return new Response(JSON.stringify({ items: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith("/v1/filters/meta")) {
        return new Response(
          JSON.stringify({ categories: [], work_modes: [], top_skills: [] }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify(incompleteAccount), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    renderWithAuth({
      initialEntries: ["/signup"],
      authClient,
      fetchFn: fetchMock,
    });

    fireEvent.change(screen.getByLabelText(/Full name/i), { target: { value: "Aarav" } });
    fireEvent.change(screen.getByLabelText(/Email address/i), { target: { value: "a@b.com" } });
    fireEvent.change(screen.getByLabelText(/^Password/i), { target: { value: "Strong123!" } });
    fireEvent.change(screen.getByLabelText(/Confirm password/i), { target: { value: "Different!" } });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByText("Passwords do not match.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Sign up with Google" }));
    await waitFor(() => {
      expect(authClient.signInWithGoogle).toHaveBeenCalledTimes(1);
    });
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Complete your profile" })).toBeInTheDocument();
    });
  });

  it("enforces RequireAuth, RequireOnboarded, and RequireAdmin guards", async () => {
    // Unauthenticated user visiting protected route redirects to /login.
    renderWithAuth({
      initialEntries: ["/app"],
      authClient: createStubAuthClient(null),
    });
    expect(await screen.findByRole("heading", { name: "Log in to DeadlineX" })).toBeInTheDocument();

    // Student with incomplete onboarding visiting /app redirects to /onboarding; student visiting /admin gets denied.
    const fbUser: AuthSessionUser = {
      uid: "fb-student-1",
      email: "student@college.edu.in",
      displayName: "Student",
      emailVerified: true,
    };
    const studentClient = createApiClient({
      baseUrl: "http://localhost:8000",
      fetchFn: async () =>
        new Response(JSON.stringify(makeAccount({ role: "student", onboarding_completed: false })), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      getToken: async () => "tok-student",
    });

    render(
      <QueryClientProvider client={new QueryClient()}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider authClient={createStubAuthClient(fbUser)} client={studentClient}>
              <MemoryRouter initialEntries={["/app"]}>
                <Routes>
                  <Route path="/onboarding" element={<div>Onboarding Route</div>} />
                  <Route path="/login" element={<div>Login Route</div>} />
                  <Route element={<RequireAuth />}>
                    <Route path="/protected" element={<div>Protected OK</div>} />
                  </Route>
                  <Route element={<RequireOnboarded />}>
                    <Route path="/app" element={<div>App Home</div>} />
                  </Route>
                  <Route element={<RequireAdmin />}>
                    <Route path="/admin" element={<div>Admin Panel</div>} />
                  </Route>
                </Routes>
              </MemoryRouter>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Onboarding Route")).toBeInTheDocument();

    // Non-admin visiting /admin receives Administrator access required barrier.
    render(
      <QueryClientProvider client={new QueryClient()}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider authClient={createStubAuthClient(fbUser)} client={studentClient}>
              <MemoryRouter initialEntries={["/admin"]}>
                <Routes>
                  <Route element={<RequireAdmin />}>
                    <Route path="/admin" element={<div>Admin Panel</div>} />
                  </Route>
                </Routes>
              </MemoryRouter>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Administrator access required")).toBeInTheDocument();
  });

  it("toggles dark class and persists theme preference", () => {
    function ThemeProbe() {
      const { resolvedTheme, setTheme } = useTheme();
      return (
        <div>
          <span>theme:{resolvedTheme}</span>
          <button type="button" onClick={() => setTheme("dark")}>
            Dark
          </button>
        </div>
      );
    }

    render(
      <ThemeProvider>
        <ThemeProbe />
      </ThemeProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Dark" }));
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(window.localStorage.getItem("deadlinex-theme")).toBe("dark");
  });

  it("handles ForgotPasswordPage submission without leaking user existence and allows admin route for admins", async () => {
    const resetSpy = vi.spyOn(firebaseAuthClient, "sendPasswordReset").mockResolvedValueOnce(undefined);
    render(
      <ThemeProvider>
        <MemoryRouter initialEntries={["/forgot-password"]}>
          <ForgotPasswordPage />
        </MemoryRouter>
      </ThemeProvider>,
    );

    fireEvent.change(screen.getByLabelText(/Email address/i), {
      target: { value: "nobody@college.edu.in" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send reset link" }));

    expect(await screen.findByText(/If an account exists for/i)).toBeInTheDocument();
    expect(resetSpy).toHaveBeenCalledWith("nobody@college.edu.in");

    const adminFb: AuthSessionUser = {
      uid: "fb-admin",
      email: "admin@college.edu.in",
      displayName: "Admin",
      emailVerified: true,
    };
    const adminClient = createApiClient({
      baseUrl: "http://localhost:8000",
      fetchFn: async () =>
        new Response(JSON.stringify(makeAccount({ role: "admin", onboarding_completed: true })), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      getToken: async () => "tok-admin",
    });

    render(
      <QueryClientProvider client={new QueryClient()}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider authClient={createStubAuthClient(adminFb)} client={adminClient}>
              <MemoryRouter initialEntries={["/admin"]}>
                <AppRoutes />
              </MemoryRouter>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Admin Opportunities")).toBeInTheDocument();
  });

  it("awaits logout before navigating so PublicOnlyRoute does not bounce back to /app", async () => {
    const loggedInStudent: AuthSessionUser = {
      uid: "fb-uid-logout",
      email: "aarav@college.edu.in",
      displayName: "Aarav Sharma",
      emailVerified: true,
    };
    let listener: ((user: AuthSessionUser | null) => void) | null = null;
    const delayedLogoutAuth: AuthClient = {
      ...createStubAuthClient(loggedInStudent),
      onAuthStateChanged(cb) {
        listener = cb;
        cb(loggedInStudent);
        return () => {
          listener = null;
        };
      },
      signOut: vi.fn(async () => {
        await new Promise((resolve) => setTimeout(resolve, 15));
        listener?.(null);
      }),
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/v1/auth/sync") || url.endsWith("/v1/me")) {
        return new Response(
          JSON.stringify(makeAccount({ role: "student", onboarding_completed: true })),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/v1/me/profile")) {
        return new Response(
          JSON.stringify({
            id: "00000000-0000-0000-0000-000000000020",
            user_id: "00000000-0000-0000-0000-000000000010",
            full_name: "Aarav Sharma",
            college: "IIT Bombay",
            degree: "btech",
            branch: "cse",
            current_year: 3,
            graduation_year: 2027,
            preferred_categories: [],
            preferred_work_modes: [],
            skills: [],
            interests: [],
            profile_version: 1,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/v1/me/tracker/summary")) {
        return new Response(
          JSON.stringify({ counts: {}, total: 0, active_total: 0, upcoming_due_total: 0 }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/v1/me/deadlines/upcoming")) {
        return new Response(
          JSON.stringify({
            total_upcoming: 0,
            due_within_7_days: 0,
            scheduled_reminders_count: 0,
            timezone: "Asia/Kolkata",
            items: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0, next_cursor: null }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    renderWithAuth({
      initialEntries: ["/app"],
      authClient: delayedLogoutAuth,
      fetchFn: fetchMock as unknown as typeof fetch,
    });

    const logoutBtns = await screen.findAllByRole("button", { name: "Log out" });
    fireEvent.click(logoutBtns[0]);

    expect(await screen.findByRole("button", { name: "Log in" })).toBeInTheDocument();
    expect(
      resolvePostAuthDestination({ onboarding_completed: true, role: "student" }, "/admin/audit-logs"),
    ).toBe("/app");
    expect(
      resolvePostAuthDestination({ onboarding_completed: true, role: "admin" }, "/admin/audit-logs"),
    ).toBe("/admin/audit-logs");
  });

  it("clears stale authError when navigating from /login to /signup", async () => {
    const authClient: AuthClient = {
      ...createStubAuthClient(null),
      signInWithEmail: vi.fn(async () => {
        throw new Error("Invalid email or password.");
      }),
    };

    renderWithAuth({
      initialEntries: ["/login"],
      authClient,
    });

    fireEvent.change(screen.getByLabelText(/Email address/i), {
      target: { value: "wrong@college.edu.in" },
    });
    fireEvent.change(screen.getByLabelText(/Password/i, { selector: "input" }), {
      target: { value: "WrongPass123!" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Log in" }));

    expect(await screen.findByText("Invalid email or password.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("link", { name: "Create an account" }));
    expect(
      await screen.findByRole("heading", { name: "Create your DeadlineX account" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Invalid email or password.")).not.toBeInTheDocument();
  });

  it("rolls back Firebase sign-in cleanly when backend /v1/auth/sync fails", async () => {
    const fbUser: AuthSessionUser = {
      uid: "fb-sync-fail",
      email: "fail@college.edu.in",
      displayName: "Fail User",
      emailVerified: false,
    };
    const authClient: AuthClient = {
      ...createStubAuthClient(null),
      signUpWithEmail: vi.fn(async () => fbUser),
      getIdToken: vi.fn(async () => "tok-sync-fail"),
      signOut: vi.fn(async () => {}),
    };
    const fetchMock = vi.fn(async () =>
      new Response(JSON.stringify({ detail: "Service unavailable" }), {
        status: 503,
        headers: { "Content-Type": "application/json" },
      }),
    );

    renderWithAuth({
      initialEntries: ["/signup"],
      authClient,
      fetchFn: fetchMock as unknown as typeof fetch,
    });

    fireEvent.change(screen.getByLabelText(/Full name/i), { target: { value: "Fail User" } });
    fireEvent.change(screen.getByLabelText(/Email address/i), {
      target: { value: "fail@college.edu.in" },
    });
    fireEvent.change(screen.getByLabelText(/^Password/i), { target: { value: "Strong123!" } });
    fireEvent.change(screen.getByLabelText(/Confirm password/i), {
      target: { value: "Strong123!" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));

    await waitFor(() => {
      expect(authClient.signOut).toHaveBeenCalledTimes(1);
    });
    expect(
      screen.getByRole("heading", { name: "Create your DeadlineX account" }),
    ).toBeInTheDocument();
  });

  it("auto-reloads externally verified Firebase users during session restore", async () => {
    const cachedUnverified: AuthSessionUser = {
      uid: "fb-reverify",
      email: "reverify@college.edu.in",
      displayName: "Reverify User",
      emailVerified: false,
    };
    const reloadedVerified: AuthSessionUser = {
      ...cachedUnverified,
      emailVerified: true,
    };
    const authClient: AuthClient = {
      ...createStubAuthClient(cachedUnverified),
      reloadCurrentUser: vi.fn(async () => reloadedVerified),
      getIdToken: vi.fn(async () => "tok-reverify-fresh"),
    };
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/v1/auth/sync")) {
        return new Response(
          JSON.stringify(makeAccount({ email_verified: true, onboarding_completed: false })),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify({
          user_id: "00000000-0000-0000-0000-000000000010",
          full_name: "Reverify User",
          college: null,
          degree: null,
          branch: null,
          current_year: null,
          graduation_year: null,
          preferred_categories: [],
          preferred_work_modes: [],
          skills: [],
          interests: [],
          profile_version: 1,
          onboarding_step: 0,
          onboarding_completed: false,
          onboarding_status: {
            is_complete: false,
            completed_required_fields: ["full_name"],
            missing_required_fields: ["college", "degree", "branch", "current_year", "graduation_year"],
            completion_percentage: 17,
            onboarding_step: 0,
            onboarding_completed_at: null,
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });

    renderWithAuth({
      initialEntries: ["/onboarding"],
      authClient,
      fetchFn: fetchMock as unknown as typeof fetch,
    });

    expect(await screen.findByRole("heading", { name: "Complete your profile" })).toBeInTheDocument();
    expect(authClient.reloadCurrentUser).toHaveBeenCalledTimes(1);
    expect(authClient.getIdToken).toHaveBeenCalledWith(true);
  });

  it("handles expired ResetPasswordPage code and /__/auth/action verifyEmail links", async () => {
    const verifyResetSpy = vi
      .spyOn(firebaseAuthClient, "verifyPasswordResetCode")
      .mockRejectedValueOnce(new Error("This link has expired. Please request a new one."));

    render(
      <QueryClientProvider client={new QueryClient()}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider authClient={createStubAuthClient(null)}>
              <MemoryRouter initialEntries={["/reset-password?oobCode=expired-code"]}>
                <AppRoutes />
              </MemoryRouter>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    );

    expect(
      await screen.findByText("This link has expired. Please request a new one."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Update password" })).not.toBeInTheDocument();
    verifyResetSpy.mockRestore();

    const applySpy = vi
      .spyOn(firebaseAuthClient, "applyActionCode")
      .mockResolvedValueOnce(undefined);

    render(
      <QueryClientProvider client={new QueryClient()}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider authClient={createStubAuthClient(null)}>
              <MemoryRouter initialEntries={["/__/auth/action?mode=verifyEmail&oobCode=good-verify-code"]}>
                <AppRoutes />
              </MemoryRouter>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    );

    expect(
      await screen.findByText(
        "Your email address has been verified. You can now use all DeadlineX features.",
      ),
    ).toBeInTheDocument();
    expect(applySpy).toHaveBeenCalledWith("good-verify-code");
    applySpy.mockRestore();
  });
});
